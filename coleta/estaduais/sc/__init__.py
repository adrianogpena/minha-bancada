"""Assembleia Legislativa de Santa Catarina (Alesc), fora do SAPL.

Duas partes: `legislativo` (deputados, presença em sessões, proposições e movimentos) e `gastos` (remuneração, cota dos gabinetes, diárias, gabinete, contratos e atas do
órgão, regras da cota); `comum` guarda o que as duas dividem. Fonte: portal da transparência e e-Legis da Alesc, página de regulamentação interna e os eleitos de 2022
do TSE. Os módulos `legado_legislativo.py` e `legado_gastos.py` devolvem os arquivos antigos de `dados/estaduais/SC/`.

Etapas: `deputados`, `presença`, `proposições`, `movimentos das proposições`, `gabinetes e diárias`, `remuneração`, `gabinete`, `contratos do órgão` e `regras da cota`.
Incremental: anos encerrados (anteriores ao passado, já lidos) nunca são relidos; remuneração lê os meses que faltam e os dois mais recentes; presença só lê as sessões
ainda não guardadas; proposições leem desde a coleta anterior e, um ano por coleta, de novo por inteiro a cada `RENOVAR_COMPLETA_DIAS`; movimentos leem as proposições
nunca lidas e, no ano corrente, de 14 a 27 dias depois da última leitura (até `MAX_MOVIMENTOS` por execução); gabinete só é relido a cada 7 dias.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.sc import comum, gastos, legislativo


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [*legislativo.CONTRATOS_LEGISLATIVO, *gastos.CONTRATOS_GASTOS]

    def etapas(self):
        return [*legislativo.etapas(self), *gastos.etapas(self)]
