"""Assembleia Legislativa de Mato Grosso (ALMT), fora do SAPL.

Duas partes: `legislativo` (deputados) e `gastos` (remuneração, diárias, gabinete, contratos e atas de registro de preço do órgão, regras das diárias);
`comum` guarda o que as duas dividem. Fonte: API do Portal da Transparência da ALMT (eloweb, `coleta.adaptadores.eloweb`; host só responde a IP do Brasil).
Os módulos `legado_legislativo.py` e `legado_gastos.py` devolvem os arquivos antigos de `dados/estaduais/MT/`.

Etapas: `deputados`, `remuneração`, `diárias`, `gabinete`, `contratos do órgão`, `regras das diárias` e `concluir`. Só os contratos têm leitura incremental
(ver `gastos.py`); o resto relê o que está aberto.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.mt import comum, gastos, legislativo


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
