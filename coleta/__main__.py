"""CLI da coleta: `python -m coleta <chave>... [--grupo g] [--base base] [--hoje AAAA-MM-DD]`, `--matriz` ou `novo-estado <UF>`."""

import argparse
import importlib
import json
import sys
from datetime import date
from pathlib import Path

from coleta import novo_estado
from nucleo import fontes


def matriz(registro, semanal: bool = False) -> dict:
    """{"include": [{chave, grupo, brasil, prazo_min}]} das chaves diárias (e semanais com `semanal`) que têm coletor."""
    frequencias = {"diaria", "semanal"} if semanal else {"diaria"}
    include = [
        {"chave": c.chave, "grupo": c.grupo, "brasil": c.brasil, "prazo_min": c.prazo_min}
        for c in registro.values()
        if c.frequencia in frequencias and c.coletor
    ]
    return {"include": include}


def rodar_chave(chave: str, registro, base: Path, hoje: date | None) -> None:
    cadastro = registro[chave]
    if not cadastro.coletor:
        print(f"aviso: {chave}: sem coletor no registro; pulada", file=sys.stderr)
        return
    try:
        modulo = importlib.import_module(cadastro.coletor)
    except ModuleNotFoundError as e:
        if e.name and (cadastro.coletor == e.name or cadastro.coletor.startswith(e.name + ".")):
            print(f"aviso: {chave}: módulo {cadastro.coletor} ainda não existe; pulada", file=sys.stderr)
            return
        raise
    modulo.Coletor(base=base, hoje=hoje, registro=registro).rodar()


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["novo-estado"]:
        return novo_estado.main(argv[1:])
    p =argparse.ArgumentParser(prog="python -m coleta")
    p.add_argument("chaves", nargs="*", help="chaves do registro (fontes/<chave>.yaml)")
    p.add_argument("--grupo", help="roda todas as chaves do grupo")
    p.add_argument("--base", type=Path, default=Path("base"))
    p.add_argument("--hoje", type=date.fromisoformat, help="AAAA-MM-DD")
    p.add_argument("--matriz", action="store_true", help="imprime a matriz do workflow em JSON")
    p.add_argument("--semanal", action="store_true", help="com --matriz, inclui as chaves semanais")
    p.add_argument("--registro", type=Path, default=Path("fontes"), help="pasta do registro")
    a = p.parse_args(argv)

    registro = fontes.carregar(a.registro)
    if a.matriz:
        print(json.dumps(matriz(registro, a.semanal), ensure_ascii=False))
        return 0

    chaves = list(a.chaves)
    if a.grupo:
        chaves += [c.chave for c in registro.values() if c.grupo == a.grupo and c.chave not in chaves]
    if not chaves:
        p.error("informe chaves, --grupo ou --matriz")
    desconhecidas = [c for c in chaves if c not in registro]
    if desconhecidas:
        p.error(f"chave fora do registro: {', '.join(desconhecidas)}")
    for chave in chaves:
        rodar_chave(chave, registro, a.base, a.hoje)
    return 0


if __name__ == "__main__":
    sys.exit(main())
