from datetime import date

import pytest

from coleta.estaduais import go
from coleta.estaduais.go import comum, gastos

HOJE = date(2026, 10, 22)

DEPUTADOS = [
    {"id": "117", "nome": "Charles Bento", "nomeCivil": "Charles Bento Evangelista", "foto": None, "email": None, "titular": True, "partido": "MDB", "fonte": comum.PERFIL_URL.format(id=117)},
    {"id": "808", "nome": "Alessandro Moreira", "nomeCivil": "Alessandro Moreira dos Santos", "foto": None, "email": None, "titular": True, "partido": "PRD",
     "fonte": comum.PERFIL_URL.format(id=808)},
]
REGISTRO_REMUNERACAO = {"nome": "CHARLES BENTO EVANGELISTA", "matricula": 101, "vencimento": "1000.00", "remuneracao_liquida": "900.00", "status": "-"}
LEGISLACOES = {"legislacoes": [
    {"tipo": "Atos Normativos Consolidados", "leis": [{"id": 1, "descricao": "Resolução 1.531/2015 - Cota para o Exercício da Atividade Parlamentar",
                                                       "get_arquivo_view_url": "http://r1", "ultima_atualizacao": "2020-01-01"}]},
    {"tipo": "Decretos", "leis": [{"id": 2, "descricao": "Decreto 9.999/2022 - diárias de viagem", "get_arquivo_view_url": "http://d"},
                                  {"id": 3, "descricao": "Sem link Cota para o Exercício da Atividade Parlamentar", "get_arquivo_view_url": None},
                                  {"id": 4, "descricao": "Lei aleatória", "get_arquivo_view_url": "http://x"}]}]}


class Resposta:
    status_code = 200
    text = ""

    def __init__(self, dados):
        self.dados, self.headers = dados, {"TotalLinhas": str(len(dados))}

    def json(self):
        return self.dados


def coletor(tmp_path, monkeypatch, completa=False):
    monkeypatch.setattr(comum, "PRIMEIRO_ANO", 2026)
    c = go.Coletor(base=tmp_path / "base", hoje=HOJE, registro={})
    c.gravar([comum.parlamentar(d, n) for n, d in enumerate(DEPUTADOS)])
    c.estado["completaEm"] = (HOJE if not completa else date(2026, 1, 1)).isoformat()
    c.completa = completa
    return c


def api(c, rotas):
    chamadas = []

    def get(url, params=None, timeout=None, **kw):
        params = dict(params or {})
        caminho = url.removeprefix(comum.API + "/")
        chamadas.append((caminho, params))
        dados = rotas[caminho](params) if callable(rotas[caminho]) else rotas[caminho]
        return Resposta(dados if params.get("pagina", 1) == 1 else [])

    c.get = get
    return chamadas


def despesas(c, tipo):
    return [d for d in c.armazem.ler(c.CHAVE, "despesa", 2026) if d["tipo"] == tipo]


def guardar_verbas(c, meses):
    itens = [{"idDeputado": "117", "mes": m, "categoria": comum.CATEGORIA_VERBA, "fornecedor": None, "cnpj": None, "valor": 1.0, "apresentado": 1.0,
              "fonte": comum.VERBA_FONTE.format(id="117", ano=2026, mes=m)} for m in meses]
    c.gravar(comum.verbas(itens, 2026))


def test_itens_verba_so_deputados_em_exercicio():
    registros = [{"deputado": {"id": 117}, "valor_indenizado": "10,50", "valor_apresentado": "12,00"}, {"deputado": {"id": 999}, "valor_indenizado": "1,00"}]
    (item,) = gastos.itens_verba(registros, {"117"}, 2026, 3)
    assert item["idDeputado"] == "117" and item["valor"] == 10.5 and item["apresentado"] == 12.0 and item["fonte"].endswith("/117/2026/3")


def test_item_remuneracao_soma_componentes():
    item = gastos.item_remuneracao({**REGISTRO_REMUNERACAO, "auxilios": "200.00", "desconto_obrigatorios": "50.00"}, "117", 2026, 5)
    assert item["bruto"] == 1200.0 and item["liquido"] == 900.0 and item["status"] is None
    assert item["componentes"] == {"Vencimento": 1000.0, "Auxílios": 200.0} and item["descontos"] == {"Descontos obrigatórios": 50.0}


def test_verbas_le_so_meses_que_faltam_e_os_recentes(tmp_path, monkeypatch):
    c = coletor(tmp_path, monkeypatch)
    guardar_verbas(c, range(1, 11))
    chamadas = api(c, {"verbas_indenizatorias": [{"deputado": {"id": 117}, "valor_indenizado": "10,00", "valor_apresentado": "10,00"}]})
    gastos.verbas(c)
    assert sorted(p["mes"] for _, p in chamadas) == [9, 10]
    assert [d["valor"] for d in sorted(despesas(c, "verba"), key=lambda d: d["detalhes"]["ordem"])] == [1.0] * 8 + [10.0, 10.0]


def test_verbas_completa_velha_le_todos_os_meses(tmp_path, monkeypatch):
    c = coletor(tmp_path, monkeypatch, completa=True)
    guardar_verbas(c, range(1, 11))
    chamadas = api(c, {"verbas_indenizatorias": [{"deputado": {"id": 117}, "valor_indenizado": "10,00"}]})
    gastos.verbas(c)
    assert sorted(p["mes"] for _, p in chamadas) == list(range(1, 11))


def test_verbas_erro_de_mes_propaga_e_nao_grava(tmp_path, monkeypatch):
    c = coletor(tmp_path, monkeypatch)

    def get(url, params=None, timeout=None, **kw):
        raise RuntimeError("API fora do ar")

    c.get = get
    with pytest.raises(RuntimeError, match="fora do ar"):
        gastos.verbas(c)
    assert despesas(c, "verba") == []


def test_verbas_ano_encerrado_nao_e_lido(tmp_path, monkeypatch):
    c = coletor(tmp_path, monkeypatch)
    monkeypatch.setattr(comum, "PRIMEIRO_ANO", 2024)
    c.gravar([comum.coleta_arquivo("verbas", 2024, date(2025, 1, 2))])
    chamadas = api(c, {"verbas_indenizatorias": []})
    gastos.verbas(c)
    assert {p["ano"] for _, p in chamadas} == {2025, 2026}


def test_remuneracao_le_so_meses_que_faltam_e_avisa_nome_sem_par(tmp_path, monkeypatch):
    c = coletor(tmp_path, monkeypatch)
    c.gravar(comum.remuneracoes([{"idDeputado": "117", "mes": m, "bruto": 1.0, "liquido": None, "componentes": {}, "descontos": {}, "status": None,
                                  "fonte": comum.REMUNERACAO_FONTE.format(ano=2026, mes=m, matricula=101)} for m in range(1, 9)], 2026))
    chamadas = api(c, {"remuneracoes": [REGISTRO_REMUNERACAO, {"nome": "FULANO SEM PAR", "matricula": 102, "vencimento": "5.00"}]})
    gastos.remuneracao(c)
    assert [(p["ano"], p["mes"], p["categoria"]) for _, p in chamadas] == [(2026, 9, 7), (2026, 10, 7)]
    assert sorted(d["mes"] for d in despesas(c, "remuneracao")) == list(range(1, 11))
    assert any("sem deputado em exercício (1)" in a for a in c.avisos)


def test_remuneracao_sem_itens_nao_grava(tmp_path, monkeypatch):
    c = coletor(tmp_path, monkeypatch)
    api(c, {"remuneracoes": []})
    gastos.remuneracao(c)
    assert despesas(c, "remuneracao") == []


def test_itens_diarias_filtra_deputado_e_assessor(tmp_path, monkeypatch):
    c = coletor(tmp_path, monkeypatch)
    registros = [{"id": 1, "beneficiario": "CHARLES BENTO EVANGELISTA", "cargo": "DEPUTADO ESTADUAL", "data_inicio": "2026-03-01", "data_fim": "2026-03-02",
                  "trecho": "Brasília", "motivo": " a  b ", "total": "100,00"},
                 {"id": 2, "beneficiario": "CHARLES BENTO EVANGELISTA", "cargo": "ASSESSOR", "total": "1,00"}]
    itens = gastos.itens_diarias(c, registros, DEPUTADOS[0])
    assert [i["fonte"] for i in itens] == [comum.DIARIA_FONTE.format(id=1)] and itens[0]["valor"] == 100.0 and itens[0]["motivo"] == "a b"


def test_diarias_so_o_ano_corrente_e_relido(tmp_path, monkeypatch):
    c = coletor(tmp_path, monkeypatch)
    monkeypatch.setattr(comum, "PRIMEIRO_ANO", 2025)
    c.gravar([comum.coleta_arquivo("diarias", 2025, date(2026, 1, 2))])
    chamadas = api(c, {"diarias": []})
    gastos.diarias(c)
    assert {p["ano"] for _, p in chamadas} == {2026} and len(chamadas) == 2


def test_vigencia_ordena_inicio_e_fim_trocados():
    assert gastos.vigencia("2027-01-01", "2026-01-01") == ("2026-01-01", "2027-01-01")
    assert gastos.vigencia(None, None) == (None, None)


def test_orgao_grava_por_ano_de_inicio_e_vazio_levanta(tmp_path, monkeypatch):
    c = coletor(tmp_path, monkeypatch)
    contrato = {"id": 5, "numero": "1/2026", "nome_favorecido": "Empresa X Ltda", "cpf_cnpj": "11222333000181", "descricao": "Objeto", "data_inicio": "2026-02-01",
                "data_fim": "2027-02-01", "valor_empenhado": "100,00", "aditivo": [], "url": "http://c.pdf"}
    ata = {"id": 7, "numero": "2", "ano": 2026, "mes": 4, "fornecedor": {"nome": "Y"}, "objeto": "Ata", "carona": False, "url_ata": "http://a.pdf"}
    api(c, {"contratos-e-convenios/contratos": [contrato], "contratos-e-convenios/atas-de-registro-de-preco": [ata]})
    gastos.orgao(c)
    assert sorted(r["tipo"] for r in c.armazem.ler(c.CHAVE, "contrato", 2026)) == ["ata", "contrato"]
    api(c, {"contratos-e-convenios/contratos": [], "contratos-e-convenios/atas-de-registro-de-preco": []})
    with pytest.raises(RuntimeError, match="vazios"):
        gastos.orgao(c)


def test_regras_da_ceap_consolidada_primeiro_e_documentos_ordenados(tmp_path, monkeypatch):
    regra = gastos.regras_da_ceap(LEGISLACOES)
    assert regra["url"] == "http://r1" and regra["ano"] == 2015 and regra["fonte"] == comum.LEGISLACOES_API
    assert [(d["ano"], d["consolidado"]) for d in regra["documentos"]] == [(2015, True), (2022, False)]
    assert gastos.regras_da_ceap({}) is None
    c = coletor(tmp_path, monkeypatch)
    api(c, {"legislacoes": LEGISLACOES})
    gastos.regras(c)
    assert [r["id_fonte"] for r in c.armazem.ler(c.CHAVE, "regra_ressarcimento")] == ["ceap"]
    api(c, {"legislacoes": {}})
    with pytest.raises(RuntimeError, match="não achada"):
        gastos.regras(c)


def test_contratos_de_gastos_registrados():
    assert [c["nome"] for c in go.Coletor.CONTRATOS][-3:] == ["estadual_go_verbas", "estadual_go_remuneracao", "estadual_go_diarias"]
