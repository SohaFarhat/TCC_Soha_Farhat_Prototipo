# Arquitetura do protótipo

Documento do **Objetivo específico (b) — Projetar a arquitetura**.

A arquitetura é intencionalmente simples: uma única aplicação FastAPI, um banco
SQLite, um índice vetorial local e um LLM executado localmente pelo Ollama. Não
há microsserviços, filas nem containers, e nenhum serviço pago ou API externa.

---

## 1. Componentes

| # | Componente | Arquivo(s) | O que faz |
|---|---|---|---|
| 1 | Interface web responsiva | `app/templates/`, `app/static/` | Páginas renderizadas por Jinja2, CSS responsivo, Chart.js local para os gráficos, tema claro/escuro (`tema.js`) e instalação como aplicativo web (`manifest.webmanifest`, `sw.js`). |
| 2 | Backend FastAPI | `app/main.py` | Recebe as requisições, chama os módulos e devolve as páginas. |
| 3 | Banco de dados SQLite | `app/banco.py`, `dados/financeiro.db` | Guarda perfis, categorias, lançamentos, consultas e trechos recuperados. A tabela histórica `avaliacoes` permanece no banco, sem uso pela interface. |
| 4 | Operações de lançamentos | `app/crud.py` | Cadastro, edição e exclusão, com validação de valor, data, campos e compatibilidade entre tipo e categoria. |
| 5 | Módulo determinístico | `app/calculos.py` | Faz **todos** os cálculos financeiros com SQL e Python. |
| 6 | Base de conhecimento | `conhecimento/*.md` | Seis documentos sobre orçamento, planejamento, endividamento, despesas recorrentes, reserva de emergência e limites do assistente. |
| 7 | Índice vetorial | ChromaDB em `dados/chroma/`, coleção `educacao_financeira_idx2` | Armazena os embeddings dos 18 trechos, com métrica de cosseno. |
| 8 | Modelo de embeddings | `intfloat/multilingual-e5-base` | Transforma pergunta e trechos em vetores, com os prefixos `query:` e `passage:`. |
| 9 | Mecanismo RAG | `app/rag.py`, `scripts/indexar_conhecimento.py` | Segmenta e indexa a base; recupera por busca híbrida (semântica + BM25, fundidas por RRF), com top-k = 5. |
| 10 | Assistente (orquestrador) | `app/assistente.py` | Classifica a pergunta por palavras-chave, interpreta o período, aciona o cálculo, monta a conclusão, recupera trechos, chama o LLM, verifica o complemento e registra o log. |
| 11 | Integração com LLM | `app/llm.py`, `app/prompts/assistente.txt` | Cliente do Ollama (`llama3.2`, temperatura 0,2, tempo limite de 120 s), remoção do raciocínio interno e contingência simulada configurável. |
| 12 | Registro das consultas | `app/logs.py` | Grava cada consulta e alimenta as páginas de logs. |
| 13 | Configuração | `app/configuracoes.py`, `.env` | Centraliza caminhos e parâmetros (modelo, temperatura, top-k, estratégia de recuperação). |

Prompts de versões anteriores ficam em `app/prompts/historico/`, para que cada
log antigo continue exibindo o texto realmente usado.

---

## 2. Diagrama da arquitetura

> Diagrama em [`diagramas.md`](diagramas.md#5-arquitetura) (versões resumida e detalhada).

---

## 3. Fluxo de uma pergunta

> Diagrama em [`diagramas.md`](diagramas.md#2-diagrama-de-atividades--fluxo-1-responder-a-uma-pergunta).

1. **Classificar** a pergunta e identificar o período citado.
2. **Resposta fixa**, sem RAG e sem LLM, quando a pergunta está fora do escopo,
   é sobre rastreabilidade, não foi reconhecida ou cita um período indisponível.
3. **Pergunta financeira:** o código calcula os indicadores e escreve a
   conclusão principal, com os valores e o período.
4. **Pergunta conceitual:** nenhum dado do perfil é enviado ao modelo.
5. **Recuperar** até cinco trechos pela busca híbrida.
6. **Gerar** o texto no Ollama: complemento educativo (perguntas financeiras)
   ou explicação (perguntas conceituais).
7. **Verificar** o complemento: se contrariar a conclusão, ele é descartado e a
   resposta fica só com a conclusão calculada.
8. **Registrar** a consulta no log, em todos os caminhos.

---

## 4. Separação entre cálculo, recuperação e geração

Esta é a decisão central do projeto. As três responsabilidades são feitas por
componentes diferentes:

| Etapa | Quem faz | Entrada | Saída | Pode errar número? |
|---|---|---|---|---|
| **Cálculo determinístico** | `app/calculos.py` (SQL + Python) | perfil e período | totais, percentuais, comparações e a frase principal da resposta | Não: é aritmética verificável, coberta por `tests/test_calculos.py`. |
| **Recuperação (RAG)** | `app/rag.py` + ChromaDB | pergunta do usuário | até 5 trechos com escores | Não gera número; pode trazer trecho pouco pertinente (ver [`verificacao.md`](verificacao.md), seção 1). |
| **Geração textual** | `app/llm.py` (Ollama) | conclusão calculada + trechos | complemento educativo ou explicação conceitual | Não deve: o complemento não pode conter números, valores, percentuais nem meses, e passa por `verificar_complemento`. |

Consequências práticas:

1. **O LLM não faz contas.** Nas perguntas financeiras, os valores da resposta
   são escritos pelo código; o modelo nunca vê a tabela de lançamentos.
2. **A verificação é por regras textuais.** Ela descarta contradições explícitas
   (por exemplo, "déficit" com saldo positivo), mas pode aceitar uma contradição
   implícita; por isso o complemento continua sujeito a imprecisões.
3. **Se o LLM estiver indisponível**, o painel, os lançamentos e os cálculos
   continuam funcionando; nas perguntas financeiras, a resposta mantém a
   conclusão calculada, e a falha fica registrada no log.
4. **A resposta é reconstituível pelo log**: cálculo executado, resultado
   determinístico, período, trechos com escores, identificação do prompt,
   parâmetros, origem da resposta, verificação do complemento e erros.

---

## 5. Modelo de dados

> A modelagem completa — **modelo conceitual (MER)**, **modelo lógico**,
> **modelo físico**, **dicionário de dados**, normalização e restrições de
> integridade — está em [`modelagem_banco.md`](modelagem_banco.md).

> Diagrama em [`diagramas.md`](diagramas.md#63-diagrama-lógico).

O DDL completo está em `app/banco.py`.

---

## 6. Decisões técnicas e justificativas

| Decisão | Justificativa |
|---|---|
| **SQLite nativo (`sqlite3`), sem ORM** | O volume é pequeno (360 lançamentos) e o SQL fica visível no código, o que facilita explicar e conferir o módulo determinístico. |
| **Jinja2 renderizando no servidor** | Evita uma SPA e um framework JavaScript, mantendo o escopo simples. |
| **Chart.js servido localmente** (`app/static/js/chart.min.js`) | O protótipo abre sem depender de CDN. |
| **Conclusão escrita pelo código** | Os valores apresentados não dependem do modelo de linguagem; o LLM só acrescenta o complemento educativo. |
| **Classificação por palavras-chave** | Torna explícitas as condições que acionam cada cálculo e seleciona a operação antes da geração; em troca, paráfrases podem não ser reconhecidas. |
| **Busca híbrida: `multilingual-e5-base` + BM25, por RRF (k = 60)** | O BM25 localiza termos explícitos, como nomes de categorias; a busca vetorial encontra formulações com vocabulário diferente. Foi a estratégia com melhor resultado no conjunto de ajuste ([`verificacao.md`](verificacao.md), seção 1.3). |
| **Segmentação em janelas de 266 palavras com sobreposição de 53** | Implementação simples; a sobreposição evita cortar uma explicação ao meio. |
| **Top-k = 5** | Limita o texto enviado ao modelo e ainda admite mais de uma fonte pertinente. |
| **LLM local pelo Ollama (`llama3.2`, Q4_K_M)** | Roda no equipamento disponível e evita enviar o contexto financeiro a um provedor externo durante a geração. |
| **Contingência simulada (`mock`) configurável** | Permite testar e apresentar sem o Ollama; a resposta simulada é identificada como tal no log e nunca é usada como complemento. |
| **Prompt de sistema em arquivo** | O texto do prompt é um artefato do trabalho: pode ser citado (Apêndice A do TCC) e cada log registra qual prompt foi usado. |
| **Log gravado mesmo em caso de erro** | O requisito RNF04 exige o registro de todas as consultas; gravar só em caso de sucesso esconderia as falhas. |
| **Funcionamento sem internet** | Com o modelo de embeddings já baixado, o modo offline do Hugging Face é ligado automaticamente e a telemetria do ChromaDB fica desligada; sem isso, sem rede, o carregamento esperava minutos por respostas externas. O modelo é pré-carregado em segundo plano quando o servidor sobe. |
