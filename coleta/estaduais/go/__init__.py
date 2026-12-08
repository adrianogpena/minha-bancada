"""Assembleia Legislativa de Goiás (Alego).

Duas partes: `legislativo` (deputados, votações nominais e requerimentos) e `gastos` (verba indenizatória, remuneração, diárias, contratos e atas do órgão,
regras da CEAP); `comum` guarda o que as duas dividem. Fonte: portal e API pública da Transparência da Alego (host só responde a IP do Brasil).
Os módulos `legado_legislativo.py` e `legado_gastos.py` devolvem os arquivos antigos de `dados/estaduais/GO/`.

Etapas: `deputados`, `votações`, `requerimentos`, `verbas`, `remuneração`, `diárias`, `contratos e atas`, `regras da CEAP` e `concluir`. Incremental: verbas e
remuneração leem os meses que faltam e os dois últimos; votações, só o ano passado e o corrente; diárias, só o ano corrente; requerimentos, nada depois de lidos;
contratos e atas são lidos inteiros. A releitura completa (a cada `RENOVAR_COMPLETA_DIAS`) refaz todos os meses e os anos ainda abertos.
"""

from coleta.base import Coletor as Base
from coleta.estaduais.go import comum, gastos, legislativo


class Coletor(Base):
    CHAVE = comum.CHAVE
    UF = comum.UF
    CONTRATOS = [*legislativo.CONTRATOS_LEGISLATIVO, *gastos.CONTRATOS_GASTOS]

    def concluir(self) -> None:
        """Última etapa: a releitura completa só vale como feita se nenhuma etapa falhou (aviso da base, "<chave>: <etapa>: erro"); aviso de dado não conta."""
        if self.completa and not any(a.startswith(f"{self.CHAVE}:") for a in self.avisos):
            self.marcar_completa()

    def etapas(self):
        return [*legislativo.etapas(self), *gastos.etapas(self), ("concluir", self.concluir)]
