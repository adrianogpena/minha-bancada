import json
from datetime import date

from coleta.federal import siconfi as sic
from coleta.federal.siconfi import legado
from nucleo.armazem import Armazem


def item(conta, coluna, valor, poder="L", instituicao="Assembleia Legislativa do Estado do Amapá"):
    return {"instituicao": instituicao, "co_poder": poder, "cod_conta": conta, "coluna": coluna, "valor": valor}


AMOSTRA = [
    item("DespesaComPessoalBruta", "<MR>", 21400677.58),
    item("DespesaComPessoalBruta", "TOTAL (ÚLTIMOS 12 MESES) (a)", 169549626.85),
    item("DespesaComPessoalLiquida", "TOTAL (ÚLTIMOS 12 MESES) (a)", 153592169.43),
    item("ReceitaCorrenteLiquidaLimiteLegal", "Valor", 9704126943.38),
    item("DespesaComPessoalTotal", "Valor", 153592169.43),
    item("DespesaComPessoalTotal", "% sobre a RCL Ajustada", 1.58),
    item("LimiteMaximoDespesaComPessoalTotal", "Valor", 178338131.37),
    item("LimiteMaximoDespesaComPessoalTotal", "% sobre a RCL Ajustada", 1.84),
    item("DespesaComPessoalAtivoBruta", "TOTAL (ÚLTIMOS 12 MESES) (a)", 1.0),
]


def conta_dca(conta, coluna, valor):
    return {"cod_conta": "TotalDespesas", "conta": conta, "coluna": coluna, "valor": valor}


DCA = [
    conta_dca("01 - Legislativa", "Despesas Liquidadas", 3075127995.18),
    conta_dca("01.031 - Ação Legislativa", "Despesas Empenhadas", 1208171751.48),
    conta_dca("01.031 - Ação Legislativa", "Despesas Liquidadas", 1159495141.52),
    conta_dca("01.032 - Controle Externo", "Despesas Pagas", 865874902.48),
    conta_dca("01.032 - Controle Externo", "Inscrição de Restos a Pagar Processados", 1.0),
    conta_dca("04 - Administração", "Despesas Liquidadas", 9.0),
    {**conta_dca("01.031 - Ação Legislativa", "Despesas Pagas", 5.0), "cod_conta": "Outra"},
]


def test_resumir_pega_so_as_contas_e_colunas_usadas():
    linhas = sic.resumir(AMOSTRA, "https://fonte")
    assert linhas == [{"poder": "L", "instituicao": "Assembleia Legislativa do Estado do Amapá", "fonte": "https://fonte",
                       "despesaBruta": 169549626.85, "despesaLiquida": 153592169.43, "rcl": 9704126943.38, "dtp": 153592169.43,
                       "pctDtp": 1.58, "limiteMaximo": 178338131.37, "pctLimiteMaximo": 1.84}]


def test_resumir_separa_instituicoes_e_ignora_item_sem_valor():
    outro = [item("DespesaComPessoalTotal", "Valor", 5.0, instituicao="Tribunal de Contas"), item("DespesaComPessoalTotal", "Valor", None)]
    linhas = sic.resumir(AMOSTRA + outro, "f")
    assert [lin["instituicao"] for lin in linhas] == ["Assembleia Legislativa do Estado do Amapá", "Tribunal de Contas"]
    assert linhas[1]["dtp"] == 5.0


def test_resumir_sem_conta_conhecida_devolve_vazio():
    assert sic.resumir([item("Outra", "Valor", 1.0)], "f") == []


def test_resumir_legislativa_pega_a_funcao_e_as_subfuncoes():
    assert sic.resumir_legislativa(DCA, "https://dca") == {
        "fonte": "https://dca", "legislativa": {"liquidada": 3075127995.18},
        "acaoLegislativa": {"empenhada": 1208171751.48, "liquidada": 1159495141.52}, "controleExterno": {"paga": 865874902.48}}


def test_resumir_legislativa_sem_a_funcao_devolve_vazio():
    assert sic.resumir_legislativa([conta_dca("04 - Administração", "Despesas Pagas", 1.0)], "f") == {}


def test_url_dca_leva_o_ente_e_o_anexo():
    u = sic.url_dca("SP", 2024)
    assert "id_ente=35" in u and "an_exercicio=2024" in u and "DCA-Anexo+I-E" in u


def test_url_leva_o_ente_e_o_poder():
    u = sic.url("AP", 2025, "Q", 3, "L")
    assert "id_ente=16" in u and "co_poder=L" in u and "an_exercicio=2025" in u and "RGF-Anexo+01" in u


def coletor(tmp_path, hoje=date(2026, 3, 1)):
    return sic.Coletor(base=tmp_path / "base", hoje=hoje, registro={})


class Api:
    """Só o 2.º quadrimestre de 2025 está publicado; o ano corrente (2026) não tem nada."""

    def __init__(self, status_erro=False):
        self.chamadas, self.erro = [], status_erro

    def __call__(self, endereco, **kw):
        self.chamadas.append(endereco)
        if self.erro:
            raise RuntimeError("HTTP 500")
        if "/dca?" in endereco:
            return {"items": DCA if "an_exercicio=2025" in endereco else [], "hasMore": False}
        publicado = "an_exercicio=2025" in endereco and "in_periodicidade=Q" in endereco and "nr_periodo=2" in endereco and "co_poder=L" in endereco
        return {"items": AMOSTRA if publicado else [], "hasMore": False}


def test_coletar_uf_usa_o_ultimo_periodo_publicado(tmp_path):
    c = coletor(tmp_path)
    c.json = Api()
    c.coletar_uf("AP")
    registros = list(c.armazem.ler(c.CHAVE, "despesa", 2025))
    rgf = next(r for r in registros if r["fonte_id"] == sic.FONTE_ID)
    assert (rgf["detalhes"]["periodicidade"], rgf["detalhes"]["periodo"], rgf["valor"]) == ("Q", 2, 153592169.43)
    assert "nr_periodo=2" in rgf["url"] and "co_poder=L" in rgf["url"]
    dca = next(r for r in registros if r["fonte_id"] == sic.FONTE_ID_DCA)
    assert dca["detalhes"]["acaoLegislativa"]["liquidada"] == 1159495141.52
    assert c.armazem.anos(c.CHAVE, "despesa") == [2025]


def test_ano_encerrado_nao_e_baixado_de_novo(tmp_path):
    c = coletor(tmp_path)
    c.gravar([sic.registro_legislativa("AP", 2023, {"fonte": "f", "legislativa": {"liquidada": 1.0}}, "2026-01-01")])
    api = Api()
    c.json = api
    c.coletar_uf("AP")
    assert not any("an_exercicio=2023" in e for e in api.chamadas)
    assert any("an_exercicio=2024" in e for e in api.chamadas)


def test_paginacao_junta_as_paginas():
    def buscar(endereco):
        primeira = "offset=0" in endereco
        return {"items": [{"n": 1}] if primeira else [{"n": 2}], "hasMore": primeira}

    assert sic.paginar(buscar, lambda limit, offset: f"x?limit={limit}&offset={offset}") == [{"n": 1}, {"n": 2}]


def test_etapa_com_erro_de_rede_avisa_e_as_outras_seguem(tmp_path):
    c = coletor(tmp_path)
    c.ufs = ["AP", "SP"]
    c.json = Api(status_erro=True)
    assert c.rodar() == 0
    assert len(c.avisos) == 2 and "siconfi: AP:" in c.avisos[0] and not c.armazem.anos(c.CHAVE, "despesa")


def test_uma_etapa_por_uf(tmp_path):
    assert [n for n, _ in coletor(tmp_path).etapas()] == list(sic.UFS)


def test_legado_ida_e_volta(tmp_path):
    antigo = {"coletadoEm": "2026-03-01", "uf": "AP", "anos": {
        "2024": {"poderes": [{"poder": "E", "instituicao": "Governo do Estado do Amapá", "periodicidade": "Q", "periodo": 3, "dtp": 5.0, "pctDtp": 40.1,
                              "rcl": 10.0, "fonte": "https://x/e"},
                             {"poder": "L", "instituicao": "Assembleia", "periodicidade": "S", "periodo": 2, "despesaBruta": 3.0, "fonte": "https://x/l"}]},
        "2025": {"poderes": [], "legislativa": {"fonte": "https://x/dca", "acaoLegislativa": {"empenhada": 1.0, "liquidada": 2.0}, "legislativa": {"paga": 3.0}}}}}
    antigo["anos"]["2024"]["poderes"].sort(key=lambda p: (sic.PODERES.index(p["poder"]), p["instituicao"]))
    (tmp_path / "dados" / "siconfi").mkdir(parents=True)
    (tmp_path / "dados" / "siconfi" / "AP.json").write_text(json.dumps(antigo), encoding="utf-8")
    assert Armazem(tmp_path / "base").gravar(legado.PASTA, legado.migrar(tmp_path / "dados")) == 3
    legado.exportar(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "siconfi" / "AP.json").read_text(encoding="utf-8")) == antigo
