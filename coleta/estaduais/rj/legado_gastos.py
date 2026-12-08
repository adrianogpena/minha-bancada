"""Ponte com o formato antigo de `dados/estaduais/RJ/` para os gastos da ALERJ.

Arquivos: `emendas_<ano>.json` e `orgao_<ano>.json`.

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `gastos.py`):
- `emenda` <- `itens` de `emendas_<ano>.json` (`id_fonte` = `<id do deputado>|<número>`, `detalhes`: `objeto`, `orgao`, `beneficiario`, `valor`, `ordem` = posição no arquivo).
- `contrato` <- `itens` de `orgao_<ano>.json` (`id_fonte` = `idFonte`; o id `ctr_` se refaz com `comum.FONTE_ID`, o tipo antigo e o `idFonte`; `ata_registro` vira
  `ata`; `nomeChave` sai do fornecedor; `detalhes`: `modalidade`, `situacao`, `arquivos`).
- `coleta_arquivo` <- o `coletadoEm` de cada arquivo (`emendas`, `orgao`) e, em `orgao_lido`, o `relatorioLido` de `orgao_<ano>.json`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.rj import comum
from coleta.estaduais.rj.comum import CHAVE, CONTRATOS_URL, EMENDAS_URL, F_CONTRATOS, F_TRANSPARENCIA, ler, escrever
from coleta.estaduais.rj.gastos import contrato, emendas, item_contrato, item_emenda
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/RJ/emendas_[0-9]*.json", "estaduais/RJ/orgao_[0-9]*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _arquivos(pasta: Path, padrao: str) -> list[Path]:
    return sorted(a for a in pasta.glob(padrao) if _ano(a) is not None)


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / "RJ"
    for arquivo in _arquivos(pasta, "emendas_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        itens = [i for i in conteudo.get("itens") or [] if isinstance(i, dict)]
        yield from emendas(itens)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_TRANSPARENCIA, "emendas", ano, conteudo["coletadoEm"])
    for arquivo in _arquivos(pasta, "orgao_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield contrato(item, ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_CONTRATOS, "orgao", ano, conteudo["coletadoEm"])
            if conteudo.get("relatorioLido"):
                yield comum.coleta_arquivo(F_CONTRATOS, "orgao_lido", ano, conteudo["coletadoEm"])


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de gastos da ALERJ em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / "RJ"
    coletas = {(r["arquivo"], r.get("ano")): r["coletado_em"] for r in armazem.ler(CHAVE, "coleta_arquivo")}

    anos = {a for (n, a) in coletas if n == "emendas"} | set(armazem.anos(CHAVE, "emenda"))
    for ano in sorted(a for a in anos if a is not None):
        registros = sorted(armazem.ler(CHAVE, "emenda", ano), key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))
        escrever(pasta / f"emendas_{ano}.json", {"coletadoEm": coletas.get(("emendas", ano)), "fonte": EMENDAS_URL, "itens": [item_emenda(r) for r in registros]})

    anos = {a for (n, a) in coletas if n == "orgao"} | set(armazem.anos(CHAVE, "contrato"))
    for ano in sorted(a for a in anos if a is not None):
        registros = sorted(armazem.ler(CHAVE, "contrato", ano), key=lambda r: r["id_fonte"])
        conteudo = {"coletadoEm": coletas.get(("orgao", ano)), "fonte": CONTRATOS_URL, "itens": dict(item_contrato(r) for r in registros)}
        if ("orgao_lido", ano) in coletas:
            conteudo["relatorioLido"] = True
        escrever(pasta / f"orgao_{ano}.json", conteudo)
