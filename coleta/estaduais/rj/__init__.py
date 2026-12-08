"""Assembleia Legislativa do Rio de Janeiro (ALERJ).

Parte legislativa em `legislativo.py` (deputados, presença, normas, proposições, pautas e atas) e parte de gastos em `gastos.py` (emendas impositivas,
contratos e atas de registro de preços). Constantes e utilitários comuns em `comum.py`; pontes com o formato antigo de `dados/` em `legado_*.py`.
O alerjln1 (Lotus Domino) tem pausa de 2 s em `fontes/estaduais-rj.yaml`; `comum.pegar(coletor, url)` repete depois de conexão derrubada.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.rj import comum, gastos, legislativo
from coleta.estaduais.rj.gastos import CONTRATOS_GASTOS
from coleta.estaduais.rj.legislativo import CONTRATOS_LEGISLATIVO


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    RENOVAR_COMPLETA_DIAS = comum.RENOVAR_COMPLETA_DIAS
    ESPERA_QUEDA = comum.ESPERA_QUEDA
    TENTATIVAS = comum.TENTATIVAS
    TIMEOUT = comum.TIMEOUT
    LIMITE_BUSCA = comum.LIMITE_BUSCA
    DATAS_POR_EXECUCAO = comum.DATAS_POR_EXECUCAO
    CONTRATOS = [*CONTRATOS_LEGISLATIVO, *CONTRATOS_GASTOS]

    def etapas(self):
        etapas = [
            *legislativo.etapas(self),   # deputados vem primeiro: as demais leem os deputados
            *gastos.etapas(self),   # as emendas leem os deputados; os contratos não
        ]
        # normas por último: as buscas de um ano passam de 10 min e, antes das outras, gastavam o prazo todo
        return sorted(etapas, key=lambda e: e[0] == "normas")
