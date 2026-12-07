import json
from datetime import date

from coleta.base import RAIZ
from coleta.federal import transferegov as tg
from coleta.federal.transferegov import legado
from nucleo.armazem import Armazem

AMOSTRA = RAIZ / "tests" / "fixtures" / "contratos" / "transferegov_especiais.json"


def amostra():
    return json.loads(AMOSTRA.read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, hoje=date(2026, 11, 27)):
    return tg.Coletor(base=tmp_path / "base", hoje=hoje, registro={})


def test_amostra_real_vira_itens_compactos():
    a = amostra()
    planos = [tg.compactar_plano(p) for p in a["planos"]]
    assert all(planos) and all(len(p["emenda"]) == 12 and p["emenda"].isdigit() for p in planos)
    assert all(isinstance(p["ano"], int) and p["beneficiario"] for p in planos)
    assert "nome_parlamentar_emenda_plano_acao" not in json.dumps(planos)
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


def servidor(paginas_por_recurso, atualizacao="2026-11-25T00:00:00", chamadas=None):
    def json_(url, **k):
        if chamadas is not None:
            chamadas.append(url)
        if url.endswith("/data-atualizacao"):
            return {"data_ultima_atualizacao": atualizacao}
        pg = paginas_por_recurso[url.rsplit("/", 1)[1]]
        return {"data": pg[k["params"]["pagina"] - 1], "total_pages": len(pg)}
    return json_


def api_planos():
    a = amostra()
    return {"planos-acao-especiais": [a["planos"][:2], a["planos"][2:]], "beneficiarios-especiais": [a["beneficiarios"]],
            "executores-especiais": [a["executores"]]}


def test_coleta_pagina_ate_total_e_grava_por_ano(tmp_path):
    c = coletor(tmp_path)
    c.json = servidor(api_planos())
    assert c.planos()
    anos = c.armazem.anos(c.CHAVE, "transferencia")
    planos = [d for ano in anos for d in c.armazem.ler(c.CHAVE, "transferencia", ano)]
    assert anos and len(planos) == 3 and all(len(d["origem"]) == 12 for d in planos)
    assert c.estado["atualizadoEm"] == "2026-11-25T00:00:00"
    assert list(c.armazem.ler(c.CHAVE, "fornecedor"))


def test_incremental_api_sem_renovacao_nao_baixa_de_novo(tmp_path):
    c = coletor(tmp_path)
    c.estado.update({"atualizadoEm": "2026-11-25T00:00:00"})
    c.completa = False
    chamadas = []
    c.json = servidor(api_planos(), chamadas=chamadas)
    assert not c.planos()
    assert len(chamadas) == 1 and chamadas[0].endswith("/data-atualizacao")
    c.forcar = True
    assert c.planos()


def test_completa_velha_le_mesmo_sem_renovacao(tmp_path):
    c = coletor(tmp_path)
    c.estado.update({"atualizadoEm": "2026-11-25T00:00:00", "completaEm": "2026-11-01"})
    c.completa = c._completa_vencida()
    assert c.completa
    c.json = servidor(api_planos())
    assert c.planos() and not c.completa and c.estado["completaEm"] == "2026-11-27"


def test_falha_no_meio_mantem_arquivos_anteriores_e_nao_derruba_as_etapas(tmp_path):
    c = coletor(tmp_path)
    c.estado.update({"atualizadoEm": "antiga"})
    base = servidor(api_planos())

    def json_(url, **k):
        if "executores" in url:
            raise RuntimeError("caiu")
        return base(url, **k)

    c.json = json_
    assert c.rodar() == 0
    assert c.estado["atualizadoEm"] == "antiga" and not c.armazem.anos(c.CHAVE, "transferencia")
    assert any("planos" in a for a in c.avisos)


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


def test_pagamentos_so_sao_relidos_depois_do_intervalo(tmp_path):
    a = amostra()
    rel = {**a["relatorios"][0], "id_relatorio_gestao_novo": a["documentos"][0]["id_relatorio_gestao_novo"], "situacao_relatorio_gestao_novo": "Disponibilizado"}
    api = servidor({"relatorios-gestao-novos-especiais": [[rel]], "relatorios-gestao-documento-liquidacao-especiais": [a["documentos"]]})
    c = coletor(tmp_path, date(2026, 11, 1))
    c.json = api
    assert c.pagamentos()
    assert c.armazem.ler(c.CHAVE, "transferencia")
    c.hoje = date(2026, 11, 14)
    assert not c.pagamentos()
    c.hoje = date(2026, 11, 15)
    assert c.pagamentos()
    novo = coletor(tmp_path, date(2026, 11, 20))
    assert not novo.pagamentos()


def test_legado_ida_e_volta(tmp_path):
    raiz = tmp_path / "dados" / "transferegov"
    (raiz / "especiais").mkdir(parents=True)
    especiais = {"coletadoEm": "2026-11-27", "fonte": f"{tg.URL}/planos-acao-especiais", "planos": [
        {"id": 1, "codigo": "P-1", "emenda": "202027070006", "ano": 2020, "situacao": "Em execução", "aceite": "2020-05-01", "beneficiario": 7,
         "custeio": 10.0, "investimento": 20.5, "areas": "Saúde", "objeto": "Ambulância",
         "executores": [{"id": 9, "cnpj": "01613028000167", "nome": "ACME", "objeto": "x", "custeio": 1.0}]},
        {"id": 2, "ano": 2020, "emenda": "202027070007"}]}
    beneficiarios = {"coletadoEm": "2026-11-27", "fonte": f"{tg.URL}/beneficiarios-especiais", "itens": {"7": {"nome": "Município de X", "uf": "MG", "cnpj": "01613028000167"}}}
    pagamentos = {"coletadoEm": "2026-11-20", "fonte": f"{tg.URL}/relatorios-gestao-documento-liquidacao-especiais", "planos": {"1": {
        "relatorios": [3], "total": 17.5, "n": 3, "ultimo": "2026-02-01",
        "favorecidos": [{"valor": 15.5, "n": 2, "nome": "ACME LTDA", "cnpj": "01613028000167"}], "pessoasFisicas": {"n": 1, "valor": 2.0}}}}
    (raiz / "especiais" / "2020.json").write_text(json.dumps(especiais), encoding="utf-8")
    (raiz / "beneficiarios.json").write_text(json.dumps(beneficiarios), encoding="utf-8")
    (raiz / "pagamentos.json").write_text(json.dumps(pagamentos), encoding="utf-8")
    armazem = Armazem(tmp_path / "base")
    assert armazem.gravar(legado.PASTA, legado.migrar(tmp_path / "dados")) == 4
    armazem.salvar_estado(legado.PASTA, {"atualizadoEm": "2026-11-25T00:00:00", "coletadoEm": "2026-11-27"})
    legado.exportar(tmp_path / "base", tmp_path / "saida")
    saida = tmp_path / "saida" / "transferegov"
    assert json.loads((saida / "especiais" / "2020.json").read_text(encoding="utf-8")) == especiais
    assert json.loads((saida / "beneficiarios.json").read_text(encoding="utf-8")) == beneficiarios
    assert json.loads((saida / "pagamentos.json").read_text(encoding="utf-8")) == pagamentos
    assert json.loads((saida / "atualizacao.json").read_text(encoding="utf-8")) == {"atualizadoEm": "2026-11-25T00:00:00", "coletadoEm": "2026-11-27"}
