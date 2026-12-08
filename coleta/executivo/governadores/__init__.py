"""O que cada governador enviou à Assembleia Legislativa (projetos de lei, leis complementares, emendas à Constituição, medidas provisórias, mensagens e
vetos), nas Assembleias que usam o SAPL. O governador consta como autor das matérias, então basta achar esse autor.

Grava `Proposicao` (fonte `governadores.sapl_<UF>`, casa `al<uf>`, id = id da matéria no SAPL): `tipo` (sigla), `numero`, `ano`, `ementa`, `data`
(apresentação), `situacao` e, em `detalhes`, `tipoDescricao`, `emTramitacao`, `linkTexto`, `idsAutores` e `coletadoEm`.

Anos anteriores ao corrente só são relidos a cada `RENOVAR_ANO_ANTIGO_DIAS` dias; o dia da última leitura de cada UF e ano fica no estado (`governo`), pois
a Assembleia sem matéria do governador não deixa registro que o guarde.
"""

import re
from datetime import date

from coleta.adaptadores import sapl
from coleta.base import Coletor as Base
from nucleo import normalizar
from nucleo.esquemas import Proposicao

CHAVE = "governadores"
ANO_INICIAL = 2023  # mandato atual começa em 1º de janeiro de 2023
ASSEMBLEIAS = {
    "PB": "sapl.al.pb.leg.br",
    "AM": "sapl.al.am.leg.br",
    "AL": "sapl.al.al.leg.br",
    "RO": "sapl.al.ro.leg.br",
    "AC": "sapl.al.ac.leg.br",
    "PI": "sapl.al.pi.leg.br",
    "TO": "sapl.al.to.leg.br",
}
# projetos, vetos e mensagens do governador; autógrafos, requerimentos e indicações ficam de fora
TIPO_GOVERNO = re.compile(r"^(projeto|proposta de emenda|medida provis|veto|mensagem)", re.I)


def fonte_id(uf: str) -> str:
    return f"{CHAVE}.sapl_{uf}"


def casa(uf: str) -> str:
    return f"al{uf.lower()}"


def ufs_por_casa() -> dict[str, str]:
    return {casa(uf): uf for uf in ASSEMBLEIAS}


def registro(uf: str, host: str, id_: str, m: dict, ano: int, coletado: str | None = None) -> Proposicao:
    """Matéria no formato de `sapl.compactar_materia` (e de governo_<ano>.json) -> registro."""
    detalhes = {k: m.get(k) for k in ("tipoDescricao", "emTramitacao", "linkTexto", "idsAutores")}
    if coletado:
        detalhes["coletadoEm"] = coletado
    if m.get("ano") != ano:
        detalhes["ano"] = m.get("ano")
    return Proposicao(fonte_id=fonte_id(uf), id_fonte=str(id_), url=m.get("linkTexto") or f"https://{host}/materia/{id_}", casa=casa(uf), tipo=m.get("tipo"),
                      numero=None if m.get("numero") is None else str(m["numero"]), ano=ano, ementa=m.get("ementa"), data=m.get("dataApresentacao"),
                      situacao=m.get("situacao"), detalhes=detalhes)


def materia(r: Proposicao) -> dict:
    d = r.detalhes
    return {"tipo": r.tipo, "tipoDescricao": d.get("tipoDescricao"), "numero": int(r.numero) if r.numero and r.numero.isdigit() else r.numero,
            "ano": d.get("ano", r.ano), "dataApresentacao": r.data, "ementa": r.ementa, "situacao": r.situacao, "emTramitacao": d.get("emTramitacao"),
            "linkTexto": d.get("linkTexto"), "idsAutores": d.get("idsAutores")}


class Coletor(Base):
    CHAVE = CHAVE
    CONTRATOS = []

    def etapas(self):
        return [(f"governo {uf}", lambda uf=uf, host=host: self.assembleia(uf, host)) for uf, host in ASSEMBLEIAS.items()]

    def autor_governo(self, host: str) -> int:
        for a in sapl.paginar(self, host, "base/autor"):
            nome = normalizar.sem_acento(a.get("nome"))
            if "governador" in nome or "poder executivo" in nome:
                return a["id"]
        raise RuntimeError("autor do governador não encontrado")

    def coletado_em(self, uf: str, ano: int) -> date | None:
        """Dia da última leitura do ano da UF: do estado ou, para o que veio do formato antigo, do registro."""
        dia = (self.estado.get("governo") or {}).get(f"{uf}/{ano}")
        if not dia:
            dia = next((r.get("detalhes", {}).get("coletadoEm") for r in self.armazem.ler(self.CHAVE, "proposicao", ano) if r["fonte_id"] == fonte_id(uf)), None)
        return date.fromisoformat(dia) if dia else None

    def assembleia(self, uf: str, host: str) -> None:
        autor = self.autor_governo(host)
        tipos = {i: t for i, t in sapl.tipos_materia(self, host).items() if TIPO_GOVERNO.match(t["descricao"].strip())}
        for ano in range(ANO_INICIAL, self.hoje.year + 1):
            antes = self.coletado_em(uf, ano)
            if antes and ano < self.hoje.year and (self.hoje - antes).days < sapl.RENOVAR_ANO_ANTIGO_DIAS:
                continue
            itens = {}
            for tid, t in tipos.items():
                for m in sapl.paginar(self, host, "materia/materialegislativa", ano=ano, tipo=tid):
                    if autor in (m.get("autores") or []):
                        itens[str(m["id"])] = sapl.compactar_materia(m, {tid: t})
            resto = [r for r in self.armazem.ler_modelos(self.CHAVE, Proposicao, ano) if r.fonte_id != fonte_id(uf)]
            coletado = self.hoje.isoformat()
            self.substituir("proposicao", ano, resto + [registro(uf, host, id_, m, ano, coletado) for id_, m in itens.items()])
            self.estado.setdefault("governo", {})[f"{uf}/{ano}"] = coletado
