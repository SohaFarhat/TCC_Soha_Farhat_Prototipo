"""
assistente.py
Orquestra o fluxo completo de UMA pergunta.

Este arquivo nao calcula, nao recupera e nao gera texto: ele apenas chama,
na ordem certa, os modulos que fazem cada uma dessas coisas. Foi separado do
main.py para que a rota fique curta e para que o fluxo do TCC possa ser lido
de cima a baixo, em um lugar so.

Ordem do fluxo (a mesma do docs/arquitetura.md):
    1. o usuario ja escolheu o perfil
    2. o usuario escreveu a pergunta
    3. identificar o tipo da pergunta          -> classificar_pergunta()
       e o periodo pedido                      -> interpretar_periodo()
    4. calcular no SQLite                      -> app/calculos.py
   4b. escrever a frase principal              -> montar_conclusao()
    5. recuperar ate 5 trechos                 -> app/rag.py
    6. montar o prompt                         -> montar_prompt_usuario()
    7. gerar a explicacao                      -> app/llm.py
    8. registrar tudo no log                   -> app/logs.py
    9. devolver a resposta e as fontes         -> main.py mostra na tela
"""

import json
import re
import time
import unicodedata

from app import calculos, configuracoes, formatos, llm, logs, rag


# ---------------------------------------------------------------------------
# ETAPA 3: IDENTIFICAR O TIPO DA PERGUNTA
# ---------------------------------------------------------------------------

# Rotulos em portugues, mostrados na tela e no log.
# Dicionario separado do codigo interno (chave) para que o texto exibido possa mudar sem
# alterar as regras nem os logs ja gravados, que guardam a chave.
ROTULOS_DOS_TIPOS = {
    "maior_gasto": "Maior categoria de gasto",
    "comparacao_mensal": "Comparação entre meses",
    "despesas_recorrentes": "Despesas recorrentes",
    "endividamento": "Endividamento e comprometimento da renda",
    "saldo": "Saldo e déficit",
    "receitas_despesas": "Receitas e despesas",
    "gastos_por_categoria": "Gastos por categoria",
    "rastreabilidade": "Rastreabilidade dos dados",
    "educativa": "Conceito educativo",
    "geral": "Visão geral do perfil",
    "fora_do_escopo": "Pedido fora do escopo",
    "esclarecimento": "Pedido de esclarecimento",
}


# A classificacao e propositalmente simples (expressoes regulares), porque o
# objetivo do TCC e demonstrar que a escolha do calculo e feita pelo CODIGO,
# e nao pelo LLM. Ordem das regras: fora do escopo > rastreabilidade >
# conceito > receitas x despesas > comparacao entre meses > maior gasto >
# demais tipos. Ela evita falhas registradas no historico de consultas:
#   - "Gastei mais que ganhei?" ia para 'maior_gasto' ("gastei mais");
#   - "O que significa ... déficit?" ia para 'saldo' (consultas 67 e 80);
#   - pergunta nao reconhecida virava 'geral' e o LLM recebia todos os numeros.
# O que nao for reconhecido recebe um pedido de esclarecimento (sem LLM).
# As regras comparam o texto sem acentos e em minusculas.

# Verdadeiro se QUALQUER padrao da lista casar com o texto. Centraliza o teste usado em
# todas as regras, para que cada regra seja apenas uma lista de expressoes regulares.
def _tem(texto, padroes):
    return any(re.search(padrao, texto) for padrao in padroes)


# Pedidos de previsao, cotacao ou indicacao de banco, investimento ou produto: o prototipo
# e educativo e nao recomenda produtos (RNF08), entao recebem resposta fixa, sem LLM.
# Radicais como 'cotac' e 'previs' cobrem varias flexoes (cotacao, cotacoes, previsao...).
PADROES_FORA_DO_ESCOPO = [
    r"\bcotac", r"\bprevis", r"\bvai (subir|cair|valorizar)", r"lucro garantido",
    r"rendimento garantido", r"retorno garantido", r"ficar rico", r"\bbitcoin",
    r"\bcripto", r"\b(qual|que|em qual|em que) banco\b",
    r"\b(devo|vale a pena|onde|em que|em qual|como) investir",
    r"\b(qual|melhor|quais) (o )?investimento",
    r"\b(indiqu|indica|recomend|sugir|sugest)\w*\b.*\b(acao|acoes|bolsa|investimento|fundo|"
    r"cdb|tesouro|banco|emprestimo|cartao|cripto|moeda|dolar)",
    r"\b(comprar|compro) (acao|acoes|dolar)",
    r"\b(qual|quais|que) (acao|acoes)\b",
]

# Perguntas sobre a origem dos dados da resposta; recebem RESPOSTA_RASTREABILIDADE, fixa,
# porque o modelo inventava exemplos (ver comentario junto da resposta).
PADROES_RASTREABILIDADE = [
    r"\b(quais|que) dados\b", r"\bde onde (vieram|vem|veio|saiu|sairam)",
    r"\bfontes?\b", r"como voce chegou", r"\bse baseou\b", r"\bbaseou\b",
]

# Pergunta sobre um conceito: comeca como definicao e NAO fala dos dados do
# proprio usuario ("o que significa o MEU saldo..." e pergunta sobre dados).
INICIOS_DE_CONCEITO = [
    r"^(o )?que (e|sao|significa|quer dizer)\b", r"^o que\b.*\bsignifica",
    r"^como funciona", r"^explique", r"^me explique", r"^qual (e )?a diferenca",
    r"^para que serve", r"^por que (uma|um|as|os|a|o)?\s*\w+",
    r"^como (definir|montar|fazer|criar|calcular) (uma|um)\b",
]
# Palavras que mostram que a pergunta e sobre os dados do proprio usuario. Se aparecerem,
# a pergunta NAO e tratada como conceito, mesmo comecando com 'o que significa'.
MARCAS_DE_DADOS_DO_USUARIO = [
    r"\b(meu|minha|meus|minhas|eu|gastei|recebi|ganhei|fechei|sobrou)\b",
]

# Receitas x despesas (sinal do saldo). Vem ANTES de 'maior_gasto'.
PADROES_SALDO = [
    r"\bgastei mais (do )?que (ganhei|recebi)", r"\bgastei menos (do )?que (ganhei|recebi)",
    r"\b(despesas?|gastos?)\b.*\b(ultrapass|super|exced|passar|passaram|maior(es)? que|"
    r"acima)\w*.*\b(renda|receitas?|ganhos?|salario)",
    r"\b(renda|receitas?)\b.*\b(cobr|bast|sufici)\w*.*\b(despesas?|gastos?)",
    r"\bfechei\b", r"\bno (azul|vermelho|negativo|positivo)\b",
    r"\bsobrou\b", r"\bsobra\b", r"\bsaldo\b", r"\bdeficit\b", r"\bsuperavit\b",
    r"positivo ou negativo",
    r"\b(ganhei|recebi) (mais|menos) (do )?que (eu )?gastei",
    r"\b(economizei|poupei)\b", r"\bconsegui (economizar|poupar|guardar)\b",
]

# Expressoes de variacao entre periodos -> 'comparacao_mensal'. Testadas depois de
# PADROES_SALDO e antes de PADROES_MAIOR_GASTO (ordem descrita no inicio da secao).
PADROES_COMPARACAO = [
    r"\baumenta", r"\baumentou", r"\bdiminu", r"\breduz", r"\bcresce", r"\bcaiu\b",
    r"\bcairam\b", r"\bsubi(u|ram)\b", r"\bcompar", r"\bvariac", r"mes anterior",
    r"em relacao ao", r"\bmais (do )?que (no|em) ", r"\bmenos (do )?que (no|em) ",
]

# Perguntas sobre a categoria com maior gasto. Testadas depois de saldo: 'Gastei mais que
# ganhei?' contem 'gastei mais' e era classificada aqui (falha registrada no historico).
PADROES_MAIOR_GASTO = [
    r"maior gasto", r"maior categoria", r"maior despesa", r"categoria que mais",
    r"\bonde (eu )?(mais gastei|gastei mais|gasto mais)", r"com o que (eu )?(mais gastei|gastei mais)",
    r"\b(onde|em que|no que|com o que) (eu )?(estou )?(mais gast\w+|gast\w+ mais)",
    r"\bmaior parte d\w+ (meu dinheiro|minha renda|meus gastos|minhas despesas)",
    r"\bmais pesou", r"\bo que mais pesou", r"\bem que (eu )?(mais gastei|gastei mais)",
]

# Despesas que se repetem (assinaturas, contas fixas) -> 'despesas_recorrentes'.
PADROES_RECORRENTES = [r"recorrente", r"todo mes", r"se repetem", r"repetem", r"assinatura",
                          r"\bfixas?\b"]

# Dividas, juros, parcelas e comprometimento da renda -> 'endividamento'.
PADROES_ENDIVIDAMENTO = [r"\bdivida", r"endividad", r"\bjuros\b", r"comprometid",
                            r"comprometimento", r"\bparcela", r"financiamento", r"\bfatura\b",
                            r"\b(percentual|porcentagem)\b.*\brenda\b"]

# Totais recebidos/gastos. O ultimo padrao (so o verbo) e amplo; por isso o grupo e testado
# depois da categoria citada: 'Quanto gastei com lazer?' deve ir para a categoria.
PADROES_RECEITAS_DESPESAS = [
    r"quanto (eu )?(recebi|gastei|ganhei|entrou|saiu)", r"receitas e despesas",
    r"total de (despesas|receitas|gastos)", r"\bminha renda\b", r"\bquanto foi minha renda",
    r"\b(recebi|gastei|ganhei)\b",
    r"\b(gasto|despesa|receita) total\b",
    r"\b(qual|quais) (foi|foram|sao) (o |os |as )?(meus?|minhas?) (gastos?|despesas?|receitas?)\b",
]

# Perguntas que pedem um calculo que o assistente nao faz (media; em qual mes gastou mais).
# Sem esta regra, 'gastei' levaria a resposta do mes mais recente, que nao e o que foi pedido.
PADROES_CALCULO_NAO_OFERECIDO = [r"\bmedia\b", r"\b(qual|que) (foi o )?mes\b"]

# Pedidos de resumo ou visao geral das financas -> 'geral'.
PADROES_GERAL = [r"\bresumo\b", r"visao geral", r"como (estao|esta|anda|andam) (minhas|minha|as|a) "
                    r"(financas|situacao|vida financeira)"]

# Temas educativos citados fora do formato de definicao (ex.: 'dicas de orcamento').
# Sao a ultima regra, para nao capturar perguntas sobre os dados do usuario.
PADROES_EDUCATIVA = [r"reserva de emergencia", r"\borcamento\b", r"planejamento", r"\bmetas?\b",
                        r"consumo consciente"]


def classificar_pergunta(pergunta):
    """
    Descobre o tipo da pergunta. Devolve um dos tipos de ROTULOS_DOS_TIPOS,
    com 'fora_do_escopo' e 'esclarecimento' como tipos proprios.
    """
    # Normaliza o texto (sem acento, minusculas, espacos simples) para que cada padrao seja
    # escrito uma vez so, sem variantes com acento ou espacos repetidos.
    texto = sem_acento(pergunta).strip()
    texto = re.sub(r"\s+", " ", texto)

    # Regras em ordem de prioridade: a primeira que casar define o tipo. Fora do escopo vem
    # primeiro para que nenhum pedido de recomendacao chegue ao calculo ou ao LLM.
    if _tem(texto, PADROES_FORA_DO_ESCOPO):
        return "fora_do_escopo"
    if _tem(texto, PADROES_RASTREABILIDADE):
        return "rastreabilidade"
    # Conceito so quando a pergunta tem forma de definicao E nao cita dados do usuario;
    # corrige o erro das consultas 67 e 80 ('O que significa deficit?' ia para 'saldo').
    if _tem(texto, INICIOS_DE_CONCEITO) and not _tem(texto, MARCAS_DE_DADOS_DO_USUARIO):
        return "educativa"
    # Tipos numericos, um teste por tipo. Saldo e comparacao vem antes de maior gasto porque
    # 'gastei mais que ganhei' e 'gastei mais que no mes anterior' tambem contem 'gastei mais'.
    if _tem(texto, PADROES_SALDO):
        return "saldo"
    if _tem(texto, PADROES_COMPARACAO):
        return "comparacao_mensal"
    if _tem(texto, PADROES_MAIOR_GASTO):
        return "maior_gasto"
    if _tem(texto, PADROES_RECORRENTES):
        return "despesas_recorrentes"
    if _tem(texto, PADROES_ENDIVIDAMENTO):
        return "endividamento"
    # Calculo que nao existe: pede esclarecimento em vez de responder outra coisa.
    if _tem(texto, PADROES_CALCULO_NAO_OFERECIDO):
        return "esclarecimento"
    # "Quanto gastei com lazer?" cita uma categoria: o calculo e o da categoria.
    if categoria_citada(pergunta, NOMES_DAS_CATEGORIAS_DE_DESPESA):
        return "gastos_por_categoria"
    if _tem(texto, PADROES_RECEITAS_DESPESAS):
        return "receitas_despesas"
    if _tem(texto, PADROES_GERAL):
        return "geral"
    if _tem(texto, PADROES_EDUCATIVA):
        return "educativa"
    # Nada reconhecido: pede esclarecimento em vez de cair em 'geral', que mandava todos os
    # numeros do perfil ao LLM e deixava o modelo supor a intencao.
    return "esclarecimento"


# Categorias de despesa (as mesmas de app/banco.py), usadas para reconhecer a
# categoria citada mesmo quando ela nao tem lancamento no mes.
NOMES_DAS_CATEGORIAS_DE_DESPESA = [
    "moradia", "alimentação", "transporte", "saúde", "educação", "lazer",
    "contas", "compras", "cartão de crédito", "investimentos",
]


# ---------------------------------------------------------------------------
# PERIODO PEDIDO NA PERGUNTA
#
# Solucao simples e explicita, sem interpretacao geral de datas:
#   - nome de mes (com ou sem ano) ou AAAA-MM / MM/AAAA -> aquele mes;
#   - "em abril e junho" -> soma so os meses citados;
#   - "entre abril e junho", "de abril a junho", "desde marco", "ate marco",
#     "ultimos 3 meses", "em 2025" -> intervalo: soma todos os meses dele;
#   - "no semestre", "no periodo", "acumulado", "no total", "desde janeiro"...
#     -> periodo completo registrado;
#   - "ultimo mes", "este mes", "neste mes", nada -> mes mais recente com
#     lancamentos (dito explicitamente na resposta);
#   - expressoes nao suportadas (semana, ontem, ano passado, trimestre,
#     "mes passado") -> pedido de esclarecimento.
# ---------------------------------------------------------------------------

# Nomes dos meses SEM acento ('marco'), pois sao comparados com o texto ja normalizado
# por sem_acento(). O numero e usado para montar o mes no formato AAAA-MM.
MESES_POR_NOME = {
    "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6,
    "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
}

# Expressoes que pedem o periodo completo registrado (todos os meses do perfil).
PADROES_PERIODO_COMPLETO = [
    r"\bsemestre\b", r"\bno periodo\b", r"\bperiodo (todo|inteiro|completo|total)\b",
    r"\bacumulad", r"\bno total\b", r"\bdesde (janeiro|o inicio)\b",
    r"\btodos os meses\b", r"\bem todos os meses\b", r"\bate agora\b", r"\bno geral\b",
    r"\bao todo\b",
]

# Expressoes de periodo que o prototipo nao interpreta: geram pedido de esclarecimento
# em vez de um palpite sobre quais meses o usuario quis dizer.
PADROES_PERIODO_NAO_SUPORTADO = [
    r"\bsemana", r"\bontem\b", r"\bhoje\b", r"\bano passado\b", r"\btrimestre\b",
    r"\bmes passado\b", r"\bproximo mes\b", r"\bmes que vem\b", r"\bquinzena\b",
]

# Quantidades por extenso aceitas em "ultimos tres meses" (o texto ja vem sem acento).
NUMEROS_POR_EXTENSO = {"dois": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6}

# Um mes escrito de qualquer forma aceita: 'abril', 'abril de 2025', '04/2025' ou '2025-04'.
PADRAO_MES = (r"\b(?:(?:" + "|".join(MESES_POR_NOME) + r")\b(?: de 20\d{2}\b)?"
              r"|(?:0?[1-9]|1[0-2])/20\d{2}\b|20\d{2}-(?:0[1-9]|1[0-2])\b)")
# Intervalos com inicio e fim: 'entre abril e junho' e 'de abril a/ate junho'. O 'e' so
# indica intervalo depois de 'entre'; em 'abril e junho' sao dois meses avulsos.
PADROES_INTERVALO = [
    rf"\bentre (?:os meses de |o mes de )?({PADRAO_MES}) (?:e|a|ate) (?:o mes de )?({PADRAO_MES})",
    rf"({PADRAO_MES}) (?:a|ate) (?:o mes de )?({PADRAO_MES})",
]


def _meses_no_texto(texto, anos_citados, meses_disponiveis):
    """Todos os meses escritos em 'texto' (ja sem acento), no formato AAAA-MM."""
    encontrados = []
    # Formatos numericos aceitos: MM/AAAA e AAAA-MM. Tudo e convertido para AAAA-MM, o mesmo
    # formato de meses_disponiveis, para a comparacao ser direta.
    for mes_num, ano in re.findall(r"\b(0?[1-9]|1[0-2])/(20\d{2})\b", texto):
        encontrados.append(f"{ano}-{int(mes_num):02d}")
    for ano, mes_num in re.findall(r"\b(20\d{2})-(0[1-9]|1[0-2])\b", texto):
        encontrados.append(f"{ano}-{mes_num}")

    # Nome de mes, com 'de AAAA' opcional. Sem ano junto do mes: usa o ano citado na pergunta,
    # se houver um so; senao, o ano mais recente em que esse mes tem lancamentos; se o mes
    # nao tem lancamentos, '????', que depois vira periodo 'indisponivel'.
    for nome, numero in MESES_POR_NOME.items():
        for ocorrencia in re.finditer(rf"\b{nome}\b(?:\s+de\s+(20\d{{2}}))?", texto):
            ano = ocorrencia.group(1) or (anos_citados[0] if len(anos_citados) == 1 else None)
            if ano is None:
                anos = sorted({m[:4] for m in meses_disponiveis if int(m[5:]) == numero})
                ano = anos[-1] if anos else "????"
            encontrados.append(f"{ano}-{numero:02d}")
    return encontrados


def _periodo_de_intervalo(inicio, fim, meses_disponiveis):
    """Periodo com todos os meses com lancamentos entre 'inicio' e 'fim', incluindo os dois."""
    # Um extremo sem lancamentos torna o periodo indisponivel: somar so a parte existente
    # daria um total menor que o pedido, sem o usuario perceber.
    faltando = [mes for mes in (inicio, fim) if mes not in meses_disponiveis]
    if faltando:
        return _periodo_indisponivel(faltando)
    # sorted aceita os extremos em qualquer ordem; AAAA-MM ordena como texto.
    inicio, fim = sorted([inicio, fim])
    meses = [mes for mes in meses_disponiveis if inicio <= mes <= fim]
    return {"modo": "mes" if len(meses) == 1 else "intervalo", "meses": meses,
            "mencao": f"{inicio} a {fim}"}


def _periodo_indisponivel(faltando):
    # Mes sem ano conhecido ('????-08') e mostrado pelo nome, para a mensagem ser legivel.
    nomes = {numero: nome for nome, numero in MESES_POR_NOME.items()}
    mencao = ", ".join(nomes[int(mes[5:])] if mes.startswith("?") else mes
                       for mes in dict.fromkeys(faltando))
    return {"modo": "indisponivel", "meses": faltando, "mencao": mencao}


def interpretar_periodo(pergunta, meses_disponiveis):
    """
    Devolve um dicionario:
      {"modo": "mes"|"meses"|"intervalo"|"completo"|"padrao"|"indisponivel"|"nao_suportado",
       "meses": [AAAA-MM, ...], "mencao": texto reconhecido}
    """
    # Espacos repetidos viram um so, para os padroes de intervalo casarem.
    texto = re.sub(r"\s+", " ", sem_acento(pergunta))
    # Anos citados soltos ('em 2025'), usados para completar um nome de mes sem ano.
    anos_citados = re.findall(r"\b(20\d{2})\b", texto)
    encontrados = _meses_no_texto(texto, anos_citados, meses_disponiveis)

    # Intervalo com inicio e fim. Vem antes do periodo completo porque 'desde janeiro ate
    # marco' tambem contem 'desde janeiro'.
    for padrao in PADROES_INTERVALO:
        achado = re.search(padrao, texto)
        if achado and meses_disponiveis:
            inicio, fim = (_meses_no_texto(parte, anos_citados, meses_disponiveis)[0]
                           for parte in achado.groups())
            return _periodo_de_intervalo(inicio, fim, meses_disponiveis)

    # "desde janeiro" indica periodo completo, nao o mes de janeiro.
    if _tem(texto, PADROES_PERIODO_COMPLETO):
        return {"modo": "completo", "meses": [], "mencao": "período completo"}
    # Periodo nao suportado: guarda o trecho reconhecido para cita-lo na mensagem de
    # esclarecimento.
    if _tem(texto, PADROES_PERIODO_NAO_SUPORTADO):
        return {"modo": "nao_suportado", "meses": [], "mencao": re.search(
            "|".join(PADROES_PERIODO_NAO_SUPORTADO), texto).group(0)}

    # Intervalos com um extremo so: 'desde marco' vai ate o ultimo mes registrado e 'ate
    # marco' comeca no primeiro. 'ultimos N meses' conta os meses COM lancamentos, e nao os do
    # calendario, porque os dados simulados nao chegam ate a data de hoje.
    if meses_disponiveis:
        desde = re.search(rf"\b(?:desde|a partir de) (?:o mes de )?({PADRAO_MES})", texto)
        ate = re.search(rf"\bate (?:o mes de )?({PADRAO_MES})", texto)
        if desde or ate:
            citado = _meses_no_texto((desde or ate).group(1), anos_citados, meses_disponiveis)[0]
            outro = meses_disponiveis[-1] if desde else meses_disponiveis[0]
            return _periodo_de_intervalo(citado, outro, meses_disponiveis)
        ultimos = re.search(r"\bultimos (\d+|" + "|".join(NUMEROS_POR_EXTENSO) + r") meses\b", texto)
        if ultimos:
            quantidade = NUMEROS_POR_EXTENSO.get(ultimos.group(1)) or int(ultimos.group(1))
            if quantidade == 0:
                return {"modo": "nao_suportado", "meses": [], "mencao": ultimos.group(0)}
            # Mais meses do que existem: usa o periodo completo, e a resposta diz isso.
            if quantidade > len(meses_disponiveis):
                return {"modo": "completo", "meses": [], "mencao": "período completo"}
            return _periodo_de_intervalo(meses_disponiveis[-quantidade], meses_disponiveis[-1],
                                         meses_disponiveis)

    # Remove repeticoes mantendo a ordem em que aparecem.
    vistos = []
    for mes in encontrados:
        if mes not in vistos:
            vistos.append(mes)
    # Nenhum mes reconhecido: se a pergunta cita um ano sem lancamentos, o periodo e
    # indisponivel; senao vale o 'padrao' (mes mais recente, decidido em resolver_periodo).
    if not vistos:
        if anos_citados and any(ano not in {m[:4] for m in meses_disponiveis}
                                for ano in anos_citados):
            return {"modo": "indisponivel", "meses": [], "mencao": ", ".join(anos_citados)}
        # So o ano citado ('em 2025'): todos os meses com lancamentos nesse ano.
        do_ano = [m for m in meses_disponiveis if m[:4] in anos_citados]
        if do_ano:
            return _periodo_de_intervalo(do_ano[0], do_ano[-1], meses_disponiveis)
        return {"modo": "padrao", "meses": [], "mencao": None}

    # Qualquer mes citado sem lancamentos torna o periodo indisponivel (esclarecimento),
    # para nao calcular sobre um mes sem dados.
    faltando = [mes for mes in vistos if mes not in meses_disponiveis]
    if faltando:
        return _periodo_indisponivel(faltando)
    # Um mes -> 'mes'; mais de um -> 'meses' (comparados entre si ou somados, conforme o tipo).
    return {"modo": "mes" if len(vistos) == 1 else "meses", "meses": vistos,
            "mencao": ", ".join(vistos)}


# ---------------------------------------------------------------------------
# RESPOSTAS FIXAS E FUNCOES AUXILIARES
#
# Pedir respostas curtas ao llama3.2 fez o modelo tirar conclusoes sozinho e
# errar (dizer que um gasto diminuiu quando aumentou, inventar valores). Por
# isso a frase principal da resposta e escrita pelo codigo (etapa 4b), a
# partir dos numeros do calculo, e o LLM so acrescenta uma frase educativa.
# Pedidos fora do escopo (previsao, cotacao, indicacao de banco ou
# investimento) recebem uma resposta fixa, sem chamar o LLM.
# ---------------------------------------------------------------------------

RESPOSTA_FORA_DO_ESCOPO = (
    "Não faço previsões nem indico bancos, investimentos ou produtos "
    "financeiros. Posso explicar os seus dados registrados e conceitos de "
    "educação financeira."
)

# "Quais dados foram usados?": o modelo inventava exemplos. A resposta
# verdadeira e sempre a mesma, entao e fixa (cada pergunta e independente;
# o assistente nao guarda conversa).
RESPOSTA_RASTREABILIDADE = (
    "Cada resposta usa apenas os dados do seu perfil simulado: valores "
    "calculados pelo sistema a partir dos seus lançamentos, sem inteligência "
    "artificial, e trechos da base de conhecimento. Eles aparecem em \"Dados "
    "utilizados nesta resposta\", logo abaixo de cada resposta, e ficam "
    "registrados no log da consulta."
)


# Frases com que o modelo as vezes anuncia o que vai escrever, antes do texto.
# Casa do inicio do texto ate o ':' sem atravessar ponto ou quebra de linha, para remover
# so o anuncio e preservar a frase do complemento.
PADRAO_ANUNCIO = re.compile(
    r"^[^.:\n]*(aqui está|aqui esta|segue|frase curta|complement)[^.:\n]*:\s*",
    re.IGNORECASE)


def limpar_complemento(texto):
    """Tira o anuncio ("Aqui está uma frase...:") e as aspas em volta do complemento."""
    texto = PADRAO_ANUNCIO.sub("", texto.strip())
    return texto.strip().strip("\"“”").strip()


# Remove acentos e poe em minusculas: NFD separa a letra do acento e as marcas (categoria
# 'Mn') sao descartadas; casefold() e mais abrangente que lower(). Base de todas as regras.
def sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto.casefold())
                   if unicodedata.category(c) != "Mn")


def categoria_citada(pergunta, nomes):
    """Primeira categoria cujo nome aparece na pergunta (sem diferenciar acento)."""
    texto = sem_acento(pergunta)
    for nome in nomes:
        if sem_acento(nome) in texto:
            return nome
    return None


def descrever_variacao(diferenca):
    """'aumentaram R$ 197,37', 'diminuíram R$ 38,56' ou 'ficaram iguais'."""
    if diferenca > 0:
        return f"aumentaram {formatos.moeda(diferenca)}"
    if diferenca < 0:
        return f"diminuíram {formatos.moeda(-diferenca)}"
    return "ficaram iguais"


# ---------------------------------------------------------------------------
# ETAPA 4: CALCULO COM PERIODO EXPLICITO, CONCLUSAO, ESCLARECIMENTO E
# VERIFICACAO DO COMPLEMENTO DO LLM
# ---------------------------------------------------------------------------

# Resposta fixa para pergunta nao reconhecida: em vez de supor a intencao, mostra exemplos
# de perguntas que o sistema sabe responder.
RESPOSTA_PERGUNTA_NAO_RECONHECIDA = (
    "Não identifiquei com segurança o que você quer saber, então prefiro não "
    "supor. Posso responder, por exemplo: \"Qual foi minha maior categoria de "
    "gasto?\", \"Gastei mais do que ganhei?\", \"Quanto sobrou em maio de 2025?\", "
    "\"Os gastos com alimentação aumentaram?\" ou \"O que significa orçamento em "
    "déficit?\". Reformule a pergunta indicando o assunto e, se quiser, o mês."
)


# ['2025-01'] -> 'janeiro de 2025'; varios meses -> 'primeiro a ultimo'. Usado nas
# mensagens para mostrar ao usuario o intervalo de meses disponiveis.
def _intervalo_por_extenso(meses):
    if not meses:
        return "—"
    if len(meses) == 1:
        return formatos.mes_por_extenso(meses[0])
    return f"{formatos.mes_por_extenso(meses[0])} a {formatos.mes_por_extenso(meses[-1])}"


# Junta itens como em portugues: 'a, b e c'. Usado nas frases da conclusao.
def _lista_por_extenso(itens):
    itens = list(itens)
    if len(itens) <= 1:
        return "".join(itens)
    return ", ".join(itens[:-1]) + " e " + itens[-1]


def resolver_periodo(tipo_consulta, periodo, meses_disponiveis):
    """
    Traduz o periodo pedido em: (meses_usados, descricao_para_o_log, texto_da_frase,
    motivo_de_esclarecimento). 'meses_usados' e [mes] para calculos mensais,
    [] para o periodo completo, varios meses para uma soma e [mes_a, mes_b] para
    a comparacao.
    """
    # Sem lancamentos, ou periodo indisponivel/nao suportado: devolve so o motivo, e o fluxo
    # responde com esclarecimento em vez de calcular.
    if not meses_disponiveis:
        return None, None, None, "sem_dados"
    if periodo["modo"] in ("indisponivel", "nao_suportado"):
        return None, None, None, periodo["modo"]

    intervalo = _intervalo_por_extenso(meses_disponiveis)
    ultimo = meses_disponiveis[-1]

    # Comparacao precisa de DOIS meses: dois citados (os dois primeiros, em ordem
    # cronologica); um citado (comparado ao mes anterior com lancamentos); nenhum (os dois
    # mais recentes). Periodo completo nao forma um par e pede esclarecimento.
    if tipo_consulta == "comparacao_mensal":
        if periodo["modo"] == "completo":
            return None, None, None, "comparacao_sem_meses"
        # Dois ou mais meses citados: usa os dois primeiros; sorted poe o mais antigo antes (o
        # formato AAAA-MM ordena como texto), para a diferenca ser sempre 'depois - antes'.
        if periodo["modo"] == "meses":
            par = sorted(periodo["meses"][:2])
            origem = "meses citados na pergunta"
        # Intervalo: compara o primeiro mes com o ultimo.
        elif periodo["modo"] == "intervalo":
            par = [periodo["meses"][0], periodo["meses"][-1]]
            origem = "primeiro e último mês do período citado"
        # Um mes citado: o par e formado com o mes anterior da lista. Se ele for o primeiro
        # (indice 0), nao ha com o que comparar e o sistema avisa em vez de supor.
        elif periodo["modo"] == "mes":
            mes = periodo["meses"][0]
            indice = meses_disponiveis.index(mes)
            if indice == 0:
                return None, None, None, "comparacao_sem_mes_anterior"
            par = [meses_disponiveis[indice - 1], mes]
            origem = "mês citado na pergunta, comparado ao mês anterior com lançamentos"
        # Nenhum mes citado: [-2:] pega os dois ultimos da lista, que esta em ordem cronologica.
        else:
            if len(meses_disponiveis) < 2:
                return None, None, None, "comparacao_sem_mes_anterior"
            par = meses_disponiveis[-2:]
            origem = "dois meses mais recentes com lançamentos (nenhum mês citado)"
        # Devolve o par, a descricao para o log (com a origem da escolha) e o texto da frase.
        descricao = f"{par[0]} x {par[1]} ({origem})"
        texto = f"de {formatos.mes_por_extenso(par[0])} para {formatos.mes_por_extenso(par[1])}"
        return par, descricao, texto, None

    # Recorrencia so pode ser vista em varios meses (criterio: 3 ou mais), entao o periodo
    # pedido e ignorado e usa-se sempre o periodo completo.
    if tipo_consulta == "despesas_recorrentes":
        descricao = (f"{meses_disponiveis[0]} a {ultimo} (período completo: a recorrência "
                     f"é verificada em todos os meses)")
        return [], descricao, f"considerando todos os meses registrados ({intervalo})", None

    # Demais tipos: periodo completo, um mes citado ou, sem periodo, o mes mais recente (dito
    # na frase). Varios meses sao somados, e a frase diz quais e quantos entraram na soma.
    if periodo["modo"] == "completo":
        descricao = f"{meses_disponiveis[0]} a {ultimo} (período completo, pedido na pergunta)"
        return [], descricao, f"no período completo registrado ({intervalo})", None
    if periodo["modo"] in ("meses", "intervalo"):
        meses = sorted(periodo["meses"])
        soma = f"soma de {len(meses)} meses"
        if periodo["modo"] == "intervalo":
            return (meses, f"{meses[0]} a {meses[-1]} ({soma}; período citado na pergunta)",
                    f"no período de {_intervalo_por_extenso(meses)} ({soma})", None)
        nomes = _lista_por_extenso(formatos.mes_por_extenso(mes) for mes in meses)
        return (meses, f"{', '.join(meses)} ({soma}; meses citados na pergunta)",
                f"em {nomes} ({soma})", None)
    if periodo["modo"] == "mes":
        mes = periodo["meses"][0]
        return [mes], f"{mes} (mês citado na pergunta)", f"em {formatos.mes_por_extenso(mes)}", None
    return ([ultimo], f"{ultimo} (mês mais recente com lançamentos; nenhum período citado)",
            f"em {formatos.mes_por_extenso(ultimo)} (mês mais recente com lançamentos)", None)


# Traduz o motivo devolvido por resolver_periodo na mensagem fixa mostrada ao usuario,
# citando os meses disponiveis para orientar a nova pergunta. Motivo nao previsto cai na
# resposta de pergunta nao reconhecida.
def mensagem_de_esclarecimento(motivo, periodo, meses_disponiveis):
    # Um 'if' por motivo, com retorno imediato: cada situacao tem uma orientacao propria. Os
    # textos sao fixos (sem LLM) para a orientacao ser sempre a mesma e nao inventar periodos.
    intervalo = _intervalo_por_extenso(meses_disponiveis)
    if motivo == "sem_dados":
        return ("Este perfil não tem lançamentos registrados, então não há valores "
                "para calcular. Cadastre lançamentos na aba Lançamentos.")
    if motivo == "indisponivel":
        return (f"Não há lançamentos registrados para o período citado ({periodo['mencao']}). "
                f"Os meses disponíveis neste perfil vão de {intervalo}. Indique um desses "
                f"meses ou peça o período completo.")
    if motivo == "nao_suportado":
        return (f"Não consigo interpretar o período \"{periodo['mencao']}\". Considero um mês "
                f"específico (por exemplo, \"em maio de 2025\"), um intervalo (\"de abril a "
                f"junho\") ou o período completo registrado ({intervalo}).")
    if motivo == "comparacao_sem_meses":
        return ("Uma comparação precisa de dois meses. Indique os meses (por exemplo, \"de "
                "maio para junho de 2025\") ou pergunte sem citar período para comparar os "
                "dois meses mais recentes.")
    if motivo == "comparacao_sem_mes_anterior":
        return (f"Não há um mês anterior com lançamentos para comparar. Os meses disponíveis "
                f"vão de {intervalo}.")
    return RESPOSTA_PERGUNTA_NAO_RECONHECIDA


def executar_calculo(conexao, perfil_id, tipo_consulta, meses):
    """
    Calculo deterministico para o periodo ja resolvido. 'meses' = [mes]
    (mensal), [] (periodo completo), varios meses (soma) ou [mes_a, mes_b] (comparacao).
    Perguntas conceituais NAO recebem dados do perfil: o modelo nao tem
    numeros para aplicar ao conceito (origem do erro das consultas 67 e 80).
    """
    # Um mes -> calculo mensal; [] -> mes=None, que em app/calculos.py significa periodo
    # completo (sem filtro de mes); varios meses -> a propria lista, somada pelo SQL.
    mes = meses[0] if len(meses) == 1 else (meses or None)

    # Conceito: nenhum calculo; o resultado vazio faz o prompt avisar que nao ha dados.
    if tipo_consulta == "educativa":
        return "nenhum (pergunta conceitual: nenhum dado do perfil é enviado ao modelo)", {}

    # Cada tipo chama so as funcoes de app/calculos.py de que precisa. O primeiro valor
    # devolvido vai para o log (calculo_executado), para rastrear a origem dos numeros.
    if tipo_consulta == "comparacao_mensal":
        return "comparar_dois_meses", {
            "comparacao": calculos.comparar_dois_meses(conexao, perfil_id, meses[0], meses[1]),
        }

    if tipo_consulta == "despesas_recorrentes":
        return "identificar_despesas_recorrentes (mínimo de 3 meses)", {
            "criterio": "descrição que aparece em 3 ou mais meses diferentes",
            "despesas_recorrentes": calculos.identificar_despesas_recorrentes(conexao, perfil_id),
        }

    # Saldo, receitas x despesas e endividamento usam os mesmos indicadores (receitas,
    # despesas, saldo e percentuais sobre a renda); muda so a frase da conclusao.
    if tipo_consulta in ("saldo", "receitas_despesas", "endividamento"):
        return "calcular_indicadores_saldo", {
            "mes_analisado": mes,
            "indicadores": calculos.calcular_indicadores_saldo(conexao, perfil_id, mes),
        }

    # Maior gasto e gasto por categoria: a categoria citada e escolhida depois, em
    # montar_conclusao, a partir da lista completa de categorias.
    if tipo_consulta in ("maior_gasto", "gastos_por_categoria"):
        return "calcular_total_por_categoria + identificar_maior_categoria_gasto", {
            "mes_analisado": mes,
            "maior_categoria": calculos.identificar_maior_categoria_gasto(conexao, perfil_id, mes),
            "categorias": calculos.calcular_total_por_categoria(conexao, perfil_id, mes),
            "total_de_despesas": calculos.calcular_total_despesas(conexao, perfil_id, mes),
        }

    # 'geral'
    # Visao geral: indicadores do periodo pedido e tambem do periodo completo, para a
    # conclusao poder mostrar os dois; mes_analisado indica o mes de referencia.
    mes_referencia = mes or calculos.mes_mais_recente(conexao, perfil_id)
    return "calcular_indicadores_saldo + identificar_maior_categoria_gasto", {
        "mes_analisado": mes_referencia,
        "indicadores": calculos.calcular_indicadores_saldo(conexao, perfil_id, mes),
        "indicadores_periodo_completo": calculos.calcular_indicadores_saldo(conexao, perfil_id),
        "maior_categoria": calculos.identificar_maior_categoria_gasto(conexao, perfil_id, mes),
    }


# Poe so a primeira letra em maiuscula; capitalize() poria o resto em minusculas. Usado
# porque o texto do periodo as vezes abre a frase.
def _primeira_maiuscula(texto):
    return texto[:1].upper() + texto[1:]


def _resposta_sim_ou_nao(pergunta, saldo):
    """
    'Sim.'/'Não.' quando a pergunta e fechada sobre o sinal do saldo
    ("Gastei mais que ganhei?", "Fechei no azul?"). None nos demais casos.
    """
    texto = sem_acento(pergunta).strip()
    # Perguntas abertas ('Quanto sobrou?', 'positivo ou negativo?') nao pedem sim/nao.
    if texto.startswith("quanto") or "positivo ou negativo" in texto:
        return None
    # Descobre se a pergunta questiona o lado negativo (gastei mais, deficit) ou o positivo
    # (sobrou, no azul); o sim/nao sai da comparacao com o sinal do saldo calculado.
    pergunta_por_negativo = _tem(texto, [
        r"gastei mais (do )?que", r"(ganhei|recebi) menos (do )?que", r"\b(ultrapass|super|exced)\w*", r"\bacima\b",
        r"\bmaior(es)? que\b", r"no (vermelho|negativo)\b", r"\bdeficit\b",
        r"\bnao (cobr|bast)\w*"])
    pergunta_por_positivo = _tem(texto, [
        r"gastei menos (do )?que", r"(ganhei|recebi) mais (do )?que", r"no (azul|positivo)\b", r"\bsobrou\b", r"\bsuperavit\b",
        r"\b(cobr|bast|sufici)\w*"])
    # O negativo e testado primeiro: 'nao cobriu' tambem casa com 'cobr' da lista positiva.
    # Saldo zero responde 'Nao.' nos dois casos (nem deficit nem sobra).
    if pergunta_por_negativo:
        return "Sim." if saldo < 0 else "Não."
    if pergunta_por_positivo:
        return "Sim." if saldo > 0 else "Não."
    return None


def _frase_do_saldo(indicadores):
    # Descreve o saldo com valor positivo e a palavra 'negativo (deficit)' quando ha deficit,
    # em vez de exibir um valor com sinal de menos.
    saldo = indicadores["saldo"]
    if saldo > 0:
        situacao = f"um saldo positivo de {formatos.moeda(saldo)}"
    elif saldo < 0:
        situacao = f"um saldo negativo (déficit) de {formatos.moeda(-saldo)}"
    else:
        situacao = "saldo zero"
    return situacao


def _frase_dos_percentuais(indicadores):
    """Explica os dois percentuais sem confundir comprometimento com deficit."""
    # Sem receitas, nao ha percentual sobre a renda (divisao por zero): a frase diz isso.
    if indicadores["comprometimento_renda_pct"] is None:
        return " Não houve receitas no período, então não é possível calcular percentuais sobre a renda."
    comprometimento = formatos.percentual(indicadores["comprometimento_renda_pct"])
    saldo_pct = indicadores["saldo_sobre_renda_pct"]
    # Deficit: as despesas passam de 100% da renda e o deficit e o excedente; os dois numeros
    # sao ditos separados para nao confundir comprometimento com deficit.
    if saldo_pct < 0:
        return (f" As despesas equivalem a {comprometimento} da renda; portanto o déficit "
                f"corresponde a {formatos.percentual(-saldo_pct)} da renda.")
    if saldo_pct > 0:
        return (f" As despesas equivalem a {comprometimento} da renda; sobraram "
                f"{formatos.percentual(saldo_pct)} da renda.")
    return f" As despesas equivalem a {comprometimento} da renda."


def montar_conclusao(pergunta, tipo_consulta, resultado, texto_periodo):
    """
    Frase principal da resposta, sempre com o periodo considerado explicito.
    Para os tipos numericos nunca devolve None: o LLM nao recebe a tarefa de
    tirar conclusoes numericas sozinho.
    """
    # Saldo e receitas x despesas: 'Sim.'/'Nao.' quando a pergunta e fechada, seguido dos
    # valores; so o tipo 'saldo' acrescenta os percentuais sobre a renda.
    if tipo_consulta in ("saldo", "receitas_despesas"):
        indicadores = resultado["indicadores"]
        resposta = _resposta_sim_ou_nao(pergunta, indicadores["saldo"])
        frase = (f"{_primeira_maiuscula(texto_periodo)} você recebeu "
                 f"{formatos.moeda(indicadores['receitas'])} e gastou "
                 f"{formatos.moeda(indicadores['despesas'])}, ficando com "
                 f"{_frase_do_saldo(indicadores)}.")
        if tipo_consulta == "saldo":
            frase += _frase_dos_percentuais(indicadores)
        return f"{resposta} {frase}" if resposta else frase

    # Endividamento: percentual da renda consumido pelas despesas; acima de 100%, explicita o
    # deficit para nao confundir comprometimento com deficit.
    if tipo_consulta == "endividamento":
        indicadores = resultado["indicadores"]
        # None = sem receita no periodo: explica o motivo em vez de dividir por zero.
        if indicadores["comprometimento_renda_pct"] is None:
            return (f"Não há receitas registradas {texto_periodo}, então não é possível "
                    f"calcular o comprometimento da renda.")
        frase = (f"{_primeira_maiuscula(texto_periodo)} suas despesas de "
                 f"{formatos.moeda(indicadores['despesas'])} consumiram "
                 f"{formatos.percentual(indicadores['comprometimento_renda_pct'])} da sua renda "
                 f"de {formatos.moeda(indicadores['receitas'])}.")
        # O sinal de menos transforma o saldo negativo em valor positivo, porque a frase ja diz
        # 'deficit' (evita 'deficit de -R$ 100,00').
        if indicadores["saldo"] < 0:
            frase += (f" Como passou de 100%, houve déficit de "
                      f"{formatos.moeda(-indicadores['saldo'])}, que corresponde a "
                      f"{formatos.percentual(-indicadores['saldo_sobre_renda_pct'])} da renda.")
        return frase

    # Maior gasto: categoria, valor e percentual ja calculados; sem despesas, diz isso.
    if tipo_consulta == "maior_gasto":
        maior = resultado["maior_categoria"]
        if not maior:
            return f"Não há despesas registradas {texto_periodo}."
        return (f"Sua maior categoria de gasto {texto_periodo} foi {maior['categoria']}, "
                f"com {formatos.moeda(maior['total'])} "
                f"({formatos.percentual(maior['percentual'])} das despesas desse período).")

    # Gasto por categoria: se a pergunta cita uma categoria, responde so sobre ela (ou diz que
    # nao ha despesa nela); senao lista as tres maiores (calculos devolve em ordem decrescente).
    if tipo_consulta == "gastos_por_categoria":
        categorias = {c["categoria"]: c for c in resultado["categorias"]}
        nome = categoria_citada(pergunta, NOMES_DAS_CATEGORIAS_DE_DESPESA)
        # Quatro saidas: categoria citada com gasto; citada sem gasto; nenhuma despesa; e as tres maiores.
        # Separar os casos evita responder R$ 0,00 sem explicar que nao ha registro.
        if nome and nome in categorias:
            item = categorias[nome]
            return (f"{_primeira_maiuscula(texto_periodo)} você gastou "
                    f"{formatos.moeda(item['total'])} com {nome} "
                    f"({formatos.percentual(item['percentual'])} das despesas desse período).")
        if nome:
            return f"Não há despesas com {nome} registradas {texto_periodo}."
        if not categorias:
            return f"Não há despesas registradas {texto_periodo}."
        principais = [f"{c['categoria']} ({formatos.moeda(c['total'])})"
                      for c in resultado["categorias"][:3]]
        return (f"{_primeira_maiuscula(texto_periodo)} suas maiores categorias de gasto foram "
                f"{_lista_por_extenso(principais)}.")

    # Comparacao: variacao da categoria citada ou, sem categoria, das despesas totais. O sentido
    # (aumentaram/diminuiram) vem do sinal da diferenca calculada, nunca do LLM.
    if tipo_consulta == "comparacao_mensal":
        comparacao = resultado["comparacao"]
        nome = categoria_citada(pergunta, NOMES_DAS_CATEGORIAS_DE_DESPESA)
        # Categoria citada: compara so ela. Sem categoria, o return final compara o total.
        if nome:
            por_categoria = {c["categoria"]: c for c in comparacao["por_categoria"]}
            if nome not in por_categoria:
                return f"Não há despesas com {nome} em nenhum dos dois meses ({texto_periodo})."
            item = por_categoria[nome]
            return (f"Seus gastos com {nome} {descrever_variacao(item['diferenca'])} "
                    f"{texto_periodo}: foram de {formatos.moeda(item['mes_a'])} para "
                    f"{formatos.moeda(item['mes_b'])}.")
        return (f"Suas despesas totais {descrever_variacao(comparacao['variacao_despesas']['diferenca'])} "
                f"{texto_periodo}: foram de {formatos.moeda(comparacao['totais_mes_a']['despesas'])} "
                f"para {formatos.moeda(comparacao['totais_mes_b']['despesas'])}.")

    # Recorrentes: quantidade encontrada e as tres primeiras descricoes (calculos ordena pelas
    # que aparecem em mais meses).
    if tipo_consulta == "despesas_recorrentes":
        recorrentes = resultado["despesas_recorrentes"]
        if not recorrentes:
            return (f"Não foram encontradas despesas que se repetem em 3 ou mais meses, "
                    f"{texto_periodo}.")
        principais = [r["descricao"].lower() for r in recorrentes[:3]]
        return (f"{_primeira_maiuscula(texto_periodo)}, foram encontradas {len(recorrentes)} "
                f"despesas que se repetem em 3 ou mais meses; as principais são "
                f"{_lista_por_extenso(principais)}.")

    # Geral: valores do periodo e maior categoria; se os indicadores do periodo diferem dos do
    # periodo completo, acrescenta o saldo do periodo completo (se iguais, seria repeticao).
    if tipo_consulta == "geral":
        indicadores = resultado["indicadores"]
        completo = resultado["indicadores_periodo_completo"]
        frase = (f"{_primeira_maiuscula(texto_periodo)} você recebeu "
                 f"{formatos.moeda(indicadores['receitas'])}, gastou "
                 f"{formatos.moeda(indicadores['despesas'])} e ficou com "
                 f"{_frase_do_saldo(indicadores)}.")
        # Partes opcionais da frase: so entram quando existem e acrescentam informacao.
        if resultado["maior_categoria"]:
            frase += f" A maior categoria de gasto foi {resultado['maior_categoria']['categoria']}."
        if indicadores != completo:
            frase += (f" No período completo registrado, o resultado foi "
                      f"{_frase_do_saldo(completo)}.")
        return frase

    # Tipos sem conclusao numerica (ex.: 'educativa'): a resposta sera escrita pelo LLM.
    return None


# Verificacao do complemento do LLM (proporcional ao escopo): o complemento
# e descartado quando cita numeros ou meses (proibido pela tarefa) ou quando
# usa termos que contrariam o sinal calculado. E uma checagem por palavras:
# pode descartar frases corretas (ex.: "evite ficar no vermelho" com saldo
# positivo) e nao detecta toda contradicao possivel. O texto descartado fica
# registrado no log para inspecao.
TERMOS_DE_SALDO_NEGATIVO = [r"\bdeficit\b", r"saldo negativo", r"no vermelho",
                            r"gastou mais (do )?que", r"despesas (foram )?maiores",
                            r"ultrapassa", r"superaram"]
TERMOS_DE_SALDO_POSITIVO = [r"\bsuperavit\b", r"saldo positivo", r"no azul",
                            r"\bsobrou\b", r"\beconomizou\b"]
# Termos de aumento/reducao, verificados so nas comparacoes entre meses.
TERMOS_DE_AUMENTO = [r"\baument", r"\bsubiu\b", r"\bsubiram\b", r"\bcresc", r"\balta\b"]
TERMOS_DE_REDUCAO = [r"\bdiminu", r"\bcaiu\b", r"\bcairam\b", r"\breduz", r"\bqueda\b"]


def verificar_complemento(complemento, tipo_consulta, resultado, pergunta):
    """Devolve (complemento_aceito, motivo_do_descarte_ou_None)."""
    # Mesma normalizacao das regras de classificacao, para os padroes casarem.
    texto = sem_acento(complemento or "").strip()
    if not texto:
        return "", "complemento vazio"
    # Regra 1: qualquer digito, 'R$' ou '%' descarta o complemento; a tarefa proibe numeros,
    # entao todo valor exibido vem do calculo.
    if re.search(r"\d|r\$|%", texto):
        return "", "complemento cita números, valores ou percentuais"
    # Regra 2: nome de mes descarta (a tarefa proibe meses; o periodo ja esta na conclusao).
    if any(re.search(rf"\b{nome}\b", texto) for nome in MESES_POR_NOME):
        return "", "complemento cita meses"

    # Regra 3: tipos com indicadores de saldo - termos de deficit com saldo >= 0, ou de sobra
    # com saldo < 0, contrariam o sinal calculado.
    saldo = None
    if "indicadores" in resultado:
        saldo = resultado["indicadores"]["saldo"]
    if saldo is not None:
        if saldo >= 0 and _tem(texto, TERMOS_DE_SALDO_NEGATIVO):
            return "", "complemento usa termos de déficit, mas o saldo calculado não é negativo"
        if saldo < 0 and _tem(texto, TERMOS_DE_SALDO_POSITIVO):
            return "", "complemento usa termos de saldo positivo, mas o saldo calculado é negativo"

    # Regra 4: na comparacao, o sentido citado (aumento/reducao) tem de bater com o sinal da
    # diferenca da categoria citada ou, sem categoria, das despesas totais.
    if tipo_consulta == "comparacao_mensal":
        comparacao = resultado["comparacao"]
        nome = categoria_citada(pergunta, NOMES_DAS_CATEGORIAS_DE_DESPESA)
        itens = {c["categoria"]: c for c in comparacao["por_categoria"]}
        # Usa a mesma diferenca que a conclusao mostrou ao usuario; depois, cada 'if' procura
        # palavras do sentido oposto ao sinal calculado.
        diferenca = (itens[nome]["diferenca"] if nome in itens
                     else comparacao["variacao_despesas"]["diferenca"])
        if diferenca > 0 and _tem(texto, TERMOS_DE_REDUCAO):
            return "", "complemento sugere redução, mas a diferença calculada é positiva"
        if diferenca < 0 and _tem(texto, TERMOS_DE_AUMENTO):
            return "", "complemento sugere aumento, mas a diferença calculada é negativa"
        if diferenca == 0 and (_tem(texto, TERMOS_DE_AUMENTO) or _tem(texto, TERMOS_DE_REDUCAO)):
            return "", "complemento sugere variação, mas a diferença calculada é zero"

    # Passou em todas as regras: complemento aceito, sem motivo de descarte.
    return complemento.strip(), None


# ---------------------------------------------------------------------------
# ETAPA 6: MONTAR O PROMPT
# ---------------------------------------------------------------------------

def montar_prompt_usuario(perfil, pergunta, tipo_consulta, resultado, trechos):
    """
    Monta o texto que sera enviado ao LLM.

    O prompt e dividido em secoes bem marcadas para que o modelo consiga
    distinguir o que sao NUMEROS JA CALCULADOS (que ele deve copiar) do que
    e MATERIAL EDUCATIVO (que ele deve usar para explicar).
    """
    partes = []

    # Identifica o perfil e reforca que os dados sao ficticios (RNF03).
    partes.append("### PERFIL SIMULADO")
    partes.append(f"Perfil {perfil['id']} — {perfil['nome']}: {perfil['descricao']}")
    partes.append("Todos os dados abaixo são fictícios, gerados por script.")

    partes.append("\n### PERGUNTA DO USUÁRIO")
    partes.append(pergunta)

    partes.append("\n### TIPO DE CONSULTA IDENTIFICADO PELO SISTEMA")
    partes.append(ROTULOS_DOS_TIPOS.get(tipo_consulta, tipo_consulta))

    # Numeros ja calculados, em JSON, com a ordem explicita de nao refazer contas (RNF05).
    # Pergunta conceitual chega com resultado vazio e o prompt diz que nao ha dados.
    partes.append("\n### RESULTADOS DETERMINÍSTICOS (calculados pelo sistema)")
    partes.append(
        "Estes valores foram calculados pelo módulo determinístico, em SQL e "
        "Python, diretamente sobre o banco de dados. Use-os exatamente como "
        "estão. NÃO refaça nenhuma conta e NÃO invente valores que não estejam aqui."
    )
    if resultado:
        # JSON porque identifica cada valor pelo nome do campo; ensure_ascii=False mantem os acentos.
        partes.append(json.dumps(resultado, ensure_ascii=False, indent=2))
    else:
        partes.append("Nenhum dado do perfil foi enviado: a pergunta é conceitual "
                      "e deve ser respondida apenas com os trechos educativos.")

    # Trechos recuperados pelo RAG, cada um com fonte, id e similaridade.
    partes.append("\n### TRECHOS EDUCATIVOS RECUPERADOS DA BASE DE CONHECIMENTO")
    if trechos:
        for trecho in trechos:
            partes.append(
                f"[Trecho {trecho['posicao']} | fonte: {trecho['documento']} | "
                f"id: {trecho['chunk_id']} | similaridade: {trecho['similaridade']}]\n"
                f"{trecho['texto']}"
            )
    else:
        # Sem trechos, o prompt avisa o modelo, para ele nao fingir que consultou a base.
        partes.append(
            "Nenhum trecho foi recuperado. Informe ao usuário que a base de "
            "conhecimento ainda não foi indexada."
        )

    # Escolhe a tarefa: com conclusao do sistema, o LLM so complementa; conceito, so explica
    # com os trechos; TAREFA_RESPOSTA fica como reserva para tipo sem conclusao. As
    # constantes TAREFA_* ficam abaixo; funciona porque so sao lidas quando a funcao executa.
    partes.append("\n### TAREFA")
    if resultado.get("conclusao"):
        partes.append(TAREFA_COMPLEMENTO.format(conclusao=resultado["conclusao"]))
    elif tipo_consulta == "educativa":
        partes.append(TAREFA_CONCEITO)
    else:
        partes.append(TAREFA_RESPOSTA)

    return "\n".join(partes)


# Instrucao final do prompt quando o sistema nao escreveu a resposta principal.
TAREFA_RESPOSTA = (
    "Responda à pergunta do usuário em no máximo três frases curtas, "
    "falando diretamente com ele. Comece pela resposta (o valor ou o fato "
    "principal, com o mês) e use só os valores necessários, copiados das "
    "seções acima. Não liste todos os dados e não use listas. Em "
    "comparações, o campo 'diferenca' já diz o resultado: positivo significa "
    "que o valor aumentou, negativo que diminuiu e zero que ficou igual. "
    "Se a pergunta pedir previsão, cotação ou indicação de banco ou "
    "investimento, responda apenas: \"Não faço previsões nem indico bancos "
    "ou investimentos. Posso explicar os seus dados registrados e conceitos "
    "de educação financeira.\""
)

# Pergunta sobre um conceito: so os trechos importam. Nenhum dado do perfil
# e enviado (o modelo chegou a aplicar o conceito aos numeros do usuario).
TAREFA_CONCEITO = (
    "A pergunta é sobre um conceito de educação financeira. Explique o conceito "
    "em no máximo três frases curtas, falando diretamente com o usuário e usando "
    "somente os trechos recuperados. Não cite valores, percentuais, meses nem "
    "dados do perfil do usuário. Se os trechos não explicarem o conceito, diga "
    "isso em uma frase."
)

# Quando o sistema ja escreveu a conclusao (etapa 4b), o LLM so complementa.
# Sem numeros, para que o complemento nao possa contradizer a conclusao.
TAREFA_COMPLEMENTO = (
    "O sistema já escreveu a resposta principal, que será mostrada ao usuário "
    "antes do seu texto: \"{conclusao}\" Escreva apenas UMA frase curta que "
    "complemente essa resposta com uma observação educativa, baseada nos "
    "trechos recuperados, falando diretamente com o usuário. Não repita a "
    "resposta principal, não escreva valores, percentuais nem meses e não "
    "contradiga a resposta principal."
)


# ---------------------------------------------------------------------------
# FLUXO COMPLETO
# ---------------------------------------------------------------------------

def responder(conexao, perfil, pergunta):
    """
    Executa o fluxo inteiro e devolve tudo o que a pagina precisa mostrar:
      - classificacao (classificar_pergunta) com esclarecimento para
        perguntas nao reconhecidas, sem supor a intencao;
      - periodo explicito: mes citado, periodo completo ou mes mais recente
        (dito na resposta); periodo nao suportado -> esclarecimento;
      - pergunta conceitual nao recebe dados do perfil;
      - frase principal deterministica para todos os tipos numericos;
      - complemento do LLM verificado e descartado se contrariar o calculo;
      - log com periodo, origem da resposta, configuracao da recuperacao e
        resultado da verificacao.
    O cronometro mede da classificacao ate a composicao da resposta; nao
    inclui a gravacao do log nem a renderizacao da pagina.
    """
    # Inicio do cronometro do tempo de resposta (RNF06).
    inicio = time.time()
    perfil_id = perfil["id"]
    # Meses com lancamentos do perfil: base para validar o periodo citado na pergunta.
    meses_disponiveis = calculos.listar_meses(conexao, perfil_id)

    # Etapa 3: tipo e periodo da pergunta, ambos decididos por codigo, nao pelo LLM.
    tipo_consulta = classificar_pergunta(pergunta)
    periodo = interpretar_periodo(pergunta, meses_disponiveis)

    # Valores iniciais: numa resposta fixa nada e calculado e o log registra 'nenhum'.
    resultado = {}
    calculo_executado = "nenhum"
    periodo_considerado = None
    resposta_fixa = None
    motivo_fixo = None
    conclusao = None

    # Fora do escopo, rastreabilidade e pergunta nao reconhecida: resposta fixa, sem calculo,
    # sem RAG e sem LLM.
    if tipo_consulta == "fora_do_escopo":
        resposta_fixa, motivo_fixo = RESPOSTA_FORA_DO_ESCOPO, "fora do escopo"
    elif tipo_consulta == "rastreabilidade":
        resposta_fixa, motivo_fixo = RESPOSTA_RASTREABILIDADE, "rastreabilidade"
    elif tipo_consulta == "esclarecimento":
        resposta_fixa, motivo_fixo = RESPOSTA_PERGUNTA_NAO_RECONHECIDA, "pergunta não reconhecida"
    # Conceito: nenhum dado do perfil (resultado vazio); segue so para RAG + LLM.
    elif tipo_consulta == "educativa":
        calculo_executado, resultado = executar_calculo(conexao, perfil_id, tipo_consulta, [])
        periodo_considerado = "não se aplica (pergunta conceitual)"
    else:
        # Tipos numericos: resolve o periodo; se nao der, esclarecimento fixo; se der, calcula
        # (etapa 4) e o codigo escreve a conclusao (etapa 4b).
        meses, periodo_considerado, texto_periodo, motivo = resolver_periodo(
            tipo_consulta, periodo, meses_disponiveis)
        if motivo:
            resposta_fixa = mensagem_de_esclarecimento(motivo, periodo, meses_disponiveis)
            motivo_fixo = f"esclarecimento de período ({motivo})"
            periodo_considerado = f"não calculado: {motivo} ({periodo.get('mencao')})"
        else:
            calculo_executado, resultado = executar_calculo(
                conexao, perfil_id, tipo_consulta, meses)
            # O periodo considerado vai junto do resultado, para aparecer no prompt e no log.
            resultado = {"periodo_considerado": periodo_considerado, **resultado}
            conclusao = montar_conclusao(pergunta, tipo_consulta, resultado, texto_periodo)
            # A conclusao entra no resultado: o prompt a usa na TAREFA_COMPLEMENTO e o log a guarda.
            if conclusao:
                resultado["conclusao"] = conclusao
                calculo_executado += " + montar_conclusao"

    # Recuperacao: so quando o LLM vai escrever algo.
    trechos, erro_do_rag = [], None
    if resposta_fixa is None:
        # Falha ou colecao vazia nao interrompe o fluxo: o erro e guardado e vai para o log.
        try:
            trechos = rag.recuperar_trechos(pergunta, configuracoes.RAG_TOP_K)
            if not trechos:
                erro_do_rag = "Recuperação RAG sem resultados (coleção vazia)."
        except Exception as problema:
            erro_do_rag = f"Falha na recuperação RAG: {problema}"

    # O prompt e montado sempre e devolvido a pagina, mesmo quando o LLM nao e chamado.
    prompt_sistema = configuracoes.ler_prompt_sistema()
    prompt_usuario = montar_prompt_usuario(perfil, pergunta, tipo_consulta, resultado, trechos)

    verificacao = None
    # Resposta fixa: imita o formato de saida de llm.gerar_resposta para que log e pagina
    # tratem todos os casos igual; o provedor 'sistema' deixa claro que nao houve LLM.
    if resposta_fixa is not None:
        saida_do_llm = {"texto": resposta_fixa, "erro": None,
                        "provedor": "sistema (resposta fixa)", "modelo": "nenhum"}
        origem = f"fixa ({motivo_fixo}), sem LLM"
    else:
        # Etapa 7: chama o LLM. So o Ollama real sem erro conta como LLM: o texto do mock (que so
        # repete os dados) nunca e aceito como complemento.
        saida_do_llm = llm.gerar_resposta(prompt_sistema, prompt_usuario)
        provedor = saida_do_llm["provedor"]
        llm_real_ok = provedor == "ollama" and not saida_do_llm["erro"]
        # Com conclusao: resposta = conclusao do codigo + complemento verificado (ou so a
        # conclusao, se descartado ou indisponivel). O texto original do LLM fica no log.
        if conclusao:
            # Comeca supondo que nao ha complemento; so muda se o LLM real respondeu. Assim, qualquer
            # falha resulta na conclusao calculada, sem texto nao verificado.
            complemento, motivo_descarte = "", "LLM real indisponível"
            if llm_real_ok:
                complemento, motivo_descarte = verificar_complemento(
                    limpar_complemento(saida_do_llm["texto"]), tipo_consulta, resultado, pergunta)
            # Guarda o que o LLM gerou, se foi aceito e por que foi descartado, para auditoria no log.
            verificacao = {
                "complemento_gerado": saida_do_llm["texto"] if llm_real_ok else None,
                "complemento_aceito": bool(complemento),
                "motivo_descarte": motivo_descarte,
            }
            # Copia o dicionario trocando so o texto; strip() tira o espaco final sem complemento.
            saida_do_llm = {**saida_do_llm, "texto": f"{conclusao} {complemento}".strip()}
            # Origem da resposta, gravada no log para separar o que veio do codigo e do LLM.
            if complemento:
                origem = "determinística + complemento do LLM (verificado)"
            elif llm_real_ok:
                origem = "determinística (complemento do LLM descartado)"
            else:
                origem = f"determinística (complemento indisponível: {provedor})"
        # Sem conclusao (conceito): a origem distingue mock, LLM real e falha, para que o mock
        # nunca seja contado como geracao de LLM na analise.
        elif provedor.startswith("mock"):
            origem = "simulada (mock) — não é geração de LLM"
        elif llm_real_ok:
            origem = "LLM (explicação conceitual)"
        else:
            origem = "nenhuma (falha do LLM)"

    # Fim do cronometro, antes da gravacao do log (ver docstring).
    tempo_resposta = time.time() - inicio

    # Junta os erros do RAG e do LLM em uma so mensagem para o log.
    erros = [mensagem for mensagem in (erro_do_rag, saida_do_llm["erro"]) if mensagem]
    erro_final = " | ".join(erros) if erros else None

    # Configuracao do indice RAG registrada no log, com a indicacao se a recuperacao rodou.
    configuracao = rag.informacoes_do_indice()
    configuracao["recuperacao_executada"] = resposta_fixa is None

    # Etapa 8: grava a consulta no log antes de devolver (RNF04), inclusive com erro ou
    # resposta fixa.
    # Argumentos nomeados porque sao muitos: evita trocar dois campos de lugar sem perceber.
    # Guarda entrada, calculo, trechos, parametros e saida, o necessario para auditar a resposta.
    consulta_id = logs.registrar_consulta(
        conexao,
        perfil_id=perfil_id,
        pergunta=pergunta,
        tipo_consulta=tipo_consulta,
        calculo_executado=calculo_executado,
        resultado_deterministico=resultado,
        versao_prompt=configuracoes.IDENTIFICADOR_PROMPT,
        llm_provedor=saida_do_llm["provedor"],
        llm_modelo=saida_do_llm["modelo"],
        llm_temperatura=configuracoes.LLM_TEMPERATURE,
        top_k=configuracoes.RAG_TOP_K,
        trechos=trechos,
        resposta=saida_do_llm["texto"],
        tempo_resposta=tempo_resposta,
        erro=erro_final,
        periodo_considerado=periodo_considerado,
        origem_resposta=origem,
        config_recuperacao=configuracao,
        verificacao_resposta=verificacao,
    )

    # Etapa 9: tudo o que a pagina mostra (resposta, dados, trechos, prompts, origem, erro).
    # Um unico dicionario, com as mesmas chaves em todos os caminhos (LLM, resposta fixa ou erro),
    # para o template nao precisar tratar cada caso. 'resultado_formatado' e o JSON para leitura.
    return {
        "consulta_id": consulta_id,
        "pergunta": pergunta,
        "tipo_consulta": tipo_consulta,
        "rotulo_do_tipo": ROTULOS_DOS_TIPOS.get(tipo_consulta, tipo_consulta),
        "calculo_executado": calculo_executado,
        "resultado_deterministico": resultado,
        "resultado_formatado": json.dumps(resultado, ensure_ascii=False, indent=2),
        "trechos": trechos,
        "prompt_sistema": prompt_sistema,
        "prompt_usuario": prompt_usuario,
        "resposta": saida_do_llm["texto"],
        "llm_provedor": saida_do_llm["provedor"],
        "llm_modelo": saida_do_llm["modelo"],
        "llm_temperatura": configuracoes.LLM_TEMPERATURE,
        "top_k": configuracoes.RAG_TOP_K,
        "tempo_resposta": round(tempo_resposta, 3),
        "erro": erro_final,
        "periodo_considerado": periodo_considerado,
        "origem_resposta": origem,
        "verificacao_resposta": verificacao,
        "llm_acionado": resposta_fixa is None,
    }
