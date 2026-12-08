"""Assembleias Legislativas que usam o SAPL (Interlegis): AC, AL, AM, PB, PI, RO e TO.

É configuração: a lista de UFs e hosts vem de `fontes/estaduais-sapl.yaml` (uma fonte `sapl_estadual_<UF>`, tipo SAPL, por Assembleia) e o acesso à API
de `coleta.adaptadores.sapl`. Acrescentar uma Assembleia SAPL é acrescentar a fonte no YAML. Uma etapa por UF (`legislativo.assembleia`); a UF que falha
não derruba as outras. A parte SAPL de Roraima fica no coletor de RR. A ponte com os arquivos antigos de `dados/estaduais/<UF>/` está em
`legado_legislativo.py`.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.sapl import comum, legislativo


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = None   # várias UFs: `comum.assembleias`
    CONTRATOS = [*legislativo.CONTRATOS]

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.assembleias: dict[str, str] = comum.assembleias(self.cadastro)

    def etapas(self):
        return legislativo.etapas(self)
