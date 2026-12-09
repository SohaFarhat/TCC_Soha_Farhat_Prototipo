"""
test_rag_indice.py
Testes da indexacao versionada e da recuperacao (app/rag.py) em um ChromaDB
TEMPORARIO, com uma base de conhecimento pequena criada no proprio teste.
Nao tocam em dados/chroma. Precisam do modelo de embeddings em cache.
"""

import sys
from pathlib import Path

import pytest

# Poe a raiz do projeto no caminho de importacao, para 'from app import ...' funcionar
# mesmo quando o pytest e chamado de outra pasta.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# 'noqa: E402' silencia o aviso de import fora do topo (precisa vir depois do sys.path).
from app import configuracoes, rag  # noqa: E402

# Tres documentos curtos de assuntos distintos (cada frase repetida 3 vezes). Cada um cabe
# em um unico chunk, por isso a indexacao abaixo produz 3 trechos.
DOCUMENTOS = {
    "orcamento.md": "Orçamento é a comparação entre receitas e despesas de um mês. "
                    "Quando as despesas superam as receitas há déficit. " * 3,
    "reserva.md": "A reserva de emergência guarda dinheiro para imprevistos, como "
                  "perda de renda ou despesas de saúde. " * 3,
    "juros.md": "Juros compostos fazem uma dívida crescer rapidamente, porque os juros "
                "incidem sobre juros acumulados. " * 3,
}


@pytest.fixture
def base_temporaria(tmp_path, monkeypatch):
    """Base e ChromaDB em pasta temporaria, colecao 'teste_idx' e estrategia hibrida."""
    pasta = tmp_path / "conhecimento"
    pasta.mkdir()
    for nome, texto in DOCUMENTOS.items():
        (pasta / nome).write_text(texto, encoding="utf-8")
    # Redireciona base, indice e nome da colecao: dados/chroma e conhecimento/ nao sao tocados.
    monkeypatch.setattr(configuracoes, "PASTA_CONHECIMENTO", pasta)
    monkeypatch.setattr(configuracoes, "CAMINHO_CHROMA", tmp_path / "chroma")
    monkeypatch.setattr(configuracoes, "RAG_NOME_COLECAO", "teste_idx")
    monkeypatch.setattr(configuracoes, "RAG_ESTRATEGIA", "hibrida")
    # Zera o cache de colecao do modulo rag, para nao reaproveitar uma colecao aberta antes.
    monkeypatch.setattr(rag, "_colecao", None)
    yield tmp_path
    # Ao final, limpa o cache de novo: a colecao temporaria nao vaza para os proximos testes.
    rag._colecao = None


# indexar_base grava os metadados que identificam o indice (metrica, modelo, versao,
# tokens) e nunca sobrescreve uma colecao existente: reindexar exige outro nome.
def test_indexacao_registra_metadados_e_nao_sobrescreve(base_temporaria):
    assert rag.indexar_base("teste_idx", mostrar_progresso=False) == 3
    metadados = rag.obter_colecao().metadata
    assert metadados["hnsw:space"] == "cosine"
    assert metadados["modelo_embedding"] == configuracoes.RAG_MODELO_EMBEDDING
    assert metadados["versao_indice"] == configuracoes.RAG_VERSAO_INDICE
    # Nenhum trecho passa do limite de entrada do modelo (o excesso seria cortado sem aviso).
    assert metadados["tokens_maximo"] <= metadados["limite_tokens_modelo"]
    assert metadados["prefixo_trecho"] == (configuracoes.prefixos_do_modelo()[1] or "(nenhum)")

    with pytest.raises(RuntimeError, match="já existe e foi preservada"):
        rag.indexar_base("teste_idx", mostrar_progresso=False)
    assert rag.obter_colecao().count() == 3        # a colecao existente ficou intacta

    # Indice versionado: com outro nome, as duas colecoes passam a coexistir.
    rag.indexar_base("teste_idx_v2", mostrar_progresso=False)
    assert {"teste_idx", "teste_idx_v2"} <= set(rag.listar_colecoes())


# Sem colecao, a recuperacao levanta IndiceIndisponivel e nao cria colecao vazia: a falha
# aparece no log, em vez de virar uma busca vazia silenciosa.
def test_colecao_ausente_levanta_erro_em_vez_de_criar_vazia(base_temporaria):
    with pytest.raises(rag.IndiceIndisponivel):
        rag.recuperar_trechos("orçamento")
    assert "teste_idx" not in rag.listar_colecoes()
    assert rag.indice_esta_pronto() is False


# Colecao com metadado de outro modelo de embeddings e recusada (IndiceIncompativel).
def test_colecao_de_outro_modelo_e_recusada(base_temporaria):
    rag._cliente().create_collection(
        "teste_idx", metadata={"hnsw:space": "cosine", "modelo_embedding": "outro/modelo"})
    with pytest.raises(rag.IndiceIncompativel, match="outro/modelo"):
        rag.obter_colecao()


# Colecao antiga, sem metadado de modelo, e conferida pela dimensao dos vetores: 3 nao e
# a dimensao do modelo configurado (precisa do modelo em cache para saber a correta).
def test_colecao_antiga_com_dimensao_diferente_e_recusada(base_temporaria):
    colecao = rag._cliente().create_collection("teste_idx", metadata={"hnsw:space": "cosine"})
    colecao.add(ids=["x"], documents=["x"], embeddings=[[0.1, 0.2, 0.3]])
    with pytest.raises(rag.IndiceIncompativel, match="dimensão 3"):
        rag.obter_colecao()


# Colecao existente mas vazia devolve lista vazia, sem erro (o assistente registra
# 'sem resultados' no log).
def test_colecao_vazia_devolve_lista_vazia(base_temporaria):
    rag._cliente().create_collection("teste_idx", metadata={"hnsw:space": "cosine"})
    assert rag.recuperar_trechos("orçamento") == []


# Hibrida: sem trechos repetidos, ordem por RRF decrescente, o documento de juros em
# primeiro, e os escores semantico e lexical guardados separadamente.
def test_hibrida_sem_duplicatas_ordenada_pelo_rrf_e_com_escores_separados(base_temporaria):
    rag.indexar_base("teste_idx", mostrar_progresso=False)
    trechos = rag.recuperar_trechos("O que são juros compostos?", top_k=5)
    assert len(trechos) == 3                         # top_k maior que a base
    assert len({t["chunk_id"] for t in trechos}) == 3
    rrf = [t["pontuacao_rrf"] for t in trechos]
    assert rrf == sorted(rrf, reverse=True)
    assert trechos[0]["documento"] == "juros.md"
    for trecho in trechos:
        assert -1 <= trecho["similaridade"] <= 1
        assert trecho["pontuacao_bm25"] is not None and trecho["posicao_lexical"] is not None
        assert trecho["metrica"] == "cosine"


# Estrategia so semantica: nao ha RRF (None) e a ordem segue a similaridade.
def test_semantica_nao_tem_escores_hibridos(base_temporaria, monkeypatch):
    rag.indexar_base("teste_idx", mostrar_progresso=False)
    monkeypatch.setattr(configuracoes, "RAG_ESTRATEGIA", "semantica")
    trechos = rag.recuperar_trechos("reserva de emergência", top_k=2)
    assert len(trechos) == 2 and trechos[0]["pontuacao_rrf"] is None
    similaridades = [t["similaridade"] for t in trechos]
    assert similaridades == sorted(similaridades, reverse=True)


# Limite trocado para 32 tokens: o chunk de 60 palavras e subdividido (ids 'a.md#0.1',
# ...) e o chunk curto fica intacto, com o mesmo id (o gabarito continua valido).
def test_trecho_acima_do_limite_de_tokens_e_subdividido(base_temporaria, monkeypatch):
    monkeypatch.setattr(rag, "limite_de_tokens_do_modelo", lambda: 32)
    chunks = [{"chunk_id": "a.md#0", "documento": "a.md", "posicao_no_documento": 0,
               "texto": " ".join(f"palavra{i}" for i in range(60))},
              {"chunk_id": "b.md#0", "documento": "b.md", "posicao_no_documento": 0,
               "texto": "curto"}]
    verificados, subdivididos = rag.garantir_limite_de_tokens(chunks)
    assert subdivididos == 1
    assert all(c["tokens"] <= 32 for c in verificados)
    assert [c["chunk_id"] for c in verificados if c["documento"] == "b.md"] == ["b.md#0"]
    assert all(c["chunk_id"].startswith("a.md#0.") for c in verificados if c["documento"] == "a.md")


# Distancia do ChromaDB -> similaridade: cosine e ip -> 1 - d; l2 -> 1 - d/2. Os tres
# casos dao 0,8; pytest.approx evita falha por arredondamento de ponto flutuante.
@pytest.mark.parametrize("distancia, metrica, similaridade", [
    (0.2, "cosine", 0.8), (0.2, "ip", 0.8), (0.4, "l2", 0.8),
])
def test_conversao_de_distancia_em_similaridade(distancia, metrica, similaridade):
    assert rag.distancia_para_similaridade(distancia, metrica) == pytest.approx(similaridade)
