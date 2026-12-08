"""Assembleia Legislativa do Espírito Santo (ALES), fora do SAPL.

Lista de deputados: eleitos de 2022 do TSE (`coletor.deputados_do_tse("ES")`, coletor `tse-eleitos`); `www.al.es.gov.br` só responde a IP do Brasil e não
traz dado que o portal do Estado não tenha. Cota parlamentar e diárias: CSV anual do Portal da Transparência do Estado no CKAN (`despesas.py`).
`legado_despesas.py` devolve os arquivos antigos de `dados/estaduais/ES/`.

Etapas: `deputados` (troca a lista toda) e `despesas` (lê só o ano que mudou na fonte, só o trecho novo do CSV na incremental; ver `despesas.py`).
"""

from coleta.base import Coletor as Base
from coleta.estaduais.es import comum, despesas


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [*despesas.CONTRATOS]

    def etapas(self):
        return despesas.etapas(self)
