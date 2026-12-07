"""Relatorias dos tribunais superiores por fontes oficiais que respondem à coleta (o resto bloqueia). Servem para conferir a lista de
ministros da Wikipédia (coletor `tribunais`), achar ministros-substitutos e ex-ministros e contar quanto cada um relata.

O esquema não tem uma entidade de relatoria: tudo é `MinistroTribunal` (pasta `relatorias`), `nome` = relator, distinguido pelo `id_fonte`:
  relatorias.tcu_acordaos  `dia|AAAA-MM-DD|<relator>`  inicio = dia da sessão; detalhes.tipos = {tipo do acórdão: n}
                           `recentes|<relator>`        detalhes.acordaos = [{numero, ano, tipo, colegiado, data, url}] (os 10 mais novos)
                           `meta`                      detalhes.coletadoEm
  relatorias.stj_dados_abertos  `<id do recurso>`      nome = nome do arquivo, orgao = órgão julgador, detalhes.modificado e
                           detalhes.contagem = {relator: {ano: n}}; `meta` com detalhes.coletadoEm.

TCU (API de dados abertos, sem chave): acórdãos por dia de sessão desde 2025; a coleta seguinte relê só os últimos dias (FOLGA_DIAS).
STJ (dados abertos, um JSON por mês e por órgão julgador) desde 2023: só relê recurso novo ou modificado. O prazo do coletor corta a
leitura: o que foi lido fica gravado e o resto (acórdãos do dia parcial, arquivos do STJ) fica para a próxima coleta.
"""

import re
from collections import defaultdict
from datetime import date, timedelta

from coleta.base import Coletor as Base
from coleta.base import PrazoEsgotado
from nucleo.esquemas import MinistroTribunal
from nucleo.normalizar import data_br_iso

TCU_API = "https://dados-abertos.apps.tcu.gov.br/api/acordao/recupera-acordaos"
STJ_CKAN = "https://dadosabertos.web.stj.jus.br/api/3/action/package_show?id="
STJ_ORGAOS = ["corte-especial", "primeira-secao", "segunda-secao", "terceira-secao", "primeira-turma", "segunda-turma", "terceira-turma",
              "quarta-turma", "quinta-turma", "sexta-turma"]
ANO_INICIAL = 2023          # governo atual começa em 1º de janeiro de 2023
ANO_INICIAL_TCU = 2025      # a API pagina por deslocamento e fica lenta nas páginas fundas: só o ano anterior e o corrente
PAGINA_TCU = 1000
FOLGA_DIAS = 7              # a coleta seguinte relê os últimos dias, para pegar acórdão publicado com atraso
RECENTES_POR_RELATOR = 10
FONTE_TCU = "relatorias.tcu_acordaos"
FONTE_STJ = "relatorias.stj_dados_abertos"
STJ_URL = STJ_CKAN + "espelhos-de-acordaos-<órgão julgador>"


def agregar_tcu(itens: list[dict]) -> tuple[dict, dict]:
    """({dia: {relator: {tipo: n}}}, {relator: [acórdãos mais novos]}) dos acórdãos como a API do TCU publicou."""
    dias: dict = {}
    recentes: dict = defaultdict(list)
    for a in itens:
        dia, relator = data_br_iso(a.get("dataSessao")), (a.get("relator") or "").strip()
        if not dia or not relator:
            continue
        tipo = (a.get("tipo") or "").strip()
        por_tipo = dias.setdefault(dia, {}).setdefault(relator, {})
        por_tipo[tipo] = por_tipo.get(tipo, 0) + 1
        recentes[relator].append({"numero": a.get("numeroAcordao"), "ano": a.get("anoAcordao"), "tipo": tipo, "colegiado": a.get("colegiado"),
                                  "data": dia, "url": a.get("urlAcordao")})
    return dias, {r: ordenar(v) for r, v in recentes.items()}


def ordenar(lista: list[dict]) -> list[dict]:
    return sorted(lista, key=lambda x: (x["data"], str(x["numero"])), reverse=True)[:RECENTES_POR_RELATOR]


def contar_stj(itens: list[dict]) -> dict:
    """{relator: {ano: n}} dos espelhos de acórdão de um recurso do STJ (`dataDecisao` AAAAMMDD)."""
    saida: dict = {}
    for a in itens:
        relator, dia = (a.get("ministroRelator") or "").strip(), str(a.get("dataDecisao") or "")
        if relator and re.fullmatch(r"\d{8}", dia):
            por_ano = saida.setdefault(relator, {})
            por_ano[dia[:4]] = por_ano.get(dia[:4], 0) + 1
    return saida


def recursos_stj(pacote: dict) -> list[dict]:
    """Recursos JSON mensais (nome AAAAMMDD.json) do conjunto, a partir de ANO_INICIAL."""
    return [r for r in pacote["result"]["resources"]
            if (r.get("format") or "").upper() == "JSON" and re.fullmatch(r"\d{8}\.json", r.get("name") or "")
            and int(r["name"][:4]) >= ANO_INICIAL]


# ---------------------------------------------------------------------- estruturas antigas <-> registros

def registros_tcu(dias: dict, recentes: dict, coletado_em: str | None, url: str = TCU_API) -> list[MinistroTribunal]:
    saida = [MinistroTribunal(fonte_id=FONTE_TCU, id_fonte="meta", url=url, nome="TCU", orgao="TCU", detalhes={"coletadoEm": coletado_em})] \
        if coletado_em else []
    for dia, por_relator in dias.items():
        for relator, tipos in por_relator.items():
            saida.append(MinistroTribunal(fonte_id=FONTE_TCU, id_fonte=f"dia|{dia}|{relator}", url=url, nome=relator, cargo="relator", orgao="TCU",
                                          inicio=dia, detalhes={"tipos": tipos}))
    for relator, lista in recentes.items():
        saida.append(MinistroTribunal(fonte_id=FONTE_TCU, id_fonte=f"recentes|{relator}", url=url, nome=relator, cargo="relator", orgao="TCU",
                                      detalhes={"acordaos": lista}))
    return saida


def estruturas_tcu(registros: list[MinistroTribunal]) -> tuple[dict, dict, str | None]:
    dias: dict = {}
    recentes: dict = {}
    coletado = None
    for r in registros:
        if r.id_fonte == "meta":
            coletado = r.detalhes.get("coletadoEm")
        elif r.id_fonte.startswith("dia|"):
            dias.setdefault(r.inicio, {})[r.nome] = r.detalhes.get("tipos", {})
        elif r.id_fonte.startswith("recentes|"):
            recentes[r.nome] = r.detalhes.get("acordaos", [])
    return dict(sorted(dias.items())), recentes, coletado


def registros_stj(recursos: dict, coletado_em: str | None) -> list[MinistroTribunal]:
    saida = [MinistroTribunal(fonte_id=FONTE_STJ, id_fonte="meta", url=STJ_CKAN, nome="STJ", orgao="STJ", detalhes={"coletadoEm": coletado_em})] \
        if coletado_em else []
    for id_, r in recursos.items():
        saida.append(MinistroTribunal(fonte_id=FONTE_STJ, id_fonte=id_, url=STJ_CKAN + f"espelhos-de-acordaos-{r['orgao']}", nome=r["nome"],
                                      orgao=r["orgao"], detalhes={"modificado": r.get("modificado"), "contagem": r.get("contagem", {})}))
    return saida


def estruturas_stj(registros: list[MinistroTribunal]) -> tuple[dict, str | None]:
    recursos: dict = {}
    coletado = None
    for r in registros:
        if r.id_fonte == "meta":
            coletado = r.detalhes.get("coletadoEm")
        else:
            recursos[r.id_fonte] = {"modificado": r.detalhes.get("modificado"), "nome": r.nome, "orgao": r.orgao, "contagem": r.detalhes.get("contagem", {})}
    return recursos, coletado


class Coletor(Base):
    CHAVE = "relatorias"
    CONTRATOS: list[dict] = []

    def etapas(self):
        return [("TCU", self.tcu), ("STJ", self.stj)]

    def gravados(self, fonte_id: str) -> list[MinistroTribunal]:
        return [r for r in self.armazem.ler_modelos(self.CHAVE, MinistroTribunal) if r.fonte_id == fonte_id]

    def trocar(self, fonte_id: str, novos: list[MinistroTribunal]) -> None:
        outros = [r for r in self.armazem.ler_modelos(self.CHAVE, MinistroTribunal) if r.fonte_id != fonte_id]
        self.substituir("ministro_tribunal", None, outros + novos)

    # ---------------------------------------------------------------- TCU

    def tcu(self) -> None:
        dias_antigos, recentes_antigos, _ = estruturas_tcu(self.gravados(FONTE_TCU))
        corte = f"{ANO_INICIAL_TCU}-01-01"
        if dias_antigos:
            corte = max(corte, (date.fromisoformat(max(dias_antigos)) - timedelta(days=FOLGA_DIAS)).isoformat())
        lidos, inicio, completo, esgotado = [], 0, False, None
        try:
            while True:
                pagina = self.json(TCU_API, params={"inicio": inicio, "quantidade": PAGINA_TCU}, timeout=120)
                lidos += pagina
                datas = [d for a in pagina if (d := data_br_iso(a.get("dataSessao")))]
                if not pagina or (datas and max(datas) < corte):
                    completo = True
                    break
                inicio += PAGINA_TCU
        except PrazoEsgotado as e:
            esgotado = e
        if not completo:   # a última página lida pode ter só parte do dia mais antigo: esse dia fica de fora e a próxima coleta o relê
            datas = [d for a in lidos if (d := data_br_iso(a.get("dataSessao")))]
            if datas:
                parcial = min(datas)
                lidos = [a for a in lidos if (data_br_iso(a.get("dataSessao")) or "") > parcial]
                corte = max(corte, parcial)
            self.avisar(f"relatorias: TCU: prazo esgotado em {inicio} acórdãos; só as sessões depois de {corte} foram gravadas")
        dias, recentes = agregar_tcu([a for a in lidos if (data_br_iso(a.get("dataSessao")) or "") >= corte])
        juntos = {d: v for d, v in dias_antigos.items() if d < corte}
        juntos.update(dias)
        rec = dict(recentes_antigos)
        for relator, lista in recentes.items():
            mescla = {(x["numero"], x["ano"], x["tipo"]): x for x in rec.get(relator, []) + lista}
            rec[relator] = ordenar(list(mescla.values()))
        self.trocar(FONTE_TCU, registros_tcu(dict(sorted(juntos.items())), rec, self.hoje.isoformat()))
        print(f"TCU: {len(lidos)} acórdãos lidos, {len(juntos)} dias de sessão")
        if esgotado:
            raise esgotado

    # ---------------------------------------------------------------- STJ

    def stj(self) -> None:
        recursos, _ = estruturas_stj(self.gravados(FONTE_STJ))
        novos, pendentes, esgotado = 0, 0, None
        try:
            for orgao in STJ_ORGAOS:
                try:
                    lista = recursos_stj(self.json(STJ_CKAN + f"espelhos-de-acordaos-{orgao}", timeout=60))
                except PrazoEsgotado:
                    raise
                except Exception as e:
                    self.avisar(f"relatorias: STJ {orgao}: {e}")
                    continue
                for r in lista:
                    if recursos.get(r["id"], {}).get("modificado") == r.get("last_modified"):
                        continue
                    try:
                        itens = self.json(r["url"], timeout=300)
                    except PrazoEsgotado:
                        pendentes += 1
                        raise
                    except Exception as e:
                        self.avisar(f"relatorias: STJ {orgao} {r['name']}: {e}")
                        continue
                    recursos[r["id"]] = {"modificado": r.get("last_modified"), "nome": r["name"], "orgao": orgao, "contagem": contar_stj(itens)}
                    novos += 1
        except PrazoEsgotado as e:
            esgotado = e
        self.trocar(FONTE_STJ, registros_stj(recursos, self.hoje.isoformat()))
        print(f"STJ: {novos} arquivos lidos, {len(recursos)} no total")
        if esgotado:
            self.avisar(f"relatorias: STJ: prazo esgotado; {pendentes} arquivos ficaram para a próxima coleta")
            raise esgotado
