"""Ponte com o formato antigo de `dados/estaduais/MT/` para os gastos da ALMT.

Arquivos: `remuneracao_<ano>.json`, `diarias_<ano>.json`, `gabinete.json`, `orgao_<ano>.json` e `regras_ressarcimento.json`.

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `despesa` `tipo` "remuneracao" <- `itens` de `remuneracao_<ano>.json`; `tipo` "diaria" <- `itens` de `diarias_<ano>.json` (o arquivo é o ano da consulta; `detalhes.ordem`
  guarda a posição).
- `servidor` <- `itens` de `gabinete.json` (o `id` `srv_` se refaz com `FONTE_ID` e a matrícula).
- `contrato` <- `itens` de `orgao_<ano>.json` (o `id` `ctr_` se refaz com `FONTE_ID`, o tipo antigo e o `idFonte`; `nomeChave` sai do fornecedor).
- `regra_ressarcimento` <- `regras_ressarcimento.json`.
- `coleta_arquivo` <- `coletadoEm` (e `completaEm`, `atualizacao`) de cada arquivo com ano, e de `gabinete.json`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.mt import comum
from coleta.estaduais.mt.comum import CHAVE, UF, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/MT/remuneracao_[0-9]*.json", "estaduais/MT/diarias_[0-9]*.json", "estaduais/MT/gabinete.json", "estaduais/MT/orgao_[0-9]*.json",
            "estaduais/MT/regras_ressarcimento.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _arquivos(pasta: Path, padrao: str) -> list[Path]:
    return sorted(a for a in pasta.glob(padrao) if _ano(a) is not None)


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for arquivo in _arquivos(pasta, "remuneracao_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        yield from comum.remuneracoes(conteudo.get("itens") or [], ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo("remuneracao", ano, conteudo["coletadoEm"])
    for arquivo in _arquivos(pasta, "diarias_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        yield from comum.diarias(conteudo.get("itens") or [], ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo("diarias", ano, conteudo["coletadoEm"])
    conteudo = ler(pasta / "gabinete.json", {}) or {}
    for item in conteudo.get("itens") or []:
        yield comum.servidor(item)
    if conteudo.get("coletadoEm"):
        yield comum.coleta_arquivo("gabinete", None, conteudo["coletadoEm"])
    for arquivo in _arquivos(pasta, "orgao_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield comum.contrato(item, ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo("orgao", ano, conteudo["coletadoEm"], conteudo.get("completaEm"), conteudo.get("atualizacao"))
    regra = ler(pasta / "regras_ressarcimento.json", None)
    if regra:
        yield comum.regra(regra)


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de gastos da ALMT em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF
    coletas = {(r["arquivo"], r.get("ano")): r for r in armazem.ler(CHAVE, "coleta_arquivo")}

    def por_ordem(registros):
        return sorted(registros, key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))

    for tipo, nome, arquivo, item in (("remuneracao", "remuneracao", "remuneracao", comum.item_remuneracao), ("diaria", "diarias", "diarias", comum.item_diaria)):
        anos = {a for (n, a) in coletas if n == arquivo} | {a for a in armazem.anos(CHAVE, "despesa") if any(d["tipo"] == tipo for d in armazem.ler(CHAVE, "despesa", a))}
        for ano in sorted(a for a in anos if a is not None):
            registros = por_ordem(d for d in armazem.ler(CHAVE, "despesa", ano) if d["tipo"] == tipo)
            comum.escrever(pasta / f"{nome}_{ano}.json", {
                "coletadoEm": coletas.get((arquivo, ano), {}).get("coletado_em"), "fonte": comum.SERVIDORES_PAGINA if tipo == "remuneracao" else comum.DIARIAS_PAGINA,
                "itens": [item(d) for d in registros]})

    servidores = list(armazem.ler(CHAVE, "servidor"))
    if servidores or ("gabinete", None) in coletas:
        comum.escrever(pasta / "gabinete.json", {
            "coletadoEm": coletas.get(("gabinete", None), {}).get("coletado_em"), "fonte": comum.SERVIDORES_PAGINA,
            "itens": sorted((comum.item_servidor(r) for r in servidores), key=comum.ordem_gabinete)})

    anos = {a for (n, a) in coletas if n == "orgao"} | set(armazem.anos(CHAVE, "contrato"))
    for ano in sorted(a for a in anos if a is not None):
        coleta = coletas.get(("orgao", ano), {})
        comum.escrever(pasta / f"orgao_{ano}.json", {
            "coletadoEm": coleta.get("coletado_em"), "completaEm": coleta.get("completa_em"), "atualizacao": coleta.get("atualizacao"),
            "fonte": comum.CONTRATOS_PAGINA, "itens": dict(comum.item_contrato(r) for r in sorted(armazem.ler(CHAVE, "contrato", ano), key=lambda r: r["id_fonte"]))})

    regra = next(iter(armazem.ler(CHAVE, "regra_ressarcimento")), None)
    if regra:
        comum.escrever(pasta / "regras_ressarcimento.json", comum.item_regra(regra))
