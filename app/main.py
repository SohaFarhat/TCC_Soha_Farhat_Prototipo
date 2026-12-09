"""
main.py
Ponto de entrada da aplicacao FastAPI.

Aqui ficam as ROTAS: cada endereco que o navegador acessa vira uma funcao.
As funcoes deste arquivo sao curtas de proposito - elas apenas recebem os
dados da requisicao, chamam os modulos certos (calculos, crud, assistente,
logs) e devolvem a pagina pronta.

Executar na raiz do projeto:
    uvicorn app.main:app --reload
Depois abrir no navegador:
    http://127.0.0.1:8000
"""

import json
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Form, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import (assistente, banco, calculos, configuracoes, crud, formatos,
                 llm, logs, rag)

# ---------------------------------------------------------------------------
# APLICACAO E TEMPLATES
# ---------------------------------------------------------------------------


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    """
    Roda uma vez quando o servidor sobe: garante tabelas, perfis e categorias
    e, em segundo plano, pre-carrega o indice e o modelo de embeddings (as
    paginas ja respondem enquanto isso).
    """
    banco.preparar_banco()
    # Thread separada porque carregar o modelo de embeddings (PyTorch) demora;
    # daemon=True faz a thread nao impedir o encerramento do servidor.
    # Pode ser desligado pela configuracao RAG_PRE_CARREGAR (.env).
    if configuracoes.RAG_PRE_CARREGAR:
        threading.Thread(target=rag.pre_carregar, daemon=True).start()
    # O que vem antes do yield roda na subida; depois do yield, no desligamento
    # (aqui nao ha nada a fazer no desligamento).
    yield


# Cria a aplicacao e registra o ciclo de vida acima (parametro lifespan).
app = FastAPI(
    title="Protótipo de Controle Financeiro Pessoal com LLM e RAG",
    lifespan=ciclo_de_vida,
)

# CSS, JavaScript, icones e imagens sao servidos direto da pasta, em /static,
# sem passar por nenhuma rota escrita a mao.
app.mount(
    "/static",
    StaticFiles(directory=str(configuracoes.PASTA_ESTATICOS)),
    name="static",
)

# Jinja2 monta o HTML no servidor (sem SPA nem framework JavaScript).
# registrar_filtros adiciona os filtros de exibicao, como moeda em reais e
# data DD/MM/AAAA (RN03, RNF11), para que os templates nao formatem a mao.
templates = Jinja2Templates(directory=str(configuracoes.PASTA_TEMPLATES))
formatos.registrar_filtros(templates)


# ---------------------------------------------------------------------------
# ENDERECO DOS ARQUIVOS ESTATICOS (com marca de versao)
#
# Sem isso o navegador do celular continua usando o CSS e o JavaScript que ja
# tinha guardado, mesmo depois de o arquivo mudar no servidor - o resultado e
# a tela nova montada com o estilo antigo. Anexar a data de modificacao ao
# endereco muda o endereco sempre que o arquivo muda, e o navegador e obrigado
# a buscar a versao nova.
# ---------------------------------------------------------------------------

def endereco_estatico(caminho_relativo):
    """Devolve /static/<caminho>?v=<data de modificacao do arquivo>."""
    # st_mtime e a data de modificacao do arquivo (em segundos). Se o arquivo
    # nao existir, usa 0 em vez de quebrar a pagina inteira.
    arquivo = configuracoes.PASTA_ESTATICOS / caminho_relativo
    marca = int(arquivo.stat().st_mtime) if arquivo.exists() else 0
    return f"/static/{caminho_relativo}?v={marca}"


# Fica disponivel em todos os templates como {{ estatico('css/estilo.css') }}.
templates.env.globals["estatico"] = endereco_estatico


@app.middleware("http")
async def revalidar_estaticos(request: Request, call_next):
    """
    Obriga o navegador a conferir com o servidor antes de reaproveitar um
    arquivo estatico. A conferencia e barata (devolve 304 quando nada mudou) e
    evita que uma versao antiga fique presa no aparelho.
    """
    # Middleware: roda em toda requisicao. Primeiro deixa a rota responder e
    # so depois acrescenta o cabecalho, e apenas nas respostas de /static/.
    resposta = await call_next(request)
    if request.url.path.startswith("/static/"):
        resposta.headers["Cache-Control"] = "no-cache"
    return resposta


# ---------------------------------------------------------------------------
# APLICATIVO INSTALAVEL (PWA)
#
# Estes dois arquivos precisam ser servidos na RAIZ do endereco, e nao dentro
# de /static: um service worker so controla as paginas que estao na mesma
# pasta dele ou abaixo dela. Servido em /sw.js, ele controla o site inteiro.
# ---------------------------------------------------------------------------

# include_in_schema=False tira estas rotas tecnicas da documentacao automatica
# do FastAPI (/docs), que lista so as rotas da aplicacao.
@app.get("/manifest.webmanifest", include_in_schema=False)
def manifesto_do_aplicativo():
    """Ficha do aplicativo: nome, cores e icones usados na instalacao."""
    # media_type informado explicitamente com o tipo proprio de manifesto de
    # aplicativo (application/manifest+json).
    return FileResponse(
        configuracoes.PASTA_ESTATICOS / "manifest.webmanifest",
        media_type="application/manifest+json",
    )


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    """Codigo que guarda as telas no aparelho e permite abrir sem conexao."""
    # O arquivo fica guardado em static/js/, mas e entregue em /sw.js (raiz);
    # o cabecalho Service-Worker-Allowed: / autoriza o escopo do site inteiro.
    return FileResponse(
        configuracoes.PASTA_ESTATICOS / "js" / "sw.js",
        media_type="text/javascript",
        # O proprio service worker nunca pode ser guardado em cache, senao o
        # navegador continuaria usando uma versao antiga para sempre.
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


# ---------------------------------------------------------------------------
# FUNCOES AUXILIARES DAS ROTAS
# ---------------------------------------------------------------------------

def renderizar(nome_do_template, contexto, status=200):
    """
    Atalho para devolver uma pagina HTML.

    Existe para nao repetir a chamada do Jinja2 em todas as rotas e porque a
    versao atual do Starlette exige que o objeto Request venha como primeiro
    argumento. O 'request' ja esta dentro do contexto (ver contexto_base).
    """
    return templates.TemplateResponse(
        request=contexto["request"],
        name=nome_do_template,
        context=contexto,
        status_code=status,
    )


def contexto_base(request, conexao, perfil_id, pagina, mensagem=None, erro=None):
    """
    Monta as informacoes que TODA pagina precisa (usadas em base.html):
    a lista de perfis, o perfil selecionado e as mensagens de sucesso/erro.
    """
    # perfil_selecionado alimenta o seletor do topo e os links do menu
    # (?perfil=...), por isso o perfil escolhido vale em todas as paginas.
    # caminho_atual e o destino do seletor de perfil: trocar o perfil
    # recarrega a MESMA pagina com o novo perfil. 'pagina' marca o item ativo.
    return {
        "request": request,
        "perfis": banco.listar_perfis(conexao),
        "perfil_selecionado": perfil_id,
        "caminho_atual": request.url.path,
        "pagina": pagina,
        "mensagem": mensagem,
        "erro": erro,
    }


def validar_perfil(conexao, perfil_id):
    """
    Confere se o perfil informado na URL existe. Se nao existir (ou se o
    usuario digitar qualquer coisa), volta para o perfil 1.
    """
    # O perfil vem da URL e pode ser editado a mao; em vez de mostrar erro,
    # cai no perfil 1 para a pagina sempre abrir com dados validos.
    try:
        perfil_id = int(perfil_id)
    except (TypeError, ValueError):
        return 1
    return perfil_id if banco.buscar_perfil(conexao, perfil_id) else 1


# ---------------------------------------------------------------------------
# PAGINA INICIAL / DASHBOARD
# ---------------------------------------------------------------------------

@app.get("/")
def pagina_inicial(request: Request, perfil: int = 1, mes: str = "",
                   mensagem: str = None, erro: str = None):
    """
    Dashboard: totais, maior categoria de gasto, gráficos e resumo mensal.
    Todos os numeros vem de app/calculos.py.

    'mes' escolhe o mes dos gastos por categoria; se vier vazio ou for um mes
    sem lancamentos, vale o mes mais recente.
    """
    # Padrao de todas as rotas: abre uma conexao por requisicao e fecha no
    # finally, mesmo se ocorrer erro, para nao deixar o arquivo SQLite preso.
    conexao = banco.abrir_conexao()
    try:
        perfil_id = validar_perfil(conexao, perfil)

        # Mes de referencia = ultimo mes com dados. O mes pedido na URL so e
        # aceito se estiver na lista de meses existentes; senao usa a referencia.
        meses = calculos.listar_meses(conexao, perfil_id)
        mes_referencia = meses[-1] if meses else None
        mes_categorias = mes if mes in meses else mes_referencia
        resumo_mensal = calculos.calcular_resumo_mensal(conexao, perfil_id)
        categorias_do_mes = calculos.calcular_total_por_categoria(
            conexao, perfil_id, mes_categorias
        )

        # Os graficos recebem os dados ja calculados, em JSON.
        # O JavaScript da pagina so desenha; nenhum valor e somado no navegador.
        dados_grafico_mensal = {
            "meses": [linha["mes"] for linha in resumo_mensal],
            "receitas": [linha["receitas"] for linha in resumo_mensal],
            "despesas": [linha["despesas"] for linha in resumo_mensal],
        }
        dados_grafico_categorias = {
            "categorias": [item["categoria"] for item in categorias_do_mes],
            "valores": [item["total"] for item in categorias_do_mes],
        }

        # Detalhes exibidos ao tocar em cada cartao (como cada valor foi obtido).
        maior_categoria = calculos.identificar_maior_categoria_gasto(
            conexao, perfil_id, mes_referencia)
        # Para listar os lancamentos da maior categoria e preciso o id dela, mas
        # o calculo devolve o nome; o dicionario nome -> id faz essa traducao.
        lancamentos_maior_categoria = []
        if maior_categoria:
            ids_categorias = {c["nome"]: c["id"] for c in banco.listar_categorias(conexao)}
            lancamentos_maior_categoria = crud.listar_lancamentos(
                conexao, perfil_id, mes=mes_referencia, tipo="despesa",
                categoria_id=ids_categorias.get(maior_categoria["categoria"]))
        # Cada entrada abaixo e a decomposicao de um cartao, tambem calculada
        # por calculos.py, para a janela de detalhe mostrar de onde veio o total.
        detalhes = {
            "receitas_por_categoria": calculos.calcular_total_por_categoria(
                conexao, perfil_id, tipo="receita"),
            "despesas_por_categoria": calculos.calcular_total_por_categoria(
                conexao, perfil_id, tipo="despesa"),
            "categorias_mes_referencia": calculos.calcular_total_por_categoria(
                conexao, perfil_id, mes_referencia),
            "despesas_mes_referencia": calculos.calcular_total_despesas(
                conexao, perfil_id, mes_referencia),
            "lancamentos_maior_categoria": lancamentos_maior_categoria,
        }

        # Junta o contexto comum (perfis, mensagens) com os numeros do painel.
        # Os dados dos graficos vao como texto JSON para o JavaScript da pagina.
        # A rota so reune os resultados: as contas ficam em calculos.py, e o HTML, no template.
        # Assim, o painel e o assistente usam o mesmo modulo de calculo.
        contexto = contexto_base(request, conexao, perfil_id, "inicio", mensagem, erro)
        contexto.update({
            "perfil": banco.buscar_perfil(conexao, perfil_id),
            "primeiro_mes": meses[0] if meses else None,
            "mes_referencia": mes_referencia,
            "meses": meses,
            "mes_categorias": mes_categorias,
            "quantidade_lancamentos": crud.contar_lancamentos(conexao, perfil_id),
            "totais_periodo": calculos.calcular_totais(conexao, perfil_id),
            "media_mensal": calculos.calcular_media_mensal(conexao, perfil_id),
            "maior_categoria": maior_categoria,
            "detalhes": detalhes,
            "comprometimento": calculos.calcular_comprometimento_renda(conexao, perfil_id),
            "resumo_mensal": resumo_mensal,
            "categorias_do_mes": categorias_do_mes,
            "dados_grafico_mensal": json.dumps(dados_grafico_mensal),
            "dados_grafico_categorias": json.dumps(dados_grafico_categorias),
        })
        return renderizar("index.html", contexto)
    finally:
        conexao.close()


# ---------------------------------------------------------------------------
# LANCAMENTOS - LISTAGEM
# ---------------------------------------------------------------------------

@app.get("/lancamentos")
def pagina_lancamentos(request: Request, perfil: int = 1, mes: str = "",
                       tipo: str = "", categoria: str = "",
                       mensagem: str = None, erro: str = None):
    """Lista os lancamentos do perfil, com filtros opcionais."""
    conexao = banco.abrir_conexao()
    try:
        perfil_id = validar_perfil(conexao, perfil)
        # A categoria chega como texto (o filtro "Todas" manda vazio); so vira
        # numero se for composta de digitos, evitando erro com valores invalidos.
        categoria_id = int(categoria) if categoria.isdigit() else None

        # "or None" transforma filtro vazio em "sem filtro" para o crud.
        lancamentos = crud.listar_lancamentos(
            conexao, perfil_id, mes=mes or None,
            tipo=tipo or None, categoria_id=categoria_id
        )

        # Totais apenas do que esta sendo exibido, para conferencia rapida.
        # Somam a lista ja filtrada, separando pelo campo tipo (RN02).
        total_receitas = round(
            sum(l["valor"] for l in lancamentos if l["tipo"] == "receita"), 2)
        total_despesas = round(
            sum(l["valor"] for l in lancamentos if l["tipo"] == "despesa"), 2)

        # Devolve tambem os filtros escolhidos para os campos da tela
        # continuarem preenchidos depois de filtrar.
        contexto = contexto_base(request, conexao, perfil_id, "lancamentos", mensagem, erro)
        # perfil, meses e categorias montam os filtros; os *_filtro repetem a escolha do usuario.
        contexto.update({
            "perfil": banco.buscar_perfil(conexao, perfil_id),
            "lancamentos": lancamentos,
            "meses": calculos.listar_meses(conexao, perfil_id),
            "categorias": banco.listar_categorias(conexao),
            "mes_filtro": mes,
            "tipo_filtro": tipo,
            "categoria_filtro": categoria_id,
            "total_receitas_filtro": total_receitas,
            "total_despesas_filtro": total_despesas,
        })
        return renderizar("lancamentos.html", contexto)
    finally:
        conexao.close()


# ---------------------------------------------------------------------------
# LANCAMENTOS - CADASTRAR
# ---------------------------------------------------------------------------

@app.get("/lancamentos/novo")
def formulario_novo_lancamento(request: Request, perfil: int = 1, erro: str = None):
    """Mostra o formulario vazio para cadastrar um lancamento."""
    conexao = banco.abrir_conexao()
    try:
        perfil_id = validar_perfil(conexao, perfil)
        # O mesmo template formulario.html serve para cadastrar e editar; o que
        # muda e o titulo, o endereco de envio e os valores iniciais.
        # "despesa" vem marcado por padrao.
        contexto = contexto_base(request, conexao, perfil_id, "lancamentos", erro=erro)
        contexto.update({
            "perfil": banco.buscar_perfil(conexao, perfil_id),
            "categorias": banco.listar_categorias(conexao),
            "titulo_do_formulario": "Novo lançamento",
            "acao_do_formulario": "/lancamentos/novo",
            "valores": {"tipo": "despesa", "categoria_id": "",
                        "descricao": "", "valor": "", "data": ""},
        })
        return renderizar("formulario.html", contexto)
    finally:
        conexao.close()


# Form(...) le os campos do formulario enviado por POST; o "..." os torna
# obrigatorios. O valor chega como texto (str) porque a conversao, que aceita
# virgula decimal, e feita na validacao do crud.py.
@app.post("/lancamentos/novo")
def salvar_novo_lancamento(request: Request,
                           perfil_id: int = Form(...),
                           tipo: str = Form(...),
                           categoria_id: int = Form(...),
                           descricao: str = Form(...),
                           valor: str = Form(...),
                           data: str = Form(...)):
    """
    Recebe o formulario e cadastra o lancamento.

    Se a validacao falhar, o formulario e mostrado de novo com a mensagem de
    erro e com o que o usuario ja tinha digitado (para nao perder o trabalho).
    """
    conexao = banco.abrir_conexao()
    try:
        # A validacao e feita no crud.py (servidor); aqui so se trata o erro.
        try:
            crud.criar_lancamento(conexao, perfil_id, categoria_id, tipo,
                                  descricao, valor, data)
        except crud.ErroDeValidacao as problema:
            # Devolve o formulario com status 400 (dado invalido enviado pelo
            # cliente) e com os valores digitados de volta nos campos.
            contexto = contexto_base(request, conexao, perfil_id, "lancamentos",
                                     erro=str(problema))
            contexto.update({
                "perfil": banco.buscar_perfil(conexao, perfil_id),
                "categorias": banco.listar_categorias(conexao),
                "titulo_do_formulario": "Novo lançamento",
                "acao_do_formulario": "/lancamentos/novo",
                "valores": {"tipo": tipo, "categoria_id": categoria_id,
                            "descricao": descricao, "valor": valor, "data": data},
            })
            return renderizar("formulario.html", contexto, status=400)

        # Sucesso: redireciona para a listagem (padrao Post/Redirect/Get), com a
        # mensagem de confirmacao na URL para ser exibida na proxima pagina.
        return RedirectResponse(
            url=f"/lancamentos?perfil={perfil_id}&mensagem=Lançamento cadastrado com sucesso.",
            status_code=303,   # 303 evita reenviar o formulario ao atualizar a pagina
        )
    finally:
        conexao.close()


# ---------------------------------------------------------------------------
# LANCAMENTOS - EDITAR
# ---------------------------------------------------------------------------

@app.get("/lancamentos/{lancamento_id}/editar")
def formulario_editar_lancamento(request: Request, lancamento_id: int,
                                 perfil: int = 1, erro: str = None):
    """Mostra o formulario preenchido com os dados do lancamento escolhido."""
    conexao = banco.abrir_conexao()
    try:
        perfil_id = validar_perfil(conexao, perfil)
        lancamento = crud.buscar_lancamento(conexao, lancamento_id)

        # Id inexistente (ex.: ja excluido): volta para a listagem com aviso,
        # em vez de mostrar um formulario vazio.
        if lancamento is None:
            return RedirectResponse(
                url=f"/lancamentos?perfil={perfil_id}&erro=Lançamento não encontrado.",
                status_code=303,
            )

        # O perfil da pagina passa a ser o DONO do lancamento (e nao o da URL),
        # para o topo e o campo oculto do formulario ficarem coerentes.
        # O valor e exibido com virgula decimal, no padrao brasileiro, e a data
        # segue em AAAA-MM-DD, formato que o campo type="date" do HTML exige.
        contexto = contexto_base(request, conexao, lancamento["perfil_id"],
                                 "lancamentos", erro=erro)
        # Mesmo template do cadastro, para nao manter dois formularios iguais. Mudam o titulo, o
        # endereco de envio (com o id do lancamento) e os valores, que vem do banco.
        contexto.update({
            "perfil": banco.buscar_perfil(conexao, lancamento["perfil_id"]),
            "categorias": banco.listar_categorias(conexao),
            "titulo_do_formulario": "Editar lançamento",
            "acao_do_formulario": f"/lancamentos/{lancamento_id}/editar",
            "valores": {
                "tipo": lancamento["tipo"],
                "categoria_id": lancamento["categoria_id"],
                "descricao": lancamento["descricao"],
                "valor": f"{lancamento['valor']:.2f}".replace(".", ","),
                "data": lancamento["data"],
            },
        })
        return renderizar("formulario.html", contexto)
    finally:
        conexao.close()


# Form(...) torna o campo obrigatorio no envio. 'valor' chega como texto, e nao float, porque
# pode vir como '1.234,56'; a conversao e a validacao ficam em crud.py.
@app.post("/lancamentos/{lancamento_id}/editar")
def salvar_edicao_lancamento(request: Request, lancamento_id: int,
                             perfil_id: int = Form(...),
                             tipo: str = Form(...),
                             categoria_id: int = Form(...),
                             descricao: str = Form(...),
                             valor: str = Form(...),
                             data: str = Form(...)):
    """Recebe o formulario de edicao e atualiza o lancamento."""
    # Mesma estrutura do cadastro: valida no crud.py, reexibe o formulario
    # com status 400 se houver erro, ou redireciona com 303 se der certo.
    conexao = banco.abrir_conexao()
    try:
        # Dois 'try': o interno trata o erro de validacao; o externo garante, no finally, que a
        # conexao seja fechada com ou sem erro.
        try:
            crud.atualizar_lancamento(conexao, lancamento_id, perfil_id, categoria_id,
                                      tipo, descricao, valor, data)
        except crud.ErroDeValidacao as problema:
            contexto = contexto_base(request, conexao, perfil_id, "lancamentos",
                                     erro=str(problema))
            # Os valores vem do formulario enviado, e nao do banco, para o usuario nao redigitar tudo.
            contexto.update({
                "perfil": banco.buscar_perfil(conexao, perfil_id),
                "categorias": banco.listar_categorias(conexao),
                "titulo_do_formulario": "Editar lançamento",
                "acao_do_formulario": f"/lancamentos/{lancamento_id}/editar",
                "valores": {"tipo": tipo, "categoria_id": categoria_id,
                            "descricao": descricao, "valor": valor, "data": data},
            })
            return renderizar("formulario.html", contexto, status=400)

        # 303 apos o POST: recarregar a listagem nao reenvia a edicao.
        return RedirectResponse(
            url=f"/lancamentos?perfil={perfil_id}&mensagem=Lançamento atualizado com sucesso.",
            status_code=303,
        )
    finally:
        conexao.close()


# ---------------------------------------------------------------------------
# LANCAMENTOS - EXCLUIR
# ---------------------------------------------------------------------------

# Exclusao por POST (formulario com botao), e nao por link GET, porque um GET
# deve apenas consultar; assim uma simples visita ao endereco nao apaga nada.
@app.post("/lancamentos/{lancamento_id}/excluir")
def excluir_lancamento(lancamento_id: int, perfil_id: int = Form(...)):
    """Exclui um lancamento e volta para a listagem."""
    conexao = banco.abrir_conexao()
    try:
        # crud.excluir_lancamento devolve False se o id nao existia; isso
        # decide se a listagem mostra a mensagem de sucesso ou a de erro.
        if crud.excluir_lancamento(conexao, lancamento_id):
            aviso = "mensagem=Lançamento excluído com sucesso."
        else:
            aviso = "erro=Lançamento não encontrado."
        return RedirectResponse(url=f"/lancamentos?perfil={perfil_id}&{aviso}",
                                status_code=303)
    finally:
        conexao.close()


# ---------------------------------------------------------------------------
# ASSISTENTE FINANCEIRO
# ---------------------------------------------------------------------------

# Exemplos exibidos na pagina; sao os mesmos citados no escopo do TCC.
EXEMPLOS_DE_PERGUNTAS = [
    "Qual foi minha maior categoria de gasto neste mês?",
    "Quanto recebi e quanto gastei?",
    "Meu saldo foi positivo ou negativo?",
    "Os gastos com alimentação aumentaram?",
    "Quais despesas parecem recorrentes?",
    "O que significa estar com orçamento em déficit?",
    "Quais dados foram utilizados nessa resposta?",
]


def montar_pagina_do_assistente(request, conexao, perfil_id,
                                pergunta_enviada="", resultado=None):
    """Monta o contexto da pagina do assistente (usado no GET e no POST)."""
    # Verifica se o LLM configurado esta acessivel, para a pagina avisar o
    # usuario antes de ele perguntar, em vez de so descobrir a falha na resposta.
    llm_disponivel, mensagem_llm = llm.verificar_disponibilidade()

    # indice_pronto informa se ja existem trechos indexados da base de
    # conhecimento (RAG), tambem para exibir um aviso na pagina.
    contexto = contexto_base(request, conexao, perfil_id, "assistente")
    contexto.update({
        "perfil": banco.buscar_perfil(conexao, perfil_id),
        "exemplos": EXEMPLOS_DE_PERGUNTAS,
        "pergunta_enviada": pergunta_enviada,
        "resultado": resultado,
        "llm_disponivel": llm_disponivel,
        "mensagem_llm": mensagem_llm,
        "indice_pronto": rag.indice_esta_pronto(),
    })
    return contexto


@app.get("/assistente")
def pagina_assistente(request: Request, perfil: int = 1):
    """Mostra a pagina do assistente, ainda sem resposta."""
    # Nenhuma pergunta foi feita ainda: 'resultado' fica None e o template esconde a resposta.
    conexao = banco.abrir_conexao()
    try:
        perfil_id = validar_perfil(conexao, perfil)
        return renderizar("assistente.html",
                          montar_pagina_do_assistente(request, conexao, perfil_id))
    finally:
        conexao.close()


@app.post("/assistente")
def perguntar_ao_assistente(request: Request,
                            perfil_id: int = Form(...),
                            pergunta: str = Form(...)):
    """
    Recebe a pergunta e executa o fluxo completo (classificar, calcular,
    recuperar, gerar e registrar), delegado a app/assistente.py.
    """
    conexao = banco.abrir_conexao()
    try:
        perfil_id = validar_perfil(conexao, perfil_id)
        perfil = banco.buscar_perfil(conexao, perfil_id)

        # Pergunta vazia (ou so espacos) nao chega ao assistente: devolve a
        # pagina com aviso e status 400, sem gastar uma chamada ao LLM.
        pergunta = pergunta.strip()
        if not pergunta:
            contexto = montar_pagina_do_assistente(request, conexao, perfil_id)
            contexto["erro"] = "Escreva uma pergunta antes de consultar."
            return renderizar("assistente.html", contexto, status=400)

        # Todo o fluxo fica em assistente.py; a rota so repassa e exibe.
        resultado = assistente.responder(conexao, perfil, pergunta)

        # Aqui a resposta e exibida direto (sem redirecionar), porque o
        # resultado so existe nesta requisicao e precisa aparecer na pagina.
        contexto = montar_pagina_do_assistente(
            request, conexao, perfil_id, pergunta, resultado
        )
        return renderizar("assistente.html", contexto)
    finally:
        conexao.close()


# ---------------------------------------------------------------------------
# LOGS E RASTREABILIDADE
# ---------------------------------------------------------------------------

@app.get("/logs")
def pagina_logs(request: Request, perfil: int = 1,
                mensagem: str = None, erro: str = None):
    """
    Lista as consultas registradas do perfil selecionado no topo do site.
    Os indicadores tambem se referem apenas a esse perfil.
    """
    conexao = banco.abrir_conexao()
    try:
        perfil_id = validar_perfil(conexao, perfil)

        # Lista e indicadores recebem o mesmo perfil_id, para os numeros do
        # topo da pagina baterem com as consultas listadas (RF16).
        contexto = contexto_base(request, conexao, perfil_id, "logs", mensagem, erro)
        contexto.update({
            "perfil": banco.buscar_perfil(conexao, perfil_id),
            "consultas": logs.listar_consultas(conexao, perfil_id=perfil_id),
            "indicadores": logs.calcular_indicadores(conexao, perfil_id=perfil_id),
        })
        return renderizar("logs.html", contexto)
    finally:
        conexao.close()


# Aqui 'perfil' comeca como None (e nao 1): sem perfil na URL, a pagina usa o
# perfil da propria consulta; com perfil na URL, e sinal de que o usuario
# trocou o perfil no topo.
@app.get("/logs/{consulta_id}")
def pagina_log_detalhe(request: Request, consulta_id: int, perfil: int = None,
                       mensagem: str = None, erro: str = None):
    """
    Mostra o log completo de uma consulta: pergunta, tipo, cálculo executado,
    resultado determinístico, trechos recuperados, parâmetros e resposta.

    O perfil do topo acompanha o perfil da consulta. Se o usuario trocar o
    perfil no topo enquanto ve um log de outro perfil, volta para a lista
    de logs do perfil escolhido.
    """
    conexao = banco.abrir_conexao()
    try:
        # Log inexistente: volta para a lista com aviso, mantendo o perfil
        # da URL quando ele foi informado.
        consulta = logs.buscar_consulta(conexao, consulta_id)
        if consulta is None:
            destino = f"/logs?perfil={perfil}&" if perfil else "/logs?"
            return RedirectResponse(url=f"{destino}erro=Log não encontrado.",
                                    status_code=303)

        # Perfil da URL diferente do dono da consulta = usuario trocou o perfil
        # no topo: redireciona para a lista de logs do perfil escolhido.
        if perfil is not None and perfil != consulta["perfil_id"]:
            perfil_escolhido = validar_perfil(conexao, perfil)
            return RedirectResponse(url=f"/logs?perfil={perfil_escolhido}",
                                    status_code=303)
        perfil_id = consulta["perfil_id"]

        # O prompt mostrado e o gravado NO LOG (consultas antigas apontam para
        # app/prompts/historico/), e nao necessariamente o prompt atual.
        # Se o arquivo daquela versao sumiu, mostra um aviso em vez de quebrar.
        try:
            texto_do_prompt = configuracoes.ler_prompt_sistema(consulta["versao_prompt"])
        except FileNotFoundError:
            texto_do_prompt = "O texto do prompt usado nesta consulta não foi encontrado."

        # chunks = trechos da base recuperados pelo RAG nesta consulta;
        # log_completo indica se todos os campos obrigatorios do log foram
        # preenchidos (mesmo criterio do indicador da pagina de logs).
        contexto = contexto_base(request, conexao, perfil_id, "logs", mensagem, erro)
        contexto.update({
            "consulta": consulta,
            "chunks": logs.buscar_chunks_da_consulta(conexao, consulta_id),
            "log_completo": logs.log_esta_completo(consulta),
            "texto_do_prompt": texto_do_prompt,
        })
        return renderizar("log_detalhe.html", contexto)
    finally:
        conexao.close()
