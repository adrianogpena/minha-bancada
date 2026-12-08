"""Assembleia Legislativa de Sergipe (Alese), fora do SAPL.

Duas partes: `legislativo` (deputados) e `gastos` (ressarcimento, folha dos deputados, gabinete, contratos e atas do órgão e PNCP); `comum` guarda o que as duas
dividem. Fonte: portal `https://al.se.leg.br` (WordPress + Download Manager, PDFs lidos com `pypdf`), PNCP e os eleitos de 2022 do TSE. O host só responde dentro do
Brasil (`brasil: true` em `fontes/estaduais-se.yaml`). Os módulos `legado_legislativo.py` e `legado_gastos.py` devolvem os arquivos antigos de `dados/estaduais/SE/`.

Etapas: `deputados`, `ressarcimento`, `remuneração e gabinete`, `contratos do órgão`, `contratos no PNCP` e `concluir`. Leitura incremental: um PDF por mês só é lido
uma vez (a coleta do ano guarda os ids lidos); na leitura completa, a cada 14 dias, voltam a ser lidos os dois meses mais recentes; ano encerrado (anterior ao passado,
já lido) nunca é relido; os contratos do órgão só são regravados quando a data de modificação da página muda.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.se import comum, gastos, legislativo


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [*legislativo.CONTRATOS_LEGISLATIVO, *gastos.CONTRATOS_GASTOS]

    def concluir(self) -> None:
        """Última etapa: a releitura completa só vale como feita se nenhuma etapa avisou falha."""
        if self.completa and not self.avisos:
            self.marcar_completa()

    def etapas(self):
        return [*legislativo.etapas(self), *gastos.etapas(self), ("concluir", self.concluir)]
