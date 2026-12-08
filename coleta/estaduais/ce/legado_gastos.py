"""Ponte com o formato antigo de `dados/estaduais/CE/` para os gastos da Alece.

Arquivos: `verbas_<ano>.json`, `remuneracao_<ano>.json`, `diarias_<ano>.json`, `orgao_<ano>.json`, `gabinete.json` e `regras_ressarcimento.json`.

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `gastos.py`):
- `despesa` tipo `verba` <- `itens` de `verbas_<ano>.json` (`detalhes.ordem` guarda a posição; `url` = a página do mês).
- `despesa` tipo `remuneracao` <- `itens` de `remuneracao_<ano>.json` (`valor` = bruto).
- `despesa` tipo `diaria` <- `itens` de `diarias_<ano>.json`.
- `servidor` <- `itens` de `gabinete.json` (`ano` e `mes` da página; `cargo` = cargo, `detalhes.simbolo` = símbolo).
- `contrato` <- `itens` de `orgao_<ano>.json` (o id `ctr_` se refaz com `comum.FONTE_ID`, o tipo antigo e o idFonte).
- `regra_ressarcimento` <- `regras_ressarcimento.json` (`detalhes`: titulo, fonte, documentos).
- `coleta_arquivo` <- o `coletadoEm` de cada arquivo (`gabinete` guarda `ano` e `mes` em `detalhes`).

`fonte` do cabeçalho dos arquivos de verba, remuneração, diárias e órgão é constante do coletor; a do gabinete sai da página (mês) lida.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.ce import gastos
from coleta.estaduais.ce.comum import CHAVE, CONTRATOS_PAGINA, DIARIAS_PAGINA, PESSOAL_PAGINA, UF, VDP_PAGINA, escrever, ler

ARQUIVOS = ["estaduais/CE/verbas_[0-9]*.json", "estaduais/CE/remuneracao_[0-9]*.json", "estaduais/CE/diarias_[0-9]*.json", "estaduais/CE/orgao_[0-9]*.json",
            "estaduais/CE/gabinete.json", "estaduais/CE/regras_ressarcimento.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _arquivos(pasta: Path, prefixo: str) -> list[Path]:
    return sorted(a for a in pasta.glob(f"{prefixo}_*.json") if _ano(a) is not None)


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for prefixo, construir in (("verbas", gastos.verbas), ("remuneracao", gastos.remuneracoes), ("diarias", gastos.diarias)):
        for arquivo in _arquivos(pasta, prefixo):
            ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
            yield from construir([i for i in conteudo.get("itens") or [] if isinstance(i, dict)], ano)
            if conteudo.get("coletadoEm"):
                yield gastos.coleta_arquivo(prefixo, ano, conteudo["coletadoEm"])
    for arquivo in _arquivos(pasta, "orgao"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield gastos.contrato(item, ano)
        if conteudo.get("coletadoEm"):
            yield gastos.coleta_arquivo("orgao", ano, conteudo["coletadoEm"])
    conteudo = ler(pasta / "gabinete.json", None)
    if conteudo:
        itens = [i for i in conteudo.get("itens") or [] if isinstance(i, dict)]
        ano, mes = conteudo.get("ano"), conteudo.get("mes")
        yield from gastos.servidores(itens, ano, mes)
        if conteudo.get("coletadoEm"):
            yield gastos.coleta_arquivo("gabinete", None, conteudo["coletadoEm"], {"ano": ano, "mes": mes})
    achada = ler(pasta / "regras_ressarcimento.json", None)
    if achada:
        yield gastos.regra(achada)


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de gastos da Alece em `destino` (a árvore `dados/`)."""
    from nucleo.armazem import Armazem

    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF
    coletas = {(r["arquivo"], r.get("ano")): r for r in armazem.ler(CHAVE, "coleta_arquivo")}
    despesas = {a: list(armazem.ler(CHAVE, "despesa", a)) for a in armazem.anos(CHAVE, "despesa")}

    for nome, tipo, item, pagina in (("verbas", "verba", gastos.item_verba, VDP_PAGINA), ("remuneracao", "remuneracao", gastos.item_remuneracao, PESSOAL_PAGINA),
                                      ("diarias", "diaria", gastos.item_diaria, DIARIAS_PAGINA)):
        anos = {a for (n, a) in coletas if n == nome and a is not None} | {a for a, ds in despesas.items() if any(d["tipo"] == tipo for d in ds)}
        for ano in sorted(anos):
            registros = gastos.por_ordem(d for d in despesas.get(ano, []) if d["tipo"] == tipo)
            marca = coletas.get((nome, ano)) or {}
            escrever(pasta / f"{nome}_{ano}.json", {"coletadoEm": marca.get("coletado_em"), "fonte": pagina, "itens": [item(d) for d in registros]})

    servidores = gastos.por_ordem(armazem.ler(CHAVE, "servidor"))
    marca = coletas.get(("gabinete", None))
    if servidores or marca:
        detalhes = (marca or {}).get("detalhes") or {}
        ano, mes = detalhes.get("ano") or (servidores[0].get("ano") if servidores else None), detalhes.get("mes") or (servidores[0].get("mes") if servidores else None)
        escrever(pasta / "gabinete.json", {"coletadoEm": (marca or {}).get("coletado_em"), "ano": ano, "mes": mes,
                                           "fonte": servidores[0].get("url") if servidores else gastos.fonte_do_gabinete(ano, mes),
                                           "itens": [gastos.item_servidor(r) for r in servidores]})

    anos = {a for (n, a) in coletas if n == "orgao" and a is not None} | set(armazem.anos(CHAVE, "contrato"))
    for ano in sorted(anos):
        registros = sorted(armazem.ler(CHAVE, "contrato", ano), key=lambda r: r["id_fonte"])
        escrever(pasta / f"orgao_{ano}.json", {"coletadoEm": (coletas.get(("orgao", ano)) or {}).get("coletado_em"), "fonte": CONTRATOS_PAGINA,
                                               "itens": dict(gastos.item_contrato(r) for r in registros)})

    achada = next(iter(armazem.ler(CHAVE, "regra_ressarcimento")), None)
    if achada:
        escrever(pasta / "regras_ressarcimento.json", gastos.item_regra(achada))
