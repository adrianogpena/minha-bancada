"""Parte legislativa da Assembleia de São Paulo (Alesp): deputados, proposições, presença, normas com autoria, pautas e atas.

Porte das funções legislativas de `scripts/coletar_estadual_sp.py`. A Alesp não publica votação nominal de plenário (só PDF por sessão) nem
tramitação em dados abertos: não há `Votacao`, `Voto` nem `Tramitacao` aqui, como no coletor antigo.

Etapas (ordem de `etapas`): `deputados`, `proposições`, `normas com autoria`, `pautas e atas`, `presença`. Registros e `detalhes` (o que não tem
campo no esquema, com as mesmas chaves do arquivo antigo):
- `Parlamentar` <- `deputados.json` (`id_fonte` = matrícula; `nome_civil` vem da folha, a cargo do grupo de gastos, por `comum.atribuir_nome_civil`;
  `detalhes`: ordem, idAutor, titular).
- `Proposicao` <- `materias_<ano>.json` (`id_fonte` = IdDocumento; `data` = dataApresentacao; `detalhes`: tipoDescricao, emTramitacao, linkTexto,
  idsAutores, idsDeputados).
- `Presenca` <- `presenca.json` (`id_fonte` = matrícula|AAAA-MM, ou matrícula|AAAA no total do ano, com `mes` vazio; `sessoes` = totalSessoes;
  `detalhes`: licenca).
- `Norma` <- `normas_<ano>.json` (`ano` do registro = o do arquivo; `detalhes`: ano, idsDeputados, projeto, linkProjeto), `NormaVista` <-
  `normas_vistas.json` (`processos`: dia em que o detalhe do projeto foi lido).
- `Sessao` <- `pautas_<ano>.json` (`tipo` pauta ou ata; `detalhes`: id, reuniao, origem, tipo, arquivos, situacao, lidos, processos), `SessaoLida`
  <- `lidas` e `falhas` do mesmo arquivo.
- `ColetaArquivo` <- `coletadoEm` de cada arquivo.
"""

import io
import os
import re
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from defusedxml import ElementTree as ET

from coleta.base import PrazoEsgotado
from coleta.estaduais.sp import comum
from coleta.estaduais.sp.comum import (
    API, AUTORES_ZIP, CASA, DEPUTADOS_XML, DOCUMENTOS_COMISSAO, F_API, F_DADOS_ABERTOS, F_INTEGRA, F_NORMAS, F_PROCESSO, F_PROPOSITURAS,
    F_REUNIOES, F_SESSOES, LEGISLATURA, LIMITE_EMENTA, NATUREZAS, PARLAMENTARES_API, PRESENCA_API, PRESENCA_PAGINA, PRIMEIRO_ANO, PROPOSITURA_PAGINA, PROPOSITURAS_ZIP, SITE, SITUACAO_PRESENCA, TAMANHO_PAGINA, TIPOS_NORMA, UF)
from nucleo import normalizar
from nucleo.esquemas import Norma, Parlamentar, Presenca, Proposicao, Sessao
from nucleo.esquemas.base import Registro


class NormaVista(Registro):
    """Projeto (`id_fonte` = idProcesso) cujo detalhe já foi lido: `dia` da leitura. Não é lido de novo."""

    ENTIDADE = "norma_vista"
    dia: str


class SessaoLida(Registro):
    """Sessão plenária (`id_fonte` = id da sessão) já lida (`lida_em`) ou cuja leitura falhou (`falha_em`)."""

    ENTIDADE = "sessao_lida"
    lida_em: str | None = None
    falha_em: str | None = None


# ---------------------------------------------------------------- deputados

def parse_deputados(xml: bytes) -> list[dict]:
    achados = []
    for d in ET.fromstring(xml).iter("Deputado"):
        if d.findtext("Situacao") != "EXE" or not d.findtext("Matricula"):
            continue
        matricula = d.findtext("Matricula").strip()
        achados.append({"id": matricula, "nome": " ".join((d.findtext("NomeParlamentar") or "").split()), "nomeCivil": None, "foto": None,
                        "email": comum.email(d.findtext("Email")), "titular": True, "partido": comum.sigla_partido(d.findtext("Partido")),
                        "fonte": f"{SITE}/deputado/?matricula={matricula}", "idAutor": (d.findtext("IdSPL") or "").strip() or None})
    return achados


def fotos(parlamentares: list[dict]) -> dict:
    """{matrícula: URL da foto}; o portal monta a URL com o caminho que a API devolve."""
    return {str(p["nuMatricula"]): "https://www3.al.sp.gov.br/legis/" + p["txFoto"].lstrip("/") for p in parlamentares if p.get("txFoto")}


def parlamentar(id_fonte: str, url: str | None, nome: str, nome_civil, partido, foto, email, ordem: int, id_autor=None) -> Parlamentar:
    return Parlamentar(fonte_id=F_DADOS_ABERTOS, id_fonte=id_fonte, url=url, casa=CASA, uf=UF, nome=nome, nome_civil=nome_civil, partido=partido,
                       foto=foto, legislatura=LEGISLATURA, email=email, detalhes={"titular": True, "ordem": ordem, "idAutor": id_autor})


# ---------------------------------------------------------------- proposituras

def ler_proposituras(zip_bytes: bytes, primeiro_ano: int) -> dict:
    achadas = {}
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z, z.open(z.namelist()[0]) as f:
        for _, el in ET.iterparse(f):
            if el.tag == "propositura":
                natureza = (el.findtext("IdNatureza") or "").strip()
                ano = int(el.findtext("AnoLegislativo") or 0)
                if natureza in NATUREZAS and ano >= primeiro_ano:
                    achadas[(el.findtext("IdDocumento") or "").strip()] = {
                        "natureza": natureza, "ano": ano, "numero": (el.findtext("NroLegislativo") or "").strip(),
                        "ementa": " ".join((el.findtext("Ementa") or "").split()), "data": normalizar.data_iso(el.findtext("DtPublicacao"))}
                el.clear()
    return achadas


def ler_autores(zip_bytes: bytes, documentos) -> dict:
    autores = defaultdict(set)
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z, z.open(z.namelist()[0]) as f:
        for _, el in ET.iterparse(f):
            if el.tag == "DocumentoAutor":
                doc = (el.findtext("IdDocumento") or "").strip()
                if doc in documentos:
                    autores[doc].add(((el.findtext("IdAutor") or "").strip(), " ".join((el.findtext("NomeAutor") or "").split())))
                el.clear()
    return autores


def materias_por_ano(proposituras: dict, autores: dict, deputados: list[dict], ligar) -> dict:
    """{ano: {id: matéria}}, só com autores que são deputados em exercício (pelo IdAutor ou, sem ele, pelo nome). `ligar(nomes, deputados)` liga nomes
    a deputados (`coletor.ligar`)."""
    por_autor = {d["idAutor"]: d["id"] for d in deputados if d.get("idAutor")}
    nomes = sorted({n for v in autores.values() for i, n in v if i not in por_autor})
    por_nome = ligar(nomes, deputados) if nomes else {}
    anos: dict = defaultdict(dict)
    for doc, p in proposituras.items():
        ids = sorted({por_autor.get(i) or por_nome.get(n) for i, n in autores.get(doc, ()) if por_autor.get(i) or por_nome.get(n)})
        if not ids:
            continue
        ementa = p["ementa"]
        if len(ementa) > LIMITE_EMENTA:
            ementa = ementa[:LIMITE_EMENTA].rsplit(" ", 1)[0] + "..."
        sigla, descricao = NATUREZAS[p["natureza"]]
        url = PROPOSITURA_PAGINA.format(id=doc)
        anos[p["ano"]][doc] = {"tipo": sigla, "tipoDescricao": descricao, "numero": int(p["numero"]) if p["numero"].isdigit() else None,
                               "ano": p["ano"], "dataApresentacao": p["data"], "ementa": ementa, "situacao": None, "emTramitacao": None,
                               "linkTexto": url, "idsAutores": ids, "idsDeputados": ids, "fonte": url}
    return anos


def proposicao(ano: int, doc: str, m: dict) -> Proposicao:
    """`m` no formato de `materias_<ano>.json`; `ano` = o do arquivo."""
    return Proposicao(fonte_id=F_PROPOSITURAS, id_fonte=str(doc), url=m.get("fonte"), ano=ano, casa=CASA, tipo=m.get("tipo"),
                      numero=None if m.get("numero") is None else str(m["numero"]), ementa=m.get("ementa"), data=m.get("dataApresentacao"),
                      situacao=m.get("situacao"),
                      detalhes={"tipoDescricao": m.get("tipoDescricao"), "emTramitacao": m.get("emTramitacao"), "linkTexto": m.get("linkTexto"),
                                "idsAutores": m.get("idsAutores") or [], "idsDeputados": m.get("idsDeputados") or []})


def materia_antiga(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"tipo": r.get("tipo"), "tipoDescricao": d.get("tipoDescricao"), "numero": int(r["numero"]) if str(r.get("numero") or "").isdigit() else None,
            "ano": r.get("ano"), "dataApresentacao": r.get("data"), "ementa": r.get("ementa"), "situacao": r.get("situacao"),
            "emTramitacao": d.get("emTramitacao"), "linkTexto": d.get("linkTexto"), "idsAutores": d.get("idsAutores") or [],
            "idsDeputados": d.get("idsDeputados") or [], "fonte": r.get("url")}


# ---------------------------------------------------------------- presença

def contar_presenca(registros: list[dict]) -> list[int]:
    """[presente, licenca, ausente] de uma lista de /lista-presenca-parlamentar. Sessão sem deliberação não tem presença;
    "Justificada", licenças, afastamentos e serviço à Casa entram como licença."""
    conta = [0, 0, 0]
    for r in registros:
        situacao = normalizar.sem_acento(r.get("situacao"))
        if situacao.startswith("sessao nao deliberativa"):
            continue
        conta[SITUACAO_PRESENCA.get(situacao, 1)] += 1
    return conta


def presenca(pid: str, periodo: str, presente, ausente, licenca, total) -> Presenca:
    """`periodo` = "AAAA-MM" (mês) ou "AAAA" (total do ano); `total` = totalSessoes."""
    return Presenca(fonte_id=F_API, id_fonte=f"{pid}|{periodo}", url=PRESENCA_PAGINA, parlamentar=pid, ano=int(periodo[:4]),
                    mes=int(periodo[5:7]) if len(periodo) == 7 else None, sessoes=total, presencas=presente, ausencias=ausente, detalhes={"licenca": licenca})


def presencas_do_ano(guardados: dict, ano: int) -> list[Presenca]:
    """`guardados` {(id, "AAAA-MM"): [presente, licenca, ausente]} -> `Presenca` por mês e por ano, só dos meses com sessão."""
    somas: dict = defaultdict(lambda: [0, 0, 0])
    registros = []
    for (i, periodo), c in sorted(guardados.items()):
        if periodo[:4] != str(ano) or not sum(c):
            continue
        registros.append(presenca(i, periodo, c[0], c[2], c[1], sum(c)))
        for k in range(3):
            somas[i][k] += c[k]
    for i, c in sorted(somas.items()):
        registros.append(presenca(i, str(ano), c[0], c[2], c[1], sum(c)))
    return registros


def presenca_do_mes(coletor, matricula: str, mes: int, ano: int) -> list[dict]:
    return coletor.get(PRESENCA_API.format(matricula=matricula, mes=mes, ano=ano), timeout=60).json()


def ler_presencas(coletor, deputados: list[dict], ano: int, guardados: dict) -> None:
    """Preenche `guardados` com o que falta: meses sem leitura, os dois últimos do período (ou todos, na coleta completa)."""
    ultimo = coletor.hoje.month if ano == coletor.hoje.year else 12
    refazer = {f"{ano}-{m:02d}" for m in (range(1, ultimo + 1) if coletor.completa else range(max(1, ultimo - 1), ultimo + 1))}
    pendentes = [(d["id"], f"{ano}-{m:02d}") for d in deputados for m in range(1, ultimo + 1)
                 if (d["id"], f"{ano}-{m:02d}") not in guardados or f"{ano}-{m:02d}" in refazer]

    def um(par):
        id_dep, periodo = par
        bruto = presenca_do_mes(coletor, id_dep, int(periodo[5:]), ano)
        guardados[par] = contar_presenca(bruto)
        if bruto and _gravando() and "presenca" not in _amostrados:
            _amostrados.add("presenca")
            _amostra(coletor, "estadual_sp_presenca", PRESENCA_API, {"registros": bruto[:6]})

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(um, pendentes))


# ---------------------------------------------------------------- normas legais com autoria

def pegar_json(coletor, caminho: str, **params):
    """GET na API do portal; 404 e corpo vazio viram None."""
    try:
        r = coletor.get(f"{API}{caminho}", params=params or None, timeout=60)
    except PrazoEsgotado:
        raise
    except Exception as e:  # noqa: BLE001
        if getattr(getattr(e, "response", None), "status_code", None) == 404:
            return None
        raise
    return r.json() if r.content.strip() else None


def paginas(coletor, caminho: str, **params):
    pagina = 0
    while True:
        d = pegar_json(coletor, caminho, page=pagina, size=TAMANHO_PAGINA, **params) or {}
        yield from d.get("content") or []
        pagina += 1
        if d.get("last", True) or pagina >= d.get("totalPages", 0):
            return


def curta(texto, limite: int = LIMITE_EMENTA) -> str | None:
    t = " ".join((texto or "").split())
    return (t if len(t) <= limite else t[:limite].rsplit(" ", 1)[0] + "...") or None


def precisa_do_detalhe(p: dict, matriculas: set) -> bool:
    """A listagem só traz o autor principal: projeto de vários autores ou de deputado em exercício tem os autores lidos no detalhe."""
    return p.get("tipoAutorPrincipal") == "varios" or str(p.get("numeroAutorPrincipal")) in matriculas


def norma_do_detalhe(d: dict, matriculas: set) -> tuple[str, dict] | None:
    """(id da norma no portal, norma) de um projeto que virou norma, com os deputados em exercício entre os autores (pela matrícula);
    None se não virou norma ou nenhum autor é deputado em exercício."""
    ids = sorted({str(a["matricula"]) for a in d.get("autores") or [] if str(a.get("matricula")) in matriculas})
    m = re.match(r"\s*(.+?)\s+n[ºo°]\s*([\d.]+),\s*de\s*(\d\d/\d\d/\d{4})", d.get("descricaoNorma") or "")
    achado = re.fullmatch(r"/norma/(\d+)", d.get("urlNorma") or "")
    if not (d.get("transformadoNorma") and ids and m and achado):
        return None
    data = normalizar.data_br_iso(m[3])
    return achado[1], {"tipo": m[1], "numero": int(m[2].replace(".", "")), "ano": int(data[:4]) if data else None, "data": data,
                       "ementa": curta(d.get("resumo")), "situacao": None, "idsDeputados": ids, "fonte": f"{SITE}{achado[0]}",
                       "projeto": d.get("descricao"), "linkProjeto": f"{SITE}/propositura/?id={d['idProcesso']}"}


def norma(ano: int, nid: str, n: dict) -> Norma:
    """`n` no formato de `normas_<ano>.json`; `ano` = o do arquivo (o da norma fica em `detalhes.ano`)."""
    return Norma(fonte_id=F_PROCESSO, id_fonte=str(nid), url=n.get("fonte"), ano=ano, casa=CASA, tipo=n.get("tipo"),
                 numero=None if n.get("numero") is None else str(n["numero"]), data=n.get("data"), ementa=n.get("ementa"),
                 detalhes={"ano": n.get("ano"), "idsDeputados": n.get("idsDeputados") or [], "projeto": n.get("projeto"), "linkProjeto": n.get("linkProjeto")})


def norma_antiga(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"tipo": r.get("tipo"), "numero": int(r["numero"]) if str(r.get("numero") or "").isdigit() else None, "ano": d.get("ano"), "data": r.get("data"),
            "ementa": r.get("ementa"), "situacao": None, "idsDeputados": d.get("idsDeputados") or [], "fonte": r.get("url"), "projeto": d.get("projeto"),
            "linkProjeto": d.get("linkProjeto")}


def normas_candidatas(coletor, matriculas: set, anos) -> dict:
    """{idProcesso: item da listagem} dos projetos que viraram norma (PL, PLC, PR, PDL, PEC de cada ano) e interessam a algum deputado."""
    achadas = {}
    for ano in anos:
        for tipo in TIPOS_NORMA:
            for p in paginas(coletor, "/processo", listaIdTipoProcesso=tipo, transformadoNorma="true", ano=ano):
                if precisa_do_detalhe(p, matriculas):
                    achadas[p["idProcesso"]] = p
    return achadas


# ---------------------------------------------------------------- pautas e atas (plenário e comissões)

def como_lista(x) -> list:
    return x if isinstance(x, list) else [x] if x else []


def item_pauta(sessao: dict, pautas: list[dict], ordens: list[dict]) -> dict | None:
    arquivos = [{"nome": comum.compactar(p.get("titulo")) or "Pauta da sessão", "url": p["urlDocumento"]} for p in pautas if p.get("urlDocumento")]
    arquivos += [{"nome": comum.compactar(o.get("txTitulo")) or "Ordem do dia", "url": o["urlDocumento"]} for o in ordens if o.get("urlDocumento")]
    if not arquivos:
        return None
    return {"id": str(sessao["id"]), "reuniao": f"s{sessao['id']}", "origem": "plenario", "tipo": "ordem-do-dia", "titulo": sessao["titulo"],
            "data": normalizar.data_iso(sessao["dtInicio"]), "arquivos": arquivos, "fonte": arquivos[0]["url"]}


def item_ata(sessao: dict, integra: dict | None) -> dict | None:
    if not integra or not integra.get("urlIntegra"):
        return None
    arquivos = [{"nome": comum.compactar(integra.get("tituloIntegra")) or "Íntegra da sessão", "url": integra["urlIntegra"]}]
    if integra.get("urlIntegraDO"):
        arquivos.append({"nome": "Íntegra no Diário Oficial", "url": integra["urlIntegraDO"]})
    return {"id": str(sessao["id"]), "reuniao": f"s{sessao['id']}", "origem": "plenario", "tipo": "atas", "titulo": sessao["titulo"],
            "data": normalizar.data_iso(sessao["dtInicio"]), "arquivos": arquivos, "fonte": integra["urlIntegra"]}


def ler_sessao(coletor, sessao: dict) -> list[dict]:
    """Pauta, ordem do dia e íntegra (ata) de uma sessão plenária; só pede o que os indicadores da consulta dizem que existe."""
    base = f"/sessoes-plenarias/{sessao['id']}"
    pauta = pegar_json(coletor, f"{base}/pauta") if sessao.get("temPauta") else None
    ordem = pegar_json(coletor, f"{base}/ordem-do-dia") if sessao.get("temOrdemDoDia") else None
    integra = pegar_json(coletor, f"{base}/integra") if sessao.get("temIntegra") else None
    if pauta and ordem and integra and _gravando() and "sessoes" not in _amostrados:
        _amostrados.add("sessoes")
        un = como_lista
        recorte = lambda d, chaves: {k: d.get(k) for k in chaves}  # noqa: E731
        _amostra(coletor, "estadual_sp_sessoes", f"{API}/sessoes-plenarias/<id>/pauta", {
            "sessao": recorte(sessao, ("id", "titulo", "dtInicio", "temPauta", "temOrdemDoDia", "temIntegra")),
            "pauta": recorte(un(pauta)[0], ("titulo", "urlDocumento")), "ordemDoDia": recorte(un(ordem)[0], ("txTitulo", "urlDocumento")), "integra": integra})
    return [i for i in (item_pauta(sessao, como_lista(pauta), como_lista(ordem)), item_ata(sessao, integra)) if i]


def itens_comissoes(reunioes: list[dict]) -> list[dict]:
    """Pauta e ata de reuniões de comissão: um item por documento que tem arquivo publicado."""
    achados = []
    for r in reunioes:
        colegiados = ", ".join(c.get("sigla") or c.get("nome") or "" for c in r.get("colegiadosRelacionados") or []).strip(", ")
        for d in r.get("documentosReuniao") or []:
            tipo = DOCUMENTOS_COMISSAO.get(d.get("tipo"))
            url = d.get("linkArquivo") or d.get("linkArquivoPDF")
            if not (tipo and url and r.get("dtReuniao")):
                continue
            nome = comum.compactar(d.get("descricao")) or d["tipo"]
            achados.append({"id": str(d["idDocumento"]), "reuniao": f"c{r['idReuniao']}", "origem": "comissao", "tipo": tipo,
                            "titulo": comum.compactar(f"{colegiados} - {r.get('tituloReuniao') or 'Reunião'} nº {r.get('nuReuniao') or ''}"),
                            "data": normalizar.data_iso(r["dtReuniao"]), "arquivos": [{"nome": nome, "url": url}], "fonte": url,
                            "situacao": (r.get("status") or {}).get("txNome")})
    return achados


# item de pauta ou ordem do dia: "1 - [Votação adiada - ]PL 912/2026 Autoria:". Exigir "Autoria:" deixa de fora o projeto só citado em ementa
ITEM_DA_PAUTA = re.compile(r"(?<![\w/])(PLC|PL|PEC|PDL|PR) (\d+)/((?:19|20)\d\d) Autoria:")


def projetos_do_documento(pagina: str) -> list[dict]:
    """[{tipo, numero, ano}] dos itens de um documento HTML de pauta, ordem do dia ou pauta de comissão, sem repetir."""
    texto = comum.limpar(pagina)
    return [{"tipo": t, "numero": int(n), "ano": int(a)} for t, n, a in dict.fromkeys(ITEM_DA_PAUTA.findall(texto))]


def documentos_da_pauta(item: dict) -> list[dict]:
    if item.get("tipo") != "ordem-do-dia" or "cancel" in normalizar.sem_acento(item.get("situacao") or ""):
        return []
    return [a for a in item["arquivos"] if a["url"].lower().endswith((".html", ".htm"))]


def preencher_processos(itens: dict, anterior: dict, hoje: date, arquivos_de, ler_arquivo) -> int:
    """Preenche `processos` (com a `url` do documento) e `lidos` (documentos já lidos) dos itens de pauta. `arquivos_de(item)` diz quais
    arquivos têm projetos e `ler_arquivo(arquivo)` devolve [{tipo, numero, ano, ...}]. O que o arquivo anterior já leu não é baixado de novo;
    documento com erro fica fora de `lidos` e é tentado na próxima coleta. Devolve quantos falharam."""
    corte, falhas = (hoje - timedelta(days=comum.LER_PROCESSOS_DIAS)).isoformat(), 0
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


def ler_processos(coletor, itens: dict, anterior: dict, hoje: date) -> int:
    def ler_arquivo(a):
        pagina = coletor.baixar(a["url"], timeout=60).decode("utf-8", "replace")
        emendas = normalizar.sem_acento(a["nome"]).startswith("pauta para emendas")
        achados = projetos_do_documento(pagina)
        fins = [m.end() for m in re.finditer("Autoria:", pagina)]
        if achados and fins and _gravando() and "pauta_doc" not in _amostrados:
            _amostrados.add("pauta_doc")
            _amostra(coletor, "estadual_sp_pauta_doc", f"{SITE}/legis/docs/<ano>/<mês>/<dia>/<id>.html",
                     {"url": a["url"], "html": pagina[max(pagina.find("<body"), 0):fins[:3][-1]]})
        return [{**p, **({"fase": "pauta para emendas e recursos"} if emendas else {})} for p in achados]

    return preencher_processos(itens, anterior, hoje, documentos_da_pauta, ler_arquivo)


def fonte_do_item(item: dict) -> str:
    if item.get("origem") == "comissao":
        return F_REUNIOES
    return F_INTEGRA if item.get("tipo") == "atas" else F_SESSOES


def sessao(ano: int, item: dict) -> Sessao:
    """`item` no formato de item de `pautas_<ano>.json`; `ano` = o do arquivo."""
    detalhes = {k: item.get(k) for k in ("id", "reuniao", "origem", "tipo")}
    detalhes["arquivos"] = item.get("arquivos") or []
    for campo in ("situacao", "lidos", "processos"):
        if campo in item:
            detalhes[campo] = item[campo]
    return Sessao(fonte_id=fonte_do_item(item), id_fonte=f"{item['tipo']}|{item['id']}", url=item.get("fonte"), ano=ano, casa=CASA, data=item.get("data"),
                  tipo="ata" if item.get("tipo") == "atas" else "pauta", titulo=item.get("titulo"), detalhes=detalhes)


def item_antigo(r: dict) -> dict:
    """O item de `pautas_<ano>.json` antigo a partir do registro gravado."""
    d = r.get("detalhes") or {}
    item = {"id": d.get("id"), "reuniao": d.get("reuniao"), "origem": d.get("origem"), "tipo": d.get("tipo"), "titulo": r.get("titulo"), "data": r.get("data"),
            "arquivos": d.get("arquivos") or [], "fonte": r.get("url")}
    for campo in ("situacao", "lidos", "processos"):
        if campo in d:
            item[campo] = d[campo]
    return item


def sessao_lida(ano: int, rid: str, lida_em: str | None, falha_em: str | None) -> SessaoLida:
    return SessaoLida(fonte_id=F_SESSOES, id_fonte=str(rid), ano=ano, lida_em=lida_em, falha_em=falha_em)


# ---------------------------------------------------------------- etapas

_amostrados: set = set()   # amostras de contrato já gravadas nesta execução (MB_GRAVAR_AMOSTRAS=1)


def _gravando() -> bool:
    return os.environ.get("MB_GRAVAR_AMOSTRAS") == "1"


def _amostra(coletor, nome: str, fonte: str, amostra: dict) -> None:
    coletor.gravar_amostra(nome, {"fonte": fonte, "capturadoEm": coletor.hoje.isoformat(), "amostra": amostra})


def deputados(coletor) -> None:
    texto = coletor.baixar(DEPUTADOS_XML, timeout=300)
    atuais = parse_deputados(texto)
    if not atuais:
        coletor.avisar("SP: lista de deputados vazia")
        return
    parlamentares = []
    try:
        parlamentares = coletor.get(PARLAMENTARES_API, params={"filtroLegislatura": comum.LEGISLATURA_NUMERO, "filtroEmExercicioPesquisa": "S"},
                                    timeout=60).json().get("content") or []
        fotos_por_matricula = fotos(parlamentares)
    except PrazoEsgotado:
        raise
    except Exception as e:  # noqa: BLE001
        coletor.avisar(f"SP: sem fotos ({e})")
        fotos_por_matricula = {}
    civis = {d["id"]: d["nomeCivil"] for d in comum.deputados(coletor)}
    registros = [parlamentar(d["id"], d["fonte"], d["nome"], civis.get(d["id"]), d["partido"], fotos_por_matricula.get(d["id"]), d["email"], ordem, d["idAutor"])
                 for ordem, d in enumerate(atuais)]
    coletor.substituir("parlamentar", None, registros)
    if _gravando():
        achados = re.findall(r"<Deputado>.*?</Deputado>", texto.decode("utf-8"), re.S)[:2]
        achados = [re.sub(r"<(Biografia|txAreaAtuacao|txBaseEleitoral)>.*?</\1>", "", a, flags=re.S) for a in achados]
        _amostra(coletor, "estadual_sp_deputados", DEPUTADOS_XML, {
            "xml": "<Deputados>" + "".join(achados) + "</Deputados>",
            "parlamentares": [{k: p.get(k) for k in ("nuMatricula", "txNomeParlamentar", "txFoto", "txEmail", "txPartido")} for p in parlamentares[:2]]})
    print(f"SP: {len(registros)} deputados")


def proposicoes(coletor) -> None:
    hoje = coletor.hoje
    anos = [a for a in range(PRIMEIRO_ANO, hoje.year + 1) if not coletor.ano_encerrado("proposicao", a)]
    lista = comum.deputados(coletor)
    if not anos or not lista:
        return
    proposituras = ler_proposituras(coletor.baixar(PROPOSITURAS_ZIP, timeout=300), min(anos))
    if not proposituras:
        raise RuntimeError("proposituras.zip sem propositura; mantém o anterior")
    autores = ler_autores(coletor.baixar(AUTORES_ZIP, timeout=300), proposituras)
    por_ano = materias_por_ano(proposituras, autores, lista, lambda nomes, deputados: coletor.ligar(nomes, deputados))
    for ano in anos:
        materias = por_ano.get(ano, {})
        coletor.substituir("proposicao", ano, [proposicao(ano, doc, m) for doc, m in materias.items()])
        coletor.gravar([comum.coleta_arquivo(F_PROPOSITURAS, "materias", ano, hoje)])
        print(f"SP: {ano} proposições {len(materias)}")
    if _gravando():
        pequenas = dict([(k, v) for k, v in proposituras.items() if autores.get(k)][:3])
        _amostra(coletor, "estadual_sp_proposituras", PROPOSITURAS_ZIP, {"proposituras": pequenas, "autores": {k: sorted(autores[k]) for k in pequenas}})


def normas(coletor) -> None:
    hoje = coletor.hoje
    lista = comum.deputados(coletor)
    matriculas = {d["id"] for d in lista}
    agora = hoje.isoformat()
    vistos = {r["id_fonte"]: r["dia"] for r in coletor.armazem.ler(coletor.CHAVE, "norma_vista")}
    anos = {a: {r["id_fonte"]: norma_antiga(r) for r in coletor.armazem.ler(coletor.CHAVE, "norma", a)} for a in range(PRIMEIRO_ANO, hoje.year + 1)}
    candidatas = normas_candidatas(coletor, matriculas, range(PRIMEIRO_ANO, hoje.year + 1))
    fila = [p for pid, p in sorted(candidatas.items(), reverse=True) if str(pid) not in vistos]
    novas = 0
    falhas = []
    amostrada = False

    def gravar():
        for ano, lote in anos.items():
            if lote:
                coletor.substituir("norma", ano, [norma(ano, nid, n) for nid, n in lote.items()])
                coletor.gravar([comum.coleta_arquivo(F_PROCESSO, "normas", ano, hoje)])
        coletor.gravar([NormaVista(fonte_id=F_NORMAS, id_fonte=pid, url=f"{API}/processo", dia=dia) for pid, dia in vistos.items()])
        coletor.gravar([comum.coleta_arquivo(F_NORMAS, "normas_vistas", None, hoje)])

    def um(p):
        try:
            return p, pegar_json(coletor, f"/processo/detalhes/todos/{p['tipoProcesso']}/{p['anoTipo']}/{p['numeroTipo']}")
        except PrazoEsgotado:
            raise
        except Exception:  # noqa: BLE001
            return p, False

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            for n, (p, d) in enumerate(pool.map(um, fila), 1):
                if d is False:
                    falhas.append(p["idProcesso"])
                    continue
                achada = norma_do_detalhe(d, matriculas) if d else None
                vistos[str(p["idProcesso"])] = agora
                if achada:
                    nid, norma_nova = achada
                    for lote in anos.values():
                        lote.pop(nid, None)
                    anos.setdefault(norma_nova["ano"] or hoje.year, {})[nid] = norma_nova
                    novas += 1
                    if _gravando() and not amostrada:
                        amostrada = True
                        chaves = ("idProcesso", "descricao", "resumo", "transformadoNorma", "urlNorma", "descricaoNorma")
                        _amostra(coletor, "estadual_sp_normas", f"{API}/processo/detalhes/todos/<sigla>/<ano>/<número>", {
                            "lista": [p], "detalhe": {**{k: d.get(k) for k in chaves}, "autores": [{k: a.get(k) for k in ("matricula", "nome")} for a in d["autores"]]}})
                if n % 100 == 0:
                    gravar()
                    print(f"SP: normas {n}/{len(fila)} projetos lidos", flush=True)
    finally:
        gravar()
    print(f"SP: {sum(len(n) for n in anos.values())} normas de autoria de deputado ({novas} novas; {len(fila)} projetos lidos de {len(candidatas)} candidatos)")
    if falhas:
        coletor.avisar(f"SP: a API respondeu erro no detalhe de {len(falhas)} projetos (tentados de novo na próxima coleta)")


def _estado_do_ano(coletor, ano: int) -> dict:
    lidas, falhas = {}, {}
    for r in coletor.armazem.ler(coletor.CHAVE, "sessao_lida", ano):
        if r.get("lida_em"):
            lidas[r["id_fonte"]] = r["lida_em"]
        if r.get("falha_em"):
            falhas[r["id_fonte"]] = r["falha_em"]
    return {"itens": {r["id_fonte"]: item_antigo(r) for r in coletor.armazem.ler(coletor.CHAVE, "sessao", ano)}, "lidas": lidas, "falhas": falhas,
            "_novo": not coletor.ano_encerrado("sessao", ano)}


def _gravar_pautas(coletor, ano: int, e: dict) -> None:
    coletor.substituir("sessao", ano, [sessao(ano, i) for i in e["itens"].values()])
    coletor.substituir("sessao_lida", ano, [sessao_lida(ano, rid, e["lidas"].get(rid), e["falhas"].get(rid)) for rid in sorted(set(e["lidas"]) | set(e["falhas"]))])
    coletor.gravar([comum.coleta_arquivo(F_SESSOES, "pautas", ano, coletor.hoje)])


def pautas_e_atas(coletor) -> None:
    hoje = coletor.hoje
    agora = hoje.isoformat()
    estado = {ano: _estado_do_ano(coletor, ano) for ano in range(PRIMEIRO_ANO, hoje.year + 1)}
    anteriores = {ano: dict(e["itens"]) for ano, e in estado.items()}
    sem_ler = 0
    recentes = (hoje - timedelta(days=comum.RELER_SESSOES_DIAS)).isoformat()
    recentes_falha = (hoje - timedelta(days=comum.RELER_FALHA_DIAS)).isoformat()
    pendentes = []
    for ano, e in estado.items():
        if not e["_novo"]:
            continue
        try:
            sessoes = list(paginas(coletor, "/sessoes-plenarias/consulta", ano=ano))
        except PrazoEsgotado:
            raise
        except Exception as ex:  # noqa: BLE001
            coletor.avisar(f"SP: lista de sessões plenárias {ano}: {ex}")
            continue
        pendentes += [(ano, x) for x in sessoes
                      if x.get("dtInicio") and (str(x["id"]) not in e["lidas"] or coletor.completa or (normalizar.data_iso(x["dtInicio"]) or "") >= recentes)
                      and e["falhas"].get(str(x["id"]), "") <= recentes_falha]
    lidas = 0

    def uma(par):
        ano, x = par
        try:
            return ano, x, ler_sessao(coletor, x)
        except PrazoEsgotado:
            raise
        except Exception:  # noqa: BLE001
            return ano, x, None

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            for ano, x, itens in pool.map(uma, sorted(pendentes, key=lambda p: p[1]["dtInicio"], reverse=True)):
                e, rid = estado[ano], str(x["id"])
                if itens is None:
                    e["falhas"][rid] = agora
                    continue
                e["itens"] = {k: v for k, v in e["itens"].items() if v.get("reuniao") != f"s{x['id']}"}
                e["itens"].update({f"{i['tipo']}|{i['id']}": i for i in itens})
                e["lidas"][rid] = agora
                e["falhas"].pop(rid, None)
                lidas += 1
        for ano, e in estado.items():
            if not e["_novo"]:
                continue
            reunioes = list(paginas(coletor, "/colegiado/reunioes", ano=ano))
            e["itens"] = {k: v for k, v in e["itens"].items() if v.get("origem") != "comissao"}
            e["itens"].update({f"{i['tipo']}|{i['id']}": i for i in itens_comissoes(reunioes)})
            sem_ler += ler_processos(coletor, e["itens"], anteriores[ano], hoje)
            if _gravando() and "reunioes" not in _amostrados:
                com_arquivo = [r for r in reunioes if {i["tipo"] for i in itens_comissoes([r])} >= {"ordem-do-dia"}][:2]
                if com_arquivo:
                    _amostrados.add("reunioes")
                    chaves = ("idReuniao", "nuReuniao", "tituloReuniao", "dtReuniao", "status", "colegiadosRelacionados")
                    docs = ("idDocumento", "tipo", "descricao", "linkArquivo", "linkArquivoPDF")
                    _amostra(coletor, "estadual_sp_reunioes", f"{API}/colegiado/reunioes", {"reunioes": [
                        {**{k: r[k] for k in chaves}, "documentosReuniao": [{k: d.get(k) for k in docs} for d in r["documentosReuniao"]]} for r in com_arquivo]})
    finally:
        for ano, e in estado.items():
            if e["_novo"]:
                _gravar_pautas(coletor, ano, e)
    contagem = {}
    for e in estado.values():
        for i in e["itens"].values():
            contagem[(i["origem"], i["tipo"])] = contagem.get((i["origem"], i["tipo"]), 0) + 1
    print(f"SP: pautas e atas {sum(contagem.values())} ({', '.join(f'{o} {t} {n}' for (o, t), n in sorted(contagem.items()))}); {lidas} sessões lidas agora")
    falhas = sum(len(e["falhas"]) for e in estado.values())
    if sem_ler:
        coletor.avisar(f"SP: {sem_ler} documentos de pauta não puderam ser lidos")
    if falhas:
        coletor.avisar(f"SP: pauta ou ata de {falhas} sessões plenárias respondeu erro; tentadas de novo em {comum.RELER_FALHA_DIAS} dias")


def presencas(coletor) -> None:
    hoje = coletor.hoje
    lista = comum.deputados(coletor)
    if not lista:
        coletor.avisar("SP: presença sem deputados gravados")
        return
    total = 0
    for ano in (hoje.year - 1, hoje.year) if hoje.month == 1 else (hoje.year,):
        guardados = {(p.parlamentar, f"{ano}-{p.mes:02d}"): [p.presencas or 0, p.detalhes.get("licenca") or 0, p.ausencias or 0]
                     for p in coletor.armazem.ler_modelos(coletor.CHAVE, Presenca, ano) if p.mes is not None}
        try:
            ler_presencas(coletor, lista, ano, guardados)
        finally:
            registros = presencas_do_ano(guardados, ano)
            coletor.substituir("presenca", ano, registros)
            coletor.gravar([comum.coleta_arquivo(F_API, "presenca", None, hoje)])
        total += len(registros)
    print(f"SP: presença {total} linhas")


def etapas(coletor) -> list:
    return [("deputados", lambda: deputados(coletor)), ("proposições", lambda: proposicoes(coletor)),
            ("normas com autoria", lambda: normas(coletor)), ("pautas e atas", lambda: pautas_e_atas(coletor)), ("presença", lambda: presencas(coletor))]


# ---------------------------------------------------------------- contratos (amostras reais em tests/fixtures/contratos)

def conferir_deputados(registro: dict):
    achados = parse_deputados(registro["xml"].encode("utf-8"))
    falhas = [] if achados else ["nenhum deputado em exercício"]
    for d in achados:
        falhas += comum.campos_vazios(d, ("id", "nome", "partido", "idAutor"), "deputado")
    if not fotos(registro["parlamentares"]):
        falhas.append("parlamentar-portal sem txFoto")
    return falhas, []


def conferir_presenca(registro: dict):
    falhas = [] if registro["registros"] else ["nenhuma sessão"]
    for r in registro["registros"]:
        falhas += comum.campos_vazios(r, ("idSessaoPlenaria", "data", "situacao"), "presença")
    return falhas, []


def conferir_proposituras(registro: dict):
    falhas = [] if registro["proposituras"] else ["nenhuma propositura"]
    for doc, p in registro["proposituras"].items():
        falhas += comum.campos_vazios(p, ("natureza", "ano", "numero", "ementa", "data"), "propositura")
        if not registro["autores"].get(doc):
            falhas.append("propositura sem autor")
    return falhas, []


def conferir_normas(registro: dict):
    falhas = []
    d = registro["detalhe"]
    matriculas = {str(a["matricula"]) for a in d["autores"] if a["matricula"]}
    achada = norma_do_detalhe(d, matriculas)
    if not achada:
        return ["detalhe do projeto sem urlNorma, descricaoNorma ou autor com matrícula"], []
    falhas += comum.campos_vazios(achada[1], ("tipo", "numero", "ano", "data", "ementa", "fonte", "idsDeputados"), "norma")
    if not any(precisa_do_detalhe(p, matriculas) for p in registro["lista"]):
        falhas.append("listagem de /processo sem autor principal (tipoAutorPrincipal, numeroAutorPrincipal)")
    for p in registro["lista"]:
        falhas += comum.campos_vazios(p, ("idProcesso", "tipoProcesso", "anoTipo", "numeroTipo"), "projeto da listagem")
    return falhas, []


def conferir_sessoes(registro: dict):
    x = registro["sessao"]
    pauta = item_pauta(x, [registro["pauta"]], [registro["ordemDoDia"]])
    ata = item_ata(x, registro["integra"])
    if not (pauta and ata):
        return ["sessão sem pauta, ordem do dia ou íntegra (urlDocumento, urlIntegra)"], []
    return comum.campos_vazios(pauta, ("titulo", "data", "fonte"), "pauta") + comum.campos_vazios(ata, ("titulo", "data", "fonte"), "ata"), []


def conferir_pauta_doc(registro: dict):
    return ([] if projetos_do_documento(registro["html"]) else ["nenhum item de projeto reconhecido no documento da pauta"]), []


def conferir_reunioes(registro: dict):
    itens = itens_comissoes(registro["reunioes"])
    if not itens:
        return ["nenhuma reunião de comissão com pauta ou ata em arquivo (documentosReuniao.linkArquivo)"], []
    falhas = []
    for i in itens:
        falhas += comum.campos_vazios(i, ("titulo", "data", "fonte"), "documento de reunião")
    return falhas, []


CONTRATOS_LEGISLATIVO = [
    {"nome": "estadual_sp_deputados", "fonte": DEPUTADOS_XML, "buscar": None, "usados": [], "html": conferir_deputados},
    {"nome": "estadual_sp_presenca", "fonte": PRESENCA_API, "buscar": None, "usados": [], "html": conferir_presenca},
    {"nome": "estadual_sp_proposituras", "fonte": PROPOSITURAS_ZIP, "buscar": None, "usados": [], "html": conferir_proposituras},
    {"nome": "estadual_sp_normas", "fonte": f"{API}/processo/detalhes/todos/<sigla>/<ano>/<número>", "buscar": None, "usados": [], "html": conferir_normas},
    {"nome": "estadual_sp_sessoes", "fonte": f"{API}/sessoes-plenarias/<id>/pauta", "buscar": None, "usados": [], "html": conferir_sessoes},
    {"nome": "estadual_sp_pauta_doc", "fonte": f"{SITE}/legis/docs/<ano>/<mês>/<dia>/<id>.html", "buscar": None, "usados": [], "html": conferir_pauta_doc},
    {"nome": "estadual_sp_reunioes", "fonte": f"{API}/colegiado/reunioes", "buscar": None, "usados": [], "html": conferir_reunioes},
]
