"""Ponte com dados/viagens_ministros/<ano>.json: {coletadoEm, fonte, arquivo, itens:[{id, nome, orgao, orgaoNome, inicio, fim, destinos, motivo,
situacao, urgente?, diarias, passagens, outros, devolucao}]}."""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.federal.viagens_ministros import FONTE_ID, URL
from nucleo.armazem import Armazem
from nucleo.esquemas import Viagem

ARQUIVOS = ["viagens_ministros/*.json"]
PASTA = "viagens-ministros"
DETALHES = ("orgao", "fim", "motivo", "situacao", "urgente", "diarias", "passagens", "outros", "devolucao")


def migrar(dados: Path) -> Iterator[Viagem]:
    for arq in sorted((Path(dados) / "viagens_ministros").glob("*.json")):
        corpo = json.loads(arq.read_text(encoding="utf-8"))
        ano = int(arq.stem)
        for i in corpo.get("itens", []):
            detalhes = {k: i[k] for k in DETALHES if i.get(k) not in (None, "")}
            detalhes.update({"arquivo": corpo.get("arquivo"), "coletadoEm": corpo.get("coletadoEm")})
            yield Viagem(fonte_id=FONTE_ID, id_fonte=i["id"], url=corpo.get("fonte") or f"{URL}/{ano}", nome=i.get("nome"), orgao=i.get("orgaoNome"),
                         data=i.get("inicio"), destino=i.get("destinos"), ano=ano, detalhes={k: v for k, v in detalhes.items() if v not in (None, "")})


def exportar(base: Path, destino: Path) -> None:
    armazem = Armazem(Path(base))
    for ano in armazem.anos(PASTA, "viagem"):
        registros = list(armazem.ler_modelos(PASTA, Viagem, ano))
        itens = []
        for r in registros:
            d = r.detalhes
            item = {"id": r.id_fonte, "nome": r.nome, "orgao": d.get("orgao"), "orgaoNome": r.orgao, "inicio": r.data, "fim": d.get("fim"),
                    "destinos": r.destino, "motivo": d.get("motivo"), "situacao": d.get("situacao"), "urgente": d.get("urgente"),
                    "diarias": d.get("diarias"), "passagens": d.get("passagens"), "outros": d.get("outros"), "devolucao": d.get("devolucao")}
            itens.append({k: v for k, v in item.items() if v not in (None, "")})
        itens.sort(key=lambda c: (c.get("inicio", ""), c["id"]))
        saida = Path(destino) / "viagens_ministros" / f"{ano}.json"
        saida.parent.mkdir(parents=True, exist_ok=True)
        corpo = {"coletadoEm": max(r.detalhes.get("coletadoEm", "") for r in registros), "fonte": registros[0].url,
                 "arquivo": registros[0].detalhes.get("arquivo"), "itens": itens}
        saida.write_text(json.dumps(corpo, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
