"""Assembleia Legislativa da Bahia (ALBA), fora do SAPL.

Parte legislativa em `legislativo.py` (deputados, proposições e tramitação, presença, emendas); a parte de gastos (verba indenizatória,
contratos do órgão, regras da verba...) entra por `gastos.py`. Constantes e utilitários comuns em `comum.py`.

Para acrescentar a parte de gastos: crie a mixin `Gastos` em `gastos.py` (métodos `coletar_*` que usam `self.baixar`/`self.gravar` e
`comum.deputados(self)`), acrescente-a às bases de `Coletor`, as etapas dela em `etapas()` e os contratos em `CONTRATOS`.
"""

from pathlib import Path

from coleta.base import Coletor as Base
from coleta.estaduais.ba import comum
from coleta.estaduais.ba.legislativo import CONTRATOS_LEGISLATIVO, Legislativo


class Coletor(Legislativo, Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [*CONTRATOS_LEGISLATIVO]   # gastos: acrescente aqui os contratos de verba, contratos do órgão e regras

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.CADEIAS = {comum.CKAN_HOST: Path(comum.cadeia_ckan())}   # o CKAN não envia o intermediário: `get` usa a cadeia própria

    def etapas(self):
        return [
            *self.etapas_legislativas(),   # deputados vem primeiro: as demais leem os deputados gravados
            # gastos: acrescente aqui as etapas da parte de gastos (depois das legislativas)
        ]
