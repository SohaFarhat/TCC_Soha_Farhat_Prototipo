"""
analise_quantitativa.py
Tabelas descritivas do HISTORICO (95 consultas) e da RODADA COMPLEMENTAR,
sempre em conjuntos separados, e metricas de recuperacao nos gabaritos.

Somente leitura: o banco historico e aberto em modo read-only.

Executar na raiz do projeto:
    python scripts/analise_quantitativa.py
    python scripts/analise_quantitativa.py --rodada dados/evidencias/rodada_complementar_AAAAMMDD_HHMMSS
    python scripts/analise_quantitativa.py --sem-recuperacao   # pula a parte que carrega o indice

Saida: dados/analise/analise_<data>.json e .md
"""

import argparse
import json
import sqlite3
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

# Raiz do projeto (pasta acima de scripts/); entra no sys.path para permitir
# "from app import ..." quando o script e executado direto pela linha de comando.
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

# Nomes das seis colunas de nota da tabela avaliacoes, na ordem em que sao resumidas.
CRITERIOS = ["aderencia_dados", "consistencia", "clareza", "rastreabilidade",
             "utilidade_educativa", "ausencia_alucinacao"]


# Estatistica descritiva usada em todas as tabelas: n, media, mediana, minimo e maximo.
# Valores None (campo vazio no banco) sao descartados; lista vazia devolve so n = 0, pois
# statistics.mean falharia sem valores. Arredonda em 3 casas.
def resumo_numerico(valores):
    valores = [v for v in valores if v is not None]
    if not valores:
        return {"n": 0}
    # media = soma / n; mediana = valor central da lista ordenada (media dos dois centrais
    # quando n e par).
    return {"n": len(valores), "media": round(statistics.mean(valores), 3),
            "mediana": round(statistics.median(valores), 3),
            "minimo": round(min(valores), 3), "maximo": round(max(valores), 3)}


# --------------------------------------------------------------- historico
# Tabelas do recorte historico (95 consultas): caracterizacao, tempos de resposta
# (Tabela 11 do TCC) e resumo das avaliacoes registradas.
def analisar_historico(caminho_banco):
    # Abre o banco em modo somente leitura (URI mode=ro): a analise nao pode alterar o
    # historico que ela descreve. row_factory=Row permite acessar as colunas pelo nome.
    con = sqlite3.connect(f"file:{caminho_banco}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    # Consultas em ordem de id (a primeira e a ultima definem intervalo e periodo) e
    # avaliacoes indexadas pelo id da consulta avaliada, para cruzar as duas tabelas.
    consultas = [dict(r) for r in con.execute("SELECT * FROM consultas ORDER BY id")]
    avaliacoes = {r["consulta_id"]: dict(r) for r in con.execute("SELECT * FROM avaliacoes")}

    # Criterio de "consulta concluida" usado no segundo grupo de tempos da Tabela 11.
    def sucesso_ollama(c):
        # Representacao de sucesso no historico: provedor real, sem mensagem de erro
        # e com resposta nao vazia (o historico nao registra 'origem_resposta').
        return (c["llm_provedor"] == "ollama" and not (c["erro"] or "").strip()
                and bool((c["resposta"] or "").strip()))

    # Tres grupos: com erro registrado, respondidas pela contingencia simulada (provedor
    # "mock...") e concluidas pelo Ollama. O "or ''" trata campos NULL como texto vazio.
    falhas = [c for c in consultas if (c["erro"] or "").strip()]
    contingencias = [c for c in consultas if (c["llm_provedor"] or "").startswith("mock")]
    sucesso = [c for c in consultas if sucesso_ollama(c)]

    # Caracterizacao do recorte: contagens por perfil, tipo e provedor, erros e avaliacoes.
    caracterizacao = {
        "total_consultas": len(consultas),
        # Ausentes = inteiros entre o menor e o maior id que nao aparecem no banco; documenta
        # se ha lacunas na numeracao do recorte.
        "ids": {"menor": consultas[0]["id"], "maior": consultas[-1]["id"],
                "ausentes_no_intervalo": sorted(set(range(consultas[0]["id"], consultas[-1]["id"] + 1))
                                                - {c["id"] for c in consultas})},
        "periodo_dos_registros": [consultas[0]["data_hora"], consultas[-1]["data_hora"]],
        "por_perfil": dict(Counter(c["perfil_id"] for c in consultas)),
        # most_common() ordena os tipos de consulta do mais ao menos frequente.
        "por_tipo": dict(Counter(c["tipo_consulta"] for c in consultas).most_common()),
        "por_provedor": dict(Counter(c["llm_provedor"] for c in consultas)),
        "com_erro": len(falhas), "contingencias_mock": len(contingencias),
        "com_avaliacao": sum(c["id"] in avaliacoes for c in consultas),
        # Total de linhas de chunks_recuperados (trechos gravados junto com cada consulta).
        "trechos_registrados": con.execute("SELECT COUNT(*) FROM chunks_recuperados").fetchone()[0],
        # Detalhe das consultas com erro; a mensagem e cortada em 90 caracteres.
        "erros": [{"id": c["id"], "provedor": c["llm_provedor"], "erro": c["erro"][:90],
                   "tempo_s": c["tempo_resposta"]} for c in falhas],
    }

    # Tabela 11: resumo de tempo_resposta (segundos) de todas as consultas e so das
    # concluidas pelo Ollama; os ids excluidos e as falhas sao listados para conferencia.
    latencia = {
        "unidade": "segundos",
        "medicao": "do início do processamento da pergunta até a composição da resposta, antes da gravação do log",
        "todas": resumo_numerico([c["tempo_resposta"] for c in consultas]),
        "ollama_concluidas": resumo_numerico([c["tempo_resposta"] for c in sucesso]),
        "criterio_concluida": "provedor ollama, campo erro vazio e resposta não vazia",
        "excluidas_de_ollama_concluidas": [c["id"] for c in consultas if not sucesso_ollama(c)],
        "falhas": [{"id": c["id"], "tempo_s": c["tempo_resposta"]} for c in falhas],
        # Mesmo resumo separado por tipo de consulta, so com as concluidas.
        "por_tipo_ollama_concluidas": {
            tipo: resumo_numerico([c["tempo_resposta"] for c in sucesso if c["tipo_consulta"] == tipo])
            for tipo in sorted({c["tipo_consulta"] for c in sucesso})},
        # Declara que o tempo de carga do modelo (1a chamada) nao pode ser isolado no historico.
        "primeira_chamada": "não separada: o histórico não registra carregamento do modelo",
    }

    # Avaliacoes historicas: resumo de cada criterio (inteiros de 1 a 5), da media registrada
    # e das falhas graves (texto vazio conta como "(sem falha grave)").
    avs = list(avaliacoes.values())
    tipos = {c["id"]: c["tipo_consulta"] for c in consultas}
    falhas_graves = Counter((a["falha_grave"] or "").strip() or "(sem falha grave)" for a in avs)
    av = {
        "registros": len(avs),
        "escala": "inteiros de 1 a 5 (restrição CHECK da tabela avaliacoes)",
        # Conta as observacoes que dizem "Avaliacao por IA", para declarar a origem das notas.
        "procedencia": (f"{sum('Avaliação por IA' in (a['observacao'] or '') for a in avs)} de {len(avs)} "
                        "observações registram 'Avaliação por IA'; a tabela não identifica avaliador humano"),
        "criterios": {k: resumo_numerico([a[k] for a in avs]) for k in CRITERIOS},
        "media_registrada": resumo_numerico([a["media"] for a in avs]),
        "falha_grave": dict(falhas_graves),
        # Media registrada por tipo de consulta. O "for lista in [[...]]" calcula a lista uma
        # vez dentro da comprehension e a reutiliza em "n" e na media.
        "por_tipo_de_consulta": {
            tipo: {"n": len(lista), "media_registrada": resumo_numerico(lista)["media"]}
            for tipo in sorted({tipos[a["consulta_id"]] for a in avs})
            for lista in [[a["media"] for a in avs if tipos[a["consulta_id"]] == tipo]]},
    }
    con.close()
    return {"caracterizacao": caracterizacao, "latencia": latencia, "avaliacoes": av}


# -------------------------------------------------------------- rodada
# Rodada complementar (opcional): le os JSON gravados pela rodada e os resume em separado
# do historico, para que os dois conjuntos nao se misturem. So roda se a pasta existir.
def analisar_rodada(pasta):
    dados = json.loads((pasta / "resultados.json").read_text(encoding="utf-8"))
    config = json.loads((pasta / "configuracao_rodada.json").read_text(encoding="utf-8"))
    casos = dados["casos"]
    # Separa as 18 consultas da rodada principal das verificacoes pontuais da mesma rodada.
    principal = [c for c in casos if c["conjunto"] == "rodada de 18"]
    pontuais = [c for c in casos if c["conjunto"] != "rodada de 18"]

    # Contagens por situacao, pelos julgamentos de valores e de significado, e casos com erro.
    def tabela(lista):
        return {"n": len(lista),
                "por_situacao": dict(Counter(c["situacao"] for c in lista)),
                "valores": dict(Counter(c["valores"] for c in lista)),
                "significado": dict(Counter(c["significado"] for c in lista)),
                "com_erro": sum(bool(c["erro"]) for c in lista)}

    # Casos em que o LLM concluiu a resposta (os demais incluem respostas fixas, sem LLM).
    com_llm = [c for c in principal if c["situacao"].startswith("LLM concluído")]
    return {
        "rodada": dados["rodada"], "executada_em": config["executada_em"],
        "banco_historico_inalterado": config["banco_de_origem_inalterado"],
        "rodada_de_18": tabela(principal), "verificacoes_pontuais": tabela(pontuais),
        "latencia": {
            "unidade": "segundos", "medicao": config["medicao_do_tempo"],
            "rodada_de_18_todas": resumo_numerico([c["tempo_resposta_s"] for c in principal]),
            # A 1a chamada do processo e informada a parte e excluida deste resumo e
            # do llm_concluido: ela inclui o carregamento dos modelos.
            "rodada_de_18_sem_primeira_chamada": resumo_numerico(
                [c["tempo_resposta_s"] for c in principal if not c["primeira_chamada_do_processo"]]),
            "primeira_chamada_s": next((c["tempo_resposta_s"] for c in casos
                                        if c["primeira_chamada_do_processo"]), None),
            "llm_concluido": resumo_numerico([c["tempo_resposta_s"] for c in com_llm
                                              if not c["primeira_chamada_do_processo"]]),
            "resposta_fixa_sem_llm": resumo_numerico([c["tempo_resposta_s"] for c in principal
                                                      if c["situacao"].startswith("resposta fixa")]),
            "modelos_carregados_antes": config["llm"]["modelos_carregados_antes_da_rodada"],
        },
    }


# ------------------------------------------------------------ recuperacao
# Metricas de recuperacao (Tabela 10) num gabarito: para cada pergunta roda a busca atual
# da aplicacao e compara o ranking com os trechos marcados como relevantes.
def avaliar_gabarito(caminho, top_k=5):
    # Importacao tardia: so a parte de recuperacao precisa do rag e do indice
    # (pulada com --sem-recuperacao).
    from app import rag
    dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    gabarito = dados["gabarito"]
    # Aceita os dois formatos de gabarito: dicionario {id: item} ou lista de itens com "id".
    itens = gabarito.items() if isinstance(gabarito, dict) else [(g["id"], g) for g in gabarito]
    linhas = []
    for ident, item in itens:
        # Conjunto dos chunk_ids relevantes; o nome do campo varia entre os arquivos de gabarito.
        relevantes = set(item.get("chunks_relevantes") or item.get("relevantes") or [])
        # Ranking final devolvido pela aplicacao (top_k trechos ja fundidos por RRF), sem
        # reordenar pela similaridade de cosseno.
        ranking = [t["chunk_id"] for t in rag.recuperar_trechos(item["pergunta"], top_k)]  # ordem final (RRF)
        # primeira = posicao (a partir de 1) do primeiro trecho relevante, ou None se nenhum
        # aparece no top-k; acertos = quantos dos top_k recuperados sao relevantes.
        primeira = next((i + 1 for i, cid in enumerate(ranking) if cid in relevantes), None)
        acertos = sum(cid in relevantes for cid in ranking)
        # Por pergunta: hit@1 = 1 se o 1o trecho e relevante; hit@k = 1 se algum relevante esta
        # no top-k; rr = 1/primeira (0 se nenhum); precision@k = acertos/k;
        # recall@k = acertos/relevantes (None se a pergunta nao tem relevantes).
        linhas.append({"id": ident, "pergunta": item["pergunta"], "relevantes": len(relevantes),
                       "ranking": ranking, "hit@1": int(primeira == 1), f"hit@{top_k}": int(primeira is not None),
                       "rr": round(1 / primeira, 4) if primeira else 0.0,
                       f"precision@{top_k}": acertos / top_k,
                       f"recall@{top_k}": acertos / len(relevantes) if relevantes else None})
    # Media simples entre as perguntas: media de hit@1 e hit@k = taxa de acerto; media de rr =
    # MRR@k (ex.: (12 + 1/5) / 13 = 0,9385 no gabarito original).
    n = len(linhas)
    media = lambda chave: round(sum(l[chave] for l in linhas) / n, 4)  # noqa: E731
    # Agregados + detalhe por pergunta, para que cada linha possa ser conferida a mao.
    return {"arquivo": str(Path(caminho)), "procedencia": dados.get("procedencia") or dados.get("descricao"),
            "n_perguntas": n, "corte": top_k, "ordem_avaliada": "ranking final da fusão RRF",
            "relevantes_por_pergunta": dict(Counter(l["relevantes"] for l in linhas)),
            "hit@1": media("hit@1"), f"hit@{top_k}": media(f"hit@{top_k}"), f"MRR@{top_k}": media("rr"),
            f"precision@{top_k}": media(f"precision@{top_k}"), f"recall@{top_k}": media(f"recall@{top_k}"),
            "por_pergunta": linhas}


# Secao de recuperacao: configuracao atual do indice e metricas no gabarito original de
# 13 perguntas e, se existir, no gabarito auxiliar de verificacao.
def recuperacao():
    from app import configuracoes, rag
    resultado = {
        "configuracao": rag.informacoes_do_indice(),
        "observacao": ("métricas da configuração ATUAL; o histórico não registra, por consulta, "
                       "a configuração de recuperação usada, por isso não se calculam métricas históricas"),
        # O "**" junta as metricas a declaracao do vies: as mesmas 13 perguntas escolheram a
        # estrategia e a medem.
        "gabarito_original_13": {
            **avaliar_gabarito(configuracoes.PASTA_DADOS / "gabarito_recuperacao.json"),
            "uso_no_ajuste": ("sim: as mesmas 13 perguntas foram usadas para escolher a estratégia "
                              "(docs/verificacao.md), o que tende a favorecer a configuração escolhida")},
    }
    # Gabarito auxiliar de verificacao (provisorio, feito por IA): opcional.
    verificacao = configuracoes.PASTA_DADOS / "gabarito_recuperacao_verificacao_v4.json"
    # Trecho opcional: sem o arquivo, a secao e simplesmente omitida.
    if verificacao.exists():
        resultado["gabarito_verificacao_12"] = {
            **avaliar_gabarito(verificacao),
            "uso_no_ajuste": "não; perguntas e rótulos escritos por IA, sem revisão humana (provisório)"}
    return resultado


# ------------------------------------------------------------------- saida
# Converte o resultado num relatorio Markdown com as tabelas no formato do TCC.
def markdown(r):
    h, la, av = r["historico"]["caracterizacao"], r["historico"]["latencia"], r["historico"]["avaliacoes"]
    # Formata um resumo_numerico como "n | media | mediana | min | max" (2 casas);
    # conjunto vazio vira tracos.
    fmt = lambda d: (f"{d['n']} | {d['media']:.2f} | {d['mediana']:.2f} | {d['minimo']:.2f} | {d['maximo']:.2f}"  # noqa: E731
                     if d.get("n") else "0 | – | – | – | –")
    # Secao do historico: caracterizacao, tabela de tempos e tabela das avaliacoes.
    m = [f"# Análise quantitativa ({r['gerado_em']})", "",
         "## Histórico (recorte de 95 consultas)", "",
         f"- Consultas: {h['total_consultas']} (ids {h['ids']['menor']}–{h['ids']['maior']}; "
         f"ausentes: {h['ids']['ausentes_no_intervalo']})",
         f"- Por perfil: {h['por_perfil']}", f"- Por tipo: {h['por_tipo']}",
         f"- Por provedor: {h['por_provedor']}", f"- Com erro: {h['com_erro']}; contingência mock: "
         f"{h['contingencias_mock']}; com avaliação: {h['com_avaliacao']}", "",
         "| Conjunto (s) | n | média | mediana | mín. | máx. |", "|---|---|---|---|---|---|",
         f"| Todas | {fmt(la['todas'])} |", f"| Ollama concluídas | {fmt(la['ollama_concluidas'])} |", "",
         f"Excluídas de 'concluídas': {la['excluidas_de_ollama_concluidas']}", "",
         "### Avaliações históricas", "", f"Procedência: {av['procedencia']}", "",
         "| Critério | n | média | mediana | mín. | máx. |", "|---|---|---|---|---|---|"]
    # Uma linha da tabela por criterio de avaliacao.
    m += [f"| {k} | {fmt(v)} |" for k, v in av["criterios"].items()]
    m += [f"| média registrada | {fmt(av['media_registrada'])} |", "", f"Falha grave: {av['falha_grave']}", ""]
    # Secao da rodada complementar, so se uma rodada foi encontrada (trecho opcional).
    if r.get("rodada"):
        ro = r["rodada"]
        m += [f"## Rodada complementar ({ro['rodada']})", "",
              f"- Rodada de 18: {ro['rodada_de_18']}", f"- Verificações pontuais: {ro['verificacoes_pontuais']}", "",
              "| Conjunto (s) | n | média | mediana | mín. | máx. |", "|---|---|---|---|---|---|",
              f"| 18 consultas | {fmt(ro['latencia']['rodada_de_18_todas'])} |",
              f"| 18 sem a 1ª chamada | {fmt(ro['latencia']['rodada_de_18_sem_primeira_chamada'])} |",
              f"| LLM concluído (sem 1ª chamada) | {fmt(ro['latencia']['llm_concluido'])} |",
              f"| Resposta fixa (sem LLM) | {fmt(ro['latencia']['resposta_fixa_sem_llm'])} |", "",
              f"1ª chamada do processo: {ro['latencia']['primeira_chamada_s']} s; modelos carregados "
              f"antes: {ro['latencia']['modelos_carregados_antes']}", ""]
    # Secao de recuperacao (Tabela 10), ausente quando se usa --sem-recuperacao.
    if r.get("recuperacao"):
        m += ["## Recuperação (configuração atual)", "",
              "| Gabarito | perguntas | hit@1 | hit@5 | MRR@5 | P@5 | R@5 | usado no ajuste |",
              "|---|---|---|---|---|---|---|---|"]
        for nome, g in r["recuperacao"].items():
            # Pula as chaves configuracao/observacao. A ultima coluna fica so com "sim" ou "nao",
            # cortando o texto de uso_no_ajuste antes do primeiro ":" ou ";".
            if nome.startswith("gabarito"):
                m.append(f"| {nome} | {g['n_perguntas']} | {g['hit@1']:.3f} | {g['hit@5']:.3f} | "
                         f"{g['MRR@5']:.3f} | {g['precision@5']:.3f} | {g['recall@5']:.3f} | "
                         f"{g['uso_no_ajuste'].split(':')[0].split(';')[0]} |")
    return "\n".join(m) + "\n"


# Le os argumentos, roda as analises e grava o resultado em JSON e em Markdown.
def main():
    # --banco: banco historico a analisar (padrao dados/financeiro.db); --rodada: pasta de uma
    # rodada complementar; --sem-recuperacao: pula as metricas que exigem indice e modelo.
    leitor = argparse.ArgumentParser()
    leitor.add_argument("--banco", default=str(RAIZ / "dados" / "financeiro.db"))
    leitor.add_argument("--rodada", default=None)
    leitor.add_argument("--sem-recuperacao", action="store_true")
    a = leitor.parse_args()

    # Sem --rodada, usa a rodada mais recente: o nome termina em AAAAMMDD_HHMMSS, entao a ordem
    # alfabetica e cronologica. Sem nenhuma rodada, a secao fica None (pulada).
    rodadas = sorted((RAIZ / "dados" / "evidencias").glob("rodada_complementar_*/resultados.json"))
    pasta_rodada = Path(a.rodada) if a.rodada else (rodadas[-1].parent if rodadas else None)

    # Registra quando e sobre qual banco a analise foi gerada, para rastreabilidade.
    resultado = {"gerado_em": datetime.now().isoformat(timespec="seconds"),
                 "banco_historico": a.banco,
                 "historico": analisar_historico(a.banco),
                 "rodada": analisar_rodada(pasta_rodada) if pasta_rodada else None}
    if not a.sem_recuperacao:
        resultado["recuperacao"] = recuperacao()

    # Grava em dados/analise/ com data e hora no nome, sem sobrescrever analises anteriores;
    # ensure_ascii=False mantem os acentos legiveis no JSON.
    saida = RAIZ / "dados" / "analise"
    saida.mkdir(exist_ok=True)
    nome = f"analise_{datetime.now():%Y%m%d_%H%M%S}"
    (saida / f"{nome}.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    (saida / f"{nome}.md").write_text(markdown(resultado), encoding="utf-8")
    print(markdown(resultado))
    print(f"Arquivos: {saida / nome}.json / .md")


if __name__ == "__main__":
    main()
