"""
rag.py
MECANISMO RAG (Geracao Aumentada por Recuperacao).

Este modulo faz tres coisas:
  1. divide os textos da base de conhecimento em pedacos (chunking);
  2. transforma cada pedaco em um vetor (embedding) e guarda no ChromaDB;
  3. recebe a pergunta do usuario, transforma em vetor e devolve os K pedacos
     mais parecidos, com a pontuacao de similaridade.

Importante: o RAG NAO calcula nada e NAO responde nada. Ele so encontra
trechos de texto. Os numeros continuam vindo de app/calculos.py.

O modelo de embeddings e carregado uma unica vez e reaproveitado, porque
carrega-lo demora alguns segundos.
"""

# Apenas biblioteca padrao aqui no topo: math (log do IDF), re (separar palavras),
# threading (trava do modelo) e unicodedata (remover acentos). As bibliotecas
# pesadas (chromadb, sentence_transformers) sao importadas dentro das funcoes,
# para que importar este modulo seja rapido e nao exija o PyTorch.
import math
import re
import threading
import unicodedata

from app import configuracoes

# Estes dois objetos sao caros de criar; guardamos em variaveis do modulo
# para carregar apenas na primeira vez que forem usados ("lazy loading").
_modelo_embedding = None
_colecao = None
# Evita carregar o modelo duas vezes ao mesmo tempo (pre-carregamento em
# segundo plano + primeira pergunta).
_trava_modelo = threading.Lock()


# ---------------------------------------------------------------------------
# 1) LEITURA DA BASE E CHUNKING
# ---------------------------------------------------------------------------

def ler_documentos():
    """
    Le todos os arquivos .md da pasta 'conhecimento'.
    Devolve uma lista de dicionarios: {"documento": nome, "texto": conteudo}.
    """
    documentos = []
    # sorted(): a ordem de leitura fica sempre a mesma (o glob nao garante ordem),
    # o que torna a indexacao reproduzivel. UTF-8 explicito por causa dos acentos.
    for caminho in sorted(configuracoes.PASTA_CONHECIMENTO.glob("*.md")):
        documentos.append({
            "documento": caminho.name,
            "texto": caminho.read_text(encoding="utf-8"),
        })
    return documentos


def dividir_em_chunks(texto, tamanho_em_palavras, sobreposicao_em_palavras):
    """
    Divide um texto em pedacos de tamanho fixo, com sobreposicao.

    A sobreposicao existe para que uma explicacao que fica na fronteira entre
    dois pedacos apareca inteira em pelo menos um deles. Sem ela, um conceito
    poderia ser cortado ao meio e nunca ser recuperado por completo.

    Exemplo com tamanho 100 e sobreposicao 20:
        chunk 1 -> palavras   0 a 100
        chunk 2 -> palavras  80 a 180
        chunk 3 -> palavras 160 a 260
    """
    # split() sem argumento separa por qualquer espaco em branco (inclusive
    # quebras de linha); texto vazio nao gera nenhum chunk.
    palavras = texto.split()
    if not palavras:
        return []

    # O passo e o quanto avancamos a cada pedaco. O max(1, ...) evita um
    # passo zero ou negativo, que causaria um laco infinito.
    passo = max(1, tamanho_em_palavras - sobreposicao_em_palavras)

    # Janela deslizante: recorta 'tamanho' palavras a partir de 'inicio' e
    # junta de volta em texto (a formatacao Markdown original vira espacos simples).
    chunks = []
    inicio = 0
    while inicio < len(palavras):
        pedaco = palavras[inicio:inicio + tamanho_em_palavras]
        chunks.append(" ".join(pedaco))
        # Se este pedaco ja chegou ao fim do texto, paramos.
        if inicio + tamanho_em_palavras >= len(palavras):
            break
        inicio += passo

    return chunks


def preparar_chunks():
    """
    Le a base de conhecimento e devolve todos os chunks prontos para indexar.

    Cada chunk recebe um identificador estavel no formato
    'nome_do_arquivo.md#numero', usado nos logs e no gabarito de validacao.
    """
    # Valores em palavras derivados dos tokens nominais (400/80 / 1,5 = 266/53).
    tamanho = configuracoes.chunk_em_palavras()
    sobreposicao = configuracoes.overlap_em_palavras()

    # Cada documento e segmentado separadamente (um chunk nunca mistura dois
    # arquivos); o numero do chunk recomeca em 0 em cada documento.
    todos = []
    for documento in ler_documentos():
        pedacos = dividir_em_chunks(documento["texto"], tamanho, sobreposicao)
        for numero, texto in enumerate(pedacos):
            todos.append({
                "chunk_id": f"{documento['documento']}#{numero}",
                "documento": documento["documento"],
                "posicao_no_documento": numero,
                "texto": texto,
            })
    return todos


# ---------------------------------------------------------------------------
# 2) MODELO DE EMBEDDINGS E COLECAO DO CHROMADB
# ---------------------------------------------------------------------------

# Excecoes proprias (filhas de RuntimeError) para que quem chama saiba
# distinguir "indice nao criado" de "indice feito com outro modelo" e o
# problema seja registrado no log com uma mensagem clara, em vez de falhar calado.
class IndiceIndisponivel(RuntimeError):
    """A colecao configurada nao existe (indice ainda nao criado)."""


class IndiceIncompativel(RuntimeError):
    """A colecao foi criada com um modelo de embeddings diferente do configurado."""


def obter_modelo_embedding():
    """
    Carrega (uma unica vez) o modelo de embeddings configurado no .env
    (RAG_MODELO_EMBEDDING; padrao: intfloat/multilingual-e5-base).

    Quando o modelo ja esta baixado, app/configuracoes.py liga o modo offline
    do Hugging Face, e o carregamento usa so a copia local (ver
    configuracoes.modelo_embedding_ja_baixado).
    """
    # 'global' porque a funcao altera a variavel do modulo (cache do modelo).
    # A trava garante que, se duas threads chegarem juntas, so uma carrega.
    # O import fica aqui dentro porque sentence_transformers importa o PyTorch,
    # que e lento; so e pago quando o modelo e realmente necessario.
    global _modelo_embedding
    with _trava_modelo:
        if _modelo_embedding is None:
            from sentence_transformers import SentenceTransformer
            _modelo_embedding = SentenceTransformer(configuracoes.RAG_MODELO_EMBEDDING)
    return _modelo_embedding


def pre_carregar():
    """
    Abre o indice e carrega o modelo de embeddings antes da primeira pergunta.
    Chamado em segundo plano quando o servidor sobe (app/main.py), porque a
    primeira importacao do PyTorch leva dezenas de segundos. Qualquer falha
    aqui e ignorada: ela volta a aparecer, registrada no log, na consulta.
    """
    # obter_colecao() abre o ChromaDB e, ao conferir a compatibilidade,
    # tambem carrega o modelo de embeddings (verificar_compatibilidade).
    try:
        obter_colecao()
    except Exception:
        pass


def limite_de_tokens_do_modelo():
    """Limite de entrada efetivo do modelo (acima dele o texto seria truncado)."""
    # max_seq_length e o limite configurado no SentenceTransformer (512 no e5-base).
    return int(obter_modelo_embedding().max_seq_length)


def contar_tokens(texto):
    """
    Conta os tokens com o TOKENIZADOR DO PROPRIO MODELO de embeddings,
    incluindo os tokens especiais (<s>, </s>). O prefixo ("passage: ") deve
    vir junto no texto, porque ele tambem ocupa espaco na entrada.
    """
    # truncation=False: queremos o tamanho real do texto, mesmo acima do limite,
    # justamente para detectar os trechos que o modelo cortaria.
    tokenizador = obter_modelo_embedding().tokenizer
    return len(tokenizador(texto, add_special_tokens=True, truncation=False)["input_ids"])


def revisao_do_modelo():
    """Commit do modelo no cache do Hugging Face (ou 'não identificada')."""
    # O cache do Hugging Face guarda cada versao em .../snapshots/<commit>/;
    # extraimos esse <commit> do caminho do config.json para registrar nos
    # metadados do indice exatamente qual revisao do modelo foi usada.
    # replace("\\", "/") normaliza o caminho do Windows. Qualquer falha (ex.:
    # modelo fora do cache) so faz a revisao ficar "não identificada".
    try:
        from huggingface_hub import try_to_load_from_cache
        caminho = try_to_load_from_cache(configuracoes.RAG_MODELO_EMBEDDING, "config.json")
        if isinstance(caminho, str) and "snapshots" in caminho.replace("\\", "/"):
            return caminho.replace("\\", "/").split("snapshots/")[1].split("/")[0]
    except Exception:
        pass
    return "não identificada"


def garantir_limite_de_tokens(chunks):
    """
    Confere cada chunk com o tokenizador do modelo e SUBDIVIDE os que
    ultrapassam o limite de entrada (o modelo cortaria o final sem avisar).
    Os chunks que cabem no limite ficam intactos, com o mesmo identificador -
    o gabarito de recuperacao continua valido. Um chunk subdividido recebe os
    identificadores 'arquivo.md#n.1', 'arquivo.md#n.2', ...

    Devolve (chunks_verificados, quantidade_de_chunks_subdivididos).
    """
    # So o prefixo do trecho ("passage: ") importa aqui: e ele que acompanha
    # o texto do chunk na hora de gerar o embedding.
    _, prefixo_do_trecho = configuracoes.prefixos_do_modelo()
    limite = limite_de_tokens_do_modelo()
    sobreposicao = configuracoes.overlap_em_palavras()

    verificados = []
    subdivididos = 0
    # Caso comum: o chunk cabe no limite e so ganha o campo "tokens" (a contagem
    # real, que depois vai para os metadados do indice).
    for chunk in chunks:
        tokens = contar_tokens(prefixo_do_trecho + chunk["texto"])
        if tokens <= limite:
            verificados.append({**chunk, "tokens": tokens})
            continue

        subdivididos += 1
        tamanho = len(chunk["texto"].split())
        # Reduz o tamanho em palavras ate todos os pedacos caberem no limite.
        # Cada rodada corta 20% (fator 0,8); a sobreposicao fica limitada a metade
        # do tamanho para o passo nunca ficar pequeno demais. tamanho == 1 encerra
        # o laco mesmo no pior caso, evitando laco infinito.
        while True:
            tamanho = max(1, int(tamanho * 0.8))
            pedacos = dividir_em_chunks(chunk["texto"], tamanho,
                                        min(sobreposicao, tamanho // 2))
            contagens = [contar_tokens(prefixo_do_trecho + p) for p in pedacos]
            if max(contagens) <= limite or tamanho == 1:
                break
        # Os subpedacos herdam os campos do chunk original (documento, posicao)
        # e recebem o sufixo .1, .2, ... no identificador.
        for numero, (pedaco, tokens) in enumerate(zip(pedacos, contagens), start=1):
            verificados.append({**chunk, "chunk_id": f"{chunk['chunk_id']}.{numero}",
                                "texto": pedaco, "tokens": tokens})
    return verificados, subdivididos


def gerar_embeddings(lista_de_textos, prefixo=""):
    """
    Transforma uma lista de textos em uma lista de vetores (listas de numeros).
    'prefixo' e o "query: " ou "passage: " exigido por alguns modelos
    (configuracoes.prefixos_do_modelo).
    """
    # encode() processa a lista inteira de uma vez (em lotes), mais rapido que
    # texto a texto. .tolist() converte o array numpy em lista Python, que e o
    # formato aceito pelo ChromaDB.
    modelo = obter_modelo_embedding()
    vetores = modelo.encode([prefixo + texto for texto in lista_de_textos],
                            show_progress_bar=False)
    return [vetor.tolist() for vetor in vetores]


def _cliente():
    """Cria o cliente persistente do ChromaDB (pasta dados/chroma), sem telemetria."""
    # Imports locais: o chromadb so e carregado quando o indice e realmente usado.
    import logging

    import chromadb
    from chromadb.config import Settings
    # Garante que a pasta do indice exista antes de o ChromaDB tentar abri-la.
    configuracoes.CAMINHO_CHROMA.mkdir(parents=True, exist_ok=True)
    # Telemetria desligada: o indice e local e nao deve depender de internet.
    # Mesmo desligada, o ChromaDB 0.6.3 ainda chama a biblioteca posthog, cuja
    # versao instalada mudou a assinatura de capture(); a chamada falha antes
    # de qualquer envio e so gera o aviso "Failed to send telemetry event".
    # Esse aviso e silenciado; nada e enviado pela rede.
    logging.getLogger("chromadb.telemetry.product.posthog").setLevel(logging.CRITICAL)
    return chromadb.PersistentClient(path=str(configuracoes.CAMINHO_CHROMA),
                                     settings=Settings(anonymized_telemetry=False))


def listar_colecoes():
    """Nomes de todas as colecoes do ChromaDB (as antigas sao preservadas)."""
    # Conforme a versao do ChromaDB, list_collections() devolve nomes (str) ou
    # objetos Collection; a expressao aceita os dois formatos.
    return sorted(c if isinstance(c, str) else c.name for c in _cliente().list_collections())


def obter_colecao(nome=None):
    """
    Abre a colecao configurada (RAG_NOME_COLECAO) ou a indicada em 'nome'.

    Usamos PersistentClient para que o indice fique salvo em disco, na pasta
    dados/chroma. Diferente da versao anterior, NAO cria uma colecao vazia
    quando ela nao existe: levanta IndiceIndisponivel, para que a ausencia do
    indice apareca no log em vez de virar uma recuperacao vazia silenciosa.
    Na primeira abertura, a compatibilidade com o modelo e conferida.
    """
    # Reaproveita a colecao ja aberta (cache do modulo) se for a mesma pedida;
    # assim a compatibilidade so e conferida uma vez por colecao.
    global _colecao
    nome = nome or configuracoes.RAG_NOME_COLECAO
    if _colecao is not None and _colecao.name == nome:
        return _colecao

    # get_collection (e nao get_or_create_collection) para nunca criar um
    # indice vazio sem querer. 'from problema' preserva o erro original do
    # ChromaDB na cadeia de excecoes, util para diagnostico.
    try:
        colecao = _cliente().get_collection(nome)
    except Exception as problema:
        raise IndiceIndisponivel(
            f"A coleção '{nome}' não existe no ChromaDB "
            f"({configuracoes.CAMINHO_CHROMA}). Execute "
            f"python scripts/indexar_conhecimento.py") from problema

    # So guarda no cache depois de conferir o modelo: um indice incompativel nunca e reutilizado.
    verificar_compatibilidade(colecao)
    _colecao = colecao
    return _colecao


def verificar_compatibilidade(colecao):
    """
    Impede consultar um indice gerado com outro modelo de embeddings:
      - colecoes do indice_v2 em diante guardam o nome do modelo;
      - colecoes antigas (sem esse metadado) sao conferidas pela dimensao.
    """
    # 1a conferencia: o nome do modelo gravado nos metadados da colecao.
    # Vetores de modelos diferentes nao sao comparaveis, mesmo com a mesma dimensao.
    metadados = colecao.metadata or {}
    modelo_do_indice = metadados.get("modelo_embedding")
    if modelo_do_indice and modelo_do_indice != configuracoes.RAG_MODELO_EMBEDDING:
        raise IndiceIncompativel(
            f"A coleção '{colecao.name}' foi gerada com '{modelo_do_indice}', mas o "
            f"modelo configurado é '{configuracoes.RAG_MODELO_EMBEDDING}'.")
    # Colecao vazia nao tem vetor para comparar; nada a conferir.
    if colecao.count() == 0:
        return
    # 2a conferencia: compara o tamanho de um vetor armazenado (amostra de 1)
    # com a dimensao que o modelo configurado gera (768 no e5-base).
    amostra = colecao.get(limit=1, include=["embeddings"])["embeddings"]
    dimensao = len(amostra[0])
    esperada = obter_modelo_embedding().get_sentence_embedding_dimension()
    if dimensao != esperada:
        raise IndiceIncompativel(
            f"A coleção '{colecao.name}' tem vetores de dimensão {dimensao}, mas o "
            f"modelo '{configuracoes.RAG_MODELO_EMBEDDING}' gera dimensão {esperada}.")


def metrica_da_colecao(colecao):
    """Metrica de distancia efetiva (o ChromaDB usa 'l2' quando nada e informado)."""
    # Lida da colecao (e nao assumida) para que colecoes antigas, criadas com
    # outra metrica, tenham a similaridade convertida corretamente.
    return (colecao.metadata or {}).get("hnsw:space", "l2")


def distancia_para_similaridade(distancia, metrica):
    """
    Converte a distancia devolvida pelo ChromaDB em similaridade do cosseno.
      cosine: distancia = 1 - cos         -> cos = 1 - distancia
      ip:     distancia = 1 - <a, b>      -> igual ao cosseno com vetores
                                             normalizados (caso do e5)
      l2:     distancia = ||a - b||^2     -> cos = 1 - distancia / 2 (idem)
    E uma medida de PROXIMIDADE entre vetores (-1 a 1), nao uma probabilidade
    nem um percentual de certeza.
    """
    # Com vetores de norma 1: ||a - b||^2 = 2 - 2*cos, daqui o "/ 2" no caso l2.
    # cosine e ip caem na mesma formula (1 - distancia).
    if metrica == "l2":
        return 1 - distancia / 2
    return 1 - distancia


def informacoes_do_indice():
    """Resumo da configuracao de recuperacao em uso, gravado em cada log."""
    # Parte que vem da configuracao (.env); os parametros BM25/RRF so entram
    # quando a estrategia e a hibrida, que e a unica que os usa.
    informacoes = {
        "estrategia": configuracoes.RAG_ESTRATEGIA,
        "modelo_embedding": configuracoes.RAG_MODELO_EMBEDDING,
        "colecao": configuracoes.RAG_NOME_COLECAO,
        "top_k": configuracoes.RAG_TOP_K,
    }
    if configuracoes.RAG_ESTRATEGIA == "hibrida":
        informacoes.update({"bm25_k1": BM25_K1, "bm25_b": BM25_B, "rrf_k": RRF_K})
    # Parte que vem do proprio indice (metadados gravados em indexar_base).
    # Colecoes antigas nao tem esses metadados: o texto padrao deixa isso explicito.
    # Se o indice nao abrir, o log registra o motivo em vez de interromper a consulta.
    try:
        colecao = obter_colecao()
        metadados = colecao.metadata or {}
        informacoes.update({
            "metrica": metrica_da_colecao(colecao),
            "versao_indice": metadados.get(
                "versao_indice", "não registrada (coleção anterior ao indice_v2)"),
            "revisao_modelo": metadados.get("revisao_modelo", "não registrada"),
            "chunk_palavras": metadados.get("chunk_palavras"),
            "overlap_palavras": metadados.get("overlap_palavras"),
            "quantidade_trechos": colecao.count(),
        })
    except Exception as problema:
        informacoes["situacao_indice"] = f"indisponível: {problema}"
    return informacoes


def indexar_base(nome_colecao=None, substituir=False, mostrar_progresso=True):
    """
    Cria um indice NOVO: le a base, confere os tokens com o tokenizador do
    modelo, gera os embeddings e grava no ChromaDB com os metadados que
    identificam a indexacao (modelo, revisao, segmentacao, versao).

    Uma colecao existente NUNCA e apagada sem pedido explicito
    (substituir=True): para reindexar, use outro nome (indice versionado).
    Devolve a quantidade de chunks indexados.
    """
    # Imports locais: so sao necessarios ao indexar (as versoes das bibliotecas
    # sao gravadas nos metadados, para reproducao).
    from datetime import datetime

    import chromadb
    import sentence_transformers

    # Segmenta a base; base vazia e erro (um indice vazio nao serviria para nada).
    nome = nome_colecao or configuracoes.RAG_NOME_COLECAO
    chunks = preparar_chunks()
    if not chunks:
        raise RuntimeError(
            f"Nenhum arquivo .md encontrado em {configuracoes.PASTA_CONHECIMENTO}"
        )
    chunks, subdivididos = garantir_limite_de_tokens(chunks)

    # Protecao contra perda de indice: colecao existente so e apagada com
    # substituir=True; o caminho normal e criar uma colecao com nome novo.
    cliente = _cliente()
    if nome in listar_colecoes():
        if not substituir:
            raise RuntimeError(
                f"A coleção '{nome}' já existe e foi preservada. Indexe com outro "
                f"nome (--colecao) ou use --substituir de forma explícita.")
        cliente.delete_collection(nome)

    if mostrar_progresso:
        print(f"Documentos lidos: {len(ler_documentos())}")
        print(f"Chunks gerados: {len(chunks)} "
              f"(subdivididos por excesso de tokens: {subdivididos})")
        print(f"Gerando embeddings com {configuracoes.RAG_MODELO_EMBEDDING}...")

    # Os trechos sao codificados com o prefixo "passage: " (o "query: " fica
    # para as perguntas), como exige a familia e5.
    textos = [chunk["texto"] for chunk in chunks]
    prefixo_da_pergunta, prefixo_do_trecho = configuracoes.prefixos_do_modelo()
    vetores = gerar_embeddings(textos, prefixo_do_trecho)
    tokens = [chunk["tokens"] for chunk in chunks]

    # metadata "hnsw:space": "cosine" define a distancia do cosseno. Os demais
    # campos identificam a indexacao e permitem detectar incompatibilidades.
    metadados_da_colecao = {
        "hnsw:space": "cosine",
        # Identificacao do modelo: permite recusar um indice feito com outro modelo de embeddings.
        "versao_indice": configuracoes.RAG_VERSAO_INDICE,
        "modelo_embedding": configuracoes.RAG_MODELO_EMBEDDING,
        "revisao_modelo": revisao_do_modelo(),
        "dimensao": len(vetores[0]),
        "prefixo_pergunta": prefixo_da_pergunta or "(nenhum)",
        "prefixo_trecho": prefixo_do_trecho or "(nenhum)",
        # Segmentacao: valores nominais, em palavras, e a contagem real de tokens dos trechos.
        "chunk_tokens_nominal": configuracoes.RAG_CHUNK_TOKENS,
        "overlap_tokens_nominal": configuracoes.RAG_OVERLAP_TOKENS,
        "chunk_palavras": configuracoes.chunk_em_palavras(),
        "overlap_palavras": configuracoes.overlap_em_palavras(),
        "tokens_minimo": min(tokens),
        "tokens_maximo": max(tokens),
        "limite_tokens_modelo": limite_de_tokens_do_modelo(),
        "contagem_tokens": "tokenizador do modelo, com prefixo e tokens especiais",
        "chunks_subdivididos": subdivididos,
        "quantidade_trechos": len(chunks),
        # Ambiente e data da indexacao, para diagnosticar diferencas de versao e reproduzir o indice.
        "versao_chromadb": chromadb.__version__,
        "versao_sentence_transformers": sentence_transformers.__version__,
        "criado_em": datetime.now().isoformat(timespec="seconds"),
    }
    # Grava tudo de uma vez: id estavel (o mesmo usado no gabarito e nos logs),
    # texto, vetor ja calculado (o ChromaDB nao gera embeddings por conta
    # propria aqui) e metadados de cada trecho.
    colecao = cliente.create_collection(name=nome, metadata=metadados_da_colecao)
    colecao.add(
        ids=[chunk["chunk_id"] for chunk in chunks],
        documents=textos,
        embeddings=vetores,
        metadatas=[{
            "documento": chunk["documento"],
            "posicao_no_documento": chunk["posicao_no_documento"],
            "tokens": chunk["tokens"],
        } for chunk in chunks],
    )

    global _colecao
    _colecao = None   # a proxima consulta reabre a colecao configurada

    if mostrar_progresso:
        print(f"Coleção '{nome}' salva em {configuracoes.CAMINHO_CHROMA}")
    return len(chunks)


def indice_esta_pronto():
    """
    Diz se ja existem chunks indexados (usado para avisar o usuario na tela).
    So conta os trechos da colecao, sem carregar o modelo de embeddings: a
    pagina do assistente abre rapido. A compatibilidade com o modelo continua
    sendo conferida em obter_colecao, na hora da recuperacao.
    """
    # Qualquer erro (colecao inexistente, pasta ausente) significa "nao pronto".
    try:
        return _cliente().get_collection(configuracoes.RAG_NOME_COLECAO).count() > 0
    except Exception:
        return False


# ---------------------------------------------------------------------------
# 3) BUSCA POR PALAVRAS (BM25)
#
# A busca semantica encontra trechos com o mesmo SENTIDO da pergunta, mas
# pode perder um trecho que usa exatamente as palavras dela (foi o caso de
# "comprometida" na consulta Q09). O BM25 faz o contrario: pontua os trechos
# pelas palavras em comum, dando mais peso as palavras raras na base.
# A recuperacao hibrida junta as duas listas (parte 4, abaixo).
# ---------------------------------------------------------------------------

# Palavras muito frequentes que nao ajudam a distinguir um trecho de outro.
# Lista curta e escrita a mao (artigos, preposicoes, pronomes), com e sem
# acento, para nao depender de biblioteca externa de stopwords.
PALAVRAS_IGNORADAS = set("""
a o e é de da do das dos em no na nos nas um uma uns umas para por com sem
que se ao aos à às ou mas mais como foi ser ter qual quais quanto meu minha
meus minhas seu sua seus suas isso isto esse essa este esta ele ela eles elas
eu você voce me te lhe nao não sim ja já muito pouco quando onde porque pois
""".split())


def separar_palavras(texto):
    """Minusculas, sem acentos e sem pontuacao; devolve a lista de palavras uteis."""
    # NFKD decompoe "ç" em "c" + cedilha (marca combinante); descartar as marcas
    # remove os acentos, para "credito" e "crédito" contarem como a mesma palavra.
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(letra for letra in texto if not unicodedata.combining(letra))
    # [a-z0-9]+ pega sequencias de letras/digitos (a pontuacao vira separador).
    # Descarta stopwords e palavras de 1 caractere, que nao discriminam trechos.
    return [palavra for palavra in re.findall(r"[a-z0-9]+", texto)
            if palavra not in PALAVRAS_IGNORADAS and len(palavra) > 1]


# Parametros usuais da literatura para o BM25, usados sem ajuste fino nas
# 13 perguntas de teste (docs/verificacao.md, secao 1.3).
BM25_K1 = 1.5
BM25_B = 0.75


class BM25:
    """
    Pontuacao BM25 (Robertson e Zaragoza, 2009) com os parametros usuais
    k1 = 1,5 (quanto a repeticao de uma palavra ainda conta) e b = 0,75
    (quanto trechos longos sao penalizados).
    """

    def __init__(self, textos, k1=BM25_K1, b=BM25_B):
        # Cada trecho vira sua lista de palavras uteis. O tamanho medio (avgdl)
        # e usado na normalizacao por tamanho; max(1, ...) evita divisao por zero.
        self.trechos = [separar_palavras(texto) for texto in textos]
        self.k1, self.b = k1, b
        self.tamanho_medio = sum(len(t) for t in self.trechos) / max(1, len(self.trechos))

        # IDF: palavras que aparecem em poucos trechos pesam mais.
        # Conta em quantos trechos cada palavra aparece (set: uma vez por trecho)
        # e aplica idf = ln(1 + (N - n + 0,5) / (n + 0,5)). O "1 +" dentro do log
        # mantem o IDF sempre positivo, mesmo para palavras presentes em quase todos.
        quantidade = len(self.trechos)
        em_quantos_trechos = {}
        for trecho in self.trechos:
            for palavra in set(trecho):
                em_quantos_trechos[palavra] = em_quantos_trechos.get(palavra, 0) + 1
        self.idf = {palavra: math.log(1 + (quantidade - n + 0.5) / (n + 0.5))
                    for palavra, n in em_quantos_trechos.items()}

    def pontuar(self, pergunta):
        """Devolve uma pontuacao por trecho, na mesma ordem dos textos recebidos."""
        palavras = separar_palavras(pergunta)
        pontuacoes = []
        # Formula BM25, somada para cada palavra da pergunta:
        #   idf * f * (k1 + 1) / (f + k1 * (1 - b + b * tamanho / tamanho_medio))
        # f = frequencia da palavra no trecho; a fracao satura com repeticoes (k1)
        # e penaliza trechos mais longos que a media (b). Palavra que nao existe
        # em nenhum trecho e ignorada (nao tem IDF).
        for trecho in self.trechos:
            total = 0.0
            for palavra in palavras:
                if palavra not in self.idf:
                    continue
                frequencia = trecho.count(palavra)
                total += self.idf[palavra] * frequencia * (self.k1 + 1) / (
                    frequencia + self.k1 * (1 - self.b + self.b * len(trecho) / self.tamanho_medio))
            pontuacoes.append(total)
        return pontuacoes


def ordenar_por_pontuacao(pontuacoes):
    """Devolve os indices do maior para o menor valor."""
    # Ordena os indices (e nao os valores) porque a fusao RRF trabalha com
    # posicoes de cada trecho no ranking. sorted() e estavel: empates mantem
    # a ordem original.
    return sorted(range(len(pontuacoes)), key=lambda i: pontuacoes[i], reverse=True)


# Constante usual do Reciprocal Rank Fusion (Cormack, Clarke e Buettcher, 2009).
RRF_K = 60


def fundir_rankings(*rankings):
    """
    Reciprocal Rank Fusion: cada lista da a cada trecho 1 / (60 + posicao).
    Somam-se os pontos das listas; um trecho bem colocado nas duas sobe.
    Devolve {indice: pontuacao}.
    """
    # O RRF usa so as POSICOES, nao os escores: assim junta a similaridade do
    # cosseno (-1 a 1) e o BM25 (sem limite) sem precisar normaliza-los.
    # O k = 60 suaviza a diferenca entre as primeiras posicoes.
    pontos = {}
    for ranking in rankings:
        for posicao, indice in enumerate(ranking, start=1):
            pontos[indice] = pontos.get(indice, 0.0) + 1 / (RRF_K + posicao)
    return pontos


# ---------------------------------------------------------------------------
# 4) RECUPERACAO
# ---------------------------------------------------------------------------

def recuperar_trechos(pergunta, top_k=None):
    """
    Recupera os 'top_k' trechos mais pertinentes para a pergunta.

    Devolve uma lista de dicionarios, do mais pertinente para o menos:
        {"posicao", "chunk_id", "documento", "texto",
         "similaridade", "distancia", "pontuacao"}

    Sobre os numeros (sao TRES escores diferentes, que nao se comparam):
      - 'similaridade' e a similaridade do cosseno entre a pergunta e o
        trecho (convertida da distancia do ChromaDB conforme a metrica da
        colecao); mede proximidade vetorial, nao certeza;
      - 'pontuacao_bm25' e o escore lexical (palavras em comum), so na hibrida;
      - 'pontuacao_rrf' e o escore de fusao (Reciprocal Rank Fusion), so na
        hibrida. E ele que define a ORDEM na hibrida; por isso um trecho pode
        aparecer acima de outro com similaridade um pouco maior.
      - 'pontuacao' e o escore que definiu a ordem (RRF ou similaridade),
        mantido para compatibilidade.
    'posicao_semantica' e 'posicao_lexical' sao as posicoes do trecho em cada
    ranking antes da fusao.

    Coleção ausente ou incompativel levanta IndiceIndisponivel/IndiceIncompativel;
    colecao vazia devolve lista vazia.
    """
    # Sem top_k explicito, usa o do .env (5).
    if top_k is None:
        top_k = configuracoes.RAG_TOP_K

    # obter_colecao() propaga IndiceIndisponivel/IndiceIncompativel de proposito:
    # quem chama registra o erro no log. Colecao vazia ou top_k <= 0: nada a buscar.
    colecao = obter_colecao()
    total = colecao.count()
    if total == 0 or top_k <= 0:
        return []
    metrica = metrica_da_colecao(colecao)

    # A pergunta recebe o prefixo "query: " (o par do "passage: " dos trechos).
    prefixo_da_pergunta, _ = configuracoes.prefixos_do_modelo()
    vetor_da_pergunta = gerar_embeddings([pergunta], prefixo_da_pergunta)[0]

    hibrida = configuracoes.RAG_ESTRATEGIA == "hibrida"

    # Na hibrida pedimos TODOS os trechos ordenados pela semantica, porque a
    # fusao precisa da posicao de cada um. A base e pequena (dezenas de
    # trechos), entao isso nao pesa.
    resposta = colecao.query(
        query_embeddings=[vetor_da_pergunta],
        n_results=total if hibrida else min(top_k, total),
        include=["documents", "metadatas", "distances"],
    )
    # O ChromaDB devolve uma lista por pergunta enviada; como enviamos uma so,
    # pegamos o indice [0]. As listas ja vem ordenadas da menor distancia
    # (mais parecido) para a maior.
    ids = resposta["ids"][0]
    textos = resposta["documents"][0]
    metadados = resposta["metadatas"][0]
    distancias = [float(d) for d in resposta["distances"][0]]
    similaridades = [distancia_para_similaridade(d, metrica) for d in distancias]

    # Na hibrida: BM25 sobre os MESMOS trechos devolvidos pelo ChromaDB (toda a
    # base), dois rankings de indices e fusao por RRF. Na semantica pura, a
    # ordem e a do ChromaDB e o escore de ordenacao e a propria similaridade.
    posicao_lexical = {}
    pontuacoes_bm25 = None
    if hibrida:
        ranking_semantico = list(range(len(ids)))          # ja vem ordenado
        pontuacoes_bm25 = BM25(textos).pontuar(pergunta)
        ranking_lexical = ordenar_por_pontuacao(pontuacoes_bm25)
        posicao_lexical = {indice: p for p, indice in enumerate(ranking_lexical, start=1)}
        pontos = fundir_rankings(ranking_semantico, ranking_lexical)
        # Cada indice aparece uma unica vez no dicionario (sem duplicatas);
        # o desempate pela posicao semantica deixa a ordem deterministica.
        escolhidos = sorted(pontos, key=lambda i: (-pontos[i], i))[:top_k]
    else:
        pontos = {i: similaridades[i] for i in range(len(ids))}
        escolhidos = list(range(len(ids)))[:top_k]

    # Monta o resultado na ordem final, com todos os escores arredondados para
    # exibicao e log. Campos so da hibrida ficam None na semantica (viram NULL
    # no banco). O RRF usa 6 casas porque seus valores sao pequenos (~0,03).
    trechos = []
    # 'i' e o indice do trecho no ranking semantico; 'posicao' e o lugar final. Guardar os dois
    # permite ver no log o quanto a fusao mudou a ordem.
    for posicao, i in enumerate(escolhidos, start=1):
        trechos.append({
            "posicao": posicao,
            "chunk_id": ids[i],
            "documento": metadados[i].get("documento", ""),
            "texto": textos[i],
            "metrica": metrica,
            "distancia": round(distancias[i], 4),
            "similaridade": round(similaridades[i], 4),
            "posicao_semantica": i + 1,
            "posicao_lexical": posicao_lexical.get(i),
            "pontuacao_bm25": round(pontuacoes_bm25[i], 4) if hibrida else None,
            "pontuacao_rrf": round(pontos[i], 6) if hibrida else None,
            "pontuacao": round(pontos[i], 6 if hibrida else 4),
        })
    return trechos
