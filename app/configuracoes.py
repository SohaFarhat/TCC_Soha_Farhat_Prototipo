"""
configuracoes.py
Centraliza TODAS as configuracoes do prototipo.

Nenhum outro arquivo deve ter caminho de pasta, nome de modelo ou numero
"magico" escrito no meio do codigo. Tudo vem daqui, e o que muda com
frequencia pode ser ajustado no arquivo .env sem mexer no codigo.

Optamos por ler o .env "na mao" (funcao carregar_env) para nao adicionar
mais uma biblioteca ao projeto. Sao poucas linhas e fica facil de explicar.
"""

# Apenas biblioteca padrao: os (variaveis de ambiente) e pathlib (caminhos
# que funcionam igual no Windows e no Linux).
import os
from pathlib import Path

# ---------------------------------------------------------------------------
# CAMINHOS DO PROJETO
# ---------------------------------------------------------------------------
# Path(__file__) e este arquivo; .parent e a pasta app; .parent.parent e a raiz.
PASTA_RAIZ = Path(__file__).resolve().parent.parent
PASTA_APP = PASTA_RAIZ / "app"
PASTA_DADOS = PASTA_RAIZ / "dados"
PASTA_CONHECIMENTO = PASTA_RAIZ / "conhecimento"
PASTA_TEMPLATES = PASTA_APP / "templates"
PASTA_ESTATICOS = PASTA_APP / "static"
PASTA_PROMPTS = PASTA_APP / "prompts"

# Arquivos de dados: o banco SQLite, o indice persistente do ChromaDB e os
# arquivos JSON usados na validacao da recuperacao (gabarito e perguntas).
CAMINHO_BANCO = PASTA_DADOS / "financeiro.db"
CAMINHO_CHROMA = PASTA_DADOS / "chroma"
CAMINHO_GABARITO = PASTA_DADOS / "gabarito_recuperacao.json"
CAMINHO_PERGUNTAS_TESTE = PASTA_DADOS / "perguntas_teste.json"


def carregar_env():
    """
    Le o arquivo .env da raiz do projeto e coloca cada chave nas variaveis
    de ambiente do processo. Linhas vazias e comentarios (#) sao ignorados.
    Variaveis que ja existirem no sistema NAO sao sobrescritas.
    """
    # Sem .env o projeto roda so com os valores padrao definidos abaixo.
    caminho_env = PASTA_RAIZ / ".env"
    if not caminho_env.exists():
        return

    # Formato CHAVE=valor. split("=", 1) corta so no primeiro "=", para que o
    # valor possa conter "=" (ex.: URLs). Aspas em volta do valor sao removidas.
    # Nao sobrescrever o ambiente permite ajustar algo pontualmente no terminal
    # sem editar o .env.
    for linha in caminho_env.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        chave = chave.strip()
        valor = valor.strip().strip('"').strip("'")
        if chave and chave not in os.environ:
            os.environ[chave] = valor


# Executado na importacao do modulo: as constantes abaixo ja leem o .env.
carregar_env()


def ler_texto(chave, padrao):
    """Le uma configuracao de texto do ambiente."""
    return os.environ.get(chave, padrao)


def ler_inteiro(chave, padrao):
    """Le uma configuracao numerica inteira; usa o padrao se o valor for invalido."""
    # Valor invalido no .env (ex.: "cinco") nao derruba a aplicacao: cai no padrao.
    try:
        return int(os.environ.get(chave, padrao))
    except ValueError:
        return padrao


def ler_decimal(chave, padrao):
    """Le uma configuracao numerica decimal; usa o padrao se o valor for invalido."""
    # Mesmo tratamento de ler_inteiro: valor invalido usa o padrao.
    try:
        return float(os.environ.get(chave, padrao))
    except ValueError:
        return padrao


# ---------------------------------------------------------------------------
# CONFIGURACOES DO LLM
# ---------------------------------------------------------------------------
# LLM_PROVIDER aceita:
#   "ollama" -> conversa com um Ollama local por HTTP
#   "mock"   -> resposta simulada, funciona offline (usado nos testes)
# Endereco padrao do Ollama local, modelo padrao, temperatura baixa (0,2) e
# tempo limite de 120 s por resposta. .lower() aceita "Ollama" ou "OLLAMA".
LLM_PROVIDER = ler_texto("LLM_PROVIDER", "ollama").lower()
LLM_BASE_URL = ler_texto("LLM_BASE_URL", "http://localhost:11434")
LLM_MODEL = ler_texto("LLM_MODEL", "llama3.2")
LLM_TEMPERATURE = ler_decimal("LLM_TEMPERATURE", 0.2)
LLM_TIMEOUT = ler_inteiro("LLM_TIMEOUT", 120)

# Quando o Ollama nao responde, cair automaticamente no provedor "mock"
# permite continuar a apresentacao sem derrubar a aplicacao.
LLM_FALLBACK_MOCK = ler_texto("LLM_FALLBACK_MOCK", "true").lower() == "true"

# ---------------------------------------------------------------------------
# CONFIGURACOES DO RAG
# ---------------------------------------------------------------------------
# Quantidade de trechos recuperados por pergunta (top-k = 5).
RAG_TOP_K = ler_inteiro("RAG_TOP_K", 5)

# O tamanho do chunk e da sobreposicao sao definidos em TOKENS (como pede o
# escopo). O chunking, porem, e feito por PALAVRAS, que e mais simples de
# implementar e de explicar. A constante abaixo faz a conversao aproximada:
# em portugues, uma palavra costuma virar cerca de 1,5 token.
# ATENCAO: os valores em tokens sao NOMINAIS. A contagem real, feita com o
# tokenizador do modelo de embeddings (rag.contar_tokens), fica gravada nos
# metadados da colecao; o rag.py tambem subdivide qualquer trecho que passe
# do limite de entrada do modelo, para que nada seja truncado sem aviso.
RAG_CHUNK_TOKENS = ler_inteiro("RAG_CHUNK_TOKENS", 400)
RAG_OVERLAP_TOKENS = ler_inteiro("RAG_OVERLAP_TOKENS", 80)
TOKENS_POR_PALAVRA = 1.5

# Modelo de embeddings multilingue (e5-base), escolhido na comparacao de
# docs/verificacao.md, secao 1.3 (melhor resultado entre os modelos testados).
RAG_MODELO_EMBEDDING = ler_texto(
    "RAG_MODELO_EMBEDDING", "intfloat/multilingual-e5-base"
)


def modelo_embedding_ja_baixado(nome=None):
    """
    Diz se o modelo de embeddings ja esta no cache local do Hugging Face
    (pasta ~/.cache/huggingface/hub, ou a indicada em HF_HOME / HF_HUB_CACHE).
    """
    # Reproduz a regra de localizacao do cache do Hugging Face: HF_HUB_CACHE,
    # senao HF_HOME/hub, senao ~/.cache/huggingface/hub. O modelo "org/nome" fica
    # em models--org--nome/snapshots; basta existir um snapshot para contar como baixado.
    # A verificacao e feita so pelo sistema de arquivos, sem importar o PyTorch.
    nome = nome or RAG_MODELO_EMBEDDING
    cache = os.environ.get("HF_HUB_CACHE") or os.path.join(
        os.environ.get("HF_HOME", os.path.join(Path.home(), ".cache", "huggingface")), "hub")
    snapshots = Path(cache) / ("models--" + nome.replace("/", "--")) / "snapshots"
    return snapshots.is_dir() and any(snapshots.iterdir())


# Funcionamento sem internet: com o modelo ja baixado, o Hugging Face passa a
# usar somente a copia local. Sem isso, sem rede, cada carregamento esperaria
# varios minutos por respostas do site (e poderia montar o modelo sem a etapa
# de normalizacao). Na primeira execucao, sem o modelo, a rede continua liberada.
# Para forcar a consulta a rede, defina HF_HUB_OFFLINE=0 no ambiente.
# setdefault: respeita um valor ja definido no ambiente (ex.: HF_HUB_OFFLINE=0).
if modelo_embedding_ja_baixado():
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
# Colecao atual (indice_v2). A colecao antiga "educacao_financeira" continua
# no mesmo ChromaDB, mas so e usada se for indicada no .env.
RAG_NOME_COLECAO = ler_texto("RAG_NOME_COLECAO", "educacao_financeira_idx2")

# Pre-carrega o indice e o modelo de embeddings em segundo plano quando o
# servidor sobe, para que a primeira pergunta nao espere a importacao do
# PyTorch. Os testes desligam (tests/conftest.py).
RAG_PRE_CARREGAR = ler_texto("RAG_PRE_CARREGAR", "true").lower() == "true"

# Versao da indexacao gravada nos metadados de cada colecao criada por
# rag.indexar_base(). Colecoes antigas (sem esses metadados) continuam
# utilizaveis, mas sao conferidas pela dimensao dos vetores.
RAG_VERSAO_INDICE = ler_texto("RAG_VERSAO_INDICE", "indice_v2")

# Estrategia de recuperacao:
#   "hibrida"   -> junta a busca semantica (embeddings) com a busca por
#                  palavras (BM25), por Reciprocal Rank Fusion
#   "semantica" -> apenas embeddings (protocolo da primeira rodada)
# A escolha foi feita pela rodada de scripts/comparar_recuperacao.py
# (docs/verificacao.md, secao 1.3).
RAG_ESTRATEGIA = ler_texto("RAG_ESTRATEGIA", "hibrida").lower()


def prefixos_do_modelo():
    """
    A familia de modelos e5 foi treinada com os prefixos "query: " (pergunta)
    e "passage: " (trecho) e perde qualidade sem eles. Os demais modelos nao
    usam prefixo. Devolve (prefixo_da_pergunta, prefixo_do_trecho).
    """
    # Deteccao pelo nome do modelo: qualquer variante e5 (small/base/large) recebe os prefixos.
    if "e5" in RAG_MODELO_EMBEDDING.lower():
        return "query: ", "passage: "
    return "", ""


def chunk_em_palavras():
    """Converte o tamanho do chunk de tokens para palavras."""
    # 400 / 1,5 = 266,6; int() trunca para 266 palavras.
    return int(RAG_CHUNK_TOKENS / TOKENS_POR_PALAVRA)


def overlap_em_palavras():
    """Converte a sobreposicao de tokens para palavras."""
    # 80 / 1,5 = 53,3; int() trunca para 53 palavras.
    return int(RAG_OVERLAP_TOKENS / TOKENS_POR_PALAVRA)


# ---------------------------------------------------------------------------
# PROMPT DE SISTEMA
# ---------------------------------------------------------------------------
# O assistente tem um unico prompt, em app/prompts/assistente.txt. Seu
# identificador e gravado na coluna 'versao_prompt' de cada consulta nova
# (a coluna e obrigatoria no banco), mas nao e exibido na interface.
#
# As consultas antigas guardam o identificador do prompt da epoca
# (assistente_v1 a assistente_v4). Esses valores NAO sao alterados; os
# textos correspondentes ficam em app/prompts/historico/, para que o detalhe
# de um log antigo mostre o prompt com que ele foi gerado.
IDENTIFICADOR_PROMPT = "assistente"
PASTA_PROMPTS_HISTORICOS = PASTA_PROMPTS / "historico"


def caminho_prompt(identificador=None):
    """
    Caminho do prompt de sistema. Sem 'identificador', o prompt do assistente;
    com o identificador gravado em um log antigo, o texto usado naquela consulta.
    """
    # Procura primeiro em app/prompts/ (prompt atual); se nao existir, usa a
    # copia em app/prompts/historico/ (prompts antigos assistente_v1 a v4).
    nome = f"{identificador or IDENTIFICADOR_PROMPT}.txt"
    atual = PASTA_PROMPTS / nome
    return atual if atual.exists() else PASTA_PROMPTS_HISTORICOS / nome


def ler_prompt_sistema(identificador=None):
    """Le o texto do prompt de sistema."""
    # strip() remove espacos e quebras de linha nas pontas do arquivo.
    return caminho_prompt(identificador).read_text(encoding="utf-8").strip()


# ---------------------------------------------------------------------------
# DADOS SIMULADOS
# ---------------------------------------------------------------------------
# Geracao dos dados simulados: seed fixa (mesmos lancamentos a cada geracao),
# 6 meses de historico terminando em junho de 2025.
SEED_DADOS = ler_inteiro("SEED_DADOS", 42)      # seed fixa -> dados reproduziveis
MESES_SIMULADOS = ler_inteiro("MESES_SIMULADOS", 6)
MES_FINAL_SIMULADO = ler_texto("MES_FINAL_SIMULADO", "2025-06")
