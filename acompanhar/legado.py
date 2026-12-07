"""Ponte com o formato antigo do histórico diário (`dados/historico/`), para a conversão e para o site que ainda lê esse formato.

Arquivos: `historico/AAAA-MM-DD.json` (um por dia: eventos, locais, contagem, cobertura e instantes das coletas) e `historico/indice.json`
(o resumo de cada dia, do mais novo ao mais antigo; a página Histórico e `eventos.js`/`historico.js` leem os dois).

Mapa (registro novo <- arquivo antigo):
- `evento` <- cada item de `eventos` do dia: `categoria` = `tipo`, `dataDoAto` = `data_do_ato`, `dataDoAtoAproximada` = `aproximada`, `fontes`
  em `fontes` (o primeiro link em `url`), o primeiro `politicos[].codigo` em `pessoa`, a posição no dia em `ordem`; chave desconhecida em `detalhes`.
- `dia_eventos` <- o resto do dia: `coletaEm`, `coletaAnterior`, `antes`, `depois`, `locais`, `cobertura`. A `contagem` e o `indice.json`
  não se guardam: saem dos eventos.
`exportar` refaz `destino/historico/` a partir de `base/eventos/` e o resultado é o mesmo que `migrar` leu.
"""

import json
from collections.abc import Iterator
from pathlib import Path

from acompanhar import eventos as ev

ARQUIVOS = ["historico/**"]


def _dias_antigos(dados: Path) -> Iterator[dict]:
    for arq in sorted((Path(dados) / "historico").glob("????-??-??.json")):
        yield json.loads(arq.read_text(encoding="utf-8"))


def migrar(dados: Path) -> Iterator:
    """Cada dia de `dados/historico/` vira seus `Evento` e um `DiaEventos`."""
    for d in _dias_antigos(dados):
        eventos, dia = ev.registros_do_dia(d)
        yield from eventos
        yield dia


def importar(dados: Path, base: Path) -> int:
    """Converte `dados/historico/` em `base/eventos/` (o formato de `ev.gravar_eventos`). Devolve quantos eventos entraram."""
    total = 0
    for d in _dias_antigos(dados):
        total += ev.gravar_dia(base, d)
    return total


def exportar(base: Path, destino: Path) -> None:
    """Refaz `destino/historico/` (um arquivo por dia e o `indice.json`) a partir de `base/eventos/`."""
    por_dia: dict[str, list] = {}
    for e in ev.ler_eventos(base):
        por_dia.setdefault(e.data, []).append(e)
    dias = {d.data: d for d in ev.ler_dias(base)}
    pasta = Path(destino) / "historico"
    indice = []
    for data in sorted(set(por_dia) | set(dias)):
        d = ev.dia_dos_registros(por_dia.get(data, []), dias.get(data), data)
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / f"{data}.json").write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        indice.append(ev.resumo_indice(d))
    if indice:
        (pasta / "indice.json").write_text(json.dumps(sorted(indice, key=lambda x: x["data"], reverse=True), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
