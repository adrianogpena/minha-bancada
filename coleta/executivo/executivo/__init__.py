"""O que o Presidente da República enviou ao Congresso (projetos de lei, leis complementares, emendas à Constituição e medidas provisórias) na API de
Dados Abertos da Câmara, e como cada um terminou: sancionado, vetado, em tramitação, arquivado ou sem eficácia.

Grava `Proposicao` (fonte `executivo.camara_executivo`, casa `camara`, id = id da Câmara): `tipo`, `numero`, `ano`, `ementa`, `data` (apresentação),
`situacao` e, em `detalhes`, `dataSituacao`, `inteiroTeor` e, lidos da tramitação das proposições transformadas em norma, vetadas ou aguardando sanção,
`tramitacaoLida`, `norma`, `dataNorma`, `veto` (total, parcial ou vazio), `razoesVeto`, `mensagemVeto`, `remessa` (envio à sanção) e `dataEdicao`
(publicação da medida provisória).

Incremental: o que já está em situação final (e com a tramitação lida, quando virou lei ou foi vetado) não é consultado de novo; o resto é relido todo dia.
Falha ao detalhar uma proposição mantém a versão guardada.
"""

import re
from concurrent.futures import ThreadPoolExecutor, as_completed

from coleta.base import Coletor as Base
from coleta.base import PrazoEsgotado
from nucleo import normalizar
from nucleo.esquemas import Proposicao

CHAVE = "executivo"
FONTE_ID = "executivo.camara_executivo"
API = "https://dadosabertos.camara.leg.br/api/v2"
FICHA = "https://www.camara.leg.br/proposicoesWeb/fichadetramitacao?idProposicao="
ANO_INICIAL = 2023  # mandato atual começa em 1º de janeiro de 2023
TIPOS = ("PL", "PLP", "PEC", "MPV")
TRABALHADORES = 6
# situações em que a proposição não muda mais; não vale consultar de novo
FINAIS = ("transformad", "vetad", "perdeu a eficácia", "retirad", "arquivad", "rejeitad", "prejudicad")
NORMA = re.compile(r"Transformad[oa] n[ao] (Lei [\w ]*?\d[\d.]*/\d{4}|Emenda Constitucional[\w ]*?\d[\d.]*/\d{4})", re.I)
SANCAO = re.compile(r"\bà sanção\b", re.I)
RAZOES = re.compile(r"Razões do veto:?\s*(DOU[^.]*?COL\s*\d+)", re.I)
MSC_VETO = re.compile(r"MSC-PE\s*(\d+/\d+)", re.I)
CAMPOS = ("id", "tipo", "numero", "ano", "ementa", "dataApresentacao", "situacao")
JSON = {"Accept": "application/json"}


def final(sit: str | None) -> bool:
    s = (sit or "").lower()
    return any(s.startswith(f) for f in FINAIS)


def tramitacao_lida(p: dict) -> bool:
    """Itens que viraram lei ou foram vetados só estão completos depois de lida a tramitação."""
    return not (p.get("situacao") or "").lower().startswith(("transformad", "vetad")) or p.get("tramitacaoLida")


def desfecho(tram: list) -> dict:
    """O que aconteceu depois que o Congresso votou, lido na tramitação.

    norma/dataNorma/veto: ex. 'Transformado na Lei Ordinária 15421/2026. ... Vetado parcialmente.'
    remessa: data em que a matéria foi enviada à sanção do presidente.
    razoesVeto/mensagemVeto: onde estão publicadas as razões do veto (DOU) e a mensagem do veto.
    dataEdicao: data de publicação da medida provisória (vale desde então).
    """
    saida = {"tramitacaoLida": True}
    for t in tram:
        desp = t.get("despacho") or ""
        if "Publicação da Medida Provisória" in desp and "dataEdicao" not in saida:
            saida["dataEdicao"] = normalizar.data_iso(t.get("dataHora"))
        m = NORMA.search(desp)
        sit = t.get("descricaoSituacao") or ""
        if m or "veto" in sit.lower():
            texto = desp + sit
            saida.update({"norma": m.group(1) if m else None, "dataNorma": normalizar.data_iso(t.get("dataHora")),
                          "veto": "total" if re.search(r"vetad[oa] total", texto, re.I)
                          else "parcial" if re.search(r"veto parcial|vetad[oa] parcial", texto, re.I) else None})
            r, c = RAZOES.search(desp), MSC_VETO.search(desp)
            if r:
                saida["razoesVeto"] = re.sub(r"\s+", " ", r.group(1)).strip()
            if c:
                saida["mensagemVeto"] = c.group(1)
            break
    fim = saida.get("dataNorma") or "9999"
    for t in tram:
        dia = normalizar.data_iso(t.get("dataHora"))
        if SANCAO.search(t.get("despacho") or "") and dia and dia <= fim:
            saida["remessa"] = dia
            break
    return saida


def registro(item: dict, coletado: str | None = None) -> Proposicao:
    """Proposição no formato antigo de executivo.json -> registro; o que não tem campo no esquema vai para `detalhes`."""
    detalhes = {k: v for k, v in item.items() if k not in CAMPOS}
    if coletado:
        detalhes["coletadoEm"] = coletado
    numero = item.get("numero")
    return Proposicao(fonte_id=FONTE_ID, id_fonte=str(item["id"]), url=f"{FICHA}{item['id']}", casa="camara", tipo=item.get("tipo"),
                      numero=None if numero is None else str(numero), ano=item.get("ano"), ementa=item.get("ementa"), data=item.get("dataApresentacao"),
                      situacao=item.get("situacao"), detalhes=detalhes)


def item(r: Proposicao) -> dict:
    """Registro -> proposição no formato antigo de executivo.json."""
    saida = {"id": int(r.id_fonte) if r.id_fonte.isdigit() else r.id_fonte,
             "tipo": r.tipo, "numero": int(r.numero) if r.numero and r.numero.isdigit() else r.numero, "ano": r.ano, "ementa": r.ementa,
             "dataApresentacao": r.data, "situacao": r.situacao}
    saida.update({k: v for k, v in r.detalhes.items() if k != "coletadoEm"})
    return saida


def ordenar(itens: list[dict]) -> list[dict]:
    return sorted(itens, key=lambda p: (p.get("dataApresentacao") or "", p["id"]), reverse=True)


CONTRATOS = [{"nome": "camara_executivo", "fonte": f"{API}/proposicoes?autor=Poder Executivo", "buscar": None,
              "usados": ["dados[].id", "links[].rel", "links[].href"]}]


class Coletor(Base):
    CHAVE = CHAVE
    CONTRATOS = CONTRATOS

    def etapas(self):
        return [("proposicoes", self.proposicoes)]

    def todos(self, **params) -> list:
        """Segue a paginação (links rel=next) e junta todos os itens."""
        resp = self.json(f"{API}/proposicoes", params={"itens": 100, **params}, headers=JSON, timeout=60)
        itens = list(resp.get("dados", []))
        while prox := next((lin["href"] for lin in resp.get("links", []) if lin.get("rel") == "next"), None):
            resp = self.json(prox, headers=JSON, timeout=60)
            itens.extend(resp.get("dados", []))
        return itens

    def tramitacoes(self, id_) -> list:
        return self.json(f"{API}/proposicoes/{id_}/tramitacoes", headers=JSON, timeout=60)["dados"]

    def detalhar(self, prop: dict) -> dict:
        d = self.json(f"{API}/proposicoes/{prop['id']}", headers=JSON, timeout=60)["dados"]
        st = d.get("statusProposicao") or {}
        sit = (st.get("descricaoSituacao") or "").lower()
        extra = desfecho(self.tramitacoes(prop["id"])) if sit.startswith(("transformad", "vetad", "aguardando sanção")) else {}
        return {**extra, "id": prop["id"], "tipo": d["siglaTipo"], "numero": d["numero"], "ano": d["ano"], "ementa": (d.get("ementa") or "").strip(),
                "dataApresentacao": normalizar.data_iso(d.get("dataApresentacao")), "situacao": st.get("descricaoSituacao"),
                "dataSituacao": normalizar.data_iso(st.get("dataHora")), "inteiroTeor": d.get("urlInteiroTeor")}

    def proposicoes(self) -> None:
        antigo = {int(r.id_fonte): item(r) for r in self.armazem.ler_modelos(self.CHAVE, Proposicao)}
        achados = []
        for ano in range(ANO_INICIAL, self.hoje.year + 1):
            for tipo in TIPOS:
                try:
                    achados += self.todos(autor="Poder Executivo", siglaTipo=tipo, ano=ano)
                except PrazoEsgotado:
                    raise
                except Exception as e:  # noqa: BLE001
                    self.avisar(f"executivo: {tipo} de {ano}: {e}")
        pendentes = [p for p in achados if not (p["id"] in antigo and final(antigo[p["id"]].get("situacao")) and tramitacao_lida(antigo[p["id"]]))]
        novos, esgotado = {}, False
        with ThreadPoolExecutor(TRABALHADORES) as ex:
            futuros = {ex.submit(self.detalhar, p): p for p in pendentes}
            for f in as_completed(futuros):
                p = futuros[f]
                try:
                    novos[p["id"]] = f.result()
                except PrazoEsgotado:
                    esgotado = True
                except Exception as e:  # noqa: BLE001
                    self.avisar(f"executivo: proposição {p['id']}: {e}")
        if novos:
            self.gravar(registro(p, self.hoje.isoformat()) for p in novos.values())
        elif not achados:
            self.avisar("executivo: nada coletado; arquivo anterior mantido")
        if esgotado:
            raise PrazoEsgotado("prazo de coleta esgotado")
