"""Ponte com o formato antigo de `dados/estaduais/RS/`.

Arquivos: `deputados.json` e `diarias_<ano>.json`.

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição, `detalhes.titular`).
- `despesa` `tipo` "diaria" <- `itens` de `diarias_<ano>.json` (o arquivo é o ano da fonte, não o da data; `detalhes.ordem` guarda a posição).
- `coleta_arquivo` <- `coletadoEm` de cada arquivo.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.rs import comum
from coleta.estaduais.rs.comum import CHAVE, UF, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/RS/deputados.json", "estaduais/RS/diarias_[0-9]*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for n, d in enumerate((ler(pasta / "deputados.json", {}) or {}).get("deputados") or []):
        yield comum.parlamentar(d, n)
    for arquivo in sorted(a for a in pasta.glob("diarias_*.json") if _ano(a) is not None):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        yield from comum.registros(conteudo.get("itens") or [], ano)
        yield comum.coleta_arquivo(ano, conteudo)


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos da ALRS em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF

    parlamentares = sorted(armazem.ler(CHAVE, "parlamentar"), key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))
    if parlamentares:
        comum.escrever(pasta / "deputados.json", {
            "fonte": comum.FICHA_TSE, "host": None, "legislatura": parlamentares[0].get("legislatura") or comum.LEGISLATURA,
            "deputados": [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
                           "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}
                          for r in parlamentares]})

    for r in sorted(armazem.ler(CHAVE, "coleta_arquivo"), key=lambda r: r["ano"]):
        ano = r["ano"]
        itens = sorted(armazem.ler(CHAVE, "despesa", ano), key=lambda d: ((d.get("detalhes") or {}).get("ordem", 0), d["id_fonte"]))
        comum.escrever(pasta / f"diarias_{ano}.json", {"coletadoEm": r.get("coletado_em"), "fonte": comum.PAGINA_DIARIAS, "itens": [comum.item_antigo(d) for d in itens]})
