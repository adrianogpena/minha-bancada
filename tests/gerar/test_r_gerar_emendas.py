import json

from gerar import emendas as ge


def item(codigo, ano, municipio, uf, empenhado, pago):
    return {"pessoa": "pes_a", "codigo": codigo, "ano": ano, "autor": "A", "tipo": "Individual", "local": f"{municipio} ({uf})", "municipio": municipio,
            "uf": uf, "empenhado": empenhado, "pago": pago}


def test_resume_por_ano_e_municipio_e_ordena_itens():
    r = ge.construir([item("1", 2023, "CAMPINAS", "SP", 100.0, 40.0), item("2", 2024, "CAMPINAS", "SP", 50.0, 50.0),
                      item("3", 2024, "SANTOS", "SP", 200.0, 0.0), {"pessoa": "pes_a", "codigo": "4", "ano": 2024, "autor": "A", "local": "CEARÁ", "empenhado": 1.0}])["pes_a"]
    assert [(a["ano"], a["n"], a["empenhado"], a["pago"]) for a in r["anos"]] == [(2024, 3, 251.0, 50.0), (2023, 1, 100.0, 40.0)]
    assert [(m["nome"], m["empenhado"], m["pago"], m["n"]) for m in r["municipios"]] == [("SANTOS", 200.0, 0.0, 1), ("CAMPINAS", 150.0, 90.0, 2)]
    assert [i["codigo"] for i in r["itens"]] == ["3", "2", "4", "1"]
    assert "pessoa" not in r["itens"][0] and "autor" not in r["itens"][0]


def test_totais_por_funcao_ordenam_pelo_empenhado_e_agrupam_sem_area():
    com = lambda c, f, emp, pago: {**item(c, 2024, "SANTOS", "SP", emp, pago), **({"funcao": f} if f else {})}
    r = ge.construir([com("1", "Saúde", 10.0, 5.0), com("2", "Educação", 30.0, 0.0), com("3", "Saúde", 25.0, 25.0), com("4", None, 1.0, 0.0)])["pes_a"]
    assert r["funcoes"] == [{"nome": "Saúde", "n": 2, "empenhado": 35.0, "pago": 30.0}, {"nome": "Educação", "n": 1, "empenhado": 30.0, "pago": 0.0},
                            {"nome": "Sem área informada", "n": 1, "empenhado": 1.0, "pago": 0.0}]


def test_salva_um_arquivo_por_pessoa(tmp_path):
    assert ge.salvar([item("1", 2024, "SANTOS", "SP", 1.0, 1.0)], tmp_path) == 1
    assert json.loads((tmp_path / "emendas" / "pes_a.json").read_text(encoding="utf-8"))["anos"][0]["ano"] == 2024


def test_municipio_ganha_codigo_ibge_e_soma_das_emendas_pix():
    nomes = {"3509502": ["SP", "CAMPINAS"], "3548500": ["SP", "SANTOS"], "5101605": ["MT", "SANTO ANTONIO DO LEVERGER"]}
    pix = {**item("1", 2024, "CAMPINAS", "SP", 100.0, 30.0), "tipo": "Emenda Individual - Transferências Especiais"}
    r = ge.construir([pix, item("2", 2024, "CAMPINAS", "SP", 50.0, 50.0), item("3", 2024, "SANTOS", "SP", 10.0, 0.0),
                      item("4", 2024, "SANTO ANTÔNIO DE LEVERGER", "MT", 5.0, 5.0), item("5", 2024, "OUTRA", "SP", 1.0, 1.0)], nomes)["pes_a"]
    por_nome = {m["nome"]: m for m in r["municipios"]}
    assert por_nome["CAMPINAS"]["ibge"] == "3509502"
    assert (por_nome["CAMPINAS"]["pixEmpenhado"], por_nome["CAMPINAS"]["pixPago"], por_nome["CAMPINAS"]["pixN"]) == (100.0, 30.0, 1)
    assert "pixN" not in por_nome["SANTOS"]
    assert por_nome["SANTO ANTÔNIO DE LEVERGER"]["ibge"] == "5101605"
    assert "ibge" not in por_nome["OUTRA"]


def test_totais_somam_todos_os_anos_por_pessoa():
    t = ge.totais([item("1", 2023, "A", "SP", 100.5, 40.0), item("2", 2024, "B", "SP", 50.0, 10.0), {"pessoa": "pes_b", "codigo": "3", "ano": 2024, "empenhado": 7.0}])
    assert t == {"pes_a": {"n": 2, "empenhado": 150.5, "pago": 50.0}, "pes_b": {"n": 1, "empenhado": 7.0, "pago": 0.0}}


def test_municipio_sai_do_local_mesmo_em_arquivo_antigo_e_estado_inteiro_nao_vira_municipio():
    base = {"pessoa": "pes_a", "ano": 2024, "autor": "A", "tipo": "Individual", "empenhado": 10.0, "pago": 0.0}
    r = ge.construir([{**base, "codigo": "1", "local": "EMBU - SP"}, {**base, "codigo": "2", "local": "SÃO PAULO (UF)", "municipio": "SÃO PAULO", "uf": "UF"}],
                     {"3515004": ["SP", "EMBU DAS ARTES"]})["pes_a"]
    assert [(m["nome"], m["uf"], m.get("ibge")) for m in r["municipios"]] == [("EMBU", "SP", "3515004")]


def test_pix_ganha_planos_do_transferegov_pelo_codigo(tmp_path):
    (tmp_path / "especiais").mkdir()
    (tmp_path / "beneficiarios.json").write_text(json.dumps({"itens": {"7": {"nome": "MUNICIPIO DE SANTOS", "uf": "SP"}}}), encoding="utf-8")
    (tmp_path / "especiais" / "2024.json").write_text(json.dumps({"planos": [
        {"id": 1, "emenda": "202427070006", "situacao": "CIENTE", "objeto": "Obra", "beneficiario": 7,
         "executores": [{"id": 1, "nome": "PREFEITURA", "cnpj": "12345678000195"}]},
        {"id": 2, "emenda": "999", "situacao": "X"}]}), encoding="utf-8")
    planos = ge.planos_por_emenda(tmp_path)
    assert planos["202427070006"] == [{"situacao": "CIENTE", "objeto": "Obra", "beneficiario": "MUNICIPIO DE SANTOS",
                                        "executores": [{"nome": "PREFEITURA", "cnpj": "12345678000195"}]}]
    pix = {**item("202427070006", 2024, "SANTOS", "SP", 1.0, 0.0), "tipo": "Emenda Individual - Transferências Especiais"}
    comum = {**item("999", 2024, "SANTOS", "SP", 1.0, 0.0)}
    r = ge.construir([pix, comum], None, planos)["pes_a"]["itens"]
    assert r[0]["planos"] == planos["202427070006"] and "planos" not in r[1]
    assert ge.planos_por_emenda(tmp_path / "nada") == {}
