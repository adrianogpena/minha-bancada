"""Assembleia Legislativa do Rio de Janeiro (ALERJ).

Parte legislativa em `legislativo.py` (deputados, presença, normas, proposições, pautas e atas); a parte de gastos entra por `gastos.py`.
Constantes e utilitários comuns em `comum.py`.

Para acrescentar a parte de gastos: crie `gastos.py` com `etapas(coletor) -> list[(rótulo, função sem argumentos)]` e os contratos
`CONTRATOS_GASTOS`, acrescente os contratos em `CONTRATOS` e `*gastos.etapas(self)` em `etapas()` (depois das legislativas).
O alerjln1 (Lotus Domino) tem pausa de 2 s em `fontes/estaduais-rj.yaml`; `comum.pegar(coletor, url)` repete depois de conexão derrubada.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.rj import comum, legislativo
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
    CONTRATOS = [*CONTRATOS_LEGISLATIVO]   # gastos: acrescente aqui os contratos da parte de gastos

    def etapas(self):
        return [
            *legislativo.etapas(self),   # deputados vem primeiro: as demais leem os deputados
            # gastos: acrescente aqui as etapas da parte de gastos (depois das legislativas)
        ]
