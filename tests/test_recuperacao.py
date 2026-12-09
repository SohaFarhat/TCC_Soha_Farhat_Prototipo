"""
test_recuperacao.py
Testes do mecanismo RAG (app/rag.py) e dos arquivos de validacao.

Os testes estao divididos em quatro grupos:

  1. CHUNKING - nao precisam do modelo de embeddings nem do ChromaDB, entao
     rodam rapido e sempre;
  2. ARQUIVOS DE VALIDACAO - conferem se o gabarito e as consultas de teste
     estao coerentes entre si e com a base de conhecimento;
  3. BM25 E FUSAO - busca por palavras e Reciprocal Rank Fusion, sem precisar
     do indice;
  4. RECUPERACAO REAL - precisam do indice ja criado. Se o indice nao existir,
     esses testes sao PULADOS (skip) em vez de falhar, para que 'pytest' possa
     ser executado antes da indexacao.

Executar na raiz do projeto:
    pytest -v
"""

import json
import sys
from pathlib import Path

import pytest

# Poe a raiz do projeto no caminho de importacao, para 'from app import ...' funcionar
# mesmo quando o pytest e chamado de outra pasta.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# 'noqa: E402' silencia o aviso de import fora do topo (precisa vir depois do sys.path).
from app import configuracoes, rag  # noqa: E402


# ===========================================================================
# 1. CHUNKING
# ===========================================================================

def texto_com_palavras(quantidade):
    """Gera um texto de teste com palavras numeradas: 'p0 p1 p2 ...'."""
    return " ".join(f"p{numero}" for numero in range(quantidade))


# 50 palavras cabem em um chunk de 100: um unico chunk, do p0 ao p49 (nada se perde).
def test_texto_menor_que_o_chunk_vira_um_chunk_so():
    chunks = rag.dividir_em_chunks(texto_com_palavras(50), 100, 20)
    assert len(chunks) == 1
    assert chunks[0].split()[0] == "p0"
    assert chunks[0].split()[-1] == "p49"


def test_quantidade_de_chunks_e_o_esperado():
    """
    300 palavras, chunk de 100 e sobreposição de 20 -> passo de 80.
    Inícios em 0, 80, 160 e 240; o chunk que começa em 240 alcança o fim.
    """
    chunks = rag.dividir_em_chunks(texto_com_palavras(300), 100, 20)
    assert len(chunks) == 4


def test_sobreposicao_realmente_repete_palavras():
    """As últimas 20 palavras de um chunk devem ser as 20 primeiras do próximo."""
    chunks = rag.dividir_em_chunks(texto_com_palavras(300), 100, 20)
    fim_do_primeiro = chunks[0].split()[-20:]
    inicio_do_segundo = chunks[1].split()[:20]
    assert fim_do_primeiro == inicio_do_segundo


# Nenhum chunk passa do tamanho configurado (120 palavras).
def test_chunk_tem_no_maximo_o_tamanho_configurado():
    for chunk in rag.dividir_em_chunks(texto_com_palavras(500), 120, 30):
        assert len(chunk.split()) <= 120


# Texto vazio ou so com espacos nao gera chunk vazio para indexar.
def test_texto_vazio_nao_gera_chunk():
    assert rag.dividir_em_chunks("", 100, 20) == []
    assert rag.dividir_em_chunks("   \n  ", 100, 20) == []


def test_sobreposicao_maior_que_o_chunk_nao_trava():
    """Configuração inválida não pode causar laço infinito (passo mínimo de 1)."""
    chunks = rag.dividir_em_chunks(texto_com_palavras(30), 10, 50)
    assert len(chunks) > 0


# ===========================================================================
# 2. BASE DE CONHECIMENTO E ARQUIVOS DE VALIDACAO
# ===========================================================================

# A base real (pasta conhecimento) tem ao menos 4 documentos .md com mais de 100 palavras.
def test_base_de_conhecimento_tem_documentos():
    documentos = rag.ler_documentos()
    assert len(documentos) >= 4
    for documento in documentos:
        assert documento["documento"].endswith(".md")
        assert len(documento["texto"].split()) > 100


# Ids unicos no formato 'arquivo.md#posicao': sao a chave do gabarito e dos logs.
def test_identificadores_dos_chunks_sao_unicos_e_no_formato_certo():
    chunks = rag.preparar_chunks()
    identificadores = [chunk["chunk_id"] for chunk in chunks]

    assert len(identificadores) == len(set(identificadores)), "há chunk_id repetido"
    for chunk in chunks:
        assert chunk["chunk_id"] == f"{chunk['documento']}#{chunk['posicao_no_documento']}"


def test_conversao_de_tokens_para_palavras():
    """400 tokens / 1,5 = 266 palavras; 80 tokens / 1,5 = 53 palavras."""
    assert configuracoes.chunk_em_palavras() > configuracoes.overlap_em_palavras()
    assert configuracoes.chunk_em_palavras() > 0
    assert configuracoes.overlap_em_palavras() > 0


def test_chunk_size_esta_na_faixa_pedida_pelo_escopo():
    """O escopo do TCC pede chunks de 300 a 500 tokens e overlap de 50 a 100."""
    assert 300 <= configuracoes.RAG_CHUNK_TOKENS <= 500
    assert 50 <= configuracoes.RAG_OVERLAP_TOKENS <= 100


# Top-k = 5 (RN05).
def test_top_k_configurado_e_cinco():
    assert configuracoes.RAG_TOP_K == 5


def carregar(caminho):
    """Le um arquivo JSON do projeto (perguntas de teste ou gabarito)."""
    return json.loads(Path(caminho).read_text(encoding="utf-8"))


# Toda pergunta de teste precisa de gabarito; sem ele Hit@k e MRR nao podem ser calculados.
def test_toda_consulta_de_teste_tem_gabarito():
    perguntas = carregar(configuracoes.CAMINHO_PERGUNTAS_TESTE)["consultas"]
    gabarito = carregar(configuracoes.CAMINHO_GABARITO)["gabarito"]

    assert len(perguntas) >= 8, "o escopo pede um conjunto de consultas de teste"
    for consulta in perguntas:
        assert consulta["id"] in gabarito, f"{consulta['id']} está sem gabarito"


# As perguntas de teste usam os tres perfis simulados.
def test_consultas_de_teste_cobrem_os_tres_perfis():
    perguntas = carregar(configuracoes.CAMINHO_PERGUNTAS_TESTE)["consultas"]
    perfis_usados = {consulta["perfil_id"] for consulta in perguntas}
    assert perfis_usados == {1, 2, 3}


def test_consultas_cobrem_as_categorias_exigidas():
    """O escopo lista as categorias que o conjunto de teste precisa incluir."""
    perguntas = carregar(configuracoes.CAMINHO_PERGUNTAS_TESTE)["consultas"]
    categorias = {consulta["categoria_do_teste"] for consulta in perguntas}

    for exigida in ["maior gasto", "saldo", "comparação mensal",
                    "despesas recorrentes", "alimentação", "endividamento",
                    "metas simples", "sem contexto suficiente"]:
        assert exigida in categorias, f"falta consulta de teste da categoria '{exigida}'"


def test_gabarito_so_cita_chunks_que_existem_de_verdade():
    """
    Este teste protege contra um erro grave de metodologia: se o gabarito
    citar um chunk inexistente, as métricas ficariam artificialmente baixas.
    """
    identificadores_reais = {chunk["chunk_id"] for chunk in rag.preparar_chunks()}
    gabarito = carregar(configuracoes.CAMINHO_GABARITO)["gabarito"]

    for identificador_da_consulta, item in gabarito.items():
        for chunk_id in item["chunks_relevantes"]:
            assert chunk_id in identificadores_reais, (
                f"{identificador_da_consulta} cita o chunk inexistente '{chunk_id}'. "
                f"O gabarito precisa ser refeito quando o chunking muda."
            )


# Cada pergunta do gabarito tem ao menos um chunk relevante e nenhum repetido.
def test_gabarito_nao_tem_chunk_repetido_na_mesma_consulta():
    gabarito = carregar(configuracoes.CAMINHO_GABARITO)["gabarito"]
    for identificador, item in gabarito.items():
        relevantes = item["chunks_relevantes"]
        assert len(relevantes) == len(set(relevantes)), f"{identificador} tem repetição"
        assert len(relevantes) >= 1


# ===========================================================================
# 3. BM25 E FUSAO (nao precisam do indice)
# ===========================================================================

# Normalizacao do BM25: minusculas, sem acentos e sem palavras vazias ('o', 'e', 'da').
def test_separar_palavras_ignora_acentos_maiusculas_e_palavras_vazias():
    assert rag.separar_palavras("O Orçamento é da Família!") == ["orcamento", "familia"]


# So o texto de indice 1 tem 'juros': ele fica em primeiro no ranking lexical.
def test_bm25_coloca_primeiro_o_texto_com_a_palavra_da_pergunta():
    textos = ["receitas e despesas do mês", "juros compostos da dívida", "metas de economia"]
    pontuacoes = rag.BM25(textos).pontuar("Como funcionam os juros?")
    assert rag.ordenar_por_pontuacao(pontuacoes)[0] == 1


# 'gasto' aparece nos tres textos (IDF baixo); 'fatura' so no primeiro (IDF alto). Os
# textos 1 e 2 empatam: so tem 'gasto', uma vez cada, e o mesmo tamanho.
def test_bm25_palavra_rara_pesa_mais_que_palavra_comum():
    textos = ["gasto gasto fatura", "gasto mercado", "gasto aluguel"]
    pontuacoes = rag.BM25(textos).pontuar("gasto fatura")
    assert pontuacoes[0] > pontuacoes[1]
    assert pontuacoes[1] == pontuacoes[2]


# Nenhuma palavra da pergunta existe na base: pontuacao zero, sem erro.
def test_bm25_pergunta_sem_palavra_conhecida_da_zero():
    assert rag.BM25(["orçamento mensal"]).pontuar("cotação do dólar") == [0.0]


def test_fusao_favorece_quem_vai_bem_nas_duas_listas():
    # o item 2 e segundo nas duas listas; 0 e 1 sao primeiro em uma e quarto
    # na outra: 2/62 > 1/61 + 1/64
    pontos = rag.fundir_rankings([0, 2, 3, 1], [1, 2, 3, 0])
    assert max(pontos, key=pontos.get) == 2
    assert pontos[2] == pytest.approx(2 / (rag.RRF_K + 2))


# Prefixos 'query: '/'passage: ' so para a familia e5, treinada com eles; outros, nenhum.
def test_prefixos_so_para_modelos_e5(monkeypatch):
    monkeypatch.setattr(configuracoes, "RAG_MODELO_EMBEDDING", "intfloat/multilingual-e5-base")
    assert configuracoes.prefixos_do_modelo() == ("query: ", "passage: ")
    monkeypatch.setattr(configuracoes, "RAG_MODELO_EMBEDDING",
                        "paraphrase-multilingual-MiniLM-L12-v2")
    assert configuracoes.prefixos_do_modelo() == ("", "")


# ===========================================================================
# 4. RECUPERACAO REAL (precisa do indice criado)
# ===========================================================================

# Cria a marca 'precisa_de_indice': pula o teste se o ChromaDB estiver vazio.
# O skipif e avaliado na coleta: sem indice, estes testes aparecem como pulados, nao como
# falha. Leem o indice real (dados/chroma) sem altera-lo.
precisa_de_indice = pytest.mark.skipif(
    not rag.indice_esta_pronto(),
    reason="índice vazio — execute antes: python scripts/indexar_conhecimento.py",
)


@precisa_de_indice
# Com o top-k padrao, a recuperacao devolve exatamente 5 trechos (RN05).
def test_recuperacao_devolve_cinco_trechos():
    trechos = rag.recuperar_trechos("O que é uma reserva de emergência?")
    assert len(trechos) == configuracoes.RAG_TOP_K


@precisa_de_indice
def test_trechos_vem_ordenados_do_mais_pertinente_para_o_menos():
    # A ordem e dada pela 'pontuacao' (na hibrida, a do RRF), que nem sempre
    # coincide com a ordem da similaridade do cosseno.
    trechos = rag.recuperar_trechos("Como organizar dívidas e juros?")
    pontuacoes = [trecho["pontuacao"] for trecho in trechos]
    assert pontuacoes == sorted(pontuacoes, reverse=True)
    assert [trecho["posicao"] for trecho in trechos] == [1, 2, 3, 4, 5]


@precisa_de_indice
def test_estrategia_semantica_continua_disponivel(monkeypatch):
    """O protocolo da primeira rodada precisa continuar reproduzivel."""
    monkeypatch.setattr(configuracoes, "RAG_ESTRATEGIA", "semantica")
    trechos = rag.recuperar_trechos("Como organizar dívidas e juros?")
    similaridades = [trecho["similaridade"] for trecho in trechos]
    assert len(trechos) == configuracoes.RAG_TOP_K
    assert similaridades == sorted(similaridades, reverse=True)


@precisa_de_indice
def test_cada_trecho_traz_todos_os_campos_exigidos():
    """O escopo exige texto, identificador, documento de origem e pontuação."""
    for trecho in rag.recuperar_trechos("O que é orçamento pessoal?"):
        assert trecho["texto"].strip()
        assert trecho["chunk_id"]
        assert trecho["documento"].endswith(".md")
        assert isinstance(trecho["similaridade"], float)
        assert -1.0 <= trecho["similaridade"] <= 1.0


@precisa_de_indice
def test_pergunta_sobre_reserva_recupera_o_documento_de_reserva():
    """Teste de sanidade: a pergunta mais direta possível deve acertar o documento."""
    trechos = rag.recuperar_trechos("O que é uma reserva de emergência?")
    documentos = [trecho["documento"] for trecho in trechos]
    assert "reserva_emergencia.md" in documentos


@precisa_de_indice
# Sanidade: a pergunta sobre juros traz o documento de endividamento em primeiro lugar.
def test_pergunta_sobre_juros_recupera_o_documento_de_endividamento():
    trechos = rag.recuperar_trechos("Qual a diferença entre juros simples e compostos?")
    assert trechos[0]["documento"] == "endividamento.md"


@precisa_de_indice
# O top_k passado na chamada prevalece sobre o configurado.
def test_top_k_menor_devolve_menos_trechos():
    assert len(rag.recuperar_trechos("orçamento", top_k=3)) == 3


@precisa_de_indice
def test_indice_tem_a_mesma_quantidade_de_chunks_da_base():
    """Se este teste falhar, o índice está desatualizado em relação aos .md."""
    assert rag.obter_colecao().count() == len(rag.preparar_chunks())
