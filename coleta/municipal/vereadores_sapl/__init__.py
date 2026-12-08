"""Vereadores da legislatura 2025-2028 pelo SAPL de cada Câmara Municipal (Interlegis). Uma etapa por UF (`comum.UFS_PADRAO`, maiores primeiro);
uma UF que falha não derruba as outras. A lógica está em `camaras.py` (descoberta mensal, releitura de cada Câmara a cada 7 dias escalonada por
crc32 da URL, erro isolado por Câmara); os registros em `comum.py`; a ponte com o arquivo antigo em `legado.py`.
"""

from functools import partial

from coleta.base import Coletor as Base
from coleta.municipal.vereadores_sapl import camaras, comum

CONTRATOS: list[dict] = [
    {"nome": "sapl_camara_vereadores", "fonte": "https://sapl.alfenas.mg.leg.br/api/parlamentares/mandato/", "buscar": None,
     "usados": ["results[].parlamentar", "results[].titular", "results[].data_inicio_mandato", "results[].data_fim_mandato"]},
]


class Coletor(Base):
    CHAVE = comum.CHAVE
    CONTRATOS = CONTRATOS

    def etapas(self):
        return [(uf, partial(camaras.coletar_uf, self, uf)) for uf in comum.UFS_PADRAO]
