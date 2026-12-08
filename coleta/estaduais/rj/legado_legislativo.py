"""Ponte com o formato antigo de `dados/estaduais/RJ/` para a parte legislativa da ALERJ.

Arquivos: `deputados.json`, `presenca.json`, `normas_<ano>.json`, `materias_<ano>.json`, `proposicoes_estado.json` e `pautas_<ano>.json`.

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `legislativo.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição na lista; `titular`).
- `presenca` <- `itens` de `presenca.json` (`detalhes.ordem`, `licenca`); o item sem `periodo` fica sem ano e mês.
- `norma` <- `normas` de `normas_<ano>.json`; `proposicao` <- `materias` de `materias_<ano>.json`; `sessao` <- `itens` de `pautas_<ano>.json`.
- `estado_proposicoes` e `vista_deputado` <- `proposicoes_estado.json` (`completaEm`, `topo`, `deputados`).
- `coleta_arquivo` <- o `coletadoEm` de cada arquivo (`presenca`, `normas`, `materias`, `pautas`; `deputados.json` não tem).

`ligacoes.json` não passa por aqui: a base a guarda em `base/estaduais-rj/ligacoes.json` e quem monta `nucleo/ligacoes.json` é o `gerar`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.rj import comum
from coleta.estaduais.rj.comum import CHAVE, DEPUTADOS_FONTE, F_CONTLEI, F_ORDEMDIA, F_PAUTA, F_SCPRO, LEGISLATURA, PRESENCA_URL, ler, escrever
from coleta.estaduais.rj.legislativo import (
    NORMAS_FONTE, PAUTAS_FONTE, EstadoProposicoes, VistaDeputado, item_norma, item_sessao, parlamentar, registro_norma,
    registro_presenca, registro_proposicao, registro_sessao)
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/RJ/deputados.json", "estaduais/RJ/presenca.json", "estaduais/RJ/normas_*.json", "estaduais/RJ/materias_*.json",
            "estaduais/RJ/proposicoes_estado.json", "estaduais/RJ/pautas_*.json"]
PROPOSICOES_FONTE = comum.PROPOSICOES_URL


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / "RJ"
    deputados = ler(pasta / "deputados.json", {}) or {}
    for n, d in enumerate(deputados.get("deputados") or []):
        yield parlamentar(d, n)

    conteudo = ler(pasta / "presenca.json", {}) or {}
    for n, item in enumerate(conteudo.get("itens") or []):
        yield registro_presenca(item, n)
    if conteudo.get("coletadoEm"):
        yield comum.coleta_arquivo(F_ORDEMDIA, "presenca", None, conteudo["coletadoEm"])

    for arquivo in sorted(pasta.glob("normas_[0-9]*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for nid, n in (conteudo.get("normas") or {}).items():
            yield registro_norma(nid, n)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_CONTLEI, "normas", ano, conteudo["coletadoEm"])

    for arquivo in sorted(pasta.glob("materias_[0-9]*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for cadastro, m in (conteudo.get("materias") or {}).items():
            yield registro_proposicao(cadastro, m)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_SCPRO, "materias", ano, conteudo["coletadoEm"])

    estado = ler(pasta / "proposicoes_estado.json", None)
    if estado is not None:
        yield EstadoProposicoes(fonte_id=F_SCPRO, id_fonte="estado", completa_em=estado.get("completaEm"), topo=estado.get("topo"))
        for id_deputado, dia in (estado.get("deputados") or {}).items():
            yield VistaDeputado(fonte_id=F_SCPRO, id_fonte=str(id_deputado), dia=dia)

    for arquivo in sorted(pasta.glob("pautas_[0-9]*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for chave, item in (conteudo.get("itens") or {}).items():
            yield registro_sessao(chave, item)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_PAUTA["ordem-do-dia"], "pautas", ano, conteudo["coletadoEm"])


def _por_ordem(registros) -> list[dict]:
    return sorted(registros, key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))


def _item_presenca(r: dict) -> dict:
    periodo = None if r.get("ano") is None else f"{r['ano']}-{r['mes']:02d}"
    d = r.get("detalhes") or {}
    return {"idDeputado": r.get("parlamentar"), "periodo": periodo, "presente": r.get("presencas"), "ausente": r.get("ausencias"),
            "licenca": d.get("licenca"), "totalSessoes": r.get("sessoes"), "fonte": r.get("url")}


def _item_proposicao(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"tipo": r.get("tipo"), "tipoDescricao": d.get("tipoDescricao"), "numero": int(r["numero"]), "ano": r.get("ano"),
            "dataApresentacao": r.get("data"), "ementa": r.get("ementa"), "situacao": r.get("situacao"), "emTramitacao": d.get("emTramitacao"),
            "linkTexto": d.get("linkTexto"), "idsAutores": d.get("idsAutores") or [], "idsDeputados": d.get("idsDeputados") or [], "fonte": r.get("url")}


def _anos(armazem: Armazem, entidade: str, arquivo: str) -> list[int]:
    """Anos com registros da entidade ou com o arquivo antigo gravado (arquivo do ano sem nenhum item)."""
    gravados = {r["ano"] for r in armazem.ler(CHAVE, "coleta_arquivo") if r["arquivo"] == arquivo and r.get("ano") is not None}
    return sorted(set(armazem.anos(CHAVE, entidade)) | gravados)


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos da parte legislativa da ALERJ em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / "RJ"

    deputados = _por_ordem(armazem.ler(CHAVE, "parlamentar"))
    if deputados:
        escrever(pasta / "deputados.json", {
            "fonte": DEPUTADOS_FONTE, "host": None, "legislatura": deputados[0].get("legislatura") or LEGISLATURA,
            "deputados": [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
                           "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}
                          for r in deputados]})

    itens = [_item_presenca(r) for r in _por_ordem(armazem.ler(CHAVE, "presenca"))]
    if itens or comum.coletado_em(armazem, "presenca", None):
        escrever(pasta / "presenca.json", {"coletadoEm": comum.coletado_em(armazem, "presenca", None), "fonte": PRESENCA_URL, "itens": itens})

    for ano in _anos(armazem, "norma", "normas"):
        escrever(pasta / f"normas_{ano}.json", {
            "coletadoEm": comum.coletado_em(armazem, "normas", ano), "fonte": NORMAS_FONTE,
            "normas": {r["id_fonte"]: item_norma(r) for r in armazem.ler(CHAVE, "norma", ano)}})

    for ano in _anos(armazem, "proposicao", "materias"):
        escrever(pasta / f"materias_{ano}.json", {
            "coletadoEm": comum.coletado_em(armazem, "materias", ano), "fonte": PROPOSICOES_FONTE,
            "materias": {r["id_fonte"]: _item_proposicao(r) for r in armazem.ler(CHAVE, "proposicao", ano)}})

    estado = next(iter(armazem.ler(CHAVE, "estado_proposicoes")), None)
    vistas = {v["id_fonte"]: v["dia"] for v in armazem.ler(CHAVE, "vista_deputado")}
    if estado is not None or vistas:
        conteudo = {}
        if estado and estado.get("completa_em") is not None:
            conteudo["completaEm"] = estado["completa_em"]
        if estado and estado.get("topo") is not None:
            conteudo["topo"] = estado["topo"]
        conteudo["deputados"] = dict(sorted(vistas.items()))
        escrever(pasta / "proposicoes_estado.json", conteudo)

    for ano in _anos(armazem, "sessao", "pautas"):
        escrever(pasta / f"pautas_{ano}.json", {
            "coletadoEm": comum.coletado_em(armazem, "pautas", ano), "fonte": PAUTAS_FONTE,
            "itens": {r["id_fonte"]: item_sessao(r) for r in armazem.ler(CHAVE, "sessao", ano)}})
