# Configuração verificada do protótipo

Última conferência: 24/11/2026 (versões de software e `.env`). Hardware,
modelo e índice foram conferidos em 09/11/2026 e não mudaram.

Somente informações conferidas diretamente no ambiente, no código ou nos
arquivos. O que não pôde ser conferido está marcado como **não verificado**.

## Software

| Item | Valor verificado | Como foi verificado |
|---|---|---|
| Python (ambiente `.venv`) | 3.11.9 | `.venv/Scripts/python --version` |
| fastapi / starlette / uvicorn | 0.115.6 / 0.41.3 / 0.34.0 | `pip list` |
| jinja2 | 3.1.5 | `pip list` |
| chromadb | 0.6.3 | `pip list` e metadados da coleção |
| sentence-transformers / transformers / tokenizers | 3.3.1 / 4.57.6 / 0.22.2 | `pip list` |
| torch | 2.14.1+cpu (sem CUDA: embeddings calculados na CPU) | `torch.__version__`, `torch.cuda.is_available()` |
| huggingface_hub / pydantic / numpy | 0.36.2 / 2.14.1 / 2.4.6 | `pip list` |
| pytest / httpx | 8.3.4 / 0.28.1 | `pip list` |
| Ollama | 0.40.17 em 24/11/2026 (o TCC cita 0.40.16, versão conferida em 13/11/2026; o Ollama se atualiza automaticamente) | `ollama --version` |
| Sistema operacional | Microsoft Windows 11 Home | `Win32_OperatingSystem` |

## LLM

| Item | Valor verificado |
|---|---|
| Provedor | Ollama local (`LLM_PROVIDER=ollama`, `http://localhost:11434`) |
| Modelo / tag | `llama3.2:latest` (ID `a80c4f17acd5`) |
| Arquitetura / parâmetros | llama, 3,2 B |
| Quantização | Q4_K_M |
| Tamanho do arquivo | 2,0 GB (`ollama list`); 2,6 GB carregado (`ollama ps`) |
| Contexto | 131.072 (máximo do modelo); 4.096 em uso no carregamento observado (`ollama ps`) |
| Processador usado pelo Ollama | 100% GPU no carregamento observado (`ollama ps`) |
| Temperatura | 0,2 (`.env`; gravada em cada log) |
| Tempo limite | 120 s (`.env`) |
| Contingência simulada (mock) | `LLM_FALLBACK_MOCK=true` no `.env`; a resposta simulada é identificada no log e nunca é usada como complemento |

## Recuperação (configuração ativa)

| Item | Valor verificado |
|---|---|
| Modelo de embeddings | `intfloat/multilingual-e5-base`, revisão `d128750597153bb5987e10b1c3493a34e5a4502a` (cache do Hugging Face) |
| Dimensão | 768 |
| Limite de entrada | 512 tokens (`max_seq_length`) |
| Prefixos | `query: ` (pergunta) e `passage: ` (trecho) — conferido: vetores recalculados com `passage: ` têm cosseno 1,0 com os persistidos |
| Coleção ativa | `educacao_financeira_idx2` (`indice_v2`, criada em 09/11/2026 19:22) |
| Coleção anterior (preservada) | `educacao_financeira` (sem metadados de versão; mesmo modelo, mesmos 18 textos e vetores) |
| Métrica | `cosine` (`hnsw:space`); similaridade = 1 − distância |
| Segmentação | por palavras: 266 palavras, sobreposição de 53 (derivadas de 400 e 80 tokens nominais ÷ 1,5) |
| Tokens reais por trecho | 145 a 372 (tokenizador do modelo, com prefixo e tokens especiais); nenhum trecho truncado ou subdividido |
| Trechos | 18 (6 documentos × 3) |
| Estratégia | híbrida: busca vetorial + BM25 (k1 = 1,5; b = 0,75) combinadas por RRF (k = 60) |
| top-k | 5 |

## Prompt

Arquivo atual: `app/prompts/assistente.txt` (identificador `assistente`,
gravado em `versao_prompt`; texto no Apêndice A do TCC). As versões anteriores
estão preservadas em `app/prompts/historico/` para que os logs antigos exibam o
texto realmente usado.

## Hardware

| Item | Valor verificado |
|---|---|
| CPU | 12th Gen Intel Core i9-12900H, 14 núcleos, 20 threads |
| RAM | 15,7 GB |
| GPU | NVIDIA GeForce RTX 3060 Laptop GPU (driver 31.0.15.2892) e Intel Iris Xe Graphics |
| VRAM | **não verificado** |

## Dados simulados

| Item | Valor verificado |
|---|---|
| Gerador | `scripts/gerar_dados.py`, `random.seed(SEED_DADOS)` com `SEED_DADOS=42`, 6 meses até `2025-06` |
| Regras | por perfil: receitas fixas e despesas fixas lançadas todo mês no mesmo dia, com valor = base ± variação (`random.uniform`; variação 0 = valor fixo); despesas variáveis com quantidade fixa por mês, valor sorteado entre mínimo e máximo e dia sorteado de 1 a 28 |
| Banco em uso | `dados/financeiro.db`: 3 perfis, 13 categorias, 360 lançamentos (jan–jun/2025) |
| Reprodutibilidade | **parcial**: regenerando com a seed 42 em banco temporário, 359 de 360 lançamentos coincidem. No perfil 1, o lançamento gerado "Compra de roupas" (R$ 184,58, 14/04/2025) não existe no banco, e existe o lançamento id 2522 "Brinquedo Hottwheels", R$ 250,00, 25/04/2025, registrado como **receita** na categoria **salário** (inclusão manual). Os dados não foram alterados. |

## Origem das evidências

| Evidência | Local |
|---|---|
| Backup antes das correções | `dados/backups/antes_correcoes_20261109/` (banco, ChromaDB, `.env`, prompts, SHA-256) |
| Métricas de recuperação (Hit@1, Hit@5, MRR@5) e tempos do histórico | `dados/analise/analise_20261113_095525.json` e `.md`; resumo em [`verificacao.md`](verificacao.md) |

Rodadas e avaliações anteriores (prompt v4, classificação) permanecem em
`dados/evidencias/` e `dados/classificacao/` como registro do desenvolvimento;
não integram a análise do TCC.
