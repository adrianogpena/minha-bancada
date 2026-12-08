"""Prefeito de São Paulo. A Câmara não usa SAPL: o SPLegis tem um webservice próprio (https://splegisws.saopaulo.sp.leg.br/ws/ws2.asmx, operações *JSON).

O webservice lista os projetos de cada ano sem dizer quem os enviou; o autor só aparece no resumo de cada projeto. Por isso o coletor consulta o
resumo de cada PL e PLO do ano e guarda os números já vistos (`Visto`), para as próximas execuções olharem só os projetos novos. Situação: em
tramitação, vetado e lei aprovada vêm das listas por promovente; o que não está em nenhuma delas saiu da tramitação.
"""

from concurrent.futures import ThreadPoolExecutor

from coleta.municipal.prefeituras import comum
from nucleo import normalizar

WS = "https://splegisws.saopaulo.sp.leg.br/ws/ws2.asmx"
HOST = "splegisconsulta.saopaulo.sp.leg.br"
UF = "SP"
PREFEITO = "ricardo nunes"  # nome do promovente na lista PromoventesCMSP (tipo EXECUTIVO)
# projetos que o Executivo envia; o código é o "_tipo" do SPLegis, usado no link da consulta pública
TIPOS = {"PL": ("Projeto de Lei", 1), "PLO": ("Emenda à Lei Orgânica", None)}


def ws(c, operacao: str, **params):
    return c.json(f"{WS}/{operacao}", params=params or None, timeout=180)


def chave(x: dict) -> tuple:
    return (x["tipo"], x["numero"], x["ano"])


def link(tipo: str, numero: int, ano: int, cod: int | None) -> str | None:
    """Página do projeto na consulta pública do SPLegis (a busca aceita o tipo, o número e o ano na URL)."""
    return f"https://{HOST}/Pesquisa/IndexDetalhado?tipo={cod}&numero={numero}&ano={ano}" if cod else None


def promovente_id(c) -> int:
    ids = [p["chave"] for p in ws(c, "PromoventesCMSPJSON")
           if (p.get("tipo") or {}).get("nome") == "EXECUTIVO" and p["nome"].lower() == PREFEITO]
    if not ids:
        raise RuntimeError("promovente do prefeito não encontrado")
    return ids[0]


def e_do_prefeito(c, tipo: str, numero: int, ano: int, pid: int) -> bool:
    r = ws(c, "ProjetoResumoJSON", Tipo=tipo, Numero=numero, Ano=ano)
    return any(a.get("Chave") == pid for a in (r or {}).get("Autores") or [])


def enviados_gravados(c, ano: int) -> dict[str, dict]:
    """Projetos do prefeito já gravados no ano (sem os vetos), no formato de `enviados` do arquivo antigo."""
    return {r["id_fonte"]: {"tipo": r["tipo"], "numero": int(r["numero"]), "ano": r["ano"], "dataApresentacao": r.get("data"), "ementa": r.get("ementa")}
            for r in c.armazem.ler(c.CHAVE, "proposicao", ano) if r["casa"] == comum.casa(UF) and r["tipo"] != "VET"}


def vistos_gravados(c, ano: int) -> set[tuple]:
    achados = set()
    for r in c.armazem.ler(c.CHAVE, "visto", ano):
        if r["uf"] == UF:
            tipo, numero, ano_p = r["item"].split("|")
            achados.add((tipo, int(numero), int(ano_p)))
    return achados


def coletar(c) -> None:
    pid = promovente_id(c)
    tramitando = {chave(x) for x in ws(c, "ProjetosEmTramitacaoPorPromoventeJSON", Codigo=pid)}
    vetos = {chave(x): x["veto"]["nome"] for x in ws(c, "ProjetosVetadosPorPromoventeJSON", Codigo=pid)}
    leis = {chave(x["projeto"]): x for x in ws(c, "LeisAprovadasPorPromoventeJSON", Codigo=pid)}
    for ano in range(comum.ANO_INICIAL, c.hoje.year + 1):
        c.checar_prazo()
        if not comum.relida(c, UF, ano):
            continue
        enviados = enviados_gravados(c, ano)
        vistos = vistos_gravados(c, ano)
        projetos = [p for p in ws(c, "ProjetosPorAnoJSON", Ano=ano) if p["tipo"] in TIPOS]
        novos = [p for p in projetos if chave(p) not in vistos]
        with ThreadPoolExecutor(8) as ex:
            do_prefeito = list(ex.map(lambda p: e_do_prefeito(c, p["tipo"], p["numero"], p["ano"], pid), novos))
        for p, sim in zip(novos, do_prefeito, strict=True):
            vistos.add(chave(p))
            if sim:
                enviados[f"{p['tipo']}-{p['numero']}-{p['ano']}"] = {"tipo": p["tipo"], "numero": p["numero"], "ano": p["ano"],
                                                                      "dataApresentacao": normalizar.data_iso(p["data"]), "ementa": p["ementa"].strip()}
        itens = {}
        for mid, m in enviados.items():
            k = (m["tipo"], m["numero"], m["ano"])
            td, cod = TIPOS[m["tipo"]]
            lei = leis.get(k)
            if lei:
                publicada = normalizar.data_iso(lei.get("publicacao"))
                sit = f"Virou lei (Lei {lei['numero']:,}".replace(",", ".") + (f", publicada em {publicada})" if publicada else ")")
            elif k in tramitando:
                sit = "Em tramitação"
            elif k in vetos:
                sit = vetos[k]
            else:
                sit = "Fora de tramitação (arquivado, retirado ou rejeitado)"
            itens[mid] = {"tipo": m["tipo"], "tipoDescricao": td, "numero": m["numero"], "ano": m["ano"],
                          "dataApresentacao": m["dataApresentacao"], "ementa": m["ementa"], "situacao": sit,
                          "emTramitacao": k in tramitando, "linkTexto": link(m["tipo"], m["numero"], m["ano"], cod)}
            if k in vetos:
                itens[f"VET-{mid}"] = {**itens[mid], "tipo": "VET", "tipoDescricao": vetos[k], "situacao": f"{vetos[k]} do prefeito"}
        marcas = [comum.Visto(fonte_id=comum.F_SP_PROJETOS, id_fonte=f"{ano}|{t}|{n}|{a}", ano=ano, uf=UF, item=f"{t}|{n}|{a}", dia=c.hoje.isoformat())
                  for t, n, a in sorted(vistos)]
        comum.gravar_ano(c, UF, ano, HOST, itens, lambda k, m: f"https://{HOST}", extras=marcas)
