import datetime as dt

import coletar_orcamento_ministerios as oc
import gerar_ministros
import regras_ministerios

LINHA = {"ano": 2025, "orgao": "Fundo Nacional", "codigoOrgao": "26298", "orgaoSuperior": "Ministério da Educação",
         "codigoOrgaoSuperior": "26000", "empenhado": "108.009.379.079,09", "liquidado": "89.827.582.494,87", "pago": "89.780.195.466,00"}


class Resp:
    def __init__(self, corpo):
        self.corpo = corpo

    def json(self):
        return self.corpo


def servidor(respostas):
    def get(s, url, params=None, **kw):
        return Resp(respostas.get((params["orgaoSuperior"], params["pagina"]), []))
    return get


def test_orgaos_superiores_sem_repeticao_e_pastas_conhecidas():
    codigos = list(regras_ministerios.ORGAO_SUPERIOR.values())
    assert len(codigos) == len(set(codigos)) and set(regras_ministerios.ORGAO_SUPERIOR) <= set(regras_ministerios.PASTAS)


def test_coletar_orgao_superior_junta_paginas_e_ordena_por_pago(monkeypatch):
    outro = {**LINHA, "orgao": "Empresa", "codigoOrgao": "26443", "pago": "1,00"}
    monkeypatch.setattr(oc.comum, "get", servidor({("26000", 1): [outro, LINHA], ("26000", 2): [{**LINHA, "codigoOrgao": "26001", "pago": "5,00"}]}))
    r = oc.coletar_orgao_superior(2025, "26000", "k", None, pausa=0)
    assert r["nome"] == "Ministério da Educação" and [o["codigo"] for o in r["orgaos"]] == ["26298", "26001", "26443"]
    assert r["orgaos"][0]["pago"] == 89780195466.0 and r["orgaos"][0]["empenhado"] == 108009379079.09


def test_coletar_orgao_superior_sem_dados_devolve_none(monkeypatch):
    monkeypatch.setattr(oc.comum, "get", servidor({}))
    assert oc.coletar_orgao_superior(2025, "26000", "k", None, pausa=0) is None


def test_coletar_grava_ano_e_mantem_o_anterior_quando_um_orgao_falha(monkeypatch, tmp_path):
    monkeypatch.setattr(oc, "DADOS", tmp_path)
    monkeypatch.setattr(regras_ministerios, "ORGAO_SUPERIOR", {"educacao": "26000", "saude": "36000"})
    oc.comum.salvar(tmp_path / "2026.json", {"itens": {"36000": {"nome": "Saúde", "orgaos": [{"codigo": "1", "pago": 1.0}]}}})

    def get(s, url, params=None, **kw):
        if params["orgaoSuperior"] == "36000":
            raise OSError("fora do ar")
        return Resp([LINHA] if params["pagina"] == 1 else [])
    monkeypatch.setattr(oc.comum, "get", get)
    monkeypatch.setattr(oc.comum, "sessao", lambda n: None)
    oc.coletar("k", [2026], hoje=dt.date(2026, 11, 28), pausa=0)
    itens = oc.comum.ler(tmp_path / "2026.json")["itens"]
    assert itens["26000"]["orgaos"][0]["codigo"] == "26298" and itens["36000"]["orgaos"][0]["pago"] == 1.0


def test_coletar_nao_baixa_ano_encerrado(monkeypatch, tmp_path):
    monkeypatch.setattr(oc, "DADOS", tmp_path)
    oc.comum.salvar(tmp_path / "2023.json", {"itens": {}})
    monkeypatch.setattr(oc.comum, "sessao", lambda n: None)
    monkeypatch.setattr(oc.comum, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("baixou")))
    monkeypatch.setattr(oc, "ANO_INICIAL", 2023)
    monkeypatch.setattr(regras_ministerios, "ORGAO_SUPERIOR", {})
    oc.coletar("k", None, hoje=dt.date(2026, 11, 28), pausa=0)


def test_nota_do_orcamento_so_para_pasta_com_nota(tmp_path):
    (tmp_path / "orcamento_ministerios").mkdir()
    oc.comum.salvar(tmp_path / "orcamento_ministerios" / "2025.json", {"itens": {
        "25000": {"nome": "Fazenda", "orgaos": [{"codigo": "a", "empenhado": 1.0, "liquidado": 1.0, "pago": 1.0}]},
        "36000": {"nome": "Saúde", "orgaos": [{"codigo": "b", "empenhado": 1.0, "liquidado": 1.0, "pago": 1.0}]}}})
    r = gerar_ministros.orcamento_por_pasta(tmp_path)
    assert r["fazenda"]["nota"]["url"].startswith("https://portaldatransparencia.gov.br/") and "nota" not in r["saude"]


def test_orcamento_por_pasta_soma_os_orgaos(tmp_path):
    (tmp_path / "orcamento_ministerios").mkdir()
    oc.comum.salvar(tmp_path / "orcamento_ministerios" / "2025.json", {"fonte": "https://x.gov.br", "itens": {"36000": {"nome": "Saúde", "orgaos": [
        {"codigo": "a", "nome": "A", "empenhado": 10.5, "liquidado": 5.0, "pago": 4.0}, {"codigo": "b", "nome": "B", "empenhado": 1.0, "liquidado": None, "pago": 1.0}]}}})
    r = gerar_ministros.orcamento_por_pasta(tmp_path)
    assert list(r) == ["saude"] and r["saude"]["anos"]["2025"]["empenhado"] == 11.5 and r["saude"]["anos"]["2025"]["liquidado"] == 5.0
