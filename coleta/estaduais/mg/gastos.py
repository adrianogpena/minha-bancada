"""Assembleia de Minas Gerais (ALMG), parte de gastos: verba indenizatória.

Fonte: `prestacao_contas/verbas_indenizatorias/deputados/{id}/datas` (meses fechados) e `.../{id}/{ano}/{mes}` (por tipo de despesa, com cada nota
em `listaDetalheVerba`). O CSV `verbas-indenizatorias` dos arquivos abertos vem sem valores nem emitentes (só código, tipo e mês), por isso não é usado.

Etapa `verba`: lê os meses fechados que ainda não têm nota gravada e os `MESES_RECENTES` últimos (que a fonte ainda corrige); o resto vem do que já
está no armazém. Cada mês lido troca as notas daquele deputado e mês. O que foi lido fica gravado mesmo se o prazo do job acabar no meio.
"""

import re

from coleta.base import PrazoEsgotado, meses_recentes
from coleta.estaduais.mg import comum
from coleta.estaduais.mg.comum import VERBA_PAGINA
from nucleo import normalizar

PRIMEIRO_ANO_VERBA = 2025
MESES_RECENTES = 2


def itens_verba(registros: list[dict], id_deputado: str, mes: int) -> list[dict]:
    itens = []
    for r in registros:
        categoria = r.get("descTipoDespesa") or f"Tipo {r.get('codTipoDespesa')}"
        notas = r.get("listaDetalheVerba") or []
        itens.extend({"idDeputado": id_deputado, "mes": mes, "categoria": n.get("descTipoDespesa") or categoria,
                      **comum.fornecedor(n.get("nomeEmitente"), n.get("cpfCnpj")),
                      "valor": normalizar.valor_br(n.get("valorReembolsado")), "data": normalizar.data_iso(n.get("dataEmissao")),
                      "documento": n.get("descDocumento") or None, "fonte": VERBA_PAGINA} for n in notas)
        if not notas:
            itens.append({"idDeputado": id_deputado, "mes": mes, "categoria": categoria, "fornecedor": None, "cnpj": None,
                          "valor": normalizar.valor_br(r.get("valor")), "data": None, "documento": None, "fonte": VERBA_PAGINA})
    return itens


def meses_fechados(resp: dict) -> list[tuple[int, int]]:
    achados = []
    for f in resp.get("listaFechamentoVerba") or []:
        m = re.match(r"(\d{4})-(\d{2})", f.get("dataReferencia") or "")
        if m:
            achados.append((int(m.group(1)), int(m.group(2))))
    return sorted(achados)


class Gastos:
    """Etapas de gastos do `Coletor`; precisa de `self.pegar`, `self.deputados_gravados`, `self.substituir`, `self.gravar` e `self.armazem`."""

    def etapas_gastos(self):
        return [("verba", self.verba)]

    def verba(self) -> None:
        deputados = self.deputados_gravados()
        if not deputados:
            return
        anos = range(PRIMEIRO_ANO_VERBA, self.hoje.year + 1)
        # {ano: {(idDeputado, mes): [itens]}}
        por_mes: dict[int, dict[tuple, list]] = {ano: {} for ano in anos}
        for ano in anos:
            for item in comum.verbas_do_ano(self.armazem, ano):
                por_mes[ano].setdefault((item["idDeputado"], item["mes"]), []).append(item)
        recentes = meses_recentes(self.hoje, MESES_RECENTES)
        try:
            for d in deputados:
                self._verba_do_deputado(d, por_mes, recentes)
        finally:
            self._gravar_verbas(por_mes)

    def _verba_do_deputado(self, d: dict, por_mes: dict, recentes: set) -> None:
        try:
            meses = meses_fechados(self.pegar(f"prestacao_contas/verbas_indenizatorias/deputados/{d['id']}/datas", atual="true"))
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            self.avisar(f"MG: verba de {d['nome']}: {type(e).__name__}: {str(e)[:120]}")
            return
        for ano, mes in meses:
            if ano < PRIMEIRO_ANO_VERBA or ano not in por_mes or ((d["id"], mes) in por_mes[ano] and (ano, mes) not in recentes):
                continue
            try:
                resp = self.pegar(f"prestacao_contas/verbas_indenizatorias/deputados/{d['id']}/{ano}/{mes}")
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"MG: verba de {d['nome']} {mes}/{ano}: {type(e).__name__}: {str(e)[:120]}")
                continue
            itens = itens_verba(resp.get("list") or [], d["id"], mes)
            if itens:
                por_mes[ano][(d["id"], mes)] = itens
            else:
                por_mes[ano].pop((d["id"], mes), None)

    def _gravar_verbas(self, por_mes: dict) -> None:
        for ano, meses in por_mes.items():
            itens = [i for lista in meses.values() for i in lista]
            itens.sort(key=lambda i: (i["mes"], i["idDeputado"], i["data"] or "", i["categoria"]))
            self.substituir("despesa", ano, comum.despesas(itens, ano))
            self.gravar([comum.coleta_arquivo("verbas", ano, self.hoje.isoformat())])
