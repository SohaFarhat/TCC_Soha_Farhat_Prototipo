"""
calculos.py
MODULO DETERMINISTICO - a parte do sistema que produz os numeros.

Esta e a regra central do TCC: TODO valor financeiro mostrado na tela ou
enviado ao LLM sai daqui, calculado com SQL e Python puro. O LLM nunca soma,
nunca divide e nunca estima; ele apenas explica os numeros ja prontos.

Por isso as funcoes deste arquivo:
  - recebem sempre uma conexao ja aberta (quem abre e fecha e o chamador);
  - devolvem dicionarios e listas simples, faceis de virar JSON;
  - arredondam valores monetarios em 2 casas e percentuais em 1 casa.

Todas as funcoes publicas deste arquivo sao cobertas por tests/test_calculos.py,
exceto calcular_indicadores_saldo (usada pelo assistente), que nao tem teste proprio.
"""

# Observacao geral (RN02): o valor de um lancamento e sempre positivo no banco;
# e a coluna 'tipo' que diz se ele soma como receita ou como despesa. Por isso
# as consultas abaixo filtram por tipo em vez de somar valores com sinal.


# ---------------------------------------------------------------------------
# FUNCOES AUXILIARES
# ---------------------------------------------------------------------------

def _filtro_periodo(perfil_id, mes):
    """
    Monta o trecho WHERE e a lista de parametros usados por quase todas as
    consultas. 'mes' pode ser None (periodo inteiro), um mes ('2025-06') ou uma
    lista de meses (['2025-04', '2025-05']), que sao somados juntos.

    Devolve, por exemplo:
        ("perfil_id = ? AND substr(data, 1, 7) IN (?)", [1, '2025-06'])
    """
    # Todo calculo e sempre restrito a um perfil (os perfis nao se misturam).
    # Os valores vao como parametros '?' e nunca colados no texto do SQL,
    # o que evita injecao de SQL; so o texto fixo da condicao e montado aqui.
    condicao = "perfil_id = ?"
    parametros = [perfil_id]
    # A data fica no banco como AAAA-MM-DD (RN03), entao os 7 primeiros
    # caracteres sao o mes (AAAA-MM): filtra o mes sem funcoes de data.
    condicao_mes, parametros_mes = _condicao_do_mes("data", mes)
    return condicao + condicao_mes, parametros + parametros_mes


def _condicao_do_mes(coluna, mes):
    """Trecho SQL que filtra um mes ou uma lista de meses; vazio quando 'mes' e None."""
    if not mes:
        return "", []
    # Um mes vira uma lista de um item, para as duas formas usarem a mesma consulta.
    # IN (?, ?, ...) tem um '?' por mes: os valores continuam indo como parametros.
    meses = [mes] if isinstance(mes, str) else list(mes)
    interrogacoes = ", ".join("?" for _ in meses)
    return f" AND substr({coluna}, 1, 7) IN ({interrogacoes})", meses


def listar_meses(conexao, perfil_id):
    """Devolve os meses (AAAA-MM) que possuem lancamentos, do mais antigo ao mais novo."""
    # DISTINCT sobre substr(data, 1, 7) gera um mes por linha. Como o formato
    # AAAA-MM ordena como texto na mesma ordem do calendario, ORDER BY basta.
    linhas = conexao.execute(
        """SELECT DISTINCT substr(data, 1, 7) AS mes
           FROM lancamentos
           WHERE perfil_id = ?
           ORDER BY mes""",
        (perfil_id,),
    ).fetchall()
    # Devolve so os textos dos meses, lista simples facil de usar no template.
    return [linha["mes"] for linha in linhas]


def mes_mais_recente(conexao, perfil_id):
    """Devolve o ultimo mes com lancamentos (ou None se o perfil estiver vazio)."""
    # A lista vem em ordem crescente, entao o ultimo item e o mes mais novo.
    # Usa-se o ultimo mes COM dados (e nao o mes do calendario) porque os
    # dados sao ficticios e podem nao chegar ate a data de hoje.
    meses = listar_meses(conexao, perfil_id)
    return meses[-1] if meses else None


# ---------------------------------------------------------------------------
# 1, 2 e 3) TOTAL DE RECEITAS, TOTAL DE DESPESAS E SALDO
# ---------------------------------------------------------------------------

def calcular_total_receitas(conexao, perfil_id, mes=None):
    """Soma o valor de todos os lancamentos do tipo 'receita'."""
    condicao, parametros = _filtro_periodo(perfil_id, mes)
    # SUM devolve NULL quando nao ha linhas; COALESCE troca por 0 para que
    # um perfil ou mes sem receitas resulte em 0 e nao em None.
    # O f-string so insere a condicao fixa montada acima; valores vao em '?'.
    total = conexao.execute(
        f"SELECT COALESCE(SUM(valor), 0) FROM lancamentos "
        f"WHERE {condicao} AND tipo = 'receita'",
        parametros,
    ).fetchone()[0]
    # Arredonda em 2 casas para eliminar residuos de ponto flutuante (centavos).
    return round(total, 2)


def calcular_total_despesas(conexao, perfil_id, mes=None):
    """Soma o valor de todos os lancamentos do tipo 'despesa'."""
    condicao, parametros = _filtro_periodo(perfil_id, mes)
    # Mesma consulta das receitas, trocando so o tipo; COALESCE evita None.
    total = conexao.execute(
        f"SELECT COALESCE(SUM(valor), 0) FROM lancamentos "
        f"WHERE {condicao} AND tipo = 'despesa'",
        parametros,
    ).fetchone()[0]
    return round(total, 2)


def calcular_saldo(conexao, perfil_id, mes=None):
    """Saldo = total de receitas - total de despesas. Pode ser negativo."""
    # Reaproveita as duas funcoes acima para que o saldo seja exatamente a
    # diferenca dos totais exibidos (uma unica forma de calcular cada numero).
    receitas = calcular_total_receitas(conexao, perfil_id, mes)
    despesas = calcular_total_despesas(conexao, perfil_id, mes)
    return round(receitas - despesas, 2)


def calcular_totais(conexao, perfil_id, mes=None):
    """Junta receitas, despesas e saldo em um unico dicionario."""
    # Calcula receitas e despesas uma vez so e deriva o saldo delas, em vez de
    # chamar calcular_saldo (que repetiria as duas consultas).
    receitas = calcular_total_receitas(conexao, perfil_id, mes)
    despesas = calcular_total_despesas(conexao, perfil_id, mes)
    # O "mes" vai junto no resultado para deixar claro a que periodo os
    # numeros se referem (None = periodo inteiro).
    return {
        "mes": mes,
        "receitas": receitas,
        "despesas": despesas,
        "saldo": round(receitas - despesas, 2),
    }


# ---------------------------------------------------------------------------
# 4) MEDIA MENSAL
# ---------------------------------------------------------------------------

def calcular_media_mensal(conexao, perfil_id):
    """
    Divide os totais do periodo pela quantidade de meses que realmente
    possuem lancamentos. Se nao houver nenhum mes, devolve zeros.
    """
    meses = listar_meses(conexao, perfil_id)
    quantidade = len(meses)
    # Sem meses nao ha o que dividir: devolve zeros (mesmo formato do
    # dicionario normal) em vez de deixar ocorrer divisao por zero.
    if quantidade == 0:
        return {"quantidade_meses": 0, "receitas": 0.0, "despesas": 0.0, "saldo": 0.0}

    # Totais do periodo inteiro (mes=None) divididos pelo numero de meses.
    # A quantidade de meses usada e devolvida para mostrar como a media saiu.
    receitas = calcular_total_receitas(conexao, perfil_id)
    despesas = calcular_total_despesas(conexao, perfil_id)
    return {
        "quantidade_meses": quantidade,
        "receitas": round(receitas / quantidade, 2),
        "despesas": round(despesas / quantidade, 2),
        "saldo": round((receitas - despesas) / quantidade, 2),
    }


# ---------------------------------------------------------------------------
# 5 e 6) TOTAL E PERCENTUAL POR CATEGORIA
# ---------------------------------------------------------------------------

def calcular_total_por_categoria(conexao, perfil_id, mes=None, tipo="despesa"):
    """
    Soma os lancamentos agrupados por categoria, da maior para a menor,
    ja incluindo o percentual de cada categoria sobre o total.

    O percentual so faz sentido quando ha algum valor; por isso o "if" antes
    da divisao, que tambem evita dividir por zero.
    """
    # Esta consulta usa JOIN, entao a condicao de periodo e montada aqui mesmo,
    # com o prefixo "l." das colunas da tabela de lancamentos.
    condicao = "l.perfil_id = ? AND l.tipo = ?"
    parametros = [perfil_id, tipo]
    condicao_mes, parametros_mes = _condicao_do_mes("l.data", mes)
    condicao += condicao_mes
    parametros += parametros_mes

    # JOIN com categorias para devolver o NOME da categoria (e nao so o id).
    # GROUP BY soma por categoria e ORDER BY total DESC deixa a maior primeiro,
    # o que permite que identificar_maior_categoria_gasto pegue o item [0].
    linhas = conexao.execute(
        f"""SELECT c.nome AS categoria, SUM(l.valor) AS total
            FROM lancamentos l
            JOIN categorias c ON c.id = l.categoria_id
            WHERE {condicao}
            GROUP BY c.nome
            ORDER BY total DESC""",
        parametros,
    ).fetchall()

    # Total geral do tipo no periodo: base para o percentual de cada categoria.
    total_geral = sum(linha["total"] for linha in linhas)

    # Monta a lista final: total arredondado em 2 casas e percentual em 1 casa.
    # O percentual usa o total NAO arredondado, para nao acumular erro.
    resultado = []
    for linha in linhas:
        total = round(linha["total"], 2)
        # Sem total no periodo, o percentual e 0.0, para evitar divisao por zero.
        if total_geral > 0:
            percentual = round(linha["total"] / total_geral * 100, 1)
        else:
            percentual = 0.0
        resultado.append({
            "categoria": linha["categoria"],
            "total": total,
            "percentual": percentual,
        })
    return resultado


# ---------------------------------------------------------------------------
# 7) MAIOR CATEGORIA DE GASTO
# ---------------------------------------------------------------------------

def identificar_maior_categoria_gasto(conexao, perfil_id, mes=None):
    """
    Devolve a categoria de despesa com maior valor no periodo.
    Como a consulta ja vem ordenada, basta pegar o primeiro item.
    Devolve None quando nao ha despesas.
    """
    # Reaproveita o calculo por categoria em vez de escrever outra consulta,
    # garantindo que o cartao "maior categoria" bata com o grafico de rosca.
    categorias = calcular_total_por_categoria(conexao, perfil_id, mes, tipo="despesa")
    return categorias[0] if categorias else None


# ---------------------------------------------------------------------------
# 8) COMPARACAO ENTRE DOIS MESES
# ---------------------------------------------------------------------------

def comparar_dois_meses(conexao, perfil_id, mes_a, mes_b):
    """
    Compara dois meses (mes_a = mais antigo, mes_b = mais recente).
    Mostra a variacao de receitas, despesas e saldo, em valor e em percentual,
    alem da variacao por categoria de despesa.
    """
    totais_a = calcular_totais(conexao, perfil_id, mes_a)
    totais_b = calcular_totais(conexao, perfil_id, mes_b)

    # Funcao interna usada so aqui: diferenca em reais e variacao percentual
    # em relacao ao mes antigo. Sem valor no mes antigo o percentual nao
    # existe (divisao por zero), entao devolve None em vez de inventar um numero.
    def variacao(antes, depois):
        diferenca = round(depois - antes, 2)
        if antes > 0:
            percentual = round(diferenca / antes * 100, 1)
        else:
            percentual = None      # None deixa claro que nao da para calcular
        return {"diferenca": diferenca, "percentual": percentual}

    # Variacao por categoria: transforma as duas listas em dicionarios e compara.
    categorias_a = {c["categoria"]: c["total"]
                    for c in calcular_total_por_categoria(conexao, perfil_id, mes_a)}
    categorias_b = {c["categoria"]: c["total"]
                    for c in calcular_total_por_categoria(conexao, perfil_id, mes_b)}

    # A uniao dos nomes inclui categorias que aparecem em so um dos meses;
    # a ausente vale 0.0. sorted() so deixa a ordem previsivel antes da
    # ordenacao final, que poe primeiro as categorias que mais aumentaram.
    por_categoria = []
    for categoria in sorted(set(categorias_a) | set(categorias_b)):
        antes = round(categorias_a.get(categoria, 0.0), 2)
        depois = round(categorias_b.get(categoria, 0.0), 2)
        por_categoria.append({
            "categoria": categoria,
            "mes_a": antes,
            "mes_b": depois,
            "diferenca": round(depois - antes, 2),
        })
    por_categoria.sort(key=lambda item: item["diferenca"], reverse=True)

    # Receitas e despesas levam diferenca e percentual; o saldo leva so a
    # diferenca em reais (nao passa por variacao()).
    return {
        "mes_a": mes_a,
        "mes_b": mes_b,
        "totais_mes_a": totais_a,
        "totais_mes_b": totais_b,
        "variacao_receitas": variacao(totais_a["receitas"], totais_b["receitas"]),
        "variacao_despesas": variacao(totais_a["despesas"], totais_b["despesas"]),
        "variacao_saldo": {"diferenca": round(totais_b["saldo"] - totais_a["saldo"], 2)},
        "por_categoria": por_categoria,
    }


def comparar_ultimos_dois_meses(conexao, perfil_id):
    """Atalho: compara o mes mais recente com o anterior. None se houver so um mes."""
    # Com menos de dois meses nao ha comparacao possivel; None sinaliza isso
    # ao chamador em vez de gerar um erro.
    meses = listar_meses(conexao, perfil_id)
    if len(meses) < 2:
        return None
    return comparar_dois_meses(conexao, perfil_id, meses[-2], meses[-1])


# ---------------------------------------------------------------------------
# 9) DESPESAS RECORRENTES
# ---------------------------------------------------------------------------

def identificar_despesas_recorrentes(conexao, perfil_id, minimo_meses=3):
    """
    Identificacao SIMPLES de recorrencia: consideramos recorrente a despesa
    cuja descricao aparece em pelo menos 'minimo_meses' meses diferentes.

    Nao e uma deteccao sofisticada (nao analisa periodicidade exata nem
    variacao de valor), e isso esta declarado nas limitacoes do protótipo.
    """
    # Agrupa as despesas por descricao + categoria e conta em quantos meses
    # DISTINTOS cada uma aparece (COUNT(DISTINCT substr(data,1,7))), para que
    # varias compras no mesmo mes nao contem como recorrencia.
    # HAVING aplica o minimo de meses depois do agrupamento; a ordenacao poe
    # primeiro as mais frequentes e, entre elas, as de maior total.
    linhas = conexao.execute(
        """SELECT l.descricao,
                  c.nome AS categoria,
                  COUNT(DISTINCT substr(l.data, 1, 7)) AS meses_em_que_aparece,
                  COUNT(*)  AS quantidade,
                  SUM(l.valor) AS total,
                  AVG(l.valor) AS valor_medio
           FROM lancamentos l
           JOIN categorias c ON c.id = l.categoria_id
           WHERE l.perfil_id = ? AND l.tipo = 'despesa'
           GROUP BY l.descricao, c.nome
           HAVING meses_em_que_aparece >= ?
           ORDER BY meses_em_que_aparece DESC, total DESC""",
        (perfil_id, minimo_meses),
    ).fetchall()

    # Converte as linhas do SQLite em dicionarios simples, com valores em reais
    # arredondados em 2 casas (padrao do modulo).
    return [{
        "descricao": linha["descricao"],
        "categoria": linha["categoria"],
        "meses_em_que_aparece": linha["meses_em_que_aparece"],
        "quantidade": linha["quantidade"],
        "total": round(linha["total"], 2),
        "valor_medio": round(linha["valor_medio"], 2),
    } for linha in linhas]


# ---------------------------------------------------------------------------
# 10) COMPROMETIMENTO DAS DESPESAS EM RELACAO A RENDA
# ---------------------------------------------------------------------------

def calcular_comprometimento_renda(conexao, perfil_id, mes=None):
    """
    Percentual da renda consumido pelas despesas.

    comprometimento = despesas / receitas * 100

    Quando nao ha receita no periodo o percentual nao existe (None), pois
    dividir por zero nao tem significado financeiro.
    """
    receitas = calcular_total_receitas(conexao, perfil_id, mes)
    despesas = calcular_total_despesas(conexao, perfil_id, mes)

    if receitas > 0:
        percentual = round(despesas / receitas * 100, 1)
    else:
        percentual = None

    # Devolve tambem os numeros que entraram na conta (receitas, despesas,
    # saldo), para que a tela e o log mostrem de onde o percentual saiu.
    # em_deficit ja vem como booleano para o template/assistente nao recalcular.
    return {
        "mes": mes,
        "receitas": receitas,
        "despesas": despesas,
        "saldo": round(receitas - despesas, 2),
        "percentual_comprometido": percentual,
        "em_deficit": despesas > receitas,
    }


def calcular_indicadores_saldo(conexao, perfil_id, mes=None):
    """
    Indicadores do saldo com o SIGNIFICADO de cada percentual explicito.
    (Usado pelo assistente para escrever a frase principal da resposta.)

    - comprometimento_renda_pct = despesas / receitas * 100
        "as despesas equivalem a X% da renda" (pode passar de 100%);
    - saldo_sobre_renda_pct     = saldo / receitas * 100 (com sinal)
        positivo: parcela da renda que sobrou; negativo: tamanho do deficit
        em relacao a renda. Ex.: comprometimento de 108,1% -> deficit de 8,1%.
    Sem receitas no periodo, os dois percentuais sao None (divisao por zero).
    """
    receitas = calcular_total_receitas(conexao, perfil_id, mes)
    despesas = calcular_total_despesas(conexao, perfil_id, mes)
    saldo = round(receitas - despesas, 2)
    # Os dois percentuais dependem de haver receita (denominador); sem ela
    # ficam None juntos, em vez de um numero inventado.
    if receitas > 0:
        comprometimento = round(despesas / receitas * 100, 1)
        saldo_sobre_renda = round(saldo / receitas * 100, 1)
    else:
        comprometimento = saldo_sobre_renda = None
    # A situacao em texto e decidida aqui, pelo sinal do saldo, e nao pelo LLM:
    # assim o assistente nunca classifica errado um saldo negativo (RN01).
    if saldo > 0:
        situacao = "saldo positivo"
    elif saldo < 0:
        situacao = "déficit (saldo negativo)"
    else:
        situacao = "saldo zero"
    # Percentuais None (sem receita) sao mantidos: 'nao existe' e diferente de 0%.
    return {
        "mes": mes,
        "receitas": receitas,
        "despesas": despesas,
        "saldo": saldo,
        "situacao": situacao,
        "comprometimento_renda_pct": comprometimento,
        "saldo_sobre_renda_pct": saldo_sobre_renda,
    }


# ---------------------------------------------------------------------------
# RESUMO MENSAL (usado no grafico de barras do dashboard)
# ---------------------------------------------------------------------------

def calcular_resumo_mensal(conexao, perfil_id):
    """Devolve, para cada mes, receitas, despesas e saldo."""
    # Uma unica consulta agrupada por mes, em vez de uma consulta por mes.
    # SUM(CASE ...) separa receitas e despesas na mesma linha: cada lancamento
    # soma na coluna do seu tipo e soma 0 na outra (o tipo define o sinal, RN02).
    linhas = conexao.execute(
        """SELECT substr(data, 1, 7) AS mes,
                  SUM(CASE WHEN tipo = 'receita' THEN valor ELSE 0 END) AS receitas,
                  SUM(CASE WHEN tipo = 'despesa' THEN valor ELSE 0 END) AS despesas
           FROM lancamentos
           WHERE perfil_id = ?
           GROUP BY mes
           ORDER BY mes""",
        (perfil_id,),
    ).fetchall()

    # O saldo de cada mes e calculado em Python a partir das duas colunas.
    return [{
        "mes": linha["mes"],
        "receitas": round(linha["receitas"], 2),
        "despesas": round(linha["despesas"], 2),
        "saldo": round(linha["receitas"] - linha["despesas"], 2),
    } for linha in linhas]


# ---------------------------------------------------------------------------
# RESUMO COMPLETO (contexto entregue ao assistente)
# ---------------------------------------------------------------------------

def montar_resumo_completo(conexao, perfil_id, mes=None):
    """
    Junta os principais resultados deterministicos em um unico dicionario.

    E este dicionario (ja com todos os numeros calculados) que sera colocado
    no prompt do LLM. O LLM nunca recebe a tabela de lancamentos crua.
    """
    # Sem mes informado, usa o ultimo mes com dados como referencia.
    mes_referencia = mes or mes_mais_recente(conexao, perfil_id)

    # Os cortes [:5] e [:8] limitam o tamanho das listas enviadas no prompt
    # (so as maiores categorias e as recorrencias mais frequentes).
    return {
        "periodo_completo": calcular_totais(conexao, perfil_id),
        "mes_referencia": mes_referencia,
        "totais_do_mes": calcular_totais(conexao, perfil_id, mes_referencia),
        "media_mensal": calcular_media_mensal(conexao, perfil_id),
        "maior_categoria_do_mes": identificar_maior_categoria_gasto(
            conexao, perfil_id, mes_referencia),
        "categorias_do_mes": calcular_total_por_categoria(
            conexao, perfil_id, mes_referencia)[:5],
        "comprometimento_do_mes": calcular_comprometimento_renda(
            conexao, perfil_id, mes_referencia),
        "comparacao_ultimos_meses": comparar_ultimos_dois_meses(conexao, perfil_id),
        "despesas_recorrentes": identificar_despesas_recorrentes(conexao, perfil_id)[:8],
    }
