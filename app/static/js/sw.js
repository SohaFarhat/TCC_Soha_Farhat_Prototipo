/* ==========================================================================
   sw.js  —  service worker
   É o que transforma o site em aplicativo instalável e permite abri-lo sem
   conexão.

   Estratégia, em duas partes:

     ARQUIVOS FIXOS (css, js, ícones)  — "cache primeiro": vêm do aparelho,
       instantaneamente, e são atualizados em segundo plano.

     PÁGINAS (/, /lancamentos, ...)    — "rede primeiro": enquanto houver
       conexão o usuário vê sempre o dado atual do banco; sem conexão, o
       navegador mostra a última versão visitada daquela tela.

   LIMITE IMPORTANTE: cadastrar, editar, excluir e perguntar ao assistente
   exigem o servidor Python (SQLite, ChromaDB e o modelo de linguagem). Sem
   conexão o aplicativo abre e mostra o que já foi visto, mas não grava nada
   e não gera respostas novas. Isso está avisado na faixa da tela.

   Ao alterar o CSS ou o JavaScript das páginas não é preciso mexer aqui: o
   endereço deles já leva a marca de versão (?v=...). Troque o número da
   VERSAO quando mudar a lista ARQUIVOS_FIXOS, a estratégia deste arquivo ou
   quando a tela offline.html (que não tem marca de versão) precisar do CSS
   novo: é o que faz o navegador descartar o conteúdo guardado e buscar o novo.
   ========================================================================== */

/* Os nomes dos dois caches levam a VERSAO: ao trocá-la, os nomes mudam e a
   etapa de ativação apaga os caches com os nomes antigos. */
var VERSAO = "carteira-v8";
var CACHE_FIXO = "fixos-" + VERSAO;
var CACHE_PAGINAS = "paginas-" + VERSAO;
var PAGINA_SEM_CONEXAO = "/static/offline.html";

/* Arquivos guardados já na instalação: com eles a interface abre mesmo que a
   primeira tentativa de uso sem conexão aconteça logo depois.

   O CSS e o JavaScript que as páginas pedem com marca de versão no endereço
   (?v=..., gerada pelo servidor a partir da data do arquivo) NÃO entram nesta
   lista: ficam guardados quando a página os usa. O estilo.css listado abaixo
   é o endereço SEM marca, usado por offline.html, que não passa pelo Jinja2.
   O mesmo vale para o tema.js sem marca: offline.html o carrega para aplicar
   o modo claro/escuro escolhido também na tela sem conexão. */
var ARQUIVOS_FIXOS = [
    "/static/css/estilo.css",
    "/static/js/tema.js",
    "/static/icones/icone-192.png",
    "/static/icones/icone-512.png",
    "/static/icones/icone-apple-180.png",
    "/manifest.webmanifest",
    PAGINA_SEM_CONEXAO
];


/* INSTALACAO: guarda os arquivos fixos. */
/* waitUntil segura a instalação até a promessa terminar: se algum arquivo
   falhar, a instalação falha e a versão anterior do service worker continua. */
self.addEventListener("install", function (evento) {
    evento.waitUntil(
        caches.open(CACHE_FIXO).then(function (cache) {
            // 'reload' obriga a buscar cada arquivo no SERVIDOR.
            //
            // Sem isso, esta busca passaria pelo cache comum do navegador e
            // poderia guardar aqui uma versao ANTIGA do arquivo - que ficaria
            // presa no aparelho, servida a cada abertura. Foi exatamente esse
            // o defeito que fez o aplicativo aparecer no celular com o estilo
            // antigo depois de o CSS ter sido reescrito.
            return cache.addAll(ARQUIVOS_FIXOS.map(function (endereco) {
                return new Request(endereco, { cache: "reload" });
            }));
        }).then(function () {
            // Assume o controle sem esperar o fechamento das abas antigas.
            return self.skipWaiting();
        })
    );
});


/* ATIVACAO: descarta o conteudo guardado por versoes anteriores. */
/* Apaga todo cache cujo nome não seja um dos dois da VERSAO atual e, com
   clients.claim, passa a controlar as abas já abertas sem precisar recarregar. */
self.addEventListener("activate", function (evento) {
    evento.waitUntil(
        caches.keys().then(function (nomes) {
            return Promise.all(nomes.map(function (nome) {
                if (nome !== CACHE_FIXO && nome !== CACHE_PAGINAS) {
                    return caches.delete(nome);
                }
            }));
        }).then(function () {
            return self.clients.claim();
        })
    );
});


/* Guarda uma copia da resposta, sem interromper a navegacao se falhar. */
/* clone() é necessário porque o corpo de uma resposta só pode ser lido uma
   vez: a cópia vai para o cache e a original segue para a página. A gravação
   não é aguardada, então a página não espera o cache para aparecer. */
function guardarCopia(nomeDoCache, requisicao, resposta) {
    var copia = resposta.clone();
    caches.open(nomeDoCache).then(function (cache) {
        cache.put(requisicao, copia);
    });
    return resposta;
}


/* Paginas: tenta a rede; se falhar, usa a ultima versao vista. */
/* fetch só cai no catch quando não há conexão com o servidor; com conexão, a
   resposta (inclusive de erro) segue pelo then e é guardada como a última
   versão vista daquele endereço. */
function responderPagina(requisicao) {
    return fetch(requisicao)
        .then(function (resposta) {
            return guardarCopia(CACHE_PAGINAS, requisicao, resposta);
        })
        .catch(function () {
            // Primeiro procura a mesma tela com os mesmos parametros; depois
            // a mesma tela com qualquer perfil ou filtro (ignoreSearch).
            return caches.match(requisicao).then(function (guardada) {
                if (guardada) {
                    return guardada;
                }
                return caches.match(requisicao, { ignoreSearch: true });
            }).then(function (guardada) {
                // Tela nunca visitada: mostra a página de aviso "sem conexão".
                return guardada || caches.match(PAGINA_SEM_CONEXAO);
            });
        });
}


/* Arquivos fixos: entrega o que esta no aparelho e atualiza por tras. */
/* Se já há cópia guardada, ela é devolvida na hora e a busca na rede só
   atualiza o cache para a próxima vez; se não há, espera a rede. Sem rede, a
   busca devolve a cópia guardada (quando existir). */
function responderArquivoFixo(requisicao) {
    return caches.match(requisicao).then(function (guardada) {
        var busca = fetch(requisicao).then(function (resposta) {
            return guardarCopia(CACHE_FIXO, requisicao, resposta);
        }).catch(function () {
            return guardada;
        });
        return guardada || busca;
    });
}


/* Toda requisição feita pelas páginas controladas passa por aqui; o código
   decide qual estratégia usar ou deixa a requisição seguir sem interferência. */
self.addEventListener("fetch", function (evento) {
    var requisicao = evento.request;

    // Cadastros, edicoes e perguntas (POST) vao sempre direto para a rede:
    // gravar dados exige o servidor.
    if (requisicao.method !== "GET") {
        return;
    }

    // Requisições para outros domínios não são interceptadas nem guardadas.
    var endereco = new URL(requisicao.url);
    if (endereco.origin !== self.location.origin) {
        return;
    }

    // mode "navigate" = abertura de uma página (link, endereço digitado,
    // recarregar): estratégia "rede primeiro".
    if (requisicao.mode === "navigate") {
        evento.respondWith(responderPagina(requisicao));
        return;
    }

    // Arquivos de /static/ e o manifesto: estratégia "cache primeiro". Os
    // demais GET (se houver) seguem pela rede, sem passar pelo cache.
    if (endereco.pathname.indexOf("/static/") === 0 ||
        endereco.pathname === "/manifest.webmanifest") {
        evento.respondWith(responderArquivoFixo(requisicao));
    }
});
