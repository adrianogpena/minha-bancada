"""Ponte com o formato antigo de `dados/estaduais/RR/` para a parte legislativa.

Arquivo: `deputados.json` ({fonte, host, legislatura, deputados: [...]}).

Mapa: `parlamentar` <- cada item de `deputados`: `id` (= `id_fonte`), `nome`, `nomeCivil` (= `nome_civil`), `partido`, `foto`, `email`,
`fonte` (= `url`); `detalhes.titular` e `detalhes.ordem` (posição na lista). `fonte`, `host` e `legislatura` do arquivo são constantes do
coletor (`comum.LISTA_DEPUTADOS`, `None`, `legislativo.LEGISLATURA`).

`ligacoes.json` (nomes -> deputado) é gravado pela base (`Coletor.ligar`) e quem o exporta é a parte de gastos, que é quem liga nomes.
"""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.rr import comum, legislativo

ARQUIVOS = ["estaduais/RR/deputados.json"]
CAMINHO = Path("estaduais") / comum.UF / "deputados.json"


def migrar(dados: Path) -> Iterator:
    arq = Path(dados) / CAMINHO
    if not arq.exists():
        return
    for ordem, d in enumerate(json.loads(arq.read_text(encoding="utf-8")).get("deputados") or []):
        yield legislativo.parlamentar({"slug": d["id"], "url": d.get("fonte"), "foto": d.get("foto")},
                                      {"nome": d["nome"], "nomeCivil": d.get("nomeCivil"), "partido": d.get("partido"), "email": d.get("email")}, ordem)


def exportar(base: Path, destino: Path) -> None:
    from nucleo.armazem import Armazem

    registros = sorted(Armazem(Path(base)).ler(comum.CHAVE, "parlamentar"), key=lambda r: (r.get("detalhes") or {}).get("ordem", 0))
    if not registros:
        return
    deputados = [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
                  "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")} for r in registros]
    saida = Path(destino) / CAMINHO
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(json.dumps({"fonte": comum.LISTA_DEPUTADOS, "host": None, "legislatura": legislativo.LEGISLATURA, "deputados": deputados},
                                ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
