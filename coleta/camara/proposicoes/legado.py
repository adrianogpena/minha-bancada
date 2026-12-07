"""Ponte com o formato antigo de `dados/` para as proposições e votações da Câmara.

Arquivos: `proposicoes_cadastro/<ano>.json`, `proposicoes/<idDeputado>.json`, `proposicoes_detalhe.json`, `proposicoes_autores.json`,
`partidos_ex_deputados.json`, `proposicoes_tramitacoes.json`, `proposicoes_temas.json`, `proposicoes_votacoes.json`, `orientacoes.json` e
`votacoes/<ano>.json`.

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `registros.py`):
- `proposicao` <- um registro por id que aparece em qualquer um dos arquivos de proposição; cada arquivo vira um bloco de `detalhes`.
- `consulta_deputado` <- `proposicoes/<idDeputado>.json` (`ate`; os ids vão para `deputadosLista` das proposições).
- `tramitacao` <- `eventos` de `proposicoes_tramitacoes.json`. `partido_ex_deputado` <- `partidos_ex_deputados.json`.
- `votacao` + `voto` <- `votacoes/<ano>.json`; `orientacoes.json` vai para `detalhes.orientacoes` da votação (uma orientação de votação que
  não está em `votacoes/` vira uma `votacao` marcada `soOrientacoes`, que `exportar` não devolve a `votacoes/`).

O arquivo de deputado no formato antigo (`itens`, com objetos) é lido: a ementa vai para o cadastro. `exportar` sempre escreve o formato novo.
"""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.camara.proposicoes.registros import (
    API, AUTORES, CADASTRO, CAMPOS_DETALHE, CHAVE, DEPUTADOS_LISTA, DETALHE, DETALHE_IDENTIFICA, F_EX_DEPUTADO, F_LISTA, F_VOTACAO, PORTAL_DEPUTADOS,
    TEMAS, TRAMITACAO, VOTACOES, ConsultaDeputado, PartidoExDeputado, aplicar_autores, aplicar_cadastro, aplicar_deputado, aplicar_detalhe,
    aplicar_tramitacao, nova_proposicao, numero_original, votacao_e_votos)
from nucleo import cadastro_proposicoes
from nucleo.armazem import Armazem
from nucleo.esquemas import Votacao

ARQUIVOS = ["proposicoes_cadastro/*.json", "proposicoes/*.json", "proposicoes_detalhe.json", "proposicoes_autores.json", "partidos_ex_deputados.json",
            "proposicoes_tramitacoes.json", "proposicoes_temas.json", "proposicoes_votacoes.json", "orientacoes.json", "votacoes/*.json"]


def _ler(caminho: Path, padrao=None):
    return json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else padrao


def _chave_id(pid) -> tuple:
    return (0, int(pid)) if str(pid).isdigit() else (1, str(pid))


def migrar(dados: Path) -> Iterator:
    dados = Path(dados)
    props: dict = {}

    def rec(pid):
        pid = str(pid)
        if pid not in props:
            props[pid] = nova_proposicao(pid)
        return props[pid]

    for arq in sorted((dados / "proposicoes_cadastro").glob("*.json")):
        ano = int(arq.stem) if arq.stem.isdigit() else None
        for pid, (tipo, numero, ementa) in (_ler(arq, {}) or {}).items():
            aplicar_cadastro(rec(pid), tipo, numero, ano, ementa)

    consultas = []
    for arq in sorted((dados / "proposicoes").glob("*.json"), key=lambda p: p.stem):
        conteudo = _ler(arq, {}) or {}
        for p in cadastro_proposicoes.itens_legados(conteudo):
            aplicar_cadastro(rec(p["id"]), p.get("siglaTipo"), p.get("numero"), p.get("ano"), p.get("ementa"))
        for pid in cadastro_proposicoes.ids_de(conteudo):
            aplicar_deputado(rec(pid), arq.stem)
        consultas.append(ConsultaDeputado(fonte_id=F_LISTA, id_fonte=arq.stem, url=f"{PORTAL_DEPUTADOS}/{arq.stem}", ate=conteudo.get("ate")))

    for pid, info in (_ler(dados / "proposicoes_detalhe.json", {}) or {}).items():
        aplicar_detalhe(rec(pid), info)
    for pid, info in (_ler(dados / "proposicoes_autores.json", {}) or {}).items():
        aplicar_autores(rec(pid), info)
    tramitacoes = []
    for pid, info in (_ler(dados / "proposicoes_tramitacoes.json", {}) or {}).items():
        tramitacoes.extend(aplicar_tramitacao(rec(pid), info))
    for pid, temas in (_ler(dados / "proposicoes_temas.json", {}) or {}).items():
        rec(pid).detalhes[TEMAS] = temas
    for pid, lista in (_ler(dados / "proposicoes_votacoes.json", {}) or {}).items():
        rec(pid).detalhes[VOTACOES] = lista

    for pid in sorted(props, key=_chave_id):
        yield props[pid]
    yield from consultas
    yield from tramitacoes

    for did, info in (_ler(dados / "partidos_ex_deputados.json", {}) or {}).items():
        yield PartidoExDeputado(fonte_id=F_EX_DEPUTADO, id_fonte=str(did), url=f"{PORTAL_DEPUTADOS}/{did}", parlamentar=str(did),
                                partido=info.get("partido"), historico=info.get("historico") or [])

    votacoes: dict = {}
    votos: list = []
    for arq in sorted((dados / "votacoes").glob("*.json")):
        for v in (_ler(arq, {}) or {}).values():
            votacao, lista = votacao_e_votos(v)
            votacoes[votacao.id_fonte] = votacao
            votos.extend(lista)
    for vid, orientacao in (_ler(dados / "orientacoes.json", {}) or {}).items():
        if vid not in votacoes:
            votacoes[vid] = Votacao(fonte_id=F_VOTACAO, id_fonte=str(vid), url=f"{API}/votacoes/{vid}", casa="camara", detalhes={"soOrientacoes": True})
        votacoes[vid].detalhes["orientacoes"] = orientacao
    yield from votacoes.values()
    yield from votos


def _gravar(caminho: Path, obj) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de proposições e votações da Câmara em `destino` (a árvore `dados/`)."""
    armazem, destino = Armazem(Path(base)), Path(destino)
    props = list(armazem.ler(CHAVE, "proposicao"))
    detalhes = {p["id_fonte"]: p.get("detalhes") or {} for p in props}

    cadastro: dict = {}
    for p in props:
        if detalhes[p["id_fonte"]].get(CADASTRO):
            cadastro.setdefault(p.get("ano"), {})[p["id_fonte"]] = [p.get("tipo"), numero_original(p.get("numero")), p.get("ementa") or ""]
    for ano, itens in cadastro.items():
        ordenados = dict(sorted(itens.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 0, reverse=True))
        _gravar(destino / "proposicoes_cadastro" / f"{ano if ano is not None else 'sem_ano'}.json", ordenados)

    da_lista: dict[str, list] = {}
    for pid, det in detalhes.items():
        for did in det.get(DEPUTADOS_LISTA, []):
            da_lista.setdefault(str(did), []).append(pid)
    for c in armazem.ler(CHAVE, "consulta_deputado"):
        ids = sorted(da_lista.get(c["id_fonte"], []), key=_chave_id, reverse=True)
        _gravar(destino / "proposicoes" / f"{c['id_fonte']}.json", {"ate": c.get("ate"), "ids": [int(i) if i.isdigit() else i for i in ids]})

    detalhe, autores, tramitacao, temas, votacoes = {}, {}, {}, {}, {}
    for p in props:
        pid, det = p["id_fonte"], detalhes[p["id_fonte"]]
        if det.get(DETALHE):
            entrada = {}
            if det.get(DETALHE_IDENTIFICA):
                entrada.update({"tipo": p.get("tipo"), "numero": numero_original(p.get("numero")), "ano": p.get("ano"), "ementa": p.get("ementa") or None})
            entrada.update({"dataApresentacao": p.get("data"), "situacao": p.get("situacao")})
            entrada.update({k: det[k] for k in CAMPOS_DETALHE if k in det})
            detalhe[pid] = entrada
        if AUTORES in det:
            tipos = det[AUTORES].get("tipos") or []
            lista = [[int(a["id_fonte"]), a["nome"]] if a.get("id_fonte") else [None, a["nome"], tipos[i] if i < len(tipos) else None]
                     for i, a in enumerate(p.get("autores") or [])]
            autores[pid] = {"idPrincipal": det[AUTORES].get("idPrincipal"), "autores": lista}
        if TRAMITACAO in det:
            tramitacao[pid] = {"eventos": [], "relator": det[TRAMITACAO].get("relator"), "relacionadas": det[TRAMITACAO].get("relacionadas") or [],
                               "consultadoEm": det[TRAMITACAO].get("consultadoEm")}
        if TEMAS in det:
            temas[pid] = det[TEMAS]
        if VOTACOES in det:
            votacoes[pid] = det[VOTACOES]
    for t in armazem.ler(CHAVE, "tramitacao"):
        if t["proposicao"] in tramitacao:
            tramitacao[t["proposicao"]]["eventos"].append([t.get("data"), t.get("orgao"), t.get("descricao"), t.get("situacao"),
                                                           (t.get("detalhes") or {}).get("despacho")])
    for nome, conteudo in (("proposicoes_detalhe", detalhe), ("proposicoes_autores", autores), ("proposicoes_tramitacoes", tramitacao),
                           ("proposicoes_temas", temas), ("proposicoes_votacoes", votacoes)):
        if conteudo:
            _gravar(destino / f"{nome}.json", conteudo)

    partidos = {r["parlamentar"]: {"partido": r.get("partido"), "historico": r.get("historico") or []} for r in armazem.ler(CHAVE, "partido_ex_deputado")}
    if partidos:
        _gravar(destino / "partidos_ex_deputados.json", partidos)

    votos: dict[str, list] = {}
    for r in armazem.ler(CHAVE, "voto"):
        votos.setdefault(r["votacao"], []).append(r)
    por_ano: dict[str, dict] = {}
    orientacoes: dict = {}
    for v in armazem.ler(CHAVE, "votacao"):
        det = v.get("detalhes") or {}
        if det.get("orientacoes"):
            orientacoes[v["id_fonte"]] = det["orientacoes"]
        if det.get("soOrientacoes"):
            continue
        item = {"id": v["id_fonte"], "data": v.get("data"), "hora": det.get("hora"), "orgao": det.get("orgao"), "descricao": v.get("descricao") or "",
                "proposicao": det.get("proposicao"), "aprovada": det.get("aprovada")}
        for k in ("propId", "ementa"):
            if k in det:
                item[k] = det[k]
        lista = sorted(votos.get(v["id_fonte"], []), key=lambda r: (r.get("detalhes") or {}).get("ordem", 0))
        item["votos"] = [[int(r["parlamentar"]), r.get("voto")] for r in lista]
        por_ano.setdefault(item["data"][:4], {})[item["id"]] = item
    for ano, itens in por_ano.items():
        _gravar(destino / "votacoes" / f"{ano}.json", itens)
    if orientacoes:
        _gravar(destino / "orientacoes.json", orientacoes)
