"""Ponte com o formato antigo para os gastos da ALRN: o coletor antigo não gravava arquivo de gastos em `dados/estaduais/RN/`, então não há o que migrar nem exportar."""

from collections.abc import Iterator
from pathlib import Path

ARQUIVOS: list[str] = []


def migrar(dados: Path) -> Iterator:
    return iter(())


def exportar(base: Path, destino: Path) -> None:
    return None
