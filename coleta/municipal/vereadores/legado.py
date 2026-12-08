"""Ponte com o formato antigo dos vereadores dos TCEs: `dados/municipais/PE/vereadores.json` e `dados/municipais/PB/vereadores_<ano>.json`.

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `parlamentar` <- `itens` (PE: partição `sem-ano`; PB: o ano do arquivo; `id_fonte` = unidade|CPF mascarado|nome|ingresso em PE, unidade|matrícula|nome em PB).
- `coleta_arquivo` <- `coletadoEm` de cada arquivo (`fonte` é constante: `comum.PE_URL` e `comum.PB_PORTAL`).
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.municipal.vereadores import comum
from coleta.municipal.vereadores.comum import CHAVE, ColetaArquivo, ler
from coleta.municipal.vereadores.tce import registro_pb, registro_pe
from nucleo.armazem import Armazem

ARQUIVOS = ["municipais/PE/vereadores.json", "municipais/PB/vereadores_[0-9]*.json"]
CAMPOS_PE = ("municipio", "unidade", "nome", "cpf", "cargo", "matricula", "ingresso", "afastamento")
CAMPOS_PB = ("municipio", "unidade", "nome", "cpf", "cargo", "matricula", "ingresso", "primeiroMes", "ultimoMes")


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "municipais"
    conteudo = ler(pasta / "PE" / "vereadores.json", {}) or {}
    for item in conteudo.get("itens") or []:
        yield registro_pe(item)
    if conteudo.get("coletadoEm"):
        yield ColetaArquivo(fonte_id=comum.F_PE, id_fonte="pe-vereadores", arquivo="vereadores", uf="PE", coletado_em=conteudo["coletadoEm"])
    for arq in sorted((pasta / "PB").glob("vereadores_*.json")):
        sufixo = arq.stem.rsplit("_", 1)[-1]
        if not sufixo.isdigit():
            continue
        ano, conteudo = int(sufixo), ler(arq, {}) or {}
        for item in conteudo.get("itens") or []:
            yield registro_pb(item, ano)
        if conteudo.get("coletadoEm"):
            yield ColetaArquivo(fonte_id=comum.F_PB, id_fonte=f"pb-vereadores-{ano}", ano=ano, arquivo="vereadores", uf="PB", coletado_em=conteudo["coletadoEm"])


def _item(r: dict, campos: tuple[str, ...]) -> dict:
    d = r.get("detalhes") or {}
    return {k: (r["nome"] if k == "nome" else d.get(k)) for k in campos}


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos dos vereadores de PE e PB em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "municipais"
    leituras = {(r["uf"], r.get("ano")): r for r in armazem.ler(CHAVE, "coleta_arquivo")}

    de_pe = [_item(r, CAMPOS_PE) for r in armazem.ler(CHAVE, "parlamentar", None) if r["uf"] == "PE"]
    if de_pe or ("PE", None) in leituras:
        comum.escrever(pasta / "PE" / "vereadores.json", {
            "coletadoEm": leituras.get(("PE", None), {}).get("coletado_em"), "fonte": comum.PE_URL,
            "itens": sorted(de_pe, key=lambda i: (i["municipio"], i["ingresso"], i["nome"], i["unidade"] or "", i["cpf"] or ""))})
    for ano in sorted(set(armazem.anos(CHAVE, "parlamentar")) | {a for (uf, a) in leituras if uf == "PB" and a is not None}):
        itens = [_item(r, CAMPOS_PB) for r in armazem.ler(CHAVE, "parlamentar", ano) if r["uf"] == "PB"]
        comum.escrever(pasta / "PB" / f"vereadores_{ano}.json", {
            "coletadoEm": leituras.get(("PB", ano), {}).get("coletado_em"), "fonte": comum.PB_PORTAL,
            "itens": sorted(itens, key=lambda i: (i["municipio"], i["nome"], i["unidade"] or "", i["matricula"] or ""))})
