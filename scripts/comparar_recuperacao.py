"""
comparar_recuperacao.py
Rodada de revisao do protocolo de recuperacao: compara estrategias de busca
sobre OS MESMOS chunks e O MESMO gabarito.

Por que isto e uma comparacao valida (e o experimento de chunking nao era):
o chunking continua em 400/80 tokens, entao os 18 chunks e os seus
identificadores nao mudam, e dados/gabarito_recuperacao.json continua
descrevendo exatamente os mesmos trechos. Muda apenas COMO os chunks sao
ordenados para cada pergunta.

Estrategias comparadas:
  semantica:<modelo>   similaridade do cosseno entre embeddings
  lexical (BM25)       pontuacao classica por palavras em comum (rag.BM25)
  hibrida:<modelo>     junta a semantica e a BM25 por Reciprocal Rank Fusion
                       (rag.fundir_rankings) - a estrategia usada pela aplicacao

Metricas (por consulta, depois a media simples):
  precision@5 = acertos / 5                      (formula do escopo)
  recall@5    = acertos / relevantes esperados   (formula do escopo)
  precision@k ajustada = acertos / min(5, relevantes esperados)
      metrica COMPLEMENTAR, que nao penaliza a consulta por ter menos de 5
      chunks pertinentes na base (docs/verificacao.md, secao 1.3)

Cuidado metodologico: as 13 consultas servem ao mesmo tempo para escolher a
estrategia e para medi-la. O relatorio deve apresentar TODAS as estrategias
desta tabela, e nao so a melhor, e registrar essa limitacao.

Executar na raiz do projeto (a primeira execucao baixa os modelos):
    python scripts/comparar_recuperacao.py
"""

import json
import sys
import time
from pathlib import Path

# Raiz do projeto no sys.path, para importar o pacote "app" ao rodar o script direto.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import configuracoes, rag  # noqa: E402

# Mesmo top-k da aplicacao (5 trechos). O resultado vai para dados/comparacao_recuperacao.json.
TOP_K = 5
CAMINHO_SAIDA = configuracoes.PASTA_DADOS / "comparacao_recuperacao.json"

# Modelos multilingues (entendem portugues). O e5 exige os prefixos
# "query: " e "passage: ", conforme a documentacao do proprio modelo.
MODELOS = {
    "MiniLM-L12 (atual)": ("paraphrase-multilingual-MiniLM-L12-v2", "", ""),
    "mpnet-base": ("paraphrase-multilingual-mpnet-base-v2", "", ""),
    "e5-base": ("intfloat/multilingual-e5-base", "query: ", "passage: "),
}

def ordem_fundida(ordem_semantica, ordem_lexical):
    """Mesma fusao usada pela aplicacao (rag.fundir_rankings)."""
    # RRF: cada ranking da 1/(60 + posicao) a cada trecho; ordena pela soma, do maior ao menor.
    pontos = rag.fundir_rankings(ordem_semantica, ordem_lexical)
    return sorted(pontos, key=pontos.get, reverse=True)


# Busca semantica pura: embeddings dos chunks e das perguntas com o modelo indicado;
# devolve, por pergunta, os indices dos chunks em ordem de similaridade.
def ordens_semanticas(nome_modelo, prefixo_query, prefixo_passage, textos, perguntas):
    # Importacao local: a biblioteca (e o PyTorch) so e necessaria nesta funcao.
    from sentence_transformers import SentenceTransformer
    modelo = SentenceTransformer(nome_modelo)
    # normalize_embeddings=True deixa os vetores com norma 1, de modo que o produto escalar e a
    # similaridade do cosseno. Cada modelo recebe seus prefixos (vazios, exceto no e5).
    vetores_chunks = modelo.encode([prefixo_passage + t for t in textos],
                                   normalize_embeddings=True, show_progress_bar=False)
    vetores_perguntas = modelo.encode([prefixo_query + p for p in perguntas],
                                      normalize_embeddings=True, show_progress_bar=False)
    # Matriz perguntas x chunks de similaridades; cada linha vira um ranking de indices.
    similaridades = vetores_perguntas @ vetores_chunks.T
    return [rag.ordenar_por_pontuacao(list(linha)) for linha in similaridades]


# Metricas de uma estrategia: compara o top-5 de cada consulta com o gabarito e tira a media.
def medir(ordens, ids_chunks, consultas, gabarito):
    por_consulta = []
    for ordem, consulta in zip(ordens, consultas):
        # esperados = chunks relevantes do gabarito; recuperados = ids dos 5 primeiros do ranking.
        esperados = set(gabarito[consulta["id"]]["chunks_relevantes"])
        recuperados = [ids_chunks[i] for i in ordem[:TOP_K]]
        acertos = sum(1 for c in recuperados if c in esperados)
        # precision@5 = acertos/5; recall@5 = acertos/esperados; precision ajustada = acertos /
        # min(5, esperados), que nao penaliza perguntas com menos de 5 relevantes na base.
        por_consulta.append({
            "id": consulta["id"],
            "recuperados": recuperados,
            "acertos": acertos,
            "esperados": len(esperados),
            "precision_at_5": acertos / TOP_K,
            "recall_at_5": acertos / len(esperados),
            "precision_ajustada": acertos / min(TOP_K, len(esperados)),
        })
    # Media simples entre as consultas (cada uma pesa igual), em 4 casas; lista tambem as
    # consultas sem nenhum acerto no top-5.
    n = len(por_consulta)
    return {
        "precision_at_5": round(sum(c["precision_at_5"] for c in por_consulta) / n, 4),
        "recall_at_5": round(sum(c["recall_at_5"] for c in por_consulta) / n, 4),
        "precision_ajustada": round(sum(c["precision_ajustada"] for c in por_consulta) / n, 4),
        "consultas_sem_acerto": [c["id"] for c in por_consulta if c["acertos"] == 0],
        "por_consulta": por_consulta,
    }


# Roda todas as estrategias sobre os mesmos chunks e o mesmo gabarito e grava a comparacao.
def main():
    # Mesma segmentacao da aplicacao (400/80), para que os chunk_ids batam com o gabarito.
    chunks = rag.preparar_chunks()
    ids_chunks = [c["chunk_id"] for c in chunks]
    textos = [c["texto"] for c in chunks]

    # Carrega as perguntas de teste e o gabarito; mantem so as perguntas que tem gabarito (13).
    consultas = json.loads(configuracoes.CAMINHO_PERGUNTAS_TESTE.read_text(encoding="utf-8"))["consultas"]
    gabarito = json.loads(configuracoes.CAMINHO_GABARITO.read_text(encoding="utf-8"))["gabarito"]
    consultas = [c for c in consultas if c["id"] in gabarito]
    perguntas = [c["pergunta"] for c in consultas]

    # Estrategia lexical com o BM25 da propria aplicacao; nao depende de modelo, roda uma vez.
    bm25 = rag.BM25(textos)
    ordens_bm25 = [rag.ordenar_por_pontuacao(bm25.pontuar(p)) for p in perguntas]

    resultados = {"lexical (BM25)": medir(ordens_bm25, ids_chunks, consultas, gabarito)}
    # Para cada modelo: mede a semantica pura e a hibrida (semantica + BM25 por RRF) e
    # cronometra o carregamento, deixando as duas formas lado a lado no resultado.
    for rotulo, (nome, prefixo_q, prefixo_p) in MODELOS.items():
        print(f"Carregando {nome}...", flush=True)
        inicio = time.time()
        ordens = ordens_semanticas(nome, prefixo_q, prefixo_p, textos, perguntas)
        print(f"  pronto em {time.time() - inicio:.1f} s")
        resultados[f"semântica: {rotulo}"] = medir(ordens, ids_chunks, consultas, gabarito)
        ordens_hibridas = [ordem_fundida(s, l) for s, l in zip(ordens, ordens_bm25)]
        resultados[f"híbrida: {rotulo} + BM25"] = medir(
            ordens_hibridas, ids_chunks, consultas, gabarito)

    # Imprime TODAS as estrategias (nao so a melhor), como pede o cuidado metodologico.
    print(f"\n{len(chunks)} chunks, {len(consultas)} consultas, top-k = {TOP_K}\n")
    print(f"{'estratégia':40} {'prec@5':>7} {'rec@5':>7} {'prec.aj.':>9}  sem acerto")
    for rotulo, r in resultados.items():
        print(f"{rotulo:40} {r['precision_at_5']:>7.4f} {r['recall_at_5']:>7.4f} "
              f"{r['precision_ajustada']:>9.4f}  {', '.join(r['consultas_sem_acerto']) or '—'}")

    # Grava o resultado com os parametros usados (chunk, overlap, top-k, k do RRF), para que a
    # comparacao citada em docs/verificacao.md possa ser reproduzida.
    CAMINHO_SAIDA.write_text(json.dumps({
        "gerado_em": time.strftime("%Y-%m-%d %H:%M:%S"),
        "parametros": {"chunk_tokens": configuracoes.RAG_CHUNK_TOKENS,
                       "overlap_tokens": configuracoes.RAG_OVERLAP_TOKENS,
                       "top_k": TOP_K, "rrf_k": rag.RRF_K,
                       "total_chunks": len(chunks)},
        "estrategias": resultados,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nResultado salvo em: {CAMINHO_SAIDA}")


if __name__ == "__main__":
    main()
