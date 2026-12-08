"""python -m conferir [--base base] [--site site/dados] [--saida conferencia.txt] [--retrato <ligacoes.json>]

Monta a árvore `dados/` a partir da base, desfaz as fatias do site numa cópia e roda as verificações.
Termina com 0 mesmo com achados (o workflow usa `continue-on-error`).
"""
import argparse
import sys
import tempfile
from pathlib import Path

from conferir import comparar, verificacoes
from gerar import legado


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m conferir")
    ap.add_argument("--base", type=Path, default=Path("base"))
    ap.add_argument("--site", type=Path, default=Path("site/dados"))
    ap.add_argument("--saida", type=Path, default=Path("conferencia.txt"))
    ap.add_argument("--retrato", type=Path, help="ligações da conferência anterior (é regravado)")
    args = ap.parse_args(argv)
    if not (args.site / "meta.json").exists():
        raise SystemExit(f"Nada em {args.site}. Rode antes: python -m gerar")

    with tempfile.TemporaryDirectory(prefix="mb_conferir_") as tmp:
        arvore = legado.montar_arvore(args.base, Path(tmp) / "dados")
        site = comparar.desfazer_fatias(args.site, Path(tmp) / "site")
        repasse = ["--bruto", str(arvore), "--site", str(site), "--saida", str(args.saida)]
        if args.retrato:
            repasse += ["--retrato", str(args.retrato)]
        return verificacoes.main(repasse)


if __name__ == "__main__":
    sys.exit(main())
