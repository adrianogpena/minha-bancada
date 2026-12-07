"""Despesa com pessoal e limites da LRF de cada estado e do DF, por Poder, a partir do SICONFI (Tesouro Nacional).

Fonte: Relatório de Gestão Fiscal (RGF), Anexo 01, da API de dados abertos do Tesouro (https://apidatalake.tesouro.gov.br/ords/siconfi/tt/rgf),
sem chave. Para cada UF e ano:
  - Poder Legislativo (`co_poder=L`): uma linha por instituição (Assembleia ou Câmara Legislativa e, quando entrega o próprio RGF, o Tribunal de Contas);
  - Poder Executivo (`co_poder=E`): o Governo do Estado.
Vale o último período publicado do ano (3.º quadrimestre; se ainda não saiu, o 2.º ou o 1.º). Valores em reais; `pct*` é % da receita corrente
líquida ajustada. É dado da instituição, não de cada deputado.

Despesa total da função Legislativa: Declaração de Contas Anuais (DCA), Anexo I-E (despesa por função), do Governo do Estado. Publicada depois
do fim do ano, então o ano corrente não tem. A subfunção 01.031 (Ação Legislativa) é a Assembleia; 01.032 (Controle Externo) é o Tribunal de
Contas. Dividida pelas cadeiras dá o custo por parlamentar.

Grava `Despesa` (tipo "outro"):
  - `siconfi.siconfi_rgf`: uma por UF, ano, Poder e instituição; `casa` = instituição, `valor` = dtp (despesa total com pessoal); `detalhes`: uf, poder,
    periodicidade ("Q"|"S"), periodo, despesaBruta, despesaLiquida, rcl, rclAjustada, pctDtp, limiteMaximo, pctLimiteMaximo, limitePrudencial,
    limiteAlerta, coletadoEm;
  - `siconfi.siconfi_dca`: uma por UF e ano; `detalhes`: uf, legislativa|acaoLegislativa|controleExterno {empenhada, liquidada, paga}, coletadoEm.
`url` é a consulta que a pessoa abre para conferir.

Anos encerrados (anterior ao passado, com a DCA da UF já gravada) não são baixados de novo. Uma etapa por UF: a que falha não derruba as outras.
"""

from urllib.parse import urlencode

from coleta.base import Coletor as Base
from nucleo.esquemas import Despesa

BASE = "https://apidatalake.tesouro.gov.br/ords/siconfi/tt/rgf"
BASE_DCA = "https://apidatalake.tesouro.gov.br/ords/siconfi/tt/dca"
FONTE_ID = "siconfi.siconfi_rgf"
FONTE_ID_DCA = "siconfi.siconfi_dca"
ANO_INICIAL = 2023
PAGINA = 5000
# id_ente do SICONFI para estado e DF é o código IBGE da UF
UFS = {"RO": 11, "AC": 12, "AM": 13, "RR": 14, "PA": 15, "AP": 16, "TO": 17, "MA": 21, "PI": 22, "CE": 23, "RN": 24,
       "PB": 25, "PE": 26, "AL": 27, "SE": 28, "BA": 29, "MG": 31, "ES": 32, "RJ": 33, "SP": 35, "PR": 41, "SC": 42,
       "RS": 43, "MS": 50, "MT": 51, "GO": 52, "DF": 53}
# conta da DCA (começo do rótulo) -> campo; coluna -> campo
FUNCOES = {"01 -": "legislativa", "01.031 -": "acaoLegislativa", "01.032 -": "controleExterno"}
COLUNAS_DCA = {"Despesas Empenhadas": "empenhada", "Despesas Liquidadas": "liquidada", "Despesas Pagas": "paga"}
PODERES = ("L", "E")
# (periodicidade, períodos do mais novo ao mais antigo); o RGF é quadrimestral, semestral só para quem optou
PERIODOS = (("Q", (3, 2, 1)), ("S", (2, 1)))
# conta do SICONFI -> (coluna, campo). A coluna "TOTAL (ÚLTIMOS 12 MESES)" começa assim em todos os anos.
TOTAL = "TOTAL (ÚLTIMOS 12 MESES)"
CAMPOS = {
    ("DespesaComPessoalBruta", TOTAL): "despesaBruta",
    ("DespesaComPessoalLiquida", TOTAL): "despesaLiquida",
    ("ReceitaCorrenteLiquidaLimiteLegal", "Valor"): "rcl",
    ("ReceitaCorrenteLiquidaAjustada", "Valor"): "rclAjustada",
    ("DespesaComPessoalTotal", "Valor"): "dtp",
    ("DespesaComPessoalTotal", "% sobre a RCL Ajustada"): "pctDtp",
    ("LimiteMaximoDespesaComPessoalTotal", "Valor"): "limiteMaximo",
    ("LimiteMaximoDespesaComPessoalTotal", "% sobre a RCL Ajustada"): "pctLimiteMaximo",
    ("LimitePrudencialDespesaComPessoalTotal", "Valor"): "limitePrudencial",
    ("LimiteDeAlertaDespesaComPessoalTotal", "Valor"): "limiteAlerta",
}
DETALHES_RGF = ("despesaBruta", "despesaLiquida", "rcl", "rclAjustada", "pctDtp", "limiteMaximo", "pctLimiteMaximo", "limitePrudencial", "limiteAlerta")


def url(uf: str, ano: int, periodicidade: str, periodo: int, poder: str, **extra) -> str:
    """Endereço da consulta (também é o link que a pessoa abre para conferir)."""
    params = dict(an_exercicio=ano, in_periodicidade=periodicidade, nr_periodo=periodo, co_tipo_demonstrativo="RGF",
                  no_anexo="RGF-Anexo 01", co_esfera="E", co_poder=poder, id_ente=UFS[uf], **extra)
    return f"{BASE}?{urlencode(params)}"


def url_dca_ente(id_ente: int | str, ano: int, **extra) -> str:
    params = dict(an_exercicio=ano, no_anexo="DCA-Anexo I-E", id_ente=id_ente, **extra)
    return f"{BASE_DCA}?{urlencode(params)}"


def url_dca(uf: str, ano: int, **extra) -> str:
    return url_dca_ente(UFS[uf], ano, **extra)


def paginar(buscar, endereco) -> list[dict]:
    """Junta as páginas; `endereco(limit, offset)` monta a consulta de cada uma e `buscar(url)` devolve o JSON dela."""
    itens, offset = [], 0
    while True:
        corpo = buscar(endereco(PAGINA, offset))
        itens += corpo.get("items") or []
        if not corpo.get("hasMore"):
            return itens
        offset += PAGINA


def resumir_legislativa(itens: list[dict], fonte: str) -> dict:
    """Despesa da função Legislativa e das subfunções 031 e 032; vazio se a DCA do ano não trouxe a função."""
    saida: dict = {}
    for i in itens:
        if i.get("cod_conta") != "TotalDespesas" or i.get("valor") is None:
            continue
        coluna = COLUNAS_DCA.get((i.get("coluna") or "").strip())
        funcao = next((c for p, c in FUNCOES.items() if (i.get("conta") or "").startswith(p)), None)
        if coluna and funcao:
            saida.setdefault(funcao, {})[coluna] = float(i["valor"])
    return {"fonte": fonte, **saida} if saida else {}


def resumir(itens: list[dict], fonte: str) -> list[dict]:
    """Uma linha por instituição, com só as contas de CAMPOS (coluna que não é o total dos 12 meses é ignorada)."""
    por_instituicao: dict[str, dict] = {}
    for i in itens:
        coluna = (i.get("coluna") or "").strip()
        coluna = TOTAL if coluna.startswith(TOTAL) else coluna
        campo = CAMPOS.get((i.get("cod_conta"), coluna))
        if campo is None or i.get("valor") is None:
            continue
        linha = por_instituicao.setdefault(i["instituicao"], {"poder": i["co_poder"], "instituicao": i["instituicao"], "fonte": fonte})
        linha[campo] = float(i["valor"])
    return [lin for lin in sorted(por_instituicao.values(), key=lambda lin: lin["instituicao"]) if "dtp" in lin or "despesaBruta" in lin]


def registro_poder(uf: str, ano: int, lin: dict, coletado_em: str | None) -> Despesa:
    detalhes = {"uf": uf, "poder": lin["poder"], "periodicidade": lin.get("periodicidade"), "periodo": lin.get("periodo"),
                **{k: lin[k] for k in DETALHES_RGF if k in lin}, "coletadoEm": coletado_em}
    return Despesa(fonte_id=FONTE_ID, id_fonte=f"{uf}|{ano}|{lin['poder']}|{lin['instituicao']}", url=lin["fonte"], casa=lin["instituicao"],
                   tipo="outro", ano=ano, categoria="Despesa com pessoal (RGF)", valor=lin.get("dtp"),
                   detalhes={k: v for k, v in detalhes.items() if v is not None})


def registro_legislativa(uf: str, ano: int, leg: dict, coletado_em: str | None) -> Despesa:
    detalhes = {"uf": uf, **{k: v for k, v in leg.items() if k != "fonte"}, "coletadoEm": coletado_em}
    return Despesa(fonte_id=FONTE_ID_DCA, id_fonte=f"{uf}|{ano}", url=leg["fonte"], casa="Poder Legislativo", tipo="outro", ano=ano,
                   categoria="Função Legislativa (DCA)", detalhes={k: v for k, v in detalhes.items() if v is not None})


class Coletor(Base):
    CHAVE = "siconfi"
    CONTRATOS = [
        {"nome": "siconfi_rgf", "fonte": url("AP", 2025, "Q", 3, "L", limit=1), "buscar": None,
         "usados": ["items[].instituicao", "items[].co_poder", "items[].cod_conta", "items[].coluna", "items[].valor", "hasMore"]},
        {"nome": "siconfi_dca", "fonte": url_dca("SP", 2024, limit=1), "buscar": None,
         "usados": ["items[].cod_conta", "items[].conta", "items[].coluna", "items[].valor", "hasMore"]}]

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.ufs = list(UFS)

    def etapas(self):
        return [(uf, lambda uf=uf: self.coletar_uf(uf)) for uf in self.ufs]

    def buscar(self, endereco: str) -> dict:
        return self.json(endereco, timeout=60)

    def baixar(self, uf: str, ano: int, periodicidade: str, periodo: int, poder: str) -> list[dict]:
        return paginar(self.buscar, lambda limit, offset: url(uf, ano, periodicidade, periodo, poder, limit=limit, offset=offset))

    def ano_do_poder(self, uf: str, ano: int, poder: str) -> list[dict]:
        """Linhas do último período publicado do ano para o Poder (cada uma leva `periodicidade` e `periodo`)."""
        for periodicidade, periodos in PERIODOS:
            for periodo in periodos:
                linhas = resumir(self.baixar(uf, ano, periodicidade, periodo, poder), url(uf, ano, periodicidade, periodo, poder))
                if linhas:
                    return [{**lin, "periodicidade": periodicidade, "periodo": periodo} for lin in linhas]
        return []

    def _tem_dca(self, uf: str, ano: int) -> bool:
        return any(d["fonte_id"] == FONTE_ID_DCA and d.get("detalhes", {}).get("uf") == uf for d in self.armazem.ler(self.CHAVE, "despesa", ano))

    def _trocar(self, uf: str, ano: int, novos: list[Despesa]) -> None:
        outros = [r for r in self.armazem.ler_modelos(self.CHAVE, Despesa, ano) if r.detalhes.get("uf") != uf]
        self.substituir("despesa", ano, outros + novos)

    def coletar_uf(self, uf: str) -> None:
        coletado_em = self.hoje.isoformat()
        for ano in range(ANO_INICIAL, self.hoje.year + 1):
            if ano < self.hoje.year - 1 and self._tem_dca(uf, ano):
                continue
            poderes = [lin for poder in PODERES for lin in self.ano_do_poder(uf, ano, poder)]
            legislativa = resumir_legislativa(paginar(self.buscar, lambda limit, offset: url_dca(uf, ano, limit=limit, offset=offset)), url_dca(uf, ano))
            if not (poderes or legislativa):
                continue
            novos = [registro_poder(uf, ano, lin, coletado_em) for lin in poderes]
            if legislativa:
                novos.append(registro_legislativa(uf, ano, legislativa, coletado_em))
            self._trocar(uf, ano, novos)
