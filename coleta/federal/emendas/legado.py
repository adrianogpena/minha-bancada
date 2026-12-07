"""Ponte com dados/emendas/<ano>.json: {coletadoEm, fonte, itens:[{codigo, ano, tipo, numero, autor, local, municipio, uf, funcao, subfuncao,
empenhado, liquidado, pago}]}."""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.federal.emendas import FONTE_ID
from nucleo.armazem import Armazem
from nucleo.esquemas import Emenda

ARQUIVOS = ["emendas/*.json"]
PASTA = "emendas"
DETALHES = ("codigo", "tipo", "municipio", "uf", "subfuncao", "liquidado")


def migrar(dados: Path) -> Iterator[Emenda]:
    for arq in sorted((Path(dados) / "emendas").glob("*.json")):
        corpo = json.loads(arq.read_text(encoding="utf-8"))
        ano_arquivo = int(arq.stem)
        for i in corpo.get("itens", []):
            detalhes = {k: i[k] for k in DETALHES if i.get(k) not in (None, "")}
            detalhes["coletadoEm"] = corpo.get("coletadoEm")
            yield Emenda(
                fonte_id=FONTE_ID, id_fonte="|".join((i["codigo"], i.get("local", ""), i.get("funcao", ""), i.get("subfuncao", ""))),
                url=corpo.get("fonte"), autor=i.get("autor"), ano=i.get("ano") or ano_arquivo, numero=i.get("numero"),
                valor_empenhado=i.get("empenhado"), valor_pago=i.get("pago"), funcao=i.get("funcao"), localidade=i.get("local"),
                detalhes={k: v for k, v in detalhes.items() if v is not None})


def exportar(base: Path, destino: Path) -> None:
    armazem = Armazem(Path(base))
    for ano in armazem.anos(PASTA, "emenda"):
        registros = list(armazem.ler_modelos(PASTA, Emenda, ano))
        itens = []
        for r in registros:
            d = r.detalhes
            item = {"codigo": d.get("codigo"), "ano": r.ano, "tipo": d.get("tipo"), "numero": r.numero, "autor": r.autor, "local": r.localidade,
                    "municipio": d.get("municipio"), "uf": d.get("uf"), "funcao": r.funcao, "subfuncao": d.get("subfuncao"),
                    "empenhado": r.valor_empenhado, "liquidado": d.get("liquidado"), "pago": r.valor_pago}
            itens.append({k: v for k, v in item.items() if v not in (None, "")})
        itens.sort(key=lambda c: (c["codigo"], c.get("local", ""), c.get("funcao", ""), c.get("subfuncao", "")))
        saida = Path(destino) / "emendas" / f"{ano}.json"
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text(json.dumps({"coletadoEm": max(r.detalhes.get("coletadoEm", "") for r in registros), "fonte": registros[0].url, "itens": itens},
                                    ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
