"""
indexar_conhecimento.py
Le a base de conhecimento, divide em chunks, gera os embeddings e grava
tudo no ChromaDB.

Precisa ser executado UMA VEZ antes de usar o assistente, e novamente sempre
que os arquivos da pasta 'conhecimento' forem alterados.

Na primeira execucao o modelo de embeddings e baixado (cerca de 470 MB),
o que pode demorar alguns minutos. Nas proximas vezes ele ja fica em cache.

Executar na raiz do projeto:
    python scripts/indexar_conhecimento.py
"""

import sys
from pathlib import Path

# Raiz do projeto no sys.path, para importar o pacote "app" ao rodar o script direto.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import configuracoes, rag  # noqa: E402


def mostrar_configuracao():
    """Imprime os parametros usados, para constar no relatorio do TCC."""
    print("--- Configuração do RAG ---")
    print(f"Pasta da base       : {configuracoes.PASTA_CONHECIMENTO}")
    print(f"Modelo de embedding : {configuracoes.RAG_MODELO_EMBEDDING}")
    print(f"Estratégia de busca : {configuracoes.RAG_ESTRATEGIA}")
    print(f"Tamanho do chunk    : {configuracoes.RAG_CHUNK_TOKENS} tokens "
          f"(~{configuracoes.chunk_em_palavras()} palavras)")
    print(f"Sobreposição        : {configuracoes.RAG_OVERLAP_TOKENS} tokens "
          f"(~{configuracoes.overlap_em_palavras()} palavras)")
    print(f"Top-k na busca      : {configuracoes.RAG_TOP_K}")
    print(f"Coleção no ChromaDB : {configuracoes.RAG_NOME_COLECAO}")
    print()


def listar_chunks_gerados():
    """Mostra os chunks criados, agrupados por documento."""
    chunks = rag.preparar_chunks()

    print("\n--- Chunks por documento ---")
    documento_anterior = None
    # Os chunks vem agrupados por documento: ao mudar de documento, imprime um cabecalho com o
    # total dele. Para cada chunk mostra id, numero de palavras e as 9 primeiras palavras.
    for chunk in chunks:
        if chunk["documento"] != documento_anterior:
            documento_anterior = chunk["documento"]
            quantidade = sum(1 for c in chunks if c["documento"] == documento_anterior)
            print(f"\n{documento_anterior} ({quantidade} chunks):")
        quantidade_palavras = len(chunk["texto"].split())
        primeiras_palavras = " ".join(chunk["texto"].split()[:9])
        print(f"  {chunk['chunk_id']:34} {quantidade_palavras:4} palavras  "
              f"| {primeiras_palavras}...")


def mostrar_tokens():
    """Contagem real de tokens (tokenizador do modelo, com prefixo e especiais)."""
    # Confere os chunks com o tokenizador do modelo: os que passam do limite de entrada seriam
    # cortados pelo modelo sem aviso, por isso sao subdivididos e contados.
    chunks, subdivididos = rag.garantir_limite_de_tokens(rag.preparar_chunks())
    tokens = [chunk["tokens"] for chunk in chunks]
    print("\n--- Tokens (tokenizador do modelo de embeddings) ---")
    print(f"Limite de entrada do modelo: {rag.limite_de_tokens_do_modelo()} tokens")
    print(f"Tokens por trecho: mínimo {min(tokens)}, máximo {max(tokens)}")
    print(f"Trechos subdivididos por excederem o limite: {subdivididos}")


# Linha de comando: --colecao escolhe o nome da colecao (indice versionado); --substituir
# e a unica forma de apagar e recriar uma colecao existente.
if __name__ == "__main__":
    import argparse

    leitor = argparse.ArgumentParser(description="Cria um índice versionado da base.")
    leitor.add_argument("--colecao", default=configuracoes.RAG_NOME_COLECAO,
                        help="nome da coleção a criar (padrão: RAG_NOME_COLECAO)")
    leitor.add_argument("--substituir", action="store_true",
                        help="apaga e recria a coleção se ela já existir")
    argumentos = leitor.parse_args()

    # Antes de indexar, imprime parametros, chunks e tokens, para registro no relatorio.
    mostrar_configuracao()
    listar_chunks_gerados()
    mostrar_tokens()

    print("\n--- Indexação ---")
    # Lista as colecoes que ja existem: elas sao preservadas (nada e apagado sem --substituir).
    print(f"Coleções existentes (preservadas): {', '.join(rag.listar_colecoes()) or 'nenhuma'}")
    # indexar_base levanta RuntimeError se a base esta vazia ou se a colecao ja existe sem
    # --substituir; a mensagem e mostrada e o script sai com codigo 1, sem traceback.
    try:
        total = rag.indexar_base(argumentos.colecao, substituir=argumentos.substituir)
    except RuntimeError as problema:
        print(f"\n{problema}")
        sys.exit(1)
    print(f"\n{total} chunks indexados com sucesso na coleção '{argumentos.colecao}'.")

    # Teste rapido para confirmar que a recuperacao esta funcionando.
    # Aponta a busca para a colecao recem-criada, para que o teste use o indice novo.
    configuracoes.RAG_NOME_COLECAO = argumentos.colecao
    pergunta_de_teste = "O que significa estar com o orçamento em déficit?"
    print(f"\n--- Teste de recuperação ---\nPergunta: {pergunta_de_teste}\n")
    for trecho in rag.recuperar_trechos(pergunta_de_teste):
        print(f"{trecho['posicao']}. {trecho['chunk_id']:34} "
              f"similaridade cosseno {trecho['similaridade']:.4f}")
