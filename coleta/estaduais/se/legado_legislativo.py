"""Ponte com o formato antigo de `dados/estaduais/SE/` para a parte legislativa da Alese.

Arquivo: `deputados.json` ({fonte, host, legislatura, deputados}).

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição, `detalhes.titular`). `fonte`, `host` e `legislatura` do arquivo são constantes do coletor
  (`comum.HOME`, `None`, `comum.LEGISLATURA`).

`ligacoes.json` (nomes -> deputado) é gravado pela base (`Coletor.ligar`) e quem o junta em `nucleo/ligacoes.json` é o `gerar`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.se import comum
from coleta.estaduais.se.comum import CHAVE, UF, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/SE/deputados.json"]


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for n, d in enumerate((ler(pasta / "deputados.json", {}) or {}).get("deputados") or []):
        yield comum.parlamentar(d, n)


def exportar(base: Path, destino: Path) -> None:
    """Refaz `deputados.json` da Alese em `destino` (a árvore `dados/`)."""
    parlamentares = comum.por_ordem(Armazem(Path(base)).ler(CHAVE, "parlamentar"))
    if parlamentares:
        comum.escrever(Path(destino) / "estaduais" / UF / "deputados.json", {
            "fonte": comum.HOME, "host": None, "legislatura": parlamentares[0].get("legislatura") or comum.LEGISLATURA,
            "deputados": [comum.item_deputado(r) for r in parlamentares]})
