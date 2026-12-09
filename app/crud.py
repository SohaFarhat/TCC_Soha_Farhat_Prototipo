"""
crud.py
Operacoes de Cadastrar, Consultar, Editar e Excluir lancamentos.

Este arquivo cuida do "C.R.U.D." e tambem da VALIDACAO dos dados digitados
pelo usuario. A validacao fica aqui (e nao no template) porque assim vale
para qualquer caminho que chegue ao banco.

Sempre recebe uma conexao ja aberta, seguindo o mesmo padrao de calculos.py.
"""

from datetime import date


# Excecao propria (em vez de ValueError generico) para que a rota capture so
# erros de preenchimento; qualquer outro erro continua aparecendo como falha real.
class ErroDeValidacao(Exception):
    """
    Erro usado quando o usuario preenche o formulario de forma invalida.
    A rota captura este erro e mostra a mensagem na tela, em vez de quebrar.
    """
    pass


# ---------------------------------------------------------------------------
# VALIDACAO
# ---------------------------------------------------------------------------

def validar_lancamento(conexao, perfil_id, categoria_id, tipo, descricao, valor, data_texto):
    """
    Confere os campos do formulario e devolve os valores ja convertidos.

    Regras verificadas:
      - todos os campos obrigatorios preenchidos;
      - tipo deve ser 'receita' ou 'despesa';
      - valor deve ser um numero maior que zero;
      - data deve existir de verdade (AAAA-MM-DD) e nao ser futura;
      - perfil e categoria devem existir no banco;
      - a categoria deve ser do mesmo tipo do lancamento.

    Levanta ErroDeValidacao com uma mensagem em portugues quando algo falha.
    """
    # Descricao: "or ''" trata None; strip() impede uma descricao feita so de
    # espacos. O limite de 120 caracteres repete o maxlength do formulario no
    # servidor, porque o limite do navegador pode ser contornado.
    descricao = (descricao or "").strip()
    if not descricao:
        raise ErroDeValidacao("A descrição é obrigatória.")
    if len(descricao) > 120:
        raise ErroDeValidacao("A descrição deve ter no máximo 120 caracteres.")

    # So dois tipos existem; e o tipo que define o sinal do valor nas somas (RN02).
    if tipo not in ("receita", "despesa"):
        raise ErroDeValidacao("O tipo deve ser 'receita' ou 'despesa'.")

    # O usuario pode digitar "1.234,56" (padrao brasileiro) ou "1234.56"
    # (padrao do campo number do HTML). Tratamos os dois casos:
    #   - se houver virgula, ela e o separador decimal e o ponto e de milhar;
    #   - se houver so ponto, ele ja e o separador decimal.
    texto_valor = str(valor).strip().replace(" ", "").replace("R$", "")
    if "," in texto_valor:
        texto_valor = texto_valor.replace(".", "").replace(",", ".")
    # Texto que nao vira numero gera mensagem amigavel em vez de erro 500.
    # Valor zero ou negativo e recusado: o valor e sempre positivo (RN02).
    # round(..., 2) guarda o valor em centavos.
    try:
        valor_numero = float(texto_valor)
    except ValueError:
        raise ErroDeValidacao("O valor informado não é um número válido.")
    if valor_numero <= 0:
        raise ErroDeValidacao("O valor deve ser maior que zero.")
    valor_numero = round(valor_numero, 2)

    # date.fromisoformat aceita so AAAA-MM-DD e recusa datas inexistentes
    # (ex.: 2025-02-30), garantindo o formato do banco (RN03) para o substr do mes.
    # Datas futuras sao recusadas.
    try:
        data_convertida = date.fromisoformat(str(data_texto).strip())
    except ValueError:
        raise ErroDeValidacao("A data deve estar no formato AAAA-MM-DD e ser uma data existente.")
    if data_convertida > date.today():
        raise ErroDeValidacao("A data não pode ser futura.")

    # O perfil vem de um campo oculto do formulario, que pode ser alterado;
    # por isso confere no banco se ele existe (RN04).
    perfil = conexao.execute(
        "SELECT id FROM perfis WHERE id = ?", (perfil_id,)
    ).fetchone()
    if perfil is None:
        raise ErroDeValidacao("Perfil não encontrado.")

    # A categoria precisa existir (RN04) e ser do mesmo tipo do lancamento,
    # para impedir, por exemplo, uma despesa na categoria "salario" (receita).
    categoria = conexao.execute(
        "SELECT id, nome, tipo FROM categorias WHERE id = ?", (categoria_id,)
    ).fetchone()
    if categoria is None:
        raise ErroDeValidacao("Categoria não encontrada.")
    if categoria["tipo"] != tipo:
        raise ErroDeValidacao(
            f"A categoria '{categoria['nome']}' é do tipo {categoria['tipo']} "
            f"e não pode ser usada em um lançamento de {tipo}."
        )

    # Devolve os dados ja limpos e convertidos; quem grava no banco usa este
    # dicionario, nunca os textos crus do formulario. isoformat() volta a data
    # para AAAA-MM-DD (RN03).
    return {
        "perfil_id": int(perfil_id),
        "categoria_id": int(categoria_id),
        "tipo": tipo,
        "descricao": descricao,
        "valor": valor_numero,
        "data": data_convertida.isoformat(),
    }


# ---------------------------------------------------------------------------
# CRIAR
# ---------------------------------------------------------------------------

def criar_lancamento(conexao, perfil_id, categoria_id, tipo, descricao, valor, data_texto):
    """Valida e insere um novo lancamento. Devolve o id criado."""
    # Valida primeiro: se algo falhar, ErroDeValidacao sobe e nada e gravado.
    dados = validar_lancamento(
        conexao, perfil_id, categoria_id, tipo, descricao, valor, data_texto
    )
    # INSERT com parametros '?' (evita injecao de SQL). O commit grava de fato;
    # lastrowid devolve o id gerado pelo SQLite.
    cursor = conexao.execute(
        """INSERT INTO lancamentos (perfil_id, categoria_id, tipo, descricao, valor, data)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (dados["perfil_id"], dados["categoria_id"], dados["tipo"],
         dados["descricao"], dados["valor"], dados["data"]),
    )
    conexao.commit()
    return cursor.lastrowid


# ---------------------------------------------------------------------------
# CONSULTAR
# ---------------------------------------------------------------------------

def listar_lancamentos(conexao, perfil_id, mes=None, tipo=None, categoria_id=None, limite=None):
    """
    Lista os lancamentos de um perfil, com filtros opcionais.
    Os resultados vem do mais recente para o mais antigo.
    """
    # A condicao comeca sempre pelo perfil e cada filtro informado acrescenta
    # um trecho fixo + um parametro '?'. Filtros vazios sao simplesmente ignorados.
    condicao = "l.perfil_id = ?"
    parametros = [perfil_id]

    # Mes pelos 7 primeiros caracteres da data (AAAA-MM), como em calculos.py.
    if mes:
        condicao += " AND substr(l.data, 1, 7) = ?"
        parametros.append(mes)
    # So aplica o tipo se for um valor valido; qualquer outro texto vindo da
    # URL e ignorado em vez de gerar lista vazia.
    if tipo in ("receita", "despesa"):
        condicao += " AND l.tipo = ?"
        parametros.append(tipo)
    if categoria_id:
        condicao += " AND l.categoria_id = ?"
        parametros.append(categoria_id)

    # JOIN para trazer o nome da categoria a tabela da tela. O desempate por
    # l.id DESC deixa no topo o lancamento cadastrado por ultimo no mesmo dia.
    sql = f"""SELECT l.*, c.nome AS categoria_nome
              FROM lancamentos l
              JOIN categorias c ON c.id = l.categoria_id
              WHERE {condicao}
              ORDER BY l.data DESC, l.id DESC"""
    # Limite opcional de linhas, tambem passado como parametro.
    if limite:
        sql += " LIMIT ?"
        parametros.append(limite)

    return conexao.execute(sql, parametros).fetchall()


def buscar_lancamento(conexao, lancamento_id):
    """Devolve um lancamento pelo id (ou None)."""
    # fetchone() devolve None quando o id nao existe; as rotas usam isso para
    # mostrar "Lancamento nao encontrado" em vez de quebrar.
    return conexao.execute(
        """SELECT l.*, c.nome AS categoria_nome
           FROM lancamentos l
           JOIN categorias c ON c.id = l.categoria_id
           WHERE l.id = ?""",
        (lancamento_id,),
    ).fetchone()


def contar_lancamentos(conexao, perfil_id):
    """Quantidade de lancamentos de um perfil."""
    # COUNT(*) no proprio banco, sem carregar as linhas so para conta-las.
    return conexao.execute(
        "SELECT COUNT(*) FROM lancamentos WHERE perfil_id = ?", (perfil_id,)
    ).fetchone()[0]


# ---------------------------------------------------------------------------
# EDITAR
# ---------------------------------------------------------------------------

def atualizar_lancamento(conexao, lancamento_id, perfil_id, categoria_id,
                         tipo, descricao, valor, data_texto):
    """Valida e atualiza um lancamento existente."""
    # Confere se o lancamento existe antes de validar: um UPDATE em id
    # inexistente nao daria erro, apenas nao alteraria nada em silencio.
    if buscar_lancamento(conexao, lancamento_id) is None:
        raise ErroDeValidacao("Lançamento não encontrado.")

    # Mesma validacao do cadastro, para que editar nao permita o que cadastrar
    # nao permite.
    dados = validar_lancamento(
        conexao, perfil_id, categoria_id, tipo, descricao, valor, data_texto
    )
    # Regrava todos os campos do lancamento com os valores ja validados.
    conexao.execute(
        """UPDATE lancamentos
           SET perfil_id = ?, categoria_id = ?, tipo = ?,
               descricao = ?, valor = ?, data = ?
           WHERE id = ?""",
        (dados["perfil_id"], dados["categoria_id"], dados["tipo"],
         dados["descricao"], dados["valor"], dados["data"], lancamento_id),
    )
    conexao.commit()
    return lancamento_id


# ---------------------------------------------------------------------------
# EXCLUIR
# ---------------------------------------------------------------------------

def excluir_lancamento(conexao, lancamento_id):
    """Remove um lancamento. Devolve True se algo foi realmente removido."""
    # rowcount diz quantas linhas o DELETE apagou; 0 significa que o id nao
    # existia, e a rota usa isso para escolher a mensagem de sucesso ou de erro.
    cursor = conexao.execute("DELETE FROM lancamentos WHERE id = ?", (lancamento_id,))
    conexao.commit()
    return cursor.rowcount > 0
