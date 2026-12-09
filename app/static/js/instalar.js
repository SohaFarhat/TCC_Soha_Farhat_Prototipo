/* ==========================================================================
   instalar.js
   Duas tarefas ligadas ao funcionamento como aplicativo:

     1. registrar o service worker (sw.js), que guarda as telas no aparelho e
        permite abrir o sistema sem conexão;
     2. avisar na tela quando o aparelho fica sem internet.

   Este arquivo é carregado em todas as páginas, por base.html.
   ========================================================================== */

/* O service worker só é aceito pelo navegador em endereços seguros: HTTPS ou
   localhost. Num endereço http:// comum a linha abaixo simplesmente não faz
   nada, e a aplicação continua funcionando normalmente pela rede. */
/* O registro espera o evento "load" (página inteira carregada) para não
   disputar a rede com o carregamento da própria tela. O endereço é /sw.js,
   na raiz, para o service worker controlar todas as páginas do site. */
if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
        // Uma falha no registro só é anotada no console: o sistema continua
        // funcionando pela rede, apenas sem o uso sem conexão.
        navigator.serviceWorker.register("/sw.js").catch(function (erro) {
            console.log("Service worker não registrado:", erro.message);
        });
    });
}


/* Faixa de aviso de falta de conexão. */
function acompanharConexao() {
    var faixa = document.getElementById("faixa-offline");
    // Página sem a faixa: nada a acompanhar.
    if (!faixa) {
        return;
    }

    // navigator.onLine informa se o aparelho tem rede (não se o servidor
    // responde). A classe "visivel" mostra ou esconde a faixa pelo CSS.
    function atualizar() {
        if (navigator.onLine) {
            faixa.classList.remove("visivel");
        } else {
            faixa.classList.add("visivel");
        }
    }

    // O navegador dispara "online"/"offline" quando a rede volta ou cai; a
    // chamada direta acerta a faixa logo ao abrir a página.
    window.addEventListener("online", atualizar);
    window.addEventListener("offline", atualizar);
    atualizar();
}

/* Espera o HTML carregar, porque a faixa precisa existir na página. */
document.addEventListener("DOMContentLoaded", acompanharConexao);
