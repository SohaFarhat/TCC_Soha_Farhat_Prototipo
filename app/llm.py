"""
llm.py
Cliente do Modelo de Linguagem (LLM).

Este arquivo e o UNICO ponto do sistema que conversa com o modelo. Ele foi
separado de proposito: trocar o provedor ou o modelo nao deve exigir mudanca
em nenhum outro arquivo.

Provedores aceitos (definidos em LLM_PROVIDER, no .env):
    "ollama" -> chama um Ollama local por HTTP
    "mock"   -> monta uma resposta simulada, sem rede

Regras importantes do TCC atendidas aqui:
  - o LLM NUNCA calcula: ele so recebe numeros ja prontos no prompt;
  - se o servico estiver fora do ar, a aplicacao NAO cai: devolvemos um erro
    tratado, que e mostrado na tela e registrado no log;
  - blocos de raciocinio interno (<think>...</think>) sao removidos e a
    apresentacao e padronizada (sem titulos Markdown, numeros no padrao
    brasileiro) antes de a resposta ser exibida ou gravada.

Usamos urllib, da biblioteca padrao, para nao adicionar dependencias.
"""

import json
import re
import urllib.error
import urllib.request

from app import configuracoes


# ---------------------------------------------------------------------------
# LIMPEZA DA RESPOSTA
# ---------------------------------------------------------------------------

# Alguns modelos "pensam em voz alta" dentro de blocos <think>...</think>,
# <thinking>...</thinking> ou <reasoning>...</reasoning>. Esse conteudo nunca
# deve chegar ao usuario nem ao log (requisito RNF10 e item 10 do escopo).
PADRAO_RACIOCINIO = re.compile(
    r"<(think|thinking|reasoning)>.*?</\1>",
    re.DOTALL | re.IGNORECASE,
)

# Caso o modelo abra o bloco e nao feche (resposta cortada pelo limite).
PADRAO_RACIOCINIO_ABERTO = re.compile(
    r"<(think|thinking|reasoning)>.*$",
    re.DOTALL | re.IGNORECASE,
)


def remover_raciocinio_interno(texto):
    """Retira os blocos de raciocinio interno e devolve apenas a resposta final."""
    if not texto:
        return ""
    # Primeiro remove os blocos completos; depois, um bloco aberto e nao fechado ate o fim.
    limpo = PADRAO_RACIOCINIO.sub("", texto)
    limpo = PADRAO_RACIOCINIO_ABERTO.sub("", limpo)
    return limpo.strip()


# Mesmo orientado a escrever texto corrido, o modelo as vezes devolve titulos
# em Markdown ("### Valores") e copia os numeros do JSON no padrao americano
# ("5342.83"). Os ajustes abaixo sao deterministicos: nao mudam o conteudo,
# so a apresentacao.

# Linha de titulo: "### Valores" -> "**Valores**".
PADRAO_TITULO = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+(.+?)[ \t#]*$", re.MULTILINE)

# Marcador de lista com asterisco ou mais: "*   item" -> "- item".
PADRAO_MARCADOR_LISTA = re.compile(r"^([ \t]*)[*+][ \t]+", re.MULTILINE)

# Numero decimal no padrao americano, com ou sem milhar: 5342.83, 5,342.83,
# 27.7%. Nao pega numeros colados em letras (llama3.2), datas ou versoes
# (1.2.3) nem valores que ja estao no padrao brasileiro (1.250,00).
PADRAO_DECIMAL_AMERICANO = re.compile(
    r"(?<![\w.,])(\d{1,3}(?:,\d{3})+|\d+)\.(\d+)(?![\w]|[.,]\d)(\s?%)?"
)


# Valor ja com virgula, mas sem o ponto do milhar: 1250,00 -> 1.250,00.
PADRAO_VIRGULA_SEM_MILHAR = re.compile(r"(?<![\w.,])(\d{4,}),(\d{2})(?![\w]|[.,]\d)")


def numero_brasileiro(encontrado):
    """'5342.83' -> '5.342,83'; '836.1' -> '836,10'; '27.7%' -> '27,7%'."""
    # Grupo 1: parte inteira (sem as virgulas de milhar americanas); grupo 2: decimais;
    # grupo 3: '%' opcional.
    inteiro = int(encontrado.group(1).replace(",", ""))
    decimais = encontrado.group(2)
    sinal_percentual = encontrado.group(3) or ""
    # Valores em dinheiro chegam com uma ou duas casas e ficam sempre com duas;
    # percentuais e outros numeros mantem as casas que vieram.
    if not sinal_percentual and len(decimais) <= 2:
        decimais = decimais.ljust(2, "0")
    # Ponto de milhar: o Python separa com ',' e a virgula e trocada por '.'.
    milhar = f"{inteiro:,}".replace(",", ".")
    return f"{milhar},{decimais}{sinal_percentual}"


def padronizar_resposta(texto):
    """Troca titulos Markdown por negrito e numeros americanos pelo padrao brasileiro."""
    if not texto:
        return ""
    # Titulo -> negrito, retirando '**' internos para nao gerar negrito aninhado.
    texto = PADRAO_TITULO.sub(
        lambda m: f"**{m.group(1).replace('**', '').strip()}**", texto)
    # Marcadores '*' e '+' viram '-', mantendo a indentacao da lista.
    texto = PADRAO_MARCADOR_LISTA.sub(r"\1- ", texto)
    # Numeros americanos -> brasileiros; depois, ponto de milhar em valores que ja vieram com
    # virgula decimal (a primeira troca ja produz o ponto de milhar e nao e alterada).
    texto = PADRAO_DECIMAL_AMERICANO.sub(numero_brasileiro, texto)
    texto = PADRAO_VIRGULA_SEM_MILHAR.sub(
        lambda m: f"{int(m.group(1)):,}".replace(",", ".") + "," + m.group(2), texto)
    return texto


def limpar_resposta(texto):
    """Limpeza completa aplicada a toda resposta antes de exibir e gravar."""
    return padronizar_resposta(remover_raciocinio_interno(texto))


# ---------------------------------------------------------------------------
# PROVEDOR 1: OLLAMA
# ---------------------------------------------------------------------------

def chamar_ollama(prompt_sistema, prompt_usuario):
    """
    Envia o prompt para um Ollama rodando localmente e devolve o texto gerado.

    Usamos o endpoint /api/chat com stream desligado: assim recebemos a
    resposta inteira de uma vez, em um unico JSON, o que e mais simples.

    Levanta ConnectionError com uma mensagem em portugues quando algo falha,
    para que a rota consiga tratar o problema sem quebrar a aplicacao.
    """
    # Endereco montado a partir do .env (RNF12); rstrip evita '//' se a URL terminar em '/'.
    endereco = configuracoes.LLM_BASE_URL.rstrip("/") + "/api/chat"

    # Mensagens de sistema e de usuario separadas, como o /api/chat espera; a temperatura
    # vem da configuracao (.env) e e registrada no log de cada consulta.
    corpo = {
        "model": configuracoes.LLM_MODEL,
        "stream": False,
        "messages": [
            {"role": "system", "content": prompt_sistema},
            {"role": "user", "content": prompt_usuario},
        ],
        "options": {"temperature": configuracoes.LLM_TEMPERATURE},
    }

    # POST com o corpo em JSON codificado em UTF-8 (o prompt tem acentos).
    requisicao = urllib.request.Request(
        endereco,
        data=json.dumps(corpo).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        # Timeout configuravel: sem ele, um Ollama travado prenderia a requisicao. Resposta sem
        # 'message' devolve '' em vez de levantar KeyError.
        with urllib.request.urlopen(requisicao, timeout=configuracoes.LLM_TIMEOUT) as resposta:
            dados = json.loads(resposta.read().decode("utf-8"))
        return dados.get("message", {}).get("content", "")

    # Erro HTTP: 404 indica modelo nao baixado, entao a mensagem ensina o comando; outros
    # codigos mostram ate 300 caracteres do detalhe devolvido pelo Ollama.
    except urllib.error.HTTPError as problema:
        detalhe = problema.read().decode("utf-8", errors="ignore")[:300]
        if problema.code == 404:
            raise ConnectionError(
                f"O modelo '{configuracoes.LLM_MODEL}' não foi encontrado no Ollama. "
                f"Baixe-o com: ollama pull {configuracoes.LLM_MODEL}"
            )
        raise ConnectionError(f"O Ollama respondeu com erro {problema.code}: {detalhe}")

    # Servico fora do ar ou endereco errado (RNF07): a mensagem orienta a iniciar o Ollama.
    except urllib.error.URLError as problema:
        raise ConnectionError(
            f"Não foi possível conectar ao Ollama em {configuracoes.LLM_BASE_URL}. "
            f"Verifique se o serviço está em execução (comando: ollama serve). "
            f"Detalhe técnico: {problema.reason}"
        )

    # Qualquer outra falha (ex.: JSON invalido) tambem vira ConnectionError, o unico erro
    # tratado por gerar_resposta; assim a aplicacao nunca cai por causa do LLM.
    except Exception as problema:
        raise ConnectionError(f"Falha inesperada ao consultar o LLM: {problema}")


# ---------------------------------------------------------------------------
# PROVEDOR 2: MOCK (resposta simulada, sem rede)
# ---------------------------------------------------------------------------

def chamar_mock(prompt_sistema, prompt_usuario):
    """
    Monta uma resposta simulada a partir do proprio contexto recebido.

    Este provedor existe por dois motivos:
      1. permitir rodar os testes e apresentar o protótipo sem o Ollama
         instalado, sem alterar nenhuma outra parte do sistema;
      2. servir como "linha de base": como ele apenas repete os dados
         determinísticos, ele nunca inventa números.

    Ele nao e um modelo de linguagem e nao deve ser apresentado como tal na
    analise: os resultados academicos precisam ser obtidos com o LLM real.
    """
    # Recupera do prompt as duas secoes que interessam para montar a resposta.
    def extrair_secao(titulo):
        marcador = f"### {titulo}"
        if marcador not in prompt_usuario:
            return ""
        depois = prompt_usuario.split(marcador, 1)[1]
        return depois.split("###", 1)[0].strip()

    # O mock so repete a pergunta e os dados ja calculados pelo codigo; nao gera texto novo.
    pergunta = extrair_secao("PERGUNTA DO USUÁRIO")
    dados = extrair_secao("RESULTADOS DETERMINÍSTICOS (calculados pelo sistema)")

    # O texto ja comeca dizendo que e simulado, para nunca ser confundido com o LLM real.
    return (
        "[Resposta simulada — provedor 'mock', usado quando o LLM real não está "
        "disponível.]\n\n"
        f"Sobre a pergunta \"{pergunta}\", o sistema calculou previamente os "
        "valores abaixo, que não foram produzidos por inteligência artificial e "
        "sim pelo módulo determinístico:\n\n"
        f"{dados}\n\n"
        "Os trechos educativos recuperados da base de conhecimento aparecem na "
        "seção \"Trechos recuperados\" desta página. Lembre-se de que os dados "
        "são simulados e de que este protótipo tem finalidade apenas educativa."
    )


# ---------------------------------------------------------------------------
# FUNCAO PRINCIPAL
# ---------------------------------------------------------------------------

def gerar_resposta(prompt_sistema, prompt_usuario):
    """
    Gera a resposta do assistente.

    Devolve sempre um dicionario com o mesmo formato, o que simplifica o
    tratamento na rota e a gravacao no log:

        {
          "texto":    resposta final ja limpa (ou "" se falhou),
          "erro":     mensagem de erro (ou None se deu certo),
          "provedor": provedor realmente utilizado,
          "modelo":   nome do modelo realmente utilizado,
        }

    Quando o Ollama falha e LLM_FALLBACK_MOCK esta ligado, caimos no provedor
    "mock" e MESMO ASSIM registramos o erro original, para nao esconder a
    falha na analise dos registros.
    """
    # Provedor escolhido no .env (RNF12).
    provedor = configuracoes.LLM_PROVIDER

    # Mock configurado: resposta simulada, sem erro, identificada como 'mock' no log.
    if provedor == "mock":
        return {
            "texto": limpar_resposta(chamar_mock(prompt_sistema, prompt_usuario)),
            "erro": None,
            "provedor": "mock",
            "modelo": "mock",
        }

    # Provedor invalido no .env: devolve erro tratado em vez de levantar excecao.
    if provedor != "ollama":
        return {
            "texto": "",
            "erro": f"Provedor de LLM desconhecido: '{provedor}'. Use 'ollama' ou 'mock'.",
            "provedor": provedor,
            "modelo": configuracoes.LLM_MODEL,
        }

    # Ollama: em caso de sucesso, devolve o texto limpo (sem <think>, numeros brasileiros).
    try:
        texto = chamar_ollama(prompt_sistema, prompt_usuario)
        return {
            "texto": limpar_resposta(texto),
            "erro": None,
            "provedor": "ollama",
            "modelo": configuracoes.LLM_MODEL,
        }

    except ConnectionError as problema:
        # Falha: com a contingencia ligada, usa o mock, mas mantem o erro e marca o provedor como
        # 'mock (fallback)'; sem contingencia, texto vazio e o erro (a tela mostra, o log grava).
        mensagem_de_erro = str(problema)

        if configuracoes.LLM_FALLBACK_MOCK:
            return {
                "texto": limpar_resposta(
                    chamar_mock(prompt_sistema, prompt_usuario)),
                "erro": mensagem_de_erro,       # a falha continua registrada
                "provedor": "mock (fallback)",
                "modelo": "mock",
            }

        return {
            "texto": "",
            "erro": mensagem_de_erro,
            "provedor": "ollama",
            "modelo": configuracoes.LLM_MODEL,
        }


def verificar_disponibilidade():
    """
    Verifica se o LLM configurado esta acessivel.
    Usado na pagina do assistente para avisar o usuario antes de ele perguntar.
    Devolve (disponivel, mensagem).
    """
    # Mock nao depende de rede: sempre disponivel.
    if configuracoes.LLM_PROVIDER == "mock":
        return True, "Provedor 'mock' ativo: as respostas são simuladas, sem uso de LLM real."

    # /api/tags lista os modelos instalados; timeout curto (5 s) porque a verificacao e feita
    # ao abrir a pagina do assistente.
    endereco = configuracoes.LLM_BASE_URL.rstrip("/") + "/api/tags"
    try:
        with urllib.request.urlopen(endereco, timeout=5) as resposta:
            dados = json.loads(resposta.read().decode("utf-8"))

        modelos = [item.get("name", "") for item in dados.get("models", [])]
        # O Ollama costuma listar o modelo com a tag, por exemplo "llama3.2:latest".
        encontrado = any(nome.split(":")[0] == configuracoes.LLM_MODEL.split(":")[0]
                         for nome in modelos)

        # Ollama no ar, mas sem o modelo: lista os modelos disponiveis e o comando de instalacao.
        if not encontrado:
            return False, (
                f"O Ollama está em execução, mas o modelo '{configuracoes.LLM_MODEL}' "
                f"não está instalado. Modelos disponíveis: "
                f"{', '.join(modelos) if modelos else 'nenhum'}. "
                f"Instale com: ollama pull {configuracoes.LLM_MODEL}"
            )
        return True, f"Ollama disponível com o modelo '{configuracoes.LLM_MODEL}'."

    # Qualquer falha = Ollama indisponivel; o aviso lembra que o resto do sistema continua
    # funcionando (RNF07).
    except Exception:
        return False, (
            f"O Ollama não respondeu em {configuracoes.LLM_BASE_URL}. "
            f"Inicie o serviço com 'ollama serve'. O dashboard, o CRUD e os "
            f"cálculos continuam funcionando normalmente."
        )
