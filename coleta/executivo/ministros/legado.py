"""Ponte com dados/ministros/: `planalto.json`, `gabinete.json`, `camara_<ano>.json`, `senado_<ano>.json` e `licencas.json`.

- `planalto.json` {coletadoEm, fonte, atualizadoEm, atuais, anteriores} e `gabinete.json` {coletadoEm, fonte, itens} <-> `Ministro` (fontes
  `ministros.planalto_ministros` e `ministros.wikipedia_gabinete_api`), com a posição na lista em `detalhes.ordem`.
- `camara_<ano>.json` e `senado_<ano>.json` {coletadoEm, fonte, itens:{id: item}} <-> `Proposicao` do ano.
- `licencas.json` {coletadoEm, fonte, camara, senado} <-> `Parlamentar`.
Arquivo antigo sem nenhum item não volta (não há registro que o guarde).
"""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.executivo.ministros import (CHAVE, F_GABINETE, F_PLANALTO, FONTE_LICENCAS, GABINETE_URL, PLANALTO, fonte_camara, fonte_senado,
                                        gabinete_de, item_camara, item_senado, licencas_de, planalto_de, registro_camara, registro_senado,
                                        registros_gabinete, registros_licencas, registros_planalto)
from nucleo.armazem import Armazem
from nucleo.esquemas import Ministro, Parlamentar, Proposicao

ARQUIVOS = ["ministros/planalto.json", "ministros/gabinete.json", "ministros/camara_*.json", "ministros/senado_*.json", "ministros/licencas.json"]
PASTA = CHAVE


def _ler(caminho: Path) -> dict:
    return json.loads(caminho.read_text(encoding="utf-8"))


def _escrever(caminho: Path, corpo: dict) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(corpo, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "ministros"
    if (arq := pasta / "planalto.json").exists():
        c = _ler(arq)
        yield from registros_planalto({"atuais": c.get("atuais", []), "anteriores": c.get("anteriores", [])}, c.get("coletadoEm"), c.get("atualizadoEm"))
    if (arq := pasta / "gabinete.json").exists():
        c = _ler(arq)
        yield from registros_gabinete(c.get("itens", []), c.get("coletadoEm"))
    for arq in sorted(pasta.glob("camara_*.json")):
        c, ano = _ler(arq), int(arq.stem.rsplit("_", 1)[1])
        for id_, item in (c.get("itens") or {}).items():
            yield registro_camara(id_, item, ano, c.get("coletadoEm"))
    for arq in sorted(pasta.glob("senado_*.json")):
        c, ano = _ler(arq), int(arq.stem.rsplit("_", 1)[1])
        for id_, item in (c.get("itens") or {}).items():
            yield registro_senado(id_, item, ano, c.get("coletadoEm"))
    if (arq := pasta / "licencas.json").exists():
        c = _ler(arq)
        yield from registros_licencas(c.get("camara", {}), c.get("senado", {}), c.get("coletadoEm"))


def _coletado(registros) -> str | None:
    return max((r.detalhes.get("coletadoEm") or "" for r in registros), default="") or None


def exportar(base: Path, destino: Path) -> None:
    armazem, saida = Armazem(Path(base)), Path(destino) / "ministros"
    ministros = list(armazem.ler_modelos(PASTA, Ministro))
    planalto = [r for r in ministros if r.fonte_id == F_PLANALTO]
    if planalto:
        _escrever(saida / "planalto.json", {"coletadoEm": _coletado(planalto), "fonte": PLANALTO, "atualizadoEm": planalto[0].detalhes.get("atualizadoEm"),
                                            **planalto_de(planalto)})
    gabinete = [r for r in ministros if r.fonte_id == F_GABINETE]
    if gabinete:
        _escrever(saida / "gabinete.json", {"coletadoEm": _coletado(gabinete), "fonte": GABINETE_URL, "itens": gabinete_de(gabinete)})
    for ano in armazem.anos(PASTA, "proposicao"):
        registros = list(armazem.ler_modelos(PASTA, Proposicao, ano))
        camara = sorted((r for r in registros if r.casa == "camara"), key=lambda r: r.id_fonte)
        senado = sorted((r for r in registros if r.casa == "senado"), key=lambda r: r.id_fonte)
        if camara:
            _escrever(saida / f"camara_{ano}.json", {"coletadoEm": _coletado(camara), "fonte": fonte_camara(ano),
                                                      "itens": {r.id_fonte: item_camara(r) for r in camara}})
        if senado:
            _escrever(saida / f"senado_{ano}.json", {"coletadoEm": _coletado(senado), "fonte": fonte_senado(ano),
                                                      "itens": {r.id_fonte: item_senado(r) for r in senado}})
    licencas = list(armazem.ler_modelos(PASTA, Parlamentar))
    if licencas:
        _escrever(saida / "licencas.json", {"coletadoEm": _coletado(licencas), "fonte": FONTE_LICENCAS, **licencas_de(licencas)})
