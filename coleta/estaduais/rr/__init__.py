"""Assembleia Legislativa de Roraima (ALE-RR), fora do SAPL.

Duas partes: `legislativo` (deputados) e `gastos` (verbas, diárias, gabinete, contratos e licitações do órgão e PNCP); `comum` guarda o que as duas dividem.
Fonte: site `https://al.rr.leg.br`, portal da transparência (listas de arquivos do plugin WP Display Files, lidas por POST) e PNCP; o host só responde dentro do
Brasil (`brasil: true` em `fontes/estaduais-rr.yaml`). Os módulos `legado_legislativo.py` e `legado_gastos.py` devolvem os arquivos antigos de `dados/estaduais/RR/`.

Etapas: `deputados`, `verbas`, `diárias`, `gabinete`, `contratos do órgão`, `licitações e contratações diretas`, `contratos no PNCP` e `concluir`. Leitura incremental:
ano encerrado (anterior ao passado, já lido) nunca é relido; mês já lido só volta a ser lido nos três meses mais recentes e na leitura completa, a cada 14 dias.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.rr import comum, gastos, legislativo


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [
        {"nome": "estadual_rr_deputados", "fonte": comum.LISTA_DEPUTADOS, "buscar": None, "html": legislativo.conferir_deputados},
        *gastos.CONTRATOS_GASTOS,
    ]

    def etapas(self):
        lista = list(legislativo.etapas(self))
        lista += gastos.etapas(self)
        return lista
