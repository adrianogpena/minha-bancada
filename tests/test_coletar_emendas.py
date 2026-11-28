import json
import datetime as dt

import coletar_emendas as em


class Resp:
    def __init__(self, corpo):
        self.corpo = corpo

    def raise_for_status(self):
        pass

    def json(self):
        return self.corpo


PAGINAS = {
    1: [{"codigoEmenda": "202339910001", "ano": 2023, "tipoEmenda": "Emenda Individual - Transferências com Finalidade Definida",
         "autor": "FULANO DE TAL", "numeroEmenda": "0001", "localidadeDoGasto": "CAMPINAS (SP)", "funcao": "Saúde", "subfuncao": "Atenção básica",
         "valorEmpenhado": "1.500.000,00", "valorLiquidado": "0,00", "valorPago": "750.000,50"},
        {"codigoEmenda": "202339910002", "ano": 2023, "tipoEmenda": "Emenda de Bancada", "autor": "BANCADA DO CEARÁ", "numeroEmenda": "0002",
         "localidadeDoGasto": "CEARÁ", "funcao": "Educação", "subfuncao": "Ensino superior", "valorEmpenhado": "10,00", "valorLiquidado": "10,00", "valorPago": "10,00"},
        {"codigoEmenda": "", "autor": "SEM CÓDIGO"}],
    2: [{"codigoEmenda": "202339910001", "ano": 2023, "autor": "FULANO DE TAL", "numeroEmenda": "0001", "localidadeDoGasto": "CAMPINAS (SP)",
         "funcao": "Saúde", "subfuncao": "Atenção básica", "valorEmpenhado": "1.500.000,00", "valorPago": "800.000,00", "tipoEmenda": "Emenda Individual - Transferências com Finalidade Definida"}],
    3: [],
}


def test_pagina_ate_vazia_junta_repetidas_e_converte_valores(monkeypatch):
    pedidas = []

    def get(s, url, **k):
        pedidas.append((k["params"], k["headers"]["chave-api-dados"]))
        return Resp(PAGINAS[k["params"]["pagina"]])

    monkeypatch.setattr(em.comum, "get", get)
    itens = em.coletar_ano(2023, "segredo", object(), pausa=0)
    assert pedidas == [({"ano": 2023, "pagina": p}, "segredo") for p in (1, 2, 3)]
    assert itens == [
        {"codigo": "202339910001", "ano": 2023, "tipo": "Emenda Individual - Transferências com Finalidade Definida", "numero": "0001",
         "autor": "FULANO DE TAL", "local": "CAMPINAS (SP)", "municipio": "CAMPINAS", "uf": "SP", "funcao": "Saúde", "subfuncao": "Atenção básica",
         "empenhado": 1500000.0, "pago": 800000.0},
        {"codigo": "202339910002", "ano": 2023, "tipo": "Emenda de Bancada", "numero": "0002", "autor": "BANCADA DO CEARÁ", "local": "CEARÁ",
         "funcao": "Educação", "subfuncao": "Ensino superior", "empenhado": 10.0, "liquidado": 10.0, "pago": 10.0}]


def test_ano_encerrado_nao_e_baixado_de_novo(monkeypatch, tmp_path):
    monkeypatch.setattr(em, "DADOS", tmp_path)
    (tmp_path / "2019.json").write_text("{}")
    baixados = []
    monkeypatch.setattr(em, "coletar_ano", lambda ano, chave, s, pausa: baixados.append(ano) or [{"codigo": "1", "autor": "A"}])
    em.coletar("k", hoje=dt.date(2026, 10, 30))
    assert baixados == [2020, 2021, 2022, 2023, 2024, 2025, 2026]
    assert (tmp_path / "2026.json").exists()
    assert (tmp_path / "2019.json").read_text() == "{}"


def test_ano_vazio_ou_com_erro_mantem_o_arquivo_anterior(monkeypatch, tmp_path):
    monkeypatch.setattr(em, "DADOS", tmp_path)
    (tmp_path / "2026.json").write_text("antigo")

    def coletar_ano(ano, chave, s, pausa):
        if ano == 2025:
            raise RuntimeError("falhou")
        return []

    monkeypatch.setattr(em, "coletar_ano", coletar_ano)
    em.coletar("k", [2025, 2026], hoje=dt.date(2026, 10, 30))
    assert (tmp_path / "2026.json").read_text() == "antigo"
    assert not (tmp_path / "2025.json").exists()


def test_sem_chave_nao_coleta(monkeypatch):
    monkeypatch.setattr(em, "chave_do_ambiente", lambda: "")
    monkeypatch.setattr(em, "coletar", lambda *a, **k: (_ for _ in ()).throw(AssertionError("coletou sem chave")))
    em.main()


def test_destino_le_municipio_com_hifen_ou_parenteses_e_ignora_estado_e_regiao():
    assert em.destino("JOÃO PESSOA - PB") == ("JOÃO PESSOA", "PB")
    assert em.destino("CAMPINAS (SP)") == ("CAMPINAS", "SP")
    assert em.destino("MOGI-MIRIM  -  SP") == ("MOGI-MIRIM", "SP")
    for local in ("SÃO PAULO (UF)", "MÚLTIPLO", "Nacional", "Sudeste", "", None):
        assert em.destino(local) == (None, None)


def test_amostra_de_contrato_vira_itens_compactos():
    amostra = json.loads(em.AMOSTRA.read_text(encoding="utf-8"))["amostra"]
    itens = [em.compactar(i) for i in amostra]
    assert all(itens) and len({i["codigo"] for i in itens}) == len(itens)
    assert all(isinstance(i["empenhado"], float) and i["autor"] for i in itens)
    municipais = [i for i in itens if i.get("municipio")]
    assert municipais and all(len(i["uf"]) == 2 and i["uf"] != "UF" for i in municipais)
    assert any(i["local"].endswith("(UF)") and "municipio" not in i for i in itens)   # estado inteiro não é município
    assert any("Transferências Especiais" in i["tipo"] for i in itens)


def test_gravar_amostra_guarda_a_resposta_crua(monkeypatch, tmp_path):
    monkeypatch.setattr(em, "AMOSTRA", tmp_path / "a.json")
    monkeypatch.setattr(em.time, "sleep", lambda s: None)
    crua = [{"codigoEmenda": str(n), "autor": "A"} for n in range(15)]
    monkeypatch.setattr(em.comum, "get", lambda s, url, **k: Resp(crua))
    em.gravar_amostra("k", dt.date(2026, 11, 27), object())
    d = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
    assert d["capturadoEm"] == "2026-11-27" and len(d["amostra"]) == 1


def test_chave_vem_do_ambiente_ou_do_env(monkeypatch, tmp_path):
    (tmp_path / "scripts").mkdir()
    (tmp_path / ".env").write_text('OUTRA=1\nPORTAL_TRANSPARENCIA_CHAVE="abc123"\n', encoding="utf-8")
    monkeypatch.setattr(em, "__file__", str(tmp_path / "scripts" / "coletar_emendas.py"))
    monkeypatch.delenv(em.VARIAVEL, raising=False)
    assert em.chave_do_ambiente() == "abc123"
    monkeypatch.setenv(em.VARIAVEL, "do-ambiente")
    assert em.chave_do_ambiente() == "do-ambiente"
    monkeypatch.delenv(em.VARIAVEL)
    (tmp_path / ".env").write_text("PORTAL_TRANSPARENCIA_CHAVE=\n", encoding="utf-8")
    assert em.chave_do_ambiente() == ""
