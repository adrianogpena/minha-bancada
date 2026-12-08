"""Ponte com o formato antigo de `dados/estaduais/GO/` para os gastos da Alego.

Arquivos: `verbas_<ano>.json`, `remuneracao_<ano>.json`, `diarias_<ano>.json`, `orgao_<ano>.json` e `regras_ressarcimento.json`.

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `despesa` `tipo` "verba", "remuneracao" e "diaria" <- `itens` de `verbas_<ano>.json`, `remuneracao_<ano>.json` e `diarias_<ano>.json` (o arquivo é o ano; `detalhes.ordem`
  guarda a posição).
- `contrato` <- `itens` de `orgao_<ano>.json` (o `id` `ctr_` se refaz com `FONTE_ID`, o tipo antigo e o `idFonte`; `nomeChave` sai do fornecedor).
- `regra_ressarcimento` <- `regras_ressarcimento.json`.
- `coleta_arquivo` <- `coletadoEm` de cada arquivo com ano.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.go import comum
from coleta.estaduais.go.comum import CHAVE, UF, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/GO/verbas_[0-9]*.json", "estaduais/GO/remuneracao_[0-9]*.json", "estaduais/GO/diarias_[0-9]*.json", "estaduais/GO/orgao_[0-9]*.json",
            "estaduais/GO/regras_ressarcimento.json"]

# (arquivo antigo, tipo da despesa, converte itens em despesas, converte despesa em item, link do arquivo)
DESPESAS = [("verbas", "verba", comum.verbas, comum.item_verba, comum.VERBA_PAGINA),
            ("remuneracao", "remuneracao", comum.remuneracoes, comum.item_remuneracao_gravado, comum.REMUNERACAO_PAGINA),
            ("diarias", "diaria", comum.diarias, comum.item_diaria, comum.DIARIAS_PAGINA)]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _arquivos(pasta: Path, padrao: str) -> list[Path]:
    return sorted(a for a in pasta.glob(padrao) if _ano(a) is not None)


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for nome, _tipo, para_despesas, _item, _pagina in DESPESAS:
        for arquivo in _arquivos(pasta, f"{nome}_*.json"):
            ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
            yield from para_despesas(conteudo.get("itens") or [], ano)
            if conteudo.get("coletadoEm"):
                yield comum.coleta_arquivo(nome, ano, conteudo["coletadoEm"])
    for arquivo in _arquivos(pasta, "orgao_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield comum.contrato(item, ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo("orgao", ano, conteudo["coletadoEm"])
    regra = ler(pasta / "regras_ressarcimento.json", None)
    if regra:
        yield comum.regra(regra)


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de gastos da Alego em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF
    coletas = {(r["arquivo"], r.get("ano")): r for r in armazem.ler(CHAVE, "coleta_arquivo")}

    for nome, tipo, _para, item, pagina in DESPESAS:
        por_ano = {a: [d for d in armazem.ler(CHAVE, "despesa", a) if d["tipo"] == tipo] for a in armazem.anos(CHAVE, "despesa")}
        anos = {a for a, ds in por_ano.items() if ds} | {a for (n, a) in coletas if n == nome}
        for ano in sorted(anos):
            comum.escrever(pasta / f"{nome}_{ano}.json", {"coletadoEm": coletas.get((nome, ano), {}).get("coletado_em"), "fonte": pagina,
                                                         "itens": [item(d) for d in comum.por_ordem(por_ano.get(ano, []))]})

    anos = {a for (n, a) in coletas if n == "orgao"} | set(armazem.anos(CHAVE, "contrato"))
    for ano in sorted(anos):
        comum.escrever(pasta / f"orgao_{ano}.json", {
            "coletadoEm": coletas.get(("orgao", ano), {}).get("coletado_em"), "fonte": comum.ORGAO_PAGINA,
            "itens": dict(comum.item_contrato(r) for r in sorted(armazem.ler(CHAVE, "contrato", ano), key=lambda r: r["id_fonte"]))})

    regra = next(iter(armazem.ler(CHAVE, "regra_ressarcimento")), None)
    if regra:
        comum.escrever(pasta / "regras_ressarcimento.json", comum.item_regra(regra))
