import json
from datetime import date

import pytest

from coleta.federal import emendas as em
from coleta.federal.emendas import legado
from nucleo.armazem import Armazem

RAIZ = em.RAIZ
AMOSTRA = RAIZ / "tests" / "fixtures" / "contratos" / "portal_transparencia_emendas.json"

PAGINAS = {
    1: [{"codigoEmenda": "202339910001", "ano": 2023, "tipoEmenda": "Emenda Individual - Transferências com Finalidade Definida",
         "autor": "FULANO DE TAL", "numeroEmenda": "0001", "localidadeDoGasto": "CAMPINAS (SP)", "funcao": "Saúde", "subfuncao": "Atenção básica",
         "valorEmpenhado": "1.500.000,00", "valorLiquidado": "0,00", "valorPago": "750.000,50"},
        {"codigoEmenda": "202339910002", "ano": 2023, "tipoEmenda": "Emenda de Bancada", "autor": "BANCADA DO CEARÁ", "numeroEmenda": "0002",
         "localidadeDoGasto": "CEARÁ", "funcao": "Educação", "subfuncao": "Ensino superior", "valorEmpenhado": "10,00", "valorLiquidado": "10,00", "valorPago": "10,00"},
        {"codigoEmenda": "", "autor": "SEM CÓDIGO"}],
    2: [{"codigoEmenda": "202339910001", "ano": 2023, "autor": "FULANO DE TAL", "numeroEmenda": "0001", "localidadeDoGasto": "CAMPINAS (SP)",
         "funcao": "Saúde", "subfuncao": "Atenção básica", "valorEmpenhado": "1.500.000,00", "valorPago": "800.000,00",
         "tipoEmenda": "Emenda Individual - Transferências com Finalidade Definida"}],
    3: [],
}


@pytest.fixture(autouse=True)
def chave(monkeypatch):
    monkeypatch.setenv(em.VARIAVEL, "segredo")


def coletor(tmp_path, hoje=date(2026, 10, 30)):
    return em.Coletor(base=tmp_path / "base", hoje=hoje, registro={})


def test_pagina_ate_vazia_junta_repetidas_e_converte_valores(tmp_path):
    c = coletor(tmp_path)
    pedidas = []

    def json_(url, **k):
        pedidas.append((k["params"], k["headers"]["chave-api-dados"]))
        return PAGINAS[k["params"]["pagina"]]

    c.json = json_
    itens = c.coletar_ano(2023, "segredo")
    assert pedidas == [({"ano": 2023, "pagina": p}, "segredo") for p in (1, 2, 3)]
    por_codigo = {e.detalhes["codigo"]: e for e in itens}
    campinas = por_codigo["202339910001"]
    assert (campinas.autor, campinas.numero, campinas.valor_empenhado, campinas.valor_pago, campinas.localidade) == (
        "FULANO DE TAL", "0001", 1500000.0, 800000.0, "CAMPINAS (SP)")
    assert campinas.detalhes["municipio"] == "CAMPINAS" and campinas.detalhes["uf"] == "SP"
    assert por_codigo["202339910002"].detalhes["liquidado"] == 10.0 and len(itens) == 2


def test_ano_encerrado_nao_e_baixado_de_novo(tmp_path):
    c = coletor(tmp_path)
    c.armazem.caminho(c.CHAVE, "emenda", 2019).parent.mkdir(parents=True)
    c.armazem.caminho(c.CHAVE, "emenda", 2019).write_text("")
    baixados = []

    def coletar_ano(ano, chave):
        baixados.append(ano)
        return [em.compactar({"codigoEmenda": "1", "autor": "A"}, c.hoje, ano)]

    c.coletar_ano = coletar_ano
    c.emendas()
    assert baixados == [2020, 2021, 2022, 2023, 2024, 2025, 2026]
    assert c.armazem.caminho(c.CHAVE, "emenda", 2026).exists() and c.armazem.caminho(c.CHAVE, "emenda", 2019).read_text() == ""


def test_ano_vazio_ou_com_erro_mantem_o_arquivo_anterior(tmp_path):
    c = coletor(tmp_path)
    c.substituir("emenda", 2026, [em.compactar({"codigoEmenda": "9", "autor": "A"}, c.hoje, 2026)])

    def coletar_ano(ano, chave):
        if ano == 2025:
            raise RuntimeError("falhou")
        return []

    c.coletar_ano = coletar_ano
    c.emendas([2025, 2026])
    assert [d["detalhes"]["codigo"] for d in c.armazem.ler(c.CHAVE, "emenda", 2026)] == ["9"]
    assert not c.armazem.caminho(c.CHAVE, "emenda", 2025).exists()
    assert len(c.avisos) == 2


def test_prazo_esgotado_encerra_a_etapa(tmp_path):
    c = em.Coletor(base=tmp_path / "base", hoje=date(2026, 10, 30), registro={}, prazo_min=0)
    c.coletar_ano = lambda ano, chave: c.checar_prazo()
    assert c.rodar() == 0 and "prazo esgotado" in c.avisos[0]


def test_sem_chave_nao_coleta(tmp_path, monkeypatch):
    monkeypatch.delenv(em.VARIAVEL)
    monkeypatch.setattr(em, "ARQUIVO_ENV", tmp_path / "nao-existe")
    c = coletor(tmp_path)
    c.coletar_ano = lambda *a: pytest.fail("coletou sem chave")
    c.emendas()
    assert VARIAVEL_AVISO in c.avisos[0]


VARIAVEL_AVISO = "PORTAL_TRANSPARENCIA_CHAVE não definida"


def test_chave_vem_do_ambiente_ou_do_env(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text('OUTRA=1\nPORTAL_TRANSPARENCIA_CHAVE="abc123"\n', encoding="utf-8")
    monkeypatch.delenv(em.VARIAVEL)
    assert em.chave_do_ambiente(env) == "abc123"
    monkeypatch.setenv(em.VARIAVEL, "do-ambiente")
    assert em.chave_do_ambiente(env) == "do-ambiente"
    monkeypatch.delenv(em.VARIAVEL)
    env.write_text("PORTAL_TRANSPARENCIA_CHAVE=\n", encoding="utf-8")
    assert em.chave_do_ambiente(env) == ""


def test_destino_le_municipio_com_hifen_ou_parenteses_e_ignora_estado_e_regiao():
    assert em.destino("JOÃO PESSOA - PB") == ("JOÃO PESSOA", "PB")
    assert em.destino("CAMPINAS (SP)") == ("CAMPINAS", "SP")
    assert em.destino("MOGI-MIRIM  -  SP") == ("MOGI-MIRIM", "SP")
    for local in ("SÃO PAULO (UF)", "MÚLTIPLO", "Nacional", "Sudeste", "", None):
        assert em.destino(local) == (None, None)


def test_amostra_de_contrato_vira_registros():
    amostra = json.loads(AMOSTRA.read_text(encoding="utf-8"))["amostra"]
    itens = [em.compactar(i, date(2026, 10, 30), 2025) for i in amostra]
    assert all(itens) and len({i.id_fonte for i in itens}) == len(itens)
    assert all(isinstance(i.valor_empenhado, float) and i.autor and i.url for i in itens)
    assert any(i.detalhes.get("municipio") for i in itens)
    assert any(i.localidade.endswith("(UF)") and "municipio" not in i.detalhes for i in itens)
    assert any("Transferências Especiais" in i.detalhes["tipo"] for i in itens)


def test_legado_ida_e_volta(tmp_path):
    dados = tmp_path / "dados"
    antigo = {"coletadoEm": "2026-10-30", "fonte": "https://portaldatransparencia.gov.br/emendas/consulta?ano=2023", "itens": [
        {"codigo": "202339910001", "ano": 2023, "tipo": "Emenda Individual", "numero": "0001", "autor": "FULANO", "local": "CAMPINAS (SP)",
         "municipio": "CAMPINAS", "uf": "SP", "funcao": "Saúde", "subfuncao": "Atenção básica", "empenhado": 1500000.0, "liquidado": 0.0, "pago": 800000.0},
        {"codigo": "202339910002", "ano": 2023, "tipo": "Emenda de Bancada", "numero": "0002", "autor": "BANCADA DO CEARÁ", "local": "CEARÁ",
         "funcao": "Educação", "subfuncao": "Ensino superior", "empenhado": 10.0, "liquidado": 10.0, "pago": 10.0}]}
    (dados / "emendas").mkdir(parents=True)
    (dados / "emendas" / "2023.json").write_text(json.dumps(antigo), encoding="utf-8")
    armazem = Armazem(tmp_path / "base")
    assert armazem.gravar(legado.PASTA, legado.migrar(dados)) == 2
    legado.exportar(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "emendas" / "2023.json").read_text(encoding="utf-8")) == antigo
