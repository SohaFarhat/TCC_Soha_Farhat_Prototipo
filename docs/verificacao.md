# Verificação do protótipo

Registra **como** o funcionamento do protótipo é conferido e os resultados já
medidos, na mesma delimitação do TCC: análise descritiva dos registros, sem
rubrica de notas, sem estudo com participantes e sem comparação entre versões
do assistente. Nenhum resultado foi estimado ou preenchido por conveniência.

| O que é verificado | Como | Seção |
|---|---|---|
| Recuperação de trechos (RAG) | Hit@1, Hit@5 e MRR@5 nas 13 perguntas do gabarito | 1 |
| Corretude dos cálculos e do fluxo | testes automatizados (`pytest`) | 2 |
| Requisitos do CRUD (RF05–RF08) | testes de aceitação pelas rotas HTTP | 2.1 |
| Registro de todas as consultas (RNF04, RN06) | construção do fluxo + conferência do banco | 3 |
| Tempo de resposta (RNF06) | campo `tempo_resposta` dos logs | 4 |

---

## 1. Recuperação de trechos

### 1.1 Instrumentos

- `dados/perguntas_teste.json`: **13 perguntas** distribuídas entre os três
  perfis (maior gasto, saldo, comparação mensal, despesas recorrentes,
  alimentação, endividamento, metas e perguntas sem contexto suficiente).
- `dados/gabarito_recuperacao.json`: para cada pergunta, os trechos
  considerados pertinentes, julgados pela leitura dos 18 trechos da base.
  Quatro perguntas têm quatro trechos relevantes, oito têm três e uma tem dois.

O gabarito depende da segmentação (400/80 "tokens" configurados, aplicados como
janelas de 266 palavras com sobreposição de 53). Mudar a segmentação muda os
identificadores dos trechos e obriga a refazer o gabarito; o teste
`test_gabarito_so_cita_chunks_que_existem_de_verdade` impede essa
inconsistência.

### 1.2 Resultado na configuração final

Busca híbrida: semântica com `intfloat/multilingual-e5-base` + lexical BM25
(k1 = 1,5; b = 0,75), fundidas por RRF (k = 60), top-k = 5. Calculado sobre o
ranking final, sem reordenar pela similaridade de cosseno
(`python scripts/analise_quantitativa.py`):

| Indicador | Contagem ou cálculo | Resultado |
|---|---|---|
| Hit@1 | 12/13 | 0,9231 |
| Hit@5 | 13/13 | 1,0000 |
| MRR@5 | (12 + 1/5) / 13 | 0,9385 |

Em uma pergunta, o primeiro trecho relevante apareceu na quinta posição; nas
demais, na primeira.

**Limitação.** As mesmas 13 perguntas foram usadas para escolher a estratégia
(1.3) e para medi-la, o que tende a favorecer a configuração escolhida. Os
valores caracterizam esse conjunto e não medem a correção das respostas do LLM.

### 1.3 Registro da escolha da estratégia

Com a base, os 18 trechos e o gabarito fixos, mudou-se apenas a forma de
ordenar os trechos (`python scripts/comparar_recuperacao.py`, resultado em
`dados/comparacao_recuperacao.json`). Métricas da época:

| Estratégia | precision@5 | recall@5 | Perguntas sem acerto |
|---|---|---|---|
| lexical (BM25) | 0,5231 | 0,8205 | — |
| semântica: MiniLM-L12 (1ª rodada) | 0,3846 | 0,6090 | Q09, Q12 |
| híbrida: MiniLM-L12 + BM25 | 0,5077 | 0,7949 | Q12 |
| semântica: mpnet-base | 0,3846 | 0,5962 | Q02, Q09, Q12 |
| híbrida: mpnet-base + BM25 | 0,5077 | 0,7949 | Q12 |
| semântica: e5-base | 0,4923 | 0,7692 | Q12 |
| **híbrida: e5-base + BM25 (adotada)** | **0,5385** | **0,8397** | — |

A fusão usa parâmetros padrão da literatura, sem ajuste fino nas 13 perguntas.
A precision@5 tem teto de 0,6462 nesta base, porque quase todas as perguntas
têm menos de cinco trechos pertinentes. Esta tabela é registro do
desenvolvimento; o TCC apresenta apenas os indicadores de 1.2.

---

## 2. Testes automatizados

Executados com `pytest -v` na raiz do projeto: **215 testes**, todos aprovados
na execução mais recente. Cada teste usa um banco novo em pasta temporária, sem
tocar em `dados/financeiro.db`.

| Arquivo | Testes | O que cobre |
|---|---|---|
| `tests/test_assistente.py` | 81 | classificação, interpretação de período, conclusão calculada, verificação do complemento e contingência |
| `tests/test_calculos.py` | 35 | funções do módulo determinístico e validação do CRUD |
| `tests/test_recuperacao.py` | 30 | segmentação, sobreposição, integridade do gabarito, BM25, RRF e recuperação |
| `tests/test_aceitacao_crud.py` | 26 | aceitação de RF05 a RF08 pelas rotas HTTP (2.1) e janelas de cálculo dos cartões do Início |
| `tests/test_formatacao_resposta.py` | 15 | limpeza da resposta do LLM: padrão brasileiro de valores, remoção do raciocínio interno (RNF10) e marcação |
| `tests/test_logs.py` | 11 | páginas de logs, filtro pelo perfil do topo e prompt exibido conforme o log |
| `tests/test_rag_indice.py` | 11 | coleção vetorial (metadados, recusa de coleção ausente ou de outro modelo) e ordenação híbrida por RRF |
| `tests/test_resposta_direta.py` | 6 | conclusão produzida pelo código, respostas fixas e pergunta conceitual sem valores |

### 2.1 Testes de aceitação do CRUD

`tests/test_aceitacao_crud.py` age como o navegador: envia o formulário para
a rota, segue o redirecionamento e confere a página exibida e o que foi gravado
no banco. É a evidência de teste citada no Quadro 14 do TCC.

| Requisito | Critério de aceite verificado |
|---|---|
| RF05 Cadastrar | formulário abre; cadastro válido grava, redireciona (303) e mostra "Lançamento cadastrado com sucesso."; o valor entra nos totais do painel; 9 entradas inválidas (descrição vazia, valor zero, negativo ou não numérico, data inexistente, data futura, categoria de outro tipo, categoria inexistente, tipo inválido) devolvem a mensagem de erro, não gravam nada e preservam o que foi digitado |
| RF06 Consultar | a listagem mostra só o perfil escolhido; filtros por tipo, mês e categoria |
| RF07 Editar | formulário vem preenchido; edição válida atualiza sem criar registro; edição inválida mostra o erro e mantém o original; lançamento inexistente é avisado |
| RF08 Excluir | exclusão remove, avisa e não afeta outro perfil; lançamento inexistente é avisado |
| Fluxo completo | cadastrar → consultar → editar → excluir, na ordem do usuário |

Executar: `pytest tests/test_aceitacao_crud.py -v`.

---

## 3. Registro das consultas (RNF04)

O registro de 100% das consultas é garantido **por construção**:

- `app/assistente.py` chama `logs.registrar_consulta()` depois da geração e
  fora de qualquer condição de sucesso, inclusive nas respostas fixas;
- quando o LLM falha, o cliente devolve a mensagem em `erro` em vez de
  propagar a exceção, e o log continua sendo gravado;
- falhas da recuperação são capturadas e acrescentadas ao mesmo campo `erro`;
- `logs.log_esta_completo()` confere os campos obrigatórios e o resultado
  aparece na página de detalhe de cada log.

**Recorte histórico** (`dados/financeiro.db`): 95 consultas (ids 3 a 97), 470
trechos registrados, 95 de 95 com log completo. Quatro consultas têm erro
registrado: 3 (falha de conexão com o Ollama, respondida pela contingência
simulada), 4 (modelo ausente, contingência simulada), 6 (falha na recuperação)
e 48 (tempo limite do LLM). A integridade do recorte pode ser conferida com
`python scripts/verificar_historico.py --comparar <arquivo de referência>`.

Os campos `periodo_considerado`, `origem_resposta`, `config_recuperacao` e
`verificacao_resposta` foram acrescentados depois dessas execuções e estão
vazios no recorte histórico.

---

## 4. Tempos de resposta (RNF06)

O cronômetro começa no início de `responder`, antes da classificação, e
termina após a composição da resposta; não inclui a gravação do log nem a
renderização da página.

| Conjunto | n | Média | Mediana | Mínimo | Máximo |
|---|---|---|---|---|---|
| Todas as consultas | 95 | 13,241 | 7,831 | 2,076 | 122,102 |
| Ollama, sem erro registrado | 91 | 11,721 | 7,782 | 3,009 | 73,237 |

O segundo grupo exclui os ids 3, 4, 6 e 48. A primeira chamada de cada sessão
(carregamento dos modelos) não pode ser isolada no histórico.
