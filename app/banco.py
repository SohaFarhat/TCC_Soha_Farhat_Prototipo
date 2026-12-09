"""
banco.py
Conexao com o SQLite e criacao das tabelas.

Escolhemos o modulo sqlite3 da propria biblioteca padrao do Python, sem ORM.
Assim o SQL fica visivel no codigo, o que ajuda a explicar o funcionamento do
modulo deterministico na apresentacao.

Para criar o banco manualmente:
    python -m app.banco
"""

import sqlite3

from app import configuracoes


def abrir_conexao():
    """
    Abre uma conexao com o banco SQLite.

    - row_factory = sqlite3.Row faz cada linha se comportar como um dicionario
      (linha["valor"]), o que deixa o codigo mais legivel.
    - O PRAGMA liga a verificacao de chaves estrangeiras, que no SQLite vem
      desligada por padrao.
    """
    # Cria a pasta dados/ se faltar: o sqlite3 cria o arquivo .db, mas nao a pasta.
    # Cada chamada abre uma conexao nova; quem chama e responsavel por fecha-la.
    configuracoes.PASTA_DADOS.mkdir(parents=True, exist_ok=True)
    conexao = sqlite3.connect(configuracoes.CAMINHO_BANCO)
    conexao.row_factory = sqlite3.Row
    conexao.execute("PRAGMA foreign_keys = ON")
    return conexao


# ---------------------------------------------------------------------------
# TABELAS
# ---------------------------------------------------------------------------

# Cada tabela e um texto SQL (DDL) visivel, sem ORM. "IF NOT EXISTS" torna a
# criacao idempotente: rodar de novo nao apaga nem duplica nada.
# perfis: os 3 perfis simulados; id fixo (sem AUTOINCREMENT), definido na carga,
# porque e citado diretamente no codigo e nos scripts de geracao.
SQL_PERFIS = """
CREATE TABLE IF NOT EXISTS perfis (
    id        INTEGER PRIMARY KEY,
    nome      TEXT NOT NULL,
    descricao TEXT NOT NULL
);
"""

# categorias: nome UNIQUE evita categoria duplicada; o CHECK restringe o tipo
# a receita/despesa (integridade de dominio). Tambem com id fixo.
SQL_CATEGORIAS = """
CREATE TABLE IF NOT EXISTS categorias (
    id   INTEGER PRIMARY KEY,
    nome TEXT NOT NULL UNIQUE,
    tipo TEXT NOT NULL CHECK (tipo IN ('receita', 'despesa'))
);
"""

# lancamentos: AUTOINCREMENT para que um id ja usado nunca seja reaproveitado
# depois de uma exclusao. Data em TEXT AAAA-MM-DD porque o SQLite nao tem tipo
# de data; o formato ISO ordena certo e permite extrair o mes com substr(data, 1, 7).
# valor em REAL: o SQLite nao tem DECIMAL (limitacao assumida, ver modelagem_banco.md).
# Sem ON DELETE CASCADE: perfis e categorias sao fixos e nao devem ser apagados.
# O valor e sempre positivo; quem diz se soma ou subtrai e a coluna "tipo".
SQL_LANCAMENTOS = """
CREATE TABLE IF NOT EXISTS lancamentos (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    perfil_id    INTEGER NOT NULL,
    categoria_id INTEGER NOT NULL,
    tipo         TEXT NOT NULL CHECK (tipo IN ('receita', 'despesa')),
    descricao    TEXT NOT NULL,
    valor        REAL NOT NULL CHECK (valor > 0),
    data         TEXT NOT NULL,                 -- formato AAAA-MM-DD
    FOREIGN KEY (perfil_id) REFERENCES perfis (id),
    FOREIGN KEY (categoria_id) REFERENCES categorias (id)
);
"""

# Uma linha por pergunta feita ao assistente. E a base da rastreabilidade:
# guarda o calculo executado, o resultado, o prompt usado e a resposta.
# NOT NULL so nos campos de identificacao (data_hora, perfil, pergunta, tipo,
# versao_prompt), obrigatorios mesmo quando a consulta termina em erro; os
# demais podem faltar (ex.: resposta vazia quando o LLM falha). JSON guardado em TEXT.
SQL_CONSULTAS = """
CREATE TABLE IF NOT EXISTS consultas (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    data_hora                TEXT NOT NULL,
    perfil_id                INTEGER NOT NULL,
    pergunta                 TEXT NOT NULL,
    tipo_consulta            TEXT NOT NULL,
    calculo_executado        TEXT,   -- nome da funcao/consulta deterministica
    resultado_deterministico TEXT,   -- JSON com os numeros calculados
    versao_prompt            TEXT NOT NULL,
    llm_provedor             TEXT,
    llm_modelo               TEXT,
    llm_temperatura          REAL,
    top_k                    INTEGER,
    resposta                 TEXT,
    tempo_resposta           REAL,   -- em segundos
    erro                     TEXT,
    FOREIGN KEY (perfil_id) REFERENCES perfis (id)
);
"""

# Os trechos que o RAG recuperou para cada consulta, com a pontuacao.
# ON DELETE CASCADE: apagar uma consulta apaga seus trechos, sem deixar orfaos.
# O texto do trecho e copiado aqui para o log continuar legivel mesmo se o
# indice for refeito. "posicao" e a ordem final em que o trecho foi entregue ao
# assistente: na estrategia hibrida e a ordem do RRF, nao necessariamente a de
# maior similaridade. (Bancos ja criados guardam o texto antigo deste comentario
# SQL; isso nao muda nada, pois o comentario nao afeta a tabela.)
SQL_CHUNKS_RECUPERADOS = """
CREATE TABLE IF NOT EXISTS chunks_recuperados (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    consulta_id  INTEGER NOT NULL,
    posicao      INTEGER NOT NULL,   -- 1 = primeiro na ordem final da recuperacao
    chunk_id     TEXT NOT NULL,
    documento    TEXT NOT NULL,
    texto        TEXT NOT NULL,
    similaridade REAL NOT NULL,
    FOREIGN KEY (consulta_id) REFERENCES consultas (id) ON DELETE CASCADE
);
"""

# consulta_id UNIQUE garante no maximo uma avaliacao por consulta (relacao 1:1);
# os CHECK limitam cada nota ao intervalo 1 a 5.
# Tabela historica: notas de 1 a 5 de etapas anteriores do desenvolvimento.
# Permanece no banco para preservar o historico; nao e usada pela interface.
SQL_AVALIACOES = """
CREATE TABLE IF NOT EXISTS avaliacoes (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    consulta_id         INTEGER NOT NULL UNIQUE,
    aderencia_dados     INTEGER NOT NULL CHECK (aderencia_dados     BETWEEN 1 AND 5),
    consistencia        INTEGER NOT NULL CHECK (consistencia        BETWEEN 1 AND 5),
    clareza             INTEGER NOT NULL CHECK (clareza             BETWEEN 1 AND 5),
    rastreabilidade     INTEGER NOT NULL CHECK (rastreabilidade     BETWEEN 1 AND 5),
    utilidade_educativa INTEGER NOT NULL CHECK (utilidade_educativa BETWEEN 1 AND 5),
    ausencia_alucinacao INTEGER NOT NULL CHECK (ausencia_alucinacao BETWEEN 1 AND 5),
    media               REAL NOT NULL,
    falha_grave         TEXT,        -- vazio quando nao houve falha grave
    observacao          TEXT,
    FOREIGN KEY (consulta_id) REFERENCES consultas (id) ON DELETE CASCADE
);
"""

# Ordem importa: as tabelas referenciadas (perfis, categorias, consultas)
# sao criadas antes das que tem chave estrangeira para elas.
TODAS_AS_TABELAS = [
    SQL_PERFIS,
    SQL_CATEGORIAS,
    SQL_LANCAMENTOS,
    SQL_CONSULTAS,
    SQL_CHUNKS_RECUPERADOS,
    SQL_AVALIACOES,
]


# ---------------------------------------------------------------------------
# DADOS FIXOS (perfis e categorias)
# ---------------------------------------------------------------------------

# Tuplas (id, nome, descricao) no formato esperado pelo executemany abaixo.
PERFIS = [
    (1, "Orçamento equilibrado",
     "Receitas e despesas recorrentes, com saldo geralmente positivo."),
    (2, "Pressão de despesas sobre a renda",
     "Despesas próximas ou superiores à renda, permitindo identificar déficit."),
    (3, "Maior complexidade e variabilidade",
     "Múltiplas receitas e despesas variáveis, com categorias diversificadas."),
]

# Categorias fixas de receita e despesa usadas na geracao dos dados simulados.
# (id, nome, tipo)
# Ids fixos para que os lancamentos apontem sempre para a mesma categoria. O tipo fica aqui
# para o crud.py recusar, por exemplo, uma despesa na categoria salario.
CATEGORIAS = [
    (1, "moradia", "despesa"),
    (2, "alimentação", "despesa"),
    (3, "transporte", "despesa"),
    (4, "saúde", "despesa"),
    (5, "educação", "despesa"),
    (6, "lazer", "despesa"),
    (7, "contas", "despesa"),
    (8, "compras", "despesa"),
    (9, "cartão de crédito", "despesa"),
    (10, "investimentos", "despesa"),
    (11, "salário", "receita"),
    (12, "renda extra", "receita"),
    (13, "transferências", "receita"),
]


# Colunas acrescentadas depois da criacao das tabelas (migracao compativel).
# Sao adicionadas com ALTER TABLE ... ADD COLUMN, que preserva todas as linhas
# existentes. Nas consultas antigas esses campos ficam NULL: a configuracao
# atual NUNCA e atribuida retroativamente a registros anteriores.
COLUNAS_ADICIONAIS = {
    "consultas": [
        ("periodo_considerado", "TEXT"),   # mes/periodo usado no calculo
        ("origem_resposta", "TEXT"),       # deterministica, LLM, mock, fixa...
        ("config_recuperacao", "TEXT"),    # JSON: estrategia, modelo, colecao, indice
        ("verificacao_resposta", "TEXT"),  # JSON: complemento do LLM aceito/descartado
    ],
    "chunks_recuperados": [
        ("posicao_semantica", "INTEGER"),  # posicao no ranking vetorial
        ("posicao_lexical", "INTEGER"),    # posicao no ranking BM25 (hibrida)
        ("pontuacao_bm25", "REAL"),        # escore lexical (hibrida)
        ("pontuacao_rrf", "REAL"),         # escore de fusao que definiu a ordem (hibrida)
    ],
}


def migrar_colunas(conexao):
    """Acrescenta as colunas de COLUNAS_ADICIONAIS que ainda nao existirem."""
    # PRAGMA table_info devolve uma linha por coluna; o indice [1] e o nome.
    # So adiciona a coluna que ainda nao existe, entao a migracao pode rodar a
    # cada inicializacao sem erro. O nome da tabela/coluna entra por f-string
    # porque o SQLite nao aceita "?" em identificadores; os valores vem so da
    # constante COLUNAS_ADICIONAIS do codigo, nunca do usuario.
    for tabela, colunas in COLUNAS_ADICIONAIS.items():
        existentes = {linha[1] for linha in conexao.execute(f"PRAGMA table_info({tabela})")}
        for nome, tipo in colunas:
            if nome not in existentes:
                conexao.execute(f"ALTER TABLE {tabela} ADD COLUMN {nome} {tipo}")


def criar_tabelas():
    """Cria todas as tabelas, se ainda nao existirem, e aplica a migracao."""
    # try/finally garante que a conexao seja fechada mesmo se um comando falhar.
    # O commit unico ao final grava a criacao e a migracao juntas.
    conexao = abrir_conexao()
    try:
        for comando in TODAS_AS_TABELAS:
            conexao.execute(comando)
        migrar_colunas(conexao)
        conexao.commit()
    finally:
        conexao.close()


def inserir_dados_fixos():
    """
    Insere os perfis e as categorias. Usamos INSERT OR IGNORE para que rodar
    duas vezes nao duplique nada.
    """
    conexao = abrir_conexao()
    try:
        # executemany roda o mesmo INSERT para cada tupla; os "?" sao parametros
        # (o sqlite3 faz o escape dos valores, sem montar SQL por concatenacao).
        conexao.executemany(
            "INSERT OR IGNORE INTO perfis (id, nome, descricao) VALUES (?, ?, ?)",
            PERFIS,
        )
        conexao.executemany(
            "INSERT OR IGNORE INTO categorias (id, nome, tipo) VALUES (?, ?, ?)",
            CATEGORIAS,
        )
        conexao.commit()
    finally:
        conexao.close()


def preparar_banco():
    """Atalho usado na inicializacao da aplicacao."""
    criar_tabelas()
    inserir_dados_fixos()


def listar_perfis(conexao):
    """Devolve os 3 perfis simulados."""
    # fetchall() devolve sqlite3.Row, acessiveis por nome de coluna nos templates.
    return conexao.execute("SELECT * FROM perfis ORDER BY id").fetchall()


def buscar_perfil(conexao, perfil_id):
    """Devolve um perfil pelo id (ou None)."""
    # Parametro "?" em vez de f-string: evita injecao de SQL. fetchone() da None
    # quando o id nao existe (main.py usa isso para validar o perfil escolhido).
    return conexao.execute("SELECT * FROM perfis WHERE id = ?", (perfil_id,)).fetchone()


def listar_categorias(conexao, tipo=None):
    """Devolve as categorias; se 'tipo' for informado, filtra receita/despesa."""
    # Com tipo: so receitas ou so despesas;
    # sem tipo: todas, agrupadas por tipo e em ordem alfabetica.
    if tipo:
        return conexao.execute(
            "SELECT * FROM categorias WHERE tipo = ? ORDER BY nome", (tipo,)
        ).fetchall()
    return conexao.execute("SELECT * FROM categorias ORDER BY tipo, nome").fetchall()


# Permite criar o banco pelo terminal: python -m app.banco
if __name__ == "__main__":
    preparar_banco()
    print(f"Banco pronto em: {configuracoes.CAMINHO_BANCO}")
