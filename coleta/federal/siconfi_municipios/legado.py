"""Ponte com dados/siconfi_municipios/<UF>.json: {coletadoEm, uf, ano, municipios:{<IBGE 7 dígitos>: {empenhada, liquidada, paga, populacao, fonte} |
{semDca: "AAAA-MM-DD"}}}. Na saída vale só o último ano de cada UF (o arquivo antigo também guardava um ano só)."""

import json
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

from coleta.federal.siconfi_municipios import registro
from nucleo.armazem import Armazem
from nucleo.esquemas import Despesa

ARQUIVOS = ["siconfi_municipios/*.json"]
PASTA = "siconfi-municipios"


def migrar(dados: Path) -> Iterator[Despesa]:
    for arq in sorted((Path(dados) / "siconfi_municipios").glob("*.json")):
        corpo = json.loads(arq.read_text(encoding="utf-8"))
        if not corpo.get("ano"):
            continue
        for ibge, item in (corpo.get("municipios") or {}).items():
            yield registro(ibge, int(corpo["ano"]), corpo["uf"], item, corpo.get("coletadoEm"))


def exportar(base: Path, destino: Path) -> None:
    armazem = Armazem(Path(base))
    por_uf: dict[str, list[Despesa]] = defaultdict(list)
    for r in armazem.ler_modelos(PASTA, Despesa):
        por_uf[r.detalhes["uf"]].append(r)
    for uf, registros in por_uf.items():
        ano = max(r.ano for r in registros)
        do_ano = [r for r in registros if r.ano == ano]
        municipios = {}
        for r in sorted(do_ano, key=lambda r: r.id_fonte):
            d = r.detalhes
            if "semDca" in d:
                municipios[r.id_fonte] = {"semDca": d["semDca"]}
                continue
            item = {"empenhada": d.get("empenhada"), "liquidada": r.valor, "paga": d.get("paga"), "populacao": d.get("populacao"), "fonte": r.url}
            municipios[r.id_fonte] = {k: v for k, v in item.items() if v is not None}
        saida = Path(destino) / "siconfi_municipios" / f"{uf}.json"
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text(json.dumps({"coletadoEm": max(r.detalhes.get("coletadoEm", "") for r in do_ano), "uf": uf, "ano": ano, "municipios": municipios},
                                    ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
