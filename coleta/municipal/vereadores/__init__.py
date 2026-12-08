"""Vereadores em exercício (inclui suplentes que assumiram), a partir da folha de pessoal dos Tribunais de Contas de PE e PB (`tce.py`).

Duas etapas: `PE` (uma chamada, relida inteira todo dia) e `PB` (um zip por município e ano; anos encerrados, `ano < hoje.year - 1` com arquivo,
não são baixados de novo). Uma que falha não derruba a outra. Registros em `comum.py`; ponte com `dados/municipais/<UF>/vereadores*.json` em `legado.py`.
"""

from coleta.base import Coletor as Base
from coleta.municipal.vereadores import comum, tce

CONTRATOS: list[dict] = []   # sem amostras gravadas: os TCEs não têm contrato em tests/fixtures/contratos


class Coletor(Base):
    CHAVE = comum.CHAVE
    CONTRATOS = CONTRATOS

    def etapas(self):
        return [("PE", lambda: tce.coletar_pe(self)), ("PB", lambda: tce.coletar_pb(self))]
