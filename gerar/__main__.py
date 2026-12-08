"""python -m gerar --base base --saida site/dados [--arvore <dir>]"""
import argparse
import sys
import tempfile
from pathlib import Path

from gerar import fatias, legado, principal


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m gerar")
    ap.add_argument("--base", type=Path, default=Path("base"), help="base de coleta (lida quando --arvore não é dado)")
    ap.add_argument("--saida", type=Path, default=Path("site/dados"))
    ap.add_argument("--arvore", type=Path, default=None, help="árvore dados/ já pronta: usa em vez de montar a partir da base")
    args = ap.parse_args(argv)

    if args.arvore is not None:
        principal.main(args.arvore, args.saida)
    else:
        with tempfile.TemporaryDirectory(prefix="mb_arvore_") as tmp:
            arvore = legado.montar_arvore(args.base, Path(tmp) / "dados")
            principal.main(arvore, args.saida)
    manifesto = fatias.fatiar(args.saida)
    print(f"{len(manifesto)} pastas em fatias")
    for problema in fatias.orcamento(args.saida):
        print(f"AVISO: orçamento de tamanho: {problema}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
