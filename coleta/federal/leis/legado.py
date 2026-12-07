"""Ponte com dados/leis.json: {id da lei: {rotulo, urn, ementa, senado, camara, links, consultadoEm}} (as chaves que a lei tiver)."""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.federal.leis import registro
from nucleo.armazem import Armazem
from nucleo.esquemas import Lei

ARQUIVOS = ["leis.json"]
PASTA = "leis"


def migrar(dados: Path) -> Iterator[Lei]:
    arq = Path(dados) / "leis.json"
    if not arq.exists():
        return
    for ident, lei in json.loads(arq.read_text(encoding="utf-8")).items():
        extras = {k: v for k, v in lei.items() if k not in ("rotulo", "urn")}
        yield registro(ident, lei["rotulo"], lei["urn"], extras)


def exportar(base: Path, destino: Path) -> None:
    leis = {}
    for r in Armazem(Path(base)).ler_modelos(PASTA, Lei):
        d = r.detalhes
        leis[r.id_fonte] = {"rotulo": r.nome, **d}
    saida = Path(destino) / "leis.json"
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(json.dumps(dict(sorted(leis.items())), ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
