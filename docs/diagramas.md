# Diagramas do protótipo

Todos os diagramas do projeto reunidos em um único arquivo, em Mermaid. Podem
ser visualizados no VS Code (extensão Markdown Preview Mermaid), no GitHub ou em
<https://mermaid.live>.

| Seção | Diagrama | Situação |
|---|---|---|
| 1 | Casos de uso | atualizado (Figura 4 do TCC) |
| 2 | Atividades — responder a uma pergunta | atualizado (Figura 5 do TCC) |
| 3 | Atividades — cadastrar um lançamento | sem alteração |
| 4 | Classes | atualizado (Figura 7 do TCC); dependências entre módulos sem alteração |
| 5 | Arquitetura | atualizado |
| 6 | Modelo de dados (MER e modelo lógico) | MER conceitual atualizado; demais sem alteração |

> **Sobre o diagrama de classes:** o protótipo foi implementado em Python com
> **módulos e funções**, não com classes. O diagrama da seção 4 é um **modelo
> conceitual**: as entidades correspondem às tabelas do banco e os "serviços"
> correspondem aos módulos.

---

## 1. Diagrama de casos de uso

O Mermaid não possui notação nativa de casos de uso da UML: os casos de uso
aparecem em formato de cápsula e os atores como texto com o estereótipo
«actor». A fronteira do sistema é o retângulo com o nome do protótipo.

```mermaid
flowchart LR
    U["«actor»<br/><b>Usuário</b>"]
    O["«actor»<br/><b>Ollama</b>"]

    subgraph SIS["Protótipo de controle financeiro pessoal"]
        UC1(["Selecionar perfil"])
        UC2(["Consultar finanças"])
        UC3(["Gerenciar lançamentos"])
        UC4(["Perguntar ao assistente"])
        UC5(["Consultar logs"])
        UC6(["Calcular indicadores financeiros"])
        UC7(["Recuperar conteúdo educativo"])
        UC8(["Gerar explicação"])
        UC9(["Registrar log"])
    end

    U --- UC1
    U --- UC2
    U --- UC3
    U --- UC4
    U --- UC5

    UC6 -.->|"«extend»<br/>[pergunta financeira que exige valores,<br/>com período disponível nos dados]"| UC4
    UC7 -.->|"«extend»<br/>[pergunta sem resposta fixa]"| UC4
    UC8 -.->|"«extend»<br/>[pergunta sem resposta fixa]"| UC4
    UC4 -.->|"«include»"| UC9

    UC8 --- O

    classDef ator fill:none,stroke:none,color:#000000
    classDef caso fill:#ffffff,stroke:#333333,stroke-width:1px,color:#000000
    class U,O ator
    class UC1,UC2,UC3,UC4,UC5,UC6,UC7,UC8,UC9 caso
    style SIS fill:#ffffff,stroke:#333333,stroke-width:1px,color:#000000
```

| Vínculo | Condição no código (`app/assistente.py`, `responder`) |
|---|---|
| «include» Registrar log | Toda pergunta gera um registro, inclusive as respostas fixas e as falhas do LLM. |
| «extend» Calcular indicadores financeiros | Pergunta financeira que exige valores, com período disponível nos dados. |
| «extend» Recuperar conteúdo educativo | Pergunta sem resposta fixa. |
| «extend» Gerar explicação | Pergunta sem resposta fixa; o Ollama é acionado mesmo que a recuperação falhe. |

Recebem **resposta fixa**, sem RAG e sem LLM, as perguntas fora do escopo, sobre
rastreabilidade, não reconhecidas ou com período indisponível nos dados.

---

## 2. Diagrama de atividades — Fluxo 1: responder a uma pergunta

Fluxo principal do protótipo (`app/assistente.py`, `responder`, e
`app/llm.py`, `gerar_resposta`).

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 20, "rankSpacing": 28}} }%%
flowchart TD
    INI(["Início"]) --> C{"Classificar pergunta<br/>(tipo e período)"}

    C -->|"sem uso do LLM"| FX["Resposta fixa: fora do escopo,<br/>rastreabilidade, pergunta ou<br/>período não reconhecido"]
    C -->|"financeira"| E["Calcular e montar<br/>a conclusão"]
    C -->|"conceitual"| R

    E --> R["Recuperar trechos (RAG)"]
    R --> G["Gerar texto no Ollama"]

    G -->|"financeira"| J{"Complemento<br/>aceito?"}
    J -->|"sim"| K["Conclusão +<br/>complemento"]
    J -->|"não ou Ollama<br/>indisponível"| L["Só a conclusão<br/>calculada"]
    G -->|"conceitual"| M["Explicação do LLM<br/>(se falhar: mock ou aviso)"]

    FX --> Z
    K --> Z
    L --> Z
    M --> Z
    Z["Registrar consulta no log"] --> FIM(["Fim"])
```

Pontos que o diagrama deixa explícitos:

- o cálculo acontece **antes** e **independentemente** do LLM, e só nas
  perguntas financeiras; as perguntas conceituais não recebem dados do perfil;
- nas perguntas financeiras, o complemento do LLM só é exibido se passar pela
  verificação; sem o Ollama, a resposta é a conclusão calculada;
- a contingência simulada (`LLM_FALLBACK_MOCK`) só aparece nas perguntas
  conceituais e fica identificada como mock;
- **todos os caminhos convergem para o registro no log**, inclusive as respostas
  fixas e as falhas;
- uma falha na recuperação (RAG) é registrada no log e não interrompe o fluxo.

---

## 3. Diagrama de atividades — Fluxo 2: cadastrar um lançamento

```mermaid
flowchart TD
    inicio([Início]) --> b1["Preencher tipo, categoria,<br/>descrição, valor e data"]
    b1 --> c1{"Dados válidos?"}
    c1 -->|não| erro["Reexibir o formulário com a mensagem<br/>de erro, mantendo o que foi digitado"]
    erro --> b1
    c1 -->|sim| b2["INSERT na tabela lancamentos"]
    b2 --> b3["Redirecionar (303) para a listagem<br/>com mensagem de sucesso"]
    b3 --> b4["Recalcular totais, gráficos e resumo"]
    b4 --> fim([Fim])

    style b4 fill:#e8f3ec,stroke:#2f6b46
```

As quatro regras verificadas em "Dados válidos?" (`app/crud.py`):

| Ordem | Regra | Rejeita quando |
|---|---|---|
| 1 | Descrição obrigatória | campo em branco |
| 2 | Valor numérico positivo | não é número ou é ≤ 0 (aceita `1.234,56` e `1234.56`) |
| 3 | Data válida | formato inválido ou data futura |
| 4 | Categoria compatível | categoria inexistente ou de tipo diferente do lançamento |

O redirecionamento com status 303 evita que atualizar a página reenvie o
formulário e duplique o lançamento.

---

## 4. Diagrama de classes

Modelo conceitual. As entidades correspondem às tabelas do SQLite e os nomes
dos atributos seguem o esquema de `app/banco.py`; o modelo de dados completo
está na seção 6.

```mermaid
classDiagram
    direction TB

    class Categoria {
        +id: int
        +nome: str
        +tipo: str
    }

    class Perfil {
        +id: int
        +nome: str
        +descricao: str
    }

    class Lancamento {
        +id: int
        +tipo: str
        +descricao: str
        +valor: float
        +data: str
    }

    class Consulta {
        +id: int
        +data_hora: str
        +pergunta: str
        +tipo_consulta: str
        +periodo_considerado: str
        +versao_prompt: str
        +resposta: str
        +origem_resposta: str
        +verificacao_resposta: str
        +tempo_resposta: float
    }

    class ChunkRecuperado {
        +id: int
        +posicao: int
        +documento: str
        +texto: str
        +similaridade: float
    }

    Categoria "1" -- "0..*" Lancamento
    Perfil "1" -- "0..*" Lancamento
    Perfil "1" -- "0..*" Consulta
    Consulta "1" -- "0..*" ChunkRecuperado

    note for ChunkRecuperado "Até 5 trechos por consulta\n(configuração padrão do RAG: top_k = 5)"
```

### Serviços (módulos) e suas dependências

Cada caixa é um módulo Python; são listadas apenas as operações representativas
de cada um.

```mermaid
classDiagram
    direction LR

    class Main {
        <<rotas FastAPI>>
        +páginas e formulários
    }

    class Assistente {
        <<orquestrador>>
        +classificar_pergunta()
        +responder()
    }

    class Calculos {
        <<determinístico>>
        +calcular_totais()
        +calcular_total_por_categoria()
        +montar_resumo_completo()
    }

    class Crud {
        <<módulo>>
        +validar_lancamento()
        +criar_lancamento()
    }

    class Rag {
        <<módulo>>
        +indexar_base()
        +recuperar_trechos()
    }

    class Llm {
        <<módulo>>
        +gerar_resposta()
        +remover_raciocinio_interno()
    }

    class Logs {
        <<módulo>>
        +registrar_consulta()
        +listar_consultas()
    }

    class Banco {
        <<acesso a dados>>
        +abrir_conexao()
    }

    Main ..> Assistente
    Main ..> Calculos
    Main ..> Crud
    Main ..> Logs

    Assistente ..> Calculos
    Assistente ..> Rag
    Assistente ..> Llm
    Assistente ..> Logs

    Calculos ..> Banco
    Crud ..> Banco
    Logs ..> Banco
```

**Leitura do diagrama:** `Calculos` **não** depende de `Llm`, e `Llm` **não**
depende de `Calculos` nem de `Banco`. Essa ausência de seta é a representação
gráfica da regra central do TCC: a geração textual não tem acesso aos dados
brutos e não participa do cálculo. (O módulo `Configuracoes`, consumido por
`Assistente`, `Rag` e `Llm`, e o módulo de formatação usado pelos templates
foram omitidos por não afetarem essa leitura.)

---

## 5. Arquitetura

### 5.1 Arquitetura resumida (camadas)

```mermaid
flowchart LR
    U["Usuário<br/>(navegador)"] <-->|HTTP| API["Aplicação Web<br/>FastAPI + Jinja2"]

    API --> CALC["Cálculos<br/>financeiros"]
    API --> ASS["Assistente<br/>financeiro"]

    CALC --> DB[("SQLite<br/>lançamentos e logs")]
    ASS --> CALC
    ASS --> RAG["Recuperação RAG<br/>semântica + BM25"]
    RAG --> VDB[("ChromaDB<br/>base de conhecimento")]
    ASS --> LLM["LLM local<br/>Ollama · llama3.2"]
    ASS -->|registra consulta| DB
```

Se a página for estreita, troque `flowchart LR` por `flowchart TB`.

### 5.2 Arquitetura técnica detalhada

```mermaid
flowchart TB
    %% ===== Camada de apresentação =====
    subgraph CLIENTE["Camada de apresentação (navegador / celular - PWA)"]
        U["Usuário"]
        UI["Templates Jinja2<br/>index · lancamentos · formulario<br/>assistente · logs · log_detalhe"]
        PWA["manifest.webmanifest · sw.js<br/>offline.html"]
    end

    %% ===== Aplicação =====
    subgraph SERVIDOR["Servidor local - FastAPI 0.115 + Uvicorn (Python 3.11)"]
        MAIN["main.py<br/>Rotas: / · /lancamentos (CRUD)<br/>/assistente · /logs · /logs/{id}"]

        subgraph DOMINIO["Módulos de domínio"]
            CRUD["crud.py<br/>Inclusão, edição e exclusão<br/>de lançamentos"]
            CALC["calculos.py<br/>Saldo, categorias, variação,<br/>recorrência, comprometimento"]
            FMT["formatos.py<br/>Moeda, datas, meses"]
        end

        subgraph ASSIST["assistente.py - fluxo único do assistente"]
            CLS["1. classificar_pergunta"]
            PER["2. interpretar_periodo /<br/>resolver_periodo"]
            EXE["3. executar_calculo"]
            CONC["4. montar_conclusao<br/>(frase determinística)"]
            PROMPT["5. montar_prompt_usuario"]
            VER["6. verificar_complemento"]
            CLS --> PER --> EXE --> CONC --> PROMPT --> VER
        end

        RAG["rag.py<br/>Busca híbrida: semântica + BM25<br/>(k1=1,5 · b=0,75) fundidas por RRF (k=60)<br/>top-k = 5"]
        LLM["llm.py<br/>Cliente Ollama · temperatura 0,2<br/>timeout 120 s · fallback mock"]
        LOGS["logs.py<br/>registrar_consulta"]
        CFG["configuracoes.py + .env<br/>prompts/assistente.txt"]
    end

    %% ===== Recursos locais =====
    subgraph LOCAL["Recursos locais (sem serviços pagos ou APIs externas)"]
        subgraph SQLITE["SQLite - banco.py"]
            T1[("perfis · lancamentos")]
            T2[("consultas · chunks_recuperados<br/>avaliacoes")]
        end
        subgraph VET["ChromaDB 0.6.3"]
            COL[("Coleção educacao_financeira_idx2<br/>métrica cosseno")]
        end
        EMB["sentence-transformers<br/>intfloat/multilingual-e5-base<br/>768 dim · prefixos query:/passage:"]
        KB["Base de conhecimento<br/>documentos .md de educação financeira"]
        OLL["Ollama<br/>llama3.2 (3,2B, Q4_K_M)"]
    end

    IDX["scripts/indexar_conhecimento.py<br/>chunks de 266 palavras, sobreposição de 53"]

    %% ===== Fluxos =====
    U --> UI
    UI <-->|"HTTP GET/POST"| MAIN
    PWA -.-> UI

    MAIN --> CRUD --> T1
    MAIN --> CALC --> T1
    MAIN --> ASSIST
    MAIN -->|"histórico e detalhe"| T2
    CALC --- FMT

    EXE --> CALC
    PROMPT -->|"pergunta"| RAG
    RAG --> EMB
    RAG <--> COL
    RAG -->|"trechos recuperados"| PROMPT
    PROMPT -->|"prompt de sistema + usuário"| LLM
    LLM <-->|"HTTP :11434"| OLL
    LLM -->|"complemento educativo"| VER
    VER --> LOGS --> T2
    CFG -.-> ASSIST
    CFG -.-> RAG
    CFG -.-> LLM

    KB --> IDX --> EMB
    IDX --> COL
```

---

## 6. Modelo de dados

A descrição coluna a coluna, as restrições e a normalização estão em
[`modelagem_banco.md`](modelagem_banco.md).

### 6.1 MER conceitual (notação Chen)

Retângulos são entidades, losangos são relacionamentos e os números indicam a
cardinalidade máxima em cada lado.

```mermaid
%%{init: {"flowchart": {"curve": "linear"}} }%%
flowchart LR
    CAT[CATEGORIA]
    PER[PERFIL]
    LAN[LANCAMENTO]
    CON[CONSULTA]
    CHK[CHUNK_RECUPERADO]

    CLS{CLASSIFICA}
    POS{POSSUI}
    CTX{CONTEXTUALIZA}
    REC{RECUPEROU}

    CAT ---|1| CLS ---|N| LAN
    PER ---|1| POS ---|N| LAN
    PER ---|1| CTX ---|N| CON
    CON ---|1| REC ---|N| CHK

    classDef entidade fill:#ffffff,stroke:#2b2b45,stroke-width:1.5px,color:#000000
    classDef relacao fill:#ffffff,stroke:#2b2b45,stroke-width:1px,color:#000000,font-size:12px
    class CAT,PER,LAN,CON,CHK entidade
    class CLS,POS,CTX,REC relacao
    linkStyle default stroke:#2b2b45,stroke-width:1.2px
```

### 6.2 MER com atributos — recorte do núcleo financeiro

O mesmo diagrama com os atributos das três entidades que sustentam os cálculos.
O identificador de cada entidade aparece marcado como `id (PK)`.

```mermaid
flowchart TB
    P_ID(["id (PK)"]) --- PERFIL[PERFIL]
    P_NOME(["nome"]) --- PERFIL
    P_DESC(["descricao"]) --- PERFIL

    C_ID(["id (PK)"]) --- CATEGORIA[CATEGORIA]
    C_NOME(["nome"]) --- CATEGORIA
    C_TIPO(["tipo"]) --- CATEGORIA

    PERFIL --- R1{POSSUI} --- LANCAMENTO[LANCAMENTO]
    CATEGORIA --- R2{CLASSIFICA} --- LANCAMENTO

    L_ID(["id (PK)"]) --- LANCAMENTO
    L_TIPO(["tipo"]) --- LANCAMENTO
    L_DESC(["descricao"]) --- LANCAMENTO
    L_VALOR(["valor"]) --- LANCAMENTO
    L_DATA(["data"]) --- LANCAMENTO
```

### 6.3 Diagrama lógico

Tipos em notação relacional genérica (independente de SGBD); a tradução para os
tipos reais do SQLite está na seção 3 de [`modelagem_banco.md`](modelagem_banco.md).
A tabela `avaliacoes` é histórica: permanece no banco, mas não é usada pela
interface atual nem integra o MER (seção 6.1).

```mermaid
erDiagram
    perfis ||--o{ lancamentos : "possui"
    categorias ||--o{ lancamentos : "classifica"
    perfis ||--o{ consultas : "contextualiza"
    consultas ||--o{ chunks_recuperados : "recuperou"
    consultas ||--o| avaliacoes : "avaliada_por"

    perfis {
        INTEGER id PK
        VARCHAR nome "NOT NULL"
        VARCHAR descricao "NOT NULL"
    }
    categorias {
        INTEGER id PK
        VARCHAR nome UK "NOT NULL"
        VARCHAR tipo "receita ou despesa"
    }
    lancamentos {
        INTEGER id PK
        INTEGER perfil_id FK "NOT NULL"
        INTEGER categoria_id FK "NOT NULL"
        VARCHAR tipo "receita ou despesa"
        VARCHAR descricao "NOT NULL"
        DECIMAL valor "NOT NULL, maior que zero"
        DATE data "AAAA-MM-DD"
    }
    consultas {
        INTEGER id PK
        TIMESTAMP data_hora "NOT NULL"
        INTEGER perfil_id FK "NOT NULL"
        VARCHAR pergunta "NOT NULL"
        VARCHAR tipo_consulta "NOT NULL"
        VARCHAR calculo_executado "NULL"
        JSON resultado_deterministico "NULL"
        VARCHAR versao_prompt "NOT NULL"
        VARCHAR llm_provedor "NULL"
        VARCHAR llm_modelo "NULL"
        DECIMAL llm_temperatura "NULL"
        INTEGER top_k "NULL"
        VARCHAR resposta "NULL"
        DECIMAL tempo_resposta "segundos"
        VARCHAR erro "NULL"
        VARCHAR periodo_considerado "NULL"
        VARCHAR origem_resposta "NULL"
        JSON config_recuperacao "NULL"
        JSON verificacao_resposta "NULL"
    }
    chunks_recuperados {
        INTEGER id PK
        INTEGER consulta_id FK "NOT NULL, CASCADE"
        INTEGER posicao "1 = mais similar"
        VARCHAR chunk_id "arquivo.md + numero"
        VARCHAR documento "NOT NULL"
        VARCHAR texto "NOT NULL"
        DECIMAL similaridade "0 a 1"
        INTEGER posicao_semantica "NULL"
        INTEGER posicao_lexical "NULL"
        DECIMAL pontuacao_bm25 "NULL"
        DECIMAL pontuacao_rrf "NULL"
    }
    avaliacoes {
        INTEGER id PK
        INTEGER consulta_id FK "NOT NULL, UNIQUE, CASCADE"
        INTEGER aderencia_dados "1 a 5"
        INTEGER consistencia "1 a 5"
        INTEGER clareza "1 a 5"
        INTEGER rastreabilidade "1 a 5"
        INTEGER utilidade_educativa "1 a 5"
        INTEGER ausencia_alucinacao "1 a 5"
        DECIMAL media "calculada"
        VARCHAR falha_grave "NULL"
        VARCHAR observacao "NULL"
    }
```
