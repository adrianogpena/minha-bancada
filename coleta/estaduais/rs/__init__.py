"""Assembleia Legislativa do Rio Grande do Sul (ALRS), fora do SAPL.

Lista de deputados: eleitos de 2022 do TSE (`coletor.deputados_do_tse("RS")`, coletor `tse-eleitos`). Diárias: CSV (ZIP) por ano do portal de dados abertos
do Estado (`diarias.py`). `legado_diarias.py` devolve os arquivos antigos de `dados/estaduais/RS/`.

Etapas: `deputados` (troca a lista toda) e `diarias` (relê cada ano ainda aberto por inteiro).
"""

from coleta.base import Coletor as Base
from coleta.estaduais.rs import comum, diarias


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [*diarias.CONTRATOS]

    def etapas(self):
        return diarias.etapas(self)
