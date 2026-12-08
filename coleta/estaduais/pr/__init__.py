"""Assembleia Legislativa do Paraná (ALEP), fora do SAPL.

O pacote tem duas partes: `legislativo` (deputados, presença, proposições, normas, votações nominais, pautas e atas) e, a cargo do grupo de
gastos, remuneração, diárias, gabinete, contratos e atas do órgão e regras do ressarcimento. `comum` guarda o que as duas dividem (constantes,
`deputados(coletor)`, `pegar_json`, `ColetaArquivo`). Os módulos `legado*.py` devolvem os arquivos antigos de `dados/estaduais/PR/`.

Para acrescentar a parte de gastos: `from coleta.estaduais.pr import gastos` e, em `Coletor.etapas`, `lista += gastos.etapas(self)` no lugar do
comentário (antes da etapa `concluir`, que tem de ser a última); `etapas(coletor)` devolve `[(rótulo, função sem argumentos)]`. Os contratos da
gastos entram em `CONTRATOS`. A gastos lê os deputados com `comum.deputados(self)` e liga nomes com `self.ligar(sorted(nomes), comum.deputados(self), uf=comum.UF)`.
Quem tem ano por etapa pode usar `legislativo.por_ano(coletor, rótulo, função)` e `legislativo.encerrado(coletor, arquivo, ano)`.
Ainda da gastos: `avisar_publicados` (endpoints ressarcimento, passagens e estoque que vinham vazios) do coletor antigo.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.pr import comum, legislativo


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    RENOVAR_COMPLETA_DIAS = comum.RENOVAR_COMPLETA_DIAS
    CONTRATOS = [*legislativo.CONTRATOS_LEGISLATIVO]   # gastos: acrescente aqui os contratos da parte de gastos

    def concluir(self) -> None:
        """Última etapa: a releitura completa só vale como feita se nenhuma etapa avisou falha."""
        if self.completa and not self.avisos:
            self.marcar_completa()

    def etapas(self):
        lista = list(legislativo.etapas(self))
        # gastos: lista += gastos.etapas(self)
        lista.append(("concluir", self.concluir))
        return lista
