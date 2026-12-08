"""Ponte com o formato antigo de `dados/estaduais/MG/` para a ALMG.

Arquivos: `deputados.json`, `materias_<ano>.json` e `verbas_<ano>.json`.

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `comum.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição, `detalhes.titular`).
- `proposicao` <- `materias_<ano>.json` (`materias`; o `ano` do registro é o do arquivo, o do número da matéria fica em `detalhes.ano`; os ids de
  `idsAutores` e `idsDeputados`, iguais, viram `autores`), `tramitacao` <- `movimentos`.
- `despesa` `tipo` "verba" <- `itens` de `verbas_<ano>.json` (o `documento` da nota vai para `detalhes.documento`; `cnpj` vira `documento`).
- `coleta_arquivo` <- o topo de cada `materias_<ano>.json` (`coletadoEm`, `completaEm`) e `verbas_<ano>.json` (`coletadoEm`), um por arquivo e ano.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.mg import comum
from coleta.estaduais.mg.comum import CHAVE, EM_EXERCICIO_URL, LEGISLATURA, PROPOSICOES_PAGINA, UF, VERBA_PAGINA, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/MG/deputados.json", "estaduais/MG/materias_[0-9]*.json", "estaduais/MG/verbas_[0-9]*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    deputados = (ler(pasta / "deputados.json", {}) or {}).get("deputados") or []
    for i, d in enumerate(deputados):
        yield comum.parlamentar(d, i)
    nomes = {str(d["id"]): d["nome"] for d in deputados}

    for arquivo in sorted(a for a in pasta.glob("materias_*.json") if _ano(a) is not None):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        proposicoes, andamentos = comum.registros_do_ano(conteudo.get("materias") or {}, nomes, ano)
        yield from proposicoes
        yield from andamentos
        yield comum.coleta_arquivo("materias", ano, conteudo.get("coletadoEm"), conteudo.get("completaEm"))

    for arquivo in sorted(a for a in pasta.glob("verbas_*.json") if _ano(a) is not None):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        yield from comum.despesas(conteudo.get("itens") or [], ano)
        yield comum.coleta_arquivo("verbas", ano, conteudo.get("coletadoEm"))


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos da ALMG em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF

    parlamentares = comum.deputados(armazem)
    if parlamentares:
        legislatura = next(iter(armazem.ler(CHAVE, "parlamentar"))).get("legislatura") or LEGISLATURA
        comum.escrever(pasta / "deputados.json", {"fonte": EM_EXERCICIO_URL, "host": None, "legislatura": legislatura, "deputados": parlamentares})

    for r in sorted(armazem.ler(CHAVE, "coleta_arquivo"), key=lambda r: (r["arquivo"], r["ano"])):
        ano = r["ano"]
        if r["arquivo"] == "materias":
            topo = {"coletadoEm": r.get("coletado_em"), **({"completaEm": r["completa_em"]} if r.get("completa_em") else {}), "fonte": PROPOSICOES_PAGINA}
            comum.escrever(pasta / f"materias_{ano}.json", {**topo, "materias": comum.materias_do_ano(armazem, ano)})
        else:
            comum.escrever(pasta / f"verbas_{ano}.json", {"coletadoEm": r.get("coletado_em"), "fonte": VERBA_PAGINA, "itens": comum.verbas_do_ano(armazem, ano)})
