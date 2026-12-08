"""Assembleia Legislativa do Pará (ALEPA), fora do SAPL.

O pacote tem duas partes: `legislativo` (deputados, presença, votações nominais, pautas e atas, normas) e, a cargo do grupo de gastos, verba
indenizatória, diárias, gabinete, remuneração, contratos e licitações do órgão. `comum` guarda o que as duas dividem. Os módulos `legado*.py`
devolvem os arquivos antigos de `dados/estaduais/PA/`.

Para acrescentar a parte de gastos: `from coleta.estaduais.pa import gastos` e, em `Coletor.etapas`, `lista += gastos.etapas(self)` no lugar do
comentário (antes da etapa `concluir`, que tem de ser a última); as amostras de contrato entram em `CONTRATOS`. A gastos lê os deputados com
`comum.deputados(self)` e liga nomes com `self.ligar(nomes, comum.deputados(self))`.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.pa import comum, legislativo


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [*legislativo.CONTRATOS_LEGISLATIVO]   # gastos: acrescente aqui os contratos de verba, diárias, gabinete, remuneração e órgão

    def concluir(self) -> None:
        """Última etapa: a releitura completa só vale como feita se nenhuma etapa avisou falha."""
        if self.completa and not self.avisos:
            self.marcar_completa()

    def etapas(self):
        lista = list(legislativo.etapas(self))
        # gastos: lista += gastos.etapas(self)
        lista.append(("concluir", self.concluir))
        return lista
