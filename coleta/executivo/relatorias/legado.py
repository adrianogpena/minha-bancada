"""Ponte com dados/tribunais/relatorias_tcu.json ({coletadoEm, fonte, dias, recentes}) e relatorias_stj.json ({coletadoEm, fonte, recursos}).
Os dois arquivos só saem se o armazém tiver o registro `meta` da fonte (guarda `coletadoEm`)."""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.executivo.relatorias import (FONTE_STJ, FONTE_TCU, STJ_URL, TCU_API, estruturas_stj, estruturas_tcu, registros_stj,
                                         registros_tcu)
from nucleo.armazem import Armazem
from nucleo.esquemas import MinistroTribunal

ARQUIVOS = ["tribunais/relatorias_tcu.json", "tribunais/relatorias_stj.json"]
PASTA = "relatorias"


def _ler(dados: Path, nome: str) -> dict | None:
    arq = Path(dados) / "tribunais" / nome
    return json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else None


def migrar(dados: Path) -> Iterator[MinistroTribunal]:
    if tcu := _ler(dados, "relatorias_tcu.json"):
        yield from registros_tcu(tcu.get("dias", {}), tcu.get("recentes", {}), tcu.get("coletadoEm") or "")
    if stj := _ler(dados, "relatorias_stj.json"):
        yield from registros_stj(stj.get("recursos", {}), stj.get("coletadoEm") or "")


def _gravar(destino: Path, nome: str, corpo: dict) -> None:
    saida = Path(destino) / "tribunais" / nome
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(json.dumps(corpo, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def exportar(base: Path, destino: Path) -> None:
    todos = list(Armazem(Path(base)).ler_modelos(PASTA, MinistroTribunal))
    tcu = [r for r in todos if r.fonte_id == FONTE_TCU]
    if tcu:
        dias, recentes, coletado = estruturas_tcu(tcu)
        if coletado is not None:
            _gravar(destino, "relatorias_tcu.json", {"coletadoEm": coletado, "fonte": TCU_API, "dias": dias, "recentes": recentes})
    stj = [r for r in todos if r.fonte_id == FONTE_STJ]
    if stj:
        recursos, coletado = estruturas_stj(stj)
        if coletado is not None:
            _gravar(destino, "relatorias_stj.json", {"coletadoEm": coletado, "fonte": STJ_URL, "recursos": recursos})
