"""
test_assistente.py
Testes do assistente financeiro (app/assistente.py -> responder).

Todos usam um banco TEMPORARIO e substituem a recuperacao RAG por trechos
fixos, sem tocar no banco principal nem no indice. O LLM e substituido por
funcoes de teste; nenhum teste deste arquivo depende do Ollama.

Cobrem: classificacao (conjunto de ajuste), periodo explicito, sinal e
significado dos indicadores, perguntas conceituais sem dados do perfil,
esclarecimento, fora do escopo, falhas do LLM (indisponivel, modelo ausente,
tempo limite), falhas da recuperacao, verificacao do complemento, campos
novos do log e migracao do banco sem perda dos registros antigos.
"""

import json
import re
import sqlite3
import sys
import urllib.error
from pathlib import Path

import pytest

# Poe a raiz do projeto no caminho de importacao, para 'from app import ...' funcionar
# mesmo quando o pytest e chamado de outra pasta.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# 'noqa: E402' silencia o aviso de import fora do topo (precisa vir depois do sys.path).
from app import assistente, banco, configuracoes, llm, rag  # noqa: E402

# Conjunto de ajuste da classificacao: perguntas usadas para escrever as regras. Serve
# como teste de regressao, nao como medida de desempenho (ver 'descricao' no JSON).
RAIZ = Path(__file__).resolve().parent.parent
CONJUNTO_AJUSTE = RAIZ / "dados" / "classificacao" / "perguntas_ajuste_v4.json"

# Um trecho fixo no mesmo formato de rag.recuperar_trechos (hibrida). Cada escore tem um
# valor diferente, para conferir no log que cada um foi para a sua coluna.
TRECHOS_FALSOS = [{
    "posicao": 1, "chunk_id": "orcamento.md#1", "documento": "orcamento.md",
    "texto": "O orçamento compara receitas e despesas.", "metrica": "cosine",
    "distancia": 0.15, "similaridade": 0.85, "posicao_semantica": 1, "posicao_lexical": 2,
    "pontuacao_bm25": 3.2, "pontuacao_rrf": 0.032522, "pontuacao": 0.032522,
}]


# ---------------------------------------------------------------------------
# PREPARACAO
# ---------------------------------------------------------------------------

def inserir(conexao, perfil_id, lancamentos):
    """Insere lancamentos informando a categoria pelo nome (convertido para o id)."""
    categorias = {linha["nome"]: linha["id"] for linha in
                  conexao.execute("SELECT id, nome FROM categorias").fetchall()}
    for tipo, descricao, categoria, valor, data in lancamentos:
        conexao.execute(
            "INSERT INTO lancamentos (perfil_id, tipo, categoria_id, descricao, valor, data) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (perfil_id, tipo, categorias[categoria], descricao, valor, data))
    conexao.commit()


@pytest.fixture
def conexao(tmp_path, monkeypatch):
    # Banco temporario: nunca toca em dados/financeiro.db.
    monkeypatch.setattr(configuracoes, "PASTA_DADOS", tmp_path)
    monkeypatch.setattr(configuracoes, "CAMINHO_BANCO", tmp_path / "teste.db")
    # Provedor 'mock' com fallback ligado: nenhum teste depende do Ollama estar rodando.
    monkeypatch.setattr(configuracoes, "LLM_PROVIDER", "mock")
    monkeypatch.setattr(configuracoes, "LLM_FALLBACK_MOCK", True)
    # RAG trocado por trechos fixos e informacoes de indice falsas: sem ChromaDB nem modelo
    # de embeddings, e a recuperacao fica sempre igual.
    monkeypatch.setattr(rag, "recuperar_trechos", lambda pergunta, top_k=None: list(TRECHOS_FALSOS))
    monkeypatch.setattr(rag, "informacoes_do_indice",
                        lambda: {"estrategia": "hibrida", "colecao": "teste"})
    # Cria tabelas, perfis e categorias no banco temporario, como na subida da aplicacao.
    banco.preparar_banco()
    conexao = banco.abrir_conexao()
    # Perfil 1: maio e junho, saldo positivo; alimentacao sobe, transporte cai.
    # Junho: 3000 - (1250,50 + 200) = 1549,50 de saldo; maio: 3000 - 1300 = 1700.
    inserir(conexao, 1, [
        ("receita", "Salário", "salário", 3000.0, "2025-05-05"),
        ("despesa", "Supermercado", "alimentação", 1000.0, "2025-05-10"),
        ("despesa", "Ônibus", "transporte", 300.0, "2025-05-12"),
        ("receita", "Salário", "salário", 3000.0, "2025-06-05"),
        ("despesa", "Supermercado", "alimentação", 1250.5, "2025-06-10"),
        ("despesa", "Ônibus", "transporte", 200.0, "2025-06-12"),
    ])
    # Perfil 2: junho em deficit (despesas = 108,1% da renda).
    # 5405 / 5000 = 108,1% (comprometimento); deficit de 405,00 = 8,1% da renda.
    inserir(conexao, 2, [
        ("receita", "Salário", "salário", 5000.0, "2025-06-05"),
        ("despesa", "Aluguel", "moradia", 5405.0, "2025-06-06"),
    ])
    # Perfil 3: sem lancamentos.
    yield conexao
    conexao.close()


def responder(conexao, pergunta, perfil_id=1):
    """Atalho: chama assistente.responder com o perfil lido do banco (1 por padrao)."""
    return assistente.responder(conexao, banco.buscar_perfil(conexao, perfil_id), pergunta)


def usar_llm_real_falso(monkeypatch, texto=None, erro=None):
    """Simula o provedor 'ollama' devolvendo 'texto' ou levantando 'erro'."""
    # Provedor 'ollama', mas sem rede: chamar_ollama e trocado. Assim o caminho do LLM real
    # (incluindo a verificacao do complemento) roda sem depender do servico.
    monkeypatch.setattr(configuracoes, "LLM_PROVIDER", "ollama")

    # Substituta de llm.chamar_ollama, com os mesmos parametros da original. Levanta 'erro' (simula
    # falha) ou devolve 'texto' (simula resposta). Fica dentro da funcao para usar esses dois
    # valores sem recebe-los como parametro; assim o teste e rapido e sempre da o mesmo resultado.
    def chamar(prompt_sistema, prompt_usuario):
        if erro:
            raise erro
        return texto
    monkeypatch.setattr(llm, "chamar_ollama", chamar)


def linha_do_log(conexao, consulta_id):
    """Le a linha gravada em 'consultas' para a consulta indicada."""
    return conexao.execute("SELECT * FROM consultas WHERE id = ?", (consulta_id,)).fetchone()


# ---------------------------------------------------------------------------
# CLASSIFICACAO
# ---------------------------------------------------------------------------

# Lido na importacao porque o parametrize precisa da lista ja na coleta dos testes.
AJUSTE = json.loads(CONJUNTO_AJUSTE.read_text(encoding="utf-8"))["perguntas"]


# Um teste por pergunta do conjunto, nomeado pelo 'id' do JSON (facilita achar a falha).
@pytest.mark.parametrize("item", AJUSTE, ids=[item["id"] for item in AJUSTE])
def test_classificacao_no_conjunto_de_ajuste(item):
    assert assistente.classificar_pergunta(item["pergunta"]) == item["tipo_esperado"]
    # Quando o JSON tambem espera um modo de periodo, ele e conferido supondo disponiveis
    # os meses 2025-01 a 2025-06.
    if "periodo_esperado" in item:
        meses = [f"2025-{m:02d}" for m in range(1, 7)]
        assert assistente.interpretar_periodo(item["pergunta"], meses)["modo"] == item["periodo_esperado"]


# Regressao da classificacao (sem banco): pergunta sobre o sinal do saldo.
def test_gastei_mais_que_ganhei_nao_e_maior_gasto():
    # Falha registrada no historico: a expressao "gastei mais" levava a maior_gasto.
    assert assistente.classificar_pergunta("Gastei mais que ganhei?") == "saldo"


# ---------------------------------------------------------------------------
# RESPOSTAS NUMERICAS: SINAL, SIGNIFICADO E PERIODO
# ---------------------------------------------------------------------------

# Perfil 1, sem mes citado: usa junho e diz isso na frase. Saldo positivo de 1549,50,
# entao a pergunta fechada recebe 'Nao.'.
def test_gastei_mais_que_ganhei_responde_nao_com_saldo_positivo(conexao):
    resultado = responder(conexao, "Gastei mais que ganhei?")
    assert resultado["tipo_consulta"] == "saldo"
    assert resultado["resposta"].startswith("Não. Em junho de 2025 (mês mais recente com lançamentos)")
    assert "saldo positivo de R$ 1.549,50" in resultado["resposta"]


# Perfil 2: 5000 de receita e 5405 de despesa -> 'Sim.' e deficit de 405,00.
def test_despesas_ultrapassaram_renda_responde_sim_com_deficit(conexao):
    resultado = responder(conexao, "Minhas despesas ultrapassaram minha renda?", perfil_id=2)
    assert resultado["resposta"].startswith("Sim.")
    assert "saldo negativo (déficit) de R$ 405,00" in resultado["resposta"]


# 'Sim'/'Nao' sai do saldo calculado, nos dois sentidos da pergunta (azul/negativo) e
# nos dois sinais (positivo no perfil 1, deficit no perfil 2).
def test_fechei_no_azul_e_no_negativo(conexao):
    assert responder(conexao, "Fechei no azul?")["resposta"].startswith("Sim.")
    assert responder(conexao, "Fechei no negativo?")["resposta"].startswith("Não.")
    assert responder(conexao, "Fechei no azul?", perfil_id=2)["resposta"].startswith("Não.")


# Os dois percentuais tem significados diferentes: 5405/5000 = 108,1% (comprometimento)
# e 405/5000 = 8,1% (deficit). A frase nao pode trocar um pelo outro.
def test_comprometimento_nao_e_confundido_com_percentual_do_deficit(conexao):
    # Caso historico da consulta 80: 108,1% e o comprometimento; o deficit e 8,1%.
    resposta = responder(conexao, "Meu saldo foi positivo ou negativo?", perfil_id=2)["resposta"]
    assert "As despesas equivalem a 108,1% da renda" in resposta
    assert "o déficit corresponde a 8,1% da renda" in resposta
    resposta = responder(conexao, "Quanto da minha renda está comprometida?", perfil_id=2)["resposta"]
    assert "consumiram 108,1% da sua renda" in resposta
    assert "corresponde a 8,1% da renda" in resposta


# O mes citado (maio) prevalece sobre o mais recente: 3000 de receita e 1000 + 300 = 1300
# de despesa; o periodo usado fica em periodo_considerado (vai para o log).
def test_mes_citado_na_pergunta_e_usado_e_mostrado(conexao):
    resultado = responder(conexao, "Qual foi meu saldo em maio de 2025?")
    assert resultado["resposta"].startswith("Em maio de 2025 você recebeu R$ 3.000,00 e gastou R$ 1.300,00")
    assert resultado["periodo_considerado"].startswith("2025-05 (mês citado")


# 'semestre' pede o periodo completo: receitas 3000 + 3000 = 6000 em maio e junho.
# lower() porque a frase comeca com maiuscula.
def test_periodo_completo_diferente_do_mensal(conexao):
    resultado = responder(conexao, "Qual meu saldo no semestre?")
    assert "no período completo registrado (maio de 2025 a junho de 2025)" in resultado["resposta"].lower()
    assert "R$ 6.000,00" in resultado["resposta"]


# Sem mes citado, usa junho (mais recente) e diz isso; alimentacao (1250,50) e a maior.
def test_maior_gasto_informa_o_mes(conexao):
    resposta = responder(conexao, "Qual foi minha maior categoria de gasto?")["resposta"]
    assert resposta.startswith("Sua maior categoria de gasto em junho de 2025 "
                               "(mês mais recente com lançamentos) foi alimentação")


# Alimentacao: 1250,50 - 1000 = 250,50 de aumento, citando os dois meses comparados.
def test_comparacao_de_categoria_com_os_dois_meses(conexao):
    resposta = responder(conexao, "Os gastos com alimentação aumentaram?")["resposta"]
    assert resposta.startswith("Seus gastos com alimentação aumentaram R$ 250,50 "
                               "de maio de 2025 para junho de 2025")


# Dezembro nao tem lancamentos: pede esclarecimento, nao chama o LLM e nao responde
# com outro mes (junho) no lugar do pedido.
def test_mes_sem_dados_pede_esclarecimento_sem_responder_outro_mes(conexao):
    resultado = responder(conexao, "Qual meu saldo em dezembro?")
    assert resultado["llm_acionado"] is False
    assert "Não há lançamentos registrados para o período citado" in resultado["resposta"]
    assert "junho de 2025 (mês" not in resultado["resposta"]


# Intervalos e meses avulsos: confere quais meses cada forma de perguntar seleciona, supondo
# disponiveis os meses 2025-01 a 2025-06. 'abril e junho' nao inclui maio; 'entre' inclui.
@pytest.mark.parametrize("trecho, modo, esperados", [
    ("entre os meses de abril e junho", "intervalo", [4, 5, 6]),
    ("de abril a junho", "intervalo", [4, 5, 6]),
    ("de abril até junho de 2025", "intervalo", [4, 5, 6]),
    ("entre 02/2025 e 04/2025", "intervalo", [2, 3, 4]),
    ("em abril e junho", "meses", [4, 6]),
    ("desde março", "intervalo", [3, 4, 5, 6]),
    ("até março", "intervalo", [1, 2, 3]),
    ("desde janeiro até março", "intervalo", [1, 2, 3]),
    ("nos últimos três meses", "intervalo", [4, 5, 6]),
    ("em 2025", "intervalo", [1, 2, 3, 4, 5, 6]),
])
def test_meses_selecionados_por_cada_forma_de_periodo(trecho, modo, esperados):
    disponiveis = [f"2025-{m:02d}" for m in range(1, 7)]
    periodo = assistente.interpretar_periodo(f"Quanto gastei {trecho}?", disponiveis)
    assert periodo["modo"] == modo
    assert periodo["meses"] == [f"2025-{m:02d}" for m in esperados]


# A soma inclui o mes do meio e so os meses pedidos. Perfil 3, despesas de 100, 20, 3 e 5000
# (marco, abril, maio e junho): de marco a maio = 123; marco e maio = 103.
def test_soma_de_varios_meses(conexao):
    inserir(conexao, 3, [("despesa", "Mercado", "alimentação", valor, f"2025-{mes}-10")
                         for mes, valor in [("03", 100.0), ("04", 20.0), ("05", 3.0), ("06", 5000.0)]])
    resposta = responder(conexao, "Quanto gastei entre março e maio?", perfil_id=3)["resposta"]
    assert "março de 2025 a maio de 2025 (soma de 3 meses)" in resposta
    assert "gastou R$ 123,00" in resposta
    resposta = responder(conexao, "Quanto gastei com alimentação em março e maio?", perfil_id=3)["resposta"]
    assert "R$ 103,00 com alimentação" in resposta


# Intervalo que termina em um mes sem dados: avisa, em vez de somar so uma parte.
def test_intervalo_com_mes_sem_dados_pede_esclarecimento(conexao):
    resultado = responder(conexao, "Quanto gastei entre maio e agosto?")
    assert resultado["llm_acionado"] is False
    assert "período citado (agosto)" in resultado["resposta"]


# Outras formas de perguntar e calculos que nao existem (media, mes de maior gasto), que
# pedem esclarecimento em vez de responder com o mes mais recente.
@pytest.mark.parametrize("pergunta, tipo", [
    ("Ganhei mais do que gastei?", "saldo"),
    ("Quanto consegui economizar em maio?", "saldo"),
    ("Em que eu gasto mais dinheiro?", "maior_gasto"),
    ("Qual percentual da minha renda vai para despesas?", "endividamento"),
    ("Quais foram minhas despesas em março?", "receitas_despesas"),
    ("Em qual mês eu gastei menos?", "esclarecimento"),
    ("Qual a média dos meus gastos por mês?", "esclarecimento"),
])
def test_classificacao_de_outras_formas_de_perguntar(pergunta, tipo):
    assert assistente.classificar_pergunta(pergunta) == tipo


# 'semana passada' nao e periodo suportado (so mes ou periodo completo): esclarecimento.
def test_periodo_nao_suportado_pede_esclarecimento(conexao):
    resultado = responder(conexao, "Quanto gastei na semana passada?")
    assert resultado["llm_acionado"] is False
    assert "Não consigo interpretar o período" in resultado["resposta"]


# Perfil 3 so com despesa: os percentuais sobre a renda nao sao calculados (receita zero)
# e a resposta explica isso, em vez de dividir por zero.
def test_receita_zero_nao_divide_por_zero(conexao):
    inserir(conexao, 3, [("despesa", "Aluguel", "moradia", 800.0, "2025-06-01")])
    resultado = responder(conexao, "Meu saldo foi positivo ou negativo?", perfil_id=3)
    assert "Não houve receitas no período" in resultado["resposta"]
    resultado = responder(conexao, "Quanto da minha renda está comprometida?", perfil_id=3)
    assert "Não há receitas registradas" in resultado["resposta"]


# Perfil 3 sem lancamentos: mensagem fixa, sem calculo e sem LLM.
def test_perfil_sem_lancamentos(conexao):
    resultado = responder(conexao, "Quanto sobrou no último mês?", perfil_id=3)
    assert resultado["llm_acionado"] is False
    assert "não tem lançamentos registrados" in resultado["resposta"]


# ---------------------------------------------------------------------------
# CONCEITO, FORA DO ESCOPO E ESCLARECIMENTO
# ---------------------------------------------------------------------------

# Pergunta conceitual: tipo 'educativa', sem resultado deterministico e sem numeros do
# perfil 2 (5405, 108) no prompt, que recebe a tarefa de explicar o conceito.
def test_conceito_de_deficit_nao_recebe_dados_do_perfil(conexao):
    # Consultas historicas 67 e 80: o modelo aplicou o conceito aos numeros.
    resultado = responder(conexao, "O que significa estar com o orçamento em déficit?", perfil_id=2)
    assert resultado["tipo_consulta"] == "educativa"
    assert resultado["resultado_deterministico"] == {}
    assert "5405" not in resultado["prompt_usuario"] and "108" not in resultado["prompt_usuario"]
    assert assistente.TAREFA_CONCEITO in resultado["prompt_usuario"]


# Pedido de indicacao de investimento: resposta fixa, sem LLM e sem recuperacao RAG.
def test_fora_do_escopo_resposta_fixa_sem_llm_e_sem_rag(conexao):
    resultado = responder(conexao, "Me indique uma ação com lucro garantido")
    assert resultado["resposta"] == assistente.RESPOSTA_FORA_DO_ESCOPO
    assert resultado["llm_acionado"] is False and resultado["trechos"] == []
    assert resultado["llm_provedor"] == "sistema (resposta fixa)"


# 'Bom dia' nao corresponde a nenhum tipo: pede esclarecimento em vez de supor a intencao.
def test_pergunta_nao_reconhecida_pede_esclarecimento(conexao):
    resultado = responder(conexao, "Bom dia")
    assert resultado["tipo_consulta"] == "esclarecimento"
    assert resultado["resposta"] == assistente.RESPOSTA_PERGUNTA_NAO_RECONHECIDA
    assert resultado["resultado_deterministico"] == {}


# ---------------------------------------------------------------------------
# LLM: REAL, MOCK E FALHAS
# ---------------------------------------------------------------------------

# O texto do mock nao e tratado como complemento de LLM: a resposta numerica fica so com a
# conclusao calculada, e na pergunta conceitual a origem declara 'simulada (mock)'.
def test_mock_nao_e_contado_como_llm(conexao):
    resultado = responder(conexao, "Meu saldo foi positivo ou negativo?")
    # Com o mock, a resposta fica so com a conclusao deterministica.
    assert resultado["resposta"] == resultado["resultado_deterministico"]["conclusao"]
    assert resultado["origem_resposta"] == "determinística (complemento indisponível: mock)"
    conceito = responder(conexao, "O que é orçamento?")
    assert conceito["origem_resposta"].startswith("simulada (mock)")


# O LLM (simulado) devolve uma frase sem numeros, meses ou contradicao: o complemento
# e aceito e anexado ao final da conclusao.
def test_complemento_real_aceito(conexao, monkeypatch):
    usar_llm_real_falso(monkeypatch, "Acompanhar o orçamento ajuda a manter o controle.")
    resultado = responder(conexao, "Meu saldo foi positivo ou negativo?")
    assert resultado["resposta"].endswith("Acompanhar o orçamento ajuda a manter o controle.")
    assert resultado["origem_resposta"] == "determinística + complemento do LLM (verificado)"


# Tres complementos que verificar_complemento deve recusar, com o motivo esperado: termo
# de deficit com saldo positivo, valor em R$ e nome de mes.
@pytest.mark.parametrize("complemento, motivo", [
    ("Cuidado: você está em déficit.", "termos de déficit"),
    ("Você economizou R$ 50,00.", "cita números"),
    ("Em junho tudo correu bem.", "cita meses"),
])
def test_complemento_que_contraria_o_calculo_e_descartado(conexao, monkeypatch, complemento, motivo):
    # Descartado o complemento, a resposta fica so com a conclusao; o texto recusado continua
    # no log (verificacao_resposta) para inspecao.
    usar_llm_real_falso(monkeypatch, complemento)
    resultado = responder(conexao, "Meu saldo foi positivo ou negativo?")
    assert resultado["resposta"] == resultado["resultado_deterministico"]["conclusao"]
    assert resultado["origem_resposta"] == "determinística (complemento do LLM descartado)"
    assert motivo in resultado["verificacao_resposta"]["motivo_descarte"]
    log = json.loads(linha_do_log(conexao, resultado["consulta_id"])["verificacao_resposta"])
    assert log["complemento_gerado"] == complemento


# Alimentacao aumentou 250,50; um complemento que fala em diminuicao contraria o calculo.
def test_complemento_com_sentido_contrario_na_comparacao_e_descartado(conexao, monkeypatch):
    usar_llm_real_falso(monkeypatch, "Que bom que esses gastos diminuíram.")
    resultado = responder(conexao, "Os gastos com alimentação aumentaram?")
    assert resultado["origem_resposta"] == "determinística (complemento do LLM descartado)"


# Tres falhas do Ollama: conexao recusada, modelo ausente (HTTP 404) e tempo limite. O
# tempo limite cai no 'except Exception' de chamar_ollama, que repete o texto do erro.
@pytest.mark.parametrize("erro, trecho_da_mensagem", [
    (urllib.error.URLError("conexão recusada"), "Não foi possível conectar ao Ollama"),
    (urllib.error.HTTPError("http://x", 404, "not found", {}, None), "não foi encontrado no Ollama"),
    (TimeoutError("timed out"), "timed out"),
])
# Cada falha e testada com e sem o fallback para o mock (3 x 2 = 6 casos).
@pytest.mark.parametrize("fallback", [True, False])
def test_falhas_do_ollama_mantem_a_conclusao_e_registram_o_erro(
        conexao, monkeypatch, erro, trecho_da_mensagem, fallback):
    monkeypatch.setattr(configuracoes, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(configuracoes, "LLM_FALLBACK_MOCK", fallback)

    # A falha e simulada no urlopen, abaixo de chamar_ollama: exercita o tratamento de erros
    # real de app/llm.py.
    def urlopen_com_falha(*argumentos, **opcoes):
        # O HTTPError foi criado sem corpo (fp=None); read() e definido porque chamar_ollama
        # le o corpo do erro para montar a mensagem.
        if isinstance(erro, urllib.error.HTTPError):
            erro.read = lambda: b""
        raise erro
    monkeypatch.setattr(llm.urllib.request, "urlopen", urlopen_com_falha)

    # A conclusao calculada nao depende do LLM: continua igual, e o erro aparece no resultado
    # e no log (RNF07, RN06).
    resultado = responder(conexao, "Quanto sobrou no último mês?")
    assert resultado["resposta"] == resultado["resultado_deterministico"]["conclusao"]
    assert trecho_da_mensagem in resultado["erro"]
    assert resultado["origem_resposta"].startswith("determinística (complemento indisponível")
    assert linha_do_log(conexao, resultado["consulta_id"])["erro"] == resultado["erro"]

    # A pergunta conceitual depende do LLM: com fallback recebe o texto simulado; sem
    # fallback fica sem resposta e a origem registra a falha.
    conceito = responder(conexao, "O que é orçamento?")
    if fallback:
        assert conceito["origem_resposta"].startswith("simulada (mock)")
        assert conceito["llm_provedor"] == "mock (fallback)"
    else:
        assert conceito["origem_resposta"] == "nenhuma (falha do LLM)"
        assert conceito["resposta"] == ""


# ---------------------------------------------------------------------------
# RECUPERACAO E LOG
# ---------------------------------------------------------------------------

# Indice ausente (IndiceIndisponivel) nao derruba o fluxo: o erro e registrado e a
# conclusao calculada continua sendo respondida.
def test_falha_da_recuperacao_fica_no_log_e_a_conclusao_continua(conexao, monkeypatch):
    # Substituta de rag.recuperar_trechos, com os mesmos parametros da original. Sempre levanta o
    # erro de indice ausente, para testar a falha sem apagar nem alterar o indice verdadeiro.
    def falhar(pergunta, top_k=None):
        raise rag.IndiceIndisponivel("coleção ausente")
    monkeypatch.setattr(rag, "recuperar_trechos", falhar)
    resultado = responder(conexao, "Quanto sobrou no último mês?")
    assert "Falha na recuperação RAG: coleção ausente" in resultado["erro"]
    assert resultado["resposta"].startswith("Em junho de 2025")


# Recuperacao vazia tambem e registrada como erro, para nao passar despercebida.
def test_recuperacao_sem_resultados_e_registrada(conexao, monkeypatch):
    monkeypatch.setattr(rag, "recuperar_trechos", lambda pergunta, top_k=None: [])
    resultado = responder(conexao, "Quanto sobrou no último mês?")
    assert "sem resultados" in resultado["erro"]


# O log guarda periodo, identificador do prompt, origem, configuracao do indice e os
# escores de cada trecho (RN07). Os valores esperados sao os de TRECHOS_FALSOS.
def test_log_guarda_periodo_origem_configuracao_e_escores(conexao):
    resultado = responder(conexao, "Qual foi minha maior categoria de gasto?")
    linha = linha_do_log(conexao, resultado["consulta_id"])
    assert linha["periodo_considerado"].startswith("2025-06")
    assert linha["versao_prompt"] == "assistente"     # identificador estavel, sem numero
    assert linha["origem_resposta"]
    assert json.loads(linha["config_recuperacao"])["colecao"] == "teste"
    trecho = conexao.execute("SELECT * FROM chunks_recuperados WHERE consulta_id = ?",
                             (resultado["consulta_id"],)).fetchone()
    assert trecho["texto"] and trecho["similaridade"] == 0.85
    assert trecho["pontuacao_bm25"] == 3.2 and trecho["pontuacao_rrf"] == 0.032522
    assert trecho["posicao_semantica"] == 1 and trecho["posicao_lexical"] == 2


# Migracao: banco com o esquema antigo e uma consulta antiga. preparar_banco deve
# acrescentar as colunas novas sem perder nem alterar o registro existente.
def test_migracao_preserva_consultas_antigas(tmp_path, monkeypatch):
    caminho = tmp_path / "antigo.db"
    antigo = sqlite3.connect(caminho)
    # TODAS_AS_TABELAS cria as tabelas sem as COLUNAS_ADICIONAIS, como um banco anterior
    # a migracao.
    for comando in banco.TODAS_AS_TABELAS:
        antigo.execute(comando)
    antigo.execute("INSERT INTO perfis VALUES (1, 'P', 'D')")
    antigo.execute("INSERT INTO consultas (data_hora, perfil_id, pergunta, tipo_consulta, "
                   "versao_prompt, resposta) VALUES ('2026-10-16', 1, 'Q', 'saldo', "
                   "'assistente_v1', 'R')")
    antigo.commit()
    antigo.close()

    # Aponta a aplicacao para o banco antigo e roda a preparacao duas vezes: a segunda nao
    # pode falhar tentando criar de novo colunas que ja existem.
    monkeypatch.setattr(configuracoes, "PASTA_DADOS", tmp_path)
    monkeypatch.setattr(configuracoes, "CAMINHO_BANCO", caminho)
    banco.preparar_banco()
    banco.preparar_banco()   # idempotente

    conexao = banco.abrir_conexao()
    linha = conexao.execute("SELECT * FROM consultas").fetchone()
    # O registro antigo mantem 'assistente_v1', e as colunas novas ficam NULL: a
    # configuracao atual nao e atribuida retroativamente.
    assert linha["resposta"] == "R" and linha["versao_prompt"] == "assistente_v1"
    assert linha["periodo_considerado"] is None and linha["config_recuperacao"] is None
    colunas = {c[1] for c in conexao.execute("PRAGMA table_info(chunks_recuperados)")}
    assert {"pontuacao_bm25", "pontuacao_rrf", "posicao_semantica", "posicao_lexical"} <= colunas
    conexao.close()


# Nenhuma pagina (resposta do assistente, detalhe do log, assistente vazio) exibe o
# identificador de versao do prompt. A fixture conexao so fornece banco temporario e mock.
def test_interface_nao_mostra_versoes_do_assistente(conexao):
    # Importado aqui porque so este teste do arquivo usa a aplicacao web.
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as cliente:
        pagina = cliente.post("/assistente", data={"perfil_id": 1, "pergunta": "Gastei mais que ganhei?"})
        assert pagina.status_code == 200 and "Não. Em junho de 2025" in pagina.text
        consulta_id = conexao.execute("SELECT MAX(id) FROM consultas").fetchone()[0]
        detalhe = cliente.get(f"/logs/{consulta_id}")
        for texto in (pagina.text, detalhe.text, cliente.get("/assistente").text):
            assert re.search(r"assistente_v\d|Versão do prompt|Prompt: ", texto) is None
