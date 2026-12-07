"""Ponte com dados/receita/: cnpj/<NN>.json ({raiz do CNPJ: empresa}, NN = 2 primeiros dígitos), tabelas.json e _coleta.json."""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.federal.receita import modelos
from nucleo.armazem import Armazem
from nucleo.esquemas.base import Registro

PASTA = "receita"
ARQUIVOS = ["receita/cnpj/*.json", "receita/tabelas.json", "receita/_coleta.json"]


def _ler(arq: Path):
    return json.loads(arq.read_text(encoding="utf-8"))


def migrar(dados: Path) -> Iterator[Registro]:
    raiz = Path(dados) / "receita"
    for arq in sorted((raiz / "cnpj").glob("*.json")):
        for cnpj, e in _ler(arq).items():
            yield modelos.empresa(cnpj, e)
    if (raiz / "tabelas.json").exists():
        for nome, codigos in _ler(raiz / "tabelas.json").items():
            yield modelos.tabela(nome, codigos)
    if (raiz / "_coleta.json").exists():
        yield modelos.marca(**_ler(raiz / "_coleta.json"))


def _escrever(arq: Path, corpo) -> None:
    arq.write_text(json.dumps(corpo, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def exportar(base: Path, destino: Path) -> None:
    armazem = Armazem(Path(base))
    raiz = Path(destino) / "receita"
    partes: dict[str, dict] = {}
    for r in armazem.ler(PASTA, "empresa"):
        partes.setdefault(r["id_fonte"][:2], {})[r["id_fonte"]] = modelos.para_legado(r)
    tabelas = {r["id_fonte"]: r.get("detalhes") or {} for r in armazem.ler(PASTA, "tabela")}
    marca = next((m for m in armazem.ler(PASTA, "marca") if m["id_fonte"] == modelos.MARCA), None)
    if not (partes or tabelas or marca):
        return
    pasta = raiz / "cnpj"
    pasta.mkdir(parents=True, exist_ok=True)
    for antigo in pasta.glob("*.json"):
        antigo.unlink()
    for nn, mapa in partes.items():
        _escrever(pasta / f"{nn}.json", mapa)
    if tabelas:
        _escrever(raiz / "tabelas.json", tabelas)
    if marca:
        _escrever(raiz / "_coleta.json", modelos.coleta_antiga(marca))
