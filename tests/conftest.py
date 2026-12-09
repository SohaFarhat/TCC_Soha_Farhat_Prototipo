"""
Configuracao comum dos testes.

Desliga o pre-carregamento do indice e do modelo de embeddings ao subir a
aplicacao: cada teste usa um banco e um indice temporarios, e o carregamento
em segundo plano so tornaria os testes mais lentos. Precisa ser definido antes
de app.configuracoes ser importado.
"""

import os

# setdefault so define a variavel se ela ainda nao existir no ambiente. O pytest carrega
# o conftest.py antes de importar os modulos de teste, entao vale antes de
# app.configuracoes ser lido.
os.environ.setdefault("RAG_PRE_CARREGAR", "false")
