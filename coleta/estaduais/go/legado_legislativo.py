"""Ponte com o formato antigo de `dados/estaduais/GO/` para o legislativo da Alego.

Arquivos: `deputados.json`, `votacoes.json`, `materias_votadas.json` e `materias_<ano>.json` (requerimentos).

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição, `detalhes.titular`).
- `votacao` e `voto` <- `votacoes.json` (os votos `[deputado, voto]` ficam na ordem, em `detalhes.ordem`).
- `proposicao` "votada|<pauta>" <- `materias_votadas.json`; "requerimento|<id>" <- `materias_<ano>.json`.
- `coleta_arquivo` <- `coletadoEm` de `materias_<ano>.json`.
"""

from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.go import comum
from coleta.estaduais.go.comum import CHAVE, UF, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/GO/deputados.json", "estaduais/GO/votacoes.json", "estaduais/GO/materias_votadas.json", "estaduais/GO/materias_[0-9]*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for n, d in enumerate((ler(pasta / "deputados.json", {}) or {}).get("deputados") or []):
        yield comum.parlamentar(d, n)
    for pauta, v in ((ler(pasta / "votacoes.json", {}) or {}).get("votacoes") or {}).items():
        yield comum.votacao(pauta, v)
        yield from comum.votos(pauta, v)
    for pauta, m in (ler(pasta / "materias_votadas.json", {}) or {}).items():
        yield comum.materia_votada(pauta, m)
    for arquivo in sorted(a for a in pasta.glob("materias_*.json") if _ano(a) is not None):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for id_req, m in (conteudo.get("materias") or {}).items():
            yield comum.requerimento(id_req, m)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo("materias", ano, conteudo["coletadoEm"])


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos do legislativo da Alego em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF

    parlamentares = comum.por_ordem(armazem.ler(CHAVE, "parlamentar"))
    if parlamentares:
        comum.escrever(pasta / "deputados.json", {"fonte": comum.LISTA_URL, "host": None, "legislatura": parlamentares[0].get("legislatura") or comum.LEGISLATURA,
                                                  "deputados": [comum.item_deputado(r) for r in parlamentares]})

    votacoes = list(armazem.ler(CHAVE, "votacao"))
    if votacoes:
        por_votacao = defaultdict(list)
        for v in armazem.ler(CHAVE, "voto"):
            por_votacao[v["votacao"]].append(v)
        comum.escrever(pasta / "votacoes.json", {"fonte": f"{comum.VOTACOES_PAGINA}?tipo=detalhes",
                                                 "votacoes": {r["id_fonte"]: comum.item_votacao(r, por_votacao[r["id_fonte"]]) for r in votacoes}})

    proposicoes = list(armazem.ler(CHAVE, "proposicao"))
    votadas = [p for p in proposicoes if p["id_fonte"].startswith("votada|")]
    if votadas or votacoes:
        comum.escrever(pasta / "materias_votadas.json", {p["id_fonte"].partition("|")[2]: comum.item_materia_votada(p) for p in votadas})

    coletas = {r["ano"]: r for r in armazem.ler(CHAVE, "coleta_arquivo") if r["arquivo"] == "materias"}
    requerimentos = defaultdict(list)
    for p in proposicoes:
        if p["id_fonte"].startswith("requerimento|"):
            requerimentos[p.get("ano")].append(p)
    for ano in sorted(a for a in set(coletas) | set(requerimentos) if a is not None):
        comum.escrever(pasta / f"materias_{ano}.json", {
            "coletadoEm": coletas.get(ano, {}).get("coletado_em"), "fonte": f"{comum.REQUERIMENTOS_PAGINA}?ano={ano}",
            "materias": {p["id_fonte"].partition("|")[2]: comum.item_requerimento(p) for p in requerimentos.get(ano, [])}})
