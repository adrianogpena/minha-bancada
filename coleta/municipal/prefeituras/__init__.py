"""Prefeituras: o que o prefeito de cada capital enviou à Câmara Municipal (projetos de lei, leis complementares, emendas à Lei Orgânica,
medidas provisórias, mensagens e vetos). Câmaras com SAPL (AC, RR, RN, PB) em `sapl_municipal.py`; as com sistema próprio, cada uma em seu módulo:
SP (`sp.py`, webservice do SPLegis), BA (`ba.py`, Scriptcase de Salvador) e GO (`go.py`, SUAP de Goiânia).

Uma etapa por UF, na ordem de `comum.TODAS`; cada uma relê o ano corrente todo dia e os anteriores a cada `RENOVAR_ANO_ANTIGO_DIAS` (SP guarda os
projetos já consultados e só olha os novos). Uma UF que falha não derruba as outras. Formato dos registros em `comum.py`; ponte com o arquivo antigo
`dados/municipais/<UF>/prefeitura_<ano>.json` em `legado.py`.
"""

from functools import partial

from coleta.adaptadores import suap
from coleta.base import Coletor as Base
from coleta.municipal.prefeituras import ba, comum, go, sapl_municipal, sp

SPLEGIS = "https://splegisws.saopaulo.sp.leg.br/ws/ws2.asmx"


def conferir_go(registro):
    falhas, avisos = [], []
    if not registro["total"]:
        falhas.append("página do SUAP sem 'Total de N itens'")
    if not registro["itens"]:
        falhas.append("nenhum processo reconhecido na página do SUAP")
    for i in registro["itens"]:
        avisos.extend(f"processo sem {c}" for c in ("uuid", "assunto", "interessados", "criado", "situacao") if not i.get(c))
    return falhas, avisos


CONTRATOS = [
    {"nome": "splegis_promoventes", "fonte": f"{SPLEGIS}/PromoventesCMSPJSON", "buscar": None, "usados": ["[].chave", "[].nome", "[].tipo.nome"]},
    {"nome": "splegis_projetos", "fonte": f"{SPLEGIS}/ProjetosPorAnoJSON", "buscar": None,
     "usados": ["[].tipo", "[].numero", "[].ano", "[].data", "[].ementa"]},
    {"nome": "splegis_resumo", "fonte": f"{SPLEGIS}/ProjetoResumoJSON", "buscar": None, "usados": ["Autores[].Chave"]},
    {"nome": "splegis_tramitacao", "fonte": f"{SPLEGIS}/ProjetosEmTramitacaoPorPromoventeJSON", "buscar": None, "usados": ["[].tipo", "[].numero", "[].ano"]},
    {"nome": "splegis_vetos", "fonte": f"{SPLEGIS}/ProjetosVetadosPorPromoventeJSON", "buscar": None,
     "usados": ["[].tipo", "[].numero", "[].ano", "[].veto.nome"]},
    {"nome": "splegis_leis", "fonte": f"{SPLEGIS}/LeisAprovadasPorPromoventeJSON", "buscar": None,
     "usados": ["[].projeto.tipo", "[].projeto.numero", "[].projeto.ano", "[].numero", "[].publicacao"]},
    {"nome": "go_suap", "fonte": suap.CONSULTA, "buscar": None, "usados": [], "html": conferir_go},
]


class Coletor(Base):
    CHAVE = comum.CHAVE
    CONTRATOS = CONTRATOS

    def etapas(self):
        return [(uf, partial(self.prefeitura, uf)) for uf in comum.TODAS]

    def prefeitura(self, uf: str) -> None:
        if uf in comum.CAMARAS:
            sapl_municipal.coletar(self, uf, comum.CAMARAS[uf][1])
        else:
            {"SP": sp, "BA": ba, "GO": go}[uf].coletar(self)
