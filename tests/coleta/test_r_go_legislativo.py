import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais import go
from coleta.estaduais.go import comum, legislativo

HOJE = date(2026, 10, 22)
FIX = Path(contratos.SCRIPTS).parent / "tests" / "fixtures" / "contratos"

DEPUTADOS = [
    {"id": "117", "nome": "Charles Bento", "nomeCivil": "Charles Bento Evangelista", "foto": None, "email": None, "titular": True, "partido": "MDB", "fonte": comum.PERFIL_URL.format(id=117)},
    {"id": "808", "nome": "Alessandro Moreira", "nomeCivil": "Alessandro Moreira dos Santos", "foto": None, "email": None, "titular": True, "partido": "PRD",
     "fonte": comum.PERFIL_URL.format(id=808)},
    {"id": "6", "nome": "Cristóvão Tormin", "nomeCivil": "Cristóvão Tormin", "foto": None, "email": None, "titular": True, "partido": None, "fonte": comum.PERFIL_URL.format(id=6)},
]


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


class Resposta:
    def __init__(self, dados=None, total=None, status=200, texto=""):
        self.dados, self.status_code, self.text = dados, status, texto
        self.headers = {"TotalLinhas": str(total)} if total is not None else {}

    def json(self):
        return self.dados


def erro_http(status):
    e = RuntimeError(str(status))
    e.response = SimpleNamespace(status_code=status)
    return e


class Api:
    """Troca `Coletor.get`: `rotas` mapeia o caminho (depois de `comum.API`, ou a URL inteira) a uma resposta, a lista de respostas ou a função dos parâmetros."""

    def __init__(self, rotas):
        self.rotas, self.chamadas = rotas, []

    def __call__(self, url, params=None, timeout=None, **kw):
        caminho = url.removeprefix(comum.API + "/")
        self.chamadas.append((caminho, dict(params or {})))
        rota = self.rotas[caminho]
        if isinstance(rota, list):
            rota = rota.pop(0)
        if isinstance(rota, Exception):
            raise rota
        return rota(params or {}) if callable(rota) else rota

    def de(self, caminho):
        return [p for c, p in self.chamadas if c == caminho]


def coletor(tmp_path, api=None, hoje=HOJE, deputados=DEPUTADOS, completa=False):
    c = go.Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    if deputados:
        c.gravar([comum.parlamentar(d, n) for n, d in enumerate(deputados)])
    if not completa:
        c.estado["completaEm"] = (hoje.replace(day=1)).isoformat()
        c.completa = False
    if api is not None:
        c.get = api
    return c


def registros(c, entidade, ano=None):
    return list(c.armazem.ler(c.CHAVE, entidade, ano))


def linha_votacao(pauta, parlamentar, voto="SIM", ano="2025", tipo="NOMINAL", resultado="APROVADO"):
    return {"pauta_id": pauta, "parlamentar": parlamentar, "tipo_voto": voto, "tipo_votacao": tipo, "mes": 5.0, "data_sessao": f"{ano}-05-29",
            "resultado_votacao": resultado, "ementa_projeto": "AUTOR - X\nASSUNTO - Y"}


# ---------------------------------------------------------------- contratos, rede e deputados

def test_contratos_registrados():
    nomes = [c["nome"] for c in go.Coletor.CONTRATOS]
    assert nomes == ["estadual_go_lista", "estadual_go_perfil", "estadual_go_requerimentos", "estadual_go_votacoes", "estadual_go_verbas", "estadual_go_remuneracao",
                     "estadual_go_diarias"]
    for c in go.Coletor.CONTRATOS:
        falhas, _ = c["html"](amostra(c["nome"]))
        assert falhas == [], c["nome"]


def test_parse_lista_e_perfil():
    lista = legislativo.parse_lista(amostra("estadual_go_lista")["html"])
    assert lista[0]["id"].isdigit() and lista[0]["nome"] and lista[0]["partido"] and len(lista[0]["partido"]) <= 12
    perfil = legislativo.parse_perfil(amostra("estadual_go_perfil")["html"])
    assert perfil["nomeCivil"] and perfil["foto"].startswith("https://") and "@" in perfil["email"]


def test_parse_lista_partido_em_sigla():
    html = ('<table><tr data-target="search.filterable" data-filter-key="x"><td data-title="Nome">'
            '<a class="link" href=/deputados/perfil/117>Charles Bento</a></td>'
            '<td data-title="Partido"> MOVIMENTO DEMOCRÁTICO BRASILEIRO (MDB)</td>'
            '<td><a href="mailto:charlesbento@al.go.leg.br" target="_blank">x</a></td></tr></table>')
    assert legislativo.parse_lista(html) == [{"id": "117", "nome": "Charles Bento", "partido": "MDB", "email": "charlesbento@al.go.leg.br"}]


def test_montar_deputados_usa_perfil_e_ordena():
    lista = [{"id": "808", "nome": "Alessandro Moreira", "partido": "PRD", "email": "a@x"}, {"id": "117", "nome": "Charles Bento", "partido": "MDB", "email": "c@x"}]
    perfis = {"117": {"nomeCivil": "Charles Bento Evangelista", "foto": "http://f", "email": None}}
    deputados = legislativo.montar_deputados(lista, perfis)
    assert [d["id"] for d in deputados] == ["808", "117"]
    assert deputados[0]["nomeCivil"] is None and deputados[0]["email"] == "a@x"
    assert deputados[1]["nomeCivil"] == "Charles Bento Evangelista" and deputados[1]["email"] == "c@x"
    assert deputados[1]["fonte"] == "https://portal.al.go.leg.br/deputados/perfil/117"


def test_parsers_e_conversoes_com_entrada_vazia():
    assert legislativo.sigla_partido("") is None
    assert legislativo.parse_lista("") == []
    assert legislativo.parse_perfil("") == {"nomeCivil": None, "foto": None, "email": None}
    assert comum.float_ou_zero("abc") == 0.0 and comum.float_ou_zero(None) == 0.0 and comum.float_ou_zero("1,5") == 1.5


def test_paginar_para_no_total_de_linhas(tmp_path):
    api = Api({"x": [Resposta([{"id": 1}, {"id": 2}], total=3), Resposta([{"id": 3}], total=3)]})
    assert comum.paginar(coletor(tmp_path, api), "x", ano=2026) == [{"id": 1}, {"id": 2}, {"id": 3}]
    assert [p["pagina"] for p in api.de("x")] == [1, 2]


def test_paginar_para_em_pagina_vazia_ou_repetida(tmp_path):
    assert comum.paginar(coletor(tmp_path, Api({"x": [Resposta([{"id": 1}]), Resposta([])]})), "x") == [{"id": 1}]
    assert comum.paginar(coletor(tmp_path, Api({"x": [Resposta([{"id": 1}]), Resposta([{"id": 1}])]})), "x") == [{"id": 1}]


def test_paginar_propaga_erro_de_pagina(tmp_path):
    api = Api({"x": [Resposta([{"id": 1}], total=5), erro_http(500)]})
    with pytest.raises(RuntimeError, match="500"):
        comum.paginar(coletor(tmp_path, api), "x")


def test_pegar_repete_depois_de_403(tmp_path, monkeypatch):
    esperas = []
    monkeypatch.setattr(comum.time, "sleep", esperas.append)
    api = Api({"x": [erro_http(403), Resposta([{"id": 1}])]})
    assert comum.pegar_json(coletor(tmp_path, api), "x") == [{"id": 1}]
    assert esperas == [comum.PAUSA_403]


def test_pegar_esgota_as_tentativas_no_403(tmp_path, monkeypatch):
    monkeypatch.setattr(comum.time, "sleep", lambda *_: None)
    api = Api({"x": [erro_http(403) for _ in range(4)]})
    with pytest.raises(RuntimeError, match="403"):
        comum.pegar_json(coletor(tmp_path, api), "x")
    assert len(api.chamadas) == 4


def test_pegar_erro_que_nao_e_403_nao_repete(tmp_path):
    api = Api({"x": [erro_http(500), Resposta([{"id": 1}])]})
    with pytest.raises(RuntimeError, match="500"):
        comum.pegar_json(coletor(tmp_path, api), "x")
    assert len(api.chamadas) == 1


def test_pegar_html_devolve_o_texto(tmp_path):
    c = coletor(tmp_path)
    c.get = lambda url, **kw: Resposta(texto="<p>oi</p>")
    assert comum.pegar_html(c, "http://x") == "<p>oi</p>"


def test_deputados_grava_e_ficha_so_para_quem_nao_tem_nome_civil(tmp_path, monkeypatch):
    c = coletor(tmp_path, deputados=[DEPUTADOS[0]])
    monkeypatch.setattr(legislativo, "parse_lista", lambda html: [{"id": "117", "nome": "Charles Bento", "partido": "MDB", "email": None},
                                                                  {"id": "808", "nome": "Alessandro Moreira", "partido": "PRD", "email": None}])
    lidas = []
    monkeypatch.setattr(comum, "pegar_html", lambda c_, url: lidas.append(url) or "")
    monkeypatch.setattr(legislativo, "parse_perfil", lambda html: {"nomeCivil": "Alessandro Moreira dos Santos", "foto": "f2.jpg", "email": None})
    legislativo.deputados(c)
    assert lidas == [comum.LISTA_URL, comum.PERFIL_URL.format(id="808")]
    por_id = {d["id"]: d for d in comum.deputados(c)}
    assert por_id["117"]["nomeCivil"] == "Charles Bento Evangelista" and por_id["808"]["foto"] == "f2.jpg"
    assert [d["id"] for d in comum.deputados(c)] == ["808", "117"]


def test_deputados_avisa_ficha_que_falha_e_lista_vazia(tmp_path, monkeypatch):
    c = coletor(tmp_path, deputados=None)
    monkeypatch.setattr(legislativo, "parse_lista", lambda html: [{"id": "808", "nome": "Alessandro Moreira", "partido": "PRD", "email": None}])

    def pegar_html(c_, url):
        if url == comum.LISTA_URL:
            return ""
        raise RuntimeError("ficha fora do ar")

    monkeypatch.setattr(comum, "pegar_html", pegar_html)
    legislativo.deputados(c)
    assert [d["id"] for d in comum.deputados(c)] == ["808"] and comum.deputados(c)[0]["nomeCivil"] is None
    assert "GO: ficha de Alessandro Moreira: ficha fora do ar" in c.avisos
    monkeypatch.setattr(legislativo, "parse_lista", lambda html: [])
    legislativo.deputados(c)
    assert "GO: portal.al.go.leg.br sem deputados em exercício" in c.avisos
    assert [d["id"] for d in comum.deputados(c)] == ["808"]


def test_etapas_sem_deputados_avisam_e_nao_leem_a_rede(tmp_path):
    api = Api({})
    c = coletor(tmp_path, api, deputados=None)
    legislativo.votacoes(c)
    legislativo.requerimentos(c)
    assert api.chamadas == [] and len(c.avisos) == 2


# ---------------------------------------------------------------- votações

def test_montar_votacoes_agrupa_por_pauta_e_ignora_secreto():
    linhas = [linha_votacao(1, "Charles Bento"), linha_votacao(1, "CRISTÓVÃO TORMIN", "NAO"), linha_votacao(1, "Fulano"),
              linha_votacao(1, "Alessandro Moreira", "ABSTENCAO"), linha_votacao(2, "Charles Bento", "SECRETO", tipo="SECRETA"),
              linha_votacao(3, "Charles Bento", resultado="REJEITADO")]
    ligacao = {"Charles Bento": "117", "CRISTÓVÃO TORMIN": "6", "Alessandro Moreira": "808"}
    votacoes, materias = legislativo.montar_votacoes(linhas, ligacao, 2025)
    assert set(votacoes) == {"1", "3"}
    v = votacoes["1"]
    assert (v["sim"], v["nao"], v["abstencoes"], v["aprovada"]) == (2, 1, 1, True)
    assert v["votos"] == [["117", "Sim"], ["6", "Não"], ["808", "Abstenção"]]
    assert v["fonte"].endswith("votacoes?tipo=detalhes&ano=2025&mes=5") and votacoes["3"]["aprovada"] is False
    assert materias["1"]["ementa"] == "AUTOR - X ASSUNTO - Y" and materias["1"]["ano"] == 2025


def test_montar_votacoes_pauta_sem_voto_ligado():
    votacoes, materias = legislativo.montar_votacoes([linha_votacao(1, "Fulano Qualquer")], {}, 2025)
    assert votacoes["1"]["sim"] == 1 and votacoes["1"]["votos"] == [] and materias["1"]["ano"] == 2025


def test_votacoes_primeira_leitura_vai_desde_2023_e_grava_por_ano(tmp_path):
    por_ano = {2023: [linha_votacao(1, "Charles Bento", ano="2023")], 2024: [], 2025: [linha_votacao(2, "Charles Bento"), linha_votacao(2, "Fulano Qualquer")],
               2026: [linha_votacao(3, "Cristóvão Tormin", "NAO", ano="2026")]}
    api = Api({"votacoes.json": lambda p: Resposta(por_ano[p["ano"]])})
    c = coletor(tmp_path, api)
    legislativo.votacoes(c)
    assert [p["ano"] for p in api.de("votacoes.json")] == [2023, 2024, 2025, 2026]
    assert {a: [v["id_fonte"] for v in registros(c, "votacao", a)] for a in c.armazem.anos(c.CHAVE, "votacao")} == {2023: ["1"], 2025: ["2"], 2026: ["3"]}
    votos = [(v["parlamentar"], v["voto"]) for v in comum.por_ordem(registros(c, "voto", 2025))]
    assert votos == [("117", "Sim"), ("sem-nome", "Sim")]
    assert registros(c, "votacao", 2025)[0]["detalhes"] == {"aprovada": True, "sim": 2, "nao": 0, "abstencoes": 0}
    assert [p["id_fonte"] for p in registros(c, "proposicao", 2025)] == ["votada|2"]
    assert any("Sem Nome (1)" in a for a in c.avisos)


def test_votacoes_de_anos_encerrados_vem_do_armazem(tmp_path):
    c = coletor(tmp_path)
    c.gravar([comum.votacao("1", {"data": "2023-05-02", "votos": [["117", "Sim"]]}), *comum.votos("1", {"data": "2023-05-02", "votos": [["117", "Sim"]]}),
              comum.materia_votada("1", {"ano": 2023, "ementa": "a"}), comum.votacao("2", {"data": "2025-05-02", "votos": []}),
              comum.materia_votada("2", {"ano": 2025, "ementa": "b"})])
    api = Api({"votacoes.json": lambda p: Resposta([])})
    c.get = api
    legislativo.votacoes(c)
    assert [p["ano"] for p in api.de("votacoes.json")] == [2025, 2026]
    assert [v["id_fonte"] for v in registros(c, "votacao")] == ["1"] and [v["votacao"] for v in registros(c, "voto")] == ["1"]
    assert [p["id_fonte"] for p in registros(c, "proposicao")] == ["votada|1"]


def test_votacoes_erro_da_fonte_propaga_e_nao_grava(tmp_path):
    api = Api({"votacoes.json": erro_http(500)})
    c = coletor(tmp_path, api)
    with pytest.raises(RuntimeError, match="500"):
        legislativo.votacoes(c)
    assert not registros(c, "votacao")


def test_votacoes_prazo_esgotado_propaga(tmp_path):
    api = Api({"votacoes.json": PrazoEsgotado("fim")})
    with pytest.raises(PrazoEsgotado):
        legislativo.votacoes(coletor(tmp_path, api))


# ---------------------------------------------------------------- requerimentos

REQUERIMENTO = {"id": 34455, "numero": 1815, "deputado": {"nome": "Charles Bento Evangelista"}, "tipo_requerimento": {"descricao": "Conhecimento e Providência"},
                "etapa": {"descricao": "Aprovado"}, "url_download": "https://saba.al.go.leg.br/x"}


def test_itens_requerimentos_so_de_deputado_ligado():
    registros_api = [REQUERIMENTO, {"id": 2, "numero": 1, "deputado": {"nome": "Ex Deputado"}, "tipo_requerimento": None, "etapa": None, "url_download": None}]
    materias = legislativo.itens_requerimentos(registros_api, {"Charles Bento Evangelista": "117"}, 2023)
    assert list(materias) == ["34455"]
    m = materias["34455"]
    assert m["idsDeputados"] == ["117"] and m["situacao"] == "Aprovado" and m["linkTexto"] == "https://saba.al.go.leg.br/x"
    assert m["ementa"] == "Requerimento nº 1815: Conhecimento e Providência" and m["ano"] == 2023


def test_requerimentos_grava_o_ano_e_nao_le_ano_lido(tmp_path):
    api = Api({"requerimentos": [Resposta([REQUERIMENTO], total=1)]})
    c = coletor(tmp_path, api)
    legislativo.requerimentos(c)
    (p,) = registros(c, "proposicao", 2023)
    assert p["id_fonte"] == "requerimento|34455" and p["detalhes"]["idsDeputados"] == ["117"] and p["situacao"] == "Aprovado"
    assert comum.coleta_lida(c, "materias", 2023)["coletado_em"] == "2026-10-22"
    legislativo.requerimentos(c)
    assert len(api.chamadas) == 1


def test_requerimentos_completa_velha_le_de_novo_e_mantem_as_votadas(tmp_path):
    api = Api({"requerimentos": [Resposta([REQUERIMENTO]), Resposta([REQUERIMENTO])]})
    c = coletor(tmp_path, api)
    c.gravar([comum.materia_votada("9", {"ano": 2023, "ementa": "x"})])
    legislativo.requerimentos(c)
    c.completa = True
    legislativo.requerimentos(c)
    assert len(api.chamadas) == 2
    assert sorted(p["id_fonte"] for p in registros(c, "proposicao", 2023)) == ["requerimento|34455", "votada|9"]


def test_conferir_com_falhas():
    assert legislativo.conferir_lista({"html": ""}) == (["lista de deputados sem linhas com /deputados/perfil/<id>"], [])
    sem_partido = '<tr data-target="search.filterable"><td><a href=/deputados/perfil/1>Fulano</a></td></tr>'
    assert legislativo.conferir_lista({"html": sem_partido}) == (["linha da lista sem partido"], [])
    assert legislativo.conferir_perfil({"html": ""}) == (["ficha sem nomeCivil", "ficha sem foto", "ficha sem email"], [])
    conferir = legislativo.conferir_campos("id", "numero")
    assert conferir([]) == (["resposta sem itens"], [])
    assert conferir([{"id": 1}]) == (["item sem numero"], [])


def test_rodar_todas_as_etapas_e_registra_a_que_falha(tmp_path, monkeypatch):
    c = coletor(tmp_path, deputados=None)
    chamadas = []
    monkeypatch.setattr(legislativo, "deputados", lambda c_: chamadas.append("deputados"))

    def votacoes(c_):
        raise RuntimeError("fora do ar")

    monkeypatch.setattr(legislativo, "votacoes", votacoes)
    for modulo, nome in ((legislativo, "requerimentos"), (go.gastos, "verbas"), (go.gastos, "remuneracao"), (go.gastos, "diarias"), (go.gastos, "orgao"), (go.gastos, "regras")):
        monkeypatch.setattr(modulo, nome, lambda c_, _n=nome: chamadas.append(_n))
    assert c.rodar() == 0
    assert chamadas == ["deputados", "requerimentos", "verbas", "remuneracao", "diarias", "orgao", "regras"]
    assert c.estado["etapas_falhas"] == ["votações"] and "estaduais-go: votações: fora do ar" in c.avisos
    assert "completaEm" not in c.armazem.estado(c.CHAVE) or c.armazem.estado(c.CHAVE)["completaEm"] == HOJE.replace(day=1).isoformat()
