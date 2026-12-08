"""Ponte com dados/agendas_ministros/<ano>.json: {coletadoEm, modificadoEm, fonte, itens:{ID do registro: {nome, cargo, orgao, tipo, data, horaInicio?,
assunto?, local?, forma?}}}. Ano sem nenhum compromisso não volta (não há registro que o guarde)."""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.executivo.agendas import CHAVE, FONTE_ID, URL
from nucleo.armazem import Armazem
from nucleo.esquemas import Agenda

ARQUIVOS = ["agendas_ministros/*.json"]
PASTA = CHAVE
DETALHES = ("tipo", "horaInicio", "local", "forma")


def migrar(dados: Path) -> Iterator[Agenda]:
    for arq in sorted((Path(dados) / "agendas_ministros").glob("*.json")):
        corpo = json.loads(arq.read_text(encoding="utf-8"))
        for ident, i in (corpo.get("itens") or {}).items():
            detalhes = {k: i[k] for k in DETALHES if i.get(k)}
            detalhes.update({k: corpo[k] for k in ("modificadoEm", "coletadoEm") if corpo.get(k)})
            yield Agenda(fonte_id=FONTE_ID, id_fonte=ident, url=corpo.get("fonte") or URL, nome=i.get("nome"), cargo=i.get("cargo"), orgao=i.get("orgao"),
                         data=i.get("data"), descricao=i.get("assunto"), detalhes=detalhes)


def exportar(base: Path, destino: Path) -> None:
    armazem = Armazem(Path(base))
    for ano in armazem.anos(PASTA, "agenda"):
        registros = sorted(armazem.ler_modelos(PASTA, Agenda, ano), key=lambda r: r.id_fonte)
        itens = {}
        for r in registros:
            item = {"nome": r.nome, "cargo": r.cargo, "orgao": r.orgao, "tipo": r.detalhes.get("tipo"), "data": r.data,
                    "horaInicio": r.detalhes.get("horaInicio"), "assunto": r.descricao, "local": r.detalhes.get("local"), "forma": r.detalhes.get("forma")}
            itens[r.id_fonte] = {k: v for k, v in item.items() if v}
        saida = Path(destino) / "agendas_ministros" / f"{ano}.json"
        saida.parent.mkdir(parents=True, exist_ok=True)
        corpo = {"coletadoEm": max(r.detalhes.get("coletadoEm", "") for r in registros) or None, "fonte": registros[0].url,
                 "modificadoEm": max(r.detalhes.get("modificadoEm", "") for r in registros) or None, "itens": itens}
        saida.write_text(json.dumps({k: v for k, v in corpo.items() if v is not None}, ensure_ascii=False, separators=(",", ":"), sort_keys=True),
                         encoding="utf-8")
