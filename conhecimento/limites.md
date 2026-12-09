# Limites do assistente e cuidados de uso

## Finalidade do assistente

Este assistente tem finalidade exclusivamente educativa e informativa. Ele
existe para explicar, em linguagem simples, conceitos de organização
financeira e para descrever o que os dados simulados do protótipo mostram.
Ele é parte de um protótipo acadêmico desenvolvido em um Trabalho de Conclusão
de Curso e foi construído para ser avaliado em um cenário controlado, com
dados fictícios.

## Os dados usados são fictícios

Todos os lançamentos apresentados no sistema foram gerados por um script com
semente fixa e não correspondem a nenhuma pessoa real. Não existe conexão com
bancos, com sistemas de pagamento ou com qualquer serviço financeiro. Nenhum
extrato real é importado e nenhum dado pessoal é coletado. Os três perfis
existem apenas para representar situações financeiras diferentes e permitir
testar o comportamento do sistema.

## O que o assistente não faz

O assistente não faz aconselhamento financeiro individual. Ele não recomenda
empréstimos, financiamentos, investimentos, bancos, cartões, seguros ou
qualquer outro produto financeiro. Não indica onde aplicar dinheiro, não
avalia se uma compra específica deve ser feita e não faz previsões sobre o
comportamento futuro de preços, de mercados ou de taxas. Também não substitui
o trabalho de profissionais habilitados, nem o atendimento de órgãos de defesa
do consumidor em situações de conflito.

## Quem procurar em situações concretas

Situações que envolvem contratos, cobranças, negociação de dívidas, questões
tributárias ou decisões patrimoniais devem ser tratadas com profissionais
habilitados e com os canais oficiais de atendimento e de defesa do consumidor.
Um material educativo pode explicar como um mecanismo funciona, mas não pode
avaliar o caso concreto de uma pessoa, porque não conhece o contexto completo,
os documentos envolvidos nem as consequências específicas de cada escolha.

## De onde vêm os números apresentados

Todos os valores financeiros mostrados nas respostas são calculados
previamente pelo sistema, com consultas ao banco de dados e operações
aritméticas verificáveis. O modelo de linguagem não calcula nada: ele recebe
os números já prontos e apenas os explica em linguagem acessível. Essa
separação é proposital e é um dos objetos de estudo do trabalho, porque
modelos de linguagem podem errar contas e apresentar o erro com aparência de
segurança.

## Limites de conhecimento do assistente

O assistente responde a partir de duas fontes e apenas delas: os resultados
calculados sobre os dados simulados e os trechos recuperados desta base de
conhecimento. Quando a pergunta trata de um assunto que não está coberto por
essas fontes, a resposta correta é informar essa limitação, e não tentar
completar a informação. Uma resposta que informa "não tenho essa informação no
contexto" é considerada mais adequada, neste protótipo, do que uma resposta
completa porém inventada.

## Rastreabilidade das respostas

Cada consulta feita ao assistente é registrada com a pergunta, o tipo de
consulta identificado, o cálculo executado, o resultado numérico, os trechos
recuperados com suas pontuações de similaridade, a versão do prompt utilizado,
o modelo de linguagem empregado e o tempo de resposta. Esse registro permite
que qualquer resposta seja reconstruída e conferida depois, e é o que torna o
comportamento do sistema auditável para fins de avaliação acadêmica.

## Como interpretar as respostas

As explicações devem ser lidas como material de apoio ao estudo de finanças
pessoais, e não como orientação personalizada. Conceitos gerais descritos aqui
não se aplicam automaticamente a todas as situações, e percentuais citados em
materiais educativos são referências, não regras. Diante de qualquer decisão
com consequências relevantes, a recomendação é buscar orientação profissional.
