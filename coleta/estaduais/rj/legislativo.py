"""Parte legislativa da Assembleia do Rio de Janeiro (ALERJ): presença, normas, proposições, pautas e atas.

Porte de `scripts/coletar_estadual_rj.py` (as funções de presença, normas, proposições e pautas). A lista de deputados vem dos eleitos de 2022 do
TSE (`coletor.deputados_do_tse("RJ")`, coletor `tse-eleitos`); a etapa `deputados` grava `parlamentar` (`deputados.json` antigo, derivado do TSE). Voto nominal, tramitação e votações a
fonte não publica (a Ordem do Dia traz só a pauta). O servidor `alerjln1.alerj.rj.gov.br` (Lotus Domino) derruba a conexão em sequência rápida:
a pausa de 2 s vem de `fontes/estaduais-rj.yaml` e `comum.pegar` repete depois de uma queda. O Domino não pagina (só os 15 mais novos de cada
lista): a busca de texto devolve até 1000 linhas, e quando chega nisso a busca é dividida por deputado.

Entidades gravadas (as chaves de `detalhes` são as do coletor antigo):
- `presenca` (`presenca.json`): `Presenca` com `id_fonte` = `<documento>|<id do deputado>`, `parlamentar` = id do deputado ligado, `ano` e `mes` do período,
  `sessoes` = totalSessoes, `presencas` = presente, `ausencias` = ausente, `url` = o documento mensal; `detalhes.ordem` (posição no arquivo) e `licenca`.
- `norma` (`normas_<ano>.json`): `Norma` com `id_fonte` = id `nor_` do coletor antigo, `numero` texto; `detalhes`: situacao, autoria, idsDeputados.
- `proposicao` (`materias_<ano>.json`): `Proposicao` com `id_fonte` = cadastro de 11 dígitos, `autores` = nomes da fonte (`id_fonte` = deputado ligado);
  `detalhes`: tipoDescricao, linkTexto, idsAutores, idsDeputados, emTramitacao.
- `sessao` (`pautas_<ano>.json`): `Sessao` com `id_fonte` = `<tipo>|<id do documento>`, `tipo` pauta ou ata; `detalhes`: tipo (o da fonte), id, hora,
  comissao, arquivos e, na Ordem do Dia lida, lidos e processos.
- `estado_proposicoes` e `vista_deputado` (`proposicoes_estado.json`): quando foi a última leitura completa, o topo das listas e o dia em que cada
  deputado foi buscado. `coleta_arquivo`: o `coletadoEm` de cada arquivo antigo (`comum.coleta_arquivo`).
"""

import copy
import re
from datetime import date
from html import unescape

from coleta.base import PrazoEsgotado
from coleta.estaduais.rj import comum
from coleta.estaduais.rj.comum import (
    ANO_INICIAL, BASE, CASA, F_CONTLEI, F_DEPUTADOS, F_ORDEMDIA, LEGISLATURA, F_PAUTA, F_SCPRO, FONTE_ID, INSTITUCIONAL, NORMAS, PAUTAS, PRESENCA_BASE, PRESENCA_URL,
    PROPOSICOES_LISTAS, PROPOSICOES_VISAO, TIPOS_PROPOSICAO, UF, compactar, consulta_nome, limpar, pegar, texto, url_busca)
from nucleo import ids
from nucleo.esquemas import Autor, Norma, Parlamentar, Presenca, Proposicao, Sessao
from nucleo.esquemas.base import Registro

NORMAS_FONTE = BASE + NORMAS["lei"]["lista"]
PAUTAS_FONTE = BASE + PAUTAS["ordem-do-dia"]["lista"]


class EstadoProposicoes(Registro):
    """Cursor da leitura de proposições (`proposicoes_estado.json`): última leitura completa e topo das listas então."""

    ENTIDADE = "estado_proposicoes"
    completa_em: str | None = None
    topo: list[str] | None = None


class VistaDeputado(Registro):
    """Dia em que a busca de proposições do deputado (`id_fonte`) foi feita (`proposicoes_estado.json`, `deputados`)."""

    ENTIDADE = "vista_deputado"
    dia: str


# ---------------------------------------------------------------- presença (Ordem do Dia)

def links_presenca(html: str) -> list[dict]:
    """[{url, data}] de cada documento mensal; `data` é a de publicação (AAAA-MM-DD)."""
    achados = []
    for href, rotulo in re.findall(r'<a href="(/ordemdia\.nsf/[^"]+\?OpenDocument)"[^>]*>(.*?)</a>', html, re.S):
        m = re.search(r"(\d\d)/(\d\d)/(\d{4})", limpar(rotulo))
        if m:
            achados.append({"url": PRESENCA_BASE + unescape(href), "data": f"{m.group(3)}-{m.group(1)}-{m.group(2)}"})
    return achados


def periodo_do_mes(mes: int, publicado: str) -> str:
    ano, mes_pub = int(publicado[:4]), int(publicado[5:7])
    return f"{ano if mes <= mes_pub else ano - 1}-{mes:02d}"


def parse_presenca(html: str, publicado: str) -> dict:
    """{periodo, totalSessoes, faltas:{nome: faltas}} de um documento mensal."""
    cabecalho = limpar(html.split("<table", 1)[0])
    mes = re.search(r"de\s*:\s*([^\W\d_]+)", cabecalho)
    mes_n = comum.normalizar.mes_numero(mes.group(1)) if mes else None
    total = re.search(r"TOTAL DE SESS.{1,3}ES DELIBERATIVAS\s*-\s*(\d+)", html)
    faltas = {}
    for linha in re.findall(r"<tr valign=\"top\">(.*?)</tr>", html, re.S):
        celulas_ = [limpar(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", linha, re.S)]
        for i in range(0, len(celulas_) - 2, 3):
            nome, n_faltas = celulas_[i], celulas_[i + 1]
            if not nome or nome == "DEPUTADO":
                continue
            faltas[nome] = int(n_faltas) if n_faltas.isdigit() else 0
    return {"periodo": periodo_do_mes(mes_n, publicado) if mes_n else None, "totalSessoes": int(total.group(1)) if total else None, "faltas": faltas}


def itens_presenca(coletor, doc: dict, url: str, deputados: list[dict]) -> list[dict]:
    ligados = coletor.ligar(sorted(doc["faltas"]), deputados, uf=UF)
    itens = []
    for nome, faltas in doc["faltas"].items():
        if nome not in ligados:
            continue
        total = doc["totalSessoes"]
        itens.append({"idDeputado": ligados[nome], "periodo": doc["periodo"], "presente": None if total is None else max(total - faltas, 0),
                      "ausente": faltas, "licenca": None, "totalSessoes": total, "fonte": url})
    return itens


def registro_presenca(item: dict, ordem: int) -> Presenca:
    periodo = item.get("periodo")
    url = item["fonte"]
    detalhes = {"ordem": ordem}
    if item.get("licenca") is not None:
        detalhes["licenca"] = item["licenca"]
    return Presenca(fonte_id=F_ORDEMDIA, id_fonte=f"{unid_documento(url) or url}|{item['idDeputado']}", url=url, parlamentar=str(item["idDeputado"]),
                    ano=int(periodo[:4]) if periodo else None, mes=int(periodo[5:]) if periodo else None, sessoes=item.get("totalSessoes"),
                    presencas=item.get("presente"), ausencias=item.get("ausente"), detalhes=detalhes)


def presenca(c) -> None:
    deputados = comum.deputados(c)
    itens = []
    for doc in links_presenca(texto(c.get(PRESENCA_URL, timeout=20))):
        resposta = c.get(doc["url"], timeout=20)
        html = texto(resposta)
        if not itens:
            c.gravar_amostra("estadual_rj_presenca", {"publicado": doc["data"], "html": _recortar_linhas(html, lambda n, linha: n <= 2)})
        itens += itens_presenca(c, parse_presenca(html, doc["data"]), doc["url"], deputados)
    por_ano: dict = {}
    for n, item in enumerate(itens):
        r = registro_presenca(item, n)
        por_ano.setdefault(r.ano, []).append(r)
    for ano in set(c.armazem.anos(c.CHAVE, "presenca")) | set(por_ano) | {None}:
        c.substituir("presenca", ano, por_ano.get(ano, []))
    c.gravar([comum.coleta_arquivo(F_ORDEMDIA, "presenca", None, c.hoje)])
    print(f"RJ: presença {len(itens)} registros")


# ---------------------------------------------------------------- lista do Domino

def data_us_iso(texto_data: str | None) -> str | None:
    """"10/14/2026" (mês/dia/ano, como o Domino mostra) -> "2026-10-14"."""
    m = re.match(r"\s*(\d\d)/(\d\d)/(\d{4})\b", texto_data or "")
    if not m:
        return None
    try:
        return date(int(m[3]), int(m[1]), int(m[2])).isoformat()
    except ValueError:
        return None


def hora_24(texto_hora: str | None) -> str | None:
    """"03:00:00 PM" -> "15:00"."""
    m = re.match(r"\s*(\d\d?):(\d\d)(?::\d\d)?\s*([AP]M)?", texto_hora or "", re.I)
    if not m:
        return None
    hora = int(m[1])
    if m[3]:
        hora = hora % 12 + (12 if m[3].upper() == "PM" else 0)
    return f"{hora:02d}:{m[2]}"


def linhas_html(html: str) -> list[str]:
    return re.findall(r'<tr valign="top">(.*?)</tr>', html, re.S)


def url_documento(href: str) -> str:
    caminho = unescape(href).split("&Highlight")[0]
    return caminho if caminho.startswith("http") else BASE + caminho


def unid_documento(url: str) -> str | None:
    m = re.search(r"/([0-9a-f]{32})\?OpenDocument", url or "")
    return m.group(1) if m else None


def celulas(linha: str) -> tuple[list[str], int | None, str | None]:
    """(textos das células, índice da célula do link do documento, URL do documento) de uma linha de lista ou de busca."""
    tds = re.findall(r"<td[^>]*>(.*?)</td>", linha, re.S)
    textos = [limpar(td) for td in tds]
    for i, td in enumerate(tds):
        m = re.search(r'href="([^"]*\?OpenDocument[^"]*)"', td)
        if m:
            return textos, i, url_documento(m.group(1))
    return textos, None, None


def _coluna(textos: list[str], i: int, deslocamento: int) -> str:
    return textos[i + deslocamento] if i + deslocamento < len(textos) else ""


def separar_nomes(autoria: str) -> list[str]:
    return [n for n in dict.fromkeys(compactar(x) for x in (autoria or "").split(",")) if n]


def nomes_de_deputados(nomes) -> list[str]:
    """Tira da lista o que é órgão (comissão, Mesa, Poder Executivo...): nada a ligar a deputado."""
    return [n for n in nomes if not INSTITUCIONAL.match(comum.sem_acento(n).lower())]


def _recortar_linhas(html: str, manter) -> str:
    """Tira de uma lista ou busca as linhas `<tr valign="top">` para as quais `manter(n, linha)` é falso."""
    partes, ultimo = [], 0
    for n, m in enumerate(re.finditer(r'<tr valign="top">.*?</tr>', html, re.S)):
        partes.append(html[ultimo:m.start()])
        ultimo = m.end()
        if manter(n, m.group(0)):
            partes.append(m.group(0))
    partes.append(html[ultimo:])
    return "".join(partes)


# ---------------------------------------------------------------- normas legais (contlei.nsf)

def parse_normas(html: str, chave: str) -> list[dict]:
    """Normas de uma lista ou busca: {numero, ano, situacao, ementa, autoria:[nomes], url}."""
    colunas = NORMAS[chave]["colunas"]
    normas = []
    for linha in linhas_html(html):
        c, i, url = celulas(linha)
        if i is None or not re.fullmatch(r"\d+", c[i]) or not re.fullmatch(r"\d{4}", _coluna(c, i, 1)):
            continue
        if colunas == "lei":
            situacao, ementa, autoria = _coluna(c, i, 3), _coluna(c, i, 4), _coluna(c, i, 5)
        else:
            situacao, autoria, ementa = "", _coluna(c, i, 2), _coluna(c, i, 3)
        normas.append({"numero": int(c[i]), "ano": int(c[i + 1]), "situacao": situacao or None, "ementa": compactar(ementa),
                       "autoria": separar_nomes(autoria), "url": url})
    return normas


def data_da_norma(html: str) -> str | None:
    """"Data da Lei" ou "Data da promulgação" do documento da norma."""
    m = re.search(r"Data d[ae] (?:Lei|promulga\w+)\s*(\d\d/\d\d/\d{4})", limpar(html))
    return data_us_iso(m.group(1)) if m else None


def id_norma(chave: str, numero: int, ano: int) -> str:
    return ids.gerar_id("nor", FONTE_ID, f"{NORMAS[chave]['sigla']}|{numero}|{ano}")


def normas_do_ano(c, chave: str, ano: int, deputados: list[dict]) -> list[dict]:
    """Normas do ano pela busca do ano na visão; no teto de 1000 linhas, de novo por deputado (`2026 AND "Nome"`)."""
    visao = NORMAS[chave]["visao"]
    linhas = parse_normas(pegar(c, url_busca(visao, str(ano))), chave)
    achadas = {n["numero"]: n for n in linhas if n["ano"] == ano}
    if len(linhas) >= c.LIMITE_BUSCA:
        for d in deputados:
            for n in parse_normas(pegar(c, url_busca(visao, f"{ano} AND {consulta_nome(d['nome'])}")), chave):
                if n["ano"] == ano:
                    achadas[n["numero"]] = n
    return sorted(achadas.values(), key=lambda n: n["numero"], reverse=True)


def registro_norma(nid: str, n: dict) -> Norma:
    return Norma(fonte_id=F_CONTLEI, id_fonte=nid, url=n["fonte"], casa=CASA, tipo=n["tipo"], numero=str(n["numero"]), ano=n["ano"], data=n["data"],
                 ementa=n["ementa"], detalhes={"situacao": n["situacao"], "autoria": n["autoria"], "idsDeputados": n.get("idsDeputados") or []})


def item_norma(r: dict) -> dict:
    """O item de `normas_<ano>.json` antigo a partir do registro gravado."""
    d = r.get("detalhes") or {}
    return {"tipo": r.get("tipo"), "numero": int(r["numero"]), "ano": r.get("ano"), "data": r.get("data"), "ementa": r.get("ementa"),
            "situacao": d.get("situacao"), "autoria": d.get("autoria") or [], "fonte": r.get("url"), "idsDeputados": d.get("idsDeputados") or []}


def normas(c) -> None:
    """Normas de cada ano desde 2023 (ano encerrado não é lido de novo), começando pelo ano lido há mais tempo: se o prazo acabar,
    o que ficou de fora vem primeiro na próxima. A data só está no documento da norma: lida uma vez, das mais novas para as mais
    antigas, até `DATAS_POR_EXECUCAO` por execução."""
    deputados = comum.deputados(c)
    datas_lidas = 0
    for ano in sorted(range(ANO_INICIAL, c.hoje.year + 1), key=lambda a: comum.coletado_em(c.armazem, "normas", a) or ""):
        if ano < c.hoje.year - 1 and comum.arquivo_gravado(c, "normas", ano):
            continue
        antes = {r["id_fonte"]: item_norma(r) for r in c.armazem.ler(c.CHAVE, "norma", ano)}
        novas = {}
        for chave in NORMAS:
            for n in normas_do_ano(c, chave, ano, deputados):
                nid = id_norma(chave, n["numero"], ano)
                novas[nid] = {"tipo": NORMAS[chave]["tipo"], "numero": n["numero"], "ano": ano, "data": (antes.get(nid) or {}).get("data"),
                              "ementa": n["ementa"], "situacao": n["situacao"], "autoria": n["autoria"], "fonte": n["url"]}
        ligados = c.ligar(sorted({a for n in novas.values() for a in nomes_de_deputados(n["autoria"])}), deputados, uf=UF)
        for n in novas.values():
            n["idsDeputados"] = list(dict.fromkeys(ligados[a] for a in n["autoria"] if a in ligados))
        todas = {**{nid: n for nid, n in antes.items() if nid not in novas}, **novas}
        falhas = 0
        try:
            for nid, n in sorted(todas.items(), key=lambda kv: (-kv[1]["numero"], kv[0])):
                if n.get("data") or datas_lidas >= c.DATAS_POR_EXECUCAO or falhas >= 3:
                    continue
                datas_lidas += 1
                try:
                    n["data"] = data_da_norma(pegar(c, n["fonte"]))
                    falhas = 0
                except PrazoEsgotado:
                    raise
                except Exception as e:  # noqa: BLE001
                    falhas += 1
                    c.avisar(f"RJ: data da norma {n['fonte']}: {e}")
        finally:
            c.substituir("norma", ano, [registro_norma(nid, n) for nid, n in todas.items()])
            c.gravar([comum.coleta_arquivo(F_CONTLEI, "normas", ano, c.hoje)])
        print(f"RJ: normas {ano} {len(todas)} ({sum(1 for n in todas.values() if n['idsDeputados'])} com deputado ligado)")
    if datas_lidas >= c.DATAS_POR_EXECUCAO:
        print(f"RJ: {datas_lidas} datas de norma lidas; as que faltam ficam para a próxima execução")


# ---------------------------------------------------------------- proposições (scpro2327.nsf)

def limpar_ementa(ementa: str) -> str | None:
    return compactar(re.sub(r"\s*=>.*$", "", ementa or ""))


def parse_proposicoes(html: str) -> list[dict]:
    """Linhas de uma lista ou busca de proposições: {cadastro, url, ementa, data, autor}. A busca traz uma linha por autor (ou por grupo de autores, separados por vírgula)."""
    linhas = []
    for linha in linhas_html(html):
        c, i, url = celulas(linha)
        if i is None or not re.fullmatch(r"\d{11}", c[i]):
            continue
        linhas.append({"cadastro": c[i], "url": url, "ementa": limpar_ementa(_coluna(c, i, 2)), "data": data_us_iso(_coluna(c, i, 3)),
                       "autor": compactar(_coluna(c, i, 4))})
    return linhas


def juntar_proposicoes(registros: dict, linhas: list[dict]) -> None:
    """Acumula em `registros` {cadastro: {cadastro, url, ementa, data, autores}} as linhas de projetos (tipos 01 a 06)."""
    for linha in linhas:
        if linha["cadastro"][4:6] not in TIPOS_PROPOSICAO:
            continue
        r = registros.setdefault(linha["cadastro"], {"cadastro": linha["cadastro"], "url": linha["url"], "ementa": linha["ementa"], "data": linha["data"],
                                                     "autores": []})
        r["autores"] += [a for a in separar_nomes(linha["autor"]) if a not in r["autores"]]


def item_proposicao(r: dict, ligados: dict) -> dict:
    sigla, descricao = TIPOS_PROPOSICAO[r["cadastro"][4:6]]
    return {"tipo": sigla, "tipoDescricao": descricao, "numero": int(r["cadastro"][6:]), "ano": int(r["cadastro"][:4]), "dataApresentacao": r["data"],
            "ementa": r["ementa"], "situacao": None, "emTramitacao": None, "linkTexto": r["url"], "idsAutores": r["autores"],
            "idsDeputados": list(dict.fromkeys(ligados[a] for a in r["autores"] if a in ligados)), "fonte": r["url"]}


def registro_proposicao(cadastro: str, item: dict, ligados: dict | None = None) -> Proposicao:
    """`item` no formato de `materias_<ano>.json` antigo (`item_proposicao`)."""
    ligados = ligados or {}
    return Proposicao(
        fonte_id=F_SCPRO, id_fonte=cadastro, url=item.get("fonte"), casa=CASA, tipo=item.get("tipo"),
        numero=None if item.get("numero") is None else str(item["numero"]), ano=item.get("ano"), ementa=item.get("ementa"), data=item.get("dataApresentacao"),
        situacao=item.get("situacao"), autores=[Autor(nome=a, id_fonte=ligados.get(a)) for a in item.get("idsAutores") or []],
        detalhes={"tipoDescricao": item.get("tipoDescricao"), "linkTexto": item.get("linkTexto"), "idsAutores": item.get("idsAutores") or [],
                  "idsDeputados": item.get("idsDeputados") or [], "emTramitacao": item.get("emTramitacao")})


def ler_proposicoes(c) -> dict:
    return {r["id_fonte"]: {"cadastro": r["id_fonte"], "url": (r.get("detalhes") or {}).get("linkTexto"), "ementa": r.get("ementa"), "data": r.get("data"),
                            "autores": (r.get("detalhes") or {}).get("idsAutores") or []}
            for r in c.armazem.ler(c.CHAVE, "proposicao")}


def estado_proposicoes(c) -> tuple[str | None, list[str]]:
    """(dia da última leitura completa, topo das listas nela)."""
    r = next(iter(c.armazem.ler(c.CHAVE, "estado_proposicoes")), {})
    return r.get("completa_em"), list(r.get("topo") or [])


def salvar_proposicoes(c, registros: dict, deputados: list[dict], lidos: dict, completa_em: str | None, topo: list[str]) -> None:
    ligados = c.ligar(sorted({a for r in registros.values() for a in nomes_de_deputados(r["autores"])}), deputados, uf=UF)
    por_ano: dict[int, list] = {}
    for cad, r in registros.items():
        por_ano.setdefault(int(cad[:4]), []).append(registro_proposicao(cad, item_proposicao(r, ligados), ligados))
    for ano in sorted(set(por_ano) | set(range(ANO_INICIAL, c.hoje.year + 1))):
        c.substituir("proposicao", ano, por_ano.get(ano, []))
        c.gravar([comum.coleta_arquivo(F_SCPRO, "materias", ano, c.hoje)])
    c.substituir("vista_deputado", None, [VistaDeputado(fonte_id=F_SCPRO, id_fonte=str(i), dia=dia) for i, dia in lidos.items()])
    c.gravar([EstadoProposicoes(fonte_id=F_SCPRO, id_fonte="estado", completa_em=completa_em, topo=topo)])


def topo_das_listas(c) -> set[str]:
    """Cadastros dos 15 mais novos de cada lista de projetos (a única parte que a paginação quebrada deixa ler)."""
    topo = set()
    for lista in PROPOSICOES_LISTAS:
        topo |= {linha["cadastro"] for linha in parse_proposicoes(pegar(c, f"{BASE}/scpro2327.nsf/Internet/{lista}?OpenForm"))}
    return topo


def leitura_completa_velha(c, completa_em: str | None) -> bool:
    return completa_em is None or (c.hoje - date.fromisoformat(completa_em)).days >= c.RENOVAR_COMPLETA_DIAS


def proposicoes(c) -> None:
    """Lê as proposições só quando o topo das listas traz cadastro novo ou a última leitura completa tem `RENOVAR_COMPLETA_DIAS`.
    A passada vai dos deputados lidos há mais tempo aos mais recentes e grava a cada 10 buscas (prazo)."""
    deputados = comum.deputados(c)
    completa_em, topo_anterior = estado_proposicoes(c)
    registros = ler_proposicoes(c)
    topo = topo_das_listas(c)
    faltando = any(not comum.arquivo_gravado(c, "materias", a) for a in range(ANO_INICIAL, c.hoje.year + 1))
    if not (topo - set(registros) - set(topo_anterior) or leitura_completa_velha(c, completa_em) or faltando):
        print("RJ: proposições sem novidade")
        return
    lidos = {r["id_fonte"]: r["dia"] for r in c.armazem.ler(c.CHAVE, "vista_deputado")}
    cheios = []
    try:
        for n, d in enumerate(sorted(deputados, key=lambda d: (lidos.get(str(d["id"]), ""), str(d["id"]))), 1):
            linhas = parse_proposicoes(pegar(c, url_busca(PROPOSICOES_VISAO, consulta_nome(d["nome"]))))
            if len(linhas) >= c.LIMITE_BUSCA:
                cheios.append(d["nome"])
            juntar_proposicoes(registros, linhas)
            lidos[str(d["id"])] = c.hoje.isoformat()
            if n % 10 == 0:
                salvar_proposicoes(c, registros, deputados, lidos, completa_em, topo_anterior)
    except BaseException:
        salvar_proposicoes(c, registros, deputados, lidos, completa_em, topo_anterior)
        raise
    salvar_proposicoes(c, registros, deputados, lidos, c.hoje.isoformat(), sorted(topo))
    c.marcar_completa()
    if cheios:
        c.avisar(f"RJ: busca de proposições no teto de {c.LIMITE_BUSCA} linhas (pode faltar projeto antigo): {', '.join(cheios)}")
    print(f"RJ: proposições {len(registros)} (tipos 01 a 06) em {len(deputados)} buscas")


# ---------------------------------------------------------------- pautas e atas (links)

def parse_pautas(html: str, tipo: str) -> list[dict]:
    """Sessões ou reuniões de uma lista ou busca: {id, tipo, data, titulo, hora, comissao, arquivos, fonte}."""
    rotulo = PAUTAS[tipo]["rotulo"]
    itens = []
    for linha in linhas_html(html):
        c, i, url = celulas(linha)
        data = data_us_iso(c[i]) if i is not None else None
        if not data or not unid_documento(url):
            continue
        if tipo == "ordem-do-dia":
            hora = hora_24(_coluna(c, i, 1))
            titulo, comissao = " ".join(filter(None, [_coluna(c, i, 3), hora])), None
        else:
            hora = None
            titulo = _coluna(c, i, 1)
            comissao = compactar(_coluna(c, i, 2)) if tipo == "ata-comissao" else None
        itens.append({"id": unid_documento(url), "tipo": tipo, "data": data, "titulo": compactar(titulo), "hora": hora, "comissao": comissao,
                      "arquivos": [{"nome": rotulo, "url": url}], "fonte": url})
    return itens


# item numerado da Ordem do Dia: "1º) PROJETO DE LEI Nº 3122-A/2020". O número no começo do item deixa de fora o projeto só citado no texto
ITEM_DA_PAUTA = re.compile(r"\d\s*[ºª°]\s*\)\s*(PROPOSTA DE EMENDA CONSTITUCIONAL|PROJETO DE LEI COMPLEMENTAR|PROJETO DE LEI|PROJETO DE DECRETO LEGISLATIVO"
                           r"|PROJETO DE RESOLUÇÃO|INDICAÇÃO LEGISLATIVA)\s*N\s*[º°o.]*\s*(\d+(?:\.\d{3})*)(?:\s*-\s*[A-Z])?\s*/\s*(20\d\d)", re.I)
SIGLA_NA_PAUTA = {descricao.upper(): sigla for sigla, descricao in TIPOS_PROPOSICAO.values()}
LER_PROCESSOS_DIAS = 30   # só as pautas desta idade (e as futuras) têm o documento lido: o site mostra a pauta da semana


def projetos_da_ordem_do_dia(pagina: str) -> list[dict]:
    """[{tipo, numero, ano}] dos itens de um documento da Ordem do Dia, sem repetir."""
    corpo = compactar(unescape(re.sub(r"<[^>]+>", " ", pagina)))
    achados = dict.fromkeys((SIGLA_NA_PAUTA[t.upper()], int(n.replace(".", "")), int(a)) for t, n, a in ITEM_DA_PAUTA.findall(corpo))
    return [{"tipo": t, "numero": n, "ano": a} for t, n, a in achados]


def ler_processos_do_item(itens: dict, anterior: dict, hoje: date, arquivos_de, ler_arquivo) -> int:
    """Preenche `processos` (com a `url` do documento) e `lidos` (documentos já lidos) dos itens de pauta. `arquivos_de(item)` diz quais
    arquivos têm projetos e `ler_arquivo(arquivo)` devolve [{tipo, numero, ano}]. O que o arquivo anterior já leu não é baixado de novo;
    documento com erro fica fora de `lidos` e é tentado na próxima coleta. Devolve quantos falharam."""
    from datetime import timedelta

    corte, falhas = (hoje - timedelta(days=LER_PROCESSOS_DIAS)).isoformat(), 0
    for chave, item in itens.items():
        arquivos = arquivos_de(item)
        velho = anterior.get(chave) or {}
        urls = {a["url"] for a in arquivos}
        lidos = [u for u in velho.get("lidos") or [] if u in urls]
        processos = [p for p in velho.get("processos") or [] if p["url"] in urls]
        if (item.get("data") or "") >= corte:
            for a in arquivos:
                if a["url"] in lidos:
                    continue
                try:
                    achados = ler_arquivo(a)
                except PrazoEsgotado:
                    raise
                except Exception:  # noqa: BLE001
                    falhas += 1
                    continue
                lidos.append(a["url"])
                processos += [{**p, "url": a["url"]} for p in achados]
        item.pop("lidos", None)
        item.pop("processos", None)
        if lidos:
            item["lidos"], item["processos"] = lidos, processos
    return falhas


def ler_processos(c, itens: dict, anterior: dict, hoje: date) -> int:
    """O documento de sessão de hoje em diante é relido toda coleta: a Casa pode alterar a Ordem do Dia no mesmo endereço."""
    passadas = {k: v for k, v in anterior.items() if (v.get("data") or "") < hoje.isoformat()}
    return ler_processos_do_item(itens, passadas, hoje, lambda i: i["arquivos"] if i["tipo"] == "ordem-do-dia" else [],
                                 lambda a: projetos_da_ordem_do_dia(pegar(c, a["url"])))


def registro_sessao(chave: str, item: dict) -> Sessao:
    detalhes = {"tipo": item["tipo"], "id": item["id"], "hora": item.get("hora"), "comissao": item.get("comissao"), "arquivos": item.get("arquivos") or []}
    for campo in ("lidos", "processos"):
        if campo in item:
            detalhes[campo] = item[campo]
    return Sessao(fonte_id=F_PAUTA[item["tipo"]], id_fonte=chave, url=item.get("fonte"), casa=CASA, data=item["data"],
                  tipo="pauta" if item["tipo"] == "ordem-do-dia" else "ata", titulo=item.get("titulo"), detalhes=detalhes)


def item_sessao(r: dict) -> dict:
    """O item de `pautas_<ano>.json` antigo a partir do registro gravado."""
    d = r.get("detalhes") or {}
    item = {"id": d.get("id"), "tipo": d.get("tipo"), "data": r.get("data"), "titulo": r.get("titulo"), "hora": d.get("hora"), "comissao": d.get("comissao"),
            "arquivos": d.get("arquivos") or [], "fonte": r.get("url")}
    for campo in ("lidos", "processos"):
        if campo in d:
            item[campo] = d[campo]
    return item


def pautas(c) -> None:
    for ano in range(ANO_INICIAL, c.hoje.year + 1):
        if ano < c.hoje.year - 1 and comum.arquivo_gravado(c, "pautas", ano):
            continue
        itens = {r["id_fonte"]: item_sessao(r) for r in c.armazem.ler(c.CHAVE, "sessao", ano)}
        anterior = copy.deepcopy(itens)
        try:
            for tipo, cfg in PAUTAS.items():
                html = pegar(c, url_busca(cfg["visao"], str(ano)))
                linhas = parse_pautas(html, tipo)
                if len(linhas) >= c.LIMITE_BUSCA:
                    c.avisar(f"RJ: busca de {tipo} em {ano} no teto de {c.LIMITE_BUSCA} linhas")
                for it in linhas:
                    if it["data"][:4] == str(ano):
                        itens[f"{tipo}|{it['id']}"] = it
            falhas = ler_processos(c, itens, anterior, c.hoje)
            if falhas:
                c.avisar(f"RJ: {falhas} documentos da Ordem do Dia de {ano} não puderam ser lidos")
        finally:
            c.substituir("sessao", ano, [registro_sessao(chave, it) for chave, it in itens.items()])
            c.gravar([comum.coleta_arquivo(F_PAUTA["ordem-do-dia"], "pautas", ano, c.hoje)])
        print(f"RJ: pautas e atas {ano} {len(itens)}")


# ---------------------------------------------------------------- contratos de API (formato antigo)

def conferir_presenca(registro):
    doc = parse_presenca(registro["html"], registro["publicado"])
    falhas = []
    if not doc["periodo"]:
        falhas.append("mês do documento de presença não reconhecido")
    if not doc["totalSessoes"]:
        falhas.append("sem 'TOTAL DE SESSÕES DELIBERATIVAS'")
    if not doc["faltas"]:
        falhas.append("nenhum deputado na tabela de presença")
    return falhas, []


def conferir_normas(registro):
    falhas = []
    for chave in NORMAS:
        achadas = parse_normas(registro[chave], chave)
        if not achadas:
            falhas.append(f"busca de {chave} sem normas reconhecidas")
        for n in achadas:
            falhas += comum.campos_vazios(n, ("numero", "ano", "ementa", "url"), f"{chave} {n['numero']}")
    if not any(n["autoria"] for n in parse_normas(registro["lei"], "lei")):
        falhas.append("lei sem autoria")
    if not data_da_norma(registro["documento"]):
        falhas.append("documento da lei sem 'Data da Lei'")
    return falhas, []


def conferir_proposicoes(registro):
    falhas = []
    linhas = parse_proposicoes(registro["busca"])
    if not linhas:
        falhas.append("busca de proposições sem linhas reconhecidas")
    for linha in linhas:
        falhas += comum.campos_vazios(linha, ("ementa", "data", "autor", "url"), f"proposição {linha['cadastro']}")
        if linha["cadastro"][4:6] not in TIPOS_PROPOSICAO:
            falhas.append(f"proposição {linha['cadastro']} de tipo fora dos conhecidos")
    if not parse_proposicoes(registro["lista"]):
        falhas.append("lista de projetos de lei sem cadastros")
    return falhas, []


def conferir_pautas(registro):
    falhas = []
    for tipo in PAUTAS:
        itens = parse_pautas(registro[tipo], tipo)
        if not itens:
            falhas.append(f"busca de {tipo} sem itens reconhecidos")
        for i in itens:
            falhas += comum.campos_vazios(i, ("data", "titulo", "fonte"), f"{tipo} {i['id']}")
    return falhas, []


def conferir_ordem_do_dia(registro):
    return ([] if projetos_da_ordem_do_dia(registro["html"]) else ["nenhum item de projeto reconhecido na Ordem do Dia"]), []


CONTRATOS_LEGISLATIVO = [
    {"nome": "estadual_rj_presenca", "fonte": PRESENCA_URL, "buscar": None, "usados": [], "html": conferir_presenca},
    {"nome": "estadual_rj_normas", "fonte": NORMAS_FONTE, "buscar": None, "usados": [], "html": conferir_normas},
    {"nome": "estadual_rj_proposicoes", "fonte": comum.PROPOSICOES_URL, "buscar": None, "usados": [], "html": conferir_proposicoes},
    {"nome": "estadual_rj_pautas", "fonte": PAUTAS_FONTE, "buscar": None, "usados": [], "html": conferir_pautas},
    {"nome": "estadual_rj_ordem_do_dia", "fonte": PAUTAS_FONTE, "buscar": None, "usados": [], "html": conferir_ordem_do_dia},
]


# ---------------------------------------------------------------- etapas

def _com_deputados(c, etapa):
    """Sem os eleitos do TSE na base não há a quem ligar: a etapa não roda (o aviso sai uma vez, na etapa `deputados`)."""
    def rodar():
        if comum.deputados(c):
            etapa(c)
    return rodar


def parlamentar(d: dict, ordem: int) -> Parlamentar:
    """Um item do `deputados.json` antigo (eleitos de 2022 do TSE) como `Parlamentar`."""
    return Parlamentar(fonte_id=F_DEPUTADOS, id_fonte=str(d["id"]), url=d.get("fonte"), casa=CASA, uf=UF, nome=d["nome"], nome_civil=d.get("nomeCivil"),
                       partido=d.get("partido"), foto=d.get("foto"), legislatura=LEGISLATURA, email=d.get("email"),
                       detalhes={"titular": d.get("titular", True), "ordem": ordem})


def deputados(c) -> None:
    if not comum.deputados(c):
        c.avisar("RJ: sem eleitos de 2022 do TSE na base (coletor tse-eleitos)")
        return
    c.substituir("parlamentar", None, [parlamentar(d, n) for n, d in enumerate(comum.deputados(c))])
    print(f"RJ: {len(comum.deputados(c))} deputados")


def etapas(coletor) -> list:
    """Etapas legislativas, na ordem; a parte de gastos acrescenta as dela depois (`Coletor.etapas`)."""
    return [("deputados", lambda: deputados(coletor)), ("presença", _com_deputados(coletor, presenca)), ("normas", _com_deputados(coletor, normas)),
            ("proposições", _com_deputados(coletor, proposicoes)), ("pautas e atas", _com_deputados(coletor, pautas))]
