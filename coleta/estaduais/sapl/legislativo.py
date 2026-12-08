"""Assembleias estaduais que usam o SAPL (sistema do Interlegis, API REST em JSON aberta e igual em todas): deputados, projetos, tramitação e
votações nominais.

Porte da parte SAPL de `scripts/coletar_estaduais.py`. A lista de UFs e hosts vem de `fontes/estaduais-sapl.yaml` (`comum.assembleias`). Cada UF é uma
etapa do coletor (`assembleia`), e dentro dela cada parte falha sozinha (`avisar`), sem derrubar as outras; só o prazo esgotado interrompe a coleta.

Registros (`fonte_id` = `estaduais-sapl.sapl_estadual_<UF>`, `casa` = `al<uf>`; `url` = página no SAPL da Assembleia):
- `Parlamentar` (deputados em exercício; `id_fonte` = id do SAPL): `detalhes.titular` e `detalhes.ordem` (posição na lista, por id); `legislatura` = número.
- `Proposicao` (projetos de lei, emendas à Constituição e medidas provisórias de que algum deputado em exercício é autor; `id_fonte` = id da matéria; ano
  = ano da consulta): `autores` = os deputados; `detalhes`: `tipoDescricao`, `emTramitacao`, `linkTexto`, `idsAutores` (ids de autor do SAPL) e `ano`
  (só se a matéria tiver outro ano). `url` = `linkTexto` ou a página da matéria.
- `Tramitacao` (`id_fonte` = "<id da matéria>#<posição>", em ordem cronológica): `descricao` = texto, `orgao`.
- `Visto` (`arquivo` = "materias"): dia em que a tramitação da matéria foi lida; `ColetaArquivo` (`arquivo` = "materias"): `coletadoEm` do ano.
- `Votacao` (votação nominal desde o início da legislatura; `id_fonte` = id da votação): `proposicao` = id da matéria, `resultado` = nome do resultado,
  `detalhes`: `aprovada` (1, 0 ou ausente), `sim`, `nao`, `abstencoes`; `Voto` (`id_fonte` = "<votação>#<posição>"; `parlamentar` = id do deputado,
  `detalhes.ordem`).
- `MateriaVotada` (descrição das matérias votadas; nem todas são de deputados): `tipo`, `tipo_descricao`, `numero`, `ano`, `ementa`.

Leitura incremental (regras do coletor antigo): projetos de anos anteriores ao corrente só são lidos de novo quando falta a tramitação de algum ou
depois de `RENOVAR_ANO_ANTIGO_DIAS` dias; o ano corrente é lido todo dia. A tramitação (um GET por matéria) é lida só para matérias sem leitura anterior e
as que tiveram movimento desde a última coleta, no máximo `MOVIMENTOS_POR_EXECUCAO` por UF e execução. As votações refazem só as últimas 2 semanas.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from functools import partial

from coleta.adaptadores import sapl
from coleta.adaptadores.sapl import RENOVAR_ANO_ANTIGO_DIAS, TRABALHADORES
from coleta.base import PrazoEsgotado
from coleta.estaduais.sapl import comum
from coleta.estaduais.sapl.comum import (
    MOVIMENTOS_POR_EXECUCAO, TIPO_PROJETO, MateriaVotada, casa, da_uf, fonte_id, link_materia, link_parlamentar,
    substituir_uf)
from nucleo import normalizar
from nucleo.esquemas import Autor, Parlamentar, Proposicao, Tramitacao, Votacao, Voto


def _numero(v):
    return int(v) if isinstance(v, str) and v.isdigit() else v


# ---------------------------------------------------------------- deputados

def legislatura_atual(coletor, host: str) -> dict:
    hoje = coletor.hoje.isoformat()
    for linha in sapl.get(coletor, host, "parlamentares/legislatura", page_size=10)["results"]:
        if linha["data_inicio"] <= hoje <= linha["data_fim"]:
            return linha
    raise RuntimeError("legislatura atual não encontrada")


def coletar_deputados(coletor, host: str, leg: dict) -> list[dict]:
    """Deputados com mandato em vigor hoje (titulares e suplentes em exercício), no formato do `deputados.json` antigo."""
    hoje = coletor.hoje.isoformat()
    ids = {}
    for m in sapl.paginar(coletor, host, "parlamentares/mandato", legislatura=leg["id"]):
        ini, fim = m.get("data_inicio_mandato") or "0000", m.get("data_fim_mandato") or "9999"
        if ini <= hoje <= fim:
            ids[m["parlamentar"]] = m
    deputados = []
    for pid in sorted(ids):
        try:
            p = sapl.get(coletor, host, f"parlamentares/parlamentar/{pid}")
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            coletor.avisar(f"{host}: parlamentar {pid}: {e}")
            continue
        deputados.append({"id": pid, "nome": p.get("nome_parlamentar"), "nomeCivil": p.get("nome_completo"),
                          "foto": sapl.https(p.get("fotografia")), "email": p.get("email") or None, "titular": ids[pid].get("titular")})
    return deputados


def parlamentar(uf: str, host: str, d: dict, ordem: int, legislatura) -> Parlamentar:
    return Parlamentar(fonte_id=fonte_id(uf), id_fonte=str(d["id"]), url=link_parlamentar(host, d["id"]), casa=casa(uf), uf=uf,
                       nome=d.get("nome") or d.get("nomeCivil") or str(d["id"]), nome_civil=d.get("nomeCivil"), foto=d.get("foto"), email=d.get("email"),
                       legislatura=None if legislatura is None else str(legislatura), detalhes={"titular": d.get("titular"), "ordem": ordem})


def mapa_autores(coletor, host: str, deputados: dict) -> dict:
    """id de autor -> id do deputado (só autores que são parlamentares em exercício)."""
    tipo_parlamentar = {t["id"] for t in sapl.paginar(coletor, host, "base/tipoautor") if t["descricao"].strip().lower() == "parlamentar"}
    mapa = {}
    for a in sapl.paginar(coletor, host, "base/autor"):
        if a["tipo"] in tipo_parlamentar and a.get("object_id") in deputados:
            mapa[a["id"]] = a["object_id"]
    return mapa


# ---------------------------------------------------------------- projetos e tramitação

def proposicao(uf: str, host: str, ano: int, mid: str, m: dict, nomes: dict) -> Proposicao:
    """Matéria no formato de `sapl.compactar_materia` (mais `idsDeputados`) -> registro."""
    detalhes = {k: m.get(k) for k in ("tipoDescricao", "emTramitacao", "linkTexto", "idsAutores")}
    if m.get("ano") != ano:
        detalhes["ano"] = m.get("ano")
    autores = [Autor(nome=nomes.get(str(i), str(i)), id_fonte=str(i)) for i in m.get("idsDeputados") or []]
    return Proposicao(fonte_id=fonte_id(uf), id_fonte=str(mid), url=m.get("linkTexto") or link_materia(host, mid), casa=casa(uf), tipo=m.get("tipo"),
                      numero=None if m.get("numero") is None else str(m["numero"]), ano=ano, ementa=m.get("ementa"), data=m.get("dataApresentacao"),
                      situacao=m.get("situacao"), autores=autores, detalhes=detalhes)


def tramitacoes(uf: str, host: str, ano: int, mid: str, movimentos: list[dict]) -> list[Tramitacao]:
    return [Tramitacao(fonte_id=fonte_id(uf), id_fonte=f"{mid}#{i:04d}", url=link_materia(host, mid), proposicao=str(mid), casa=casa(uf), ano=ano,
                       data=mov.get("data"), orgao=mov.get("orgao"), descricao=mov["texto"]) for i, mov in enumerate(movimentos)]


def arquivo_materias(coletor_ou_armazem, uf: str, ano: int) -> dict | None:
    """O que o `materias_<ano>.json` antigo guardava ({coletadoEm, materias, vistas}), refeito do armazém; None se o ano ainda não foi coletado."""
    coleta = [d for d in da_uf(coletor_ou_armazem, uf, "coleta_arquivo", ano) if d["arquivo"] == "materias"]
    props = da_uf(coletor_ou_armazem, uf, "proposicao", ano)
    if not coleta and not props:
        return None
    movimentos: dict[str, list] = {}
    for t in sorted(da_uf(coletor_ou_armazem, uf, "tramitacao", ano), key=lambda d: d["id_fonte"]):
        movimentos.setdefault(t["proposicao"], []).append({"data": t.get("data"), "texto": t.get("descricao"), **({"orgao": t["orgao"]} if t.get("orgao") else {})})
    materias = {}
    for p in props:
        d = p.get("detalhes") or {}
        ids = [_numero(a["id_fonte"]) for a in p.get("autores") or []]
        materias[p["id_fonte"]] = {
            "tipo": p.get("tipo"), "tipoDescricao": d.get("tipoDescricao"), "numero": _numero(p.get("numero")), "ano": d.get("ano", p.get("ano")),
            "dataApresentacao": p.get("data"), "ementa": p.get("ementa"), "situacao": p.get("situacao"), "emTramitacao": d.get("emTramitacao"),
            "linkTexto": d.get("linkTexto"), "idsAutores": d.get("idsAutores") or [], "idsDeputados": ids,
            **({"movimentos": movimentos[p["id_fonte"]]} if movimentos.get(p["id_fonte"]) else {})}
    vistas = {v["item"]: v["dia"] for v in da_uf(coletor_ou_armazem, uf, "visto", ano) if v["arquivo"] == "materias"}
    return {"coletadoEm": coleta[0]["coletado_em"] if coleta else None, "materias": materias, "vistas": vistas}


def tabelas_tramitacao(coletor, host: str) -> tuple[dict, dict]:
    """id -> descrição dos status e das unidades de tramitação (uma leitura por execução)."""
    status = {t["id"]: (t.get("descricao") or "").strip() for t in sapl.paginar(coletor, host, "materia/statustramitacao")}
    unidades = {u["id"]: (u.get("__str__") or "").strip() for u in sapl.paginar(coletor, host, "materia/unidadetramitacao")}
    return status, unidades


def movimento(t: dict, status: dict, unidades: dict) -> dict | None:
    data = normalizar.data_iso(t.get("data_tramitacao"))
    texto = " - ".join(p for p in dict.fromkeys([status.get(t.get("status"), ""), (t.get("texto") or "").strip()]) if p and p != ".")
    if not data or not texto:
        return None
    orgao = unidades.get(t.get("unidade_tramitacao_destino")) or unidades.get(t.get("unidade_tramitacao_local"))
    return {"data": data, "texto": texto, **({"orgao": orgao} if orgao else {})}


def coletar_movimentos(coletor, host: str, uf: str, itens: dict, antigo: dict | None, tabelas, desde: str | None) -> tuple[dict, bool]:
    """Tramitação de cada projeto (preenche `movimentos` nos `itens`) e as vistas atualizadas. Lê só as matérias sem leitura anterior e as que tiveram
    movimento desde a última coleta; o limite por execução espalha a primeira carga por vários dias. O segundo valor diz se o prazo acabou no meio."""
    vistas = dict((antigo or {}).get("vistas") or {})
    movs = {k: m["movimentos"] for k, m in ((antigo or {}).get("materias") or {}).items() if m.get("movimentos")}
    mexidas = set()
    if desde and antigo:
        try:
            mexidas = {str(t["materia"]) for t in sapl.paginar(coletor, host, "materia/tramitacao", data_tramitacao__gte=desde)}
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            coletor.avisar(f"{uf}: tramitações recentes: {e}")
    fila = [k for k in itens if k not in vistas] + [k for k in itens if k in mexidas and k in vistas]
    status, unidades = tabelas
    hoje = coletor.hoje.isoformat()
    esgotado = False

    def buscar(mid):
        lidas = sapl.get(coletor, host, "materia/tramitacao", materia=mid, page_size=100)["results"]
        return mid, [x for x in (movimento(t, status, unidades) for t in sorted(lidas, key=lambda t: (t["data_tramitacao"], t["id"]))) if x]

    with ThreadPoolExecutor(TRABALHADORES) as ex:
        for f in as_completed([ex.submit(buscar, k) for k in fila[:MOVIMENTOS_POR_EXECUCAO]]):
            try:
                mid, lista = f.result()
                vistas[mid] = hoje
                if lista:
                    movs[mid] = lista
                else:
                    movs.pop(mid, None)
            except PrazoEsgotado:
                esgotado = True
            except Exception as e:  # noqa: BLE001
                coletor.avisar(f"{uf}: tramitação: {e}")
    for k, m in itens.items():
        if movs.get(k):
            m["movimentos"] = movs[k]
    return {k: v for k, v in vistas.items() if k in itens}, esgotado


def gravar_materias(coletor, uf: str, host: str, ano: int, itens: dict, vistas: dict, nomes: dict) -> None:
    props, trams = [], []
    for mid, m in itens.items():
        props.append(proposicao(uf, host, ano, mid, m, nomes))
        trams += tramitacoes(uf, host, ano, mid, m.get("movimentos") or [])
    substituir_uf(coletor, uf, "proposicao", ano, props)
    substituir_uf(coletor, uf, "tramitacao", ano, trams)
    substituir_uf(coletor, uf, "visto", ano, [comum.visto(uf, ano, k, v) for k, v in vistas.items()], descartar=lambda d: d["arquivo"] == "materias")
    substituir_uf(coletor, uf, "coleta_arquivo", ano, [comum.coleta_arquivo(uf, ano, coletor.hoje.isoformat())], descartar=lambda d: d["arquivo"] == "materias")


def coletar_materias(coletor, uf: str, host: str, leg: dict, autores: dict, tipos: dict, nomes: dict) -> None:
    """Projetos da legislatura atual de que algum deputado em exercício é autor."""
    hoje = coletor.hoje
    tabelas = None
    for ano in range(int(leg["data_inicio"][:4]), hoje.year + 1):
        antigo = arquivo_materias(coletor, uf, ano)
        pendente = antigo is not None and any(k not in antigo["vistas"] for k in antigo["materias"])
        if antigo and antigo["coletadoEm"] and ano < hoje.year and not pendente \
                and (hoje - date.fromisoformat(antigo["coletadoEm"])).days < RENOVAR_ANO_ANTIGO_DIAS:
            continue
        itens = {}
        for tid, t in tipos.items():
            if not TIPO_PROJETO.match(t["descricao"]):
                continue
            for m in sapl.paginar(coletor, host, "materia/materialegislativa", ano=ano, tipo=tid):
                deps = sorted({autores[a] for a in (m.get("autores") or []) if a in autores})
                if deps:
                    itens[str(m["id"])] = {**sapl.compactar_materia(m, tipos), "idsDeputados": deps}
        tabelas = tabelas or tabelas_tramitacao(coletor, host)
        vistas, esgotado = coletar_movimentos(coletor, host, uf, itens, antigo, tabelas, antigo and antigo["coletadoEm"])
        gravar_materias(coletor, uf, host, ano, itens, vistas, nomes)
        print(f"  {uf} projetos {ano}: {len(itens)}")
        if esgotado:
            raise PrazoEsgotado("prazo de coleta esgotado")


# ---------------------------------------------------------------- votações

def resultado_aprovado(nome: str, natureza: str) -> int | None:
    if "nao votad" in normalizar.sem_acento(nome) or "retirad" in normalizar.sem_acento(nome):
        return None
    return 1 if natureza == "A" else 0 if natureza == "R" else None


def arquivo_votacoes(coletor_ou_armazem, uf: str) -> dict:
    """O `votacoes` do `votacoes.json` antigo ({id da votação: {...}}), refeito do armazém."""
    votos: dict[str, list] = {}
    for v in sorted(da_uf(coletor_ou_armazem, uf, "voto"), key=lambda d: (d["votacao"], (d.get("detalhes") or {}).get("ordem", 0))):
        votos.setdefault(v["votacao"], []).append([_numero(v["parlamentar"]), v.get("voto")])
    saida = {}
    for r in da_uf(coletor_ou_armazem, uf, "votacao"):
        d = r.get("detalhes") or {}
        saida[r["id_fonte"]] = {"data": r.get("data"), "idMateria": _numero(r.get("proposicao")), "aprovada": d.get("aprovada"), "resultado": r.get("resultado"),
                                "sim": d.get("sim"), "nao": d.get("nao"), "abstencoes": d.get("abstencoes"), "votos": votos.get(r["id_fonte"], [])}
    return saida


def registros_da_votacao(uf: str, host: str, vid: str, v: dict) -> list:
    """`Votacao` e um `Voto` por voto, de uma votação no formato do `votacoes.json` antigo."""
    link = link_materia(host, v["idMateria"]) if v.get("idMateria") else f"https://{host}/"
    ano = int(v["data"][:4])
    r = [Votacao(fonte_id=fonte_id(uf), id_fonte=str(vid), url=link, casa=casa(uf), data=v["data"], proposicao=None if v.get("idMateria") is None else str(v["idMateria"]),
                 resultado=v.get("resultado"), detalhes={k: v.get(k2) for k, k2 in (("aprovada", "aprovada"), ("sim", "sim"), ("nao", "nao"), ("abstencoes", "abstencoes"))})]
    r += [Voto(fonte_id=fonte_id(uf), id_fonte=f"{vid}#{i:04d}", url=link, ano=ano, votacao=str(vid), parlamentar=str(pid), voto=voto, detalhes={"ordem": i})
          for i, (pid, voto) in enumerate(v.get("votos") or [])]
    return r


def coletar_votacoes(coletor, uf: str, host: str, leg: dict, deputados: dict) -> None:
    """Votações com voto nominal desde o início da legislatura. A cada execução refaz só as últimas semanas; o resto vem do que já foi gravado."""
    resultados = {r["id"]: (r["nome"], r["natureza"]) for r in sapl.paginar(coletor, host, "sessao/tiporesultadovotacao")}
    cache = arquivo_votacoes(coletor, uf)
    desde = leg["data_inicio"]
    if cache:
        ultima = max(v["data"] for v in cache.values())
        desde = max(desde, (date.fromisoformat(ultima) - timedelta(days=14)).isoformat())

    votos = {}
    for v in sapl.paginar(coletor, host, "sessao/votoparlamentar", data_hora__gte=desde):
        if v["parlamentar"] in deputados and v.get("voto"):
            votos.setdefault(v["votacao"], []).append([v["parlamentar"], v["voto"]])
    novas = {}
    for vid, lista in votos.items():
        try:
            r = sapl.get(coletor, host, f"sessao/registrovotacao/{vid}")
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            coletor.avisar(f"{uf}: votação {vid}: {e}")
            continue
        nome, nat = resultados.get(r["tipo_resultado_votacao"], ("", ""))
        data = normalizar.data_iso(r["data_hora"])
        if data:
            novas[str(vid)] = {"data": data, "idMateria": r["materia"], "aprovada": resultado_aprovado(nome, nat), "resultado": nome,
                               "sim": r["numero_votos_sim"], "nao": r["numero_votos_nao"], "abstencoes": r["numero_abstencoes"], "votos": lista}
    cache.update(novas)
    por_ano: dict[int, list] = {}
    for vid, v in novas.items():
        por_ano.setdefault(int(v["data"][:4]), []).extend(registros_da_votacao(uf, host, vid, v))
    for ano, registros in sorted(por_ano.items()):
        ids = {r.id_fonte for r in registros if r.ENTIDADE == "votacao"}
        substituir_uf(coletor, uf, "votacao", ano, [r for r in registros if r.ENTIDADE == "votacao"], descartar=lambda d, ids=ids: d["id_fonte"] in ids)
        substituir_uf(coletor, uf, "voto", ano, [r for r in registros if r.ENTIDADE == "voto"], descartar=lambda d, ids=ids: d["votacao"] in ids)
    print(f"  {uf} votações nominais: {len(cache)} ({len(novas)} atualizadas)")


def coletar_materias_votadas(coletor, uf: str, host: str, tipos: dict) -> None:
    """Descrição das matérias votadas (nem todas são de autoria de deputados)."""
    votacoes = arquivo_votacoes(coletor, uf)
    cache = {d["id_fonte"] for d in da_uf(coletor, uf, "materia_votada")}
    faltam = sorted({str(v["idMateria"]) for v in votacoes.values() if v["idMateria"]} - cache)
    novas = []
    esgotado = False

    def buscar(mid):
        return mid, sapl.compactar_materia(sapl.get(coletor, host, f"materia/materialegislativa/{mid}"), tipos)

    with ThreadPoolExecutor(TRABALHADORES) as ex:
        for f in as_completed([ex.submit(buscar, m) for m in faltam]):
            try:
                mid, m = f.result()
                novas.append(MateriaVotada(fonte_id=fonte_id(uf), id_fonte=mid, url=link_materia(host, mid), ano=m["ano"], tipo=m["tipo"],
                                           tipo_descricao=m["tipoDescricao"], numero=m["numero"], ementa=m["ementa"]))
            except PrazoEsgotado:
                esgotado = True
            except Exception as e:  # noqa: BLE001
                coletor.avisar(f"{uf}: matéria votada: {e}")
    if novas:
        coletor.gravar(novas)
    print(f"  {uf} matérias votadas: {len(cache) + len(novas)} ({len(faltam)} novas)")
    if esgotado:
        raise PrazoEsgotado("prazo de coleta esgotado")


# ---------------------------------------------------------------- uma Assembleia

def assembleia(coletor, uf: str, host: str) -> None:
    print(f"{uf} ({host})")
    leg = legislatura_atual(coletor, host)
    deputados = coletar_deputados(coletor, host, leg)
    if not deputados:
        raise RuntimeError("nenhum deputado em exercício")
    por_id = {d["id"]: d for d in deputados}
    tipos = sapl.tipos_materia(coletor, host)
    substituir_uf(coletor, uf, "parlamentar", None, [parlamentar(uf, host, d, i, leg["numero"]) for i, d in enumerate(deputados)])
    print(f"  {uf} deputados em exercício: {len(deputados)}")
    nomes = {str(i): d["nome"] for i, d in por_id.items() if d.get("nome")}
    autores = mapa_autores(coletor, host, por_id)
    for etapa in (partial(coletar_materias, coletor, uf, host, leg, autores, tipos, nomes),
                  partial(coletar_votacoes, coletor, uf, host, leg, por_id),
                  partial(coletar_materias_votadas, coletor, uf, host, tipos)):
        try:
            etapa()
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001  cada parte falha sozinha, sem derrubar as outras
            coletor.avisar(f"{uf}: {e}")


def etapas(coletor) -> list:
    return [(uf, partial(assembleia, coletor, uf, host)) for uf, host in coletor.assembleias.items()]


CONTRATOS = [
    {"nome": "sapl_legislatura", "fonte": "https://sapl.al.pb.leg.br/api/parlamentares/legislatura/", "buscar": None,
     "usados": ["results[].id", "results[].numero", "results[].data_inicio", "results[].data_fim", "pagination.next_page"]},
    {"nome": "sapl_mandato", "fonte": "https://sapl.al.pb.leg.br/api/parlamentares/mandato/", "buscar": None,
     "usados": ["results[].parlamentar", "results[].data_inicio_mandato", "results[].data_fim_mandato", "results[].titular"]},
    {"nome": "sapl_parlamentar", "fonte": "https://sapl.al.pb.leg.br/api/parlamentares/parlamentar/{id}/", "buscar": None,
     "usados": ["nome_parlamentar", "nome_completo", "fotografia", "email"]},
    {"nome": "sapl_tipoautor", "fonte": "https://sapl.al.pb.leg.br/api/base/tipoautor/", "buscar": None, "usados": ["results[].id", "results[].descricao"]},
    {"nome": "sapl_autor", "fonte": "https://sapl.al.pb.leg.br/api/base/autor/", "buscar": None,
     "usados": ["results[].id", "results[].tipo", "results[].object_id", "results[].nome"]},
    {"nome": "sapl_tipomateria", "fonte": "https://sapl.al.pb.leg.br/api/materia/tipomaterialegislativa/", "buscar": None,
     "usados": ["results[].id", "results[].sigla", "results[].descricao"]},
    {"nome": "sapl_materia", "fonte": "https://sapl.al.pb.leg.br/api/materia/materialegislativa/", "buscar": None,
     "usados": ["results[].id", "results[].tipo", "results[].numero", "results[].ano", "results[].data_apresentacao", "results[].ementa",
                "results[].em_tramitacao", "results[].resultado", "results[].texto_original", "results[].autores"]},
    {"nome": "sapl_tiporesultado", "fonte": "https://sapl.al.pb.leg.br/api/sessao/tiporesultadovotacao/", "buscar": None,
     "usados": ["results[].id", "results[].nome", "results[].natureza"]},
    {"nome": "sapl_votoparlamentar", "fonte": "https://sapl.al.pb.leg.br/api/sessao/votoparlamentar/", "buscar": None,
     "usados": ["results[].votacao", "results[].parlamentar", "results[].voto"]},
    {"nome": "sapl_registrovotacao", "fonte": "https://sapl.al.pb.leg.br/api/sessao/registrovotacao/{id}/", "buscar": None,
     "usados": ["data_hora", "materia", "tipo_resultado_votacao", "numero_votos_sim", "numero_votos_nao", "numero_abstencoes"]},
]
