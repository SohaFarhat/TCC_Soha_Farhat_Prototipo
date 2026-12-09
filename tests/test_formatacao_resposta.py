"""
test_formatacao_resposta.py
Testes da padronizacao aplicada a resposta do assistente (app/llm.py) e do
filtro que mostra o negrito na tela (app/formatos.py).

Garantem que titulos em Markdown viram negrito, que os numeros do padrao
americano passam para o brasileiro e que nada alem disso e alterado.

Executar na raiz do projeto:
    pytest tests/test_formatacao_resposta.py -v
"""

import sys
from pathlib import Path

import pytest

# Poe a raiz do projeto no caminho de importacao, para 'from app import ...' funcionar
# mesmo quando o pytest e chamado de outra pasta.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# 'noqa: E402' silencia o aviso de import fora do topo (precisa vir depois do sys.path).
from app import formatos, llm  # noqa: E402


# Caso completo: titulos '###' viram negrito e valores com ponto decimal passam para o
# padrao brasileiro; o resto do texto fica igual.
def test_resposta_com_titulos_e_valores_americanos():
    original = (
        "### Resposta\nQuanto você recebeu e quanto gastou?\n\n"
        "### Valores\n- Receitas: 5342.83\n- Despesas: 4506.71\n- Saldo: 836.12"
    )
    esperado = (
        "**Resposta**\nQuanto você recebeu e quanto gastou?\n\n"
        "**Valores**\n- Receitas: 5.342,83\n- Despesas: 4.506,71\n- Saldo: 836,12"
    )
    assert llm.limpar_resposta(original) == esperado


# Cada par (original, esperado) exercita uma regra de padronizar_resposta (app/llm.py).
@pytest.mark.parametrize("original, esperado", [
    # dinheiro: casas decimais completadas para duas e milhar com ponto
    ("Total 1250.0 e 836.1", "Total 1.250,00 e 836,10"),
    # milhar americano com virgula
    ("US 5,342.83", "US 5.342,83"),
    # o sinal de menos e preservado
    ("negativo -320.5", "negativo -320,50"),
    # percentual mantem as casas que vieram (nao completa para duas)
    ("comprometido 84.35% da renda", "comprometido 84,35% da renda"),
    # marcador de lista '*' vira '-' e o negrito do item e mantido
    ("*   **receitas**: 5109.02", "- **receitas**: 5.109,02"),
    # titulo com negrito e '#' no final vira um unico negrito
    ("## **Saldo** ##", "**Saldo**"),
    # valor ja com virgula, mas sem ponto de milhar: so acrescenta o milhar
    ("total de R$ 1250,00 e 1033,95", "total de R$ 1.250,00 e 1.033,95"),
])
def test_converte_para_o_padrao_brasileiro(original, esperado):
    assert llm.limpar_resposta(original) == esperado


# Textos que NAO podem mudar: ja brasileiros, nome de modelo, versao, datas e inteiros.
# Protege contra a conversao estragar o que nao e decimal americano.
@pytest.mark.parametrize("texto", [
    "R$ 1.250,00 já no padrão brasileiro",
    "modelo llama3.2",
    "versão 1.2.3",
    "data 2025-06-15 e 15.06.2025",
    "ano 2025 e 13 lançamentos",
])
def test_nao_altera_o_que_nao_e_decimal_americano(texto):
    assert llm.limpar_resposta(texto) == texto


# RNF10: o bloco <think> e removido, e os numeros do que sobra sao padronizados.
def test_raciocinio_interno_continua_removido():
    assert llm.limpar_resposta("<think>conta</think>Saldo 836.12") == "Saldo 836,12"


# O texto e escapado antes de virar negrito: HTML vindo do modelo aparece como texto e
# nao e executado no navegador (protege contra injecao de script).
def test_negrito_na_tela_sem_interpretar_html():
    html = formatos.negrito("**Valores** <script>alert(1)</script>")
    assert html == "<strong>Valores</strong> &lt;script&gt;alert(1)&lt;/script&gt;"
