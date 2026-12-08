import json
from datetime import date, timedelta

import pytest

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.camara import proposicoes as prop
from coleta.camara.proposicoes.registros import API, ARQUIVOS_CAMARA, CADASTRO, INICIO_LEGISLATURA, ConsultaDeputado, PartidoExDeputado, aplicar_cadastro, \
    nova_proposicao
from coleta.senado.registros import ProcessoSenado
from nucleo.esquemas import Proposicao, Tramitacao, Votacao, Voto

HOJE = date(2026, 12, 7)
AMOSTRAS = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"
DEP = {"dados": [{"id": 7}], "links": []}


def coletor(tmp_path, hoje=HOJE):
    return prop.Coletor(base=tmp_path / "base", hoje=hoje, registro={})


def roteador(c, rotas: dict):
    """Troca `c.json`: rotas = {caminho da API: dict | callable(**params) | Exception}; o que não está nas rotas devolve lista vazia."""
    chamadas = []

    def falso(url, **kw):
        caminho = url[len(API):] if url.startswith(API) else url[len(ARQUIVOS_CAMARA):] if url.startswith(ARQUIVOS_CAMARA) else url
        params = kw.get("params") or {}
        chamadas.append((caminho, params))
        r = rotas.get(caminho, {"dados": []})
        if isinstance(r, Exception):
            raise r
        return r(**params) if callable(r) else r

    c.json = falso
    return chamadas


def guardar(c, pid, tipo="PL", ano=2025, **detalhes):
    """Proposição já no cadastro (e com os blocos de `detalhes` dados), gravada na base."""
    rec = nova_proposicao(pid)
    aplicar_cadastro(rec, tipo, 1, ano, "ementa")
    rec.detalhes.update(detalhes)
    c.gravar([rec])
    return rec


def lidas(c) -> dict:
    return {p.id_fonte: p for p in c.armazem.ler_modelos(prop.CHAVE, Proposicao)}


# ---------------------------------------------------------------- lista por deputado

def test_proposicoes_completa_na_primeira_vez_e_grava_cadastro(tmp_path):
    c = coletor(tmp_path)
    chamadas = roteador(c, {"/deputados": DEP, "/proposicoes": {"dados": [{"id": 2, "siglaTipo": "PEC", "numero": 5, "ano": 2025, "ementa": "  nova \n"}]}})
    c.proposicoes()
    janelas = [p for caminho, p in chamadas if caminho == "/proposicoes"]
    assert janelas[0]["dataApresentacaoInicio"] == INICIO_LEGISLATURA and janelas[0]["idDeputadoAutor"] == 7
    for p in janelas:
        assert (date.fromisoformat(p["dataApresentacaoFim"]) - date.fromisoformat(p["dataApresentacaoInicio"])).days <= 88
    p = lidas(c)["2"]
    assert (p.tipo, p.numero, p.ano, p.ementa, p.casa) == ("PEC", "5", 2025, "nova", "camara")
    assert p.detalhes[CADASTRO] is True and p.detalhes["deputadosLista"] == [7]
    assert p.url == "https://www.camara.leg.br/propostas-legislativas/2"
    consulta = next(c.armazem.ler_modelos(prop.CHAVE, ConsultaDeputado))
    assert (consulta.id_fonte, consulta.ate) == ("7", HOJE.isoformat())


def test_proposicoes_incremental_recomeca_10_dias_antes_e_junta_com_o_guardado(tmp_path):
    c = coletor(tmp_path)
    antiga = guardar(c, 1, deputadosLista=[7])
    c.gravar([ConsultaDeputado(fonte_id=prop.F_LISTA, id_fonte="7", ate=(HOJE - timedelta(days=20)).isoformat())])
    chamadas = roteador(c, {"/deputados": DEP, "/proposicoes": {"dados": [{"id": 2, "siglaTipo": "PEC", "numero": 5, "ano": 2025, "ementa": "nova"},
                                                                             {"id": 1, "siglaTipo": "PL", "numero": 1, "ano": 2025, "ementa": "atualizada"}]}})
    c.proposicoes()
    assert [p for caminho, p in chamadas if caminho == "/proposicoes"][0]["dataApresentacaoInicio"] == (HOJE - timedelta(days=30)).isoformat()
    guardadas = lidas(c)
    assert sorted(guardadas) == ["1", "2"] and guardadas["1"].ementa == "atualizada" and antiga.ementa == "ementa"
    assert guardadas["1"].detalhes["deputadosLista"] == [7]


def test_proposicoes_falha_nao_avanca_a_data(tmp_path):
    c = coletor(tmp_path)
    c.gravar([ConsultaDeputado(fonte_id=prop.F_LISTA, id_fonte="7", ate="2026-11-01")])
    roteador(c, {"/deputados": DEP, "/proposicoes": RuntimeError("HTTP 500")})
    c.proposicoes()
    assert next(c.armazem.ler_modelos(prop.CHAVE, ConsultaDeputado)).ate == "2026-11-01" and c.avisos


def test_proposicoes_id_sem_cadastro_rele_desde_a_legislatura(tmp_path):
    c = coletor(tmp_path)
    sem_cadastro = nova_proposicao(1)
    sem_cadastro.detalhes["deputadosLista"] = [7]
    c.gravar([sem_cadastro, ConsultaDeputado(fonte_id=prop.F_LISTA, id_fonte="7", ate=HOJE.isoformat())])
    chamadas = roteador(c, {"/deputados": DEP, "/proposicoes": {"dados": [{"id": 1, "siglaTipo": "PL", "numero": 1, "ano": 2024, "ementa": "ok"}]}})
    c.proposicoes()
    assert [p for caminho, p in chamadas if caminho == "/proposicoes"][0]["dataApresentacaoInicio"] == INICIO_LEGISLATURA
    assert lidas(c)["1"].ementa == "ok"


def test_proposicao_que_muda_de_ano_sai_do_arquivo_antigo(tmp_path):
    c = coletor(tmp_path)
    c.gravar([nova_proposicao(1)])
    assert c.armazem.caminho(prop.CHAVE, "proposicao", None).exists()
    c2 = coletor(tmp_path)
    aplicar_cadastro(c2.proposicao(1), "PL", 1, 2025, "e")
    c2.salvar_props()
    assert not c2.armazem.caminho(prop.CHAVE, "proposicao", None).exists() and c2.armazem.caminho(prop.CHAVE, "proposicao", 2025).exists()


def test_prazo_esgotado_guarda_o_que_leu(tmp_path):
    c = coletor(tmp_path)
    roteador(c, {"/deputados": {"dados": [{"id": 7}, {"id": 8}], "links": []}, "/proposicoes": {"dados": [{"id": 2, "siglaTipo": "PL", "numero": 1, "ano": 2025}]}})
    c.checar_prazo = lambda: (_ for _ in ()).throw(PrazoEsgotado("prazo"))
    with pytest.raises(PrazoEsgotado):
        c.proposicoes()


# ---------------------------------------------------------------- detalhes

def test_detalhes_prioriza_novas_e_marca_situacao_final(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    for pid, tipo in ((10, "PL"), (11, "REQ"), (12, "PEC")):
        guardar(c, pid, tipo)
    resp = {
        "/proposicoes/10": {"dados": {"dataApresentacao": "2025-01-02T10:00", "ementaDetalhada": " det ", "keywords": "a, b", "urlInteiroTeor": "http://pdf",
                                       "statusProposicao": {"descricaoSituacao": "Arquivada", "codSituacao": 923, "codTipoTramitacao": "502",
                                                            "descricaoTramitacao": "Arquivamento", "despacho": " Arquive-se ", "siglaOrgao": "MESA",
                                                            "dataHora": "2025-02-03T09:00", "regime": "Ordinário",
                                                            "uriUltimoRelator": f"{API}/deputados/220645"}}},
        "/proposicoes/12": {"dados": {"dataApresentacao": "2025-03-04", "statusProposicao": {"descricaoSituacao": "Aguardando Parecer"}}},
    }
    chamadas = roteador(c, resp)
    c.detalhes()
    assert sorted(ch[0] for ch in chamadas) == ["/proposicoes/10", "/proposicoes/12"]   # REQ não é projeto principal
    p10, p12 = lidas(c)["10"], lidas(c)["12"]
    assert p10.detalhes["finalizada"] is True and p10.situacao == "Arquivada" and p10.data == "2025-01-02" and p10.detalhes["dataSituacao"] == "2025-02-03"
    assert p10.detalhes["despacho"] == "Arquive-se" and p10.detalhes["ementaDetalhada"] == "det" and p10.detalhes["relator"] == "220645"
    assert p10.detalhes["codSituacao"] == 923 and p12.detalhes["codSituacao"] is None and p12.detalhes["finalizada"] is False


def test_detalhes_busca_o_principal_dos_apensados(tmp_path):
    c = coletor(tmp_path)
    guardar(c, 10, detalheLido=True, apensadoA="346155", codSituacao=930, consultadoEm=HOJE.isoformat())
    chamadas = roteador(c, {"/proposicoes/346155": {"dados": {"siglaTipo": "PL", "numero": 580, "ano": 2007, "ementa": " Principal ",
                                                              "statusProposicao": {"descricaoSituacao": "Aguardando Parecer"}}}})
    c.detalhes()
    assert [ch[0] for ch in chamadas] == ["/proposicoes/346155"]   # o 10 é recente e já foi lido
    p = lidas(c)["346155"]
    assert (p.tipo, p.numero, p.ano, p.ementa) == ("PL", "580", 2007, "Principal") and p.detalhes["detalheIdentifica"] is True
    assert CADASTRO not in p.detalhes


def test_detalhes_respeita_orcamento_e_renova_so_o_que_tramita(tmp_path):
    c = coletor(tmp_path)
    velho = (HOJE - timedelta(days=30)).isoformat()
    guardar(c, 1, detalheLido=True, consultadoEm=velho, finalizada=True, codSituacao=None)
    guardar(c, 2, detalheLido=True, consultadoEm=velho, finalizada=False, codSituacao=None)
    guardar(c, 3, detalheLido=True, consultadoEm=HOJE.isoformat(), finalizada=False, codSituacao=None)
    chamadas = roteador(c, {"/proposicoes/2": {"dados": {"statusProposicao": {"descricaoSituacao": "Em tramitação"}}}})
    c.detalhes()
    assert [ch[0] for ch in chamadas] == ["/proposicoes/2"]   # 1 é final, 3 é recente


def test_detalhes_limita_pelo_orcamento(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    for pid in (1, 2, 3):
        guardar(c, pid)
    monkeypatch.setattr(prop, "ORCAMENTO_DETALHES", 2)
    chamadas = roteador(c, {})
    c.detalhes()
    assert sorted(ch[0] for ch in chamadas) == ["/proposicoes/2", "/proposicoes/3"]   # os mais novos primeiro


def test_detalhes_rele_o_que_foi_gravado_sem_o_codigo_da_situacao(tmp_path):
    c = coletor(tmp_path)
    guardar(c, 1, detalheLido=True, consultadoEm=HOJE.isoformat(), finalizada=True)
    guardar(c, 2, detalheLido=True, consultadoEm=HOJE.isoformat(), finalizada=False, codSituacao=930)
    chamadas = roteador(c, {"/proposicoes/1": {"dados": {"statusProposicao": {"descricaoSituacao": "Arquivada", "codSituacao": 923}}}})
    c.detalhes()
    assert [ch[0] for ch in chamadas] == ["/proposicoes/1"] and lidas(c)["1"].detalhes["codSituacao"] == 923


def test_detalhes_erro_individual_nao_perde_o_resto(tmp_path):
    c = coletor(tmp_path)
    guardar(c, 1)
    guardar(c, 2)
    roteador(c, {"/proposicoes/1": RuntimeError("HTTP 500"), "/proposicoes/2": {"dados": {}}})
    c.detalhes()
    assert "detalheLido" in lidas(c)["2"].detalhes and "detalheLido" not in lidas(c)["1"].detalhes and c.avisos


def test_detalhes_usa_os_projetos_que_vieram_do_senado(tmp_path):
    c = coletor(tmp_path)
    c.armazem.gravar("senado", [ProcessoSenado(fonte_id="x", id_fonte="1", ano=2026, camara="555")])
    chamadas = roteador(c, {})
    c.detalhes()
    assert [ch[0] for ch in chamadas] == ["/proposicoes/555"]


# ---------------------------------------------------------------- autores, ex-deputados, tramitação

def test_autores_da_resposta_acha_principal_e_ordena():
    r = prop.autores_da_resposta([{"nome": "B", "uri": f"{API}/deputados/2", "ordemAssinatura": 2},
                                  {"nome": "A", "uri": f"{API}/deputados/1", "ordemAssinatura": 1, "proponente": 1}, {"nome": "", "uri": ""}])
    assert r == {"idPrincipal": 1, "autores": [[1, "A"], [2, "B"]]}


def test_autores_da_resposta_principal_que_nao_e_deputado():
    r = prop.autores_da_resposta([{"nome": " Poder Executivo ", "tipo": "Órgão do Poder Executivo", "ordemAssinatura": 1, "proponente": 1}])
    assert r == {"idPrincipal": None, "autores": [[None, "Poder Executivo", "Órgão do Poder Executivo"]]}


def test_partidos_da_resposta_ordena_e_ignora_registros_sem_partido():
    r = prop.partidos_da_resposta([{"dataHora": "2020-05-01T00:00", "siglaPartido": "B"}, {"dataHora": "2019-01-01T00:00", "siglaPartido": "A"},
                                   {"dataHora": "2021-01-01T00:00", "siglaPartido": ""}, {"siglaPartido": "C"}], None)
    assert r == {"partido": "B", "historico": [{"data": "2019-01-01", "partido": "A"}, {"data": "2020-05-01", "partido": "B"}]}


def test_autores_so_projetos_e_nao_reconsulta(tmp_path):
    c = coletor(tmp_path)
    guardar(c, 1, "PL")
    guardar(c, 2, "REQ")
    guardar(c, 3, "PL", autoresLidos={"idPrincipal": None, "tipos": []})
    chamadas = roteador(c, {"/proposicoes/1/autores": {"dados": [{"nome": "A", "uri": f"{API}/deputados/9", "proponente": 1, "ordemAssinatura": 1},
                                                                  {"nome": "Governo", "tipo": "Órgão", "ordemAssinatura": 2}]}})
    c.autores()
    assert [ch[0] for ch in chamadas] == ["/proposicoes/1/autores"]
    p = lidas(c)["1"]
    assert [(a.nome, a.id_fonte) for a in p.autores] == [("A", "9"), ("Governo", None)]
    assert p.detalhes["autoresLidos"] == {"idPrincipal": 9, "tipos": [None, "Órgão"]}


def test_autores_falha_da_api_mantem_o_anterior(tmp_path):
    c = coletor(tmp_path)
    guardar(c, 1, "PL")
    roteador(c, {"/proposicoes/1/autores": RuntimeError("HTTP 503")})
    c.autores()
    assert "autoresLidos" not in lidas(c)["1"].detalhes and c.avisos


def test_partidos_de_ex_deputados_so_de_quem_nao_esta_na_base(tmp_path):
    c = coletor(tmp_path)
    p = guardar(c, 1, "PL", autoresLidos={"idPrincipal": 9, "tipos": [None, None]})
    from nucleo.esquemas import Autor
    p.autores = [Autor(nome="Em exercício", id_fonte="7"), Autor(nome="Ex", id_fonte="9")]
    c.gravar([p])
    chamadas = roteador(c, {"/deputados": DEP, "/deputados/9": {"dados": {"ultimoStatus": {"siglaPartido": "XYZ"}}},
                            "/deputados/9/historico": {"dados": [{"dataHora": "2019-01-01T00:00", "siglaPartido": "ABC"}]}})
    c.partidos()
    assert sorted(ch[0] for ch in chamadas if ch[0] != "/deputados") == ["/deputados/9", "/deputados/9/historico"]
    ex = next(c.armazem.ler_modelos(prop.CHAVE, PartidoExDeputado))
    assert (ex.id_fonte, ex.partido, ex.historico) == ("9", "XYZ", [{"data": "2019-01-01", "partido": "ABC"}])
    chamadas.clear()
    c.partidos()
    assert not [ch for ch in chamadas if ch[0].startswith("/deputados/")]


def test_tramitacao_da_resposta_ordena_acha_relator_e_relacionadas():
    r = prop.tramitacao_da_resposta(
        [{"dataHora": "2025-02-01T10:00", "sequencia": 2, "siglaOrgao": "CCJC", "descricaoTramitacao": "Designação de Relator", "descricaoSituacao": "Aguardando",
          "despacho": "Designado Relator, Dep. Fulano (ABC-SP)."},
         {"dataHora": "2025-01-01T10:00", "sequencia": 1, "siglaOrgao": "MESA", "descricaoTramitacao": "Apresentação", "descricaoSituacao": "Novo", "despacho": ""}],
        [{"uri": f"{API}/proposicoes/20", "siglaTipo": "PL", "numero": 5, "ano": 2024}, {"uri": f"{API}/proposicoes/3", "siglaTipo": "PEC", "numero": 1, "ano": 2020}])
    assert [e[0] for e in r["eventos"]] == ["2025-01-01", "2025-02-01"] and r["eventos"][0][4] is None
    assert r["relator"] == "Fulano (ABC-SP)" and r["relacionadas"] == [["3", "PEC 1/2020"], ["20", "PL 5/2024"]]


def test_tramitacoes_grava_eventos_e_nao_reconsulta_finalizada(tmp_path):
    c = coletor(tmp_path)
    velho = (HOJE - timedelta(days=30)).isoformat()
    guardar(c, 1, "PL")
    guardar(c, 2, "PL", finalizada=True, tramitacoes={"consultadoEm": velho, "relator": None, "relacionadas": []})
    guardar(c, 3, "PL", finalizada=False, tramitacoes={"consultadoEm": velho, "relator": None, "relacionadas": []})
    chamadas = roteador(c, {"/proposicoes/1/tramitacoes": {"dados": [{"dataHora": "2025-01-01T10:00", "sequencia": 1, "siglaOrgao": "MESA",
                                                                      "descricaoTramitacao": "Apresentação", "descricaoSituacao": "Novo", "despacho": "x"}]}})
    c.tramitacoes()
    assert sorted(ch[0] for ch in chamadas) == ["/proposicoes/1/relacionadas", "/proposicoes/1/tramitacoes", "/proposicoes/3/relacionadas",
                                                 "/proposicoes/3/tramitacoes"]
    evento = next(c.armazem.ler_modelos(prop.CHAVE, Tramitacao))
    assert (evento.id_fonte, evento.proposicao, evento.data, evento.orgao, evento.descricao, evento.situacao) == (
        "1|0000", "1", "2025-01-01", "MESA", "Apresentação", "Novo") and evento.detalhes == {"despacho": "x"}
    assert lidas(c)["1"].detalhes["tramitacoes"]["consultadoEm"] == HOJE.isoformat()


# ---------------------------------------------------------------- arquivos anuais

def test_temas_agrupa_por_projeto_e_ignora_requerimento(tmp_path):
    c = coletor(tmp_path, date(2023, 6, 1))
    linhas = [{"uriProposicao": f"{API}/proposicoes/10", "siglaTipo": "PL", "tema": "Saúde", "relevancia": 1},
              {"uriProposicao": f"{API}/proposicoes/10", "siglaTipo": "PL", "tema": "Educação", "relevancia": 5},
              {"uriProposicao": f"{API}/proposicoes/10", "siglaTipo": "PL", "tema": "Saúde", "relevancia": 2},
              {"uriProposicao": f"{API}/proposicoes/11", "siglaTipo": "REQ", "tema": "Saúde"}]
    roteador(c, {"/proposicoesTemas/json/proposicoesTemas-2023.json": {"dados": linhas}})
    c.temas()
    assert set(lidas(c)) == {"10"} and lidas(c)["10"].detalhes["temas"] == ["Educação", "Saúde"]


def test_temas_ano_que_falha_mantem_o_guardado(tmp_path):
    c = coletor(tmp_path, date(2023, 6, 1))
    guardar(c, 10, temas=["Antigo"])
    roteador(c, {"/proposicoesTemas/json/proposicoesTemas-2023.json": RuntimeError("HTTP 500")})
    c.temas()
    assert lidas(c)["10"].detalhes["temas"] == ["Antigo"] and c.avisos


def test_votacoes_proposicoes_guarda_so_projetos_dos_deputados(tmp_path):
    c = coletor(tmp_path, date(2023, 6, 1))
    guardar(c, 10, "PL")
    guardar(c, 11, "REQ")
    linhas = [{"idVotacao": "a-1", "data": "2023-05-02", "descricao": " segunda ", "proposicao_": {"id": 10}},
              {"idVotacao": "a-0", "data": "2023-04-01", "descricao": "primeira", "proposicao_": {"id": 10}},
              {"idVotacao": "a-1", "data": "2023-05-02", "descricao": "repetida", "proposicao_": {"id": 10}},
              {"idVotacao": "b-1", "data": "2023-05-03", "descricao": "req", "proposicao_": {"id": 11}},
              {"idVotacao": "c-1", "data": "2023-05-04", "descricao": "fora", "proposicao_": {"id": 99}}]
    roteador(c, {"/votacoesProposicoes/json/votacoesProposicoes-2023.json": {"dados": linhas}})
    c.votacoes_proposicoes()
    assert lidas(c)["10"].detalhes["votacoes"] == [{"id": "a-0", "data": "2023-04-01", "descricao": "primeira"},
                                                    {"id": "a-1", "data": "2023-05-02", "descricao": "segunda"}]
    assert "votacoes" not in lidas(c)["11"].detalhes and "99" not in lidas(c)


# ---------------------------------------------------------------- votações

def test_votos_nominal_busca_proposicao(tmp_path):
    c = coletor(tmp_path)
    roteador(c, {"/votacoes/55/votos": {"dados": [{"deputado_": {"id": 1}, "tipoVoto": "Sim"}, {"deputado_": {"id": 2}, "tipoVoto": "Não"}, {"tipoVoto": "Sim"}]},
                 "/votacoes/55": {"dados": {"proposicoesAfetadas": [{"id": 99, "siglaTipo": "PL", "numero": 3, "ano": 2025, "ementa": " Ementa "}]}}})
    v = c.votos({"id": "55", "data": "2025-04-01", "dataHoraRegistro": "2025-04-01T15:30:00", "siglaOrgao": "PLEN", "descricao": " Aprovado ", "aprovacao": 1})
    assert v["votos"] == [[1, "Sim"], [2, "Não"]]   # voto sem deputado é ignorado
    assert (v["proposicao"], v["propId"], v["ementa"]) == ("PL 3/2025", 99, "Ementa")
    assert (v["data"], v["hora"], v["aprovada"], v["descricao"]) == ("2025-04-01", "15:30", 1, "Aprovado")


def test_votos_simbolica_nao_consulta_detalhe(tmp_path):
    c = coletor(tmp_path)
    chamadas = roteador(c, {"/votacoes/55/votos": {"dados": []}})
    v = c.votos({"id": "55", "dataHoraRegistro": "2025-04-01T15:30:00", "proposicaoObjeto": "PL 1/2025"})
    assert v["votos"] == [] and v["proposicao"] == "PL 1/2025" and len(chamadas) == 1


def test_votos_erro_no_detalhe_mantem_votos(tmp_path):
    c = coletor(tmp_path)
    roteador(c, {"/votacoes/55/votos": {"dados": [{"deputado_": {"id": 1}, "tipoVoto": "Sim"}]}, "/votacoes/55": RuntimeError("HTTP 500")})
    v = c.votos({"id": "55", "dataHoraRegistro": "2025-04-01T15:30:00"})
    assert v["votos"] == [[1, "Sim"]] and v["propId"] is None and c.avisos


def test_votacoes_so_plenario_e_grava_votos(tmp_path):
    c = coletor(tmp_path)
    lista = [{"id": "1", "siglaOrgao": "PLEN", "data": "2026-12-07", "dataHoraRegistro": "2026-12-07T10:00:00", "aprovacao": 1},
             {"id": "2", "siglaOrgao": "CCJC", "data": "2026-12-07", "dataHoraRegistro": "2026-12-07T11:00:00"}]
    chamadas = roteador(c, {"/votacoes": lambda **p: {"dados": lista if p["dataInicio"] <= "2026-12-07" <= p["dataFim"] else [], "links": []},
                            "/votacoes/1/votos": {"dados": [{"deputado_": {"id": 5}, "tipoVoto": "Sim"}]},
                            "/votacoes/1": {"dados": {"proposicoesAfetadas": [{"id": 9, "siglaTipo": "PL", "numero": 1, "ano": 2026, "ementa": "e"}]}}})
    c.votacoes()
    votacoes = list(c.armazem.ler_modelos(prop.CHAVE, Votacao))
    assert [v.id_fonte for v in votacoes] == ["1"] and votacoes[0].proposicao == "9" and votacoes[0].resultado == "Aprovada"
    voto = next(c.armazem.ler_modelos(prop.CHAVE, Voto))
    assert (voto.id_fonte, voto.votacao, voto.parlamentar, voto.voto) == ("1|5", "1", "5", "Sim")
    assert not [ch for ch in chamadas if ch[0] == "/votacoes/2/votos"]
    assert (HOJE - date.fromisoformat(chamadas[0][1]["dataInicio"])).days == 90   # sem histórico: janela inicial


def test_votacoes_incremental_comeca_3_dias_antes_da_ultima(tmp_path):
    c = coletor(tmp_path)
    c.gravar([Votacao(fonte_id="x", id_fonte="1", casa="camara", data="2026-12-01")])
    chamadas = roteador(c, {})
    c.votacoes()
    assert chamadas[0][1]["dataInicio"] == "2026-11-28"


def test_votacoes_janela_com_erro_nao_para(tmp_path):
    c = coletor(tmp_path)
    roteador(c, {"/votacoes": RuntimeError("HTTP 500")})
    c.votacoes()
    assert c.avisos


def test_votacoes_nominal_sem_proposicao_gravada_e_relida_uma_vez(tmp_path):
    c = coletor(tmp_path)
    c.gravar([Votacao(fonte_id="x", id_fonte="9", casa="camara", data="2026-12-06", detalhes={"nominal": True, "hora": "10:00"})])
    chamadas = roteador(c, {"/votacoes/9/votos": {"dados": [{"deputado_": {"id": 5}, "tipoVoto": "Sim"}]}, "/votacoes/9": {"dados": {}}})
    c.votacoes()
    assert "/votacoes/9/votos" in [ch[0] for ch in chamadas]
    assert "propId" in next(c.armazem.ler_modelos(prop.CHAVE, Votacao)).detalhes


def test_orientacoes_guarda_so_nominais_e_ignora_em_branco(tmp_path):
    c = coletor(tmp_path)
    c.gravar([Votacao(fonte_id="x", id_fonte="1-1", casa="camara", data="2025-04-01", detalhes={"nominal": True}),
              Votacao(fonte_id="x", id_fonte="2-1", casa="camara", data="2025-04-02", detalhes={})])
    linhas = [{"idVotacao": "1-1", "siglaBancada": " PT ", "orientacao": " Sim "}, {"idVotacao": "1-1", "siglaBancada": "PL", "orientacao": "  "},
              {"idVotacao": "2-1", "siglaBancada": "PT", "orientacao": "Não"}, {"idVotacao": "9-9", "siglaBancada": "PT", "orientacao": "Sim"}]
    roteador(c, {"/votacoesOrientacoes/json/votacoesOrientacoes-2025.json": {"dados": linhas}})
    c.orientacoes()
    por_id = {v.id_fonte: v for v in c.armazem.ler_modelos(prop.CHAVE, Votacao)}
    assert por_id["1-1"].detalhes["orientacoes"] == {"PT": "Sim"} and "orientacoes" not in por_id["2-1"].detalhes


def test_rodar_executa_todas_as_etapas_sem_internet(tmp_path):
    c = coletor(tmp_path)
    roteador(c, {})
    assert c.rodar() == 0 and [n for n, _ in c.etapas()][0] == "proposicoes"


# ---------------------------------------------------------------- contratos

@pytest.mark.parametrize("contrato", prop.Coletor.CONTRATOS, ids=lambda c: c["nome"])
def test_contrato_tem_amostra_com_os_campos_usados(contrato):
    arquivo = AMOSTRAS / f"{contrato['nome']}.json"
    if not arquivo.exists():
        pytest.skip("amostra ainda não gravada (MB_GRAVAR_AMOSTRAS=1)")
    amostra = json.loads(arquivo.read_text(encoding="utf-8"))["amostra"]
    forma = contratos._contrato_apis().forma(amostra)
    falhas, _ = contratos.comparar(forma, forma, contrato["usados"])
    assert falhas == []
