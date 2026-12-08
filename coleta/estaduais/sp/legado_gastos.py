"""Ponte com o formato antigo de `dados/estaduais/SP/` para os gastos da Alesp.

Arquivos: `verbas_<ano>.json`, `remuneracao_<ano>.json`, `orgao_<ano>.json` e `regras_ressarcimento.json`. A Alesp não publica diárias, gabinete nem licitações.

Mapa (as chaves de `detalhes` estão em `gastos.py`):
- `despesa` `tipo` "verba" <- `itens` de `verbas_<ano>.json` e `tipo` "remuneracao" <- `itens` de `remuneracao_<ano>.json` (`detalhes.ordem` guarda a posição;
  os dois tipos dividem o arquivo `despesa` do ano).
- `contrato` <- `itens` de `orgao_<ano>.json` (o `id` `ctr_` se refaz com `FONTE_ID`, o tipo antigo e o `idFonte`); o `lidos` do arquivo fica no `coleta_arquivo` "orgao".
- `regra_ressarcimento` <- `regras_ressarcimento.json`.
- `coleta_arquivo` <- `coletadoEm` de `verbas`, `remuneracao` e `orgao` (por ano).
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.sp import comum, gastos
from coleta.estaduais.sp.comum import CHAVE, CONTRATOS_PAGINA, DESPESAS_PAGINA, FOLHA_INDICE, UF, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/SP/verbas_[0-9]*.json", "estaduais/SP/remuneracao_[0-9]*.json", "estaduais/SP/orgao_[0-9]*.json", "estaduais/SP/regras_ressarcimento.json"]
DESPESAS = (("verbas", "verba", DESPESAS_PAGINA), ("remuneracao", "remuneracao", FOLHA_INDICE))


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _arquivos(pasta: Path, padrao: str) -> list[Path]:
    return sorted(a for a in pasta.glob(padrao) if _ano(a) is not None)


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for nome, tipo, _ in DESPESAS:
        for arquivo in _arquivos(pasta, f"{nome}_*.json"):
            ano, envelope = _ano(arquivo), ler(arquivo, {}) or {}
            yield from gastos.ITENS[tipo][0](envelope.get("itens") or [], ano)
            if envelope.get("coletadoEm"):
                yield gastos.coleta_arquivo(nome, ano, envelope["coletadoEm"])
    for arquivo in _arquivos(pasta, "orgao_*.json"):
        ano, envelope = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (envelope.get("itens") or {}).values():
            yield gastos.contrato(item, ano)
        if envelope.get("coletadoEm"):
            yield gastos.coleta_arquivo("orgao", ano, envelope["coletadoEm"], lidos=envelope.get("lidos") or {})
    regras = ler(pasta / "regras_ressarcimento.json", None)
    if regras:
        yield gastos.regra(regras)


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de gastos da Alesp em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF
    coletas = {(r["arquivo"], r.get("ano")): r for r in armazem.ler(CHAVE, "coleta_arquivo")}

    def anos(arquivo: str, dos_registros) -> list[int]:
        return sorted({a for (n, a) in coletas if n == arquivo and a is not None} | set(dos_registros))

    despesas = {a: list(armazem.ler(CHAVE, "despesa", a)) for a in armazem.anos(CHAVE, "despesa")}
    for nome, tipo, pagina in DESPESAS:
        for ano in anos(nome, (a for a, rs in despesas.items() if any(r["tipo"] == tipo for r in rs))):
            comum.escrever(pasta / f"{nome}_{ano}.json", {"coletadoEm": coletas.get((nome, ano), {}).get("coletado_em"), "fonte": pagina,
                                                         "itens": gastos.itens_gravados_de(despesas.get(ano, []), tipo)})

    contratos = {a: list(armazem.ler(CHAVE, "contrato", a)) for a in armazem.anos(CHAVE, "contrato")}
    for ano in anos("orgao", (a for a, rs in contratos.items() if rs)):
        coleta = coletas.get(("orgao", ano), {})
        comum.escrever(pasta / f"orgao_{ano}.json", {"coletadoEm": coleta.get("coletado_em"), "fonte": CONTRATOS_PAGINA,
                                                    "itens": dict(gastos.item_do_contrato(r) for r in sorted(contratos.get(ano, []), key=lambda r: r["id_fonte"])),
                                                    "lidos": (coleta.get("detalhes") or {}).get("lidos") or {}})

    nova = next(iter(armazem.ler(CHAVE, "regra_ressarcimento")), None)
    if nova:
        comum.escrever(pasta / "regras_ressarcimento.json", gastos.item_regra(nova))
