"""Ponte com dados/orcamento_ministerios/<ano>.json:
{coletadoEm, fonte, itens:{codigoOrgaoSuperior: {nome, orgaos:[{codigo, nome, empenhado, liquidado, pago}]}}}."""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.federal.orcamento_ministerios import FONTE, FONTE_ID
from nucleo.armazem import Armazem
from nucleo.esquemas import OrcamentoOrgao

ARQUIVOS = ["orcamento_ministerios/*.json"]
PASTA = "orcamento-ministerios"


def migrar(dados: Path) -> Iterator[OrcamentoOrgao]:
    for arq in sorted((Path(dados) / "orcamento_ministerios").glob("*.json")):
        corpo = json.loads(arq.read_text(encoding="utf-8"))
        ano = int(arq.stem)
        for superior, item in (corpo.get("itens") or {}).items():
            for o in item.get("orgaos", []):
                detalhes = {"superior": superior, "superiorNome": item.get("nome"), "codigo": o.get("codigo"), "empenhado": o.get("empenhado"),
                            "liquidado": o.get("liquidado"), "coletadoEm": corpo.get("coletadoEm")}
                yield OrcamentoOrgao(fonte_id=FONTE_ID, id_fonte=f"{superior}|{o['codigo']}|{ano}", url=f"{FONTE}/{o['codigo']}",
                                     orgao=o.get("nome") or o["codigo"], ano=ano, valor=o.get("pago"),
                                     detalhes={k: v for k, v in detalhes.items() if v not in (None, "")})


def exportar(base: Path, destino: Path) -> None:
    armazem = Armazem(Path(base))
    for ano in armazem.anos(PASTA, "orcamento_orgao"):
        registros = list(armazem.ler_modelos(PASTA, OrcamentoOrgao, ano))
        itens: dict[str, dict] = {}
        for r in registros:
            d = r.detalhes
            grupo = itens.setdefault(d["superior"], {"nome": d.get("superiorNome"), "orgaos": []})
            grupo["orgaos"].append({"codigo": d["codigo"], "nome": r.orgao, "empenhado": d.get("empenhado"), "liquidado": d.get("liquidado"), "pago": r.valor})
        for grupo in itens.values():
            grupo["orgaos"].sort(key=lambda o: (-(o["pago"] or 0), o["codigo"]))
        saida = Path(destino) / "orcamento_ministerios" / f"{ano}.json"
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text(json.dumps({"coletadoEm": max(r.detalhes.get("coletadoEm", "") for r in registros), "fonte": FONTE, "itens": dict(sorted(itens.items()))},
                                    ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
