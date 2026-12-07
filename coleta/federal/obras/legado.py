"""Ponte com dados/obras/<UF>.json: {coletadoEm, fonte, totais:{situação: n}, itens:[{id, nome, situacao, inicioPrevisto?, fimPrevisto?, inicioEfetivo?,
orgao?, cnpjOrgao?, executores:[{nome, cnpj?}], valorPrevisto?}]}."""

import json
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

from coleta.federal.obras import FONTE_ID, URL, e_totais, registro_totais
from nucleo.armazem import Armazem
from nucleo.esquemas import Obra

ARQUIVOS = ["obras/*.json"]
PASTA = "obras"


def migrar(dados: Path) -> Iterator[Obra]:
    for arq in sorted((Path(dados) / "obras").glob("*.json")):
        corpo = json.loads(arq.read_text(encoding="utf-8"))
        uf = arq.stem
        yield registro_totais(uf, corpo.get("totais", {}), corpo.get("coletadoEm"))
        for i in corpo.get("itens", []):
            detalhes = {"uf": uf, "situacao": i.get("situacao"), "fimPrevisto": i.get("fimPrevisto"), "inicioEfetivo": i.get("inicioEfetivo"),
                        "cnpjOrgao": i.get("cnpjOrgao"), "executores": i.get("executores")}
            yield Obra(fonte_id=FONTE_ID, id_fonte=i["id"], url=f"{URL}?uf_principal={uf}&situacao={i.get('situacao')}", nome=i.get("nome"),
                       orgao=i.get("orgao"), data=i.get("inicioPrevisto"), valor=i.get("valorPrevisto"),
                       detalhes={k: v for k, v in detalhes.items() if v not in (None, "", [])})


def exportar(base: Path, destino: Path) -> None:
    armazem = Armazem(Path(base))
    por_uf: dict[str, list[Obra]] = defaultdict(list)
    for r in armazem.ler_modelos(PASTA, Obra):
        por_uf[r.detalhes["uf"]].append(r)
    for uf, registros in por_uf.items():
        totais = next((r for r in registros if e_totais(r)), None)
        if totais is None:
            continue
        itens = []
        for r in registros:
            if e_totais(r):
                continue
            d = r.detalhes
            item = {"id": r.id_fonte, "nome": r.nome, "situacao": d.get("situacao"), "inicioPrevisto": r.data, "fimPrevisto": d.get("fimPrevisto"),
                    "inicioEfetivo": d.get("inicioEfetivo"), "orgao": r.orgao, "cnpjOrgao": d.get("cnpjOrgao"), "valorPrevisto": r.valor}
            itens.append({**{k: v for k, v in item.items() if v not in (None, "")}, "executores": d.get("executores", [])})
        itens.sort(key=lambda i: i["id"])
        saida = Path(destino) / "obras" / f"{uf}.json"
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text(json.dumps({"coletadoEm": totais.detalhes.get("coletadoEm"), "fonte": URL, "totais": totais.detalhes.get("totais", {}), "itens": itens},
                                    ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
