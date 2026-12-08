"""Assembleia Legislativa de São Paulo (Alesp), fora do SAPL.

O pacote tem duas partes: `legislativo` (deputados, proposições, presença, normas com autoria, pautas e atas) e `gastos` (subsídio pela folha, verba de
gabinete, contratos e atas de registro de preço do órgão e regras da verba). `comum` guarda o que as duas dividem. Os módulos `legado_legislativo.py` e
`legado_gastos.py` devolvem os arquivos antigos de `dados/estaduais/SP/`.

Etapas: `deputados`, `proposições`, `normas com autoria`, `pautas e atas`, `presença`, `remuneração`, `verba`, `contratos e atas de registro de preço`,
`regras da verba` e `concluir`. Incremental nos gastos: remuneração lê só os meses que faltam e o mais recente; verba, só os anos não encerrados; contratos, a
página inteira e o detalhe do que é novo, mudou ou está devido (de 14 a 27 dias, escalonado). A remuneração liga o nome civil da folha ao deputado e o grava no
`Parlamentar` (`comum.atribuir_nome_civil`).
"""

from coleta.base import Coletor as Base
from coleta.estaduais.sp import comum, gastos, legislativo


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [*legislativo.CONTRATOS_LEGISLATIVO, *gastos.CONTRATOS_GASTOS]

    def concluir(self) -> None:
        """Última etapa: a releitura completa só vale como feita se nenhuma etapa avisou falha."""
        if self.completa and not self.avisos:
            self.marcar_completa()

    def etapas(self):
        lista = [*legislativo.etapas(self), *gastos.etapas(self)]
        lista.append(("concluir", self.concluir))
        return lista
