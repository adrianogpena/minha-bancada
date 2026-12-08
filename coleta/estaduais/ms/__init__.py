"""Assembleia Legislativa de Mato Grosso do Sul (ALEMS), fora do SAPL.

Duas partes: `legislativo` (deputados, pautas e ordem do dia, atas das sessões) e `gastos` (CEAP, diárias, remuneração, contratos e atas do órgão, regras da verba);
`comum` guarda o que as duas dividem. Fontes: portal da Transparência `https://transparencia2.al.ms.gov.br`, portal antigo `https://www.transparencia.al.ms.gov.br`,
as páginas `https://al.ms.gov.br/Pauta` e `/Ordemdodia` e os eleitos de 2022 do TSE. Os módulos `legado_legislativo.py` e `legado_gastos.py` devolvem os arquivos
antigos de `dados/estaduais/MS/`.

Etapas: `deputados`, `pautas`, `atas`, `verbas`, `diárias`, `remuneração`, `órgão`, `regras da verba` e `concluir`. Leitura incremental: ano encerrado (anterior ao
passado, já lido) nunca é relido; a CEAP não relê ano anterior ao corrente; a remuneração só lê PDF novo (na releitura completa, a cada 14 dias, relê os dois últimos
meses); as atas só leem pasta de mês nova ou dos dois últimos meses; o órgão relê cada processo uma vez a cada 7 a 14 dias; as pautas são o instantâneo do dia e se
juntam ao que já foi guardado.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.ms import comum, gastos, legislativo


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [*gastos.CONTRATOS_CEAP, *legislativo.CONTRATOS_LEGISLATIVO, *gastos.CONTRATOS_FOLHA]

    def concluir(self) -> None:
        """Última etapa: a releitura completa só vale como feita se nenhuma etapa falhou (aviso da base, "<chave>: <etapa>: erro"); aviso de dado não conta."""
        if self.completa and not any(a.startswith(f"{self.CHAVE}:") for a in self.avisos):
            self.marcar_completa()

    def etapas(self):
        deputados, pautas, atas = legislativo.etapas(self)
        verbas, diarias, remuneracao, orgao, regras = gastos.etapas(self)
        return [deputados, verbas, diarias, pautas, atas, remuneracao, orgao, regras, ("concluir", self.concluir)]
