"""
test_aceitacao_crud.py
Testes de ACEITACAO do cadastro, da consulta, da edicao e da exclusao de
lancamentos (requisitos RF05 a RF08).

Diferenca para test_calculos.py: la as funcoes de app/crud.py sao chamadas
diretamente. Aqui o teste age como o navegador - envia o formulario para a
rota, segue o redirecionamento e confere o que aparece na pagina e o que foi
gravado no banco. Assim fica comprovado o caminho completo que o usuario
percorre na interface.

Cada teste usa um banco SQLite novo, em uma pasta temporaria, para nunca
alterar dados/financeiro.db.

Executar na raiz do projeto:
    pytest tests/test_aceitacao_crud.py -v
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
from app import calculos, configuracoes, crud  # noqa: E402
from app.main import app  # noqa: E402


# ---------------------------------------------------------------------------
# BANCO DE TESTE
#
# Perfil 1 com dois lancamentos de junho de 2025:
#   receita 3000,00 (salario)   despesa 1000,00 (moradia)
# Perfil 2 com um lancamento, para conferir que um perfil nao ve o outro.
# ---------------------------------------------------------------------------

# Categorias pelo id de app/banco.py: 11 = salario (receita), 1 = moradia, 2 = alimentacao.
LANCAMENTOS_INICIAIS = [
    # (perfil_id, categoria_id, tipo, descricao, valor, data)
    (1, 11, "receita", "Salário mensal", 3000.00, "2025-06-05"),
    (1, 1,  "despesa", "Aluguel",        1000.00, "2025-06-10"),
    (2, 2,  "despesa", "Mercado do perfil 2", 250.00, "2025-06-12"),
]


# monkeypatch troca as configuracoes so durante o teste e desfaz ao final; tmp_path e uma
# pasta nova a cada teste. Assim dados/financeiro.db nunca e aberto.
@pytest.fixture
def caminho_banco(tmp_path, monkeypatch):
    """Aponta a aplicacao para um banco vazio dentro de uma pasta temporaria."""
    caminho = tmp_path / "financeiro_teste.db"
    monkeypatch.setattr(configuracoes, "PASTA_DADOS", tmp_path)
    monkeypatch.setattr(configuracoes, "CAMINHO_BANCO", caminho)
    return caminho


# O 'with TestClient' executa o ciclo de vida do FastAPI, que chama banco.preparar_banco();
# so depois disso as tabelas existem e os lancamentos iniciais podem ser inseridos.
@pytest.fixture
def cliente(caminho_banco):
    """
    Sobe a aplicacao (o ciclo de vida cria tabelas, perfis e categorias) e
    insere os lancamentos iniciais.
    """
    with TestClient(app) as cliente:
        # Insere direto por SQL, sem usar a rota de cadastro: os dados iniciais nao dependem do
        # codigo que esta sob teste.
        conexao = abrir(caminho_banco)
        conexao.executemany(
            """INSERT INTO lancamentos (perfil_id, categoria_id, tipo, descricao, valor, data)
               VALUES (?, ?, ?, ?, ?, ?)""",
            LANCAMENTOS_INICIAIS,
        )
        conexao.commit()
        conexao.close()
        # Entrega o cliente ao teste; quando o teste termina, o 'with' encerra a aplicacao.
        yield cliente


def abrir(caminho_banco):
    """Abre o banco de teste para conferir o que a rota gravou."""
    conexao = sqlite3.connect(caminho_banco)
    # Row permite ler as colunas pelo nome (ex.: gravado['valor']).
    conexao.row_factory = sqlite3.Row
    return conexao


def contar(caminho_banco, perfil_id):
    """Conta os lancamentos do perfil com a mesma funcao do CRUD (usado no antes/depois)."""
    conexao = abrir(caminho_banco)
    # finally fecha a conexao mesmo se a consulta falhar.
    try:
        return crud.contar_lancamentos(conexao, perfil_id)
    finally:
        conexao.close()


def buscar_por_descricao(caminho_banco, descricao):
    """Devolve a linha gravada com essa descricao (ou None), lida direto do banco."""
    conexao = abrir(caminho_banco)
    try:
        return conexao.execute(
            "SELECT * FROM lancamentos WHERE descricao = ?", (descricao,)
        ).fetchone()
    finally:
        conexao.close()


def formulario(**alteracoes):
    """Formulario valido de despesa do perfil 1; cada teste altera o que precisa."""
    # Tudo em texto, como o navegador envia um formulario HTML. O valor '85,90' esta no
    # padrao brasileiro, para exercitar a conversao feita em crud.validar_lancamento.
    dados = {
        "perfil_id": "1",
        "tipo": "despesa",
        "categoria_id": "2",          # alimentação
        "descricao": "Feira da semana",
        "valor": "85,90",
        "data": "2025-06-18",
    }
    dados.update(alteracoes)
    return dados


# ---------------------------------------------------------------------------
# RF05 - CADASTRAR
# ---------------------------------------------------------------------------

# RF05: a tela de cadastro abre (status 200) com o titulo do formulario.
def test_formulario_de_cadastro_abre(cliente):
    resposta = cliente.get("/lancamentos/novo?perfil=1")
    assert resposta.status_code == 200
    assert "Novo lançamento" in resposta.text


# RF05: caminho completo do usuario - POST do formulario, redirecionamento, aviso de
# sucesso na listagem e linha gravada no banco com os valores ja convertidos.
def test_cadastro_valido_grava_redireciona_e_avisa(cliente, caminho_banco):
    antes = contar(caminho_banco, 1)

    # follow_redirects=False para conferir o proprio 303 antes de seguir o endereco.
    resposta = cliente.post("/lancamentos/novo", data=formulario(),
                            follow_redirects=False)
    # 303 evita reenviar o formulario se o usuario atualizar a pagina
    assert resposta.status_code == 303
    assert resposta.headers["location"].startswith("/lancamentos?perfil=1")

    pagina = cliente.get(resposta.headers["location"])
    assert "Lançamento cadastrado com sucesso." in pagina.text
    assert "Feira da semana" in pagina.text

    # Confere o banco, nao so a tela: exatamente uma linha nova, e '85,90' gravado como 85.90.
    assert contar(caminho_banco, 1) == antes + 1
    gravado = buscar_por_descricao(caminho_banco, "Feira da semana")
    assert gravado["valor"] == 85.90
    assert gravado["tipo"] == "despesa"
    assert gravado["categoria_id"] == 2
    assert gravado["data"] == "2025-06-18"


def test_cadastro_altera_os_totais_do_painel(cliente, caminho_banco):
    """O novo lancamento entra nos calculos deterministicos do perfil."""
    cliente.post("/lancamentos/novo", data=formulario(valor="500"))

    conexao = abrir(caminho_banco)
    try:
        totais = calculos.calcular_totais(conexao, 1)
    finally:
        conexao.close()
    # Periodo inteiro do perfil 1: despesas 1000 (aluguel) + 500 (novo) = 1500;
    # saldo 3000 - 1500 = 1500. Liga o cadastro (RF05) aos totais do painel (RF02).
    assert totais["despesas"] == 1500.00
    assert totais["saldo"] == 1500.00


def test_cartoes_do_inicio_abrem_o_detalhe_do_calculo(cliente):
    """Cada cartao do Inicio tem uma janela com as parcelas e a conta feita."""
    # split/join troca quebras de linha e espacos repetidos do HTML por um espaco so,
    # para poder procurar frases inteiras.
    pagina = " ".join(cliente.get("/?perfil=1").text.split())
    # Cada cartao precisa do atributo que abre a janela (data-abre) e do <dialog> com o mesmo id.
    for janela in ("detalhe-receitas", "detalhe-despesas", "detalhe-saldo",
                   "detalhe-maior-categoria"):
        assert f'data-abre="{janela}"' in pagina
        assert f'<dialog class="detalhe-calculo" id="{janela}"' in pagina
    # Saldo do perfil 1 nos dados de teste: 3.000,00 - 1.000,00
    # O sinal entre os valores e o caractere de menos do template (U+2212), nao o hifen.
    assert "R$ 3.000,00 (receitas) − R$ 1.000,00 (despesas)" in pagina
    # Maior categoria: o aluguel e a unica despesa do mes
    assert "Aluguel" in pagina and "R$ 1.000,00 ÷ R$ 1.000,00 × 100" in pagina


# RF05: as 9 entradas invalidas listadas em docs/verificacao.md (2.1). Cada caso altera um
# campo do formulario valido; basta um trecho da mensagem, porque o teste usa 'in'.
@pytest.mark.parametrize("alteracao, mensagem", [
    ({"descricao": "   "},        "A descrição é obrigatória."),
    ({"valor": "0"},              "O valor deve ser maior que zero."),
    ({"valor": "-50"},            "O valor deve ser maior que zero."),
    ({"valor": "abc"},            "O valor informado não é um número válido."),
    # formato certo, mas 30 de fevereiro nao existe no calendario
    ({"data": "2025-02-30"},      "A data deve estar no formato AAAA-MM-DD"),
    # data futura: a regra compara com date.today()
    ({"data": "2099-01-01"},      "A data não pode ser futura."),
    # categoria 11 e 'salario' (receita), usada aqui em um lancamento de despesa
    ({"categoria_id": "11"},      "não pode ser usada em um lançamento de despesa"),
    # id que nao existe na tabela categorias
    ({"categoria_id": "999"},     "Categoria não encontrada."),
    # o template escapa as aspas simples da mensagem, por isso so o inicio
    ({"tipo": "transferencia"},   "O tipo deve ser"),
])
def test_cadastro_invalido_mostra_erro_e_nao_grava(cliente, caminho_banco,
                                                    alteracao, mensagem):
    # Para cada entrada invalida: status 400 (formulario reapresentado), mensagem visivel e
    # nenhuma linha nova no banco (contagem antes == depois).
    antes = contar(caminho_banco, 1)

    resposta = cliente.post("/lancamentos/novo", data=formulario(**alteracao))

    assert resposta.status_code == 400
    assert mensagem in resposta.text
    assert contar(caminho_banco, 1) == antes


# RF05: com erro, o formulario volta preenchido com o que foi digitado (value=...).
def test_cadastro_invalido_preserva_o_que_foi_digitado(cliente):
    resposta = cliente.post("/lancamentos/novo",
                            data=formulario(descricao="Farmácia", valor="-10"))
    assert resposta.status_code == 400
    assert 'value="Farmácia"' in resposta.text
    assert 'value="-10"' in resposta.text


# ---------------------------------------------------------------------------
# RF06 - CONSULTAR E FILTRAR
# ---------------------------------------------------------------------------

# RF06: a listagem do perfil 1 traz os lancamentos dele e nao os do perfil 2
# (isolamento entre perfis, conferido pelo 'Mercado do perfil 2').
def test_listagem_mostra_somente_o_perfil_escolhido(cliente):
    pagina = cliente.get("/lancamentos?perfil=1")
    assert pagina.status_code == 200
    assert "Aluguel" in pagina.text
    assert "Mercado do perfil 2" not in pagina.text


# RF06: filtro por tipo - a receita aparece e a despesa (Aluguel) some.
def test_filtro_por_tipo(cliente):
    pagina = cliente.get("/lancamentos?perfil=1&tipo=receita")
    assert "Salário mensal" in pagina.text
    assert "Aluguel" not in pagina.text


# RF06: filtro por mes. Cadastra um lancamento de maio, pois os iniciais sao de junho.
def test_filtro_por_mes(cliente):
    cliente.post("/lancamentos/novo",
                 data=formulario(descricao="Compra de maio", data="2025-05-20"))
    pagina = cliente.get("/lancamentos?perfil=1&mes=2025-05")
    assert "Compra de maio" in pagina.text
    assert "Aluguel" not in pagina.text


# RF06: filtro pela categoria 1 (moradia) - aparece o aluguel, some o salario.
def test_filtro_por_categoria(cliente):
    pagina = cliente.get("/lancamentos?perfil=1&categoria=1")
    assert "Aluguel" in pagina.text
    assert "Salário mensal" not in pagina.text


# ---------------------------------------------------------------------------
# RF07 - EDITAR
# ---------------------------------------------------------------------------

# RF07: o formulario de edicao abre preenchido com os dados gravados.
def test_formulario_de_edicao_vem_preenchido(cliente, caminho_banco):
    # Le o id real do aluguel no banco em vez de supor um numero fixo.
    aluguel = buscar_por_descricao(caminho_banco, "Aluguel")

    pagina = cliente.get(f"/lancamentos/{aluguel['id']}/editar?perfil=1")

    assert pagina.status_code == 200
    assert "Editar lançamento" in pagina.text
    assert 'value="Aluguel"' in pagina.text
    assert 'value="1000,00"' in pagina.text      # valor no padrao brasileiro
    assert 'value="2025-06-10"' in pagina.text


# RF07: edicao valida atualiza o registro, redireciona (303) e avisa. O valor '1.100,00'
# testa o milhar com ponto e o decimal com virgula.
def test_edicao_valida_atualiza_e_avisa(cliente, caminho_banco):
    aluguel = buscar_por_descricao(caminho_banco, "Aluguel")
    antes = contar(caminho_banco, 1)

    resposta = cliente.post(
        f"/lancamentos/{aluguel['id']}/editar",
        data=formulario(tipo="despesa", categoria_id="1",
                        descricao="Aluguel reajustado", valor="1.100,00",
                        data="2025-06-10"),
        follow_redirects=False,
    )
    assert resposta.status_code == 303

    pagina = cliente.get(resposta.headers["location"])
    assert "Lançamento atualizado com sucesso." in pagina.text

    # Busca pelo mesmo id: o registro original foi alterado (nao foi criado outro).
    conexao = abrir(caminho_banco)
    try:
        atualizado = crud.buscar_lancamento(conexao, aluguel["id"])
    finally:
        conexao.close()
    assert atualizado["descricao"] == "Aluguel reajustado"
    assert atualizado["valor"] == 1100.00
    # editar nao cria nem remove registros
    assert contar(caminho_banco, 1) == antes


# RF07: edicao invalida (valor 0) devolve 400 com a mensagem, e o valor original
# (1000,00) continua gravado.
def test_edicao_invalida_mostra_erro_e_mantem_o_original(cliente, caminho_banco):
    aluguel = buscar_por_descricao(caminho_banco, "Aluguel")

    resposta = cliente.post(
        f"/lancamentos/{aluguel['id']}/editar",
        data=formulario(categoria_id="1", descricao="Aluguel", valor="0"),
    )

    assert resposta.status_code == 400
    assert "O valor deve ser maior que zero." in resposta.text
    assert buscar_por_descricao(caminho_banco, "Aluguel")["valor"] == 1000.00


# RF07: id inexistente. O GET redireciona para a listagem com o aviso (o TestClient segue
# o redirecionamento); o POST devolve 400, pois atualizar_lancamento levanta o erro.
def test_editar_lancamento_inexistente(cliente):
    pagina = cliente.get("/lancamentos/99999/editar?perfil=1")
    assert "Lançamento não encontrado." in pagina.text

    resposta = cliente.post("/lancamentos/99999/editar", data=formulario())
    assert resposta.status_code == 400
    assert "Lançamento não encontrado." in resposta.text


# ---------------------------------------------------------------------------
# RF08 - EXCLUIR
# ---------------------------------------------------------------------------

# RF08: a exclusao redireciona (303), avisa, e o item some da listagem e do banco.
def test_exclusao_remove_e_avisa(cliente, caminho_banco):
    aluguel = buscar_por_descricao(caminho_banco, "Aluguel")
    antes = contar(caminho_banco, 1)

    resposta = cliente.post(f"/lancamentos/{aluguel['id']}/excluir",
                            data={"perfil_id": "1"}, follow_redirects=False)
    assert resposta.status_code == 303

    pagina = cliente.get(resposta.headers["location"])
    assert "Lançamento excluído com sucesso." in pagina.text
    assert "Aluguel" not in pagina.text

    assert contar(caminho_banco, 1) == antes - 1
    assert buscar_por_descricao(caminho_banco, "Aluguel") is None


# RF08: excluir do perfil 1 nao mexe no perfil 2, que continua com o seu unico lancamento.
def test_exclusao_nao_afeta_outro_perfil(cliente, caminho_banco):
    aluguel = buscar_por_descricao(caminho_banco, "Aluguel")
    cliente.post(f"/lancamentos/{aluguel['id']}/excluir", data={"perfil_id": "1"})
    assert contar(caminho_banco, 2) == 1


# RF08: id inexistente - excluir_lancamento devolve False, a rota mostra o aviso de erro
# e nenhuma linha e removida.
def test_excluir_lancamento_inexistente_avisa(cliente, caminho_banco):
    antes = contar(caminho_banco, 1)
    pagina = cliente.post("/lancamentos/99999/excluir", data={"perfil_id": "1"})
    assert "Lançamento não encontrado." in pagina.text
    assert contar(caminho_banco, 1) == antes


# ---------------------------------------------------------------------------
# FLUXO COMPLETO, NA ORDEM EM QUE O USUARIO FARIA
# ---------------------------------------------------------------------------

# Fluxo completo sobre o mesmo registro, na ordem do usuario: cadastrar, consultar
# (filtro por categoria), editar e excluir. No fim a contagem volta ao valor inicial.
def test_ciclo_completo_cadastrar_consultar_editar_excluir(cliente, caminho_banco):
    antes = contar(caminho_banco, 1)

    # Categoria 6 = lazer.
    cliente.post("/lancamentos/novo",
                 data=formulario(descricao="Cinema", categoria_id="6", valor="40"))
    assert "Cinema" in cliente.get("/lancamentos?perfil=1&categoria=6").text

    cinema = buscar_por_descricao(caminho_banco, "Cinema")
    # O id lido antes continua valido depois da edicao: muda a descricao, nao o id.
    cliente.post(f"/lancamentos/{cinema['id']}/editar",
                 data=formulario(descricao="Cinema e pipoca", categoria_id="6",
                                 valor="55,50"))
    assert buscar_por_descricao(caminho_banco, "Cinema e pipoca")["valor"] == 55.50

    cliente.post(f"/lancamentos/{cinema['id']}/excluir", data={"perfil_id": "1"})
    assert contar(caminho_banco, 1) == antes
    assert "Cinema" not in cliente.get("/lancamentos?perfil=1").text
