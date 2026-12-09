/* ==========================================================================
   app.js
   JavaScript do protótipo. São apenas cinco tarefas simples:

     1. desenhar o gráfico de barras (receitas e despesas por mês);
     2. desenhar o gráfico de rosca (despesas por categoria);
     3. pequenos auxílios da página do assistente;
     4. abrir as janelas de detalhe dos cartões do Início;
     5. trocar o mês sem recarregar a página e descer até a resposta.

   Os dados dos gráficos NÃO são calculados aqui. Eles chegam prontos do
   backend, dentro de blocos <script type="application/json">, porque quem
   calcula é o módulo determinístico (app/calculos.py).
   ========================================================================== */

/* O sistema tem modo claro e modo escuro. Os gráficos precisam saber qual
   está valendo para desenhar o texto e as linhas de grade com contraste
   suficiente — e precisam ser refeitos quando o botão do topo é apertado. */

/* Qual modo está valendo agora. A escolha do botão (marcada por tema.js no
   <html>) tem prioridade sobre a preferência do aparelho. */
function temaEscuroAtivo() {
    var escolhido = document.documentElement.getAttribute("data-tema");
    // Há escolha guardada (data-tema="claro" ou "escuro"): ela decide.
    if (escolhido) {
        return escolhido === "escuro";
    }
    // Sem escolha, consulta o modo do aparelho. O teste "window.matchMedia &&"
    // evita erro em navegadores que não oferecem esse recurso.
    return window.matchMedia &&
        window.matchMedia("(prefers-color-scheme: dark)").matches;
}

/* Paleta dos gráficos, alinhada às cores do estilo.css: tons de verde para
   tudo, e vermelho apenas nas despesas, que é a convenção de qualquer
   aplicativo financeiro. */
function montarCores() {
    var escuro = temaEscuroAtivo();
    // Cada cor tem duas versões (escuro ? ... : ...): no modo escuro usam-se
    // tons mais claros, para manter o contraste sobre o fundo escuro.
    return {
        receita: escuro ? "#34d399" : "#059669",
        despesa: escuro ? "#f87171" : "#b91c1c",
        /* As categorias usam uma escala do verde escuro ao verde claro, para
           que o gráfico de rosca continue legível sem sair da identidade. */
        categorias: [
            "#065f46", "#0f766e", "#047857", "#0d9488", "#059669",
            "#14b8a6", "#10b981", "#2dd4bf", "#34d399", "#6ee7b7"
        ],
        /* Cor da superfície: borda das fatias do gráfico de rosca. */
        superficie: escuro ? "#13201b" : "#ffffff",
        texto: escuro ? "#90a89d" : "#5b7268",
        grade: escuro ? "rgba(255,255,255,.08)" : "rgba(6,46,35,.08)"
    };
}

/* Preenchida a cada desenho, por desenharGraficos(). */
var CORES = montarCores();

/* Gráficos em uso. Ficam guardados para poderem ser destruídos e refeitos
   quando o modo de cor muda; sem isso o Chart.js manteria as cores antigas
   sobre o fundo novo. */
var graficos = [];


/* Ajustes visuais aplicados a todos os gráficos da aplicação. */
/* Chart.defaults muda os valores padrão de todo gráfico criado DEPOIS desta
   chamada; assim as opções comuns não se repetem em cada gráfico. Por isso
   ela roda antes de desenhar (ver desenharGraficos). */
function configurarPadraoDosGraficos() {
    // Cor do texto e da grade conforme o modo claro/escuro em vigor.
    Chart.defaults.color = CORES.texto;
    Chart.defaults.borderColor = CORES.grade;
    // Mesma família de fonte do estilo.css, para o gráfico não destoar da página.
    Chart.defaults.font.family = '"Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif';
    Chart.defaults.font.size = 12;
    // Legenda com marcadores pequenos e redondos em vez dos retângulos padrão.
    Chart.defaults.plugins.legend.labels.usePointStyle = true;
    Chart.defaults.plugins.legend.labels.boxWidth = 8;
    Chart.defaults.plugins.legend.labels.padding = 14;

    /* Balão de informação com o mesmo arredondamento dos cartões. */
    Chart.defaults.plugins.tooltip.backgroundColor = "rgba(9, 32, 25, .94)";
    Chart.defaults.plugins.tooltip.cornerRadius = 8;
    Chart.defaults.plugins.tooltip.padding = 10;
    // Sem o quadradinho de cor no balão: o texto já diz se é receita ou despesa.
    Chart.defaults.plugins.tooltip.displayColors = false;
}


/* Lê um bloco <script type="application/json"> pelo id e devolve o objeto.
   Devolve null quando o bloco não existe na página. */
function lerDadosJson(idDoElemento) {
    var elemento = document.getElementById(idDoElemento);
    if (!elemento) {
        return null;
    }
    // textContent devolve o JSON exatamente como o servidor escreveu (o
    // navegador não executa nem interpreta esse bloco); JSON.parse vira objeto.
    return JSON.parse(elemento.textContent);
}


/* Formata um número como Real brasileiro, para usar nas legendas do gráfico. */
/* toLocaleString com "pt-BR" e "BRL" produz "R$ 1.234,50", o mesmo formato do
   filtro "moeda" usado nos templates (RNF11). */
function formatarMoeda(valor) {
    return valor.toLocaleString("pt-BR", {
        style: "currency",
        currency: "BRL"
    });
}


/* --------------------------------------------------------------------------
   1) GRÁFICO DE BARRAS: receitas e despesas por mês
   -------------------------------------------------------------------------- */
function desenharGraficoMensal() {
    var dados = lerDadosJson("dados-grafico-mensal");
    var area = document.getElementById("grafico-mensal");

    // O mesmo app.js é carregado no Início e no Assistente; numa página sem o
    // <canvas> ou sem os dados, a função simplesmente não faz nada.
    if (!dados || !area) {
        return;
    }

    // O gráfico criado entra na lista "graficos" para poder ser destruído e
    // refeito quando o tema muda. Os dados vêm prontos do backend (meses,
    // receitas, despesas), na mesma ordem, um valor por mês.
    graficos.push(new Chart(area, {
        type: "bar",
        data: {
            labels: dados.meses,
            // Duas séries lado a lado em cada mês: receitas (verde) e despesas
            // (vermelho). borderRadius arredonda o topo; maxBarThickness evita
            // barras largas demais quando há poucos meses.
            datasets: [
                {
                    label: "Receitas",
                    data: dados.receitas,
                    backgroundColor: CORES.receita,
                    borderRadius: 6,
                    maxBarThickness: 34
                },
                {
                    label: "Despesas",
                    data: dados.despesas,
                    backgroundColor: CORES.despesa,
                    borderRadius: 6,
                    maxBarThickness: 34
                }
            ]
        },
        // responsive + maintainAspectRatio false: o gráfico acompanha a largura
        // e usa a altura fixa dada pelo CSS (.area-grafico, 240px).
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { position: "bottom" },
                // O balão mostra o valor em R$ no padrão brasileiro, em vez do
                // número cru que o Chart.js exibiria.
                tooltip: {
                    callbacks: {
                        label: function (contexto) {
                            return contexto.dataset.label + ": " + formatarMoeda(contexto.parsed.y);
                        }
                    }
                }
            },
            scales: {
                /* Sem linhas verticais: só a grade horizontal orienta a leitura. */
                x: {
                    grid: { display: false }
                },
                // Eixo dos valores começa no zero, para a altura das barras ser
                // proporcional ao valor; rótulos com "R$" e milhar com ponto.
                y: {
                    beginAtZero: true,
                    border: { display: false },
                    ticks: {
                        callback: function (valor) {
                            return "R$ " + valor.toLocaleString("pt-BR");
                        }
                    }
                }
            }
        }
    }));
}


/* --------------------------------------------------------------------------
   2) GRÁFICO DE ROSCA: despesas por categoria
   -------------------------------------------------------------------------- */
function desenharGraficoCategorias() {
    var dados = lerDadosJson("dados-grafico-categorias");
    var area = document.getElementById("grafico-categorias");

    // Mesma proteção do gráfico mensal: sem canvas ou sem dados, não desenha.
    if (!dados || !area) {
        return;
    }

    // Uma fatia por categoria do mês escolhido no Início; nomes e valores
    // chegam em duas listas paralelas, já calculadas pelo backend.
    graficos.push(new Chart(area, {
        type: "doughnut",
        data: {
            labels: dados.categorias,
            // A borda com a cor da superfície do cartão separa visualmente as
            // fatias; hoverOffset destaca a fatia sob o dedo ou o mouse.
            datasets: [{
                data: dados.valores,
                backgroundColor: CORES.categorias,
                borderColor: CORES.superficie,
                borderWidth: 3,
                hoverOffset: 8
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            /* Anel um pouco mais fino, no lugar da rosca padrão. */
            cutout: "62%",
            plugins: {
                legend: { position: "bottom" },
                // Na rosca, contexto.parsed já é o número da fatia; o balão
                // mostra "Categoria: R$ ...".
                tooltip: {
                    callbacks: {
                        label: function (contexto) {
                            return contexto.label + ": " + formatarMoeda(contexto.parsed);
                        }
                    }
                }
            }
        }
    }));
}


/* --------------------------------------------------------------------------
   3) PÁGINA DO ASSISTENTE
   - clicar em um exemplo preenche o campo da pergunta;
   - ao enviar, mostra o indicador de processamento e desativa o botão,
     evitando envio duplicado enquanto o LLM responde.
   -------------------------------------------------------------------------- */
function prepararPaginaDoAssistente() {
    var formulario = document.getElementById("formulario-pergunta");
    var campoPergunta = document.getElementById("pergunta");

    // Fora da página do assistente esses elementos não existem: nada a fazer.
    if (!formulario || !campoPergunta) {
        return;
    }

    // Cada botão de exemplo copia o próprio texto para o campo e põe o cursor
    // nele. "this" é o botão clicado, o que evita depender da variável i do
    // laço (com var, todos os listeners veriam o último valor de i).
    var exemplos = document.querySelectorAll(".exemplos-perguntas button");
    for (var i = 0; i < exemplos.length; i++) {
        exemplos[i].addEventListener("click", function () {
            campoPergunta.value = this.textContent.trim();
            campoPergunta.focus();
        });
    }

    // Não há preventDefault: o formulário segue o envio normal (POST ao
    // servidor). O listener só muda a tela enquanto a resposta não chega.
    formulario.addEventListener("submit", function () {
        var indicador = document.getElementById("indicador-carregando");
        var botao = document.getElementById("botao-perguntar");

        // Mostra o aviso "Consultando o assistente..." (classe controlada pelo CSS).
        if (indicador) {
            indicador.classList.add("visivel");
        }
        // Desativa o botão para impedir um segundo envio da mesma pergunta.
        if (botao) {
            botao.disabled = true;
            botao.textContent = "Consultando...";
        }
    });
}


/* --------------------------------------------------------------------------
   DESENHO DOS GRÁFICOS
   Refaz os dois gráficos com as cores do modo que está valendo. É chamada no
   carregamento e de novo sempre que o botão de modo claro/escuro é apertado.
   -------------------------------------------------------------------------- */
function desenharGraficos() {
    /* A página do assistente não carrega o Chart.js. */
    if (typeof Chart === "undefined") {
        return;
    }

    // Recalcula a paleta para o modo atual e a aplica aos padrões do Chart.js
    // antes de criar os gráficos.
    CORES = montarCores();
    configurarPadraoDosGraficos();

    /* Destruir antes de redesenhar: dois gráficos no mesmo <canvas> se
       sobrepõem e o antigo continuaria respondendo ao mouse. */
    while (graficos.length) {
        graficos.pop().destroy();
    }

    desenharGraficoMensal();
    desenharGraficoCategorias();
}


/* Aviso disparado por tema.js quando o modo de cor muda. */
document.addEventListener("temamudou", desenharGraficos);


/* Cartões do Início: cada cartão abre uma janela (<dialog>) que mostra os
   valores somados e as contas feitas para chegar ao número do cartão.
   O próprio <dialog> cuida do fundo escurecido, do foco e da tecla Esc. */
function prepararDetalhesDosCartoes() {
    // O atributo data-abre de cada cartão guarda o id da janela que ele abre.
    var cartoes = document.querySelectorAll("[data-abre]");

    for (var i = 0; i < cartoes.length; i++) {
        // Função executada na hora, recebendo o cartão: cria um escopo próprio
        // para cada cartão. Com var, sem isso, todos os listeners enxergariam
        // as variáveis da última volta do laço.
        (function (cartao) {
            var janela = document.getElementById(cartao.getAttribute("data-abre"));
            // Sem a janela correspondente, ou em navegador sem suporte a
            // <dialog>.showModal, o cartão fica sem ação em vez de gerar erro.
            if (!janela || typeof janela.showModal !== "function") {
                return;
            }

            // showModal abre a janela como modal: o navegador escurece o fundo
            // (::backdrop), prende o foco dentro dela e fecha com Esc.
            function abrir() {
                janela.showModal();
            }

            // O cartão é um <article role="button" tabindex="0">, não um
            // <button>; por isso Enter e Espaço são tratados à mão, para ele
            // funcionar pelo teclado como um botão. preventDefault impede que
            // o Espaço role a tela.
            cartao.addEventListener("click", abrir);
            cartao.addEventListener("keydown", function (evento) {
                if (evento.key === "Enter" || evento.key === " ") {
                    evento.preventDefault();
                    abrir();
                }
            });

            // Fecha pelo botão "×" ou ao tocar no fundo escurecido, fora da janela.
            janela.addEventListener("click", function (evento) {
                if (evento.target.hasAttribute("data-fechar")) {
                    janela.close();
                    return;
                }
                // Um clique no fundo chega com target = o próprio <dialog>, mas
                // um clique no padding da janela também (o padding pertence ao
                // dialog). Por isso a posição do clique é comparada com o
                // retângulo da janela: só fecha se o clique foi fora dele.
                if (evento.target === janela) {
                    var caixa = janela.getBoundingClientRect();
                    var fora = evento.clientX < caixa.left || evento.clientX > caixa.right ||
                               evento.clientY < caixa.top || evento.clientY > caixa.bottom;
                    if (fora) {
                        janela.close();
                    }
                }
            });

            // Devolve o foco ao cartão quando a janela fecha.
            janela.addEventListener("close", function () {
                cartao.focus();
            });
        })(cartoes[i]);
    }
}


/* --------------------------------------------------------------------------
   POSIÇÃO DA ROLAGEM
   Consultar o assistente recarrega a página, que recomeçaria do topo. A
   posição é guardada antes do envio e devolvida depois. O Início só usa isto
   quando a troca do mês sem recarregar falha (ver prepararTrocaDeMes).
   Quem rola é o elemento #tela, e não a janela do navegador.
   -------------------------------------------------------------------------- */
var CHAVE_DA_ROLAGEM = "posicao-da-rolagem";
var DURACAO_DA_DESCIDA = 1400;   // em milissegundos; maior = mais lento

/* sessionStorage vale só para esta aba. O try/catch evita erro quando o
   navegador bloqueia o armazenamento: a página só deixa de lembrar a posição. */
function guardarRolagem() {
    try {
        sessionStorage.setItem(CHAVE_DA_ROLAGEM, JSON.stringify({
            pagina: location.pathname,
            posicao: document.getElementById("tela").scrollTop
        }));
    } catch (erro) { /* segue sem guardar */ }
}

/* Devolve a tela à posição guardada, sem animação. A posição é apagada ao ser
   lida e só vale para a mesma página, para não afetar outras visitas. */
function restaurarRolagem(tela) {
    var guardada = null;
    try {
        guardada = JSON.parse(sessionStorage.getItem(CHAVE_DA_ROLAGEM));
        sessionStorage.removeItem(CHAVE_DA_ROLAGEM);
    } catch (erro) { /* segue sem restaurar */ }

    if (guardada && guardada.pagina === location.pathname) {
        // O CSS deixa a rolagem suave; "auto" a torna imediata só neste ajuste.
        tela.style.scrollBehavior = "auto";
        tela.scrollTop = guardada.posicao;
        tela.style.scrollBehavior = "";
    }
}

/* Desce aos poucos até o elemento. A animação é feita aqui, e não pelo
   navegador, porque a rolagem suave dele não permite escolher a duração. */
function rolarDevagarAte(tela, elemento) {
    var inicio = tela.scrollTop;
    // Distância do elemento ao topo da área visível, com 16 px de folga.
    var distancia = elemento.getBoundingClientRect().top -
                    tela.getBoundingClientRect().top - 16;
    var comeco = null;
    var cancelada = false;

    // Quem desativou animações no sistema vai direto à resposta.
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        tela.scrollTop = inicio + distancia;
        return;
    }

    // Se o usuário rolar, tocar ou usar o teclado, a animação para.
    ["wheel", "touchstart", "mousedown", "keydown"].forEach(function (nome) {
        window.addEventListener(nome, function () {
            cancelada = true;
        }, { once: true, passive: true });
    });

    tela.style.scrollBehavior = "auto";
    function passo(agora) {
        if (comeco === null) {
            comeco = agora;
        }
        // t vai de 0 a 1; a curva começa e termina devagar.
        var t = Math.min(1, (agora - comeco) / DURACAO_DA_DESCIDA);
        var curva = (1 - Math.cos(Math.PI * t)) / 2;
        if (!cancelada) {
            tela.scrollTop = inicio + distancia * curva;
        }
        if (t < 1 && !cancelada) {
            requestAnimationFrame(passo);
        } else {
            tela.style.scrollBehavior = "";
        }
    }
    requestAnimationFrame(passo);
}

/* Liga as funções acima ao formulário e à resposta do assistente. */
function prepararRolagem() {
    var tela = document.getElementById("tela");
    var formulario = document.getElementById("formulario-pergunta");
    var resposta = document.getElementById("titulo-resposta");

    if (!tela) {
        return;
    }
    restaurarRolagem(tela);

    if (formulario) {
        formulario.addEventListener("submit", guardarRolagem);
    }
    // O título da resposta só existe depois de uma consulta.
    if (resposta) {
        rolarDevagarAte(tela, resposta);
    }
}


/* --------------------------------------------------------------------------
   TROCA DO MÊS NO INÍCIO
   Busca a página do mês escolhido em segundo plano e copia dela só o que
   depende do mês. Sem recarregar, a tela não pisca nem sai do lugar. Os
   valores continuam calculados pelo servidor, na mesma rota "/".
   -------------------------------------------------------------------------- */
function prepararTrocaDeMes() {
    var seletor = document.querySelector(".seletor-mes");
    var ultimoPedido = 0;

    if (!seletor) {
        return;
    }

    seletor.addEventListener("change", function () {
        // Numera os pedidos: se o mês for trocado de novo antes da resposta,
        // a resposta antiga é ignorada.
        var pedido = ++ultimoPedido;
        // Mesmo endereço que o formulário geraria: perfil (oculto) e mês.
        var endereco = "/?" + new URLSearchParams(new FormData(seletor.form));

        fetch(endereco).then(function (resposta) {
            if (!resposta.ok) {
                throw new Error("Resposta " + resposta.status);
            }
            return resposta.text();
        }).then(function (html) {
            if (pedido !== ultimoPedido) {
                return;
            }
            // Transforma o texto em documento, sem exibir nem executar nada.
            var pagina = new DOMParser().parseFromString(html, "text/html");
            // Tabela, título do gráfico e dados do gráfico: só isto muda.
            ["corpo-gastos-por-categoria", "titulo-grafico-categorias",
             "dados-grafico-categorias"].forEach(function (id) {
                document.getElementById(id).innerHTML = pagina.getElementById(id).innerHTML;
            });
            atualizarGraficoCategorias();
            // Põe o mês no endereço, para F5 manter a escolha.
            history.replaceState(null, "", endereco);
        }).catch(function () {
            // Falhou: volta ao envio normal, que recarrega a página e
            // devolve a tela à posição guardada.
            if (pedido === ultimoPedido) {
                guardarRolagem();
                seletor.form.submit();
            }
        });
    });
}

/* Troca os dados do gráfico que já existe, em vez de criar outro: as fatias
   mudam de tamanho e o gráfico mensal não é redesenhado. */
function atualizarGraficoCategorias() {
    var dados = lerDadosJson("dados-grafico-categorias");
    var grafico = typeof Chart === "undefined" ? null : Chart.getChart("grafico-categorias");
    if (!dados || !grafico) {
        return;
    }
    grafico.data.labels = dados.categorias;
    grafico.data.datasets[0].data = dados.valores;
    grafico.update();
}


/* Ponto de entrada: roda depois que o HTML da página foi carregado. */
/* As cinco funções conferem se os seus elementos existem, por isso podem ser
   chamadas em qualquer página que carregue este arquivo. */
document.addEventListener("DOMContentLoaded", function () {
    desenharGraficos();
    prepararPaginaDoAssistente();
    prepararDetalhesDosCartoes();
    prepararRolagem();
    prepararTrocaDeMes();
});
