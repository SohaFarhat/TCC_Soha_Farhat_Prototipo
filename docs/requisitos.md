# Requisitos do protótipo

Documento do **Objetivo específico (a) — Definir e documentar os requisitos**
(Quadros 10, 11 e 12 do TCC).

Protótipo: *Controle Financeiro Pessoal com LLM e RAG*.
Finalidade: **educativa e informativa**, em cenário controlado, com dados fictícios.

---

## 1. Delimitação do escopo

O protótipo **faz**:

- Apresenta dados financeiros simulados de três perfis fictícios.
- Calcula todos os valores financeiros por meio de código determinístico (SQL + Python).
- Recupera trechos de uma base textual de educação financeira (RAG).
- Nas perguntas financeiras, escreve a frase principal da resposta pelo próprio
  código; o LLM apenas acrescenta um complemento educativo, que é verificado.
  Nas perguntas conceituais, o LLM explica o conceito sem receber dados do perfil.
- Registra toda consulta em log, permitindo reconstruir a resposta.

O protótipo **não faz**:

- Não se conecta a bancos, Open Finance, Pix ou extratos reais.
- Não recomenda empréstimos, investimentos, cartões, bancos ou qualquer produto financeiro.
- Não faz aconselhamento financeiro individual nem substitui profissionais.
- Não prevê mercado, não concede crédito e não toma decisões pelo usuário.
- Não possui autenticação, múltiplos usuários ou níveis de permissão.

---

## 2. Requisitos funcionais

| Código | Requisito | Onde é atendido |
|---|---|---|
| RF01 | Selecionar um dos três perfis financeiros simulados | `app/main.py`; seletor no topo das páginas |
| RF02 | Visualizar total de receitas, total de despesas e saldo | `app/calculos.py` → `calcular_totais()`; template `index.html` |
| RF03 | Visualizar gastos por categoria (valor e percentual) | `calcular_total_por_categoria()`; gráfico de rosca |
| RF04 | Visualizar resumo mensal (receitas × despesas por mês) | `calcular_resumo_mensal()`; gráfico de barras |
| RF05 | Cadastrar lançamento simulado | `app/crud.py` → `criar_lancamento()`; `formulario.html` |
| RF06 | Consultar/listar lançamentos com filtros simples | `listar_lancamentos()`; `lancamentos.html` |
| RF07 | Editar lançamento existente | `atualizar_lancamento()` |
| RF08 | Excluir lançamento existente | `excluir_lancamento()` |
| RF09 | Fazer perguntas em linguagem natural sobre os dados | `app/assistente.py`; `assistente.html` |
| RF10 | Consultar o maior gasto do mês | `identificar_maior_categoria_gasto()` |
| RF11 | Comparar receitas e despesas | `calcular_totais()` + `calcular_comprometimento_renda()` |
| RF12 | Comparar gastos entre dois meses | `comparar_dois_meses()` |
| RF13 | Identificar possíveis despesas recorrentes | `identificar_despesas_recorrentes()` |
| RF14 | Solicitar explicações educativas (orçamento, dívidas, organização) | RAG + LLM, tipo de pergunta `educativa` |
| RF15 | Visualizar os dados e os trechos que fundamentaram a resposta | `assistente.html` (blocos "Dados utilizados" e "Trechos recuperados") |
| RF16 | Consultar os logs das perguntas realizadas | `logs.html` (filtrada pelo perfil do topo) e `log_detalhe.html` |

---

## 3. Requisitos não funcionais

| Código | Requisito | Como é atendido |
|---|---|---|
| RNF01 | Interface responsiva para computador e celular | CSS com *media queries*; tabelas com rolagem horizontal |
| RNF02 | Linguagem clara para usuários não especialistas | prompt de sistema pede frases curtas e linguagem simples; base de conhecimento com textos introdutórios |
| RNF03 | Utilizar somente dados fictícios | `scripts/gerar_dados.py` com `random.seed(42)`; nenhum dado real |
| RNF04 | Registrar todas as consultas feitas ao assistente | `app/logs.py` grava em `consultas` **antes** de devolver a resposta, inclusive em caso de erro |
| RNF05 | Separação entre cálculo financeiro e geração textual | `app/calculos.py` calcula; `app/assistente.py` escreve a conclusão com os valores e verifica o complemento (`verificar_complemento`); `app/llm.py` gera apenas o texto educativo |
| RNF06 | Tempo de resposta registrado | campo `tempo_resposta` na tabela `consultas` |
| RNF07 | Tratamento de erros de conexão com o LLM | `app/llm.py` captura falhas, devolve mensagem clara e registra o erro no log; o restante do sistema continua funcionando |
| RNF08 | Avisos visíveis sobre os limites da aplicação | aviso "Antes de perguntar" na página do assistente (`assistente.html`): finalidade educativa, cálculos feitos pelo sistema, sem recomendação de produtos e dados simulados |
| RNF09 | Código modular, sem complexidade excessiva | um módulo por responsabilidade, SQLite nativo, sem ORM nem camadas extras |
| RNF10 | Não exibir raciocínio interno do modelo | `remover_raciocinio_interno()` retira blocos `<think>...</think>` antes de exibir e antes de gravar no log |
| RNF11 | Valores em Real e datas no formato brasileiro | filtros Jinja2 `moeda` e `data_br` em `app/formatos.py` |
| RNF12 | Configuração externa por `.env` | `app/configuracoes.py` lê provedor, modelo, temperatura, top-k, chunk size e overlap |

---

## 4. Regras de negócio

| Código | Regra |
|---|---|
| RN01 | Todo valor financeiro exibido ou enviado ao LLM é calculado por `app/calculos.py`. O LLM nunca calcula. |
| RN02 | O valor de um lançamento é sempre positivo; o campo `tipo` (`receita`/`despesa`) define o sinal na hora de somar. |
| RN03 | A data do lançamento é armazenada em `AAAA-MM-DD` e exibida em `DD/MM/AAAA`. |
| RN04 | Um lançamento pertence obrigatoriamente a um perfil e a uma categoria cadastrada. |
| RN05 | A recuperação RAG devolve no máximo `RAG_TOP_K` trechos (padrão 5), com pontuação de similaridade. |
| RN06 | Toda consulta ao assistente gera exatamente um registro em `consultas`, mesmo quando o LLM falha. |
| RN07 | O contexto e os parâmetros de geração são preservados junto ao log da consulta (cálculo, resultado determinístico, trechos, identificação do prompt, modelo, temperatura e top-k), para permitir sua análise posterior. |

---

## 5. Verificação

O protótipo não usa metas quantitativas de aprovação. Os testes, as métricas
de recuperação e o registro das consultas estão em
[`verificacao.md`](verificacao.md).
