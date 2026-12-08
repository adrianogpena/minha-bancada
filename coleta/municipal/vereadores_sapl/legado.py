"""Ponte com o formato antigo dos vereadores pelo SAPL: `dados/municipais/<UF>/camaras_sapl.json` e `dados/municipais/<UF>/vereadores_sapl.json`.

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `camara` <- `camaras` de `camaras_sapl.json` (`id_fonte` = CNPJ).
- `leitura` <- entradas de `camaras` de `vereadores_sapl.json` (`lidoEm`, `erro`), `parlamentar` <- `itens` de cada entrada.
- `coleta_arquivo` <- `coletadoEm` dos dois arquivos (`fonte` é constante: `comum.INTERLEGIS`).
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.municipal.vereadores.comum import ColetaArquivo, escrever, ler
from coleta.municipal.vereadores_sapl import comum
from coleta.municipal.vereadores_sapl.camaras import _item, chave_item
from coleta.municipal.vereadores_sapl.comum import CHAVE, Camara, Leitura, mandato
from nucleo.armazem import Armazem

ARQUIVOS = ["municipais/*/camaras_sapl.json", "municipais/*/vereadores_sapl.json"]


def migrar(dados: Path) -> Iterator:
    for arq in sorted((Path(dados) / "municipais").glob("*/camaras_sapl.json")):
        uf, conteudo = arq.parent.name, ler(arq, {}) or {}
        for x in conteudo.get("camaras") or []:
            yield Camara(fonte_id=comum.F_INTERLEGIS, id_fonte=x["cnpj"], url=x["url"], uf=uf, nome=x["nome"], cnpj=x["cnpj"], municipio=x.get("municipio"))
        if conteudo.get("coletadoEm"):
            yield ColetaArquivo(fonte_id=comum.F_INTERLEGIS, id_fonte=f"camaras_sapl-{uf}", arquivo="camaras_sapl", uf=uf, coletado_em=conteudo["coletadoEm"])
    for arq in sorted((Path(dados) / "municipais").glob("*/vereadores_sapl.json")):
        uf, conteudo = arq.parent.name, ler(arq, {}) or {}
        for url, e in (conteudo.get("camaras") or {}).items():
            yield Leitura(fonte_id=comum.F_SAPL, id_fonte=url, url=url, uf=uf, nome=e["nome"], cnpj=e["cnpj"], municipio=e.get("municipio"),
                          lido_em=e["lidoEm"], erro=e.get("erro"))
            for i in e.get("itens") or []:
                yield mandato(uf, i)
        if conteudo.get("coletadoEm"):
            yield ColetaArquivo(fonte_id=comum.F_SAPL, id_fonte=f"vereadores_sapl-{uf}", arquivo="vereadores_sapl", uf=uf, coletado_em=conteudo["coletadoEm"])


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos dos vereadores pelo SAPL em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    coletas = {(r["arquivo"], r["uf"]): r["coletado_em"] for r in armazem.ler(CHAVE, "coleta_arquivo")}
    camaras: dict[str, list] = {}
    for r in armazem.ler(CHAVE, "camara"):
        camaras.setdefault(r["uf"], []).append({"nome": r["nome"], "cnpj": r["cnpj"], "municipio": r.get("municipio"), "url": r["url"]})
    itens: dict[tuple, list] = {}
    for r in armazem.ler(CHAVE, "parlamentar"):
        itens.setdefault((r["uf"], (r.get("detalhes") or {}).get("camara")), []).append(_item(r))
    leituras: dict[str, dict] = {}
    for r in armazem.ler(CHAVE, "leitura"):
        leituras.setdefault(r["uf"], {})[r["url"]] = {
            "municipio": r.get("municipio"), "nome": r["nome"], "cnpj": r["cnpj"], "lidoEm": r["lido_em"],
            "itens": sorted(itens.get((r["uf"], r["url"]), []), key=chave_item), **({"erro": r["erro"]} if r.get("erro") else {})}
    pasta = Path(destino) / "municipais"
    for uf in sorted(set(camaras) | {u for (a, u) in coletas if a == "camaras_sapl"}):
        escrever(pasta / uf / "camaras_sapl.json", {
            "coletadoEm": coletas.get(("camaras_sapl", uf)), "fonte": comum.INTERLEGIS,
            "camaras": sorted(camaras.get(uf, []), key=lambda x: (x["municipio"] or "", x["cnpj"]))})
    for uf in sorted(set(leituras) | {u for (a, u) in coletas if a == "vereadores_sapl"}):
        escrever(pasta / uf / "vereadores_sapl.json", {"coletadoEm": coletas.get(("vereadores_sapl", uf)), "fonte": comum.INTERLEGIS,
                                                       "camaras": leituras.get(uf, {})})
