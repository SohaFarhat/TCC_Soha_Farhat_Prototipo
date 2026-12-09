"""
test_calculos.py
Testes unitarios do modulo deterministico (app/calculos.py) e do CRUD.

Estes testes sao importantes para o TCC porque comprovam que os numeros do
sistema sao calculados por codigo verificavel, e nao pelo LLM.

Usamos um banco SQLite EM MEMORIA com poucos lancamentos escolhidos a mao,
para que o resultado esperado possa ser conferido na calculadora.

Executar na raiz do projeto:
    pytest -v
"""

import sqlite3
import sys
from pathlib import Path

import pytest

# Poe a raiz do projeto no caminho de importacao, para 'from app import ...' funcionar
# mesmo quando o pytest e chamado de outra pasta.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# 'noqa: E402' silencia o aviso de import fora do topo (precisa vir depois do sys.path).
from app import banco, calculos, crud  # noqa: E402


# ---------------------------------------------------------------------------
# BANCO DE TESTE
#
# Perfil 1, dois meses:
#   2025-01  receitas 3000,00   despesas 1000 + 200 + 300 = 1500,00
#   2025-02  receitas 3000,00   despesas 1000 + 400 + 600 = 2000,00
# ---------------------------------------------------------------------------

# Categorias pelo id de app/banco.py: 11 salario, 1 moradia, 2 alimentacao, 3 transporte.
# Aluguel e Supermercado aparecem nos dois meses (usados no teste de recorrencia).
LANCAMENTOS_DE_TESTE = [
    # (categoria_id, tipo, descricao, valor, data)
    (11, "receita", "Salário mensal", 3000.00, "2025-01-05"),
    (1,  "despesa", "Aluguel",        1000.00, "2025-01-10"),
    (2,  "despesa", "Supermercado",    200.00, "2025-01-15"),
    (3,  "despesa", "Combustível",     300.00, "2025-01-20"),

    (11, "receita", "Salário mensal", 3000.00, "2025-02-05"),
    (1,  "despesa", "Aluguel",        1000.00, "2025-02-10"),
    (2,  "despesa", "Supermercado",    400.00, "2025-02-15"),
    (3,  "despesa", "Combustível",     600.00, "2025-02-20"),
]


@pytest.fixture
def conexao():
    """Cria um banco em memoria com as tabelas, os dados fixos e os lancamentos."""
    # Banco em memoria: desaparece ao fechar a conexao e nunca toca em dados/financeiro.db.
    conexao = sqlite3.connect(":memory:")
    conexao.row_factory = sqlite3.Row
    # Liga as chaves estrangeiras, que o SQLite deixa desligadas por padrao.
    conexao.execute("PRAGMA foreign_keys = ON")

    # Mesmos CREATE TABLE, perfis e categorias de app/banco.py: testa o esquema real.
    for comando in banco.TODAS_AS_TABELAS:
        conexao.execute(comando)
    conexao.executemany(
        "INSERT INTO perfis (id, nome, descricao) VALUES (?, ?, ?)", banco.PERFIS
    )
    conexao.executemany(
        "INSERT INTO categorias (id, nome, tipo) VALUES (?, ?, ?)", banco.CATEGORIAS
    )
    # Poucos lancamentos conhecidos, para os resultados esperados poderem ser conferidos a mao.
    conexao.executemany(
        """INSERT INTO lancamentos (perfil_id, categoria_id, tipo, descricao, valor, data)
           VALUES (1, ?, ?, ?, ?, ?)""",
        LANCAMENTOS_DE_TESTE,
    )
    conexao.commit()

    # yield entrega a conexao ao teste; o close() abaixo roda depois que o teste termina.
    yield conexao
    conexao.close()


# ---------------------------------------------------------------------------
# TOTAIS E SALDO
# ---------------------------------------------------------------------------

# Periodo inteiro (sem mes): 3000 + 3000.
def test_total_receitas_do_periodo(conexao):
    assert calculos.calcular_total_receitas(conexao, 1) == 6000.00


# 1500 (janeiro) + 2000 (fevereiro) = 3500.
def test_total_despesas_do_periodo(conexao):
    assert calculos.calcular_total_despesas(conexao, 1) == 3500.00


# 6000 - 3500 = 2500.
def test_saldo_do_periodo(conexao):
    assert calculos.calcular_saldo(conexao, 1) == 2500.00


# Filtro por mes: so fevereiro (3000 de receita, 2000 de despesa, saldo 1000).
def test_totais_filtrando_por_mes(conexao):
    totais = calculos.calcular_totais(conexao, 1, "2025-02")
    assert totais["receitas"] == 3000.00
    assert totais["despesas"] == 2000.00
    assert totais["saldo"] == 1000.00


def test_perfil_sem_lancamentos_devolve_zero(conexao):
    """O perfil 2 existe mas nao tem lancamentos: nao pode dar erro."""
    assert calculos.calcular_total_receitas(conexao, 2) == 0
    assert calculos.calcular_saldo(conexao, 2) == 0


# ---------------------------------------------------------------------------
# MESES E MEDIA MENSAL
# ---------------------------------------------------------------------------

# Meses com lancamentos em ordem cronologica (base para mes mais recente e comparacoes).
def test_listar_meses_em_ordem(conexao):
    assert calculos.listar_meses(conexao, 1) == ["2025-01", "2025-02"]


# O mes mais recente com lancamentos e o usado quando a pergunta nao cita periodo.
def test_mes_mais_recente(conexao):
    assert calculos.mes_mais_recente(conexao, 1) == "2025-02"


# A media divide pelos meses que tem lancamentos (2), nao por um numero fixo de meses.
def test_media_mensal(conexao):
    media = calculos.calcular_media_mensal(conexao, 1)
    assert media["quantidade_meses"] == 2
    assert media["receitas"] == 3000.00     # 6000 / 2
    assert media["despesas"] == 1750.00     # 3500 / 2
    assert media["saldo"] == 1250.00        # 2500 / 2


# Perfil 2 sem meses: a media devolve zeros em vez de dividir por zero.
def test_media_mensal_sem_dados_nao_divide_por_zero(conexao):
    media = calculos.calcular_media_mensal(conexao, 2)
    assert media["quantidade_meses"] == 0
    assert media["saldo"] == 0.0


# ---------------------------------------------------------------------------
# CATEGORIAS
# ---------------------------------------------------------------------------

# RF03: ordenado do maior para o menor total, percentual com 1 casa. A soma arredondada
# fecha 100 (57,1 + 25,7 + 17,1 = 99,9, que arredonda para 100).
def test_total_por_categoria_ordenado_e_com_percentual(conexao):
    categorias = calculos.calcular_total_por_categoria(conexao, 1)
    # Periodo inteiro: moradia 2000, transporte 900, alimentacao 600 (total 3500)
    assert [c["categoria"] for c in categorias] == ["moradia", "transporte", "alimentação"]
    assert categorias[0]["total"] == 2000.00
    assert categorias[0]["percentual"] == 57.1        # 2000/3500 = 57,14%
    assert round(sum(c["percentual"] for c in categorias)) == 100


# RF10, fevereiro: moradia 1000 > transporte 600 > alimentacao 400.
def test_maior_categoria_de_gasto_do_mes(conexao):
    maior = calculos.identificar_maior_categoria_gasto(conexao, 1, "2025-02")
    assert maior["categoria"] == "moradia"
    assert maior["total"] == 1000.00


# Sem despesas nao ha maior categoria: devolve None em vez de erro.
def test_maior_categoria_sem_despesas_devolve_none(conexao):
    assert calculos.identificar_maior_categoria_gasto(conexao, 2) is None


# ---------------------------------------------------------------------------
# COMPARACAO ENTRE MESES
# ---------------------------------------------------------------------------

# RF12, janeiro -> fevereiro: despesas 1500 -> 2000 (+500 = +33,3%), receitas iguais e
# saldo 1500 -> 1000 (-500).
def test_comparar_dois_meses(conexao):
    comparacao = calculos.comparar_dois_meses(conexao, 1, "2025-01", "2025-02")
    assert comparacao["variacao_despesas"]["diferenca"] == 500.00
    assert comparacao["variacao_despesas"]["percentual"] == 33.3   # 500/1500
    assert comparacao["variacao_receitas"]["diferenca"] == 0.00
    assert comparacao["variacao_saldo"]["diferenca"] == -500.00


# Por categoria: transporte +300, alimentacao +200, moradia 0 -> transporte e a maior alta.
def test_comparar_dois_meses_por_categoria(conexao):
    comparacao = calculos.comparar_dois_meses(conexao, 1, "2025-01", "2025-02")
    # A lista vem ordenada da maior alta para a maior queda.
    maior_alta = comparacao["por_categoria"][0]
    assert maior_alta["categoria"] == "transporte"
    assert maior_alta["diferenca"] == 300.00


# Sem meses informados, compara o penultimo com o ultimo mes com lancamentos.
def test_comparar_ultimos_dois_meses(conexao):
    comparacao = calculos.comparar_ultimos_dois_meses(conexao, 1)
    assert comparacao["mes_a"] == "2025-01"
    assert comparacao["mes_b"] == "2025-02"


# Com um mes so nao ha o que comparar: devolve None. O DELETE sem commit ja vale para a
# mesma conexao usada no calculo.
def test_comparar_ultimos_meses_com_um_mes_so(conexao):
    conexao.execute("DELETE FROM lancamentos WHERE substr(data, 1, 7) = '2025-01'")
    assert calculos.comparar_ultimos_dois_meses(conexao, 1) is None


# ---------------------------------------------------------------------------
# RECORRENCIA
# ---------------------------------------------------------------------------

# RF13. minimo_meses=2 porque a base de teste tem so dois meses (o padrao da funcao e 3).
def test_despesas_recorrentes_com_minimo_de_dois_meses(conexao):
    recorrentes = calculos.identificar_despesas_recorrentes(conexao, 1, minimo_meses=2)
    descricoes = [item["descricao"] for item in recorrentes]
    assert "Aluguel" in descricoes
    assert "Supermercado" in descricoes


# Despesa que existe so em fevereiro nao pode ser marcada como recorrente.
def test_despesa_que_aparece_em_um_mes_so_nao_e_recorrente(conexao):
    conexao.execute(
        """INSERT INTO lancamentos (perfil_id, categoria_id, tipo, descricao, valor, data)
           VALUES (1, 6, 'despesa', 'Show de música', 150.00, '2025-02-22')"""
    )
    recorrentes = calculos.identificar_despesas_recorrentes(conexao, 1, minimo_meses=2)
    assert "Show de música" not in [item["descricao"] for item in recorrentes]


# ---------------------------------------------------------------------------
# COMPROMETIMENTO DA RENDA
# ---------------------------------------------------------------------------

# RF11, fevereiro: 2000 / 3000 = 66,7% da renda; despesas menores que receitas.
def test_comprometimento_da_renda(conexao):
    resultado = calculos.calcular_comprometimento_renda(conexao, 1, "2025-02")
    assert resultado["percentual_comprometido"] == 66.7    # 2000/3000
    assert resultado["em_deficit"] is False


# Fatura extra de 2000 em fevereiro (categoria 9 = cartao de credito): despesas 4000 >
# receitas 3000 -> deficit e percentual acima de 100 (133,3%).
def test_comprometimento_identifica_deficit(conexao):
    conexao.execute(
        """INSERT INTO lancamentos (perfil_id, categoria_id, tipo, descricao, valor, data)
           VALUES (1, 9, 'despesa', 'Fatura do cartão', 2000.00, '2025-02-25')"""
    )
    resultado = calculos.calcular_comprometimento_renda(conexao, 1, "2025-02")
    assert resultado["em_deficit"] is True
    assert resultado["percentual_comprometido"] > 100


# Sem receita o percentual nao existe (None), em vez de dividir por zero.
def test_comprometimento_sem_receita_nao_divide_por_zero(conexao):
    resultado = calculos.calcular_comprometimento_renda(conexao, 2)
    assert resultado["percentual_comprometido"] is None


# ---------------------------------------------------------------------------
# RESUMO MENSAL E RESUMO COMPLETO
# ---------------------------------------------------------------------------

# RF04: uma linha por mes; janeiro: 3000 - 1500 = 1500.
def test_resumo_mensal(conexao):
    resumo = calculos.calcular_resumo_mensal(conexao, 1)
    assert len(resumo) == 2
    assert resumo[0] == {"mes": "2025-01", "receitas": 3000.00,
                         "despesas": 1500.00, "saldo": 1500.00}


def test_resumo_completo_traz_todas_as_chaves(conexao):
    """O resumo completo e o que vai para o prompt do LLM."""
    resumo = calculos.montar_resumo_completo(conexao, 1)
    # Confere so a presenca das chaves e que o mes de referencia e o mais recente.
    for chave in ["periodo_completo", "mes_referencia", "totais_do_mes",
                  "media_mensal", "maior_categoria_do_mes", "categorias_do_mes",
                  "comprometimento_do_mes", "comparacao_ultimos_meses",
                  "despesas_recorrentes"]:
        assert chave in resumo
    assert resumo["mes_referencia"] == "2025-02"


# ---------------------------------------------------------------------------
# CRUD E VALIDACAO
# ---------------------------------------------------------------------------

# RF05 na camada do CRUD: o lancamento criado entra nos totais (fevereiro 2000 + 85,90).
def test_criar_lancamento_valido(conexao):
    novo_id = crud.criar_lancamento(conexao, 1, 2, "despesa", "Feira", "85,90", "2025-02-18")
    assert novo_id > 0
    assert calculos.calcular_total_despesas(conexao, 1, "2025-02") == 2085.90


def test_criar_lancamento_aceita_valor_no_padrao_brasileiro(conexao):
    """'1.234,56' -> o ponto e separador de milhar e a virgula e decimal."""
    novo_id = crud.criar_lancamento(conexao, 1, 2, "despesa", "Compra grande",
                                    "1.234,56", "2025-02-18")
    assert crud.buscar_lancamento(conexao, novo_id)["valor"] == 1234.56


def test_criar_lancamento_aceita_valor_com_ponto_decimal(conexao):
    """'50.75' vem do campo <input type="number"> do HTML."""
    novo_id = crud.criar_lancamento(conexao, 1, 2, "despesa", "Feira pequena",
                                    "50.75", "2025-02-18")
    assert crud.buscar_lancamento(conexao, novo_id)["valor"] == 50.75


# RN02: valor sempre positivo; zero e negativo sao recusados com ErroDeValidacao.
def test_nao_aceita_valor_zero_ou_negativo(conexao):
    with pytest.raises(crud.ErroDeValidacao):
        crud.criar_lancamento(conexao, 1, 2, "despesa", "Erro", "0", "2025-02-18")
    with pytest.raises(crud.ErroDeValidacao):
        crud.criar_lancamento(conexao, 1, 2, "despesa", "Erro", "-50", "2025-02-18")


# Descricao so com espacos e tratada como vazia (strip).
def test_nao_aceita_descricao_vazia(conexao):
    with pytest.raises(crud.ErroDeValidacao):
        crud.criar_lancamento(conexao, 1, 2, "despesa", "   ", "50", "2025-02-18")


# Data inexistente (30/02) e formato DD/MM/AAAA sao recusados: o banco guarda AAAA-MM-DD
# (RN03).
def test_nao_aceita_data_invalida(conexao):
    with pytest.raises(crud.ErroDeValidacao):
        crud.criar_lancamento(conexao, 1, 2, "despesa", "Feira", "50", "2025-02-30")
    with pytest.raises(crud.ErroDeValidacao):
        crud.criar_lancamento(conexao, 1, 2, "despesa", "Feira", "50", "18/02/2025")


# A regra compara com a data de hoje; 2099 sera sempre futura para este prototipo.
def test_nao_aceita_data_futura(conexao):
    with pytest.raises(crud.ErroDeValidacao):
        crud.criar_lancamento(conexao, 1, 2, "despesa", "Feira", "50", "2099-01-01")


def test_nao_aceita_categoria_de_tipo_diferente(conexao):
    """Categoria 11 ('salário') e receita; nao pode ser usada em despesa."""
    with pytest.raises(crud.ErroDeValidacao):
        crud.criar_lancamento(conexao, 1, 11, "despesa", "Errado", "50", "2025-02-18")


# RF06 na camada do CRUD: 2 receitas no total e 4 lancamentos em janeiro.
def test_listar_com_filtros(conexao):
    apenas_receitas = crud.listar_lancamentos(conexao, 1, tipo="receita")
    assert len(apenas_receitas) == 2
    apenas_janeiro = crud.listar_lancamentos(conexao, 1, mes="2025-01")
    assert len(apenas_janeiro) == 4


# RF07: pega uma despesa qualquer (limite=1) e altera descricao e valor.
def test_atualizar_lancamento(conexao):
    lancamento = crud.listar_lancamentos(conexao, 1, tipo="despesa", limite=1)[0]
    crud.atualizar_lancamento(conexao, lancamento["id"], 1, 2, "despesa",
                              "Descrição corrigida", "123,45", "2025-02-19")
    atualizado = crud.buscar_lancamento(conexao, lancamento["id"])
    assert atualizado["descricao"] == "Descrição corrigida"
    assert atualizado["valor"] == 123.45


# RF08: a exclusao devolve True e reduz a contagem em 1.
def test_excluir_lancamento(conexao):
    antes = crud.contar_lancamentos(conexao, 1)
    lancamento = crud.listar_lancamentos(conexao, 1, limite=1)[0]
    assert crud.excluir_lancamento(conexao, lancamento["id"]) is True
    assert crud.contar_lancamentos(conexao, 1) == antes - 1


# Id inexistente: devolve False (nada removido), sem levantar erro.
def test_excluir_lancamento_inexistente(conexao):
    assert crud.excluir_lancamento(conexao, 99999) is False
