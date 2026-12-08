"""Ponte com o formato antigo de `dados/estaduais/MS/` para os gastos da ALEMS.

Arquivos: `verbas_<ano>.json` (CEAP), `remuneracao_<ano>.json`, `orgao_<ano>.json` e `regras_ressarcimento.json`.

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `despesa` `tipo` "verba" <- `itens` de `verbas_<ano>.json` e `tipo` "remuneracao" <- `itens` de `remuneracao_<ano>.json` (`detalhes.ordem` guarda a posição).
- `contrato` <- `itens` de `orgao_<ano>.json` (o `id` `ctr_` se refaz com `FONTE_ID`, o tipo antigo e o `idFonte`; `nomeChave` sai do fornecedor).
- `regra_ressarcimento` <- `regras_ressarcimento.json`.
- `coleta_arquivo` <- o cabeçalho de cada arquivo com ano (`coletadoEm` e, em `detalhes`, `fonte`, `completaEm`, `pdfs`, `vistos`).
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.ms import comum
from coleta.estaduais.ms.comum import CHAVE, UF, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/MS/verbas_[0-9]*.json", "estaduais/MS/remuneracao_[0-9]*.json", "estaduais/MS/orgao_[0-9]*.json", "estaduais/MS/regras_ressarcimento.json"]
PREFIXOS = {"verbas": "verbas", "remuneracao": "remuneracao", "orgao": "orgao"}


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for arquivo, prefixo in PREFIXOS.items():
        for caminho in sorted(a for a in pasta.glob(f"{prefixo}_*.json") if _ano(a) is not None):
            yield from comum.registros(arquivo, _ano(caminho), ler(caminho, {}) or {})
    regra = ler(pasta / "regras_ressarcimento.json", None)
    if regra is not None:
        yield comum.regra(regra)


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de gastos da ALEMS em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF
    lidos = {(r["arquivo"], r["ano"]) for r in armazem.ler(CHAVE, "coleta_arquivo")}
    for arquivo, prefixo in PREFIXOS.items():
        for ano in sorted(a for n, a in lidos if n == arquivo):
            comum.escrever(pasta / f"{prefixo}_{ano}.json", comum.conteudo(armazem, arquivo, ano))
    regras = list(armazem.ler(CHAVE, "regra_ressarcimento"))
    if regras:
        comum.escrever(pasta / "regras_ressarcimento.json", comum.item_regra(regras[0]))
