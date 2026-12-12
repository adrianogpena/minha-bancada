import json
import shutil

import pytest

from acompanhar import eventos as h
from acompanhar.eventos import Arvore


class Rodadas:
    """Duas árvores de `dados/` (a execução anterior e a atual) em pastas de mentira."""

    def __init__(self, raiz):
        self.raiz = raiz
        self.antes = Arvore(raiz / "antes")
        self.depois = Arvore(raiz / "depois")

    def salvar(self, caminho, obj, lado="depois"):
        arq = getattr(self, lado).raiz / caminho.removeprefix("dados/")
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(obj), encoding="utf-8")

    def avancar(self):
        """A execução atual vira a anterior; a atual começa igual a ela."""
        shutil.rmtree(self.antes.raiz, ignore_errors=True)
        shutil.copytree(self.depois.raiz, self.antes.raiz)

    def dia(self, data, *args, **kw):
        return h.dia(data, self.antes, self.depois, *args, **kw)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Duas execuções de dados, para o registro comparar."""
    r = Rodadas(tmp_path)
    antes = lambda c, o: r.salvar(c, o, "antes")  # noqa: E731
    antes("dados/proposicoes/1.json", {"itens": [{"id": 10, "siglaTipo": "PL", "numero": 1, "ano": 2026, "ementa": "Antiga"}]})
    antes("dados/proposicoes_detalhe.json", {"10": {"situacao": "Aguardando", "tramitacao": "Apresentação", "dataSituacao": "2026-01-01"}})
    antes("dados/estaduais/AC/deputados.json", {"host": "sapl.al.ac.leg.br", "deputados": [{"id": 28, "nome": "ANTONIA SALES"}]})
    antes("dados/estaduais/AC/materias_2026.json", {"materias": {"5": {"ano": 2026, "numero": 1, "tipo": "PL", "tipoDescricao": "Projeto de Lei", "ementa": "Antigo", "situacao": "Em tramitação", "idsDeputados": [28], "dataApresentacao": "2026-01-02"}}})
    antes("dados/senado_materias.json", {"7": {"situacao": "", "dataSituacao": "2026-01-01"}, "8": {"situacao": "A", "dataSituacao": "2026-01-01"}})
    antes("dados/executivo.json", [{"id": 3, "tipo": "PL", "numero": 9, "ano": 2026, "ementa": "Do Executivo", "situacao": "Aguardando", "dataSituacao": "2026-01-01"}])
    antes("dados/tse/2026/AC.json", [{"sequencial": "1", "nome": "Fulano", "urna": "Fu", "cargo": "DEPUTADO ESTADUAL", "partido": "X", "uf": "AC", "situacao": "eleito", "resultado": "Eleito"}])
    r.salvar("dados/proposicoes/1.json", {"itens": [{"id": 10, "siglaTipo": "PL", "numero": 1, "ano": 2026, "ementa": "Antiga"},
                                                    {"id": 11, "siglaTipo": "REQ", "numero": 2, "ano": 2026, "ementa": "Requerimento novo"}]})
    r.salvar("dados/proposicoes_detalhe.json", {"10": {"situacao": "Aprovada", "tramitacao": "Aprovação", "dataSituacao": "2026-01-02", "despacho": "Aprovado em Plenário"}})
    r.salvar("dados/estaduais/AC/deputados.json", {"host": "sapl.al.ac.leg.br", "deputados": [{"id": 28, "nome": "ANTONIA SALES"}]})
    r.salvar("dados/estaduais/AC/materias_2026.json", {"materias": {
        "5": {"ano": 2026, "numero": 1, "tipo": "PL", "tipoDescricao": "Projeto de Lei", "ementa": "Antigo", "situacao": "Aprovado", "idsDeputados": [28], "dataApresentacao": "2026-01-02"},
        "6": {"ano": 2026, "numero": 2, "tipo": "PL", "tipoDescricao": "Projeto de Lei", "ementa": "Novo", "situacao": "Em tramitação", "idsDeputados": [28], "dataApresentacao": "2026-01-02", "linkTexto": "https://x/y.pdf"}}})
    r.salvar("dados/senado_materias.json", {"7": {"situacao": "Aprovada", "dataSituacao": "2026-01-02"}, "8": {"situacao": "B", "dataSituacao": "2026-01-02"}, "9": {"situacao": "N", "dataApresentacao": "2026-01-02", "processo": 99}})
    r.salvar("dados/executivo.json", [{"id": 3, "tipo": "PL", "numero": 9, "ano": 2026, "ementa": "Do Executivo", "situacao": "Sancionada", "dataSituacao": "2026-01-02"}])
    r.salvar("dados/tse/2026/AC.json", [{"sequencial": "1", "nome": "Fulano", "urna": "Fu", "cargo": "DEPUTADO ESTADUAL", "partido": "Y", "uf": "AC", "situacao": "eleito", "resultado": "Eleito"}])
    monkeypatch.setattr(h, "SITE_DADOS", tmp_path / "site" / "dados")
    return r


def por(eventos, **filtro):
    return [e for e in eventos if all(e.get(k) == v for k, v in filtro.items())]


def test_dia_separa_por_local_politico_e_traz_fontes(repo):
    d = repo.dia("2026-01-02")
    ev = d["eventos"]
    nova, = por(ev, titulo="REQ 2/2026")
    assert nova["local"] == "BR" and nova["categoria"] == "nova" and nova["politicos"][0]["codigo"] == "dep:1"
    assert any("fichadetramitacao?idProposicao=11" in f[1] for f in nova["fontes"])
    sit, = por(ev, titulo="PL 1/2026", categoria="situacao")
    assert sit["mudanca"] == ["Aguardando", "Aprovada"] and sit["texto"] == "Aprovado em Plenário"
    novo_ac, = por(ev, local="UF:AC", categoria="nova")
    assert novo_ac["politicos"][0]["nome"] == "ANTONIA SALES" and novo_ac["politicos"][0]["codigo"] == "est:AC:28"
    assert ["Matéria no sistema legislativo", "https://sapl.al.ac.leg.br/materia/6"] in novo_ac["fontes"]
    assert ["Texto", "https://x/y.pdf"] in novo_ac["fontes"]
    mud, = por(ev, local="UF:AC", categoria="situacao")
    assert mud["mudanca"] == ["Em tramitação", "Aprovado"] and mud["uf"] == "AC"
    pres, = por(ev, categoria="situacao", titulo="PL 9/2026")
    assert pres["politicos"][0]["codigo"] == "pres" and pres["mudanca"] == ["Aguardando", "Sancionada"]
    tse, = por(ev, categoria="eleicao")
    assert tse["mudanca"] == ["X", "Y"] and tse["resumo"] == "Partido"
    assert d["locais"]["UF:AC"] == "Estado: Acre" and d["contagem"]["UF:AC"] == {"nova": 1, "situacao": 1, "eleicao": 1}


def test_senado_ignora_situacao_que_so_foi_preenchida(repo):
    ev = repo.dia("2026-01-02")["eventos"]
    titulos = {e["titulo"]: e for e in ev if e["titulo"].startswith("Matéria")}
    assert "Matéria 7 do Senado" not in titulos
    assert titulos["Matéria 8 do Senado"]["mudanca"] == ["A", "B"]
    assert titulos["Matéria 9 do Senado"]["categoria"] == "nova"
    assert titulos["Matéria 9 do Senado"]["fontes"][0][1].endswith("/materia/9")


def test_primeira_coleta_nao_vira_novidade(repo):
    shutil.rmtree(repo.antes.raiz / "estaduais")
    assert not [e for e in repo.dia("2026-01-03")["eventos"] if e["local"] == "UF:AC" and e["categoria"] != "eleicao"]


def test_so_entra_no_registro_o_que_tem_data_do_ato_na_janela(repo):
    repo.avancar()
    novas = {"6": {"ano": 2026, "numero": 2, "tipo": "PL", "tipoDescricao": "Projeto de Lei", "ementa": "Novo", "situacao": "Em tramitação", "idsDeputados": [28], "dataApresentacao": "2026-01-02"},
             "7": {"ano": 2026, "numero": 3, "tipo": "PL", "tipoDescricao": "Projeto de Lei", "ementa": "Da vespera", "situacao": "X", "idsDeputados": [28], "dataApresentacao": "2026-01-01"},
             "8": {"ano": 2026, "numero": 4, "tipo": "PL", "tipoDescricao": "Projeto de Lei", "ementa": "Antigo demais", "situacao": "X", "idsDeputados": [28], "dataApresentacao": "2025-12-01"},
             "9": {"ano": 2026, "numero": 5, "tipo": "PL", "tipoDescricao": "Projeto de Lei", "ementa": "Sem data", "situacao": "X", "idsDeputados": [28]}}
    repo.salvar("dados/estaduais/AC/materias_2026.json", {"materias": {**novas, "5": novas["6"]}})
    repo.antes.raiz.joinpath("estaduais/AC/materias_2026.json").write_text(json.dumps({"materias": {"5": novas["6"]}}), encoding="utf-8")
    d = repo.dia("2026-01-03")
    titulos = {e["titulo"]: e for e in d["eventos"] if e["local"] == "UF:AC" and e["categoria"] == "nova"}
    assert set(titulos) == {"Projeto de Lei 2/2026", "Projeto de Lei 3/2026", "Projeto de Lei 5/2026"}
    assert titulos["Projeto de Lei 3/2026"]["dataDoAto"] == "2026-01-01"
    assert "dataDoAto" not in titulos["Projeto de Lei 5/2026"]
    assert d["cobertura"]["UF:AC"]["foraDaJanela"] == 1


def test_situacao_de_assembleia_entra_com_data_aproximada_e_vira_lote_quando_sao_muitas(repo, monkeypatch):
    def mat(n, situacao):
        return {"ano": 2026, "numero": n, "tipo": "PL", "tipoDescricao": "Projeto de Lei", "ementa": "x", "situacao": situacao, "idsDeputados": [28], "dataApresentacao": "2025-01-01"}
    repo.salvar("dados/estaduais/AC/materias_2026.json", {"materias": {str(n): mat(n, s) for n, s in {5: "Em tramitação", 20: "Em tramitação", 21: "Em tramitação"}.items()}})
    repo.avancar()
    repo.salvar("dados/estaduais/AC/materias_2026.json", {"materias": {str(n): mat(n, s) for n, s in {5: "Vetado", 20: "Em comissão", 21: "Em comissão"}.items()}})
    ev = [e for e in repo.dia("2026-01-03")["eventos"] if e["local"] == "UF:AC" and e["categoria"] == "situacao"]
    assert len(ev) == 3 and all(e["dataDoAto"] == "2025-01-01" and e["dataDoAtoAproximada"] for e in ev)
    monkeypatch.setattr(h, "LIMITE_LOTE", 1)
    ev = [e for e in repo.dia("2026-01-03")["eventos"] if e["local"] == "UF:AC" and e["categoria"] in ("situacao", "lote")]
    lote, = [e for e in ev if e["categoria"] == "lote"]
    assert lote["quantidade"] == 2 and lote["titulos"] == ["Projeto de Lei 20/2026", "Projeto de Lei 21/2026"] and "sem data do ato" in lote["titulo"]
    assert [e["titulo"] for e in ev if e["categoria"] == "situacao"] == ["Projeto de Lei 5/2026"]


def test_carga_em_lote_do_tse_vira_um_evento(repo, monkeypatch):
    monkeypatch.setattr(h, "LIMITE_ELEICAO", 1)
    repo.salvar("dados/tse/2026/AC.json", [{"sequencial": str(i), "nome": "N", "urna": "N", "cargo": "SENADOR", "partido": "X", "uf": "AC", "situacao": "eleito"} for i in range(5)])
    ev = [e for e in repo.dia("2026-01-03")["eventos"] if e["categoria"] == "eleicao"]
    assert len(ev) == 1 and "registros novos ou alterados" in ev[0]["titulo"]


def test_dia_da_coleta_e_o_dia_em_brasilia():
    assert h.dia_da_coleta(1767253620) == "2026-01-01"
    assert h.dia_da_coleta(1767236400) == "2026-01-01"
    assert h.dia_da_coleta(1767236340) == "2025-12-31"


def test_dia_grava_o_instante_das_coletas(repo):
    d = repo.dia("2026-01-02", "2026-01-02T11:00:00-03:00", "2026-01-01T12:00:00-03:00")
    assert d["coletaEm"] == "2026-01-02T11:00:00-03:00" and d["coletaAnterior"] == "2026-01-01T12:00:00-03:00"


def test_formato_novo_dos_arquivos_de_proposicoes_nao_vira_tudo_novo(repo):
    """Migração (ids + cadastro) e um dia seguinte: só a proposição realmente nova vira evento."""
    repo.salvar("dados/proposicoes/1.json", {"ate": "2026-01-02", "ids": [11, 10]})
    repo.salvar("dados/proposicoes_cadastro/2026.json", {"11": ["REQ", 2, "Requerimento novo"], "10": ["PL", 1, "Antiga"]})
    repo.avancar()
    repo.salvar("dados/proposicoes/1.json", {"ate": "2026-01-02", "ids": [11, 10]})
    migracao = repo.dia("2026-01-03")["eventos"]
    assert not por(migracao, categoria="nova")
    repo.salvar("dados/proposicoes/1.json", {"ate": "2026-01-03", "ids": [12, 11, 10]})
    repo.salvar("dados/proposicoes/2.json", {"ate": "2026-01-03", "ids": [12]})
    repo.salvar("dados/proposicoes_cadastro/2026.json", {"12": ["PL", 3, "Projeto depois da migração"], "11": ["REQ", 2, "Requerimento novo"], "10": ["PL", 1, "Antiga"]})
    nova, = por(repo.dia("2026-01-04")["eventos"], categoria="nova")
    assert nova["titulo"] == "PL 3/2026" and nova["texto"] == "Projeto depois da migração"
    assert sorted(p["codigo"] for p in nova["politicos"]) == ["dep:1", "dep:2"]


def test_relevancia_separa_projeto_de_verdade_do_resto(repo):
    ev = repo.dia("2026-01-02")["eventos"]
    assert por(ev, titulo="REQ 2/2026")[0]["relevancia"] == 1
    assert por(ev, titulo="PL 1/2026", categoria="situacao")[0]["relevancia"] == 3
    assert por(ev, local="UF:AC", categoria="nova")[0]["relevancia"] == 2
    assert por(ev, categoria="eleicao")[0]["relevancia"] == 3
    assert h.relevancia({"categoria": "nova", "titulo": "PL 3/2026"}, "2026-01-02") == 2
    assert h.relevancia({"categoria": "situacao", "titulo": "PL 3/2026", "resumo": "Nova tramitação"}, "2026-01-02") == 1
    assert h.relevancia({"categoria": "situacao", "titulo": "PL 3/2026", "mudanca": ["A", "Em análise"]}, "2026-01-02") == 2
    assert h.relevancia({"categoria": "votacao", "titulo": "x"}, "2026-01-02") == 3


def test_lote_de_baixa_relevancia_vira_um_evento_e_poupa_projetos(repo, monkeypatch):
    monkeypatch.setattr(h, "LIMITE_LOTE", 3)
    repo.avancar()
    itens = [{"id": 100 + i, "siglaTipo": "REQ", "numero": i, "ano": 2026, "ementa": "x"} for i in range(5)] + [{"id": 200, "siglaTipo": "PL", "numero": 7, "ano": 2026, "ementa": "Projeto"}]
    repo.salvar("dados/proposicoes/2.json", {"itens": itens})
    d = repo.dia("2026-01-03")
    lote, = [e for e in d["eventos"] if e["categoria"] == "lote"]
    assert lote["local"] == "BR" and lote["quantidade"] == 5 and "5 REQ" in lote["resumo"] and lote["relevancia"] == 1
    assert lote["titulos"] == ["REQ 0/2026", "REQ 1/2026", "REQ 2/2026", "REQ 3/2026", "REQ 4/2026"]
    assert not [e for e in d["eventos"] if e["titulo"].startswith("REQ")]
    assert [e for e in d["eventos"] if e["titulo"] == "PL 7/2026"]
    assert d["contagem"]["BR"]["lote"] == 5
    assert h.resumo_indice(d)["relevancias"]["1"] >= 5


def test_cobertura_mostra_local_sem_novidade_e_desde_quando(repo):
    d = repo.dia("2026-01-02")
    cob = d["cobertura"]
    assert cob["UF:AC"]["mudou"] is True and cob["UF:AC"]["itens"] == 3 and cob["BR"]["mudou"] is True
    repo.avancar()
    repo.salvar("dados/outro.json", {})
    dias = [{"data": "2026-01-02", "cobertura": cob}]
    cob = repo.dia("2026-01-03", dias=dias)["cobertura"]
    assert cob["UF:AC"] == {"nome": "Estado: Acre", "mudou": False, "itens": 0, "status": "parado", "ultimaMudanca": "2026-01-02"}
    assert cob["BR"]["status"] == "parado" and cob["BR"]["ultimaMudanca"] == "2026-01-02"
    assert cob["UF:SP"] == {"nome": "Estado: São Paulo", "mudou": False, "itens": 0, "status": "sem_cobertura"}


def test_cobertura_separa_mudanca_irrelevante_de_so_data_de_coleta(repo):
    repo.avancar()
    caminho = "dados/estaduais/AC/materias_2026.json"
    base = json.loads((repo.depois.raiz / "estaduais/AC/materias_2026.json").read_text(encoding="utf-8"))
    repo.salvar(caminho, {**base, "coletadoEm": "2026-01-01"})
    repo.avancar()
    repo.salvar("dados/outro.json", {})
    cob = repo.dia("2026-01-03")["cobertura"]["UF:AC"]
    assert cob["status"] == "falha" and cob["ultimaColeta"] == "2026-01-01"
    repo.salvar(caminho, {**base, "coletadoEm": "2026-01-04"})
    cob = repo.dia("2026-01-03")["cobertura"]["UF:AC"]
    assert cob["status"] == "parado" and cob["mudou"] is False
    repo.salvar(caminho, {**base, "coletadoEm": "2026-01-05", "fonte": "outra"})
    cob = repo.dia("2026-01-04")["cobertura"]["UF:AC"]
    assert cob["status"] == "irrelevante" and cob["mudancas"] == ["matérias"] and cob["mudou"] is True


def test_ministros_troca_pedidos_resposta_prazo_convocacao_e_licenca(repo):
    def ric(numero, **extra):
        return {"tipo": "RIC", "numero": numero, "ano": 2026, "ementa": "Solicita informações ao Ministro da Saúde sobre vacinas", "dataApresentacao": "2026-01-01",
                "autores": [[1, "Fulana"]], "situacao": "Aguardando", **extra}

    planalto = lambda saude: {"atuais": [{"cargo": "Ministro de Estado da Saúde", "nome": saude, "vistoDesde": "2026-01-03"},  # noqa: E731
                                         {"cargo": "Ministro de Estado do Turismo", "nome": "T", "vistoDesde": "2026-01-03"}], "anteriores": []}
    req = {"tipo": "REQ", "numero": 5, "ano": 2026, "ementa": "Convoca o Ministro da Saúde", "dataApresentacao": "2026-01-01", "autores": [[1, "Fulana"]], "situacao": "Aguardando Apreciação"}
    hist = lambda *itens: {"nome": "Beltrano", "historico": list(itens)}  # noqa: E731
    exercicio = {"data": "2023-02-02", "situacao": "Exercício", "descricao": "Entrada - Posse"}
    repo.salvar("dados/ministros/planalto.json", planalto("A"))
    repo.salvar("dados/ministros/camara_2026.json", {"itens": {"100": ric(1, remessa="2025-12-20", prazoFim="2026-01-03"), "101": ric(2, remessa="2025-12-20", prazoFim="2026-01-10"), "102": req}})
    repo.salvar("dados/ministros/senado_2026.json", {"itens": {"900": {"identificacao": "RQS 9/2026", "tipoConteudo": "Convocação de autoridades", "ementa": "Convoca o Ministro da Saúde",
                                                                       "autoria": "Senador X (PT/BA)", "dataApresentacao": "2026-01-01", "deliberacao": None}}})
    repo.salvar("dados/ministros/licencas.json", {"camara": {"7": hist(exercicio)}, "senado": {}})
    repo.avancar()
    repo.salvar("dados/ministros/planalto.json", planalto("B"))
    repo.salvar("dados/ministros/camara_2026.json", {"itens": {
        "100": ric(1, remessa="2025-12-20", prazoFim="2026-01-03"), "101": ric(2, remessa="2025-12-20", prazoFim="2026-01-10", resposta="2026-01-04"),
        "102": {**req, "situacao": "Aprovado", "dataStatus": "2026-01-04"}, "103": ric(3, dataApresentacao="2026-01-04", autores=[[1, "Fulana"], [None, "Comissão"]])}})
    repo.salvar("dados/ministros/senado_2026.json", {"itens": {
        "900": {"identificacao": "RQS 9/2026", "tipoConteudo": "Convocação de autoridades", "ementa": "Convoca o Ministro da Saúde", "autoria": "Senador X (PT/BA)",
                "dataApresentacao": "2026-01-01", "deliberacao": "Aprovado", "dataDeliberacao": "2026-01-04"},
        "901": {"identificacao": "RQS 10/2026", "tipoConteudo": "Informações", "ementa": "Informações ao Ministro do Turismo", "autoria": "Senador X (PT/BA)", "dataApresentacao": "2026-01-04"}}})
    repo.salvar("dados/ministros/licencas.json", {"camara": {"7": hist(exercicio, {"data": "2026-01-04", "situacao": "Licença", "descricao": "Saída - Afastamento sem prazo determinado - Ministro de Estado"})}, "senado": {}})

    ev = repo.dia("2026-01-04")["eventos"]
    troca, = por(ev, categoria="ministro", titulo="Ministro de Estado da Saúde")
    assert troca["mudanca"] == ["A", "B"] and troca["resumo"] == "Troca de ministro" and troca["relevancia"] == 3
    licenca, = por(ev, categoria="ministro", titulo="Beltrano")
    assert licenca["resumo"] == "Licenciou-se para ser ministro" and licenca["dataDoAto"] == "2026-01-04" and licenca["politicos"][0]["codigo"] == "dep:7"
    resposta, = por(ev, titulo="RIC 2/2026", categoria="ministro")
    assert resposta["mudanca"] == ["Sem resposta", "Respondido no prazo"] and "Saúde" in resposta["resumo"]
    vencido, = por(ev, titulo="RIC 1/2026", categoria="ministro")
    assert vencido["mudanca"][1] == "Prazo vencido sem resposta" and vencido["dataDoAto"] == "2026-01-03"
    novo, = por(ev, titulo="RIC 3/2026", categoria="ministro")
    assert novo["relevancia"] == 1 and novo["resumo"] == "Pedido ao ministério: Saúde" and [p["codigo"] for p in novo["politicos"]][:2] == ["dep:1", "min:saude"]
    convocacao, = por(ev, titulo="REQ 5/2026", categoria="ministro")
    assert convocacao["relevancia"] == 3 and convocacao["resumo"] == "Convocação ou convite a ministro aprovado"
    senado_aprovado, = por(ev, titulo="RQS 9/2026", categoria="ministro")
    assert senado_aprovado["mudanca"] == ["—", "Aprovado"]
    assert por(ev, titulo="RQS 10/2026", categoria="ministro")
    assert novo["politicos"][-1]["codigo"] == "min:saude" and novo["politicos"][-1]["cargo"]


def test_ministros_primeira_coleta_nao_vira_novidade(repo):
    repo.salvar("dados/ministros/planalto.json", {"atuais": [{"cargo": "Ministro de Estado da Saúde", "nome": "A", "vistoDesde": "2026-01-03"}]})
    assert not [e for e in repo.dia("2026-01-03")["eventos"] if e["categoria"] == "ministro"]


def test_arvore_lista_por_diretorio_e_por_prefixo_de_nome(tmp_path):
    arv = Arvore(tmp_path)
    for c in ("proposicoes/1.json", "proposicoes_detalhe.json", "estaduais/AC/materias_2026.json", "estaduais/AC/deputados.json"):
        (tmp_path / c).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / c).write_text("{}", encoding="utf-8")
    assert arv.listar("dados/proposicoes") == ["dados/proposicoes/1.json"]
    assert arv.listar("dados/proposicoes_detalhe.json") == ["dados/proposicoes_detalhe.json"]
    assert arv.listar("dados/estaduais/AC/materias_") == ["dados/estaduais/AC/materias_2026.json"]
    assert arv.listar("dados/ausente") == []
