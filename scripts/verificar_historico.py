"""
verificar_historico.py
Impressao digital do historico de consultas, para provar que nenhum registro
preexistente foi alterado ou removido.

Para cada tabela (consultas, chunks_recuperados, avaliacoes) calcula a
contagem e um SHA-256 por registro sobre as colunas ORIGINAIS (as que
existiam antes das migracoes de colunas adicionais), alem de um SHA-256 do
conjunto. Colunas acrescentadas depois (que ficam NULL nos registros antigos)
nao entram na impressao digital, para que a migracao compativel nao seja
confundida com alteracao.

Uso (na raiz do projeto):
    python scripts/verificar_historico.py --salvar referencia.json
    python scripts/verificar_historico.py --comparar referencia.json
    python scripts/verificar_historico.py --banco outro.db --comparar referencia.json
"""

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

# Raiz do projeto no sys.path, para importar o pacote "app" ao rodar o script direto.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import configuracoes  # noqa: E402

# Colunas que existiam quando o historico foi gravado. So elas entram no hash: colunas
# acrescentadas depois (NULL nos registros antigos) nao contam como alteracao.
COLUNAS_ORIGINAIS = {
    "consultas": ["id", "data_hora", "perfil_id", "pergunta", "tipo_consulta",
                  "calculo_executado", "resultado_deterministico", "versao_prompt",
                  "llm_provedor", "llm_modelo", "llm_temperatura", "top_k", "resposta",
                  "tempo_resposta", "erro"],
    "chunks_recuperados": ["id", "consulta_id", "posicao", "chunk_id", "documento",
                           "texto", "similaridade"],
    "avaliacoes": ["id", "consulta_id", "aderencia_dados", "consistencia", "clareza",
                   "rastreabilidade", "utilidade_educativa", "ausencia_alucinacao",
                   "media", "falha_grave", "observacao"],
}


# Impressao digital do banco: por tabela, contagem, SHA-256 por registro e do conjunto.
def impressao_digital(caminho, ate_consulta_id=None):
    """
    'ate_consulta_id' limita a comparacao aos registros que ja existiam
    (consultas com id <= limite e seus trechos/avaliacoes), para conferir uma
    copia em que novas consultas foram acrescentadas.
    """
    # Somente leitura (URI mode=ro): a verificacao nao pode modificar o banco verificado.
    conexao = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)
    resultado = {"banco": str(caminho), "tabelas": {}}
    for tabela, colunas in COLUNAS_ORIGINAIS.items():
        # Filtro opcional: consultas pelo id e tabelas filhas pelo consulta_id. O int() garante
        # que so um numero entra no SQL montado por f-string.
        filtro = ""
        if ate_consulta_id is not None:
            chave = "id" if tabela == "consultas" else "consulta_id"
            filtro = f" WHERE {chave} <= {int(ate_consulta_id)}"
        # Le so as colunas originais, em ordem de id, para que o resultado seja deterministico.
        linhas = conexao.execute(
            f"SELECT {', '.join(colunas)} FROM {tabela}{filtro} ORDER BY id").fetchall()
        # Hash por registro: a linha vira JSON (default=str cobre tipos nao serializaveis) e depois
        # SHA-256. A chave e o id, para apontar exatamente qual registro mudou.
        por_registro = {str(linha[0]): hashlib.sha256(
            json.dumps(linha, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()
            for linha in linhas}
        # sha256_conjunto: hash da concatenacao dos hashes em ordem numerica de id (key=int, para
        # "10" vir depois de "9"); muda se qualquer registro mudar, sumir ou aparecer.
        resultado["tabelas"][tabela] = {
            "contagem": len(linhas),
            "sha256_conjunto": hashlib.sha256(
                "".join(por_registro[k] for k in sorted(por_registro, key=int)).encode()).hexdigest(),
            "registros": por_registro,
        }
    # Orfaos: trechos ou avaliacoes que apontam para consulta inexistente (esperado: 0).
    resultado["orfaos"] = {
        "chunks_sem_consulta": conexao.execute(
            "SELECT COUNT(*) FROM chunks_recuperados WHERE consulta_id NOT IN "
            "(SELECT id FROM consultas)").fetchone()[0],
        "avaliacoes_sem_consulta": conexao.execute(
            "SELECT COUNT(*) FROM avaliacoes WHERE consulta_id NOT IN "
            "(SELECT id FROM consultas)").fetchone()[0],
    }
    # PRAGMA integrity_check confere a estrutura interna do arquivo SQLite (esperado: "ok").
    resultado["integrity_check"] = conexao.execute("PRAGMA integrity_check").fetchone()[0]
    conexao.close()
    return resultado


# Compara a referencia salva com o estado atual, registro a registro. So acusa removidos
# e alterados: registros novos sao aceitos (o historico pode crescer sem mudar o antigo).
def comparar(referencia, atual):
    diferencas = []
    for tabela, dados in referencia["tabelas"].items():
        antes, depois = dados["registros"], atual["tabelas"][tabela]["registros"]
        # removidos = ids da referencia que sumiram; alterados = ids presentes nos dois com hash
        # diferente. Ordenados numericamente para a mensagem.
        removidos = sorted(set(antes) - set(depois), key=int)
        alterados = sorted((k for k in antes if k in depois and antes[k] != depois[k]), key=int)
        if removidos:
            diferencas.append(f"{tabela}: registros removidos {removidos}")
        if alterados:
            diferencas.append(f"{tabela}: registros alterados {alterados}")
    return diferencas


# Linha de comando: --banco (padrao: banco configurado), --salvar grava a referencia,
# --comparar confere contra ela e --ate-consulta-id limita aos registros antigos.
if __name__ == "__main__":
    leitor = argparse.ArgumentParser()
    leitor.add_argument("--banco", default=str(configuracoes.CAMINHO_BANCO))
    leitor.add_argument("--salvar")
    leitor.add_argument("--comparar")
    leitor.add_argument("--ate-consulta-id", type=int, default=None)
    argumentos = leitor.parse_args()

    # Sempre imprime o resumo: contagem e os 16 primeiros caracteres do hash de cada tabela.
    atual = impressao_digital(argumentos.banco, argumentos.ate_consulta_id)
    for tabela, dados in atual["tabelas"].items():
        print(f"{tabela:20} {dados['contagem']:5}  {dados['sha256_conjunto'][:16]}")
    print(f"órfãos: {atual['orfaos']} | integrity_check: {atual['integrity_check']}")

    # Grava a impressao digital completa em JSON, para comparacoes futuras.
    if argumentos.salvar:
        Path(argumentos.salvar).write_text(json.dumps(atual, indent=2), encoding="utf-8")
        print(f"Referência salva em {argumentos.salvar}")
    # Compara com a referencia; havendo diferenca, sai com codigo 1 para sinalizar a falha.
    if argumentos.comparar:
        referencia = json.loads(Path(argumentos.comparar).read_text(encoding="utf-8"))
        diferencas = comparar(referencia, atual)
        if diferencas:
            print("DIFERENÇAS:\n  " + "\n  ".join(diferencas))
            sys.exit(1)
        print("Nenhum registro preexistente foi removido ou alterado.")
