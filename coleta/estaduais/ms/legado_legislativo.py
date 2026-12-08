"""Ponte com o formato antigo de `dados/estaduais/MS/` para a parte legislativa da ALEMS.

Arquivos: `deputados.json` ({fonte, host, legislatura, deputados}) e `pautas_<ano>.json` ({coletadoEm, fonte, atasEm, atasMeses, itens}).

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição, `detalhes.titular`). `fonte`, `host` e `legislatura` do arquivo são constantes do coletor
  (`comum.TSE_PAGINA`, `None`, `comum.LEGISLATURA`).
- `sessao` <- `itens` de `pautas_<ano>.json` (a chave do item é o `id_fonte`) e `coleta_arquivo` <- o cabeçalho do arquivo (`coletadoEm`, `fonte`, `atasEm`, `atasMeses`).

`ligacoes.json` (nomes -> deputado) é gravado pela base (`Coletor.ligar`) e quem o junta em `nucleo/ligacoes.json` é o `gerar`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.ms import comum
from coleta.estaduais.ms.comum import CHAVE, UF, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/MS/deputados.json", "estaduais/MS/pautas_[0-9]*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for n, d in enumerate((ler(pasta / "deputados.json", {}) or {}).get("deputados") or []):
        yield comum.parlamentar(d, n)
    for arquivo in sorted(a for a in pasta.glob("pautas_*.json") if _ano(a) is not None):
        yield from comum.registros("pautas", _ano(arquivo), ler(arquivo, {}) or {})


def exportar(base: Path, destino: Path) -> None:
    """Refaz `deputados.json` e `pautas_<ano>.json` da ALEMS em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF
    parlamentares = sorted(armazem.ler(CHAVE, "parlamentar"), key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))
    if parlamentares:
        comum.escrever(pasta / "deputados.json", {"fonte": comum.TSE_PAGINA, "host": None, "legislatura": parlamentares[0].get("legislatura") or comum.LEGISLATURA,
                                                  "deputados": [comum.item_deputado(r) for r in parlamentares]})
    for ano in sorted({r["ano"] for r in armazem.ler(CHAVE, "coleta_arquivo") if r["arquivo"] == "pautas"}):
        comum.escrever(pasta / f"pautas_{ano}.json", comum.conteudo(armazem, "pautas", ano))
