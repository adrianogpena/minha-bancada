"""Assembleia Legislativa do Paraná (ALEP), fora do SAPL.

O pacote tem duas partes: `legislativo` (deputados, presença, proposições, normas, votações nominais, pautas e atas) e `gastos` (diárias,
remuneração, gabinete, contratos e atas do órgão, regras do ressarcimento e aviso de fontes que passam a ter dados). `comum` guarda o que as duas dividem (constantes,
`deputados(coletor)`, `pegar_json`, `ColetaArquivo`). Os módulos `legado*.py` devolvem os arquivos antigos de `dados/estaduais/PR/`.

A gastos lê os deputados com `comum.deputados(self)` (gravados pela etapa `deputados`, que roda antes) e a etapa `concluir` tem de ser a última.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.pr import comum, gastos, legislativo


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    RENOVAR_COMPLETA_DIAS = comum.RENOVAR_COMPLETA_DIAS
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
