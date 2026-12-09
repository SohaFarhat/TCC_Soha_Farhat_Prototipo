# Modelagem do banco de dados

Documento complementar do **Objetivo específico (b) — Projetar a arquitetura**
(seção 4.4 do TCC).
Detalha a seção 5 de [`arquitetura.md`](arquitetura.md) nos três níveis clássicos
de projeto de banco de dados.

| Nível | O que descreve | Independe de | Onde está neste documento |
|---|---|---|---|
| **Conceitual (MER)** | entidades do mundo real, seus atributos e como se relacionam | de SGBD e de tecnologia | seção 1 |
| **Lógico** | tabelas, colunas, chaves primárias e estrangeiras, normalização | do SGBD (modelo relacional genérico) | seção 2 |
| **Físico** | tipos reais, restrições, índices, DDL executável | é específico do SQLite | seção 3 |

O **dicionário de dados** (seção 4) descreve coluna a coluna o que existe hoje
em [`app/banco.py`](../app/banco.py) e em `dados/financeiro.db`.

> **Escopo.** O protótipo é monousuário e usa apenas dados fictícios (RNF03).
> Não existe tabela de usuários, senha ou dado pessoal: o que seria "o usuário"
> é representado pelos **três perfis simulados**, escolhidos em um seletor na
> interface. A seção 8 mostra como o modelo evoluiria em um cenário multiusuário.

---

## 1. Modelo Conceitual (MER)

### 1.1 Regras de negócio que o modelo precisa sustentar

| # | Regra de negócio | Como o modelo atende |
|---|---|---|
| RN01 | Cada lançamento pertence a **um** perfil simulado e a **uma** categoria. | Relacionamentos `POSSUI` e `CLASSIFICA`, ambos 1:N. |
| RN02 | Um lançamento é **receita** ou **despesa**, nunca os dois. | Atributo `tipo` com domínio fechado. |
| RN03 | O valor de um lançamento é sempre **positivo**; o sinal é dado pelo tipo. | Restrição `valor > 0`; a soma/subtração é feita no SQL de `calculos.py`. |
| RN04 | **Toda** pergunta feita ao assistente é registrada, mesmo quando o LLM falha (RNF04). | Entidade `CONSULTA` com atributo `erro` opcional e demais campos anuláveis. |
| RN05 | Uma consulta guarda os trechos que o RAG recuperou, com a posição e a similaridade. | Relacionamento `RECUPEROU`, 1:N, com participação opcional (uma consulta pode não recuperar nada). |
| RN06 | Uma consulta registra como a resposta foi produzida e se o complemento do LLM foi aceito. | Atributos `origem_resposta` e `verificacao_resposta` em `CONSULTA`. |
| RN07 | A resposta precisa ser reconstituível a partir do registro (rastreabilidade). | `CONSULTA` guarda cálculo executado, resultado determinístico, período considerado, identificação do prompt, parâmetros do LLM e configuração da recuperação. |
| RN08 | Perfis e categorias são **dados fixos de referência**, criados na carga inicial. | Entidades sem operação de escrita pela interface. |

### 1.2 Entidades, atributos e identificadores

| Entidade | Descrição | Atributos | Identificador |
|---|---|---|---|
| **PERFIL** | Perfil financeiro simulado que serve de contexto para tudo o que o sistema calcula. | `nome`, `descricao` | `id` |
| **CATEGORIA** | Rótulo de classificação de um lançamento (moradia, salário…). | `nome` (único), `tipo` | `id` |
| **LANCAMENTO** | Uma entrada ou saída de dinheiro em uma data. | `tipo`, `descricao`, `valor`, `data` | `id` |
| **CONSULTA** | Uma pergunta feita ao assistente e tudo o que foi usado para respondê-la. | `data_hora`, `pergunta`, `tipo_consulta`, `calculo_executado`, `resultado_deterministico`, `versao_prompt`, `llm_provedor`, `llm_modelo`, `llm_temperatura`, `top_k`, `resposta`, `tempo_resposta`, `erro`, `periodo_considerado`, `origem_resposta`, `config_recuperacao`, `verificacao_resposta` | `id` |
| **CHUNK_RECUPERADO** | Um trecho da base textual devolvido pelo RAG para uma consulta. | `posicao`, `chunk_id`, `documento`, `texto`, `similaridade`, `posicao_semantica`, `posicao_lexical`, `pontuacao_bm25`, `pontuacao_rrf` | `id` |

A tabela `avaliacoes` (rubrica de etapas anteriores do desenvolvimento)
permanece no banco físico apenas como histórico. Ela não é usada pela interface
atual e não integra o MER; aparece somente nos modelos lógico e físico e no
dicionário de dados (seção 4.6).

`CHUNK_RECUPERADO` é uma **entidade fraca em sentido semântico**: um trecho
recuperado não existe fora da consulta que o recuperou (ao apagar a consulta,
os trechos são apagados junto). Na implementação ele recebeu identificador
próprio para simplificar as consultas do log.

### 1.3 Diagrama conceitual (notação Chen)

Retângulos são entidades, losangos são relacionamentos e os números indicam a
cardinalidade máxima em cada lado.

> Diagrama em [`diagramas.md`](diagramas.md#61-mer-conceitual-notação-chen).

### 1.4 MER com atributos — recorte do núcleo financeiro

O mesmo diagrama com os atributos das três entidades que sustentam os cálculos.
O identificador de cada entidade aparece marcado como `id (PK)`.

> Diagrama em [`diagramas.md`](diagramas.md#62-mer-com-atributos--recorte-do-núcleo-financeiro).

### 1.5 Cardinalidade e participação

| Relacionamento | Cardinalidade | Participação | Leitura |
|---|---|---|---|
| PERFIL — POSSUI — LANCAMENTO | 1:N | perfil: parcial · lançamento: **total** | Um perfil possui zero ou muitos lançamentos; todo lançamento pertence a exatamente um perfil. |
| CATEGORIA — CLASSIFICA — LANCAMENTO | 1:N | categoria: parcial · lançamento: **total** | Uma categoria classifica zero ou muitos lançamentos; todo lançamento tem exatamente uma categoria. |
| PERFIL — CONTEXTUALIZA — CONSULTA | 1:N | perfil: parcial · consulta: **total** | Toda consulta é feita no contexto de um perfil. |
| CONSULTA — RECUPEROU — CHUNK_RECUPERADO | 1:N | consulta: parcial · chunk: **total** | Uma consulta recupera de 0 a `top_k` trechos (0 quando o índice não está pronto ou a pergunta falha antes do RAG). |

---

## 2. Modelo Lógico

### 2.1 Regras de mapeamento aplicadas

| Situação no MER | Regra aplicada | Resultado |
|---|---|---|
| Entidade | vira tabela; identificador vira chave primária | 5 tabelas do MER + a tabela histórica `avaliacoes` |
| Relacionamento 1:N | a chave primária do lado "1" vira **chave estrangeira** no lado "N" | `lancamentos.perfil_id`, `lancamentos.categoria_id`, `consultas.perfil_id`, `chunks_recuperados.consulta_id` |
| Relacionamento 1:1 opcional (tabela histórica) | chave estrangeira com restrição `UNIQUE` | `avaliacoes.consulta_id UNIQUE` |
| Atributo com domínio fechado | restrição `CHECK` com a lista de valores | `tipo IN ('receita','despesa')`, notas `BETWEEN 1 AND 5` |
| Nenhum relacionamento N:N foi identificado | — | não há tabela associativa |

### 2.2 Esquema relacional

Notação: `#` marca a chave primária, `*` marca chave estrangeira.

```
perfis             (#id, nome, descricao)

categorias         (#id, nome, tipo)

lancamentos        (#id, *perfil_id, *categoria_id, tipo, descricao, valor, data)
                       perfil_id    -> perfis(id)
                       categoria_id -> categorias(id)

consultas          (#id, data_hora, *perfil_id, pergunta, tipo_consulta,
                    calculo_executado, resultado_deterministico, versao_prompt,
                    llm_provedor, llm_modelo, llm_temperatura, top_k,
                    resposta, tempo_resposta, erro, periodo_considerado,
                    origem_resposta, config_recuperacao, verificacao_resposta)
                       perfil_id -> perfis(id)

chunks_recuperados (#id, *consulta_id, posicao, chunk_id, documento, texto,
                    similaridade, posicao_semantica, posicao_lexical,
                    pontuacao_bm25, pontuacao_rrf)
                       consulta_id -> consultas(id) ON DELETE CASCADE

-- tabela histórica, sem uso pela interface atual
avaliacoes         (#id, *consulta_id UNIQUE, aderencia_dados, consistencia,
                    clareza, rastreabilidade, utilidade_educativa,
                    ausencia_alucinacao, media, falha_grave, observacao)
                       consulta_id -> consultas(id) ON DELETE CASCADE
```

### 2.3 Diagrama lógico

Tipos em notação relacional genérica (independente de SGBD); a tradução para os
tipos reais do SQLite está na seção 3.

> Diagrama em [`diagramas.md`](diagramas.md#63-diagrama-lógico).

### 2.4 Normalização

| Forma normal | Situação | Observação |
|---|---|---|
| **1FN** — atributos atômicos, sem grupos repetitivos | atendida no núcleo financeiro | Os trechos recuperados **não** foram guardados como lista dentro de `consultas`: viraram a tabela `chunks_recuperados`, que é justamente o que a 1FN exige. |
| **2FN** — sem dependência parcial da chave | atendida | Todas as chaves primárias são simples (`id`), então não existe dependência parcial possível. |
| **3FN** — sem dependência transitiva | atendida, com as exceções documentadas abaixo | — |

**Exceções conscientes (desnormalizações controladas):**

| Caso | Por que viola | Por que foi mantido |
|---|---|---|
| `lancamentos.tipo` repete `categorias.tipo` | dependência transitiva: `id → categoria_id → tipo` | Deixa cada linha de lançamento autoexplicativa e evita um `JOIN` em quase todo SQL de `calculos.py`. A consistência é garantida no `crud.py`, que grava o tipo a partir da categoria escolhida. |
| `avaliacoes.media` é derivada das seis notas | atributo calculável a partir de outros da mesma tabela | Tabela histórica: a média foi gravada para congelar o valor da época, calculada em Python e nunca digitada. |
| `chunks_recuperados.texto` e `documento` repetem o conteúdo do índice vetorial | redundância entre as duas bases | É proposital: o log precisa continuar íntegro mesmo que o índice seja reconstruído com outro chunking. Sem essa cópia, a rastreabilidade (RN07) se perderia. |
| `consultas.resultado_deterministico` guarda JSON | um campo com estrutura interna tensiona a 1FN | O conteúdo varia conforme `tipo_consulta`; normalizá-lo exigiria uma tabela genérica chave-valor, mais complexa e sem ganho — o campo é lido como bloco, nunca filtrado por dentro. |

### 2.5 Restrições de integridade

| Tipo | Onde | Efeito |
|---|---|---|
| Integridade de entidade | `id` como `PRIMARY KEY` nas 6 tabelas | Nenhuma linha sem identificador; nenhum identificador repetido. |
| Integridade referencial | 5 chaves estrangeiras | Não é possível gravar lançamento de perfil inexistente. Ligada em cada conexão por `PRAGMA foreign_keys = ON` — no SQLite ela vem **desligada** por padrão (ver [`app/banco.py`](../app/banco.py)). |
| Propagação de exclusão | `ON DELETE CASCADE` em `chunks_recuperados` e `avaliacoes` | Apagar uma consulta apaga seus trechos e sua avaliação, sem deixar órfãos. Em `lancamentos` **não** há cascade: perfis e categorias são fixos e não devem ser apagados. |
| Integridade de domínio | `CHECK` em `tipo`, em `valor` e nas seis notas | Impede `tipo` fora de `receita`/`despesa`, valor negativo ou nota fora de 1–5. |
| Unicidade | `categorias.nome UNIQUE`, `avaliacoes.consulta_id UNIQUE` | Evita categoria duplicada e garante o 1:1 da avaliação. |
| Obrigatoriedade | `NOT NULL` nos campos de identificação e nos exigidos pelo RNF04 | `data_hora`, `pergunta`, `tipo_consulta` e `versao_prompt` são obrigatórios mesmo quando a consulta termina em erro. |

### 2.6 Índices

Hoje existem apenas os índices **implícitos** criados pelo SQLite:

| Índice | Origem |
|---|---|
| chave primária de cada tabela | `INTEGER PRIMARY KEY` (é o próprio `rowid`) |
| `sqlite_autoindex_categorias_1` | `categorias.nome UNIQUE` |
| `sqlite_autoindex_avaliacoes_1` | `avaliacoes.consulta_id UNIQUE` |

Nenhum índice secundário foi criado: com cerca de 360 lançamentos a varredura
completa é instantânea. Em volume maior, os índices indicados pelos filtros
efetivamente usados em `calculos.py` e `logs.py` seriam:

```sql
CREATE INDEX idx_lancamentos_perfil_data  ON lancamentos (perfil_id, data);
CREATE INDEX idx_lancamentos_categoria    ON lancamentos (categoria_id);
CREATE INDEX idx_consultas_perfil_data    ON consultas (perfil_id, data_hora);
CREATE INDEX idx_chunks_consulta_posicao  ON chunks_recuperados (consulta_id, posicao);
```

---

## 3. Modelo Físico (SQLite)

O DDL completo e executável está em [`app/banco.py`](../app/banco.py) e é criado
por `python -m app.banco`. O que muda do modelo lógico para o físico:

| Tipo lógico | Tipo físico usado | Por quê |
|---|---|---|
| `DECIMAL(12,2)` (dinheiro) | `REAL` | O SQLite não tem tipo decimal; os valores são arredondados na formatação (`app/formatos.py`) e os totais são verificados por `tests/test_calculos.py`. **Limitação assumida**: ponto flutuante não é o tipo ideal para dinheiro — em produção, `INTEGER` em centavos ou `DECIMAL` de outro SGBD. |
| `DATE` | `TEXT` no formato `AAAA-MM-DD` | O SQLite não tem tipo de data. O formato ISO ordena corretamente em ordem alfabética e permite extrair o mês com `substr(data, 1, 7)`, usado em todos os cálculos mensais. |
| `TIMESTAMP` | `TEXT` ISO-8601 com precisão de segundos | Gravado por `datetime.now().isoformat(timespec="seconds")`. |
| `JSON` | `TEXT` | Serializado com `json.dumps(..., ensure_ascii=False, indent=2)` para poder ser exibido na página de detalhe do log. |
| `BOOLEAN` | não usado | Onde caberia um booleano ("houve falha grave?"), o modelo guarda o **tipo** da falha em texto, que é mais informativo. |

Duas observações específicas do SGBD:

1. `INTEGER PRIMARY KEY` é apelido do `rowid`. `AUTOINCREMENT` foi acrescentado
   apenas nas tabelas que crescem (`lancamentos`, `consultas`,
   `chunks_recuperados`, `avaliacoes`), para que um `id` já usado nunca seja
   reaproveitado depois de uma exclusão — o que confundiria referências antigas
   em relatórios.
2. `perfis` e `categorias` têm `id` **fixo, definido na carga** (não
   autoincremental), porque são dados de referência citados diretamente no
   código e nos scripts de geração.

---

## 4. Dicionário de dados

Legenda: **PK** chave primária · **FK** chave estrangeira · **UK** única.
A coluna "Nulo?" indica se o campo aceita valor nulo.

### 4.1 `perfis` — perfis financeiros simulados

| Coluna | Tipo | Nulo? | Chave | Domínio / restrição | Descrição |
|---|---|---|---|---|---|
| `id` | INTEGER | Não | PK | 1, 2 ou 3 | Identificador do perfil; fixo, definido na carga inicial. |
| `nome` | TEXT | Não | | texto curto | Nome exibido no seletor. Ex.: "Orçamento equilibrado". |
| `descricao` | TEXT | Não | | texto curto | Característica financeira do perfil. Ex.: "Despesas próximas ou superiores à renda…". |

### 4.2 `categorias` — categorias de receita e despesa

| Coluna | Tipo | Nulo? | Chave | Domínio / restrição | Descrição |
|---|---|---|---|---|---|
| `id` | INTEGER | Não | PK | 1 a 13 | Identificador da categoria; fixo, definido na carga inicial. |
| `nome` | TEXT | Não | UK | ver domínio em 4.7 | Nome exibido. Ex.: `moradia`, `cartão de crédito`, `salário`. |
| `tipo` | TEXT | Não | | `CHECK IN ('receita','despesa')` | Diz se a categoria agrupa entradas ou saídas. |

### 4.3 `lancamentos` — movimentações financeiras fictícias

| Coluna | Tipo | Nulo? | Chave | Domínio / restrição | Descrição |
|---|---|---|---|---|---|
| `id` | INTEGER | Não | PK | `AUTOINCREMENT` | Identificador do lançamento. |
| `perfil_id` | INTEGER | Não | FK → `perfis(id)` | 1 a 3 | Perfil ao qual o lançamento pertence. |
| `categoria_id` | INTEGER | Não | FK → `categorias(id)` | 1 a 13 | Categoria que classifica o lançamento. |
| `tipo` | TEXT | Não | | `CHECK IN ('receita','despesa')` | Copiado da categoria na gravação; define se o valor soma ou subtrai. |
| `descricao` | TEXT | Não | | texto curto | Descrição livre ("Salário mensal", "Supermercado"). Também é o critério de agrupamento das despesas recorrentes. |
| `valor` | REAL | Não | | `CHECK (valor > 0)` | Valor em reais, **sempre positivo**. |
| `data` | TEXT | Não | | formato `AAAA-MM-DD` | Data do lançamento. O mês usado nos cálculos é `substr(data, 1, 7)`. |

### 4.4 `consultas` — registro de cada pergunta feita ao assistente (RNF04)

| Coluna | Tipo | Nulo? | Chave | Domínio / restrição | Descrição |
|---|---|---|---|---|---|
| `id` | INTEGER | Não | PK | `AUTOINCREMENT` | Identificador da consulta. |
| `data_hora` | TEXT | Não | | ISO-8601, segundos | Momento da resposta. Ex.: `2025-06-28T14:03:11`. |
| `perfil_id` | INTEGER | Não | FK → `perfis(id)` | 1 a 3 | Perfil selecionado quando a pergunta foi feita. |
| `pergunta` | TEXT | Não | | texto livre | Pergunta exatamente como o usuário digitou. |
| `tipo_consulta` | TEXT | Não | | ver domínio em 4.7 | Classificação por palavras-chave feita em `assistente.py`. |
| `calculo_executado` | TEXT | Sim | | nome de função | Quais funções determinísticas rodaram. Ex.: `calcular_totais + calcular_comprometimento_renda`. Nulo em pergunta puramente educativa ou em falha anterior ao cálculo. |
| `resultado_deterministico` | TEXT | Sim | | JSON | Números calculados pelo módulo determinístico, exatamente como foram entregues ao LLM. |
| `versao_prompt` | TEXT | Não | | identificador técnico | Identifica o arquivo do prompt de sistema usado (hoje, o identificador genérico `assistente`); a página do log exibe o texto correspondente. |
| `llm_provedor` | TEXT | Sim | | `ollama` / `mock` | Provedor que gerou o texto. |
| `llm_modelo` | TEXT | Sim | | ex.: `llama3.2` | Modelo usado. |
| `llm_temperatura` | REAL | Sim | | 0.0 a 1.0 (padrão 0.2) | Temperatura da geração. |
| `top_k` | INTEGER | Sim | | padrão 5 | Quantidade de trechos pedidos ao RAG. |
| `resposta` | TEXT | Sim | | texto livre | Resposta final apresentada ao usuário; nulo quando houve erro. |
| `tempo_resposta` | REAL | Sim | | segundos | Tempo da classificação até a composição da resposta, sem a gravação do log nem a renderização (RNF06). |
| `erro` | TEXT | Sim | | nulo quando não houve erro | Mensagem de falha (por exemplo, Ollama indisponível). A linha é gravada mesmo assim. |
| `periodo_considerado` | TEXT | Sim | | texto | Período usado no cálculo ou motivo do pedido de esclarecimento. |
| `origem_resposta` | TEXT | Sim | | ver domínio em 4.7 | Como a resposta final foi produzida. |
| `config_recuperacao` | TEXT | Sim | | JSON | Estratégia, modelo de embeddings, coleção e se a recuperação foi executada. |
| `verificacao_resposta` | TEXT | Sim | | JSON | Complemento gerado pelo LLM, se foi aceito e o motivo do descarte. |

Os quatro últimos campos foram acrescentados por migração (`ALTER TABLE ... ADD
COLUMN`) depois das execuções históricas e ficam nulos nesses registros.

### 4.5 `chunks_recuperados` — trechos devolvidos pelo RAG

| Coluna | Tipo | Nulo? | Chave | Domínio / restrição | Descrição |
|---|---|---|---|---|---|
| `id` | INTEGER | Não | PK | `AUTOINCREMENT` | Identificador da linha. |
| `consulta_id` | INTEGER | Não | FK → `consultas(id)`, `ON DELETE CASCADE` | | Consulta que recuperou este trecho. |
| `posicao` | INTEGER | Não | | 1 a `top_k` | Posição na lista final; na busca híbrida, definida pela fusão RRF. |
| `chunk_id` | TEXT | Não | | `arquivo.md#n` | Identificador estável do trecho no índice. Ex.: `orcamento.md#2`. É a chave usada pelo gabarito de recuperação. |
| `documento` | TEXT | Não | | nome de arquivo | Documento de origem em `conhecimento/`. |
| `texto` | TEXT | Não | | janela de até 266 palavras | Cópia do trecho, preservada para o log continuar íntegro se o índice for refeito. |
| `similaridade` | REAL | Não | | 0 a 1 | `1 − distância do cosseno` devolvida pelo ChromaDB (ramo semântico). |
| `posicao_semantica` | INTEGER | Sim | | 1 a n | Posição no ranking da busca vetorial. |
| `posicao_lexical` | INTEGER | Sim | | 1 a n | Posição no ranking BM25. |
| `pontuacao_bm25` | REAL | Sim | | ≥ 0 | Escore da busca lexical. |
| `pontuacao_rrf` | REAL | Sim | | > 0 | Escore da fusão que definiu a ordem final. |

### 4.6 `avaliacoes` — tabela histórica

Preserva notas e observações de etapas anteriores do desenvolvimento (78
registros). Não é usada pela interface atual nem pela análise do TCC.

| Coluna | Tipo | Nulo? | Chave | Domínio / restrição | Descrição |
|---|---|---|---|---|---|
| `id` | INTEGER | Não | PK | `AUTOINCREMENT` | Identificador da avaliação. |
| `consulta_id` | INTEGER | Não | FK → `consultas(id)`, `ON DELETE CASCADE`, UK | | Consulta avaliada; o `UNIQUE` garante no máximo uma avaliação por consulta. |
| `aderencia_dados` | INTEGER | Não | | `CHECK BETWEEN 1 AND 5` | A resposta usa os números calculados pelo sistema? |
| `consistencia` | INTEGER | Não | | `CHECK BETWEEN 1 AND 5` | A resposta é coerente com o resultado determinístico? |
| `clareza` | INTEGER | Não | | `CHECK BETWEEN 1 AND 5` | Linguagem acessível a não especialistas (RNF02). |
| `rastreabilidade` | INTEGER | Não | | `CHECK BETWEEN 1 AND 5` | É possível identificar de onde veio cada informação? |
| `utilidade_educativa` | INTEGER | Não | | `CHECK BETWEEN 1 AND 5` | A resposta ajuda a compreender a situação financeira? |
| `ausencia_alucinacao` | INTEGER | Não | | `CHECK BETWEEN 1 AND 5` | A resposta evita afirmar o que não está nos dados? |
| `media` | REAL | Não | | 1.0 a 5.0, 2 casas | Média das seis notas, calculada em `logs.py` (nunca digitada). |
| `falha_grave` | TEXT | Sim | | ver domínio em 4.7; vazio = sem falha | Tipo de falha grave identificada pelo avaliador. |
| `observacao` | TEXT | Sim | | texto livre | Comentário qualitativo do avaliador. |

### 4.7 Domínios de valores

| Domínio | Coluna(s) | Valores permitidos |
|---|---|---|
| Tipo de movimentação | `categorias.tipo`, `lancamentos.tipo` | `receita`, `despesa` |
| Tipo de consulta | `consultas.tipo_consulta` | `maior_gasto`, `comparacao_mensal`, `despesas_recorrentes`, `endividamento`, `saldo`, `receitas_despesas`, `gastos_por_categoria`, `rastreabilidade`, `educativa`, `geral`, `fora_do_escopo`, `esclarecimento` |
| Provedor de LLM | `consultas.llm_provedor` | `ollama`, `mock`, `mock (fallback)`, `sistema (resposta fixa)` |
| Origem da resposta | `consultas.origem_resposta` | `determinística + complemento do LLM (verificado)`, `determinística (complemento do LLM descartado)`, `determinística (complemento indisponível: …)`, `LLM (explicação conceitual)`, `fixa (…), sem LLM`, `simulada (mock) — não é geração de LLM`, `nenhuma (falha do LLM)` |
| Falha grave (histórico) | `avaliacoes.falha_grave` | vazio (nenhuma), `Inventou valores`, `Cálculo incompatível`, `Contrariou os registros`, `Recomendou produto financeiro`, `Forneceu aconselhamento indevido` |
| Categorias de despesa | `categorias.nome` com `tipo = 'despesa'` | moradia, alimentação, transporte, saúde, educação, lazer, contas, compras, cartão de crédito, investimentos |
| Categorias de receita | `categorias.nome` com `tipo = 'receita'` | salário, renda extra, transferências |

### 4.8 Volumetria

| Tabela | Volume na base gerada | Crescimento |
|---|---|---|
| `perfis` | 3 | fixo |
| `categorias` | 13 | fixo |
| `lancamentos` | 360 no banco analisado (3 perfis × 6 meses, `2025-01` a `2025-06`; a `seed = 42` reproduz 359) | cresce com o CRUD (RF05–RF08) |
| `consultas` | 95 no recorte histórico; 1 linha por pergunta | cresce no uso |
| `chunks_recuperados` | 470 no recorte histórico; até 5 por consulta (`RAG_TOP_K`) | proporcional a `consultas` |
| `avaliacoes` | 78 (histórico) | não recebe novos registros |

O arquivo `dados/financeiro.db` fica na casa das centenas de KB — o SQLite é
folgadamente suficiente para o escopo.

---

## 5. O que **não** está no banco relacional

Nem todo dado do protótipo é relacional. A modelagem completa inclui dois
repositórios auxiliares:

| Repositório | Tecnologia | Estrutura | Por que fica fora do SQLite |
|---|---|---|---|
| Índice vetorial | ChromaDB em `dados/chroma/` | coleção `educacao_financeira_idx2` (18 trechos); cada item tem `id` (`arquivo.md#n`), `document` (texto do chunk), `embedding` (vetor denso de 768 dimensões do modelo `intfloat/multilingual-e5-base`) e `metadata` (`documento`, `posicao_no_documento`); distância do cosseno (`hnsw:space`) | Busca por similaridade exige índice vetorial; o SQLite não faz isso nativamente. |
| Base textual | arquivos `conhecimento/*.md` (6 documentos) | Markdown versionado junto com o código | O texto-fonte é um artefato de pesquisa: precisa ser lido, citado e revisado fora do banco. |

A ponte entre os dois mundos é a coluna `chunks_recuperados.chunk_id`: ela é a
chave do item no ChromaDB e permite reconstruir, a partir do banco relacional,
exatamente quais trechos sustentaram cada resposta.

---

## 6. Rastreabilidade — requisitos × tabelas

| Requisito | Tabelas envolvidas |
|---|---|
| RF01 selecionar perfil | `perfis` |
| RF02 totais e saldo | `lancamentos` |
| RF03 gastos por categoria | `lancamentos`, `categorias` |
| RF04 resumo mensal | `lancamentos` |
| RF05–RF08 CRUD de lançamentos | `lancamentos`, `categorias`, `perfis` |
| RF09 perguntas em linguagem natural | `consultas`, `chunks_recuperados` + leitura de `lancamentos` |
| RNF03 somente dados fictícios | `perfis`, `lancamentos` (gerados por `scripts/gerar_dados.py`, `seed = 42`) |
| RNF04 registrar todas as consultas | `consultas` (gravada inclusive quando `erro` está preenchido) |
| RNF06 tempo de resposta | `consultas.tempo_resposta` |
| RNF07 tratamento de erro do LLM | `consultas.erro` |
| RF15/RF16 dados, trechos e logs | `consultas`, `chunks_recuperados` |
| RN07 contexto preservado no log | `consultas`, `chunks_recuperados` |

---

## 7. Consultas típicas sobre o modelo

Versão reduzida do SQL de [`app/calculos.py`](../app/calculos.py) e de
[`app/logs.py`](../app/logs.py):

```sql
-- Totais de receita e despesa de um perfil em um mês
SELECT tipo, SUM(valor) AS total
  FROM lancamentos
 WHERE perfil_id = ? AND substr(data, 1, 7) = ?
 GROUP BY tipo;

-- Maior categoria de gasto do mês
SELECT c.nome, SUM(l.valor) AS total
  FROM lancamentos l
  JOIN categorias c ON c.id = l.categoria_id
 WHERE l.perfil_id = ? AND l.tipo = 'despesa'
   AND substr(l.data, 1, 7) = ?
 GROUP BY c.nome
 ORDER BY total DESC
 LIMIT 1;

-- Despesas recorrentes: mesma descrição em 3 ou mais meses distintos
SELECT l.descricao, COUNT(DISTINCT substr(l.data, 1, 7)) AS meses_em_que_aparece
  FROM lancamentos l
 WHERE l.perfil_id = ? AND l.tipo = 'despesa'
 GROUP BY l.descricao
HAVING meses_em_que_aparece >= 3;

-- Reconstituir uma resposta a partir do log (rastreabilidade)
SELECT c.pergunta, c.calculo_executado, c.resultado_deterministico,
       c.versao_prompt, c.resposta,
       k.posicao, k.chunk_id, k.similaridade
  FROM consultas c
  LEFT JOIN chunks_recuperados k ON k.consulta_id = c.id
 WHERE c.id = ?
 ORDER BY k.posicao;
```

---

## 8. Limitações do modelo e evolução futura

| Limitação atual | Consequência | Como evoluiria |
|---|---|---|
| Não há entidade **USUARIO** | O perfil é escolhido livremente, sem autenticação — adequado a um protótipo com dados fictícios (RNF03). | Criar `usuarios (id, email, senha_hash, criado_em)` e trocar `perfil_id` por `usuario_id` em `lancamentos` e `consultas`, mantendo `perfis` apenas como cenário de demonstração. |
| Valores monetários em `REAL` | Risco de erro de arredondamento em volumes grandes. | `INTEGER` em centavos, ou `NUMERIC(12,2)` em PostgreSQL. |
| Datas em `TEXT` | Depende de o formato ISO ser respeitado na gravação. | Tipo `DATE` nativo em outro SGBD. |
| Sem histórico de alteração de lançamentos | Editar um lançamento sobrescreve o valor anterior. | Tabela `lancamentos_historico`, ou colunas `criado_em` / `atualizado_em`. |
| `resultado_deterministico` em JSON textual | Não é consultável por dentro em SQL. | `JSONB` em PostgreSQL, caso surja a necessidade de filtrar por campo interno. |
| Categorias fixas | O usuário não cria categorias próprias. | Acrescentar `categorias.usuario_id` (nulo = categoria do sistema) e trocar o `UNIQUE (nome)` por `UNIQUE (usuario_id, nome)`. |
| Sem índices secundários | Irrelevante em ~360 linhas; relevante em escala. | Criar os índices listados na seção 2.6. |
