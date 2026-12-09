"""
formatos.py
Funcoes de formatacao usadas nos templates (filtros do Jinja2).

Servem para exibir valores em Real brasileiro e datas no formato DD/MM/AAAA,
como pede o requisito RNF11. Ficam separadas para nao repetir formatacao
dentro do HTML.
"""

import re
from datetime import date

from markupsafe import Markup, escape

# Nomes dos meses COM acento/cedilha, pois sao exibidos ao usuario (a lista em
# assistente.py e sem acento, para comparar texto). Indice = numero do mes - 1.
NOMES_DOS_MESES = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]


def moeda(valor):
    """
    Formata um numero como Real brasileiro: 1234.5 -> 'R$ 1.234,50'.

    O Python formata como '1,234.50' (padrao americano). Trocamos os
    separadores usando um marcador temporario '#' para nao embaralhar.
    """
    # Valor ausente vira travessao, para a tela nao mostrar 'None'.
    if valor is None:
        return "—"
    texto = f"{float(valor):,.2f}"
    texto = texto.replace(",", "#").replace(".", ",").replace("#", ".")
    return f"R$ {texto}"


def data_br(data_iso):
    """Converte '2025-06-15' em '15/06/2025'."""
    if not data_iso:
        return "—"
    # Usa so os 10 primeiros caracteres (aceita data com hora); valor invalido e mostrado como
    # veio, para nao quebrar a pagina.
    try:
        return date.fromisoformat(str(data_iso)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return str(data_iso)


def data_hora_br(texto_iso):
    """Converte '2025-06-15T14:30:05' em '15/06/2025 14:30'."""
    if not texto_iso:
        return "—"
    # Aceita separador 'T' (ISO) ou espaco; reaproveita data_br e corta a hora em HH:MM.
    texto = str(texto_iso).replace("T", " ")
    partes = texto.split(" ")
    data_formatada = data_br(partes[0])
    hora = partes[1][:5] if len(partes) > 1 else ""
    return f"{data_formatada} {hora}".strip()


def mes_por_extenso(mes_iso):
    """Converte '2025-06' em 'junho de 2025'."""
    # Valor ausente ou curto demais para o formato AAAA-MM vira travessao.
    if not mes_iso or len(str(mes_iso)) < 7:
        return "—"
    ano = str(mes_iso)[:4]
    numero_do_mes = int(str(mes_iso)[5:7])
    return f"{NOMES_DOS_MESES[numero_do_mes - 1]} de {ano}"


def percentual(valor, casas=1):
    """Formata 43.27 como '43,3%'. Devolve '—' quando o valor nao existe."""
    if valor is None:
        return "—"
    # Uma casa decimal por padrao; o ponto decimal vira virgula (RNF11).
    return f"{valor:.{casas}f}".replace(".", ",") + "%"


def segundos(valor):
    """Formata um tempo de resposta: 1.2345 -> '1,23 s'."""
    if valor is None:
        return "—"
    return f"{float(valor):.2f}".replace(".", ",") + " s"


# '**texto**' dentro de uma mesma linha; '+?' pega o menor trecho, para que dois negritos
# na mesma linha nao virem um so.
PADRAO_NEGRITO = re.compile(r"\*\*([^*\n]+?)\*\*")


def negrito(texto):
    """
    Mostra '**texto**' da resposta do assistente como negrito.

    O texto e escapado ANTES da troca, entao qualquer HTML que o modelo
    escreva continua aparecendo como texto, e nunca e interpretado.
    """
    if not texto:
        return ""
    # Markup marca o resultado como seguro: o Jinja2 nao o escapa de novo e o <strong> aparece
    # como negrito (o resto ja foi escapado por escape()).
    return Markup(PADRAO_NEGRITO.sub(r"<strong>\1</strong>", str(escape(texto))))


def registrar_filtros(templates):
    """
    Registra todas as funcoes acima como filtros do Jinja2, permitindo
    escrever {{ valor | moeda }} dentro dos templates HTML.
    """
    templates.env.filters["moeda"] = moeda
    templates.env.filters["data_br"] = data_br
    templates.env.filters["data_hora_br"] = data_hora_br
    templates.env.filters["mes_por_extenso"] = mes_por_extenso
    templates.env.filters["percentual"] = percentual
    templates.env.filters["segundos"] = segundos
    templates.env.filters["negrito"] = negrito
