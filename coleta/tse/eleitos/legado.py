"""Ponte com o formato antigo: dados/tse/<ano>/<UF>.json, dados/tse/<ano>/_coleta.json e dados/tse/mesma_pessoa.json."""

import json
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

from coleta.tse.eleitos import modelos
from coleta.tse.eleitos.leitura import ordenar
from nucleo.armazem import Armazem
from nucleo.esquemas.base import Registro

PASTA = "tse-eleitos"
ARQUIVOS = ["tse/[0-9]*/[A-Z][A-Z].json", "tse/[0-9]*/_coleta.json", "tse/mesma_pessoa.json"]


def _anos(dados: Path) -> list[Path]:
    return sorted(p for p in (Path(dados) / "tse").glob("*") if p.is_dir() and p.name.isdigit())


def migrar(dados: Path) -> Iterator[Registro]:
    for pasta in _anos(dados):
        ano = int(pasta.name)
        for arq in sorted(pasta.glob("[A-Z][A-Z].json")):
            for e in json.loads(arq.read_text(encoding="utf-8")):
                yield modelos.de_legado(ano, e)
        coleta = pasta / "_coleta.json"
        if coleta.exists():
            yield modelos.marca(ano, **json.loads(coleta.read_text(encoding="utf-8")))
    titulos = Path(dados) / "tse" / "mesma_pessoa.json"
    if titulos.exists():
        legado = json.loads(titulos.read_text(encoding="utf-8"))
        yield modelos.marca_titulos(legado["assinatura"])
        for membros in legado["grupos"]:
            yield modelos.grupo(membros)


def ordem_do_registro(registro: str) -> tuple:
    ano, sequencial = registro.split(":")
    return (int(ano), len(sequencial), sequencial)


def exportar(base: Path, destino: Path) -> None:
    armazem = Armazem(base)
    raiz = Path(destino) / "tse"
    marcas = {m["id_fonte"]: m.get("detalhes") or {} for m in armazem.ler(PASTA, "marca")}
    for ano in armazem.anos(PASTA, "eleito"):
        pasta = raiz / str(ano)
        pasta.mkdir(parents=True, exist_ok=True)
        for antigo in [*pasta.glob("[A-Z][A-Z].json"), pasta / "_coleta.json"]:
            antigo.unlink(missing_ok=True)
        por_uf = defaultdict(list)
        for r in armazem.ler(PASTA, "eleito", ano):
            e = modelos.para_legado(r)
            por_uf[e["uf"]].append(e)
        for uf, lista in por_uf.items():
            (pasta / f"{uf}.json").write_text(json.dumps(ordenar(lista), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        if str(ano) in marcas:
            (pasta / "_coleta.json").write_text(json.dumps(marcas[str(ano)]), encoding="utf-8")
    if modelos.MARCA_TITULOS in marcas:
        grupos = sorted((g["detalhes"]["membros"] for g in armazem.ler(PASTA, "mesma_pessoa")), key=lambda m: ordem_do_registro(m[0]))
        raiz.mkdir(parents=True, exist_ok=True)
        (raiz / "mesma_pessoa.json").write_text(
            json.dumps({"assinatura": marcas[modelos.MARCA_TITULOS]["assinatura"], "grupos": grupos}, separators=(",", ":")), encoding="utf-8")
