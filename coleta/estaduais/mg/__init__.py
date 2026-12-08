"""Assembleia Legislativa de Minas Gerais (ALMG), fora do SAPL.

Parte legislativa em `legislativo.py` (deputados e proposições, com leitura incremental por `dataUltimaAcao`), parte de gastos em `gastos.py` (verba
indenizatória); constantes e registros auxiliares em `comum.py`. `legado_mg.py` devolve os arquivos antigos de `dados/estaduais/MG/`.

Etapas: `deputados` (troca a lista toda), `proposicoes` (incremental ou completa a cada 14 dias) e `verba` (meses sem nota e os 2 últimos).
"""

from datetime import date

from coleta.base import Coletor as Base
from coleta.estaduais.mg import comum
from coleta.estaduais.mg.comum import API, EM_EXERCICIO_URL, VERBA_PAGINA
from coleta.estaduais.mg.gastos import Gastos, meses_fechados
from coleta.estaduais.mg.legislativo import Legislativo


class Coletor(Legislativo, Gastos, Base):
    CHAVE = comum.CHAVE
    UF = comum.UF

    def etapas(self):
        return [*self.etapas_legislativas(), *self.etapas_gastos()]   # deputados vem primeiro: as demais leem os deputados gravados


# ---------------------------------------------------------------- contratos das APIs

def _buscar_deputados(ctx):
    c = Coletor()
    return {"em_exercicio": c.pegar("deputados/em_exercicio"), "lista_telefonica": c.pegar("deputados/lista_telefonica")}


def _buscar_verba(ctx):
    c = Coletor()
    ident = 12193
    datas = c.pegar(f"prestacao_contas/verbas_indenizatorias/deputados/{ident}/datas", atual="true")
    ano, mes = meses_fechados(datas)[-2]
    return {"datas": datas, "mes": c.pegar(f"prestacao_contas/verbas_indenizatorias/deputados/{ident}/{ano}/{mes}")}


def _buscar_proposicoes(ctx):
    return Coletor().pegar("proposicoes/pesquisa/direcionada", ano=date.today().year, tipo="PL", tp=3, p=1)


Coletor.CONTRATOS = [
    {"nome": "estadual_mg_deputados", "fonte": EM_EXERCICIO_URL, "buscar": _buscar_deputados,
     "usados": ["em_exercicio.list[].id", "em_exercicio.list[].nome", "em_exercicio.list[].partido",
                "lista_telefonica.list[].id", "lista_telefonica.list[].nomeServidor", "lista_telefonica.list[].email"]},
    {"nome": "estadual_mg_verba", "fonte": VERBA_PAGINA, "buscar": _buscar_verba,
     "usados": ["datas.listaFechamentoVerba[].dataReferencia", "mes.list[].descTipoDespesa", "mes.list[].valor",
                "mes.list[].listaDetalheVerba[].valorReembolsado", "mes.list[].listaDetalheVerba[].nomeEmitente",
                "mes.list[].listaDetalheVerba[].cpfCnpj", "mes.list[].listaDetalheVerba[].dataEmissao"]},
    {"nome": "estadual_mg_proposicoes", "fonte": f"{API}/proposicoes/pesquisa/direcionada", "buscar": _buscar_proposicoes,
     "usados": ["resultado.noOcorrencias", "resultado.erro", "resultado.listaItem[].siglaTipoProjeto", "resultado.listaItem[].numero",
                "resultado.listaItem[].ano", "resultado.listaItem[].autor", "resultado.listaItem[].ementa",
                "resultado.listaItem[].dataPublicacao", "resultado.listaItem[].situacao", "resultado.listaItem[].dominio",
                "resultado.listaItem[].tipoProjeto"]},
]
