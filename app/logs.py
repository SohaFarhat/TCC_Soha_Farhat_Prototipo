"""
logs.py
Registro e consulta dos logs - o modulo de RASTREABILIDADE.

Toda pergunta feita ao assistente gera exatamente UMA linha na tabela
'consultas' e ate cinco linhas na tabela 'chunks_recuperados'. Isso vale
inclusive quando o LLM falha: a falha e gravada no campo 'erro'.

Com esse registro e possivel reconstruir depois: o que foi perguntado, qual
calculo foi executado, que numeros sairam dele, quais trechos foram
recuperados (e com que similaridade), qual prompt foi usado e quanto tempo
o sistema levou para responder.

O que NAO e registrado: raciocinio interno do modelo (blocos <think>), que e
removido em app/llm.py antes de a resposta chegar aqui.
"""

# json serializa os resultados (resultado deterministico, configuracao da
# recuperacao) para guardar em colunas TEXT; datetime registra a data/hora.
import json
from datetime import datetime

# ---------------------------------------------------------------------------
# GRAVACAO
# ---------------------------------------------------------------------------

def registrar_consulta(conexao, perfil_id, pergunta, tipo_consulta,
                       calculo_executado, resultado_deterministico,
                       versao_prompt, llm_provedor, llm_modelo, llm_temperatura,
                       top_k, trechos, resposta, tempo_resposta, erro=None,
                       periodo_considerado=None, origem_resposta=None,
                       config_recuperacao=None, verificacao_resposta=None):
    """
    Grava uma consulta completa (a linha em 'consultas' e os trechos
    recuperados em 'chunks_recuperados'). Devolve o id da consulta criada.

    O resultado deterministico e guardado como texto JSON, o que permite
    mostrar exatamente os mesmos numeros na pagina de detalhe do log.
    O texto de cada trecho tambem e gravado, para que a consulta possa ser
    inspecionada mesmo depois de uma reindexacao.
    """
    # Funcao auxiliar para as colunas opcionais: None vira NULL (registro sem
    # essa informacao) em vez do texto "null". ensure_ascii=False mantem os
    # acentos legiveis; indent=2 formata para exibicao na pagina de detalhe.
    def em_json(valor):
        return None if valor is None else json.dumps(valor, ensure_ascii=False, indent=2)

    # Uma linha em "consultas" por pergunta (RNF04), com parametros "?" (o sqlite3
    # faz o escape; nada de montar SQL com o texto do usuario). Data/hora em ISO
    # com segundos; tempo de resposta arredondado em milissegundos (3 casas).
    # Os valores seguem a MESMA ordem das colunas do INSERT. Dicionarios viram texto JSON porque
    # o SQLite nao tem tipo dicionario. O cursor e guardado para obter o id da nova consulta.
    cursor = conexao.execute(
        """INSERT INTO consultas
           (data_hora, perfil_id, pergunta, tipo_consulta, calculo_executado,
            resultado_deterministico, versao_prompt, llm_provedor, llm_modelo,
            llm_temperatura, top_k, resposta, tempo_resposta, erro,
            periodo_considerado, origem_resposta, config_recuperacao,
            verificacao_resposta)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            datetime.now().isoformat(timespec="seconds"),
            perfil_id,
            pergunta,
            tipo_consulta,
            calculo_executado,
            json.dumps(resultado_deterministico, ensure_ascii=False, indent=2),
            versao_prompt,
            llm_provedor,
            llm_modelo,
            llm_temperatura,
            top_k,
            resposta,
            round(tempo_resposta, 3),
            erro,
            periodo_considerado,
            origem_resposta,
            em_json(config_recuperacao),
            em_json(verificacao_resposta),
        ),
    )
    # lastrowid e o id gerado pelo AUTOINCREMENT, usado como chave estrangeira
    # dos trechos e devolvido a quem chamou (app/assistente.py).
    consulta_id = cursor.lastrowid

    # Uma linha por trecho recuperado (ate top_k). O TEXTO do trecho e copiado
    # para o log manter a rastreabilidade mesmo se o indice for refeito. Os
    # campos da hibrida usam .get(): ficam NULL quando a estrategia e semantica.
    for trecho in trechos:
        conexao.execute(
            """INSERT INTO chunks_recuperados
               (consulta_id, posicao, chunk_id, documento, texto, similaridade,
                posicao_semantica, posicao_lexical, pontuacao_bm25, pontuacao_rrf)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (consulta_id, trecho["posicao"], trecho["chunk_id"],
             trecho["documento"], trecho["texto"], trecho["similaridade"],
             trecho.get("posicao_semantica"), trecho.get("posicao_lexical"),
             trecho.get("pontuacao_bm25"), trecho.get("pontuacao_rrf")),
        )

    # Um unico commit no fim: a consulta e seus trechos sao gravados juntos,
    # na mesma transacao (nao fica consulta sem trechos por falha no meio).
    conexao.commit()
    return consulta_id


# ---------------------------------------------------------------------------
# CONSULTA
# ---------------------------------------------------------------------------

def listar_consultas(conexao, perfil_id=None, limite=100):
    """
    Lista as consultas registradas, da mais recente para a mais antiga.
    Ja traz o nome do perfil e a quantidade de trechos recuperados.
    """
    # "1 = 1" e uma condicao sempre verdadeira: permite manter um unico SQL com
    # WHERE, trocando so a condicao quando ha filtro por perfil. A f-string so
    # insere um desses dois textos fixos; os valores vao como parametros "?".
    condicao = "1 = 1"
    parametros = []
    if perfil_id:
        condicao = "c.perfil_id = ?"
        parametros.append(perfil_id)

    # JOIN com perfis traz o nome do perfil; a subconsulta correlacionada conta
    # os trechos de cada consulta. ORDER BY id DESC: mais recentes primeiro
    # (o id cresce com o tempo); LIMIT evita carregar o historico inteiro.
    parametros.append(limite)
    return conexao.execute(
        f"""SELECT c.*,
                   p.nome AS perfil_nome,
                   (SELECT COUNT(*) FROM chunks_recuperados k
                     WHERE k.consulta_id = c.id) AS quantidade_chunks
            FROM consultas c
            JOIN perfis p ON p.id = c.perfil_id
            WHERE {condicao}
            ORDER BY c.id DESC
            LIMIT ?""",
        parametros,
    ).fetchall()


def buscar_consulta(conexao, consulta_id):
    """Devolve uma consulta pelo id, com o nome do perfil (ou None)."""
    # JOIN com perfis para exibir o nome do perfil no detalhe; fetchone() da
    # None quando o id nao existe.
    return conexao.execute(
        """SELECT c.*, p.nome AS perfil_nome
           FROM consultas c
           JOIN perfis p ON p.id = c.perfil_id
           WHERE c.id = ?""",
        (consulta_id,),
    ).fetchone()


def buscar_chunks_da_consulta(conexao, consulta_id):
    """Devolve os trechos recuperados naquela consulta, na ordem em que foram apresentados."""
    # ORDER BY posicao reproduz a ordem final da recuperacao (na hibrida, a do RRF).
    return conexao.execute(
        """SELECT * FROM chunks_recuperados
           WHERE consulta_id = ?
           ORDER BY posicao""",
        (consulta_id,),
    ).fetchall()


def contar_consultas(conexao):
    """Quantidade total de consultas registradas."""
    # fetchone()[0]: o COUNT(*) devolve uma unica linha com uma unica coluna.
    return conexao.execute("SELECT COUNT(*) FROM consultas").fetchone()[0]


# ---------------------------------------------------------------------------
# INDICADORES USADOS NA PAGINA DE LOGS
# ---------------------------------------------------------------------------

def log_esta_completo(consulta):
    """
    Um log e considerado COMPLETO quando todos os campos exigidos pelo escopo
    do TCC foram preenchidos. Serve para calcular o indicador
    'percentual de consultas com logs completos'.
    """
    campos_obrigatorios = [
        "data_hora", "perfil_id", "pergunta", "tipo_consulta",
        "calculo_executado", "resultado_deterministico", "versao_prompt",
        "llm_provedor", "llm_modelo", "top_k", "tempo_resposta",
    ]
    # Campo ausente (NULL) ou so com espacos conta como nao preenchido.
    for campo in campos_obrigatorios:
        if consulta[campo] is None or str(consulta[campo]).strip() == "":
            return False

    # A resposta pode estar vazia SE houve um erro registrado; caso contrario,
    # um log sem resposta e um log incompleto.
    if not consulta["resposta"] and not consulta["erro"]:
        return False
    return True


def calcular_indicadores(conexao, perfil_id=None):
    """
    Calcula os indicadores de log mostrados na pagina de logs:

      - total de consultas registradas;
      - percentual de consultas com log completo;
      - tempo medio de resposta;
      - quantidade de consultas com erro.

    Com 'perfil_id', considera apenas as consultas desse perfil.
    """
    # Le as consultas (do perfil ou todas) e calcula os indicadores em Python,
    # porque o criterio de "log completo" e uma regra (log_esta_completo), nao
    # uma expressao SQL simples. No volume do prototipo, isso e instantaneo.
    if perfil_id:
        consultas = conexao.execute(
            "SELECT * FROM consultas WHERE perfil_id = ?", (perfil_id,)
        ).fetchall()
    else:
        consultas = conexao.execute("SELECT * FROM consultas").fetchall()
    total = len(consultas)

    completos = sum(1 for consulta in consultas if log_esta_completo(consulta))
    # "if total" evita divisao por zero quando ainda nao ha consultas.
    percentual_completos = round(completos / total * 100, 1) if total else 0.0

    # Media so dos tempos registrados (ignora NULL); None se nao houver nenhum.
    tempos = [c["tempo_resposta"] for c in consultas if c["tempo_resposta"] is not None]
    tempo_medio = round(sum(tempos) / len(tempos), 2) if tempos else None

    consultas_com_erro = sum(1 for c in consultas if c["erro"])

    return {
        "total_consultas": total,
        "logs_completos": completos,
        "percentual_logs_completos": percentual_completos,
        "tempo_medio_resposta": tempo_medio,
        "consultas_com_erro": consultas_com_erro,
    }
