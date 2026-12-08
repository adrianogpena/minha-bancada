"""Assembleia Legislativa do Ceará (Alece), fora do SAPL.

O pacote tem duas partes: `legislativo` (deputados, votações nominais, proposições com a tramitação que a página traz) e, a cargo do grupo de gastos,
verba de desempenho parlamentar, remuneração, diárias, gabinete, contratos e atas do órgão e regras da verba. `comum` guarda o que as duas dividem. Os
módulos `legado*.py` devolvem os arquivos antigos de `dados/estaduais/CE/`.

Para acrescentar a parte de gastos: `from coleta.estaduais.ce import gastos` e, em `Coletor.etapas`, `lista += gastos.etapas(self)` no lugar do
comentário (antes da etapa `concluir`, que tem de ser a última); as amostras de contrato entram em `CONTRATOS`. A de gastos lê os deputados com
`comum.deputados(self)` e liga nomes com `self.ligar(nomes, comum.deputados(self))`.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.ce import comum, legislativo


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [*legislativo.CONTRATOS_LEGISLATIVO]   # gastos: acrescente aqui os contratos de verba, remuneração, diárias, órgão e gabinete

    def concluir(self) -> None:
        """Última etapa: a releitura completa só vale como feita se nenhuma etapa avisou falha."""
        if self.completa and not self.avisos:
            self.marcar_completa()

    def etapas(self):
        lista = list(legislativo.etapas(self))
        # gastos: lista += gastos.etapas(self)
        lista.append(("concluir", self.concluir))
        return lista
