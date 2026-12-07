"""Assembleia Legislativa de Roraima (ALE-RR), fora do SAPL.

O pacote tem duas partes: `legislativo` (deputados) e, a cargo do grupo de gastos, verbas, diárias, gabinete, contratos, licitações e PNCP.
`comum` guarda o que as duas dividem. Para acrescentar as etapas de gastos: `from coleta.estaduais.rr import gastos` e, em `Coletor.etapas`,
`lista += gastos.etapas(self)`; as amostras de contrato entram em `CONTRATOS`. Os módulos `legado*.py` devolvem os arquivos antigos de
`dados/estaduais/RR/`.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.rr import comum, legislativo


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [
        {"nome": "estadual_rr_deputados", "fonte": comum.LISTA_DEPUTADOS, "buscar": None, "html": legislativo.conferir_deputados},
    ]

    def etapas(self):
        lista = list(legislativo.etapas(self))
        # gastos: lista += gastos.etapas(self)
        return lista
