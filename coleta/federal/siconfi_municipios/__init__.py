"""Despesa da Câmara Municipal de cada município a partir da DCA do SICONFI (Tesouro Nacional).

Fonte: Declaração de Contas Anuais, Anexo I-E (despesa por função), da prefeitura (id_ente = código IBGE do município), sem chave:
https://apidatalake.tesouro.gov.br/ords/siconfi/tt/dca. A subfunção 01.031 (Ação Legislativa) é a Câmara Municipal. Uma consulta por município
(~5.570, cerca de 2,5 s cada), então o coletor guarda o que já leu, trabalha só no último ano com DCA publicada e respeita o prazo do job: as
consultas que faltam ficam para o dia seguinte. Município sem DCA no ano é consultado de novo só depois de RETENTAR_DIAS. Uma etapa por UF.

Grava `Despesa` (casa "Câmara Municipal", tipo "outro", categoria "Ação Legislativa (DCA)") no fonte `siconfi-municipios.siconfi_dca_municipios`,
um por município e ano (`id_fonte` = código IBGE de 7 dígitos): `valor` = despesa liquidada; `detalhes`: uf, empenhada, paga, populacao, coletadoEm
e, para o município que não entregou a DCA do ano, só `semDca` (dia da consulta) e `uf`. `url` é a consulta que a pessoa abre para conferir.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from coleta.base import RAIZ, PrazoEsgotado
from coleta.base import Coletor as Base
from coleta.federal.siconfi import UFS, paginar, resumir_legislativa, url_dca_ente
from nucleo.esquemas import Despesa

FONTE_ID = "siconfi-municipios.siconfi_dca_municipios"
MUNICIPIOS_IBGE = RAIZ / "gerar" / "estaticos" / "municipios_ibge.json"
SAO_PAULO = 3550308   # município usado para descobrir o último ano com DCA publicada
ANOS_TENTADOS = 3
RETENTAR_DIAS = 30
SIMULTANEAS = 4


def registro(ibge: str, ano: int, uf: str, dados: dict, coletado_em: str | None) -> Despesa:
    """`dados` é o item antigo: {empenhada, liquidada, paga, populacao, fonte} ou {semDca: "AAAA-MM-DD"}."""
    detalhes = {"uf": uf, "empenhada": dados.get("empenhada"), "paga": dados.get("paga"), "populacao": dados.get("populacao"), "semDca": dados.get("semDca"),
                "coletadoEm": coletado_em}
    return Despesa(fonte_id=FONTE_ID, id_fonte=ibge, url=dados.get("fonte") or url_dca_ente(ibge, ano), casa="Câmara Municipal", tipo="outro", ano=ano,
                   categoria="Ação Legislativa (DCA)", valor=dados.get("liquidada"), detalhes={k: v for k, v in detalhes.items() if v is not None})


def a_consultar(codigos: list[str], guardados: dict, hoje: date) -> list[str]:
    """Códigos sem registro ou com `semDca` de RETENTAR_DIAS dias atrás ou mais (`guardados`: {ibge: Despesa})."""
    def velho(r: Despesa) -> bool:
        return "semDca" in r.detalhes and (hoje - date.fromisoformat(r.detalhes["semDca"])).days >= RETENTAR_DIAS
    return [c for c in codigos if c not in guardados or velho(guardados[c])]


class Coletor(Base):
    CHAVE = "siconfi-municipios"
    CONTRATOS = [{"nome": "siconfi_dca_municipios", "fonte": url_dca_ente(SAO_PAULO, 2024, limit=1), "buscar": None,
                  "usados": ["items[].cod_conta", "items[].conta", "items[].coluna", "items[].valor", "items[].populacao", "hasMore"]}]
    municipios_ibge = MUNICIPIOS_IBGE

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.ufs = list(UFS)
        self.ano: int | None = None

    def etapas(self):
        return [(uf, lambda uf=uf: self.coletar_uf_do_arquivo(uf)) for uf in self.ufs]

    def buscar(self, endereco: str) -> dict:
        return self.json(endereco, timeout=60)

    def despesa_camara(self, ibge: int | str, ano: int) -> dict:
        """Ação Legislativa do município no ano, ou vazio se a prefeitura não entregou a DCA."""
        self.checar_prazo()
        fonte = url_dca_ente(ibge, ano)
        itens = paginar(self.buscar, lambda limit, offset: url_dca_ente(ibge, ano, limit=limit, offset=offset))
        acao = resumir_legislativa(itens, fonte).get("acaoLegislativa")
        if not acao:
            return {}
        populacao = next((i["populacao"] for i in itens if i.get("populacao")), None)
        return {**acao, **({"populacao": populacao} if populacao else {}), "fonte": fonte}

    def ultimo_ano(self) -> int | None:
        for ano in range(self.hoje.year - 1, self.hoje.year - 1 - ANOS_TENTADOS, -1):
            if self.despesa_camara(SAO_PAULO, ano):
                return ano
        return None

    def codigos_da_uf(self, uf: str) -> list[str]:
        todos = sorted(set(json.loads(self.municipios_ibge.read_text(encoding="utf-8")).values()))
        return [c for c in todos if c[:2] == str(UFS[uf])]

    def coletar_uf_do_arquivo(self, uf: str) -> None:
        if self.ano is None:
            self.ano = self.ultimo_ano()
        if self.ano is None:
            self.avisar("SICONFI municípios: nenhuma DCA recente encontrada")
            return
        self.coletar_uf(uf, self.codigos_da_uf(uf), self.ano)

    def coletar_uf(self, uf: str, codigos: list[str], ano: int) -> None:
        todos = list(self.armazem.ler_modelos(self.CHAVE, Despesa, ano))
        outras_ufs = [r for r in todos if r.detalhes.get("uf") != uf]
        guardados = {r.id_fonte: r for r in todos if r.detalhes.get("uf") == uf}
        faltam = a_consultar(codigos, guardados, self.hoje)
        coletado_em = self.hoje.isoformat()

        def ler_um(cod: str):
            try:
                return cod, self.despesa_camara(cod, ano) or {"semDca": coletado_em}
            except PrazoEsgotado:
                return cod, None

        try:
            with ThreadPoolExecutor(SIMULTANEAS) as pool:
                for cod, dados in pool.map(ler_um, faltam):
                    if dados is not None:
                        guardados[cod] = registro(cod, ano, uf, dados, coletado_em)
        finally:
            self.substituir("despesa", ano, outras_ufs + list(guardados.values()))
        self.checar_prazo()
