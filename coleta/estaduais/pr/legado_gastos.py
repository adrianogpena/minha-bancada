"""Ponte com o formato antigo de `dados/estaduais/PR/` para os gastos da ALEP.

Arquivos: `diarias_<ano>.json`, `remuneracao_<ano>.json`, `gabinete.json`, `orgao_<ano>.json` e `regras_ressarcimento.json`.

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `gastos.py`):
- `despesa` tipo `diaria` <- `itens` de `diarias_<ano>.json` (`detalhes.ordem` guarda a posição; o `mes` só existe nos itens lidos pelo coletor atual).
- `despesa` tipo `remuneracao` <- `itens` de `remuneracao_<ano>.json` (`valor` = bruto).
- `servidor` <- `itens` de `gabinete.json` (`cargo` = símbolo).
- `contrato` <- `itens` de `orgao_<ano>.json` (o `idFonte` volta inteiro quando só tem dígitos; o id `ctr_` se refaz com `comum.FONTE_ID`, o tipo antigo e o idFonte).
- `regra_ressarcimento` <- `regras_ressarcimento.json`.
- `coleta_arquivo` <- o `coletadoEm` de cada arquivo (`diarias`, `remuneracao` com `ultimoMesLidoEm`, `gabinete`, `orgao`).
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.pr import comum
from coleta.estaduais.pr.comum import CHAVE, CONTRATOS_URL, DIARIAS_PAGINA, GABINETE_PAGINA, REMUNERACAO_PAGINA, ler, escrever
from coleta.estaduais.pr.gastos import (
    F_CONTRATOS, F_DIARIAS, F_TRANSPARENCIA, contrato, diarias, item_contrato, item_diaria, item_regra, item_remuneracao, item_servidor, regra, remuneracoes,
    servidores)
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/PR/diarias_[0-9]*.json", "estaduais/PR/remuneracao_[0-9]*.json", "estaduais/PR/gabinete.json", "estaduais/PR/orgao_[0-9]*.json",
            "estaduais/PR/regras_ressarcimento.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _arquivos(pasta: Path, padrao: str) -> list[Path]:
    return sorted(a for a in pasta.glob(padrao) if _ano(a) is not None)


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / "PR"
    for arquivo in _arquivos(pasta, "diarias_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        yield from diarias([i for i in conteudo.get("itens") or [] if isinstance(i, dict)], ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_DIARIAS, "diarias", ano, conteudo["coletadoEm"])
    for arquivo in _arquivos(pasta, "remuneracao_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        yield from remuneracoes([i for i in conteudo.get("itens") or [] if isinstance(i, dict)], ano)
        if conteudo.get("coletadoEm"):
            extras = {"ultimoMesLidoEm": conteudo["ultimoMesLidoEm"]} if "ultimoMesLidoEm" in conteudo else {}
            yield comum.coleta_arquivo(F_TRANSPARENCIA, "remuneracao", ano, conteudo["coletadoEm"], extras)
    conteudo = ler(pasta / "gabinete.json", None)
    if conteudo:
        yield from servidores([i for i in conteudo.get("itens") or [] if isinstance(i, dict)])
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_TRANSPARENCIA, "gabinete", None, conteudo["coletadoEm"])
    for arquivo in _arquivos(pasta, "orgao_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield contrato(item, ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_CONTRATOS, "orgao", ano, conteudo["coletadoEm"])
    achada = ler(pasta / "regras_ressarcimento.json", None)
    if achada:
        yield regra(achada)


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de gastos da ALEP em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / "PR"
    coletas = {(r["arquivo"], r.get("ano")): r for r in armazem.ler(CHAVE, "coleta_arquivo")}
    despesas = {a: list(armazem.ler(CHAVE, "despesa", a)) for a in armazem.anos(CHAVE, "despesa")}

    for nome, tipo, item, pagina in (("diarias", "diaria", item_diaria, DIARIAS_PAGINA), ("remuneracao", "remuneracao", item_remuneracao, REMUNERACAO_PAGINA)):
        anos = {a for (n, a) in coletas if n == nome and a is not None} | {a for a, ds in despesas.items() if any(d["tipo"] == tipo for d in ds)}
        for ano in sorted(anos):
            registros = sorted((d for d in despesas.get(ano, []) if d["tipo"] == tipo), key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))
            marca = coletas.get((nome, ano)) or {}
            conteudo = {"coletadoEm": marca.get("coletado_em"), "fonte": pagina, "itens": [item(d) for d in registros]}
            if nome == "remuneracao":
                conteudo["ultimoMesLidoEm"] = (marca.get("detalhes") or {}).get("ultimoMesLidoEm")
            escrever(pasta / f"{nome}_{ano}.json", conteudo)

    servidores_ = sorted(armazem.ler(CHAVE, "servidor"), key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))
    if servidores_ or ("gabinete", None) in coletas:
        escrever(pasta / "gabinete.json", {"coletadoEm": (coletas.get(("gabinete", None)) or {}).get("coletado_em"), "fonte": GABINETE_PAGINA,
                                           "itens": [item_servidor(r) for r in servidores_]})

    anos = {a for (n, a) in coletas if n == "orgao" and a is not None} | set(armazem.anos(CHAVE, "contrato"))
    for ano in sorted(anos):
        registros = sorted(armazem.ler(CHAVE, "contrato", ano), key=lambda r: r["id_fonte"])
        escrever(pasta / f"orgao_{ano}.json", {"coletadoEm": (coletas.get(("orgao", ano)) or {}).get("coletado_em"), "fonte": CONTRATOS_URL,
                                               "itens": dict(item_contrato(r) for r in registros)})

    achada = next(iter(armazem.ler(CHAVE, "regra_ressarcimento")), None)
    if achada:
        escrever(pasta / "regras_ressarcimento.json", item_regra(achada))
