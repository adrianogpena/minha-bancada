import json
from datetime import date

from coleta.federal import tcu
from coleta.federal.tcu import legado
from nucleo.armazem import Armazem

PAGINA_1 = {"items": [
    {"nome": "ABDALA GOMES SANTOS", "cpf": "215.805.453-00", "processo": "026.615/2020-7", "deliberacao": "AC-000738/2022-PL",
     "data_transito_julgado": "2022-07-16T03:00:00Z", "data_final": "2027-07-16T03:00:00Z", "data_acordao": "2022-04-06T17:30:00Z",
     "uf": "MA", "municipio": "SANTA INES"},
    {"nome": "  ", "cpf": "000.000.000-00", "processo": "1", "uf": "SP"}], "hasMore": True}
PAGINA_2 = {"items": [
    {"nome": "ADAIR SAAR", "cpf": "689.233.927-15", "processo": "000.288/2025-0", "deliberacao": None,
     "data_transito_julgado": None, "data_final": "2031-08-27T03:00:00Z", "data_acordao": None, "uf": "sp", "municipio": None}], "hasMore": False}
INIDONEOS = {"items": [
    {"nome": "ALB ENGENHARIA EIRELI", "cpf_cnpj": "04.268.324/0001-66", "processo": "005.959/2015-2", "deliberacao": "AC-002216/2018-PL",
     "data_final": "2028-08-17T03:00:00Z", "uf": "DF", "municipio": None},
    {"nome": "PESSOA FISICA", "cpf_cnpj": "111.444.777-35", "processo": "3/2020-1", "uf": "SP"},
    {"nome": "INVALIDO", "cpf_cnpj": "00.000.000/0000-00", "processo": "4/2020-1", "uf": "SP"}], "hasMore": False}


def coletor(tmp_path):
    return tcu.Coletor(base=tmp_path / "base", hoje=date(2026, 11, 30), registro={})


def test_coleta_pagina_ate_acabar_e_nao_guarda_cpf(tmp_path):
    c = coletor(tmp_path)
    chamadas = []

    def json_(url, **k):
        chamadas.append(k["params"]["offset"])
        return PAGINA_1 if k["params"]["offset"] == 0 else PAGINA_2

    c.json = json_
    itens = c.coletar()
    assert chamadas == [0, 500]
    assert [(i.nome, i.detalhes) for i in itens] == [
        ("ABDALA GOMES SANTOS", {"processo": "026.615/2020-7", "deliberacao": "AC-000738/2022-PL", "acordao": "2022-04-06", "transito": "2022-07-16",
                                 "fim": "2027-07-16", "uf": "MA", "municipio": "SANTA INES", "coletadoEm": "2026-11-30"}),
        ("ADAIR SAAR", {"processo": "000.288/2025-0", "fim": "2031-08-27", "uf": "SP", "coletadoEm": "2026-11-30"})]
    assert "215.805" not in json.dumps([i.model_dump() for i in itens])


def test_inidoneos_guardam_so_cnpj_valido(tmp_path):
    c = coletor(tmp_path)
    c.json = lambda url, **k: INIDONEOS
    itens = c.coletar_inidoneos()
    assert [(i.nome, i.documento, i.detalhes["fim"], i.detalhes["uf"]) for i in itens] == [("ALB ENGENHARIA EIRELI", "04268324000166", "2028-08-17", "DF")]


def test_listas_vazias_falham_sem_apagar_a_anterior(tmp_path):
    c = coletor(tmp_path)
    c.json = lambda url, **k: PAGINA_2
    c.inabilitados()
    c.json = lambda url, **k: {"items": [], "hasMore": False}
    assert c.rodar() == 0
    assert [d["nome"] for d in c.armazem.ler(c.CHAVE, "fornecedor")] == ["ADAIR SAAR"]
    assert len(c.avisos) == 2


def test_cada_lista_troca_so_a_propria(tmp_path):
    c = coletor(tmp_path)
    c.json = lambda url, **k: INIDONEOS if "inidoneos" in url else PAGINA_2
    assert c.rodar() == 0
    por_fonte = {d["fonte_id"] for d in c.armazem.ler(c.CHAVE, "fornecedor")}
    assert por_fonte == {tcu.FONTE_ID, tcu.FONTE_ID_INIDONEOS}
    c.json = lambda url, **k: {"items": [{"nome": "NOVO", "cpf": "1", "processo": "9/2026-0"}], "hasMore": False} if "inabilitados" in url else INIDONEOS
    c.inabilitados()
    nomes = sorted(d["nome"] for d in c.armazem.ler(c.CHAVE, "fornecedor"))
    assert nomes == ["ALB ENGENHARIA EIRELI", "NOVO"]


def test_legado_ida_e_volta(tmp_path):
    inab = {"coletadoEm": "2026-11-30", "itens": [
        {"nome": "ABDALA GOMES SANTOS", "processo": "026.615/2020-7", "deliberacao": "AC-000738/2022-PL", "acordao": "2022-04-06", "transito": "2022-07-16",
         "fim": "2027-07-16", "uf": "MA", "municipio": "SANTA INES"},
        {"nome": "ADAIR SAAR", "processo": "000.288/2025-0", "fim": "2031-08-27", "uf": "SP"}]}
    inab["itens"].sort(key=lambda i: (i["processo"], i["nome"]))
    inid = {"coletadoEm": "2026-11-30", "itens": [{"nome": "ALB ENGENHARIA EIRELI", "processo": "005.959/2015-2", "fim": "2028-08-17", "uf": "DF", "cnpj": "04268324000166"}]}
    (tmp_path / "dados" / "tcu").mkdir(parents=True)
    (tmp_path / "dados" / "tcu" / "inabilitados.json").write_text(json.dumps(inab), encoding="utf-8")
    (tmp_path / "dados" / "tcu" / "inidoneos.json").write_text(json.dumps(inid), encoding="utf-8")
    assert Armazem(tmp_path / "base").gravar(legado.PASTA, legado.migrar(tmp_path / "dados")) == 3
    legado.exportar(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "tcu" / "inabilitados.json").read_text(encoding="utf-8")) == inab
    assert json.loads((tmp_path / "saida" / "tcu" / "inidoneos.json").read_text(encoding="utf-8")) == inid
