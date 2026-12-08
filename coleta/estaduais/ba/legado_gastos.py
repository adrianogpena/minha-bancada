"""Ponte com o formato antigo de `dados/estaduais/BA/` para os gastos da ALBA.

Arquivos: `verbas_<ano>.json`, `orgao_<ano>.json` e `regras_ressarcimento.json`.

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `gastos.py`):
- `despesa` `tipo` "verba" <- `itens` de `verbas_<ano>.json` (`categoria` como a fonte publica; `detalhes`: `processo`, `notaFiscal`, `ordem` = posição no arquivo).
- `contrato` <- `itens` de `orgao_<ano>.json` (`id_fonte` = id da fonte; o `id` `ctr_` se refaz com `gastos.FONTE_CONTRATO` e o `idFonte`; `nomeChave` sai do
  fornecedor; `detalhes`: `modalidade`, `situacao`, `arquivos`).
- `regra_ressarcimento` <- `regras_ressarcimento.json`.
- `coleta_arquivo` <- o `coletadoEm` de `verbas_<ano>.json` e `orgao_<ano>.json`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.ba import comum
from coleta.estaduais.ba.comum import CHAVE, CONTRATOS_PAGINA, UF, VERBA_PAGINA, ler
from coleta.estaduais.ba.gastos import F_CONTRATOS, F_VERBAS, contrato, despesas_verba, item_contrato, item_regra, item_verba, regra
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/BA/verbas_[0-9]*.json", "estaduais/BA/orgao_[0-9]*.json", "estaduais/BA/regras_ressarcimento.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _arquivos(pasta: Path, padrao: str) -> list[Path]:
    return sorted(a for a in pasta.glob(padrao) if _ano(a) is not None)


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for arquivo in _arquivos(pasta, "verbas_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        yield from despesas_verba(conteudo.get("itens") or [], ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_VERBAS, "verbas", ano, conteudo["coletadoEm"])
    for arquivo in _arquivos(pasta, "orgao_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield contrato(item)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_CONTRATOS, "contratos", ano, conteudo["coletadoEm"])
    nova = ler(pasta / "regras_ressarcimento.json", None)
    if nova:
        yield regra(nova)


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de gastos da ALBA em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF
    coletas = {(r["arquivo"], r.get("ano")): r for r in armazem.ler(CHAVE, "coleta_arquivo")}

    anos = {a for (n, a) in coletas if n == "verbas"} | set(armazem.anos(CHAVE, "despesa"))
    for ano in sorted(a for a in anos if a is not None):
        registros = sorted((d for d in armazem.ler(CHAVE, "despesa", ano) if d["tipo"] == "verba"),
                           key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))
        comum.escrever(pasta / f"verbas_{ano}.json", {"coletadoEm": coletas.get(("verbas", ano), {}).get("coletado_em"), "fonte": f"{VERBA_PAGINA}?ano={ano}",
                                                       "itens": [item_verba(r) for r in registros]})

    anos = {a for (n, a) in coletas if n == "contratos"} | set(armazem.anos(CHAVE, "contrato"))
    for ano in sorted(a for a in anos if a is not None):
        registros = sorted(armazem.ler(CHAVE, "contrato", ano), key=lambda r: r["id_fonte"])
        comum.escrever(pasta / f"orgao_{ano}.json", {"coletadoEm": coletas.get(("contratos", ano), {}).get("coletado_em"), "fonte": CONTRATOS_PAGINA,
                                                      "itens": dict(item_contrato(r) for r in registros)})

    nova = next(iter(armazem.ler(CHAVE, "regra_ressarcimento")), None)
    if nova:
        comum.escrever(pasta / "regras_ressarcimento.json", item_regra(nova))
