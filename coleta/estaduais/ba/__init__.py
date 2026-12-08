"""Assembleia Legislativa da Bahia (ALBA), fora do SAPL.

Parte legislativa em `legislativo.py` (deputados, proposições e tramitação, presença, emendas) e parte de gastos em `gastos.py` (verba indenizatória,
contratos do órgão, regras da verba). Constantes e utilitários comuns em `comum.py`. Os módulos `legado_legislativo.py` e `legado_gastos.py` devolvem os
arquivos antigos de `dados/estaduais/BA/`.

Etapas: `deputados`, `proposições`, `emendas`, `presença`, `verba`, `contratos do órgão` e `regras da verba` (as de gastos leem os deputados gravados).
"""

from pathlib import Path

from coleta.base import Coletor as Base
from coleta.estaduais.ba import comum
from coleta.estaduais.ba.gastos import CONTRATOS_GASTOS, Gastos
from coleta.estaduais.ba.legislativo import CONTRATOS_LEGISLATIVO, Legislativo


class Coletor(Gastos, Legislativo, Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [*CONTRATOS_LEGISLATIVO, *CONTRATOS_GASTOS]

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.CADEIAS = {comum.CKAN_HOST: Path(comum.cadeia_ckan())}   # o CKAN não envia o intermediário: `get` usa a cadeia própria

    def etapas(self):
        return [
            *self.etapas_legislativas(),   # deputados vem primeiro: as demais leem os deputados gravados
            *self.etapas_gastos(),
        ]
