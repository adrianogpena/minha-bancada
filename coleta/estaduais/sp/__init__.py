"""Assembleia Legislativa de São Paulo (Alesp), fora do SAPL.

O pacote tem duas partes: `legislativo` (deputados, proposições, presença, normas com autoria, pautas e atas) e, a cargo do grupo de gastos, verba
de gabinete, subsídio (folha), contratos e atas de registro de preço do órgão e as regras da verba. `comum` guarda o que as duas dividem. Os módulos
`legado*.py` devolvem os arquivos antigos de `dados/estaduais/SP/`.

Para acrescentar a parte de gastos: `from coleta.estaduais.sp import gastos` e, em `Coletor.etapas`, `lista += gastos.etapas(self)` no lugar do
comentário (antes da etapa `concluir`, que tem de ser a última); as amostras de contrato entram em `CONTRATOS`. A gastos lê os deputados com
`comum.deputados(self)` (matrícula em `id`, `idAutor`), liga nomes com `self.ligar(nomes, comum.deputados(self))` e, depois de ligar os nomes civis da
folha, grava-os com `comum.atribuir_nome_civil(self, ligados)`. A etapa de remuneração pode rodar depois de `deputados`: ela preserva o nome civil já gravado.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.sp import comum, legislativo


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [*legislativo.CONTRATOS_LEGISLATIVO]   # gastos: acrescente aqui os contratos de verba, folha, contratos do órgão e regras

    def concluir(self) -> None:
        """Última etapa: a releitura completa só vale como feita se nenhuma etapa avisou falha."""
        if self.completa and not self.avisos:
            self.marcar_completa()

    def etapas(self):
        lista = list(legislativo.etapas(self))
        # gastos: lista += gastos.etapas(self)
        lista.append(("concluir", self.concluir))
        return lista
