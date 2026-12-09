"""
test_logs.py
Testes das telas de logs e da navegacao depois da retirada da validacao.

Garantem que:
  1. a lista e o detalhe do log continuam mostrando tudo o que permite
     reconstituir a resposta (pergunta, perfil, calculo, trechos, parametros,
     tempo, erro e resposta);
  2. o log de uma consulta antiga mostra o texto do prompt gravado nela
     (app/prompts/historico/), e nao o prompt atual, sem exibir o
     identificador do prompt;
  3. a pagina /validacao e o formulario da rubrica nao existem mais, e a
     navegacao tem apenas as quatro abas do prototipo.

Executar na raiz do projeto:
    pytest tests/test_logs.py -v
"""

import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Poe a raiz do projeto no caminho de importacao, para 'from app import ...' funcionar
# mesmo quando o pytest e chamado de outra pasta.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# 'noqa: E402' silencia o aviso de import fora do topo (precisa vir depois do sys.path).
from app import configuracoes, logs  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def caminho_banco(tmp_path, monkeypatch):
    """Aponta a aplicacao para um banco vazio em pasta temporaria (nao toca em dados/)."""
    caminho = tmp_path / "financeiro_teste.db"
    monkeypatch.setattr(configuracoes, "PASTA_DADOS", tmp_path)
    monkeypatch.setattr(configuracoes, "CAMINHO_BANCO", caminho)
    return caminho


@pytest.fixture
def cliente_e_log(caminho_banco):
    """Sobe a aplicacao e grava um log como os do historico (prompt antigo)."""
    with TestClient(app) as cliente:
        conexao = sqlite3.connect(caminho_banco)
        conexao.row_factory = sqlite3.Row
        # Grava direto por logs.registrar_consulta, com versao_prompt 'assistente_v1', para ter
        # uma consulta 'antiga' sem passar pelo assistente nem pelo LLM.
        consulta_id = logs.registrar_consulta(
            conexao, perfil_id=1, pergunta="Meu saldo foi positivo?",
            tipo_consulta="saldo", calculo_executado="calcular_totais",
            resultado_deterministico={"saldo": 100.0},
            versao_prompt="assistente_v1", llm_provedor="ollama",
            llm_modelo="llama3.2", llm_temperatura=0.2, top_k=5,
            trechos=[], resposta="Seu saldo foi positivo.", tempo_resposta=1.0,
        )
        conexao.close()
        yield cliente, consulta_id


# RF16: a lista mostra a pergunta e o link para o detalhe, sem a coluna 'Rubrica'
# (a avaliacao por notas foi retirada do prototipo).
def test_lista_de_logs_sem_coluna_de_rubrica(cliente_e_log):
    cliente, consulta_id = cliente_e_log
    pagina = cliente.get("/logs")
    assert pagina.status_code == 200
    assert "Meu saldo foi positivo?" in pagina.text
    assert f'href="/logs/{consulta_id}?perfil=1"' in pagina.text
    assert "Rubrica" not in pagina.text


def test_logs_seguem_o_perfil_do_topo(cliente_e_log):
    """A lista e os indicadores mostram so o perfil escolhido no topo."""
    cliente, _ = cliente_e_log
    pagina = cliente.get("/logs?perfil=2")
    assert pagina.status_code == 200
    # O log e do perfil 1, entao nao aparece na lista do perfil 2; e a pagina nao tem mais
    # filtro de perfil proprio (o seletor do topo e o unico).
    assert "Meu saldo foi positivo?" not in pagina.text
    assert 'name="filtro_perfil"' not in pagina.text


# Trocar o perfil no topo enquanto ve um log de outro perfil volta para a lista desse perfil.
def test_trocar_perfil_no_detalhe_volta_para_a_lista(cliente_e_log):
    cliente, consulta_id = cliente_e_log
    resposta = cliente.get(f"/logs/{consulta_id}?perfil=2", follow_redirects=False)
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/logs?perfil=2"


# O detalhe mostra o necessario para reconstituir a resposta (RN07: pergunta, resposta,
# calculo, modelo, trechos, erros) e nao tem mais o formulario de avaliacao.
def test_detalhe_do_log_sem_formulario_de_avaliacao(cliente_e_log):
    cliente, consulta_id = cliente_e_log
    pagina = cliente.get(f"/logs/{consulta_id}")
    assert pagina.status_code == 200
    for trecho in ("Meu saldo foi positivo?", "Seu saldo foi positivo.",
                   "calcular_totais", "llama3.2",
                   "Trechos recuperados", "Erros ocorridos"):
        assert trecho in pagina.text
    # O identificador do prompt continua no banco, mas nao aparece na tela.
    assert "assistente_v1" not in pagina.text
    assert "Versão do prompt" not in pagina.text
    assert "/avaliar" not in pagina.text
    assert "Avaliação da resposta" not in pagina.text


# O detalhe de um log antigo mostra o prompt gravado nele (historico/assistente_v1.txt).
def test_log_antigo_mostra_o_prompt_gravado_nele(cliente_e_log):
    cliente, consulta_id = cliente_e_log
    pagina = cliente.get(f"/logs/{consulta_id}")

    # O prompt gravado (assistente_v1) e o assistente_v2 comecam com frases diferentes.
    # O v2 e o termo de comparacao porque o prompt atual (assistente.txt) comeca com a
    # mesma frase do v1 e nao permitiria distinguir qual texto a pagina mostrou.
    inicio_antigo = configuracoes.ler_prompt_sistema("assistente_v2")[:50]
    gravado = configuracoes.ler_prompt_sistema("assistente_v1")[:50]
    assert configuracoes.caminho_prompt("assistente_v1").parent.name == "historico"
    assert gravado != inicio_antigo
    assert gravado in pagina.text
    assert inicio_antigo not in pagina.text


# Consultas novas gravam o identificador estavel 'assistente' (sem numero de versao), e a
# constante antiga VERSAO_PROMPT nao existe mais. A fixture so isola o banco.
def test_consulta_nova_grava_o_identificador_estavel(caminho_banco):
    assert configuracoes.IDENTIFICADOR_PROMPT == "assistente"
    assert configuracoes.caminho_prompt() == configuracoes.PASTA_PROMPTS / "assistente.txt"
    assert not hasattr(configuracoes, "VERSAO_PROMPT")


# Garante que a pagina /validacao e a rota de avaliacao (rubrica), retiradas, nao voltem:
# 404 = rota inexistente; 405 = metodo nao permitido naquele endereco.
def test_validacao_e_rubrica_foram_retiradas(cliente_e_log):
    cliente, consulta_id = cliente_e_log
    assert cliente.get("/validacao").status_code == 404
    resposta = cliente.post(f"/logs/{consulta_id}/avaliar", data={})
    assert resposta.status_code in (404, 405)


# Nas quatro paginas, o menu tem exatamente quatro links (Inicio, Lancamentos, Assistente,
# Logs) e nenhum link para /validacao.
@pytest.mark.parametrize("endereco", ["/", "/lancamentos", "/assistente", "/logs"])
def test_navegacao_tem_quatro_abas(cliente_e_log, endereco):
    cliente, _ = cliente_e_log
    pagina = cliente.get(endereco)
    assert pagina.status_code == 200
    # Recorta so o conteudo do <nav class="menu">, para contar os links do menu e nao os da
    # pagina inteira.
    menu = pagina.text.split('<nav class="menu">', 1)[1].split("</nav>", 1)[0]
    assert menu.count("<a ") == 4
    for rotulo in ("Início", "Lançamentos", "Assistente", "Logs"):
        assert f"<span>{rotulo}</span>" in menu
    assert "/validacao" not in pagina.text
