"""Ponte com o formato antigo de `dados/estaduais/DF/` para os gastos da CLDF.

Arquivos: `verbas_<ano>.json`, `gabinete.json`, `orgao_<ano>.json` e `licitacoes_<ano>.json`.

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `despesa` `tipo` "verba" <- `itens` de `verbas_<ano>.json` (`detalhes.ordem` guarda a posição; o arquivo é o ano do recurso).
- `servidor` <- `itens` de `gabinete.json` (o `id` `srv_` se refaz com `FONTE_ID` e a matrícula).
- `contrato` <- `itens` de `orgao_<ano>.json` (o `id` `ctr_` se refaz com `FONTE_ID`, o tipo antigo e o `idFonte`; `nomeChave` sai do fornecedor) e, com `tipo`
  "licitacao", de `licitacoes_<ano>.json` (o `id` `lic_` se refaz com `FONTE_ID` e o processo; `mes` sai da data).
- `coleta_arquivo` <- `coletadoEm` e `recursoModificadoEm` de cada arquivo com ano, e `coletadoEm` e `referencia` de `gabinete.json`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.df import comum
from coleta.estaduais.df.comum import CHAVE, UF, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/DF/verbas_[0-9]*.json", "estaduais/DF/gabinete.json", "estaduais/DF/orgao_[0-9]*.json", "estaduais/DF/licitacoes_[0-9]*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _arquivos(pasta: Path, padrao: str) -> list[Path]:
    return sorted(a for a in pasta.glob(padrao) if _ano(a) is not None)


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for arquivo in _arquivos(pasta, "verbas_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        yield from comum.despesas_verba(conteudo.get("itens") or [], ano)
        yield comum.coleta_arquivo("verbas", ano, conteudo.get("coletadoEm"), conteudo.get("recursoModificadoEm"))
    gabinete = ler(pasta / "gabinete.json", None)
    if gabinete is not None:
        for item in gabinete.get("itens") or []:
            yield comum.servidor(item)
        yield comum.coleta_arquivo("gabinete", None, gabinete.get("coletadoEm"), referencia=gabinete.get("referencia"))
    for arquivo in _arquivos(pasta, "orgao_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield comum.contrato(item, ano)
        yield comum.coleta_arquivo("orgao", ano, conteudo.get("coletadoEm"), conteudo.get("recursoModificadoEm"))
    for arquivo in _arquivos(pasta, "licitacoes_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield comum.licitacao(item, ano)
        yield comum.coleta_arquivo("licitacoes", ano, conteudo.get("coletadoEm"), conteudo.get("recursoModificadoEm"))


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de gastos da CLDF em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF
    coletas = {(r["arquivo"], r.get("ano")): r for r in armazem.ler(CHAVE, "coleta_arquivo")}

    def anos(arquivo: str, anos_dos_registros) -> list[int]:
        return sorted({a for (n, a) in coletas if n == arquivo and a is not None} | set(anos_dos_registros))

    despesas_do_ano = {a: [d for d in armazem.ler(CHAVE, "despesa", a) if d["tipo"] == "verba"] for a in armazem.anos(CHAVE, "despesa")}
    for ano in anos("verbas", (a for a, d in despesas_do_ano.items() if d)):
        coleta = coletas.get(("verbas", ano), {})
        registros = sorted(despesas_do_ano.get(ano, []), key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))
        comum.escrever(pasta / f"verbas_{ano}.json", {"coletadoEm": coleta.get("coletado_em"), "fonte": comum.PAGINA_VERBAS,
                                                      "recursoModificadoEm": coleta.get("recurso_modificado_em"), "itens": [comum.item_verba(r) for r in registros]})

    servidores = list(armazem.ler(CHAVE, "servidor"))
    if servidores or ("gabinete", None) in coletas:
        coleta = coletas.get(("gabinete", None), {})
        comum.escrever(pasta / "gabinete.json", {"coletadoEm": coleta.get("coletado_em"), "referencia": coleta.get("referencia"), "fonte": comum.PAGINA_SERVIDORES,
                                                 "itens": sorted((comum.item_servidor(r) for r in servidores), key=comum.ordem_gabinete)})

    contratos_do_ano = {a: list(armazem.ler(CHAVE, "contrato", a)) for a in armazem.anos(CHAVE, "contrato")}
    for arquivo, licitacao, pagina, item in (("orgao", False, comum.PAGINA_CONTRATOS, comum.item_contrato), ("licitacoes", True, comum.PAGINA_LICITACOES, comum.item_licitacao)):
        existentes = {a: [r for r in rs if (r["tipo"] == "licitacao") == licitacao] for a, rs in contratos_do_ano.items()}
        for ano in anos(arquivo, (a for a, rs in existentes.items() if rs)):
            coleta = coletas.get((arquivo, ano), {})
            comum.escrever(pasta / f"{arquivo}_{ano}.json", {
                "coletadoEm": coleta.get("coletado_em"), "fonte": pagina, "recursoModificadoEm": coleta.get("recurso_modificado_em"),
                "itens": dict(item(r) for r in sorted(existentes.get(ano, []), key=lambda r: r["id_fonte"]))})
