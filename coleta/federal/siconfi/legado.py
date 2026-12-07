"""Ponte com dados/siconfi/<UF>.json: {coletadoEm, uf, anos:{"2025": {poderes:[{poder, instituicao, periodicidade, periodo, despesaBruta, despesaLiquida,
rcl, rclAjustada, dtp, pctDtp, limiteMaximo, pctLimiteMaximo, limitePrudencial, limiteAlerta, fonte}], legislativa?:{fonte, legislativa|acaoLegislativa|
controleExterno: {empenhada, liquidada, paga}}}}}."""

import json
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

from coleta.federal.siconfi import DETALHES_RGF, FONTE_ID, FONTE_ID_DCA, FUNCOES, PODERES, registro_legislativa, registro_poder
from nucleo.armazem import Armazem
from nucleo.esquemas import Despesa

ARQUIVOS = ["siconfi/*.json"]
PASTA = "siconfi"


def migrar(dados: Path) -> Iterator[Despesa]:
    for arq in sorted((Path(dados) / "siconfi").glob("*.json")):
        corpo = json.loads(arq.read_text(encoding="utf-8"))
        uf, coletado_em = corpo["uf"], corpo.get("coletadoEm")
        for ano, item in (corpo.get("anos") or {}).items():
            for lin in item.get("poderes", []):
                yield registro_poder(uf, int(ano), lin, coletado_em)
            if item.get("legislativa"):
                yield registro_legislativa(uf, int(ano), item["legislativa"], coletado_em)


def exportar(base: Path, destino: Path) -> None:
    armazem = Armazem(Path(base))
    por_uf: dict[str, list[Despesa]] = defaultdict(list)
    for r in armazem.ler_modelos(PASTA, Despesa):
        por_uf[r.detalhes["uf"]].append(r)
    for uf, registros in por_uf.items():
        anos: dict[str, dict] = {}
        for r in sorted(registros, key=lambda r: (r.ano, PODERES.index(r.detalhes["poder"]) if r.fonte_id == FONTE_ID else 9, r.casa)):
            d = r.detalhes
            ano = anos.setdefault(str(r.ano), {"poderes": []})
            if r.fonte_id == FONTE_ID:
                lin = {"poder": d["poder"], "instituicao": r.casa, "periodicidade": d.get("periodicidade"), "periodo": d.get("periodo"),
                       **{k: d[k] for k in DETALHES_RGF if k in d}, "dtp": r.valor, "fonte": r.url}
                ano["poderes"].append({k: v for k, v in lin.items() if v is not None})
            elif r.fonte_id == FONTE_ID_DCA:
                ano["legislativa"] = {"fonte": r.url, **{k: d[k] for k in FUNCOES.values() if k in d}}
        saida = Path(destino) / "siconfi" / f"{uf}.json"
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text(json.dumps({"coletadoEm": max(r.detalhes.get("coletadoEm", "") for r in registros), "uf": uf, "anos": dict(sorted(anos.items()))},
                                    ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
