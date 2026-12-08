"""Ponte com o formato antigo de `dados/estaduais/SE/` para os gastos da Alese.

Arquivos: `verbas_<ano>.json`, `remuneracao_<ano>.json`, `gabinete.json`, `orgao_<ano>.json` e `pncp_<ano>.json`.

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `despesa` `tipo` "verba" <- `itens` de `verbas_<ano>.json` e `tipo` "remuneracao" <- `itens` de `remuneracao_<ano>.json` (`detalhes.ordem` guarda a posição; os dois
  tipos dividem o arquivo `despesa` do ano).
- `servidor` <- `itens` de `gabinete.json` (o `id` `srv_` se refaz com `FONTE_ID` e a matrícula).
- `contrato` <- `itens` de `orgao_<ano>.json` (o `id` `ctr_` se refaz com `FONTE_ID`, o tipo antigo e o `idFonte`) e de `pncp_<ano>.json` (`FONTE_PNCP`); portal e
  PNCP dividem o arquivo `contrato` do ano e se distinguem pelo `fonte_id`.
- `coleta_arquivo` <- `coletadoEm` (e `completaEm`, `modificadoEm`, `pdfs`, `pdf`, `referencia`) de cada arquivo.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.adaptadores import pncp
from coleta.estaduais.se import comum
from coleta.estaduais.se.comum import CHAVE, F_CONTRATOS, F_PNCP, PAGINAS, UF, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/SE/verbas_[0-9]*.json", "estaduais/SE/remuneracao_[0-9]*.json", "estaduais/SE/gabinete.json", "estaduais/SE/orgao_[0-9]*.json",
            "estaduais/SE/pncp_[0-9]*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _arquivos(pasta: Path, padrao: str) -> list[Path]:
    return sorted(a for a in pasta.glob(padrao) if _ano(a) is not None)


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for nome, tipo in (("verbas", "verba"), ("remuneracao", "remuneracao")):
        for arquivo in _arquivos(pasta, f"{nome}_*.json"):
            ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
            yield from comum.ITENS[tipo][0](conteudo.get("itens") or [], ano)
            yield comum.coleta_arquivo(nome, ano, conteudo.get("coletadoEm"), conteudo.get("completaEm"), pdfs=conteudo.get("pdfs") or {})
    gabinete = ler(pasta / "gabinete.json", None)
    if gabinete is not None:
        for item in gabinete.get("itens") or []:
            yield comum.servidor(item, gabinete.get("fonte"))
        yield comum.coleta_arquivo("gabinete", None, gabinete.get("coletadoEm"), pdf=gabinete.get("pdf"), referencia=gabinete.get("referencia"),
                                   fonte=gabinete.get("fonte"))
    for arquivo in _arquivos(pasta, "orgao_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield comum.contrato(item, ano)
        yield comum.coleta_arquivo("orgao", ano, conteudo.get("coletadoEm"), atualizacao=conteudo.get("modificadoEm"))
    for arquivo in _arquivos(pasta, "pncp_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield comum.contrato_pncp(item, ano)
        yield comum.coleta_arquivo("pncp", ano, conteudo.get("coletadoEm"))


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de gastos da Alese em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF
    coletas = {(r["arquivo"], r.get("ano")): r for r in armazem.ler(CHAVE, "coleta_arquivo")}

    def anos(arquivo: str, anos_dos_registros) -> list[int]:
        return sorted({a for (n, a) in coletas if n == arquivo and a is not None} | set(anos_dos_registros))

    for nome, tipo, pagina in (("verbas", "verba", PAGINAS["ressarcimento"][1]), ("remuneracao", "remuneracao", PAGINAS["folha"][1])):
        do_ano = {a: [d for d in armazem.ler(CHAVE, "despesa", a) if d["tipo"] == tipo] for a in armazem.anos(CHAVE, "despesa")}
        for ano in anos(nome, (a for a, d in do_ano.items() if d)):
            coleta = coletas.get((nome, ano), {})
            comum.escrever(pasta / f"{nome}_{ano}.json", {
                "coletadoEm": coleta.get("coletado_em"), "completaEm": coleta.get("completa_em"), "fonte": pagina,
                "pdfs": (coleta.get("detalhes") or {}).get("pdfs") or {}, "itens": comum.itens_gravados_de(do_ano.get(ano, []), tipo)})

    servidores = list(armazem.ler(CHAVE, "servidor"))
    if servidores or ("gabinete", None) in coletas:
        coleta = coletas.get(("gabinete", None), {})
        d = coleta.get("detalhes") or {}
        comum.escrever(pasta / "gabinete.json", {"coletadoEm": coleta.get("coletado_em"), "pdf": d.get("pdf"), "referencia": d.get("referencia"), "fonte": d.get("fonte"),
                                                 "itens": sorted((comum.item_servidor(r) for r in servidores), key=comum.ordem_gabinete)})

    contratos_do_ano = {a: list(armazem.ler(CHAVE, "contrato", a)) for a in armazem.anos(CHAVE, "contrato")}
    for nome, fonte_id, pagina, item in (("orgao", F_CONTRATOS, PAGINAS["contratos"][1], comum.item_contrato),
                                         ("pncp", F_PNCP, f"{pncp.SITE}/contratos", comum.item_contrato_pncp)):
        existentes = {a: [r for r in rs if r["fonte_id"] == fonte_id] for a, rs in contratos_do_ano.items()}
        for ano in anos(nome, (a for a, rs in existentes.items() if rs)):
            coleta = coletas.get((nome, ano), {})
            envelope = {"coletadoEm": coleta.get("coletado_em"), "fonte": pagina, "itens": dict(item(r) for r in sorted(existentes.get(ano, []), key=lambda r: r["id_fonte"]))}
            if nome == "orgao":
                envelope["modificadoEm"] = coleta.get("atualizacao")
            comum.escrever(pasta / f"{nome}_{ano}.json", envelope)
