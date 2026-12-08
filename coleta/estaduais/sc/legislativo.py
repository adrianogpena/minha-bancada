"""Deputados, presença em sessões, proposições e movimentos da Assembleia de Santa Catarina (Alesc).

Porte de `scripts/coletar_estadual_sc.py`. Fontes: a tabela de subsídios do portal da transparência (deputados em exercício, nome civil), o e-Legis
(`portalelegis.alesc.sc.gov.br`: sessões plenárias com a presença e o processo legislativo) e os eleitos de 2022 do TSE (nome de urna, partido, e-mail).

Não coletado: votações (as sessões amostradas só têm votação simbólica), presença em comissões, normas com autoria (a busca de leis não exporta; a autoria vem da proposição).

Etapas:
- `deputados`: a lista da tabela de subsídios; o nome civil casa com o do TSE por palavras (comparação do núcleo).
- `presença`: lê a lista de sessões da mais nova para a mais antiga e só a presença das sessões "Realizada" ainda não guardadas; para na primeira anterior a fev/2023.
- `proposições`: ano sem arquivo, leitura inteira; os demais, incremental pela data de abertura (desde a coleta anterior, com folga de um dia) e, um ano por
  coleta, releitura inteira quando a última passou de `RENOVAR_COMPLETA_DIAS` (a situação muda sem mudar a data de abertura). Ano encerrado não é relido.
  De autoria do governador, vão com origem "governo".
- `movimentos das proposições`: linha do tempo de cada proposição de deputado, nunca lida primeiro; as do ano corrente, releitura escalonada de 14 a 27 dias.
"""

import re
import zlib
from datetime import date, timedelta

from coleta.base import PrazoEsgotado
from coleta.estaduais.sc import comum
from coleta.estaduais.sc.comum import (
    DEPUTADOS_URL, ELEGIS, PRIMEIRO_ANO, PROPOSICOES_URL, SESSOES_URL, TIMEOUT, UF, limpar)
from nucleo import normalizar

FOLGA_DIAS = 1
RENOVAR_MOVIMENTOS_DIAS = 14   # movimentos do ano corrente: releitura escalonada de 14 a 27 dias por proposição
MAX_MOVIMENTOS = 400   # leituras de página por execução; a primeira carga termina em alguns dias


# ---------------------------------------------------------------- deputados

def parse_deputados(html: str) -> list[dict]:
    """[{nomeCivil, idContracheque}] da tabela de subsídios."""
    achados = []
    for nome, ident in re.findall(r'<td class="fw-semibold">(.*?)</td>.*?/deputados/contracheque/(\d+)\?', html, re.S):
        achados.append({"nomeCivil": limpar(nome), "idContracheque": ident})
    return achados


def montar_deputados(lista: list[dict], eleitos: list[dict]) -> list[dict]:
    """`deputados.json` antigo. `eleitos`: os do TSE no formato de `coletor.deputados_do_tse` (id = sequencial, nome = urna). O nome civil da fonte casa com o do TSE
    por palavras (regra de SC do núcleo; `registrar=False` a deixa fora de `ligacoes.json`, que só aponta para deputados da Assembleia)."""
    from nucleo import identidades   # aqui dentro: o módulo é carregado só quando o coletor liga nomes

    ligados = identidades.ligar_nomes([d["nomeCivil"] for d in lista], eleitos, UF, registrar=False)
    por_id = {str(e["id"]): e for e in eleitos}
    saida = []
    for d in lista:
        e = por_id.get(str(ligados.get(d["nomeCivil"])))
        saida.append({"id": d["idContracheque"], "nome": e["nome"] if e else d["nomeCivil"].title(),
                      "nomeCivil": e.get("nomeCivil") or e["nome"] if e else d["nomeCivil"].title(), "nomeFonte": d["nomeCivil"].title(), "foto": None,
                      "email": comum.email(e.get("email")) if e else None, "titular": True, "partido": comum.sigla_partido(e.get("partido")) if e else None,
                      "fonte": DEPUTADOS_URL})
    return sorted(saida, key=lambda d: normalizar.sem_acento(d["nome"]))


def deputados(c) -> None:
    lista = parse_deputados(c.get(DEPUTADOS_URL, timeout=TIMEOUT).text)
    if not lista:
        c.avisar("SC: nenhum deputado na página de subsídios; mantém a lista anterior")
        return
    montados = montar_deputados(lista, c.deputados_do_tse(UF))
    c.substituir("parlamentar", None, [comum.parlamentar(d, n) for n, d in enumerate(montados)])
    print(f"SC: {len(montados)} deputados")


def com_deputados(c, rotulo: str) -> list[dict] | None:
    lista = comum.deputados(c)
    if not lista:
        c.avisar(f"SC: {rotulo}: sem deputados gravados (etapa deputados)")
        return None
    return lista


# ---------------------------------------------------------------- presença em sessões (e-Legis)

def parse_sessoes(html: str) -> list[dict]:
    """[{codigo, titulo, data (AAAA-MM-DD), situacao}] de uma página da lista de sessões plenárias."""
    sessoes = []
    for bloco in html.split('<div class="card card-alesc mb-4">')[1:]:
        codigo = re.search(r"/sessoes-plenarias/(\w+)/presenca", bloco)
        titulo = re.search(r'<h4 class="mb-1">(.*?)</h4>', bloco, re.S)
        data = re.search(r"(\d\d/\d\d/\d{4})\s*·", bloco)
        situacao = re.search(r'</i>\s*([^<]+)</span>\s*</div>\s*</div>\s*</div>', bloco)
        if codigo and titulo and data:
            sessoes.append({"codigo": codigo.group(1), "titulo": limpar(titulo.group(1)), "data": normalizar.data_br_iso(data.group(1)),
                            "situacao": limpar(situacao.group(1)) if situacao else None})
    return sessoes


def total_paginas(html: str) -> int:
    paginas = [int(n) for n in re.findall(r"/sessoes-plenarias\?page=(\d+)", html)]
    return max(paginas) if paginas else 1


def parse_presenca(html: str) -> dict:
    """{nome: situação} da tabela de presença de uma sessão."""
    return {limpar(n): limpar(s) for n, s in re.findall(r"<tr>\s*<td>(.*?)</td>\s*<td>(.*?)</td>\s*</tr>", html, re.S) if limpar(n)}


def tipo_presenca(situacao: str) -> str:
    s = normalizar.sem_acento(situacao)
    if s.startswith("presente"):
        return "presente"
    if "justific" in s or "licen" in s:
        return "licenca"
    return "ausente"


def itens_presenca(sessoes: dict, deputados: list[dict], ligar) -> list[dict]:
    """Soma por deputado e mês as sessões lidas: {codigo: {data, presencas:{nome: situação}}}. `ligar(nomes, deputados)` = `Coletor.ligar`."""
    sessoes = {c: s for c, s in sessoes.items() if s["presencas"]}
    nomes = sorted({n for s in sessoes.values() for n in s["presencas"]})
    ligados = ligar(nomes, deputados)
    totais: dict = {}
    sessoes_mes: dict = {}
    for s in sessoes.values():
        periodo = s["data"][:7]
        sessoes_mes[periodo] = sessoes_mes.get(periodo, 0) + 1
        for nome, situacao in s["presencas"].items():
            if nome not in ligados:
                continue
            t = totais.setdefault((ligados[nome], periodo), {"presente": 0, "ausente": 0, "licenca": 0})
            t[tipo_presenca(situacao)] += 1
    return [{"idDeputado": did, "periodo": periodo, **t, "totalSessoes": sessoes_mes[periodo], "fonte": SESSOES_URL}
            for (did, periodo), t in sorted(totais.items(), key=lambda x: (x[0][1], str(x[0][0])))]


def presenca(c) -> None:
    lista = com_deputados(c, "presença")
    if lista is None:
        return
    sessoes = comum.sessoes_gravadas(c.armazem)
    limite = f"{PRIMEIRO_ANO}-02-01"
    pagina, ultima, parar = 1, 1, False
    novas = {}
    while pagina <= ultima and not parar:
        html = c.get(SESSOES_URL, params={"page": pagina}, timeout=TIMEOUT).text
        ultima = total_paginas(html)
        for sessao in parse_sessoes(html):
            if sessao["data"] < limite:
                parar = True
                continue
            if sessao["situacao"] != "Realizada" or sessao["codigo"] in sessoes:
                continue
            presencas = parse_presenca(c.get(f"{SESSOES_URL}/{sessao['codigo']}/presenca", timeout=TIMEOUT).text)
            sessoes[sessao["codigo"]] = novas[sessao["codigo"]] = {"data": sessao["data"], "titulo": sessao["titulo"], "presencas": presencas}
        pagina += 1
    itens = itens_presenca(sessoes, lista, c.ligar)
    c.gravar(comum.sessao(codigo, s) for codigo, s in novas.items())
    por_ano: dict = {a: [] for a in c.armazem.anos(c.CHAVE, "presenca")}
    for p in comum.presencas(itens):
        por_ano.setdefault(p.ano, []).append(p)
    for ano, registros in por_ano.items():
        c.substituir("presenca", ano, registros)
    c.gravar([comum.coleta_arquivo("presenca", None, c.hoje)])
    print(f"SC: presença {len(sessoes)} sessões")


# ---------------------------------------------------------------- proposições

def proposicoes_da_pagina(html: str) -> list[dict]:
    """Cards da lista: código (id da fonte, 5 caracteres), "PL./0667/2026", ementa, entrada, autores e situação."""
    itens = []
    for card in html.split('<div class="card card-alesc')[1:]:
        m = re.search(r'<a href="/proposicoes/(\w+)">\s*([A-Za-z]+)\.?/(\d+)/(\d{4})\s*</a>', card)
        if not m:
            continue
        ementa = re.search(r'<p class="mb-1 fst-italic"[^>]*>(.*?)</p>', card, re.S)
        campo = lambda rotulo: re.search(rf'fw-bold[^"]*">\s*{rotulo}\s*</div>\s*<div class="col-lg-10">(.*?)</div>', card, re.S)  # noqa: E731
        autoria, entrada, situacao = campo("Autoria"), campo("Entrada"), campo("Situa\\S+o atual")
        itens.append({"codigo": m.group(1), "tipo": m.group(2).upper(), "numero": int(m.group(3)), "ano": int(m.group(4)),
                      "ementa": limpar(ementa.group(1)) if ementa else "", "dataApresentacao": normalizar.data_br_iso(limpar(entrada.group(1))) if entrada else None,
                      "autores": [limpar(a) for a in re.findall(r"<li>(.*?)</li>", autoria.group(1), re.S)] if autoria else [],
                      "situacao": limpar(situacao.group(1)) if situacao else None})
    return itens


def total_proposicoes(html: str) -> int:
    m = re.search(r"Exibindo\s+[\d.]+\s*-\s*[\d.]+\s+de\s+([\d.]+)", html)
    return int(m.group(1).replace(".", "")) if m else 0


def ler_proposicoes(c, ano: int, inicio: str | None = None) -> list[dict]:
    """Proposições abertas no ano (ou só a partir de `inicio`), página a página. O parâmetro `ano` da página não filtra: o ano
    sai da janela de datas de abertura."""
    filtros = {"arquivados": 1, "inicio": inicio or f"{ano}-01-01", "fim": f"{ano}-12-31"}
    lidas, pagina = [], 1
    while True:
        html = c.get(PROPOSICOES_URL, params={**filtros, "page": pagina}, timeout=TIMEOUT).text
        achadas = proposicoes_da_pagina(html)
        lidas += achadas
        if not achadas or len(lidas) >= total_proposicoes(html):
            return lidas
        pagina += 1


def autor_deputado(nome: str) -> str | None:
    """"Deputado Jerry Comper" -> "Jerry Comper"; governador, comissões e Mesa -> None."""
    m = re.match(r"^\s*Deputad[oa]\s+(.+)$", nome or "", re.I)
    return m.group(1).strip() if m else None


def do_governador(p: dict) -> bool:
    return any(re.search(r"governador", a, re.I) for a in p["autores"])


def separar_proposicoes(lidas: list[dict], deputados: list[dict], ligar) -> tuple[dict, dict]:
    """({chave: matéria de deputado}, {chave: matéria do governador}) no formato de materias_/governo_<ano>.json. `ligar` = `Coletor.ligar`."""
    ligacao = ligar(sorted({n for p in lidas for a in p["autores"] if (n := autor_deputado(a))}), deputados)
    materias, governo = {}, {}
    for p in lidas:
        chave = f"{p['tipo']}-{p['numero']}-{p['ano']}"
        base = {"tipo": p["tipo"], "numero": p["numero"], "ano": p["ano"], "dataApresentacao": p["dataApresentacao"], "ementa": p["ementa"],
                "situacao": p["situacao"], "idFonte": p["codigo"], "linkTexto": f"{ELEGIS}/proposicoes/{p['codigo']}/documentos",
                "fonte": f"{ELEGIS}/proposicoes/{p['codigo']}"}
        ids = sorted({ligacao[n] for a in p["autores"] if (n := autor_deputado(a)) in ligacao})
        if ids:
            materias[chave] = {**base, "idsAutores": ids, "idsDeputados": ids}
        elif do_governador(p):
            governo[chave] = {**base, "tipoDescricao": p["tipo"]}
    return materias, governo


def proposicoes(c) -> None:
    """Ano sem arquivo: leitura inteira. Os demais: incremental pela data de abertura (desde a coleta anterior, com folga) e, um ano
    por coleta, releitura inteira quando a última passou de `RENOVAR_COMPLETA_DIAS` (a situação muda sem mudar a data de abertura)."""
    lista = com_deputados(c, "proposições")
    if lista is None:
        return
    hoje, agora = c.hoje, c.hoje.isoformat()

    def idade(env):
        return (hoje - date.fromisoformat(env["completa_em"])).days if env.get("completa_em") else 10 ** 6

    anos = range(PRIMEIRO_ANO, hoje.year + 1)
    envs = {ano: comum.coleta_lida(c, "materias", ano) or {} for ano in anos}
    vencidos = sorted((a for a in anos if envs[a] and idade(envs[a]) >= c.RENOVAR_COMPLETA_DIAS), key=lambda a: idade(envs[a]), reverse=True)
    completa_hoje = vencidos[:1]
    for ano in anos:
        env = envs[ano]
        completa = not env or ano in completa_hoje
        if not completa and comum.encerrado(c, "materias", ano):
            continue
        inicio = None if completa else (date.fromisoformat(env["coletado_em"]) - timedelta(days=FOLGA_DIAS)).isoformat()
        antigas, antigo_governo, antigas_vistas = comum.materias_do_ano(c, ano)
        materias, governo = separar_proposicoes(ler_proposicoes(c, ano, inicio), lista, c.ligar)
        if completa and not materias and antigas:
            raise RuntimeError(f"proposições {ano}: lista vazia; mantém o arquivo anterior")
        if not completa:
            materias = {**antigas, **materias}
            governo = {**antigo_governo, **governo}
        for chave, m in materias.items():
            if chave in antigas and antigas[chave].get("movimentos") and "movimentos" not in m:
                m["movimentos"] = antigas[chave]["movimentos"]
        vistas = {k: d for k, d in antigas_vistas.items() if k in materias}
        comum.gravar_materias(c, ano, materias, vistas)
        comum.gravar_governo(c, ano, governo)
        c.gravar([comum.coleta_arquivo("materias", ano, agora, agora if completa else env.get("completa_em")), comum.coleta_arquivo("governo", ano, agora)])
        print(f"SC: {ano} proposições de deputados {len(materias)}, do governador {len(governo)}{' (completa)' if completa else ''}")


def parse_movimentos(html: str) -> list[dict]:
    """Linha do tempo da página da proposição: [{data, texto, orgao?}] em ordem cronológica; órgão = setor de destino."""
    movimentos = []
    for item in html.split('<li class="timeline-item')[1:]:
        item = item.split("</li>")[0]
        texto = re.search(r'<p class="mb-1 fw-bold">(.*?)</p>', item, re.S)
        data = re.search(r"<small>\s*(\d\d/\d\d/\d{4})\s*</small>", item)
        setores = [limpar(x) for x in re.findall(r'<small class="text-center">(.*?)</small>', item, re.S)]
        if not texto or not data:
            continue
        movimento = {"data": normalizar.data_br_iso(data.group(1)), "texto": limpar(texto.group(1))}
        if setores and setores[-1]:
            movimento["orgao"] = setores[-1]
        movimentos.append(movimento)
    return sorted(movimentos, key=lambda m: m["data"] or "")


def precisa_movimentos(chave: str, ano: int, vistas: dict, hoje: date) -> bool:
    if chave not in vistas:
        return True
    prazo = RENOVAR_MOVIMENTOS_DIAS + zlib.crc32(chave.encode()) % 14
    return ano >= hoje.year and (hoje - date.fromisoformat(vistas[chave])).days >= prazo


def movimentos(c) -> None:
    """Uma leitura da página de cada proposição de deputado: nunca lida primeiro; as do ano corrente, releitura escalonada."""
    hoje, agora = c.hoje, c.hoje.isoformat()
    lidas = 0
    for ano in range(hoje.year, PRIMEIRO_ANO - 1, -1):
        materias, _, vistas = comum.materias_do_ano(c, ano)
        mudou, esgotado = False, False
        for chave, m in materias.items():
            if lidas >= MAX_MOVIMENTOS:
                break
            if not precisa_movimentos(chave, ano, vistas, hoje):
                continue
            try:
                achados = parse_movimentos(c.get(f"{ELEGIS}/proposicoes/{m['idFonte']}", timeout=TIMEOUT).text)
            except PrazoEsgotado:
                esgotado = True
                break
            except Exception as e:  # noqa: BLE001
                c.avisar(f"SC: movimentos de {chave}: {e}")
                continue
            lidas += 1
            vistas[chave] = agora
            mudou = True
            if achados:
                m["movimentos"] = achados
        if mudou:
            comum.gravar_materias(c, ano, materias, vistas)
        if esgotado:
            print(f"SC: movimentos lidos de {lidas} proposições")
            raise PrazoEsgotado("prazo esgotado nos movimentos das proposições")
    print(f"SC: movimentos lidos de {lidas} proposições")


def etapas(c) -> list:
    return [("deputados", lambda: deputados(c)), ("presença", lambda: presenca(c)), ("proposições", lambda: proposicoes(c)),
            ("movimentos das proposições", lambda: movimentos(c))]


# ---------------------------------------------------------------- contratos da fonte

def _coletor():
    from coleta.estaduais.sc import Coletor

    return Coletor()


def _contrato_deputados(ctx):
    html = _coletor().get(DEPUTADOS_URL, timeout=TIMEOUT).text
    i = html.index('<table class="table table-hover align-middle">')
    linhas = re.findall(r"<tr>\s*<td class=\"fw-semibold\">.*?</tr>", html[i:], re.S)
    return {"html": "<table>" + "".join(linhas[:2]) + "</table>"}


def _conferir_deputados(registro):
    lista = parse_deputados(registro["html"])
    falhas = [] if lista else ["tabela de deputados sem linhas"]
    return falhas + [f"deputado sem {k}" for d in lista for k, v in d.items() if not v], []


def _contrato_sessoes(ctx):
    c = _coletor()
    html = c.get(SESSOES_URL, timeout=TIMEOUT).text
    sessoes = parse_sessoes(html)
    pagina = ""
    for sessao in (x for x in sessoes if x["situacao"] == "Realizada"):
        pagina = c.get(f"{SESSOES_URL}/{sessao['codigo']}/presenca", timeout=TIMEOUT).text
        if parse_presenca(pagina):
            break
    inicio = html.index('<div class="card card-alesc mb-4">')
    fim = html.index('<div class="card card-alesc mb-4">', html.index('<div class="card card-alesc mb-4">', inicio + 10) + 10)
    tabela = pagina[re.search(r"<table[^>]*>", pagina).start():]
    linhas = re.findall(r"<tr>\s*<td>.*?</tr>", tabela, re.S)
    return {"lista": html[inicio:fim], "total": total_paginas(html), "presenca": "<table>" + "".join(linhas[:3]) + "</table>"}


def _conferir_sessoes(registro):
    sessoes = parse_sessoes(registro["lista"])
    falhas = [] if sessoes else ["lista de sessões plenárias vazia"]
    falhas += ["sessão sem data ou situação" for x in sessoes if not x["data"] or not x["situacao"]]
    if not parse_presenca(registro["presenca"]):
        falhas.append("página de presença sem linhas")
    return falhas, []


def _contrato_movimentos(ctx):
    c = _coletor()
    for p in ler_proposicoes(c, date.today().year)[:10]:
        html = c.get(f"{ELEGIS}/proposicoes/{p['codigo']}", timeout=TIMEOUT).text
        if "timeline-item" in html:
            i = html.index('<ul class="timeline">')
            return {"html": html[i: html.index("</ul>", i) + 5]}
    raise RuntimeError("nenhuma proposição com linha do tempo")


def _conferir_movimentos(registro):
    achados = parse_movimentos(registro["html"])
    falhas = [] if achados else ["linha do tempo sem movimentos"]
    return falhas + ["movimento sem data ou texto" for m in achados if not m["data"] or not m["texto"]], []


CONTRATOS_LEGISLATIVO = [
    {"nome": "estadual_sc_deputados", "fonte": DEPUTADOS_URL, "buscar": _contrato_deputados, "html": _conferir_deputados},
    {"nome": "estadual_sc_sessoes", "fonte": SESSOES_URL, "buscar": _contrato_sessoes, "html": _conferir_sessoes},
    {"nome": "estadual_sc_movimentos", "fonte": f"{ELEGIS}/proposicoes/<codigo>", "buscar": _contrato_movimentos, "html": _conferir_movimentos},
]
