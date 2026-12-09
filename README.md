# Protótipo de Controle Financeiro Pessoal com LLM e RAG

Protótipo acadêmico desenvolvido como parte prática de um Trabalho de Conclusão
de Curso. É uma aplicação web responsiva de apoio à **educação financeira
pessoal**, que integra um Modelo de Linguagem de Grande Escala (LLM), Geração
Aumentada por Recuperação (RAG), cálculos financeiros determinísticos e
mecanismos de rastreabilidade. Na interface, o protótipo se chama **Carteira**.

> ⚠️ **Todos os dados são fictícios**, gerados por script com semente fixa.
> O sistema tem finalidade **educativa e informativa**. Ele não faz
> aconselhamento financeiro individual, não recomenda produtos financeiros,
> não toma decisões pelo usuário e não substitui profissionais. Não há qualquer
> conexão com bancos, Open Finance, Pix ou extratos reais.

---

## 1. Relação com os objetivos do TCC

**Objetivo geral:** desenvolver um protótipo de aplicação web responsiva para
controle financeiro pessoal com apoio educativo, integrando cálculo
determinístico, LLM e RAG, e apresentar seu funcionamento e suas limitações com
dados financeiros simulados.

| Objetivo específico | Onde é atendido |
|---|---|
| **(a)** Definir e documentar os requisitos | [`docs/requisitos.md`](docs/requisitos.md) |
| **(b)** Projetar a arquitetura | [`docs/arquitetura.md`](docs/arquitetura.md), [`docs/diagramas.md`](docs/diagramas.md), [`docs/modelagem_banco.md`](docs/modelagem_banco.md) (MER, modelo lógico e dicionário de dados) |
| **(c)** Implementar e integrar com LLM e RAG | `app/`, `scripts/`, `conhecimento/` |
| **(d)** Apresentar o funcionamento nos três perfis e analisar | [`docs/verificacao.md`](docs/verificacao.md), `tests/`, `scripts/analise_quantitativa.py`, histórico de 95 consultas em `dados/financeiro.db` |

### A regra central do projeto

**Todo valor financeiro é calculado por código, nunca pela IA.**
`app/calculos.py` executa SQL e aritmética em Python. Nas perguntas financeiras,
o próprio código escreve a frase principal da resposta, com os valores e o
período; o LLM apenas acrescenta um complemento educativo, que é descartado se
contrariar a conclusão calculada. Nas perguntas conceituais, o LLM explica o
conceito sem receber dados do perfil.

---

## 2. Tecnologias utilizadas

| Camada | Tecnologia |
|---|---|
| Linguagem | Python 3.11 (versão testada: 3.11.9) |
| Backend | FastAPI + Uvicorn |
| Templates | Jinja2 |
| Banco de dados | SQLite (módulo `sqlite3` nativo, sem ORM) |
| Índice vetorial | ChromaDB (persistente, local) |
| Embeddings | Sentence Transformers — `intfloat/multilingual-e5-base` (busca híbrida com BM25 + RRF) |
| LLM | Ollama local (`llama3.2`), configurável por `.env`, ou provedor `mock` |
| Frontend | HTML5, CSS3 e JavaScript sem framework |
| Interface | Formato de aplicativo de celular: navegação em botões na parte inferior |
| Aplicativo instalável | Progressive Web App — `manifest.webmanifest` + service worker próprio |
| Gráficos | Chart.js 4.4.1, servido localmente (sem CDN) |
| Testes | pytest |

Não são usados React, Vue, Angular, Docker, PostgreSQL, Redis, filas,
microsserviços nem autenticação.

---

## 3. Arquitetura resumida

```
Navegador (PC ou celular)
        │
        ▼
FastAPI (app/main.py)
        │
        ├── app/crud.py ─────────┐
        ├── app/calculos.py ─────┼──► SQLite (dados/financeiro.db)
        ├── app/logs.py ─────────┘
        │
        └── app/assistente.py  (orquestra o fluxo de uma pergunta)
                 │
                 ├── app/calculos.py ──► valores e conclusão calculada
                 ├── app/rag.py ───────► ChromaDB + embeddings + BM25 ──► conhecimento/*.md
                 ├── app/llm.py ───────► Ollama (HTTP) ou mock
                 └── app/logs.py ──────► registra tudo
```

Fluxo de uma pergunta:

1. classificar a pergunta e identificar o período;
2. perguntas fora do escopo, sobre rastreabilidade, não reconhecidas ou com
   período indisponível recebem uma **resposta fixa**, sem RAG e sem LLM;
3. nas perguntas financeiras, calcular no SQLite e escrever a conclusão;
4. recuperar até 5 trechos (busca híbrida);
5. gerar o texto no Ollama e verificar o complemento;
6. registrar o log em todos os caminhos e exibir a resposta com os dados e os
   trechos usados.

Detalhes em [`docs/arquitetura.md`](docs/arquitetura.md); todos os diagramas
Mermaid em [`docs/diagramas.md`](docs/diagramas.md).

---

## 4. Requisitos para execução

- Python 3.11
- Cerca de 2 GB livres em disco (o modelo de embeddings e o PyTorch, que vem
  junto do `sentence-transformers`, ocupam a maior parte)
- Conexão com a internet **apenas na primeira execução**, para baixar as
  dependências e o modelo de embeddings
- [Ollama](https://ollama.com) instalado, **opcional** — sem ele o sistema usa
  o provedor `mock` e continua funcionando

**Depois da primeira execução, tudo funciona sem internet.** Com o modelo de
embeddings já baixado, o protótipo liga sozinho o modo offline do Hugging Face
(`app/configuracoes.py`) e lê o modelo da cópia local; o índice (ChromaDB, sem
telemetria) e o Ollama rodam na própria máquina. Ao subir, o servidor
pré-carrega o modelo em segundo plano (cerca de 30 s na primeira importação do
PyTorch); as páginas já respondem enquanto isso. Para desligar o
pré-carregamento, defina `RAG_PRE_CARREGAR=false` no `.env`.

---

## 5. Instalação (apenas na primeira vez)

> Se o ambiente `.venv` já existe, **pule para a seção 8**. Rodar
> `python -m venv .venv` de novo pode recriar o ambiente com outra versão do
> Python e quebrar as bibliotecas já instaladas.

### 5.1 Criar o ambiente virtual

**Windows (PowerShell):**

```powershell
cd prototipo_financeiro_tcc
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python --version          # deve mostrar Python 3.11.x
```

Se o PowerShell bloquear o `Activate.ps1`, rode uma vez
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

**Linux / macOS:**

```bash
cd prototipo_financeiro_tcc
python3.11 -m venv .venv
source .venv/bin/activate
```

### 5.2 Instalar as dependências

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

> A instalação baixa o PyTorch como dependência do `sentence-transformers` e
> pode demorar vários minutos.

### 5.3 Configurar o `.env`

**Windows:**

```powershell
copy .env.example .env
```

**Linux / macOS:**

```bash
cp .env.example .env
```

Principais variáveis:

```env
LLM_PROVIDER=ollama          # "ollama" ou "mock"
LLM_BASE_URL=http://localhost:11434
LLM_MODEL=llama3.2
LLM_TEMPERATURE=0.2
LLM_TIMEOUT=120
LLM_FALLBACK_MOCK=true       # se o Ollama cair, usa o mock e registra o erro
RAG_TOP_K=5
RAG_CHUNK_TOKENS=400         # aplicados como janelas de 266 palavras
RAG_OVERLAP_TOKENS=80        # sobreposição de 53 palavras
RAG_MODELO_EMBEDDING=intfloat/multilingual-e5-base
RAG_NOME_COLECAO=educacao_financeira_idx2
RAG_VERSAO_INDICE=indice_v2
RAG_ESTRATEGIA=hibrida
SEED_DADOS=42
```

**Para rodar totalmente offline**, basta trocar uma linha:
`LLM_PROVIDER=mock`.

---

## 6. Inicializar o Ollama (opcional)

```bash
ollama serve                 # inicia o serviço (deixe rodando)
ollama pull llama3.2         # baixa o modelo, em outro terminal
ollama list                  # confere os modelos instalados
```

O nome do modelo em `LLM_MODEL` precisa ser um dos modelos listados por
`ollama list`.

Se o Ollama não estiver disponível, a aplicação **não cai**: o painel, os
lançamentos e os cálculos continuam funcionando; nas perguntas financeiras, a
resposta mantém a conclusão calculada, e a falha é registrada no log.

---

## 7. Dados e índice

### 7.1 Banco de dados

O banco analisado no TCC é **`dados/financeiro.db`**: 3 perfis, 13 categorias,
360 lançamentos (janeiro a junho de 2025) e o histórico de 95 consultas.

> ⚠️ **Não rode `scripts/gerar_dados.py` neste projeto.** O script apaga e
> recria os lançamentos de `dados/financeiro.db`, e a seed 42 reproduz apenas
> 359 dos 360 lançamentos analisados. Ele só serve para uma instalação nova,
> sem o banco; se o banco já tiver lançamentos ou consultas, o script se recusa
> a rodar (só prossegue com `--forcar`). Para reproduzir os resultados do TCC,
> use o banco preservado (ou a exportação `financeiro_historico.sql` do
> Apêndice B do TCC).

Para conferir que o histórico não foi alterado:

```bash
python scripts/verificar_historico.py --comparar <arquivo de referência>
```

### 7.2 Índice vetorial

O índice (`dados/chroma/`, coleção `educacao_financeira_idx2`) já vem pronto.
Para criá-lo numa instalação nova:

```bash
python scripts/indexar_conhecimento.py   # segmentação + embeddings + ChromaDB
```

O comando baixa o modelo de embeddings na primeira execução. A indexação não
apaga coleções existentes: para reindexar, use um nome novo
(`python scripts/indexar_conhecimento.py --colecao <nome>`) e atualize
`RAG_NOME_COLECAO`. Reindexe sempre que alterar os arquivos de `conhecimento/`.

---

## 8. Executar a aplicação

```powershell
.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

Abra no navegador: <http://127.0.0.1:8000>. Se a porta 8000 estiver ocupada,
use outra: `uvicorn app.main:app --port 8001` e abra <http://127.0.0.1:8001>.

> Cada pergunta feita ao assistente e cada alteração de lançamento são gravadas
> em `dados/financeiro.db`. Para demonstrar sem alterar o histórico analisado,
> faça antes uma cópia do arquivo.

### Páginas

| Endereço | O que mostra |
|---|---|
| `/` | Início: totais, maior categoria (cada cartão abre uma janela com as parcelas e a conta feita), gráficos e resumo mensal |
| `/lancamentos` | Listagem com filtros por mês, tipo e categoria + cadastro, edição e exclusão |
| `/assistente` | Pergunta em linguagem natural, resposta, dados e trechos usados |
| `/logs` | Consultas registradas do perfil selecionado no topo |
| `/logs/{id}` | Log completo: identificação, período, cálculo, trechos, parâmetros, prompt e resposta |

---

## 9. Usar no celular

A interface tem formato de aplicativo: barra superior fixa, conteúdo rolando
no meio e os botões de navegação na parte inferior, ao alcance do polegar. Em
tela grande a mesma interface aparece centralizada, dentro de uma moldura de
aparelho.

O botão redondo no topo alterna entre **modo claro e modo escuro**. Enquanto
nenhuma escolha é feita, o sistema segue o modo configurado no aparelho; depois
do primeiro toque a escolha fica guardada e vale para as próximas visitas
(`app/static/js/tema.js`). Os gráficos são redesenhados junto, para não ficarem
com as cores do modo anterior.

Existem três formas de abrir o protótipo no celular.

### 9.1 Na mesma rede Wi-Fi

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Descubra o IP do computador (`ipconfig` no Windows, `ip addr` no Linux) e
acesse `http://SEU_IP:8000` no aparelho.

> Nesse caminho o endereço é `http://`, e por isso o navegador **não** permite
> instalar o aplicativo nem guardar as telas para uso sem conexão: os dois
> recursos exigem `https://` ou `localhost`. Para tê-los, use a seção 9.2.

### 9.2 De qualquer rede, inclusive pelo 4G/5G

Não é preciso publicar nada nem estar na mesma rede: um túnel cria um endereço
`https://` temporário que aponta para o servidor da sua máquina.

```bash
# uma única vez, para instalar o programa do túnel
winget install --id Cloudflare.cloudflared     # Windows
# brew install cloudflared                     # macOS

# terminal 1
uvicorn app.main:app
# terminal 2
python scripts/publicar_na_internet.py
```

O script confere se o servidor está no ar e imprime um endereço do tipo
`https://algum-nome.trycloudflare.com`. Esse endereço abre de qualquer lugar.

> ⚠️ **Enquanto o túnel estiver aberto, qualquer pessoa com o endereço vê e
> altera os dados**, porque o protótipo não tem autenticação (limitação 2 da
> seção 12). Os dados são fictícios, mas feche o túnel com `Ctrl+C` ao terminar
> a demonstração.

### 9.3 Instalar na tela inicial

Abrindo por um endereço `https://` (seção 9.2) ou por `localhost`:

- **Android / Chrome:** menu de três pontos → *Instalar aplicativo*
- **iPhone / Safari:** compartilhar → *Adicionar à Tela de Início*

O sistema passa a abrir em tela cheia, sem a barra do navegador, com o ícone da
carteira. Os ícones são gerados por código, sem editor gráfico:

```bash
python scripts/gerar_icones.py     # usa Pillow, que já vem com o sentence-transformers
```

### 9.4 O que funciona sem conexão

O service worker (`app/static/js/sw.js`) guarda no aparelho os arquivos da
interface e a última versão de cada tela visitada.

| Sem conexão | Situação |
|---|---|
| Abrir o aplicativo | funciona |
| Rever telas já visitadas (painel, lançamentos, logs) | funciona, com os dados da última visita |
| Tela nunca visitada | mostra o aviso de "sem conexão" |
| Cadastrar, editar ou excluir lançamento | **não funciona** |
| Perguntar ao assistente | **não funciona** |

O motivo é o desenho do próprio sistema: os valores são calculados em Python
sobre o SQLite e a resposta depende do índice vetorial e do modelo de
linguagem — tudo isso roda no servidor, não no aparelho. Uma faixa amarela
avisa na tela sempre que a conexão cai.

### 9.5 Se a tela aparecer com o estilo antigo

Sintoma: o aparelho abre o sistema com o desenho novo das páginas, mas com as
cores e o alinhamento antigos. É o navegador reaproveitando um `estilo.css`
que já tinha guardado.

O sistema já se protege disso de três formas:

1. O endereço do CSS e do JavaScript leva a data do arquivo
   (`/static/css/estilo.css?v=1787595019`, gerado por `endereco_estatico` em
   `app/main.py`). Quando o arquivo muda, o endereço muda, e o navegador é
   obrigado a buscar a versão nova.
2. Toda resposta de `/static/` vai com `Cache-Control: no-cache`, o que obriga
   o navegador a conferir com o servidor antes de reaproveitar.
3. O service worker busca os arquivos com `cache: "reload"` na instalação, para
   nunca guardar uma cópia velha que estivesse no cache comum do navegador.

Se ainda assim um aparelho ficar preso numa versão antiga, basta **recarregar a
página uma vez** (`Ctrl+F5` no computador). Em último caso:

- **Android / Chrome:** menu → Configurações do site → Limpar dados
- **iPhone / Safari:** Ajustes → Safari → Avançado → Dados de sites
- Se o aplicativo estiver instalado, desinstalar e instalar de novo

> Ao alterar `estilo.css` ou os arquivos `.js` não é preciso fazer nada nas
> páginas: a marca de versão é automática. Troque a constante `VERSAO` em
> `app/static/js/sw.js` quando mudar a **lista de arquivos guardados**, a
> estratégia do service worker, ou quando quiser que a tela de "sem conexão"
> (`offline.html`, que não passa pelo Jinja2) receba o CSS novo.

---

## 10. Testes e verificação

```bash
pytest -v
```

São 215 testes em 8 arquivos (detalhes em
[`docs/verificacao.md`](docs/verificacao.md)). Todos usam bancos e índices em
pastas temporárias e não alteram `dados/financeiro.db`. Os testes de
recuperação real são **pulados** automaticamente se o índice ainda não tiver
sido criado.

| Arquivo | O que cobre |
|---|---|
| `test_assistente.py` | classificação, período, conclusão calculada, verificação do complemento e contingência |
| `test_calculos.py` | módulo determinístico e validação do CRUD |
| `test_recuperacao.py` | segmentação, gabarito, BM25, RRF e recuperação real |
| `test_aceitacao_crud.py` | aceitação dos requisitos RF05 a RF08 pelas rotas e janelas de cálculo do Início |
| `test_formatacao_resposta.py` | limpeza da resposta e remoção do raciocínio interno |
| `test_logs.py` | páginas de logs e filtro por perfil |
| `test_rag_indice.py` | índice vetorial e ordenação híbrida |
| `test_resposta_direta.py` | conclusão escrita pelo código e respostas fixas |

### Reproduzir os números do TCC

```bash
python scripts/analise_quantitativa.py    # histórico, tempos (Tabela 11) e Hit@1/Hit@5/MRR@5 (Tabela 10)
python scripts/comparar_recuperacao.py    # comparação das estratégias de busca (escolha da híbrida)
```

Os resultados são gravados em `dados/analise/` e `dados/comparacao_recuperacao.json`.

---

## 11. Estrutura de pastas

```
prototipo_financeiro_tcc/
├── app/
│   ├── main.py                  rotas FastAPI
│   ├── configuracoes.py         .env, caminhos e parâmetros
│   ├── banco.py                 conexão, criação das tabelas e migração de colunas
│   ├── crud.py                  CRUD + validação de lançamentos
│   ├── calculos.py              MÓDULO DETERMINÍSTICO
│   ├── assistente.py            orquestra o fluxo de uma pergunta
│   ├── rag.py                   segmentação, embeddings, BM25 e fusão RRF
│   ├── llm.py                   cliente do LLM (Ollama / mock)
│   ├── logs.py                  registro das consultas e indicadores
│   ├── formatos.py              filtros Jinja2 (moeda, data, %)
│   ├── prompts/assistente.txt   prompt de sistema (prompts/historico/: textos de consultas antigas)
│   ├── templates/               7 páginas HTML
│   └── static/
│       ├── css/estilo.css       estilo do aplicativo (tons de verde)
│       ├── js/app.js            gráficos e auxílios do assistente
│       ├── js/tema.js           botão de modo claro / modo escuro
│       ├── js/instalar.js       registra o service worker e avisa se cair a conexão
│       ├── js/sw.js             service worker: uso sem conexão
│       ├── js/chart.min.js      Chart.js servido localmente
│       ├── icones/              ícones do aplicativo (carteira com a nota)
│       ├── manifest.webmanifest ficha de instalação do aplicativo
│       └── offline.html         tela mostrada quando não há conexão
├── conhecimento/                6 textos educativos (base do RAG)
├── dados/
│   ├── financeiro.db            banco analisado no TCC (não regenerar)
│   ├── chroma/                  índice vetorial
│   ├── gabarito_recuperacao.json, perguntas_teste.json   gabarito de 13 perguntas
│   ├── comparacao_recuperacao.json                       comparação das estratégias de busca
│   ├── classificacao/           conjunto de perguntas usado nos testes
│   ├── analise/                 relatório de 13/11/2026 citado no TCC
│   └── backups/                 cópias de segurança
├── scripts/                     indexar_conhecimento, verificar_historico,
│                                analise_quantitativa, comparar_recuperacao,
│                                gerar_dados, gerar_icones, publicar_na_internet
├── tests/                       8 arquivos de teste (seção 10)
├── docs/                        requisitos, arquitetura, diagramas, modelagem do banco,
│                                verificação, configuração verificada
├── .env.example
├── requirements.txt
└── README.md
```

---

## 12. Limitações conhecidas

**Do escopo e dos dados**

1. Os dados são fictícios e gerados por script; não representam nenhuma pessoa
   real e não vêm de extratos bancários.
2. Não há autenticação nem múltiplos usuários. Qualquer pessoa com acesso à
   aplicação vê e altera os três perfis.
3. Os três perfis existem apenas para representar situações diferentes; não
   são amostra estatística de nada.
4. A seed reproduz 359 dos 360 lançamentos analisados; a reprodução integral
   depende da preservação de `dados/financeiro.db`.

**Do módulo determinístico**

5. A identificação de despesas recorrentes é simples: agrupa por descrição
   exata e exige presença em 3 ou mais meses. Não reconhece despesas
   trimestrais ou anuais, nem descrições escritas de formas diferentes.
6. Os valores são arredondados em duas casas, adequado para um protótipo
   acadêmico, mas sujeito a diferenças de centavos em somas longas por causa do
   ponto flutuante.

**Do RAG**

7. A base tem apenas 6 documentos e 18 trechos. Com top-k = 5, cada consulta
   recupera cerca de 28% da base.
8. A segmentação é feita por palavras (266, com sobreposição de 53); medidos
   com o tokenizador do modelo, os trechos têm entre 145 e 372 tokens.
9. As métricas de recuperação foram medidas nas mesmas 13 perguntas usadas para
   escolher a estratégia, o que tende a favorecê-la. O gabarito está amarrado
   à segmentação atual: alterá-la exige refazê-lo.

**Do assistente e do LLM**

10. A classificação do tipo da pergunta é feita por palavras-chave. Paráfrases
    fora dos padrões previstos podem não ser reconhecidas e recebem um pedido
    de esclarecimento.
11. A verificação do complemento do LLM é feita por regras textuais: descarta
    contradições explícitas, mas pode aceitar uma contradição implícita.
12. O provedor `mock` **não é um modelo de linguagem**: ele apenas repete os
    dados determinísticos. Serve para desenvolvimento e apresentação offline,
    mas **não pode ser usado para produzir resultados de pesquisa**.
13. A qualidade das respostas depende do modelo escolhido no Ollama e não foi
    comparada entre modelos.

**Do uso como aplicativo**

14. O uso sem conexão é apenas de leitura das telas já visitadas. Cadastrar
    lançamentos e perguntar ao assistente sempre exigem o servidor, porque é
    ele que executa o cálculo determinístico, a recuperação e o LLM.
15. A instalação na tela inicial e o uso sem conexão exigem `https://` ou
    `localhost`. Pela rede local, em `http://IP:8000`, o sistema funciona, mas
    o navegador bloqueia os dois recursos.
16. O túnel da seção 9.2 é temporário e sem autenticação: o endereço muda a
    cada execução e, enquanto está aberto, não há controle de quem acessa.
