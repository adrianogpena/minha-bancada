"""Câmara Legislativa do Distrito Federal (CLDF), fora do SAPL.

Duas partes: `legislativo` (deputados distritais e proposições do PLE) e `gastos` (verbas indenizatórias, gabinete, contratos e atas do órgão, licitações);
`comum` guarda o que as duas dividem. Fonte: CKAN `https://dados.cl.df.gov.br`, API pública do PLE `https://ple.cl.df.gov.br` e os eleitos de 2022 do TSE. Os módulos
`legado_legislativo.py` e `legado_gastos.py` devolvem os arquivos antigos de `dados/estaduais/DF/`.

Etapas: `deputados`, `verbas`, `gabinete`, `contratos do órgão`, `licitações`, `proposições` e `concluir`. Leitura incremental: verbas, gabinete, contratos e licitações só
baixam o recurso do CKAN quando o `last_modified` mudou (ou na leitura completa, a cada 14 dias); ano encerrado (anterior ao passado, já lido) nunca é relido; as
proposições do ano corrente e do passado são lidas por inteiro a cada coleta (a API não filtra por data de alteração).
"""

from coleta.base import Coletor as Base
from coleta.estaduais.df import comum, gastos, legislativo


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [*legislativo.CONTRATOS_LEGISLATIVO, *gastos.CONTRATOS_GASTOS]

    def concluir(self) -> None:
        """Última etapa: a releitura completa só vale como feita se nenhuma etapa avisou falha."""
        if self.completa and not self.avisos:
            self.marcar_completa()

    def etapas(self):
        deputados, proposicoes = legislativo.etapas(self)
        return [deputados, *gastos.etapas(self), proposicoes, ("concluir", self.concluir)]
