"""Ponte com o formato antigo de `dados/estaduais/PE/`.

Arquivos: `deputados.json`, `verbas_<ano>.json`, `materias_<ano>.json`, `gabinete.json` e `orgao_<ano>.json`.

Mapa (entidade do armazém <- arquivo antigo; as chaves de `detalhes` estão em `comum.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição na lista).
- `despesa` (verba) <- `itens` de `verbas_<ano>.json`; `proposicao` <- `materias` de `materias_<ano>.json`; `servidor` <- `itens` de `gabinete.json`;
  `contrato` <- `itens` de `orgao_<ano>.json` (a chave do item é o id `ctr_`, refeito na exportação).
- `coleta_arquivo` <- o `coletadoEm` de cada um desses arquivos.

`fonte`, `host` e `legislatura` de `deputados.json` e `fonte` de cada arquivo são constantes do coletor. `ligacoes.json` não passa por aqui: a base o guarda
em `base/estaduais-pe/ligacoes.json` e quem monta `nucleo/ligacoes.json` é o `gerar`.
"""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.pe import comum
from coleta.estaduais.pe.comum import CHAVE, FONTE_ID, UF
from nucleo import ids as ids_
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/PE/deputados.json", "estaduais/PE/verbas_[0-9]*.json", "estaduais/PE/materias_[0-9]*.json", "estaduais/PE/gabinete.json",
            "estaduais/PE/orgao_[0-9]*.json"]


def ler(caminho: Path, padrao=None):
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else padrao


def escrever(caminho: Path, obj) -> None:
    """Arquivo no formato antigo de `dados/`: JSON compacto com as chaves ordenadas."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    deputados = (ler(pasta / "deputados.json", {}) or {}).get("deputados") or []
    for ordem, d in enumerate(deputados):
        yield comum.parlamentar(d, ordem)
    nomes = {str(d["id"]): d["nome"] for d in deputados}
    for arquivo in sorted(pasta.glob("verbas_*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        if ano is None:
            continue
        yield from comum.despesas(conteudo.get("itens") or [], ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo("verbas", ano, conteudo["coletadoEm"])
    for arquivo in sorted(pasta.glob("materias_*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        if ano is None:
            continue
        for chave, m in (conteudo.get("materias") or {}).items():
            yield comum.proposicao(chave, m, nomes, ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo("materias", ano, conteudo["coletadoEm"])
    gabinete = ler(pasta / "gabinete.json", {}) or {}
    yield from comum.servidores(gabinete.get("itens") or [])
    if gabinete.get("coletadoEm"):
        yield comum.coleta_arquivo("gabinete", None, gabinete["coletadoEm"])
    for arquivo in sorted(pasta.glob("orgao_*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        if ano is None:
            continue
        for item in (conteudo.get("itens") or {}).values():
            yield comum.contrato(item, ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo("orgao", ano, conteudo["coletadoEm"])


def _coletado(armazem, arquivo: str, ano: int | None) -> str | None:
    return next((r["coletado_em"] for r in armazem.ler(CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def _lido(armazem, arquivo: str, ano: int | None) -> bool:
    return any(r["arquivo"] == arquivo for r in armazem.ler(CHAVE, "coleta_arquivo", ano))


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de PE em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF

    parlamentares = comum.deputados_de(armazem)
    if parlamentares:
        escrever(pasta / "deputados.json", {"fonte": comum.PARLAMENTARES_URL, "host": None, "legislatura": comum.LEGISLATURA, "deputados": parlamentares})

    anos = set(armazem.anos(CHAVE, "despesa")) | set(armazem.anos(CHAVE, "coleta_arquivo"))
    for ano in sorted(a for a in anos if a is not None):
        registros = armazem.ler(CHAVE, "despesa", ano)
        ordenados = sorted((r for r in registros if r.get("tipo") == "verba"), key=lambda r: (r.get("detalhes") or {}).get("ordem", 0))
        if ordenados or _lido(armazem, "verbas", ano):
            escrever(pasta / f"verbas_{ano}.json", {"coletadoEm": _coletado(armazem, "verbas", ano), "fonte": comum.VERBA_PAGINA,
                                                     "itens": [comum.item_verba(r) for r in ordenados]})
        proposicoes = sorted(armazem.ler(CHAVE, "proposicao", ano), key=lambda r: r["id_fonte"])
        if proposicoes or _lido(armazem, "materias", ano):
            escrever(pasta / f"materias_{ano}.json", {"coletadoEm": _coletado(armazem, "materias", ano), "fonte": comum.PROPOSICOES_PAGINA,
                                                       "materias": {r["id_fonte"]: comum.item_materia(r) for r in proposicoes}})
        contratos = sorted(armazem.ler(CHAVE, "contrato", ano), key=lambda r: r["id_fonte"])
        if contratos or _lido(armazem, "orgao", ano):
            escrever(pasta / f"orgao_{ano}.json", {"coletadoEm": _coletado(armazem, "orgao", ano), "fonte": comum.CONTRATOS_PAGINA,
                                                    "itens": {ids_.gerar_id("ctr", f"{FONTE_ID}_contrato", r["id_fonte"]): comum.item_contrato(r) for r in contratos}})

    servidores = sorted(armazem.ler(CHAVE, "servidor"), key=lambda r: (r["gabinete_de"], r.get("cargo") or "", r["nome"]))
    if servidores or _lido(armazem, "gabinete", None):
        escrever(pasta / "gabinete.json", {"coletadoEm": _coletado(armazem, "gabinete", None), "fonte": comum.SERVIDORES_PAGINA,
                                           "itens": [comum.item_servidor(r) for r in servidores]})
