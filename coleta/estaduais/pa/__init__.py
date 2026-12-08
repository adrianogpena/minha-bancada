"""Assembleia Legislativa do Pará (ALEPA), fora do SAPL.

O pacote tem duas partes: `legislativo` (deputados, presença, votações nominais, pautas e atas, normas) e `gastos` (verba indenizatória e de
gabinete, diárias, servidores de gabinete, remuneração, contratos e licitações do órgão). `comum` guarda o que as duas dividem. Os módulos `legado*.py`
devolvem os arquivos antigos de `dados/estaduais/PA/`.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.pa import comum, gastos, legislativo


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [*legislativo.CONTRATOS_LEGISLATIVO, *gastos.CONTRATOS_GASTOS]

    def concluir(self) -> None:
        """Última etapa: a releitura completa só vale como feita se nenhuma etapa avisou falha."""
        if self.completa and not self.avisos:
            self.marcar_completa()

    def etapas(self):
        lista = list(legislativo.etapas(self))
        lista += gastos.etapas(self)
        lista.append(("concluir", self.concluir))
        return lista
