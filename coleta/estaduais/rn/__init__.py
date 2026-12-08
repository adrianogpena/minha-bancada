"""Assembleia Legislativa do Rio Grande do Norte (ALRN).

Parte legislativa em `legislativo.py` (deputados, proposições, tramitação, presença, votações, pautas e atas, normas e contratos do órgão no PNCP);
constantes e registros auxiliares em `comum.py`.

Para acrescentar a parte de gastos: crie a mixin `Gastos` em `gastos.py` (métodos `coletar_*` que usam `self.json`/`self.baixar`/`self.gravar` e
`comum.deputados(self)`), acrescente-a às bases de `Coletor`, as etapas dela em `etapas()` e os contratos em `CONTRATOS`. A etapa `completa` (a
última das legislativas) fecha a leitura completa: se a parte de gastos também lê "completa" (`self.completa`), ponha as etapas dela antes de
`completa` ou acrescente o nome delas ao conjunto de `Legislativo.fechar_completa`.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.rn import comum
from coleta.estaduais.rn.gastos import Gastos
from coleta.estaduais.rn.legislativo import CONTRATOS_LEGISLATIVO, Legislativo


class Coletor(Legislativo, Gastos, Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [*CONTRATOS_LEGISLATIVO]   # gastos: acrescente aqui os contratos da parte de gastos

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self._completas: set[str] = set()
        self._sessoes_plenarias = None

    def etapas(self):
        return [
            *self.etapas_legislativas(),   # deputados vem primeiro: as demais leem os deputados gravados
            *self.etapas_gastos(),   # vazio: o coletor antigo não coletava gastos da ALRN
        ]
