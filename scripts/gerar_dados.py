"""
gerar_dados.py
Gera os dados FICTICIOS dos tres perfis simulados.

Nenhum dado real e usado. Tudo e sorteado por random.seed(SEED_DADOS), com
seed fixa, para que qualquer pessoa que rode o script obtenha exatamente os
mesmos 360 lancamentos - requisito de reprodutibilidade do TCC.

Executar na raiz do projeto:
    python scripts/gerar_dados.py
"""

# Observacao: a seed gera sempre os mesmos 360 lancamentos, mas so 359 deles coincidem
# com o banco analisado no TCC (dados/financeiro.db); ver banco_ja_tem_dados().
import random
import sys
from pathlib import Path

# Permite executar o script direto da raiz, encontrando o pacote "app".
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import banco, configuracoes  # noqa: E402


# ---------------------------------------------------------------------------
# DEFINICAO DOS PERFIS
#
# Cada perfil tem tres listas:
#   receitas_fixas    -> entram todo mes, no mesmo dia
#   despesas_fixas    -> entram todo mes, no mesmo dia (sao as recorrentes)
#   despesas_variaveis-> quantidade e valor sorteados dentro de uma faixa
#
# Formato das fixas:      (descricao, categoria, valor_base, variacao, dia)
# Formato das variaveis:  (descricao, categoria, valor_minimo, valor_maximo,
#                          quantidade_no_mes)
# ---------------------------------------------------------------------------

# Perfil 1: salario de R$ 5.000, renda extra pequena e aporte mensal na reserva.
PERFIL_1 = {
    "receitas_fixas": [
        ("Salário mensal", "salário", 5000.00, 0.00, 5),
        ("Aulas particulares", "renda extra", 380.00, 90.00, 20),
    ],
    "despesas_fixas": [
        ("Aluguel do apartamento", "moradia", 1250.00, 0.00, 10),
        ("Conta de energia elétrica", "contas", 145.00, 35.00, 12),
        ("Conta de água", "contas", 68.00, 12.00, 12),
        ("Internet residencial", "contas", 99.90, 0.00, 15),
        ("Plano de saúde", "saúde", 260.00, 0.00, 8),
        ("Aporte na reserva de emergência", "investimentos", 400.00, 0.00, 6),
    ],
    "despesas_variaveis": [
        ("Compra no supermercado", "alimentação", 180.00, 340.00, 4),
        ("Padaria", "alimentação", 22.00, 55.00, 2),
        ("Combustível", "transporte", 120.00, 210.00, 2),
        ("Farmácia", "saúde", 35.00, 110.00, 1),
        ("Cinema e passeio", "lazer", 45.00, 130.00, 1),
        ("Compra de roupas", "compras", 80.00, 220.00, 1),
        ("Fatura do cartão de crédito", "cartão de crédito", 380.00, 620.00, 1),
    ],
}

# Perfil 2: salario de R$ 4.600, parcela de financiamento do carro e fatura mais alta.
PERFIL_2 = {
    "receitas_fixas": [
        ("Salário mensal", "salário", 4600.00, 0.00, 5),
        ("Serviço de entregas aos fins de semana", "renda extra", 380.00, 140.00, 22),
    ],
    "despesas_fixas": [
        ("Aluguel do apartamento", "moradia", 1350.00, 0.00, 10),
        ("Conta de energia elétrica", "contas", 190.00, 45.00, 12),
        ("Conta de água", "contas", 82.00, 15.00, 12),
        ("Internet residencial", "contas", 109.90, 0.00, 15),
        ("Parcela de financiamento do carro", "transporte", 480.00, 0.00, 14),
        ("Curso técnico", "educação", 240.00, 0.00, 7),
        ("Plano de saúde", "saúde", 210.00, 0.00, 8),
    ],
    "despesas_variaveis": [
        ("Compra no supermercado", "alimentação", 170.00, 320.00, 4),
        ("Lanche fora de casa", "alimentação", 28.00, 70.00, 2),
        ("Combustível", "transporte", 140.00, 220.00, 2),
        ("Farmácia", "saúde", 40.00, 150.00, 1),
        ("Compras diversas", "compras", 70.00, 200.00, 1),
        ("Fatura do cartão de crédito", "cartão de crédito", 620.00, 900.00, 1),
    ],
}

# Perfil 3: salario de R$ 3.600 e varias rendas extras de valor variavel.
PERFIL_3 = {
    "receitas_fixas": [
        ("Salário mensal", "salário", 3600.00, 0.00, 5),
        ("Projeto freelance de design", "renda extra", 900.00, 600.00, 18),
        ("Venda de itens usados", "renda extra", 180.00, 150.00, 24),
        ("Transferência recebida da família", "transferências", 400.00, 200.00, 2),
    ],
    "despesas_fixas": [
        ("Aluguel do apartamento", "moradia", 1180.00, 0.00, 10),
        ("Conta de energia elétrica", "contas", 160.00, 40.00, 12),
        ("Internet residencial", "contas", 89.90, 0.00, 15),
        ("Mensalidade da faculdade", "educação", 690.00, 0.00, 7),
        ("Academia", "lazer", 119.00, 0.00, 9),
    ],
    "despesas_variaveis": [
        ("Compra no supermercado", "alimentação", 150.00, 330.00, 3),
        ("Restaurante", "alimentação", 45.00, 140.00, 2),
        ("Transporte por aplicativo", "transporte", 25.00, 95.00, 2),
        ("Farmácia", "saúde", 30.00, 130.00, 1),
        ("Compra em loja online", "compras", 70.00, 380.00, 1),
        ("Fatura do cartão de crédito", "cartão de crédito", 450.00, 1300.00, 1),
        ("Aporte em investimento", "investimentos", 200.00, 700.00, 1),
    ],
}

# Liga o id do perfil no banco (tabela perfis) a sua definicao.
DEFINICOES = {1: PERFIL_1, 2: PERFIL_2, 3: PERFIL_3}


def gerar_lista_de_meses(mes_final, quantidade):
    """
    Devolve uma lista de meses no formato 'AAAA-MM', terminando em 'mes_final'.
    Exemplo: ("2025-06", 6) -> ['2025-01', ..., '2025-06'].
    """
    ano, mes = int(mes_final[:4]), int(mes_final[5:7])
    meses = []
    # Anda para tras a partir do mes final, passando para dezembro do ano anterior quando
    # chega a zero; no fim inverte a lista para ficar em ordem cronologica.
    for _ in range(quantidade):
        meses.append(f"{ano:04d}-{mes:02d}")
        mes -= 1
        if mes == 0:
            mes = 12
            ano -= 1
    meses.reverse()
    return meses


def sortear_valor(base, variacao):
    """Sorteia um valor em torno de 'base', variando para mais ou para menos."""
    # Sem variacao o valor e fixo (ex.: aluguel); senao, sorteio uniforme entre base - variacao
    # e base + variacao, arredondado em centavos.
    if variacao == 0:
        return round(base, 2)
    return round(random.uniform(base - variacao, base + variacao), 2)


def montar_lancamentos_do_mes(definicao, mes):
    """
    Monta a lista de lancamentos de UM perfil em UM mes.
    Cada item da lista e uma tupla:
        (tipo, descricao, categoria, valor, data)
    """
    lancamentos = []

    # Fixas: um lancamento por mes, sempre no mesmo dia. A ordem dos sorteios (receitas,
    # despesas fixas, variaveis) faz parte da reproducao: muda-la muda os dados gerados.
    for descricao, categoria, base, variacao, dia in definicao["receitas_fixas"]:
        valor = sortear_valor(base, variacao)
        lancamentos.append(("receita", descricao, categoria, valor, f"{mes}-{dia:02d}"))

    for descricao, categoria, base, variacao, dia in definicao["despesas_fixas"]:
        valor = sortear_valor(base, variacao)
        lancamentos.append(("despesa", descricao, categoria, valor, f"{mes}-{dia:02d}"))

    # Variaveis: 'quantidade' lancamentos no mes, valor uniforme entre minimo e maximo.
    for descricao, categoria, minimo, maximo, quantidade in definicao["despesas_variaveis"]:
        for _ in range(quantidade):
            valor = round(random.uniform(minimo, maximo), 2)
            # Dia entre 1 e 28 para nunca gerar data invalida (fevereiro).
            dia = random.randint(1, 28)
            lancamentos.append(("despesa", descricao, categoria, valor, f"{mes}-{dia:02d}"))

    return lancamentos


def gerar_dados():
    """Apaga os lancamentos antigos e gera todos os dados simulados."""
    # Fixa a semente (42 por padrao) antes de qualquer sorteio: mesma seed, mesma sequencia.
    random.seed(configuracoes.SEED_DADOS)

    # Cria as tabelas e insere os dados fixos (perfis, categorias) antes dos lancamentos.
    banco.preparar_banco()
    conexao = banco.abrir_conexao()

    try:
        # Mapa {nome da categoria: id}, para preencher a chave estrangeira.
        categorias = {
            linha["nome"]: linha["id"] for linha in banco.listar_categorias(conexao)
        }

        # Regerar do zero mantem a seed valida e evita duplicar lancamentos.
        conexao.execute("DELETE FROM lancamentos")

        # Periodo simulado: MESES_SIMULADOS meses terminando em MES_FINAL_SIMULADO (padrao: 6 meses
        # ate 2025-06).
        meses = gerar_lista_de_meses(
            configuracoes.MES_FINAL_SIMULADO, configuracoes.MESES_SIMULADOS
        )

        total_geral = 0
        # Perfis em ordem fixa de id, para que a sequencia de sorteios seja sempre a mesma.
        for perfil_id in sorted(DEFINICOES):
            definicao = DEFINICOES[perfil_id]
            total_perfil = 0

            for mes in meses:
                # Insere cada lancamento com SQL parametrizado (?), trocando o nome da
                # categoria pelo seu id (chave estrangeira).
                for tipo, descricao, categoria, valor, data in montar_lancamentos_do_mes(definicao, mes):
                    conexao.execute(
                        """INSERT INTO lancamentos
                           (perfil_id, categoria_id, tipo, descricao, valor, data)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (perfil_id, categorias[categoria], tipo, descricao, valor, data),
                    )
                    total_perfil += 1

            total_geral += total_perfil
            print(f"Perfil {perfil_id}: {total_perfil} lançamentos gerados.")

        # Um unico commit no fim: se algo falhar antes, o finally fecha sem gravar nada pela metade.
        conexao.commit()
        print(f"\nTotal: {total_geral} lançamentos em {len(meses)} meses "
              f"({meses[0]} a {meses[-1]}).")
    finally:
        conexao.close()


def validar_dados():
    """
    Confere se os dados gerados estao coerentes.
    E uma verificacao simples, pedida na Etapa 2 do roteiro.
    """
    conexao = banco.abrir_conexao()
    try:
        problemas = []

        # Regra 1: todo valor deve ser positivo (o sinal vem do tipo receita/despesa).
        invalidos = conexao.execute(
            "SELECT COUNT(*) FROM lancamentos WHERE valor <= 0"
        ).fetchone()[0]
        if invalidos:
            problemas.append(f"{invalidos} lançamentos com valor não positivo")

        # Regra 2: date() do SQLite devolve NULL para data invalida.
        datas_ruins = conexao.execute(
            "SELECT COUNT(*) FROM lancamentos WHERE date(data) IS NULL"
        ).fetchone()[0]
        if datas_ruins:
            problemas.append(f"{datas_ruins} lançamentos com data inválida")

        # Regra 3: o LEFT JOIN encontra lancamentos cuja categoria_id nao existe em categorias.
        sem_categoria = conexao.execute(
            """SELECT COUNT(*) FROM lancamentos l
               LEFT JOIN categorias c ON c.id = l.categoria_id
               WHERE c.id IS NULL"""
        ).fetchone()[0]
        if sem_categoria:
            problemas.append(f"{sem_categoria} lançamentos sem categoria válida")

        # Regra 4: o tipo do lancamento deve ser o mesmo da categoria (receita x despesa).
        tipo_trocado = conexao.execute(
            """SELECT COUNT(*) FROM lancamentos l
               JOIN categorias c ON c.id = l.categoria_id
               WHERE c.tipo <> l.tipo"""
        ).fetchone()[0]
        if tipo_trocado:
            problemas.append(f"{tipo_trocado} lançamentos com tipo diferente da categoria")

        # Resumo por perfil: quantidade, meses distintos (substr AAAA-MM), totais e saldo, para
        # conferir que cada perfil tem os meses e os lancamentos esperados.
        print("\n--- Validação dos dados ---")
        for linha in conexao.execute(
            """SELECT p.id, p.nome,
                      COUNT(*) AS qtd,
                      COUNT(DISTINCT substr(l.data, 1, 7)) AS meses,
                      ROUND(SUM(CASE WHEN l.tipo='receita' THEN l.valor ELSE 0 END), 2) AS receitas,
                      ROUND(SUM(CASE WHEN l.tipo='despesa' THEN l.valor ELSE 0 END), 2) AS despesas
               FROM lancamentos l JOIN perfis p ON p.id = l.perfil_id
               GROUP BY p.id ORDER BY p.id"""
        ).fetchall():
            saldo = round(linha["receitas"] - linha["despesas"], 2)
            print(f"Perfil {linha['id']} ({linha['nome']}): {linha['qtd']} lançamentos, "
                  f"{linha['meses']} meses, receitas R$ {linha['receitas']:.2f}, "
                  f"despesas R$ {linha['despesas']:.2f}, saldo R$ {saldo:.2f}")

        # So informa os problemas encontrados; a validacao nao corrige nem interrompe.
        if problemas:
            print("\nPROBLEMAS ENCONTRADOS:")
            for problema in problemas:
                print(" -", problema)
        else:
            print("\nNenhum problema encontrado. Dados válidos.")
    finally:
        conexao.close()


def banco_ja_tem_dados():
    """
    Diz se o banco configurado ja tem lancamentos ou consultas registradas.
    Regerar apagaria os lancamentos (a seed reproduz 359 dos 360 do banco
    analisado no TCC), por isso o script se recusa a rodar sobre um banco
    em uso, a menos que receba --forcar.
    """
    import sqlite3

    caminho = Path(configuracoes.CAMINHO_BANCO)
    # Banco inexistente = instalacao nova: pode gerar.
    if not caminho.exists():
        return False
    # Somente leitura, para que a propria checagem nao crie nem altere o banco.
    conexao = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)
    try:
        # Le os nomes das tabelas existentes (para nao falhar num banco sem esquema) e soma as
        # linhas de lancamentos e consultas.
        tabelas = {linha[0] for linha in conexao.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        total = 0
        for tabela in ("lancamentos", "consultas"):
            if tabela in tabelas:
                total += conexao.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]
        return total > 0
    finally:
        conexao.close()


if __name__ == "__main__":
    # Trava de seguranca: sem --forcar, nao regera sobre banco com dados (protege o banco do
    # TCC). E a unica opcao de linha de comando, por isso e lida direto de sys.argv.
    if banco_ja_tem_dados() and "--forcar" not in sys.argv[1:]:
        sys.exit(
            f"O banco {configuracoes.CAMINHO_BANCO} ja tem lancamentos ou consultas.\n"
            "Regerar APAGA os lancamentos atuais, e a seed nao reproduz o banco\n"
            "analisado no TCC (359 de 360 lancamentos). Nada foi alterado.\n"
            "Use este script apenas em uma instalacao nova, sem o banco. Para\n"
            "regerar mesmo assim, rode: python scripts/gerar_dados.py --forcar"
        )
    # Gera os lancamentos e em seguida confere a coerencia do que foi gravado.
    gerar_dados()
    validar_dados()
