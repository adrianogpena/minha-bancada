"""Ponte com o formato antigo de `dados/estaduais/DF/` para a parte legislativa da CLDF.

Arquivos: `deputados.json` ({fonte, host, legislatura, deputados}) e `materias_<ano>.json` ({coletadoEm, fonte, materias}).

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição, `detalhes.titular`). `fonte`, `host` e `legislatura` do arquivo são constantes do coletor
  (`comum.TSE_PAGINA`, `None`, `comum.LEGISLATURA`).
- `proposicao` <- `materias` de `materias_<ano>.json` (a chave da matéria é o `id_fonte`).
- `coleta_arquivo` <- o `coletadoEm` de cada `materias_<ano>.json` (`deputados.json` não tem).

`ligacoes.json` (nomes -> deputado) é gravado pela base (`Coletor.ligar`) e quem o junta em `nucleo/ligacoes.json` é o `gerar`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.df import comum
from coleta.estaduais.df.comum import CHAVE, UF, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/DF/deputados.json", "estaduais/DF/materias_[0-9]*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for n, d in enumerate((ler(pasta / "deputados.json", {}) or {}).get("deputados") or []):
        yield comum.parlamentar(d, n)
    for arquivo in sorted(a for a in pasta.glob("materias_*.json") if _ano(a) is not None):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for chave, m in (conteudo.get("materias") or {}).items():
            yield comum.proposicao(chave, m)
        yield comum.coleta_arquivo("materias", ano, conteudo.get("coletadoEm"))


def exportar(base: Path, destino: Path) -> None:
    """Refaz `deputados.json` e `materias_<ano>.json` da CLDF em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF
    parlamentares = sorted(armazem.ler(CHAVE, "parlamentar"), key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))
    if parlamentares:
        comum.escrever(pasta / "deputados.json", {
            "fonte": comum.TSE_PAGINA, "host": None, "legislatura": parlamentares[0].get("legislatura") or comum.LEGISLATURA,
            "deputados": [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
                           "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}
                          for r in parlamentares]})
    coletas = {r["ano"]: r for r in armazem.ler(CHAVE, "coleta_arquivo") if r["arquivo"] == "materias"}
    for ano in sorted(set(coletas) | set(armazem.anos(CHAVE, "proposicao"))):
        comum.escrever(pasta / f"materias_{ano}.json", {
            "coletadoEm": coletas.get(ano, {}).get("coletado_em"), "fonte": comum.PLE,
            "materias": {r["id_fonte"]: comum.item_proposicao(r) for r in sorted(armazem.ler(CHAVE, "proposicao", ano), key=lambda r: r["id_fonte"])}})
