/* ==========================================================================
   tema.js
   Botão de modo claro / modo escuro.

   São três situações possíveis:

     - o usuário nunca escolheu: o sistema segue o modo do aparelho, pela
       regra @media do estilo.css, e acompanha se o aparelho mudar;
     - o usuário escolheu claro:  <html data-tema="claro">
     - o usuário escolheu escuro: <html data-tema="escuro">

   A escolha fica guardada em localStorage e vale para as próximas visitas.

   ATENÇÃO: este arquivo é carregado no <head>, ANTES da página aparecer.
   É o que evita a piscada branca de quem escolheu o modo escuro — se ele
   rodasse no fim do <body>, a tela apareceria clara por um instante antes de
   escurecer.
   ========================================================================== */

/* Todo o código fica dentro de uma função executada na hora: as variáveis
   não vazam para o escopo global. "use strict" ativa as verificações mais
   rígidas do JavaScript (por exemplo, erro ao usar variável não declarada). */
(function () {
    "use strict";

    // Nome da chave no localStorage e atalho para o elemento <html>, onde o
    // atributo data-tema é marcado (o CSS lê o tema a partir dele).
    var CHAVE = "tema";
    var raiz = document.documentElement;

    /* Lê a escolha guardada. Devolve null quando nunca houve escolha.
       O try/catch existe porque o navegador pode bloquear o armazenamento
       (janela anônima, por exemplo), e nesse caso o botão deve continuar
       funcionando, só sem lembrar da escolha na próxima visita. */
    function escolhaGuardada() {
        try {
            var valor = localStorage.getItem(CHAVE);
            // Só aceita os dois valores conhecidos; qualquer outro conta como
            // "sem escolha".
            return valor === "claro" || valor === "escuro" ? valor : null;
        } catch (erro) {
            return null;
        }
    }

    /* Grava a escolha do usuário, com a mesma proteção de escolhaGuardada. */
    function guardarEscolha(tema) {
        try {
            localStorage.setItem(CHAVE, tema);
        } catch (erro) {
            /* Sem armazenamento a escolha vale só para esta visita. */
        }
    }

    /* O aparelho está no modo escuro? */
    function aparelhoNoEscuro() {
        return window.matchMedia &&
            window.matchMedia("(prefers-color-scheme: dark)").matches;
    }

    /* Modo que está valendo agora, tenha sido escolhido ou não. */
    function temaAtual() {
        return escolhaGuardada() || (aparelhoNoEscuro() ? "escuro" : "claro");
    }

    /* Aplica o tema e avisa o resto da página.

       A cor da barra do navegador (theme-color) também muda: sem isso, no
       celular, a faixa de cima continuaria com a cor do outro modo. */
    function aplicar(tema) {
        raiz.setAttribute("data-tema", tema);

        var marcador = document.querySelector('meta[name="theme-color"]');
        if (marcador) {
            marcador.setAttribute("content", tema === "escuro" ? "#065f46" : "#059669");
        }

        // O título e o aria-label do botão descrevem a AÇÃO do próximo toque
        // (o modo para o qual ele leva), que é o que o leitor de tela anuncia.
        var botao = document.getElementById("botao-tema");
        if (botao) {
            var proximo = tema === "escuro" ? "claro" : "escuro";
            var texto = "Mudar para o modo " + proximo;
            botao.setAttribute("title", texto);
            botao.setAttribute("aria-label", texto);
        }

        // Os gráficos precisam ser redesenhados com as cores do novo modo.
        document.dispatchEvent(new CustomEvent("temamudou", { detail: tema }));
    }

    /* 1) Antes de a página aparecer: aplica a escolha anterior, se houver.
          Quando não houve escolha, nada é marcado no <html> e quem decide é
          a regra @media do estilo.css. */
    var guardado = escolhaGuardada();
    if (guardado) {
        raiz.setAttribute("data-tema", guardado);
    }

    // Libera a exibição do botão: sem JavaScript ele continua escondido.
    raiz.classList.add("tema-pronto");

    /* 2) Depois que a página carrega: liga o botão. */
    document.addEventListener("DOMContentLoaded", function () {
        var botao = document.getElementById("botao-tema");
        // Páginas sem o botão (como offline.html) ficam só com o passo 1.
        if (!botao) {
            return;
        }

        // Acerta o rótulo do botão e a cor da barra conforme o modo atual.
        aplicar(temaAtual());

        // Cada toque inverte o modo em vigor, guarda a escolha e a aplica.
        botao.addEventListener("click", function () {
            var novo = temaAtual() === "escuro" ? "claro" : "escuro";
            guardarEscolha(novo);
            aplicar(novo);
        });
    });
}());
