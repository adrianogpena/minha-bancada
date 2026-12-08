"""Ponte com o formato antigo de `dados/estaduais/ES/`.

Arquivos: `deputados.json`, `verbas_<ano>.json` (cota parlamentar) e `diarias_<ano>.json`. `parcial_<ano>.json` era só o andamento de uma leitura
interrompida e hoje fica em `estado["parcial"]`: não migra.

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição, `detalhes.titular`).
- `despesa` `tipo` "cota" <- `itens` de `verbas_<ano>.json`; `tipo` "diaria" <- `itens` de `diarias_<ano>.json` (o arquivo é o ano da leitura, não o da data).
- `coleta_arquivo` <- o topo de cada arquivo (`coletadoEm`, `completaEm`, `tamanho`, `recursoModificadoEm`), um por arquivo e ano.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.es import comum
from coleta.estaduais.es.comum import CHAVE, UF, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/ES/deputados.json", "estaduais/ES/verbas_[0-9]*.json", "estaduais/ES/diarias_[0-9]*.json"]
TIPO = {"verbas": "cota", "diarias": "diaria"}


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for n, d in enumerate((ler(pasta / "deputados.json", {}) or {}).get("deputados") or []):
        yield comum.parlamentar(d, n)
    for nome, tipo in TIPO.items():
        for arquivo in sorted(a for a in pasta.glob(f"{nome}_*.json") if _ano(a) is not None):
            ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
            yield from comum.registros(conteudo.get("itens") or [], tipo, ano)
            yield comum.coleta_arquivo(nome, ano, conteudo)


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos da ALES em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF

    parlamentares = sorted(armazem.ler(CHAVE, "parlamentar"), key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))
    if parlamentares:
        comum.escrever(pasta / "deputados.json", {
            "fonte": comum.FICHA_TSE, "host": None, "legislatura": parlamentares[0].get("legislatura") or comum.LEGISLATURA,
            "deputados": [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
                           "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}
                          for r in parlamentares]})

    for r in sorted(armazem.ler(CHAVE, "coleta_arquivo"), key=lambda r: (r["arquivo"], r["ano"])):
        ano, tipo = r["ano"], TIPO[r["arquivo"]]
        itens = sorted((d for d in armazem.ler(CHAVE, "despesa", ano) if d["tipo"] == tipo), key=comum.ordem_antiga)
        comum.escrever(pasta / f"{r['arquivo']}_{ano}.json", {**comum.topo(r), "itens": [comum.item_antigo(d) for d in itens]})
