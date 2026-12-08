"""Gastos da Assembleia de RN.

O coletor antigo (`scripts/coletar_estadual_rn.py`) não coletava verba, diárias, remuneração, servidores, gabinete, licitações nem emendas: o portal
(https://transparencia.al.rn.leg.br/verbas) só responde com um token embutido no código do site, que não foi usado. Os contratos e atas do órgão
no PNCP (`orgao_<ano>.json`) ficaram na parte legislativa (`legislativo.py`). Esta mixin existe para receber as etapas de gastos quando houver fonte aberta.
"""


class Gastos:
    CONTRATOS_GASTOS: list = []

    def etapas_gastos(self) -> list:
        return []
