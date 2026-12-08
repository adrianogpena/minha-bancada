import json
from datetime import date, timedelta

import pytest

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais.sapl import Coletor, comum, legislativo
from nucleo.armazem import Armazem

HOJE = date(2026, 12, 7)
AMOSTRAS = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"
HOST = "sapl.pb.teste"
HOST_AM = "sapl.am.teste"


def pag(*itens):
    return {"results": list(itens), "pagination": {"next_page": None}}


def mat(mid, ano, tipo=1, autores=(5,), **mais):
    return {"id": mid, "tipo": tipo, "numero": mid, "ano": ano, "data_apresentacao": f"{ano}-03-01", "ementa": f" Ementa {mid} ", "em_tramitacao": True,
            "resultado": "", "texto_original": f"http://{HOST}/media/{mid}.pdf", "autores": list(autores), **mais}


def tram(i, data, texto, mid, status=1):
    return {"id": i, "data_tramitacao": data, "status": status, "texto": texto, "unidade_tramitacao_destino": 7, "unidade_tramitacao_local": None, "materia": mid}


MATERIAS = {2025: [mat(1, 2025)], 2026: [mat(2, 2026), mat(3, 2026, autores=(6,)), mat(4, 2026, autores=(99,))]}
TRAMITACOES = {1: [tram(2, "2025-04-01", "b", 1), tram(1, "2025-03-02", "a", 1)], 2: [tram(3, "2026-03-05", ".", 2)]}


def rotas(**mudar):
    r = {
        "parlamentares/legislatura": pag({"id": 1, "numero": 20, "data_inicio": "2025-02-01", "data_fim": "2027-01-31"}),
        "parlamentares/mandato": pag({"parlamentar": 10, "data_inicio_mandato": "2025-02-01", "data_fim_mandato": "2027-01-31", "titular": True},
                                     {"parlamentar": 11, "data_inicio_mandato": "2025-02-01", "data_fim_mandato": "2025-06-01", "titular": False}),
        "parlamentares/parlamentar/10": {"nome_parlamentar": "Ana", "nome_completo": "Ana Lima", "fotografia": f"http://{HOST}/f.jpg", "email": ""},
        "materia/tipomaterialegislativa": pag({"id": 1, "sigla": "PL", "descricao": "Projeto de Lei"}, {"id": 2, "sigla": "REQ", "descricao": "Requerimento"}),
        "base/tipoautor": pag({"id": 1, "descricao": "Parlamentar"}, {"id": 2, "descricao": "Executivo"}),
        "base/autor": pag({"id": 5, "tipo": 1, "object_id": 10}, {"id": 6, "tipo": 2, "object_id": 10}, {"id": 7, "tipo": 1, "object_id": 99}),
        "materia/materialegislativa": lambda p: pag(*MATERIAS.get(p["ano"], [])) if p.get("tipo") == 1 else pag(),
        "materia/materialegislativa/100": mat(100, 2026, autores=()),
        "materia/statustramitacao": pag({"id": 1, "descricao": "Despachada"}),
        "materia/unidadetramitacao": pag({"id": 7, "__str__": "Plenário"}),
        "materia/tramitacao": lambda p: pag() if "materia" not in p else pag(*TRAMITACOES.get(int(p["materia"]), [])),
        "sessao/tiporesultadovotacao": pag({"id": 1, "nome": "Aprovado", "natureza": "A"}, {"id": 2, "nome": "Matéria não votada", "natureza": "A"}),
        "sessao/votoparlamentar": pag({"votacao": 50, "parlamentar": 10, "voto": "Sim"}, {"votacao": 50, "parlamentar": 99, "voto": "Não"},
                                      {"votacao": 51, "parlamentar": 10, "voto": ""}),
        "sessao/registrovotacao/50": {"data_hora": "2026-11-20T10:00:00-03:00", "materia": 100, "tipo_resultado_votacao": 1, "numero_votos_sim": 30,
                                      "numero_votos_nao": 2, "numero_abstencoes": 1},
    }
    r.update(mudar)
    return r


def coletor(tmp_path, tabela=None, hoje=HOJE, ufs=None):
    c = Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    c.assembleias = ufs or {"PB": HOST}
    c.chamadas = chamadas = []
    tabela = tabela if tabela is not None else rotas()

    def falso(url, **kw):
        host, caminho = url[len("https://"):].split("/api/")
        host, caminho, params = host, caminho.rstrip("/"), kw.get("params") or {}
        chamadas.append((host, caminho, params))
        r = tabela.get((host, caminho), tabela.get(caminho))
        if r is None:
            raise RuntimeError(f"HTTP 404 em {url}")
        if isinstance(r, Exception):
            raise r
        return r(params) if callable(r) else r

    c.json = falso
    return c


def lidos(c, entidade, uf="PB"):
    return comum.da_uf(Armazem(c.base), uf, entidade)


def listagens(c, ano):
    return [p for _, cam, p in c.chamadas if cam == "materia/materialegislativa" and p.get("ano") == ano]


def test_primeira_coleta_grava_deputados_projetos_tramitacao_e_votacoes(tmp_path):
    c = coletor(tmp_path)
    assert c.rodar() == 0 and not c.avisos
    (dep,) = lidos(c, "parlamentar")
    assert (dep["id_fonte"], dep["fonte_id"], dep["casa"], dep["uf"], dep["legislatura"]) == ("10", "estaduais-sapl.sapl_estadual_PB", "alpb", "PB", "20")
    assert dep["nome"] == "Ana" and dep["nome_civil"] == "Ana Lima" and dep["foto"] == f"https://{HOST}/f.jpg" and "email" not in dep
    assert dep["url"] == f"https://{HOST}/parlamentar/10" and dep["detalhes"] == {"titular": True, "ordem": 0}

    p25, p26 = lidos(c, "proposicao")
    assert (p25["id_fonte"], p25["ano"], p25["numero"], p25["tipo"], p25["ementa"]) == ("1", 2025, "1", "PL", "Ementa 1")
    assert p25["autores"] == [{"nome": "Ana", "id_fonte": "10"}] and p25["url"] == f"https://{HOST}/media/1.pdf"
    assert p25["detalhes"] == {"tipoDescricao": "Projeto de Lei", "emTramitacao": True, "linkTexto": f"https://{HOST}/media/1.pdf", "idsAutores": [5]}
    assert p26["id_fonte"] == "2" and [p["id_fonte"] for p in lidos(c, "proposicao")] == ["1", "2"]

    trams = lidos(c, "tramitacao")
    assert [(t["id_fonte"], t["data"], t["descricao"], t["orgao"]) for t in trams] == [
        ("1#0000", "2025-03-02", "Despachada - a", "Plenário"), ("1#0001", "2025-04-01", "Despachada - b", "Plenário"), ("2#0000", "2026-03-05", "Despachada", "Plenário")]
    assert {(v["item"], v["dia"]) for v in lidos(c, "visto")} == {("1", "2026-12-07"), ("2", "2026-12-07")}
    assert {(v["ano"], v["coletado_em"]) for v in lidos(c, "coleta_arquivo")} == {(2025, "2026-12-07"), (2026, "2026-12-07")}

    (votacao,) = lidos(c, "votacao")
    assert votacao["id_fonte"] == "50" and votacao["data"] == "2026-11-20" and votacao["proposicao"] == "100" and votacao["resultado"] == "Aprovado"
    assert votacao["detalhes"] == {"aprovada": 1, "sim": 30, "nao": 2, "abstencoes": 1}
    (voto,) = lidos(c, "voto")
    assert (voto["votacao"], voto["parlamentar"], voto["voto"]) == ("50", "10", "Sim")
    (votada,) = lidos(c, "materia_votada")
    assert (votada["id_fonte"], votada["tipo"], votada["tipo_descricao"], votada["numero"], votada["ano"]) == ("100", "PL", "Projeto de Lei", 100, 2026)
    assert c.estado["registros"]["proposicao"] == 2 and c.estado["etapas_falhas"] == []


def test_segunda_coleta_nao_le_de_novo_ano_antigo_nem_tramitacao_ja_vista(tmp_path):
    coletor(tmp_path).rodar()
    c = coletor(tmp_path)
    c.rodar()
    assert listagens(c, 2025) == [] and listagens(c, 2026)
    assert [p["materia"] for _, cam, p in c.chamadas if cam == "materia/tramitacao" and "materia" in p] == []
    assert len(lidos(c, "tramitacao")) == 3


def test_tramitacao_com_movimento_recente_e_lida_de_novo(tmp_path):
    coletor(tmp_path).rodar()
    nova = {**TRAMITACOES, 2: [*TRAMITACOES[2], tram(9, "2026-12-06", "Lei", 2)]}
    c = coletor(tmp_path, rotas(**{"materia/tramitacao": lambda p: pag(*nova[int(p["materia"])]) if "materia" in p else pag({"materia": 2})}))
    c.rodar()
    assert [p["materia"] for _, cam, p in c.chamadas if cam == "materia/tramitacao" and "materia" in p] == ["2"]
    assert [t["descricao"] for t in lidos(c, "tramitacao") if t["proposicao"] == "2"] == ["Despachada", "Despachada - Lei"]
    recentes = [p for _, cam, p in c.chamadas if cam == "materia/tramitacao" and "data_tramitacao__gte" in p]
    assert recentes and recentes[0]["data_tramitacao__gte"] == "2026-12-07"


def test_completa_velha_ano_antigo_e_relido_depois_de_7_dias(tmp_path):
    coletor(tmp_path).rodar()
    c = coletor(tmp_path, hoje=HOJE + timedelta(days=7))
    c.rodar()
    assert listagens(c, 2025) and {v["coletado_em"] for v in lidos(c, "coleta_arquivo")} == {"2026-12-14"}
    c6 = coletor(tmp_path, hoje=HOJE + timedelta(days=13))
    c6.rodar()
    assert listagens(c6, 2025) == []


def test_ano_antigo_com_tramitacao_pendente_e_relido(tmp_path, monkeypatch):
    monkeypatch.setattr(legislativo, "MOVIMENTOS_POR_EXECUCAO", 1)
    monkeypatch.setitem(MATERIAS, 2025, [mat(1, 2025), mat(8, 2025)])
    c1 = coletor(tmp_path)
    c1.rodar()
    assert len([v for v in lidos(c1, "visto") if v["dia"] == "2026-12-07"]) == 2
    c2 = coletor(tmp_path)
    c2.rodar()
    assert listagens(c2, 2025)
    assert {v["item"] for v in lidos(c2, "visto")} == {"1", "2", "8"}


def test_votacoes_so_refazem_as_ultimas_semanas_e_juntam_com_o_gravado(tmp_path):
    coletor(tmp_path).rodar()
    nova = {"data_hora": "2026-12-01T10:00:00-03:00", "materia": 100, "tipo_resultado_votacao": 2, "numero_votos_sim": 1, "numero_votos_nao": 0, "numero_abstencoes": 0}
    c = coletor(tmp_path, rotas(**{"sessao/votoparlamentar": pag({"votacao": 60, "parlamentar": 10, "voto": "Sim"}), "sessao/registrovotacao/60": nova}))
    c.rodar()
    desde = [p["data_hora__gte"] for _, cam, p in c.chamadas if cam == "sessao/votoparlamentar"]
    assert desde == ["2026-11-06"]
    votacoes = {v["id_fonte"]: v for v in lidos(c, "votacao")}
    assert set(votacoes) == {"50", "60"} and votacoes["60"]["detalhes"]["aprovada"] is None and len(lidos(c, "voto")) == 2
    assert [v for v in lidos(c, "materia_votada")][0]["id_fonte"] == "100"


def test_votacao_refeita_troca_os_votos(tmp_path):
    coletor(tmp_path).rodar()
    votos = pag({"votacao": 50, "parlamentar": 10, "voto": "Não"})
    c = coletor(tmp_path, rotas(**{"sessao/votoparlamentar": votos, "sessao/registrovotacao/50": rotas()["sessao/registrovotacao/50"]}))
    c.rodar()
    assert [(v["id_fonte"], v["voto"]) for v in lidos(c, "voto")] == [("50#0000", "Não")]


def test_ufs_convivem_e_uma_que_falha_nao_derruba_as_outras(tmp_path):
    ufs = {"PB": HOST, "AM": HOST_AM}
    c = coletor(tmp_path, {**rotas(), (HOST_AM, "parlamentares/legislatura"): RuntimeError("HTTP 500")}, ufs=ufs)
    assert c.rodar() == 0
    assert [d["id_fonte"] for d in lidos(c, "parlamentar", "PB")] == ["10"] and lidos(c, "parlamentar", "AM") == []
    assert c.estado["etapas_falhas"] == ["AM"] and any("AM" in a and "HTTP 500" in a for a in c.avisos)
    c2 = coletor(tmp_path, ufs=ufs)
    c2.rodar()
    assert [d["id_fonte"] for d in lidos(c2, "parlamentar", "AM")] == ["10"] and [d["id_fonte"] for d in lidos(c2, "parlamentar", "PB")] == ["10"]
    assert len(list(Armazem(c2.base).ler(comum.CHAVE, "parlamentar"))) == 2
    assert {p["fonte_id"] for p in Armazem(c2.base).ler(comum.CHAVE, "proposicao")} == {comum.fonte_id("PB"), comum.fonte_id("AM")}


def test_parte_que_falha_so_avisa_e_as_outras_seguem(tmp_path):
    c = coletor(tmp_path, rotas(**{"materia/tipomaterialegislativa": pag({"id": 1, "sigla": "PL", "descricao": "Projeto de Lei"}),
                                   "sessao/tiporesultadovotacao": RuntimeError("HTTP 500")}))
    assert c.rodar() == 0
    assert any("PB: HTTP 500" in a for a in c.avisos) and lidos(c, "proposicao") and lidos(c, "votacao") == []


def test_prazo_esgotado_guarda_o_que_leu_e_nao_roda_as_demais(tmp_path):
    ufs = {"PB": HOST, "AM": HOST_AM}
    c = coletor(tmp_path, rotas(**{"materia/materialegislativa": PrazoEsgotado("prazo")}), ufs=ufs)
    assert c.rodar() == 0
    assert lidos(c, "parlamentar") and lidos(c, "parlamentar", "AM") == []
    assert c.estado["etapas_falhas"] == ["PB"] and any("sem rodar: AM" in a for a in c.avisos)


def test_prazo_esgotado_na_tramitacao_grava_o_ano_antes_de_parar(tmp_path):
    def tramitacao(p):
        if "materia" in p:
            raise PrazoEsgotado("prazo")
        return pag()

    c = coletor(tmp_path, rotas(**{"materia/tramitacao": tramitacao}))
    c.rodar()
    assert [p["id_fonte"] for p in lidos(c, "proposicao")] == ["1"] and c.estado["etapas_falhas"] == ["PB"] and lidos(c, "visto") == []


def test_ufs_vem_do_yaml_e_do_registro():
    assert set(comum.assembleias()) == {"AC", "AL", "AM", "PB", "PI", "RO", "TO"} and comum.assembleias()["PB"] == "sapl.al.pb.leg.br"
    c = Coletor(base="x", registro={})
    assert c.assembleias == comum.assembleias() and [n for n, _ in c.etapas()] == list(comum.assembleias())


def test_resultado_aprovado():
    assert legislativo.resultado_aprovado("Matéria não votada", "A") is None and legislativo.resultado_aprovado("Retirado de pauta", "A") is None
    assert [legislativo.resultado_aprovado("x", n) for n in "ARZ"] == [1, 0, None]


# ---------------------------------------------------------------- contratos (respostas reais gravadas)

def amostra(nome):
    return json.loads((AMOSTRAS / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


@pytest.mark.parametrize("contrato", Coletor.CONTRATOS, ids=lambda c: c["nome"])
def test_contrato_tem_amostra_com_os_campos_usados(contrato):
    arquivo = AMOSTRAS / f"{contrato['nome']}.json"
    if not arquivo.exists():
        pytest.skip("amostra ainda não gravada (MB_GRAVAR_AMOSTRAS=1)")
    forma = contratos._contrato_apis().forma(amostra(contrato["nome"]))
    falhas, _ = contratos.comparar(forma, forma, contrato["usados"])
    assert falhas == []


def test_materia_real_do_sapl_e_compactada():
    from coleta.adaptadores import sapl
    tipos = {t["id"]: {"sigla": t["sigla"], "descricao": t["descricao"]} for t in amostra("sapl_tipomateria")["results"]}
    for m in amostra("sapl_materia")["results"]:
        r = sapl.compactar_materia(m, {**tipos, m["tipo"]: tipos.get(m["tipo"], {"sigla": "?", "descricao": "?"})})
        assert r["numero"] == m["numero"] and r["ano"] == m["ano"] and r["situacao"] and isinstance(r["idsAutores"], list)


def test_resultados_e_votos_reais_do_sapl():
    for r in amostra("sapl_tiporesultado")["results"]:
        assert legislativo.resultado_aprovado(r["nome"], r["natureza"]) in (0, 1, None)
    for v in amostra("sapl_votoparlamentar")["results"]:
        assert isinstance(v["votacao"], int) and isinstance(v["parlamentar"], int) and v["voto"]
    r = amostra("sapl_registrovotacao")
    assert legislativo.normalizar.data_iso(r["data_hora"]) and isinstance(r["numero_votos_sim"], int)
