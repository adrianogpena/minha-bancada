"""Ponte com o formato antigo de `dados/estaduais/PA/` para os gastos da ALEPA.

Arquivos: `verbas_<ano>.json`, `diarias_<ano>.json`, `gabinete.json`, `remuneracao_<ano>.json`, `orgao_<ano>.json` e `licitacoes_<ano>.json`.

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `gastos.py`):
- `despesa` `verba` e `gabinete` <- `itens` de `verbas_<ano>.json` (o item com `assessores` é a verba de gabinete; `detalhes.ordem` = posição no arquivo).
- `despesa` `diaria` <- `itens` de `diarias_<ano>.json` (`detalhes`: `motivo`, `destino`, `ordem`).
- `despesa` `remuneracao` <- `itens` de `remuneracao_<ano>.json` (`valor` = bruto; `detalhes`: `liquido`, `componentes`, `ordem`); `meses` e `buscas` do arquivo vão no
  `detalhes` do `coleta_arquivo` `remuneracao` do ano.
- `servidor` <- `itens` de `gabinete.json` (o `id` `srv_` se refaz com `FONTE_ID`_sigep e a matrícula; `cargo` = `simbolo`).
- `contrato` `contrato` e `ata` <- `itens` de `orgao_<ano>.json` (o `id` `ctr_` se refaz com `FONTE_ID`, o tipo antigo e o `idFonte`; `ata_registro` vira `ata`).
- `contrato` `licitacao` e `dispensa` <- `itens` de `licitacoes_<ano>.json` (o `id` `lic_` se refaz com `FONTE_ID`_licitacao e o `idFonte`; `contratacao_direta` vira `dispensa`).
- `coleta_arquivo` <- o `coletadoEm` de cada arquivo (`verbas`, `diarias`, `remuneracao`, `orgao`, `licitacoes`, `gabinete`).

`fonte` dos arquivos é constante do coletor.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.pa import comum, gastos
from coleta.estaduais.pa.comum import CHAVE, CONTRATOS_PAGINA, DIARIAS_PAGINA, LICITACOES_PAGINA, UF, VERBA_PAGINA, escrever, ler
from coleta.estaduais.pa.gastos import (
    F_CONTRATOS, F_DIARIAS, F_LICITACOES, F_PESSOAL, F_REMUNERACAO, F_VERBA, PESSOAL_PAGINA, SERVIDORES_PAGINA)
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/PA/verbas_[0-9]*.json", "estaduais/PA/diarias_[0-9]*.json", "estaduais/PA/gabinete.json", "estaduais/PA/remuneracao_[0-9]*.json",
            "estaduais/PA/orgao_[0-9]*.json", "estaduais/PA/licitacoes_[0-9]*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _arquivos(pasta: Path, padrao: str) -> list[Path]:
    return sorted(a for a in pasta.glob(padrao) if _ano(a) is not None)


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for arquivo in _arquivos(pasta, "verbas_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        yield from gastos.despesas_verba(conteudo.get("itens") or [], ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_VERBA, "verbas", ano, conteudo["coletadoEm"])
    for arquivo in _arquivos(pasta, "diarias_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        yield from gastos.despesas_diarias(conteudo.get("itens") or [], ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_DIARIAS, "diarias", ano, conteudo["coletadoEm"])
    gabinete = ler(pasta / "gabinete.json", None)
    if gabinete is not None:
        for item in gabinete.get("itens") or []:
            yield gastos.servidor(item)
        if gabinete.get("coletadoEm"):
            yield comum.coleta_arquivo(F_PESSOAL, "gabinete", None, gabinete["coletadoEm"])
    for arquivo in _arquivos(pasta, "remuneracao_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        yield from gastos.despesas_remuneracao(conteudo.get("itens") or [], ano)
        if conteudo.get("coletadoEm"):
            yield gastos.marca(F_REMUNERACAO, "remuneracao", ano, conteudo["coletadoEm"], meses=conteudo.get("meses") or {}, buscas=conteudo.get("buscas") or {})
    for arquivo in _arquivos(pasta, "orgao_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield gastos.contrato(item, ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_CONTRATOS, "orgao", ano, conteudo["coletadoEm"])
    for arquivo in _arquivos(pasta, "licitacoes_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield gastos.licitacao(item, ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_LICITACOES, "licitacoes", ano, conteudo["coletadoEm"])


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de gastos da ALEPA em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF
    coletas = {(r["arquivo"], r.get("ano")): r for r in armazem.ler(CHAVE, "coleta_arquivo")}

    def anos(arquivo: str, anos_dos_registros) -> list[int]:
        return sorted({a for (n, a) in coletas if n == arquivo and a is not None} | set(anos_dos_registros))

    def dia(arquivo: str, ano: int | None) -> str | None:
        return coletas.get((arquivo, ano), {}).get("coletado_em")

    despesas = {a: list(armazem.ler(CHAVE, "despesa", a)) for a in armazem.anos(CHAVE, "despesa")}

    def do_tipo(ano: int, tipos: tuple) -> list[dict]:
        return sorted((r for r in despesas.get(ano, []) if r["tipo"] in tipos), key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))

    for ano in anos("verbas", (a for a in despesas if do_tipo(a, ("verba", "gabinete")))):
        escrever(pasta / f"verbas_{ano}.json", {"coletadoEm": dia("verbas", ano), "fonte": VERBA_PAGINA,
                                                "itens": [gastos.item_verba(r) for r in do_tipo(ano, ("verba", "gabinete"))]})
    for ano in anos("diarias", (a for a in despesas if do_tipo(a, ("diaria",)))):
        escrever(pasta / f"diarias_{ano}.json", {"coletadoEm": dia("diarias", ano), "fonte": DIARIAS_PAGINA,
                                                 "itens": [gastos.item_diaria(r) for r in do_tipo(ano, ("diaria",))]})

    servidores = list(armazem.ler(CHAVE, "servidor"))
    if servidores or ("gabinete", None) in coletas:
        escrever(pasta / "gabinete.json", {"coletadoEm": dia("gabinete", None), "fonte": PESSOAL_PAGINA,
                                           "itens": sorted((gastos.item_servidor(r) for r in servidores), key=gastos.ordem_gabinete)})

    for ano in anos("remuneracao", (a for a in despesas if do_tipo(a, ("remuneracao",)))):
        detalhes = (coletas.get(("remuneracao", ano)) or {}).get("detalhes") or {}
        itens = sorted((gastos.item_remuneracao(r) for r in do_tipo(ano, ("remuneracao",))), key=lambda i: (i["mes"], i["idDeputado"]))
        escrever(pasta / f"remuneracao_{ano}.json", {"coletadoEm": dia("remuneracao", ano), "fonte": SERVIDORES_PAGINA, "meses": detalhes.get("meses") or {},
                                                     "buscas": detalhes.get("buscas") or {}, "itens": itens})

    contratos_do_ano = {a: list(armazem.ler(CHAVE, "contrato", a)) for a in armazem.anos(CHAVE, "contrato")}
    for arquivo, tipos, pagina, item in (("orgao", gastos.TIPOS_ORGAO, CONTRATOS_PAGINA, gastos.item_contrato),
                                         ("licitacoes", gastos.TIPOS_LICITACAO, LICITACOES_PAGINA, gastos.item_licitacao)):
        existentes = {a: [r for r in rs if r["tipo"] in tipos] for a, rs in contratos_do_ano.items()}
        for ano in anos(arquivo, (a for a, rs in existentes.items() if rs)):
            escrever(pasta / f"{arquivo}_{ano}.json", {"coletadoEm": dia(arquivo, ano), "fonte": pagina,
                                                       "itens": dict(item(r) for r in sorted(existentes.get(ano, []), key=lambda r: r["id_fonte"]))})
