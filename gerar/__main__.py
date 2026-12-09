"""python -m gerar --base base --saida site/dados [--arvore <dir>]"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

from gerar import calendario, fatias, legado, plano_governo, principal, saude
from nucleo import fontes

REGISTRO = Path(__file__).resolve().parent.parent / "fontes"


def datar(meta: Path, saude_fontes: dict) -> None:
    """`atualizadoEm` do rodapé: o dia da coleta mais recente registrada na base."""
    dias = [c["ultima_leitura"] for c in saude_fontes["coletores"] if c["ultima_leitura"]]
    if dias:
        dados = json.loads(meta.read_text(encoding="utf-8"))
        meta.write_text(json.dumps({**dados, "atualizadoEm": max(dias)}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m gerar")
    ap.add_argument("--base", type=Path, default=Path("base"), help="base de coleta (monta a árvore quando --arvore não é dado; dá a saúde das fontes)")
    ap.add_argument("--saida", type=Path, default=Path("site/dados"))
    ap.add_argument("--arvore", type=Path, default=None, help="árvore dados/ já pronta: usa em vez de montar a partir da base")
    args = ap.parse_args(argv)

    if args.arvore is not None:
        principal.main(args.arvore, args.saida)
    else:
        with tempfile.TemporaryDirectory(prefix="mb_arvore_") as tmp:
            arvore = legado.montar_arvore(args.base, Path(tmp) / "dados")
            principal.main(arvore, args.saida)
    print(f"Planos de governo: {plano_governo.salvar(args.base, args.saida)}")
    print(f"Calendário: {calendario.salvar(args.base, args.saida)} meses")
    datar(args.saida / "meta.json", saude.gerar(args.base, fontes.carregar(REGISTRO), args.saida))
    manifesto = fatias.fatiar(args.saida)
    print(f"{len(manifesto)} pastas em fatias")
    for problema in fatias.orcamento(args.saida):
        print(f"AVISO: orçamento de tamanho: {problema}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
