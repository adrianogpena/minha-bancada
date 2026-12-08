"""Ponte com dados/executivo.json: lista de proposições do Executivo [{id, tipo, numero, ano, ementa, dataApresentacao, situacao, dataSituacao,
inteiroTeor, ...}], da mais nova à mais antiga (as chaves do desfecho só existem nas que viraram lei, foram vetadas ou aguardam sanção)."""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.executivo.executivo import CHAVE, item, ordenar, registro
from nucleo.armazem import Armazem
from nucleo.esquemas import Proposicao

ARQUIVOS = ["executivo.json"]
PASTA = CHAVE


def migrar(dados: Path) -> Iterator[Proposicao]:
    arq = Path(dados) / "executivo.json"
    if arq.exists():
        for p in json.loads(arq.read_text(encoding="utf-8")):
            yield registro(p)


def exportar(base: Path, destino: Path) -> None:
    registros = list(Armazem(Path(base)).ler_modelos(PASTA, Proposicao))
    if not registros:
        return
    saida = Path(destino) / "executivo.json"
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(json.dumps(ordenar([item(r) for r in registros]), ensure_ascii=False, indent=0), encoding="utf-8")
