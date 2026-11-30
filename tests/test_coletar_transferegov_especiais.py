import datetime as dt
import json

import coletar_transferegov_especiais as tg


class Resp:
    def __init__(self, corpo):
        self.corpo = corpo

    def json(self):
        return self.corpo


def amostra():
    return json.loads(tg.AMOSTRA.read_text(encoding="utf-8"))["amostra"]


def test_amostra_real_vira_itens_compactos():
    a = amostra()
    planos = [tg.compactar_plano(p) for p in a["planos"]]
    assert all(planos) and all(len(p["emenda"]) == 12 and p["emenda"].isdigit() for p in planos)   # = codigoEmenda do Portal da Transparência
    assert all(isinstance(p["ano"], int) and p["beneficiario"] for p in planos)
    assert "nome_parlamentar_emenda_plano_acao" not in json.dumps(planos)   # o nome vive em dados/emendas, não aqui
    exs = [tg.compactar_executor(e) for e in a["executores"]]
    assert all(exs) and all(len(e["cnpj"]) == 14 and e["nome"] and e["plano"] for e in exs)
    bens = [tg.compactar_beneficiario(b) for b in a["beneficiarios"]]
    assert all(bens) and all(len(b["uf"]) == 2 and b["nome"] for b in bens)


def test_documento_invalido_ou_mascarado_vale_ausente():
    assert tg.cnpj("00000000000000") is None and tg.cnpj("***.123.456-**") is None and tg.cnpj(None) is None
    assert tg.cnpj("01.613.028/0001-67") == "01613028000167"
    assert "cnpj" not in tg.compactar_beneficiario({"id_beneficiario": 1, "nome_beneficiario": "X", "uf_beneficiario": "MG", "cnpj_beneficiario": "123"})


def test_sem_id_descarta():
    assert tg.compactar_plano({"codigo_plano_acao": "x"}) is None
    assert tg.compactar_executor({"id_executor": 1}) is None
    assert tg.compactar_beneficiario({"nome_beneficiario": "X"}) is None


def test_montar_junta_executores_ao_plano_por_ano_e_descarta_orfaos():
    planos = [{"id": 2, "ano": 2021}, {"id": 1, "ano": 2020}, {"id": 3, "ano": 2021}, {"id": 4}]
    execs = [{"id": 11, "plano": 1}, {"id": 10, "plano": 2}, {"id": 9, "plano": 2}, {"id": 99, "plano": 77}]
    assert tg.montar(planos, execs) == {
        2020: [{"id": 1, "ano": 2020, "executores": [{"id": 11}]}],
        2021: [{"id": 2, "ano": 2021, "executores": [{"id": 9}, {"id": 10}]}, {"id": 3, "ano": 2021}]}


def fake_get(paginas_por_recurso, atualizacao="2026-11-25T00:00:00", chamadas=None):
    def get(s, url, **k):
        if chamadas is not None:
            chamadas.append(url)
        if url.endswith("/data-atualizacao"):
            return Resp({"data_ultima_atualizacao": atualizacao})
        pg = paginas_por_recurso[url.rsplit("/", 1)[1]]
        i = k["params"]["pagina"]
        return Resp({"data": pg[i - 1], "total_pages": len(pg)})
    return get


def servidor():
    a = amostra()
    return {"planos-acao-especiais": [a["planos"][:2], a["planos"][2:]], "beneficiarios-especiais": [a["beneficiarios"]],
            "executores-especiais": [a["executores"]]}


def test_coleta_pagina_ate_total_e_grava_por_ano(monkeypatch, tmp_path):
    monkeypatch.setattr(tg, "DADOS", tmp_path)
    monkeypatch.setattr(tg.comum, "get", fake_get(servidor()))
    assert tg.coletar(hoje=dt.date(2026, 11, 27), s=object(), pausa=0)
    arquivos = {p.name for p in (tmp_path / "especiais").iterdir()}
    assert arquivos and all(n.endswith(".json") for n in arquivos)
    planos = [p for n in arquivos for p in json.loads((tmp_path / "especiais" / n).read_text(encoding="utf-8"))["planos"]]
    assert len(planos) == 3
    assert json.loads((tmp_path / "atualizacao.json").read_text(encoding="utf-8"))["atualizadoEm"] == "2026-11-25T00:00:00"
    assert json.loads((tmp_path / "beneficiarios.json").read_text(encoding="utf-8"))["itens"]


def test_api_sem_renovacao_nao_baixa_de_novo(monkeypatch, tmp_path):
    monkeypatch.setattr(tg, "DADOS", tmp_path)
    (tmp_path / "atualizacao.json").write_text(json.dumps({"atualizadoEm": "2026-11-25T00:00:00"}))
    chamadas = []
    monkeypatch.setattr(tg.comum, "get", fake_get(servidor(), chamadas=chamadas))
    assert not tg.coletar(hoje=dt.date(2026, 11, 27), s=object(), pausa=0)
    assert len(chamadas) == 1 and chamadas[0].endswith("/data-atualizacao")
    assert tg.coletar(forcar=True, hoje=dt.date(2026, 11, 27), s=object(), pausa=0)


def test_falha_no_meio_mantem_arquivos_anteriores(monkeypatch, tmp_path):
    monkeypatch.setattr(tg, "DADOS", tmp_path)
    (tmp_path / "atualizacao.json").write_text(json.dumps({"atualizadoEm": "antiga"}))
    base = fake_get(servidor())

    def get(s, url, **k):
        if "executores" in url:
            raise RuntimeError("caiu")
        return base(s, url, **k)

    monkeypatch.setattr(tg.comum, "get", get)
    assert not tg.coletar(hoje=dt.date(2026, 11, 27), s=object(), pausa=0)
    assert json.loads((tmp_path / "atualizacao.json").read_text())["atualizadoEm"] == "antiga"
    assert not (tmp_path / "especiais").exists()


def test_gravar_amostra_guarda_a_resposta_crua(monkeypatch, tmp_path):
    monkeypatch.setattr(tg, "AMOSTRA", tmp_path / "a.json")
    crua = {"planos-acao-especiais": [[{"id_plano_acao": n} for n in range(5)]], "beneficiarios-especiais": [[{"id_beneficiario": 1}]],
            "executores-especiais": [[{"id_executor": 1}]], "relatorios-gestao-novos-especiais": [[{"id_relatorio_gestao_novo": 1}]],
            "relatorios-gestao-documento-liquidacao-especiais": [[{"id_relatorio_gestao_dl": 1}]]}
    monkeypatch.setattr(tg.comum, "get", fake_get(crua))
    tg.gravar_amostra(dt.date(2026, 11, 27), object())
    d = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
    assert d["capturadoEm"] == "2026-11-27" and len(d["amostra"]["planos"]) == 3


def test_pagamentos_somam_por_cnpj_sem_rascunho_e_sem_nome_de_pessoa_fisica():
    a = amostra()
    assert all(tg.compactar_documento(d) for d in a["documentos"])
    fisicas = [tg.compactar_documento(d) for d in a["documentos"] if d["tp_doc_recebedor_relatorio_gestao_dl"] == "CPF"]
    assert fisicas and all(set(f) <= {"relatorio", "valor", "data", "pessoaFisica"} for f in fisicas)
    assert tg.compactar_relatorio({"id_relatorio_gestao_novo": 1, "id_plano_acao": 2, "situacao_relatorio_gestao_novo": "Em elaboração"}) is None
    doc = {"relatorio": 1, "valor": 10.0, "data": "2026-01-01", "cnpj": "01613028000167", "nome": "ACME"}
    soma = tg.somar_pagamentos([{"id": 1, "plano": 7}], [
        doc, {**doc, "valor": 5.5, "data": "2026-02-01", "nome": "ACME LTDA"}, {"relatorio": 1, "valor": 2.0, "pessoaFisica": True},
        {**doc, "relatorio": 99}])
    assert soma == {7: {"relatorios": [1], "total": 17.5, "n": 3, "ultimo": "2026-02-01",
                        "favorecidos": [{"valor": 15.5, "n": 2, "nome": "ACME LTDA", "cnpj": "01613028000167"}],
                        "pessoasFisicas": {"n": 1, "valor": 2.0}}}


def test_pagamentos_so_sao_relidos_depois_do_intervalo(monkeypatch, tmp_path):
    monkeypatch.setattr(tg, "DADOS", tmp_path)
    a = amostra()
    rel = {**a["relatorios"][0], "id_relatorio_gestao_novo": a["documentos"][0]["id_relatorio_gestao_novo"], "situacao_relatorio_gestao_novo": "Disponibilizado"}
    monkeypatch.setattr(tg.comum, "get", fake_get({"relatorios-gestao-novos-especiais": [[rel]],
                                                   "relatorios-gestao-documento-liquidacao-especiais": [a["documentos"]]}))
    assert tg.coletar_pagamentos(hoje=dt.date(2026, 11, 1), s=object(), pausa=0)
    assert not tg.coletar_pagamentos(hoje=dt.date(2026, 11, 14), s=object(), pausa=0)
    assert tg.coletar_pagamentos(hoje=dt.date(2026, 11, 15), s=object(), pausa=0)
