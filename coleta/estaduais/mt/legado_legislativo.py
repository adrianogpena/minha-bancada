"""Ponte com o formato antigo de `dados/estaduais/MT/` para os deputados da ALMT.

Arquivo: `deputados.json`.

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição, `detalhes.titular`).
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.mt import comum
from coleta.estaduais.mt.comum import CHAVE, UF, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/MT/deputados.json"]


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for n, d in enumerate((ler(pasta / "deputados.json", {}) or {}).get("deputados") or []):
        yield comum.parlamentar(d, n)


def exportar(base: Path, destino: Path) -> None:
    """Refaz `deputados.json` da ALMT em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    parlamentares = sorted(armazem.ler(CHAVE, "parlamentar"), key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))
    if not parlamentares:
        return
    comum.escrever(Path(destino) / "estaduais" / UF / "deputados.json", {
        "fonte": comum.SERVIDORES_PAGINA, "host": None, "legislatura": parlamentares[0].get("legislatura") or comum.LEGISLATURA,
        "deputados": [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
                       "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}
                      for r in parlamentares]})
