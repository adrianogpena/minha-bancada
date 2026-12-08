"""Ponte com o formato antigo de `dados/estaduais/CE/` para a parte legislativa da Alece.

Arquivos: `deputados.json`, `votacoes.json`, `materias_votadas.json`, `materias_<ano>.json` e `governo_<ano>.json`.

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `legislativo.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição na lista; `titular`).
- `votacao` <- `votacoes` de `votacoes.json` (`url` = `fonte`; resto em `detalhes`), `voto` <- `votos` de cada votação (`detalhes.ordem` = posição na
  lista), `proposicao` (fonte F_TRANSP) <- `materias_votadas.json` (a matéria de cada votação, mesmo id).
- `proposicao` (fonte F_PROPOSICOES) <- `materias` de `materias_<ano>.json` (`autores` = `idsAutores`) e de `governo_<ano>.json` (tipo MSG), `tramitacao` <-
  `movimentos` de cada matéria, `coleta_arquivo` <- o `coletadoEm` de cada um desses arquivos.

`fonte`, `host` e `legislatura` de `deputados.json` e `fonte` dos arquivos de matérias são constantes do coletor. `ligacoes.json` (nome -> deputado) não
passa por aqui: a base o guarda em `base/estaduais-ce/ligacoes.json` e quem monta `nucleo/ligacoes.json` é o `gerar`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.ce import comum, legislativo
from coleta.estaduais.ce.comum import CHAVE, F_PROPOSICOES, F_TRANSP, SIGLAS_GOVERNO, UF, escrever, ler

ARQUIVOS = ["estaduais/CE/deputados.json", "estaduais/CE/votacoes.json", "estaduais/CE/materias_votadas.json", "estaduais/CE/materias_[0-9]*.json",
            "estaduais/CE/governo_*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    deputados = (ler(pasta / "deputados.json", {}) or {}).get("deputados") or []
    for ordem, d in enumerate(deputados):
        yield legislativo.parlamentar(str(d["id"]), d.get("fonte"), d["nome"], d.get("nomeCivil"), d.get("partido"), d.get("foto"), d.get("email"),
                                      d.get("titular", True), ordem)
    nomes = {str(d["id"]): d["nome"] for d in deputados}

    votacoes = (ler(pasta / "votacoes.json", {}) or {}).get("votacoes") or {}
    for vid, v in votacoes.items():
        yield legislativo.votacao(vid, v)
        yield from legislativo.votos_da_votacao(vid, v)
    for vid, m in (ler(pasta / "materias_votadas.json", {}) or {}).items():
        yield legislativo.materia_votada(vid, m, (votacoes.get(vid) or {}).get("fonte"))

    for prefixo in ("materias", "governo"):
        for arquivo in sorted(pasta.glob(f"{prefixo}_*.json")):
            ano = _ano(arquivo)
            if ano is None:
                continue
            conteudo = ler(arquivo, {}) or {}
            for chave, m in (conteudo.get("materias") or {}).items():
                yield legislativo.proposicao(chave, m, nomes)
                yield from legislativo.tramitacoes(chave, m.get("ano", ano), m.get("linkTexto") or m.get("fonte"), m.get("movimentos") or [])
            if conteudo.get("coletadoEm"):
                yield comum.coleta_arquivo(F_PROPOSICOES, prefixo, ano, conteudo["coletadoEm"])


def _coletado(armazem, arquivo: str, ano: int | None) -> str | None:
    return next((r["coletado_em"] for r in armazem.ler(CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def _materia(r: dict, movimentos: list[dict]) -> dict:
    d = r.get("detalhes") or {}
    return {"tipo": r.get("tipo"), "tipoDescricao": d.get("tipoDescricao"), "numero": int(r["numero"]) if r.get("numero") is not None else None,
            "ano": r.get("ano"), "dataApresentacao": r.get("data"), "ementa": r.get("ementa"), "situacao": r.get("situacao"),
            "linkTexto": d.get("linkTexto"), "fonte": d.get("fonte"), "movimentos": movimentos}


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos da parte legislativa da Alece em `destino` (a árvore `dados/`)."""
    from nucleo.armazem import Armazem

    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF

    parlamentares = sorted(armazem.ler(CHAVE, "parlamentar"), key=lambda r: (r.get("detalhes") or {}).get("ordem", 0))
    if parlamentares:
        escrever(pasta / "deputados.json", {
            "fonte": comum.LISTA_URL, "host": None, "legislatura": comum.LEGISLATURA,
            "deputados": [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
                           "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}
                          for r in parlamentares]})

    votos: dict[str, list] = {}
    for r in sorted(armazem.ler(CHAVE, "voto"), key=lambda r: (r["votacao"], (r.get("detalhes") or {}).get("ordem", 0))):
        votos.setdefault(r["votacao"], []).append([r["parlamentar"], r.get("voto")])
    registros = {}
    for r in armazem.ler(CHAVE, "votacao"):
        d = r.get("detalhes") or {}
        registros[r["id_fonte"]] = {"data": r.get("data"), "idMateria": r["id_fonte"], "aprovada": d.get("aprovada"), "resultado": r.get("resultado"),
                                    "sim": d.get("sim"), "nao": d.get("nao"), "abstencoes": d.get("abstencoes"), "votos": votos.get(r["id_fonte"], []),
                                    "fonte": r.get("url")}
    if registros:
        escrever(pasta / "votacoes.json", {"fonte": comum.VOTACOES_URL, "votacoes": registros})
    votadas = {r["id_fonte"]: {"tipo": r.get("tipo"), "tipoDescricao": (r.get("detalhes") or {}).get("tipoDescricao"),
                               "numero": r.get("numero"), "ano": r.get("ano"), "ementa": r.get("ementa")}
               for r in armazem.ler(CHAVE, "proposicao") if r["fonte_id"] == F_TRANSP}
    if votadas:
        escrever(pasta / "materias_votadas.json", votadas)

    movimentos: dict[str, list] = {}
    for r in sorted(armazem.ler(CHAVE, "tramitacao"), key=lambda r: r["id_fonte"]):
        movimentos.setdefault(r["proposicao"], []).append({"data": r.get("data"), "texto": r.get("descricao")})
    for ano in armazem.anos(CHAVE, "proposicao"):
        projetos, governo = {}, {}
        for r in sorted(armazem.ler(CHAVE, "proposicao", ano), key=lambda r: r["id_fonte"]):
            if r["fonte_id"] != F_PROPOSICOES:
                continue
            if r.get("tipo") in SIGLAS_GOVERNO:
                m = _materia(r, [])
                governo[r["id_fonte"]] = {k: v for k, v in m.items() if k not in ("emTramitacao", "movimentos")}
                continue
            ids = [a["id_fonte"] for a in r.get("autores") or []]
            m = _materia(r, movimentos.get(r["id_fonte"], []))
            m = {**m, "emTramitacao": (r.get("detalhes") or {}).get("emTramitacao"), "idsAutores": ids, "idsDeputados": ids}
            if not m["movimentos"]:
                del m["movimentos"]
            projetos[r["id_fonte"]] = m
        if projetos:
            escrever(pasta / f"materias_{ano}.json", {"coletadoEm": _coletado(armazem, "materias", ano), "fonte": comum.PROPOSICOES, "materias": projetos})
        if governo:
            escrever(pasta / f"governo_{ano}.json", {"coletadoEm": _coletado(armazem, "governo", ano), "fonte": comum.PROPOSICOES, "materias": governo})
