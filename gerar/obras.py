"""
Obras paralisadas e inacabadas por UF (ObrasGov) para o site: site/dados/obras/<UF>.json e site/dados/obras/indice.json.

Lê dados/obras/<UF>.json (coletar_obras.py). Sem a pasta, não gera nada. A obra não é ligada a político: a fonte não tem autor.
"""

from pathlib import Path

from gerar import apoio as comum


def construir(bruto: Path) -> dict[str, dict]:
    """{UF: arquivo da UF} dos arquivos coletados, com itens por situação e nome."""
    pasta = bruto / "obras"
    saida = {}
    for arq in sorted(pasta.glob("??.json")) if pasta.exists() else []:
        dados = comum.ler(arq, {}) or {}
        if not dados.get("totais"):
            continue
        itens = sorted(dados.get("itens") or [], key=lambda i: (i.get("situacao", ""), i.get("nome", ""), i["id"]))
        saida[arq.stem] = {"uf": arq.stem, "coletadoEm": dados.get("coletadoEm"), "fonte": dados.get("fonte"), "totais": dados["totais"], "itens": itens}
    return saida


def salvar_obras(obras: dict[str, dict], saida: Path) -> int:
    """Grava os arquivos por UF e o índice; devolve quantas UFs."""
    if not obras:
        return 0
    for uf, dados in obras.items():
        comum.salvar(saida / "obras" / f"{uf}.json", dados)
    comum.salvar(saida / "obras" / "indice.json", [{"uf": uf, "coletadoEm": d["coletadoEm"], "totais": d["totais"]} for uf, d in sorted(obras.items())])
    return len(obras)
