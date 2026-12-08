import json
from datetime import date

import pytest

from coleta import contratos
from coleta.estaduais.pa import Coletor, comum, gastos, legislativo
from nucleo import ids

HOJE = date(2026, 12, 7)
AMOSTRAS = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"

DEPUTADOS = [
    {"id": "1024", "nome": "Adriano Coelho", "nomeCivil": "Marco Adriano Alburquerque Coelho"},
    {"id": "1011", "nome": "Ana Cunha", "nomeCivil": "Ana Cunha da Silva"},
    {"id": "1030", "nome": "Delegado Nilton Neves", "nomeCivil": "Nilton Neves"},
    {"id": "1040", "nome": "Dr Wanderlan", "nomeCivil": "Wanderlan Quaresma"},
]
DEPUTADOS_SIGEP = [
    {"id": "1021", "nome": "Gustavo Sefer", "nomeCivil": "Gustavo Bemerguy Sefer"},
    {"id": "1011", "nome": "Ana Cunha", "nomeCivil": "Ana Maria do Socorro Magno Cunha"},
    {"id": "1037", "nome": "Torrinho", "nomeCivil": "Francisco Torres de Paula Filho"},
]
CSV_PESSOAL = (
    "Matricula;Nome;Admissao;Exoneracao;Cargo/Funcao;Classificacao;Lotacao;Situacao\n"
    '24201;"ABIAS DA SILVA";01/02/2019;;"FUNCAO PUB. APOIO LEGISLATIVO FPAL-04";"FUNCAO PUB. APOIO LEGISLATIVO";"10430 - GAB. DEP. GUSTAVO SEFER";Ativo\n'
    '15319;"RENATA LIMA";13/02/2017;;;Acolhidos;"10256 - GAB. DEP. ANA CUNHA";Ativo\n'
    '29661;"ANA ASSIS";01/06/2024;31/03/2025;;Estagiarios;"10430 - GAB. DEP. GUSTAVO SEFER";Inativo\n'
    '1606;"JOSE FERREIRA";02/04/1999;;"ASSESSOR LEGISLATIVO DAS-202.3";Comissionados;"88131 - GAB. DEP. TORRINHO TORRES";Ativo\n'
    '777;"MARIA EX";02/04/1999;;"ASSESSOR LEGISLATIVO DAS-202.3";Comissionados;"10358 - GAB. DEP. ELIEL FAUSTINO";Ativo\n'
    '888;"LIDER PT";02/04/1999;;"ASSESSOR DAS-202.3";Comissionados;"10001 - LIDERANCA DO PT";Ativo\n'
)


def amostra(nome):
    return json.loads((AMOSTRAS / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


@pytest.fixture(autouse=True)
def recorte(monkeypatch):
    monkeypatch.setattr(comum, "PRIMEIRO_ANO", 2026)


def grade(linhas, medida="DataItem11"):
    chaves = sorted({k for lin in linhas for k in lin if k != medida})
    mapas = {k: [] for k in chaves}
    dados = {}
    for lin in linhas:
        indices = []
        for k in chaves:
            if lin.get(k) not in mapas[k]:
                mapas[k].append(lin.get(k))
            indices.append(mapas[k].index(lin.get(k)))
        dados[json.dumps(indices)] = {"0": lin.get(medida)}
    return {"EncodeMaps": mapas, "Slices": [{"KeyIds": chaves, "ValueIds": {medida: 0}, "Data": dados}]}


def linha_licitacao(ano, numero, empresa, modalidade="Pregão", objeto="SERVIÇO", data="2026-03-01T00:00:00.0000000", valor=10.0):
    return {"DataItem6": ano, "DataItem0": modalidade, "DataItem2": numero, "DataItem1": objeto, "DataItem9": data,
            "DataItem10": "Homologado", "DataItem11": valor, "DataItem7": empresa}


class Resp:
    def __init__(self, texto="", dados=None):
        self.text, self.content, self._dados = texto, texto.encode("utf-8"), dados

    def json(self):
        return self._dados


class Rede:
    def __init__(self):
        verba, diarias = amostra("estadual_pa_verba_indenizatoria")["DataStorageDTO"], amostra("estadual_pa_diarias")["DataStorageDTO"]
        self.dtos = {"dashboard57": verba, "dashboard58": diarias, "dashboard52": grade([], "DataItem99"), "dashboard59": grade([])}
        self.gabinete = amostra("estadual_pa_verba_gabinete")["html"]
        self.csv = CSV_PESSOAL
        self.pedidos = []

    def json(self, url, params=None, **kw):
        valores = json.loads(params["query"]).get("Filter", [{}])[0].get("values", [[None]])[0][0] if params["query"] != "{}" else None
        self.pedidos.append(("json", params["dashboardId"], valores))
        return {"ItemData": {"DataStorageDTO": self.dtos[params["dashboardId"]]}}

    def post(self, url, data=None, **kw):
        self.pedidos.append(("gabinete", data["anoref"], data["mes"]))
        return Resp(self.gabinete)

    def get(self, url, params=None, **kw):
        self.pedidos.append(("get", url))
        return Resp(self.csv)

    def meses_de_gabinete(self):
        return [int(p[2]) for p in self.pedidos if p[0] == "gabinete"]


def coletor(tmp_path, deputados=DEPUTADOS, hoje=HOJE, completa=False, rede=None):
    c = Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    c.completa = completa
    c.rede = rede or Rede()
    c.get, c.post, c.json = c.rede.get, c.rede.post, c.rede.json
    c.deputados_do_tse = lambda uf: []
    c.armazem.gravar(comum.CHAVE, [legislativo.parlamentar(d["id"], None, d["nome"], d["nomeCivil"], None, None, None, n) for n, d in enumerate(deputados)])
    return c


def ler(c, entidade, ano=None):
    return list(c.armazem.ler(comum.CHAVE, entidade, ano))


def test_coletor_junta_etapas_e_contratos_de_gastos():
    c = Coletor(base=None, registro={})
    assert [nome for nome, _ in c.etapas()][-6:] == ["verba e gabinete", "diárias", "servidores de gabinete", "remuneração", "contratos e licitações", "concluir"]
    assert {d["nome"] for d in c.CONTRATOS} >= {"estadual_pa_verba_indenizatoria", "estadual_pa_diarias", "estadual_pa_verba_gabinete",
                                               "estadual_pa_pessoal_gabinete", "estadual_pa_remuneracao", "estadual_pa_orgao"}


def test_amostras_dos_contratos_conferem():
    for d in gastos.CONTRATOS_GASTOS:
        assert d["html"](amostra(d["nome"])) == ([], []), d["nome"]


def test_linhas_dashboard_e_recorte():
    linhas = gastos.linhas_dashboard(amostra("estadual_pa_verba_indenizatoria")["DataStorageDTO"])
    assert linhas[0]["deputado"] == "Ana Cunha" and linhas[0]["data"] == "2026-10-21" and linhas[0]["conta"] == "INDENIZACAO DE TRANSPORTE"
    assert sorted(lin["valor"] for lin in linhas) == [1607.86, 4238.89]
    dto = {"EncodeMaps": {"DataItem1": ["2026-01-02T00:00:00", "2026-01-03T00:00:00"], "DataItem0": ["A", "B"]},
           "Slices": [{"KeyIds": ["DataItem1", "DataItem0"], "ValueIds": {"DataItem3": 0}, "Data": {"[1,1]": {"0": 5.0}, "[0,0]": {"0": 7.0}, "[1,0]": {"0": 9.0}}}]}
    assert gastos.linhas_dashboard(gastos.recortar_dto(dto, 2)) == [{"data": "2026-01-02", "deputado": "A", "conta": None, "descricao": None, "valor": 7.0},
                                                                    {"data": "2026-01-03", "deputado": "B", "conta": None, "descricao": None, "valor": 5.0}]


def test_itens_verba_e_diarias_filtram_ano_e_deputado(tmp_path):
    linhas = [{"data": "2026-03-05", "deputado": "Ana Cunha", "conta": "INDENIZACOES", "descricao": "X", "valor": 10.0},
              {"data": "2025-03-05", "deputado": "Ana Cunha", "conta": "INDENIZACOES", "descricao": "Y", "valor": 20.0},
              {"data": "2026-03-05", "deputado": "Desconhecido", "conta": "INDENIZACOES", "descricao": "Z", "valor": 30.0}]
    ligados = coletor(tmp_path).ligar([lin["deputado"] for lin in linhas], DEPUTADOS)
    assert [(i["idDeputado"], i["mes"], i["valor"], i["fonte"]) for i in gastos.itens_verba(linhas, ligados, 2026)] == [("1011", 3, 10.0, comum.VERBA_PAGINA)]
    assert [(i["idDeputado"], i["data"], i["motivo"], i["fonte"]) for i in gastos.itens_diarias(linhas, ligados, 2026)] == [
        ("1011", "2026-03-05", "X", comum.DIARIAS_PAGINA)]


def test_parse_gabinetes_do_contrato():
    gabinetes = gastos.parse_gabinetes(amostra("estadual_pa_verba_gabinete")["html"])
    assert gabinetes[0] == {"gabinete": "ADRIANO COELHO", "referencia": "Setembro/2026", "assessores": 48, "total": 122069.17}
    itens = gastos.itens_gabinete(gabinetes, {"ADRIANO COELHO": "1024"}, 9)
    assert itens == [{"idDeputado": "1024", "mes": 9, "categoria": gastos.CATEGORIA_GABINETE, "fornecedor": None, "cnpj": None, "valor": 122069.17,
                      "assessores": 48, "fonte": comum.GABINETE_PAGINA}]


def test_verba_e_gabinete_incremental_completa_e_ano_encerrado(tmp_path, monkeypatch):
    monkeypatch.setattr(comum, "PRIMEIRO_ANO", 2024)
    c1 = coletor(tmp_path, completa=True)
    gastos.verba_e_gabinete(c1)
    assert c1.rede.meses_de_gabinete()[:12] == list(range(1, 13))
    despesas = ler(c1, "despesa", 2026)
    assert sorted({d["tipo"] for d in despesas}) == ["gabinete", "verba"]
    verba = next(d for d in despesas if d["tipo"] == "verba")
    assert (verba["parlamentar"], verba["mes"], verba["categoria"], verba["url"], verba["fonte_id"]) == (
        "1011", 10, "INDENIZACAO DE TRANSPORTE", comum.VERBA_PAGINA, gastos.F_VERBA)
    assert len([d for d in despesas if d["tipo"] == "gabinete"]) == 24
    assert {(r["arquivo"], r["ano"]) for r in ler(c1, "coleta_arquivo")} == {("verbas", 2024), ("verbas", 2025), ("verbas", 2026)}

    c2 = coletor(tmp_path, completa=False)
    gastos.verba_e_gabinete(c2)
    assert c2.rede.meses_de_gabinete() == [11, 12]
    assert [p for p in c2.rede.pedidos if p[0] == "json"] == [("json", "dashboard57", 2025), ("json", "dashboard57", 2026)]
    assert len([d for d in ler(c2, "despesa", 2026) if d["tipo"] == "gabinete"]) == 24

    c3 = coletor(tmp_path, hoje=date(2027, 12, 7), completa=False)
    gastos.verba_e_gabinete(c3)
    assert [p[2] for p in c3.rede.pedidos if p[0] == "json"] == [2026, 2027]


def test_verba_e_gabinete_sem_deputados_falha(tmp_path):
    c = coletor(tmp_path, deputados=[])
    with pytest.raises(RuntimeError, match="sem deputados"):
        gastos.verba_e_gabinete(c)


def test_diarias_grava_por_ano_e_preserva_outros_tipos(tmp_path):
    c = coletor(tmp_path, deputados=[{"id": "2001", "nome": "Martinho Carmona", "nomeCivil": "Martinho Carmona"}, {"id": "2002", "nome": "Dirceu Ten Caten", "nomeCivil": "Dirceu Ten Caten"}])
    gastos.verba_e_gabinete(c)
    antes = len([d for d in ler(c, "despesa", 2026) if d["tipo"] in ("verba", "gabinete")])
    gastos.diarias(c)
    despesas = ler(c, "despesa", 2026)
    diarias = [d for d in despesas if d["tipo"] == "diaria"]
    ultima = max(diarias, key=lambda d: d["data"])
    assert len(diarias) == 2 and ultima["parlamentar"] == "2002" and ultima["data"] == "2026-10-20" and ultima["mes"] == 10
    assert ultima["detalhes"]["motivo"].startswith("REFERENTE A CONCESSAO") and ultima["categoria"] == "DIARIAS NO PAIS"
    assert len([d for d in despesas if d["tipo"] in ("verba", "gabinete")]) == antes
    gastos.diarias(c)
    assert len([d for d in ler(c, "despesa", 2026) if d["tipo"] == "diaria"]) == 2


def test_pessoal_do_contrato_e_csv_exige_colunas():
    linhas = gastos.parse_pessoal_csv(amostra("estadual_pa_pessoal_gabinete")["csv"])
    assert linhas[0]["matricula"] == "24201" and linhas[0]["lotacao"] == "10430 - GAB. DEP. GUSTAVO SEFER" and linhas[0]["situacao"] == "Ativo"
    with pytest.raises(RuntimeError, match="cargo/funcao"):
        gastos.parse_pessoal_csv("Matricula;Nome\n1;X\n")


def test_servidores_do_gabinete_so_ativos_ligados(tmp_path):
    c = coletor(tmp_path)
    itens = gastos.servidores_do_gabinete(c, gastos.parse_pessoal_csv(CSV_PESSOAL), DEPUTADOS_SIGEP)
    assert [(i["idDeputado"], i["matricula"], i["simbolo"]) for i in itens] == [("1011", "15319", "Acolhidos"), ("1021", "24201", "FPAL-04"), ("1037", "1606", "DAS-202.3")]
    assert itens[1]["id"] == ids.gerar_id("srv", "alepa_pa_sigep", "24201")
    assert gastos.simbolo_do_cargo("ASSESSOR LEGISLATIVO DAS-202.3") == "DAS-202.3" and gastos.simbolo_do_cargo(None) is None


def test_servidores_grava_e_sem_ligado_nao_grava(tmp_path):
    c = coletor(tmp_path, deputados=DEPUTADOS_SIGEP)
    gastos.servidores(c)
    registros = ler(c, "servidor")
    assert sorted((r["id_fonte"], r["gabinete_de"], r["cargo"]) for r in registros) == [("15319", "1011", "Acolhidos"), ("1606", "1037", "DAS-202.3"), ("24201", "1021", "FPAL-04")]
    assert ler(c, "coleta_arquivo")[0]["arquivo"] == "gabinete"
    vazio = coletor(tmp_path / "outro", deputados=[{"id": "9", "nome": "Fulano de Tal", "nomeCivil": "Fulano de Tal"}])
    with pytest.raises(RuntimeError, match="nenhum servidor"):
        gastos.servidores(vazio)
    assert ler(vazio, "servidor") == []


def tabela_servidores(*linhas):
    corpo = "".join(f'<tr><td>{m}</td><td><a href="detalhecc.php?mes=T{m}&amp;ano=A{m}&amp;mat=M{m}&amp;tipo=P{m}">{n}</a></td><td>{cargo}</td><td>{lot}</td></tr>'
                    for m, n, cargo, lot in linhas)
    return f"<table><tr><th>MATRÍCULA</th></tr>{corpo}</table>"


class Sigep:
    def __init__(self):
        self.buscas, self.folhas = [], {}
        modelo = amostra("estadual_pa_remuneracao")
        self.filtros, self.detalhe = modelo["filtros"], modelo["detalhe"]

    def get(self, url, params=None, **kw):
        if url == comum_servidores():
            return Resp(self.filtros)
        mat = url.split("mat=M")[1].split("&")[0]
        ano, mes = self.folhas[mat]
        nome_mes = {8: "Agosto", 9: "Setembro", 10: "Outubro"}[mes]
        return Resp(self.detalhe.replace("Outubro/2026", f"{nome_mes}/{ano}"))

    def post(self, url, data=None, **kw):
        self.buscas.append((data["anoref"], data["mes"], data["b_nome"]))
        self.folhas["081309"] = (2026, int(data["mes"]))
        homonimo = ("999", "GUSTAVO SILVA", "ANALISTA", "SECAO")
        sefer = ("081309", "GUSTAVO BEMERGUY SEFER", "DEPUTADO ESTADUAL", "PLENARIO")
        return Resp(tabela_servidores(homonimo, sefer) if "GUSTAVO" in data["b_nome"] else tabela_servidores())


def comum_servidores():
    return gastos.SERVIDORES_URL


def coletor_sigep(tmp_path, hoje, sigep=None):
    sigep = sigep or Sigep()
    c = coletor(tmp_path, deputados=DEPUTADOS_SIGEP[:1], hoje=hoje)
    c.get, c.post, c.sigep = sigep.get, sigep.post, sigep
    return c


def test_remuneracao_do_contrato():
    registro = amostra("estadual_pa_remuneracao")
    assert gastos.ultimo_mes_publicado(registro["filtros"]) == (2026, 10)
    linhas, _ = gastos.parse_servidores(registro["lista"])
    assert linhas[0]["cargo"] == "DEPUTADO ESTADUAL" and linhas[0]["detalhe"].startswith("detalhecc.php?mes=") and "&amp;" not in linhas[0]["detalhe"]
    folha = gastos.parse_detalhe(registro["detalhe"])
    assert (folha["ano"], folha["mes"]) == (2026, 10)
    assert folha["valores"]["total bruto"] == 34774.64 and folha["valores"]["total liquido"] == 25049.11 and folha["valores"]["descontos"] == 9725.53
    assert gastos.componentes_remuneracao(folha["valores"]) == {"Remuneração": 34774.64, "Descontos": 9725.53}
    with pytest.raises(RuntimeError, match="filtros"):
        gastos.ultimo_mes_publicado("<html></html>")


def test_termos_de_busca_sem_acento_e_sem_titulo():
    termos = gastos.termos_de_busca({"nome": "Dr. Wanderlán", "nomeCivil": "Wanderlan Augusto Brandão Quaresma"})
    assert termos[:2] == ["WANDERLAN AUGUSTO BRANDAO QUARESMA", "DR. WANDERLAN"] and "DR" not in termos


def test_remuneracao_do_mes_filtra_cargo_e_guarda_busca(tmp_path):
    c = coletor_sigep(tmp_path, date(2026, 11, 1))
    buscas = {}
    itens = gastos.remuneracao_do_mes(c, 2026, 10, DEPUTADOS_SIGEP[:1], buscas)
    assert itens == [{"idDeputado": "1021", "mes": 10, "bruto": 34774.64, "liquido": 25049.11,
                      "componentes": {"Remuneração": 34774.64, "Descontos": 9725.53}, "fonte": gastos.SERVIDORES_PAGINA}]
    assert buscas == {"1021": "GUSTAVO BEMERGUY SEFER"}
    assert c.sigep.buscas == [("26", "10", "GUSTAVO BEMERGUY SEFER")]


def test_remuneracao_do_mes_avisa_deputado_sem_linha(tmp_path):
    c = coletor_sigep(tmp_path, date(2026, 11, 1))
    deputados = [DEPUTADOS_SIGEP[0], {"id": "1099", "nome": "Fulano Sem Folha", "nomeCivil": "Fulano Sem Folha"}]
    itens = gastos.remuneracao_do_mes(c, 2026, 10, deputados, {})
    assert [i["idDeputado"] for i in itens] == ["1021"] and any("Fulano Sem Folha" in a for a in c.avisos)


def test_remuneracao_incremental_e_ano_encerrado(tmp_path, monkeypatch):
    monkeypatch.setattr(gastos, "PRIMEIRO_MES_REMUNERACAO", (2026, 8))
    c1 = coletor_sigep(tmp_path, date(2026, 11, 1))
    gastos.remuneracao(c1)
    despesas = [d for d in ler(c1, "despesa", 2026) if d["tipo"] == "remuneracao"]
    assert sorted(d["mes"] for d in despesas) == [8, 9, 10] and despesas[0]["valor"] == 34774.64 and despesas[0]["detalhes"]["liquido"] == 25049.11
    marca = ler(c1, "coleta_arquivo", 2026)[0]
    assert set(marca["detalhes"]["meses"]) == {"2026-08", "2026-09", "2026-10"} and marca["detalhes"]["buscas"] == {"1021": "GUSTAVO BEMERGUY SEFER"}

    c2 = coletor_sigep(tmp_path, date(2026, 11, 2))
    gastos.remuneracao(c2)
    assert sorted(m for _, m, _ in c2.sigep.buscas) == ["09", "10"]
    marca = ler(c2, "coleta_arquivo", 2026)[0]
    assert marca["detalhes"]["meses"]["2026-08"] == "2026-11-01" and marca["detalhes"]["meses"]["2026-10"] == "2026-11-02"
    assert len([d for d in ler(c2, "despesa", 2026) if d["tipo"] == "remuneracao"]) == 3

    c3 = coletor_sigep(tmp_path, date(2028, 11, 2))
    c3.get = lambda url, **kw: Resp(c3.sigep.filtros)
    gastos.remuneracao(c3)
    assert c3.sigep.buscas == []


def test_remuneracao_mes_sem_deputado_levanta_e_nao_grava(tmp_path, monkeypatch):
    monkeypatch.setattr(gastos, "PRIMEIRO_MES_REMUNERACAO", (2026, 10))
    c = coletor_sigep(tmp_path, date(2026, 11, 1))
    c.post = lambda url, data=None, **kw: Resp(tabela_servidores())
    with pytest.raises(RuntimeError, match="sem nenhum deputado"):
        gastos.remuneracao(c)
    assert ler(c, "despesa", 2026) == []


def test_orgao_do_contrato():
    registro = amostra("estadual_pa_orgao")
    contratos_ = gastos.itens_contratos(gastos.celulas_grade(registro["contratos"]))
    atas = gastos.itens_atas_registro(gastos.celulas_grade(registro["licitacoes"]))
    assert contratos_ and atas
    assert all(i["tipo"] == "contrato" and i["cnpj"] is None and i["valor"] is None and i["fonte"] == comum.CONTRATOS_PAGINA for i in contratos_.values())
    assert all(i["tipo"] == "ata_registro" and i["cnpj"] is None and i["fonte"] == comum.LICITACOES_PAGINA for i in atas.values())
    assert all(iid.startswith("ctr_") for iid in contratos_ | atas)
    outras = gastos.itens_licitacoes(gastos.celulas_grade(registro["outras"]))
    assert outras and all(iid.startswith("lic_") and i["fonte"] == comum.LICITACOES_PAGINA and i["cnpj"] is None for iid, i in outras.items())


def test_itens_do_orgao_filtra_e_agrupa_por_ano(monkeypatch):
    monkeypatch.setattr(comum, "PRIMEIRO_ANO", 2025)
    linhas = [
        {"DataItem5": 7, "DataItem1": "2026-07-30T00:00:00.0000000", "DataItem2": "Em andamento", "DataItem8": "011/2026", "DataItem4": "EMPRESA A LTDA",
         "DataItem3": "008/2026 Pregão", "DataItem0": " Licença  de software"},
        {"DataItem5": 8, "DataItem1": "2022-01-10T00:00:00.0000000", "DataItem4": "EMPRESA B", "DataItem3": "001/2022 Dispensa", "DataItem0": "x"},
        {"DataItem5": 9, "DataItem1": None, "DataItem4": "EMPRESA C"},
    ]
    contratos_ = gastos.itens_contratos(linhas)
    assert len(contratos_) == 2
    item = next(i for i in contratos_.values() if i["idFonte"] == 7)
    assert (item["modalidade"], item["numeroModalidade"], item["objeto"], item["numero"]) == ("Pregão", "008/2026", "Licença de software", "011/2026")
    licitacoes = [linha_licitacao("2026", "003", "FAX LTDA", objeto="DISPÕE SOBRE REGISTRO DE PREÇOS PARA MEDALHAS", data="2026-02-27T00:00:00.0000000", valor=128310.23),
                  linha_licitacao("2026", "004", "OUTRA", objeto="CONTRATAÇÃO DE SERVIÇO"),
                  linha_licitacao("0", "005", "TINTAS SA", objeto="REGISTRO DE PRECOS DE TINTA", data="2025-05-02T00:00:00.0000000")]
    atas = gastos.itens_atas_registro(licitacoes)
    assert sorted(i["idFonte"] for i in atas.values()) == ["2025|Pregão|005", "2026|Pregão|003"]
    ata = next(i for i in atas.values() if i["idFonte"] == "2026|Pregão|003")
    assert (ata["valor"], ata["numeroModalidade"], ata["situacao"], ata["inicio"]) == (128310.23, "003/2026", "Homologado", "2026-02-27")
    assert sorted(gastos.orgao_por_ano(contratos_ | atas)) == [2025, 2026]


def test_itens_licitacoes_deixa_atas_de_fora_e_separa_empresas_do_mesmo_numero():
    linhas = [linha_licitacao("2026", "001", "CLARO S.A", "Dispensa", valor=0.0), linha_licitacao("2026", "001", "VIVO LTDA", "Dispensa"),
              linha_licitacao("2026", "001", "VIVO LTDA.", "Dispensa", objeto="SERVIÇO DE NOVO"),
              linha_licitacao("2026", "002", "TINTAS SA", objeto="REGISTRO DE PREÇOS DE TINTA"), linha_licitacao("2022", "003", "VELHA SA")]
    itens = gastos.itens_licitacoes(linhas)
    assert sorted(i["idFonte"] for i in itens.values()) == ["2022|Pregão|003|VELHA", "2026|Dispensa|001|CLARO", "2026|Dispensa|001|VIVO"]
    assert set(itens) == set(gastos.itens_licitacoes(linhas[::-1]))
    claro = next(i for i in itens.values() if i["vencedor"] == "CLARO S.A")
    assert (claro["tipo"], claro["procedimento"], claro["valorEstimado"], claro["data"]) == ("contratacao_direta", "001/2026", None, "2026-03-01")
    assert list(gastos.licitacoes_por_ano(itens)) == [2026]


def test_sem_par_repetido_apaga_data_e_valor_iguais_em_muitas_empresas_de_anos_diferentes():
    repetidas = [linha_licitacao(str(2021 + n % 2), f"{n:03}", f"EMPRESA {n}") for n in range(gastos.PAR_REPETIDO_EMPRESAS)]
    boa = linha_licitacao("2026", "100", "OUTRA", valor=20.0)
    limpas = gastos.sem_par_repetido([*repetidas, boa])
    assert limpas[-1] == boa
    assert all(x["DataItem9"] is None and x["DataItem11"] is None and x["parRepetido"] for x in limpas[:-1])
    assert gastos.sem_par_repetido(repetidas[:-1]) == repetidas[:-1]
    item = next(iter(gastos.itens_licitacoes(limpas[:1]).values()))
    assert (item["ano"], item["data"], item["valorEstimado"], item["parRepetido"]) == (2021, None, None, True)


def contratos_da_grade():
    return grade([{"DataItem5": 7, "DataItem1": "2026-07-30T00:00:00.0000000", "DataItem2": "Em andamento", "DataItem8": "011/2026", "DataItem4": "EMPRESA A LTDA",
                   "DataItem3": "008/2026 Pregão", "DataItem0": "Licença"},
                  {"DataItem5": 8, "DataItem1": "2025-01-10T00:00:00.0000000", "DataItem4": "EMPRESA B", "DataItem3": "001/2025 Dispensa", "DataItem0": "x"}], "DataItem99")


def licitacoes_da_grade():
    return grade([linha_licitacao("2026", "003", "FAX LTDA", objeto="REGISTRO DE PREÇOS DE MEDALHAS", valor=100.0),
                  linha_licitacao("2026", "004", "OUTRA", "Dispensa", objeto="SERVIÇO"), linha_licitacao("2025", "010", "TINTAS SA", objeto="TINTA")])


def test_orgao_grava_por_ano_sem_apagar_o_outro_tipo(tmp_path, monkeypatch):
    monkeypatch.setattr(comum, "PRIMEIRO_ANO", 2025)
    c = coletor(tmp_path)
    c.rede.dtos["dashboard52"], c.rede.dtos["dashboard59"] = contratos_da_grade(), licitacoes_da_grade()
    gastos.orgao(c)
    por_tipo = {ano: sorted(r["tipo"] for r in ler(c, "contrato", ano)) for ano in (2025, 2026)}
    assert por_tipo == {2025: ["contrato", "licitacao"], 2026: ["ata", "contrato", "dispensa"]}
    contrato = next(r for r in ler(c, "contrato", 2026) if r["tipo"] == "contrato")
    assert (contrato["id_fonte"], contrato["numero"], contrato["fornecedor"], contrato["inicio"], contrato["detalhes"]) == (
        "7", "011/2026", "EMPRESA A LTDA", "2026-07-30", {"modalidade": "Pregão", "numeroModalidade": "008/2026", "situacao": "Em andamento"})
    dispensa = next(r for r in ler(c, "contrato", 2026) if r["tipo"] == "dispensa")
    assert dispensa["id_fonte"] == "2026|Dispensa|004|OUTRA" and dispensa["valor"] == 10.0 and dispensa["numero"] == "004/2026"
    assert {(r["arquivo"], r["ano"]) for r in ler(c, "coleta_arquivo")} == {("orgao", 2025), ("orgao", 2026), ("licitacoes", 2025), ("licitacoes", 2026)}
    c.rede.dtos["dashboard52"] = grade([], "DataItem99")
    c.rede.dtos["dashboard59"] = grade([])
    with pytest.raises(RuntimeError, match="contratos"):
        gastos.orgao(c)
    assert len(ler(c, "contrato", 2026)) == 3


def test_orgao_painel_vazio_sem_dados_anteriores_nao_falha(tmp_path):
    c = coletor(tmp_path)
    gastos.orgao(c)
    assert ler(c, "contrato") == []


def test_prazo_esgotado_guarda_o_estado_e_termina(tmp_path):
    c = Coletor(base=tmp_path / "base", hoje=HOJE, registro={}, prazo_min=0)
    c.armazem.gravar(comum.CHAVE, [legislativo.parlamentar("1024", None, "Adriano Coelho", None, None, None, None, 0)])
    c.etapas = lambda: [("verba e gabinete", lambda: gastos.verba_e_gabinete(c)), ("diárias", lambda: gastos.diarias(c))]
    assert c.rodar() == 0
    assert any("prazo esgotado" in a and "diárias" in a for a in c.avisos)
    assert c.armazem.estado(comum.CHAVE)["etapas_falhas"] == ["verba e gabinete"]
