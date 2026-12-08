"""Ponte com o formato antigo de `dados/estaduais/PR/` para a parte legislativa da ALEP.

Arquivos: `deputados.json`, `presenca.json`, `materias_<ano>.json`, `normas_<ano>.json`, `votacoes.json`, `materias_votadas.json` e `pautas_<ano>.json`.

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `legislativo.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição na lista; `titular`).
- `presenca` <- `itens` de `presenca.json` (`detalhes.ordem`, `licenca`; periodo `AAAA` vira `ano` sem `mes`); `semTotais` fica no `coleta_arquivo`.
- `proposicao` <- `materias` de `materias_<ano>.json`; `norma` <- `normas` de `normas_<ano>.json`; `sessao` <- `itens` de `pautas_<ano>.json`.
- `votacao` e `voto` <- `votacoes` de `votacoes.json` (`detalhes.ordem` do voto), `estado_sessao_votacao` <- `sessoes`,
  `materia_votada` <- `materias_votadas.json`.
- `coleta_arquivo` <- o `coletadoEm` de cada arquivo (`presenca`, `materias`, `normas`, `votacoes`, `pautas`; `deputados.json` não tem), com
  `completaEm` (votações e pautas) e `semTotais` (presença) em `detalhes`.

`ligacoes.json` não passa por aqui: a base a guarda em `base/estaduais-pr/ligacoes.json` e quem monta `nucleo/ligacoes.json` é o `gerar`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.pr import comum
from coleta.estaduais.pr.comum import (
    CHAVE, DEPUTADOS_URL, F_PAUTAS, F_PRESENCA, F_VOTACOES, F_WEBSERVICES, LEGISLATURA, NORMAS_PAGINA, PAUTAS_PAGINA, PRESENCA_PAGINA,
    PROPOSICOES_PAGINA, VOTACOES_PAGINA, ler, escrever)
from coleta.estaduais.pr.legislativo import (
    _ordem, arquivo_votacoes, item_norma, item_parlamentar, item_presenca, item_proposicao, item_sessao, registro_estado_sessao,
    registro_materia_votada, registro_norma, registro_parlamentar, registro_presenca, registro_proposicao, registro_sessao, registros_votacao)
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/PR/deputados.json", "estaduais/PR/presenca.json", "estaduais/PR/materias_[0-9]*.json", "estaduais/PR/normas_[0-9]*.json",
            "estaduais/PR/votacoes.json", "estaduais/PR/materias_votadas.json", "estaduais/PR/pautas_[0-9]*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _cabecalho(fonte_id: str, nome: str, ano: int | None, conteudo: dict, *extras: str):
    """`ColetaArquivo` do arquivo antigo: o `coletadoEm` e os `extras` (campos do cabeçalho que existirem) em `detalhes`."""
    if conteudo.get("coletadoEm"):
        yield comum.coleta_arquivo(fonte_id, nome, ano, conteudo["coletadoEm"], {k: conteudo[k] for k in extras if k in conteudo})


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / "PR"
    deputados = ler(pasta / "deputados.json", {}) or {}
    for n, d in enumerate(deputados.get("deputados") or []):
        yield registro_parlamentar(d, n)

    conteudo = ler(pasta / "presenca.json", {}) or {}
    for n, item in enumerate(conteudo.get("itens") or []):
        yield registro_presenca(item, n)
    yield from _cabecalho(F_PRESENCA, "presenca", None, conteudo, "semTotais")

    for arquivo in sorted(pasta.glob("materias_[0-9]*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for codigo, m in (conteudo.get("materias") or {}).items():
            yield registro_proposicao(codigo, m, ano)
        yield from _cabecalho(F_WEBSERVICES, "materias", ano, conteudo)

    for arquivo in sorted(pasta.glob("normas_[0-9]*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for codigo, n in (conteudo.get("normas") or {}).items():
            yield registro_norma(codigo, n, ano)
        yield from _cabecalho(F_WEBSERVICES, "normas", ano, conteudo)

    conteudo = ler(pasta / "votacoes.json", {}) or {}
    materias = ler(pasta / "materias_votadas.json", {}) or {}
    votacoes = conteudo.get("votacoes") or {}
    for vid, v in votacoes.items():
        yield from registros_votacao(vid, v, materias.get(vid))
    for sid, e in (conteudo.get("sessoes") or {}).items():
        yield registro_estado_sessao(sid, e)
    for vid, m in materias.items():
        yield registro_materia_votada(vid, m, (votacoes.get(vid) or {}).get("fonte"))
    yield from _cabecalho(F_VOTACOES, "votacoes", None, conteudo, "completaEm")

    for arquivo in sorted(pasta.glob("pautas_[0-9]*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for chave, item in (conteudo.get("itens") or {}).items():
            yield registro_sessao(chave, item, ano)
        yield from _cabecalho(F_PAUTAS, "pautas", ano, conteudo, "completaEm")


def _anos(armazem: Armazem, entidade: str, arquivo: str) -> list[int]:
    """Anos com registros da entidade ou com o arquivo antigo gravado (arquivo do ano sem nenhum item)."""
    gravados = {r["ano"] for r in armazem.ler(CHAVE, "coleta_arquivo") if r["arquivo"] == arquivo and r.get("ano") is not None}
    return sorted(set(armazem.anos(CHAVE, entidade)) | gravados)


def _cabecalho_antigo(armazem: Armazem, nome: str, ano: int | None, *extras: str) -> dict:
    meta = comum.arquivo(armazem, nome, ano)
    cab = {"coletadoEm": meta["coletado_em"] if meta else None}
    detalhes = (meta or {}).get("detalhes") or {}
    cab.update({k: detalhes[k] for k in extras if k in detalhes})
    return cab


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos da parte legislativa da ALEP em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / "PR"

    deputados = sorted(armazem.ler(CHAVE, "parlamentar"), key=_ordem)
    if deputados:
        escrever(pasta / "deputados.json", {"fonte": DEPUTADOS_URL, "host": None, "legislatura": deputados[0].get("legislatura") or LEGISLATURA,
                                            "deputados": [item_parlamentar(r) for r in deputados]})

    itens = [item_presenca(r) for r in sorted(armazem.ler(CHAVE, "presenca"), key=_ordem)]
    if itens or comum.arquivo(armazem, "presenca", None):
        escrever(pasta / "presenca.json", {**_cabecalho_antigo(armazem, "presenca", None, "semTotais"), "fonte": PRESENCA_PAGINA, "itens": itens})

    for ano in _anos(armazem, "proposicao", "materias"):
        escrever(pasta / f"materias_{ano}.json", {**_cabecalho_antigo(armazem, "materias", ano), "fonte": PROPOSICOES_PAGINA,
                                                  "materias": {r["id_fonte"]: item_proposicao(r) for r in armazem.ler(CHAVE, "proposicao", ano)}})

    for ano in _anos(armazem, "norma", "normas"):
        escrever(pasta / f"normas_{ano}.json", {**_cabecalho_antigo(armazem, "normas", ano), "fonte": NORMAS_PAGINA,
                                                "normas": {r["id_fonte"]: item_norma(r) for r in armazem.ler(CHAVE, "norma", ano)}})

    votacoes = arquivo_votacoes(armazem)
    if votacoes["votacoes"] or votacoes["sessoes"] or comum.arquivo(armazem, "votacoes", None):
        cab = _cabecalho_antigo(armazem, "votacoes", None, "completaEm")
        escrever(pasta / "votacoes.json", {**cab, "fonte": VOTACOES_PAGINA, "sessoes": votacoes["sessoes"], "votacoes": votacoes["votacoes"]})
        escrever(pasta / "materias_votadas.json", votacoes["materiasVotadas"])
    elif votacoes["materiasVotadas"]:
        escrever(pasta / "materias_votadas.json", votacoes["materiasVotadas"])

    for ano in _anos(armazem, "sessao", "pautas"):
        escrever(pasta / f"pautas_{ano}.json", {**_cabecalho_antigo(armazem, "pautas", ano, "completaEm"), "fonte": PAUTAS_PAGINA,
                                                "itens": {r["id_fonte"]: item_sessao(r) for r in armazem.ler(CHAVE, "sessao", ano)}})
