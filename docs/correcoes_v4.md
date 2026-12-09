# Correções de 09/11/2026 — versão `assistente_v4` e índice `indice_v2`

> **Registro histórico (09/11/2026).** Descreve o estado do projeto naquela
> data. Desde então, o prompt passou a ser um único arquivo
> (`app/prompts/assistente.txt`; versões anteriores em `app/prompts/historico/`),
> a variável `VERSAO_PROMPT` deixou de existir e alguns scripts citados na
> seção 6 foram renomeados ou removidos em 24/11/2026. Configuração atual: `docs/configuracao_verificada.md`
> e `docs/arquitetura.md`.

Registro das correções aplicadas, dos testes executados e das evidências
produzidas. Configuração verificada: `docs/configuracao_verificada.md`.
Nenhum dado financeiro foi regenerado ou alterado; nenhuma consulta,
avaliação, documento ou índice antigo foi apagado.

## 1. Problemas confirmados

| # | Problema | Evidência |
|---|---|---|
| 1 | "Gastei mais que ganhei?" classificada como `maior_gasto` | `classificar_pergunta` (expressão "gastei mais") |
| 2 | "O que significa estar com o orçamento em déficit?" classificada como `saldo` ("déficit" na lista de saldo, antes de `educativa`). O LLM recebeu os números do perfil e os aplicou ao conceito | consultas 67 (perfil 2, v2: saldo positivo de R$ 194,27 chamado de déficit) e 80 (perfil 3, v2: comprometimento de 108,1% apresentado como percentual do déficit; o correto é ≈ 8,1%) |
| 3 | Pergunta não reconhecida virava `geral`, e o LLM recebia o resumo completo sem uma conclusão calculada | `classificar_pergunta`; `executar_calculo` |
| 4 | Período sempre igual ao mês mais recente; um mês citado na pergunta era ignorado em silêncio | `executar_calculo` |
| 5 | Cartão "Maior categoria de gasto" sem indicar o mês | `index.html` |
| 6 | `indexar_base()` apagava a coleção antes de recriá-la (índices antigos não eram preservados), e a coleção não registrava modelo, revisão nem versão | `rag.py` |
| 7 | Na busca híbrida, só a similaridade vetorial era gravada; a ordem (RRF) e o escore BM25 se perdiam | `chunks_recuperados` |
| 8 | Coleção ausente era criada vazia e virava recuperação vazia silenciosa; não havia checagem de modelo incompatível | `obter_colecao` (`get_or_create_collection`) |
| 9 | O log não registrava o período, a origem da resposta (determinística/LLM/mock/fixa) nem a configuração da recuperação | tabela `consultas` |
| 10 | Documentação divergente: README, `docs/arquitetura.md` e uma docstring citavam MiniLM, mas a configuração ativa e a coleção usam `intfloat/multilingual-e5-base` (768 dim.) | `.env`, coleção persistida |
| 11 | "400 tokens" é nominal: a segmentação é por palavras (266), com 145 a 372 tokens reais. **Não havia truncamento** (limite de 512) | tokenizador do modelo |
| 12 | O banco não é exatamente reproduzível pela seed 42: 1 de 360 lançamentos difere (id 2522 "Brinquedo Hottwheels", receita/salário, inclusão manual). **Não corrigido** (decisão da autora) | regeneração em banco temporário |

O conjunto de 36 perguntas citado no TCC (77,78%) **não está no repositório**.

## 2. Correções aplicadas

- **Índice versionado (`indice_v2`)**: coleção nova `educacao_financeira_idx2`,
  com metadados de modelo, revisão, prefixos, segmentação, tokens mínimos e
  máximos, limite do modelo, versões das bibliotecas e data. A coleção antiga
  foi preservada. A indexação recusa sobrescrever coleções (`--substituir`
  precisa ser explícito). Os tokens são contados com o tokenizador do modelo,
  e trechos acima do limite são subdivididos (nenhum foi necessário).
  Verificação antes da troca: 18 de 18 consultas com resultado idêntico ao da
  coleção antiga.
- **Recuperação**: erro explícito para coleção ausente (`IndiceIndisponivel`)
  e para modelo ou dimensão incompatível (`IndiceIncompativel`); conversão de
  distância conforme a métrica da coleção; escores separados (similaridade
  cosseno, BM25, RRF e posições) gravados no log; desempate determinístico.
- **`assistente_v4`** (v1–v3 inalteradas e selecionáveis):
  classificação revisada com precedência explícita; pedido de esclarecimento
  para perguntas não reconhecidas (sem LLM); perguntas conceituais **não
  recebem dados do perfil**; frase principal determinística para todos os
  tipos numéricos, com período explícito; "Sim./Não." para perguntas fechadas
  sobre o saldo; percentuais com significado explícito ("as despesas equivalem
  a 108,1% da renda; portanto o déficit corresponde a 8,1% da renda");
  período citado (mês, período completo) ou esclarecimento quando o mês não
  existe ou a expressão não é suportada.
- **Verificação do complemento do LLM**: descarta o complemento que cita
  números, valores, percentuais ou meses, ou que usa termos contrários ao
  sinal calculado (déficit × saldo positivo; aumento × redução). É uma
  checagem por palavras: pode descartar frases corretas e **não detecta toda
  contradição ou imprecisão**. O texto descartado fica no log.
- **Log**: novas colunas (migração `ADD COLUMN`, valores antigos ficam `NULL`):
  `periodo_considerado`, `origem_resposta`, `config_recuperacao`,
  `verificacao_resposta`; e, nos trechos, `posicao_semantica`,
  `posicao_lexical`, `pontuacao_bm25`, `pontuacao_rrf`. A configuração atual
  não é atribuída a consultas antigas. Mock é rotulado como "simulada (mock) —
  não é geração de LLM".
- **Interface**: mês no cartão "Maior categoria de gasto"; rótulos "similaridade
  cosseno (vetorial)", BM25 e RRF, com nota de que não se trata de percentual
  de certeza; período, origem, configuração e verificação no detalhe do log.
  A aba Validação não foi recriada.

## 3. Arquivos modificados ou criados

| Arquivo | Finalidade |
|---|---|
| `app/rag.py` | índice versionado, contagem de tokens, compatibilidade, métrica, escores separados |
| `app/assistente.py` | classificação v4, período, conclusões v4, esclarecimento, verificação do complemento, `responder_v4` |
| `app/calculos.py` | `calcular_indicadores_saldo` (usada só pela v4) |
| `app/logs.py`, `app/banco.py` | novos campos e migração compatível |
| `app/configuracoes.py` | `RAG_VERSAO_INDICE`; nota sobre tokens nominais |
| `app/prompts/assistente_v4.txt` | nova versão do prompt (cópia da v3 + duas regras) |
| `app/templates/index.html`, `assistente.html`, `log_detalhe.html` | mês do cartão; rótulos dos escores; novos campos |
| `.env`, `.env.example` | `RAG_NOME_COLECAO=educacao_financeira_idx2`, `VERSAO_PROMPT=assistente_v4` |
| `scripts/indexar_conhecimento.py` | `--colecao`, `--substituir`, relatório de tokens |
| `scripts/executar_rodada_v4.py` | rodada real em cópia do banco, sem fallback, com conferência independente |
| `scripts/avaliar_classificacao.py`, `scripts/avaliar_recuperacao_v4.py` | avaliações sem sobrescrever resultados antigos |
| `tests/test_assistente_v4.py`, `tests/test_rag_indice.py` | 73 testes novos (banco e ChromaDB temporários) |
| `dados/classificacao/*`, `dados/gabarito_recuperacao_verificacao_v4.json` | conjuntos de ajuste e de verificação (provisórios) |
| `README.md` | modelo de embeddings, coleção e versão do prompt |

## 4. Testes e resultados

**Testes isolados (pytest, banco e índice temporários, LLM substituído):**
199 passaram (126 anteriores + 73 novos). Cobrem Ollama indisponível, modelo
ausente, tempo limite (com e sem fallback), falha e ausência de recuperação,
coleção vazia ou incompatível, fora do escopo, ausência de lançamentos,
receita zero, migração sem perda e preservação do fluxo v3.

**Classificação** (só as funções de classificação, sem LLM):

| Conjunto | Tipo correto | Período correto | Observação |
|---|---|---|---|
| Ajuste (29 perguntas; usadas para escrever as regras) | 29/29 | 6/6 | regressão, não mede desempenho |
| Verificação (34 perguntas novas, execução única) | 31/34 (91,18%) | 13/14 | rótulos provisórios, escritos pela IA que implementou as regras |

Falhas na verificação, **não corrigidas** para preservar a independência do
conjunto: V04 "Qual categoria levou a maior parte do meu dinheiro?" →
esclarecimento; V10 "Qual percentual da minha renda vai para despesas?" →
receitas_despesas; V32 "Ganhei mais do que gastei?" → receitas_despesas;
V31 "Quanto eu gastei ao todo?" → período padrão (mês mais recente, dito na
resposta) em vez do período completo.

**Recuperação** (configuração ativa; unidade = trecho; P@5 com denominador
fixo 5; médias por pergunta):

| Conjunto | Hit@1 | Hit@5 | Precision@5 (teto) | Recall@5 |
|---|---|---|---|---|
| Gabarito original (13; usado na escolha da configuração) | 0,9231 | 1,0000 | 0,5385 (0,6462) | 0,8397 |
| Verificação provisória (12 novas) | 1,0000 | 1,0000 | 0,2833 (0,2833) | 1,0000 |

O gabarito original reproduz os valores já documentados em `docs/verificacao.md`.
O conjunto novo foi rotulado pela IA a partir dos títulos das seções, o que
tende a favorecer a busca lexical; o resultado deve ser lido como provisório.
Falha no gabarito original: Q12 (pedido fora do escopo) sem trecho de
`limites.md` na 1ª posição.

**Geração real** (`scripts/executar_rodada_v4.py`; Ollama `llama3.2:latest`,
temperatura 0,2, **sem fallback**, cópia do banco):
20 casos (5 perguntas × 3 perfis + consultas históricas 67 e 80 + "Gastei mais
que ganhei?" nos 3 perfis). 17 acionaram o LLM (12 complementos aceitos, 0
descartados; 5 explicações conceituais) e 3 foram respondidos por regra (fora
do escopo). 20/20 passaram na conferência independente (valores, sinal, mês e
ausência de dados do perfil nos conceitos). Tempo (classificação → composição
da resposta): mediana de 7,92 s nos casos com LLM; o primeiro caso levou
53,55 s (carregamento dos modelos). Nenhum mock foi usado.

Observação qualitativa (leitura manual das respostas): os complementos ainda
trazem imprecisões que a verificação não detecta, por exemplo "conta de
energia" citada como despesa de moradia (casos 1 e 6) e uma interpretação
especulativa sobre o comportamento do usuário (caso 8).

## 5. Pendências

1. **Migração do banco principal**: acontece na próxima vez que o servidor
   subir (`ADD COLUMN`; backup em `dados/backups/antes_correcoes_20261109/`).
   *Resolvido: as colunas novas já existem no banco.*
2. **Revisão humana** dos conjuntos provisórios de classificação e de
   recuperação. *Fora do escopo do TCC, que usa apenas o gabarito original de 13 perguntas.*
3. **Lançamento id 2522** ("Brinquedo Hottwheels", receita/salário): decidir
   se mantém, corrige pela aba Lançamentos ou regenera os dados.
   *Decidido: mantido e documentado no TCC (seção 3.4.2); os dados não foram regenerados.*
4. `docs/arquitetura.md` ainda cita o MiniLM (documento de projeto histórico).
   *Resolvido em 24/11/2026: o documento foi atualizado.*
5. VRAM da GPU não verificada.

## 6. Como executar e conferir

```bash
.venv\Scripts\activate
uvicorn app.main:app --reload            # http://127.0.0.1:8000
python -m pytest -q                      # 199 testes
python scripts/executar_rodada_v4.py     # nova rodada real (Ollama em execução)
python scripts/avaliar_classificacao.py
python scripts/avaliar_recuperacao_v4.py
python scripts/indexar_conhecimento.py --colecao <nova_colecao>   # reindexar sem apagar
```

Para voltar à configuração anterior: `RAG_NOME_COLECAO=educacao_financeira`
e `VERSAO_PROMPT=assistente_v3` no `.env`.
