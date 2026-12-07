"""Ponte com o formato antigo: dados/tse/<conjunto>/<ano>/<UF>.json e _coleta.json, com conjunto = coligacoes, partidos, disputa, eleitorado,
contas e secoes (cada arquivo é `{local: resumo}`; no de eleitorado o local `_uf` é o total do estado)."""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.tse.consultas import modelos
from nucleo.armazem import Armazem
from nucleo.esquemas.base import Registro

PASTA = "tse-consultas"
ARQUIVOS = [f"tse/{pasta}/[0-9]*/{nome}" for _, _, pasta, _ in modelos.CONJUNTOS.values() for nome in ("[A-Z][A-Z].json", "_coleta.json")]


def _ler(arq: Path):
    return json.loads(arq.read_text(encoding="utf-8"))


def migrar(dados: Path) -> Iterator[Registro]:
    for conjunto, (_, _, pasta, _) in modelos.CONJUNTOS.items():
        for dir_ano in sorted(p for p in (Path(dados) / "tse" / pasta).glob("*") if p.is_dir() and p.name.isdigit()):
            ano = int(dir_ano.name)
            ufs = []
            for arq in sorted(dir_ano.glob("[A-Z][A-Z].json")):
                ufs.append(arq.stem)
                for local, resumo in _ler(arq).items():
                    yield modelos.resumo(conjunto, ano, arq.stem, local, resumo)
            coleta = dir_ano / "_coleta.json"
            if coleta.exists():
                yield modelos.marca(conjunto, ano, **_ler(coleta), ufs=ufs)


def _escrever(arq: Path, corpo) -> None:
    arq.write_text(json.dumps(corpo, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def exportar(base: Path, destino: Path) -> None:
    armazem = Armazem(Path(base))
    marcas = {m["id_fonte"]: m for m in armazem.ler(PASTA, "marca")}
    for conjunto, (classe, _, pasta, _) in modelos.CONJUNTOS.items():
        for ano in armazem.anos(PASTA, classe.ENTIDADE):
            dir_ano = Path(destino) / "tse" / pasta / str(ano)
            dir_ano.mkdir(parents=True, exist_ok=True)
            for antigo in [*dir_ano.glob("[A-Z][A-Z].json"), dir_ano / "_coleta.json"]:
                antigo.unlink(missing_ok=True)
            marca = marcas.get(f"{conjunto}:{ano}")
            por_uf: dict[str, dict] = {uf: {} for uf in ((marca or {}).get("detalhes") or {}).get("ufs", [])}
            for r in armazem.ler(PASTA, classe.ENTIDADE, ano):
                por_uf.setdefault(r["uf"], {})[r["local"]] = r.get("detalhes") or {}
            for uf, mapa in por_uf.items():
                _escrever(dir_ano / f"{uf}.json", mapa)
            if marca:
                _escrever(dir_ano / "_coleta.json", modelos.coleta_antiga(marca))
