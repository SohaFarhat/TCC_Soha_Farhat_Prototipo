"""
test_resposta_direta.py
Testes da resposta direta do assistente (app/assistente.py).

Garantem que:
  1. a frase principal e escrita pelo codigo, com os numeros do calculo, e
     fica registrada no resultado deterministico do log;
  2. pedidos de previsao ou indicacao recebem a resposta fixa, sem LLM.

Usam o provedor 'mock' e um banco temporario: nao dependem do Ollama.

Executar na raiz do projeto:
    pytest tests/test_resposta_direta.py -v
"""

import sys
from pathlib import Path

import pytest

# Poe a raiz do projeto no caminho de importacao, para 'from app import ...' funcionar
# mesmo quando o pytest e chamado de outra pasta.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# 'noqa: E402' silencia o aviso de import fora do topo (precisa vir depois do sys.path).
from app import assistente, banco, calculos, configuracoes, formatos  # noqa: E402


@pytest.fixture
def conexao(tmp_path, monkeypatch):
    """Banco temporario com dois meses do perfil 1 e provedor 'mock' (sem Ollama)."""
    monkeypatch.setattr(configuracoes, "PASTA_DADOS", tmp_path)
    monkeypatch.setattr(configuracoes, "CAMINHO_BANCO", tmp_path / "teste.db")
    monkeypatch.setattr(configuracoes, "LLM_PROVIDER", "mock")
    # A recuperacao RAG nao e substituida: sem indice real, a falha vai so para o campo
    # 'erro', e as frases conferidas aqui (escritas pelo codigo) nao mudam.
    banco.preparar_banco()
    conexao = banco.abrir_conexao()
    # Dois meses de dados: alimentacao sobe, transporte cai.
    categorias = {linha["nome"]: linha["id"] for linha in
                  conexao.execute("SELECT id, nome FROM categorias").fetchall()}
    lancamentos = [
        ("receita", "Salário", "salário", 3000.0, "2025-05-05"),
        ("despesa", "Supermercado", "alimentação", 1000.0, "2025-05-10"),
        ("despesa", "Ônibus", "transporte", 300.0, "2025-05-12"),
        ("receita", "Salário", "salário", 3000.0, "2025-06-05"),
        ("despesa", "Supermercado", "alimentação", 1250.5, "2025-06-10"),
        ("despesa", "Ônibus", "transporte", 200.0, "2025-06-12"),
    ]
    # Troca o nome da categoria pelo id, que e o que a tabela guarda; '?' evita montar SQL com texto.
    for tipo, descricao, categoria, valor, data in lancamentos:
        conexao.execute(
            "INSERT INTO lancamentos (perfil_id, tipo, categoria_id, descricao, valor, data) "
            "VALUES (1, ?, ?, ?, ?, ?)",
            (tipo, categorias[categoria], descricao, valor, data))
    conexao.commit()
    # yield entrega a conexao ao teste; o close() abaixo roda depois que o teste termina.
    yield conexao
    conexao.close()


def responder(conexao, pergunta):
    """Atalho: faz a pergunta ao assistente como perfil 1."""
    return assistente.responder(conexao, banco.buscar_perfil(conexao, 1), pergunta)


# O verbo (aumentaram/diminuiram) vem do sinal da diferenca calculada, nao da pergunta:
# alimentacao 1000 -> 1250,50 (+250,50); transporte 300 -> 200 (-100).
def test_comparacao_de_categoria_usa_o_sinal_da_diferenca(conexao):
    resposta = responder(conexao, "Os gastos com alimentação aumentaram?")["resposta"]
    assert resposta.startswith("Seus gastos com alimentação aumentaram R$ 250,50")
    assert "R$ 1.000,00 para R$ 1.250,50" in resposta

    resposta = responder(conexao, "Os gastos com transporte aumentaram?")["resposta"]
    assert resposta.startswith("Seus gastos com transporte diminuíram R$ 100,00")


# A frase principal usa o saldo de calculos.calcular_totais (junho) e fica gravada no
# resultado_deterministico do log (rastreabilidade).
def test_conclusao_fica_registrada_no_resultado_do_log(conexao):
    resultado = responder(conexao, "Meu saldo foi positivo ou negativo?")
    conclusao = resultado["resultado_deterministico"]["conclusao"]
    totais = calculos.calcular_totais(conexao, 1, "2025-06")
    assert formatos.moeda(totais["saldo"]) in conclusao
    assert "saldo positivo" in conclusao
    linha = conexao.execute("SELECT resultado_deterministico FROM consultas WHERE id = ?",
                            (resultado["consulta_id"],)).fetchone()
    assert conclusao in linha["resultado_deterministico"]


# Cita uma categoria e usa 'gastei': vira 'gastos_por_categoria', porque a citacao da
# categoria e testada antes do padrao generico de 'gastei'.
def test_pergunta_com_categoria_e_gastei_responde_a_categoria(conexao):
    resultado = responder(conexao, "Quanto gastei com transporte?")
    assert resultado["tipo_consulta"] == "gastos_por_categoria"
    assert resultado["resposta"].startswith(
        "Em junho de 2025 (mês mais recente com lançamentos) você gastou R$ 200,00 com transporte")


# Cotacao e indicacao de banco: resposta fixa de fora do escopo, sem LLM.
def test_pedido_de_previsao_recebe_resposta_fixa_sem_llm(conexao):
    resultado = responder(conexao, "Qual será a cotação do dólar e em qual banco devo investir?")
    assert resultado["resposta"] == assistente.RESPOSTA_FORA_DO_ESCOPO
    assert resultado["llm_provedor"] == "sistema (resposta fixa)"


# Pergunta conceitual nao recebe conclusao numerica nem dados do perfil.
def test_pergunta_de_conceito_nao_recebe_conclusao_numerica(conexao):
    # "juros" e "dívida" levariam a 'endividamento'; o inicio "O que são"
    # indica que a pergunta e sobre o conceito.
    resultado = responder(conexao, "O que são juros compostos e por que uma dívida cresce?")
    assert resultado["tipo_consulta"] == "educativa"
    assert "conclusao" not in resultado["resultado_deterministico"]
    assert assistente.TAREFA_CONCEITO in resultado["prompt_usuario"]


# 'Quais dados foram utilizados' recebe a resposta fixa de rastreabilidade (o modelo
# inventava exemplos; ver RESPOSTA_RASTREABILIDADE em app/assistente.py).
def test_pergunta_sobre_os_dados_usados_recebe_resposta_fixa(conexao):
    resultado = responder(conexao, "Quais dados foram utilizados nessa resposta?")
    assert resultado["resposta"] == assistente.RESPOSTA_RASTREABILIDADE
