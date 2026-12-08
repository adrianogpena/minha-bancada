import json
from datetime import date, timedelta

import pytest

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais import rn
from coleta.estaduais.rn import comum, legislativo as leg
from nucleo.esquemas import Parlamentar

HOJE = date(2026, 12, 7)
FIX = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"
TIPO = {"id": 1, "nome": "Sessão Plenária Ordinária"}


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def processo(pid, sigla="PL", numero=1, ano=2026, entrada="2026-03-10T10:00:00.000Z", dep=8, arquivado=None, descricao="PROJETO DE LEI"):
    return {"id": pid, "ementa": "Ementa  do projeto", "dataEntrada": entrada, "dataArquivamento": arquivado,
            "propositura": {"tipo": {"id": 1, "sigla": sigla, "descricao": descricao}, "numero": numero, "ano": ano},
            "iniciativa": {"tipo": "PARLAMENTAR", "parlamentar": {"id": dep}}}


class Api:
    def __init__(self, rotas):
        self.rotas = rotas
        self.chamadas = []

    def __call__(self, url, params=None, **kw):
        caminho = url.removeprefix(comum.API + "/")
        self.chamadas.append((caminho, dict(params or {})))
        rota = self.rotas[caminho]
        if isinstance(rota, Exception):
            raise rota
        return rota(params or {}) if callable(rota) else rota

    def de(self, caminho):
        return [p for c, p in self.chamadas if c == caminho]


def coletor(tmp_path, api=None, hoje=HOJE, deputados=True):
    c = rn.Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    if deputados:
        c.gravar([leg.parlamentar({"id": "8", "nome": "Cristiane Dantas", "nomeCivil": "Cristiane Dantas", "partido": "PSDB", "fonte": f"{comum.SITE}/parlamentar/8",
                                   "iniciativas": [3]}, 0),
                  leg.parlamentar({"id": "9", "nome": "Outro Deputado", "nomeCivil": None, "partido": "PT", "fonte": f"{comum.SITE}/parlamentar/9",
                                   "iniciativas": [4]}, 1)])
    if api is not None:
        c.json = api
    return c


def registros(c, entidade, ano=None):
    return list(c.armazem.ler(c.CHAVE, entidade, ano))


def dados(lista):
    return {"dados": lista}


def test_contratos_e_etapas_registrados(tmp_path):
    assert [c["nome"] for c in rn.Coletor.CONTRATOS] == [f"estadual_rn_{x}" for x in ("deputados", "projetos", "presenca", "votacao", "orgao", "pauta", "atas", "normas")]
    for c in rn.Coletor.CONTRATOS:
        falhas, _ = c["html"](amostra(c["nome"]))
        assert falhas == [], c["nome"]
    assert [n for n, _ in coletor(tmp_path, deputados=False).etapas()] == [
        "deputados", "projetos", "tramitação", "presença", "votações", "contratos do órgão", "pautas e atas", "normas", "completa"]


def test_parsers_do_porte_antigo():
    assert comum.titulo("FRANCISCO DE ASSIS DO PT") == "Francisco de Assis do PT" and comum.titulo("DR. BERNARDO") == "Dr. Bernardo"
    d = leg.deputado(amostra("estadual_rn_deputados")["parlamentar"][0])
    assert d["id"] == "8" and d["nome"] == "Cristiane Dantas" and d["partido"] == "PSDB" and d["iniciativas"] == [3] and "cpf" not in d
    processos = amostra("estadual_rn_projetos")["processos"]
    assert any(not leg.eh_projeto(p) for p in processos)
    p = next(p for p in processos if leg.eh_projeto(p))
    chave, m = next(iter(leg.montar_materias({"8": [p], "9": [p]})[p["propositura"]["ano"]].items()))
    assert m["idsAutores"] == ["8", "9"] and chave == f"{m['tipo']}-{m['numero']}-{m['ano']}" and m["emTramitacao"] is True
    assert leg.situacao_presenca({"chave": "presenca"}) == "presente" and leg.situacao_presenca({"chave": "ausencia-justificada"}) == "licenca"
    assert leg.situacao_presenca(None) == "ausente"
    a = amostra("estadual_rn_votacao")
    ids = {str(v["parlamentar"]["id"]) for v in a["detalhe"]["votacao"]["dados"]}
    v, mv = leg.votacao(a["processo"], a["detalhe"], ids)
    assert v["data"] == "2026-10-20" and v["aprovada"] is True and v["resultado"] == "Aprovado" and v["idMateria"] == "PL-394-2026"
    assert comum.dia_local("2026-10-29T02:30:00.000Z") == "2026-10-28"
    atas = leg.itens_ata(amostra("estadual_rn_atas")["reuniao"], amostra("estadual_rn_atas")["videos"])
    assert atas[0]["arquivos"][0]["url"].startswith(f"{comum.ATAS_SITE}/video/ata/")
    tramitacao = [{"situacaoProcesso": {"id": 27, "nome": "Lei Sancionada"}, "origem": {"data": "2026-05-01T12:00:00.000Z"}, "linkDOE": None},
                  {"situacaoProcesso": {"id": 26, "nome": "Lei Promulgada"}, "origem": {"data": "2026-06-01T12:00:00.000Z"}, "linkDOE": "https://doe"}]
    assert leg.situacao_da_norma(tramitacao)["id"] == 26
    movs = leg.movimentos_da_tramitacao([{"situacaoProcesso": {"nome": "B"}, "origem": {"data": "2026-02-01T12:00:00.000Z"}},
                                         {"situacaoProcesso": {"nome": "A"}, "origem": {"data": "2026-01-01T12:00:00.000Z"}}])
    assert [m["texto"] for m in movs] == ["A", "B"]


def test_deputados_gravam_iniciativas_e_ordem(tmp_path):
    bruto = amostra("estadual_rn_deputados")["parlamentar"]
    c = coletor(tmp_path, Api({"parlamentar": dados(bruto)}), deputados=False)
    c.coletar_deputados()
    lista = comum.deputados(c)
    assert [d["id"] for d in lista] == [str(p["id"]) for p in bruto] and lista[0]["iniciativas"] == [3]
    assert registros(c, "parlamentar")[0]["uf"] == "RN" and registros(c, "parlamentar")[0]["url"].startswith(comum.SITE)


def test_projetos_completa_e_depois_incremental_soma_autores(tmp_path):
    antigo = processo(1, numero=1, entrada="2023-05-01T10:00:00.000Z", ano=2023)
    novo = processo(2, numero=2, entrada="2026-12-06T10:00:00.000Z", ano=2026)
    nao_projeto = processo(3, sigla="REQ", numero=3, descricao="REQUERIMENTO")

    def lista(params):
        base = {3: [novo, nao_projeto, antigo], 4: [novo, processo(9, numero=2, ano=2026, entrada="2026-12-06T10:00:00.000Z", dep=9)]}
        return dados(base[params["iniciativa"]])

    api = Api({"processo": lista})
    c = coletor(tmp_path, api)
    assert c.completa
    c.coletar_projetos()
    assert {r["id_fonte"] for r in registros(c, "proposicao")} == {"PL-1-2023", "PL-2-2026"}
    por_chave = {r["id_fonte"]: r for r in registros(c, "proposicao")}
    assert [a["id_fonte"] for a in por_chave["PL-2-2026"]["autores"]] == ["8", "9"] and por_chave["PL-2-2026"].get("situacao") is None
    assert sorted(r["ano"] for r in registros(c, "coleta_arquivo") if r["arquivo"] == "materias") == [2023, 2024, 2025, 2026]
    assert {p["iniciativa"] for p in api.de("processo")} == {3, 4}
    c.fechar_completa()
    assert c.completa

    c._completas.add("normas")
    c.fechar_completa()
    assert not c.completa
    c.salvar_estado()

    dia = HOJE + timedelta(days=1)
    api2 = Api({"processo": lambda p: dados([processo(2, numero=2, entrada="2026-12-06T10:00:00.000Z", dep=8, arquivado="2026-12-07T00:00:00.000Z"),
                                              antigo] if p["iniciativa"] == 3 else [])})
    c2 = coletor(tmp_path, api2, hoje=dia)
    assert not c2.completa
    c2.coletar_projetos()
    assert [p["iniciativa"] for p in api2.de("processo")] == [3, 4]
    por_chave = {r["id_fonte"]: r for r in registros(c2, "proposicao")}
    assert [a["id_fonte"] for a in por_chave["PL-2-2026"]["autores"]] == ["8", "9"]
    assert por_chave["PL-2-2026"]["situacao"] == "Arquivado" and por_chave["PL-1-2023"].get("situacao") is None
    materias_2026 = next(r for r in registros(c2, "coleta_arquivo", 2026) if r["arquivo"] == "materias")
    assert materias_2026["coletado_em"] == dia.isoformat() and materias_2026["completa_em"] == HOJE.isoformat()


def test_projetos_erro_de_um_deputado_vira_aviso(tmp_path, capsys):
    def lista(params):
        if params["iniciativa"] == 4:
            raise RuntimeError("HTTP 500")
        return dados([processo(1, ano=2023, entrada="2023-05-01T10:00:00.000Z")])

    c = coletor(tmp_path, Api({"processo": lista}))
    c.coletar_projetos()
    assert "projetos de Outro Deputado" in capsys.readouterr().err
    assert [r["id_fonte"] for r in registros(c, "proposicao")] == ["PL-1-2023"]
    c.fechar_completa()
    assert c.completa


def test_tramitacao_le_so_o_que_falta_e_troca_movimentos(tmp_path):
    c = coletor(tmp_path)
    c.gravar([leg.proposicao("PL-1-2026", {"tipo": "PL", "numero": 1, "ano": 2026, "emTramitacao": True, "idsAutores": ["8"], "fonte": f"{comum.SITE}/projeto/11"}, {}),
              leg.proposicao("PL-2-2026", {"tipo": "PL", "numero": 2, "ano": 2026, "emTramitacao": False, "idsAutores": ["8"], "fonte": f"{comum.SITE}/projeto/12"}, {}),
              *leg.tramitacoes("PL-1-2026", 2026, None, [{"data": "2026-01-01", "texto": "A"}, {"data": "2026-01-02", "texto": "B"}, {"data": "2026-01-03", "texto": "C"}]),
              comum.visto("tramitacao", "12", "2026-10-01")])

    def tram(p):
        return [{"situacaoProcesso": {"nome": "Nova"}, "origem": {"data": "2026-02-01T12:00:00.000Z", "setor": {"nome": "MESA DIRETORA"}}, "observacao": " ok  sim "}]

    api = Api({"processo/11/tramitacao": tram, "processo/12/tramitacao": tram})
    c.json = api
    c.coletar_tramitacao()
    assert [c for c, _ in api.chamadas] == ["processo/11/tramitacao"]
    movimentos = registros(c, "tramitacao", 2026)
    assert [(m["id_fonte"], m["descricao"], m.get("orgao"), m["detalhes"].get("observacao")) for m in movimentos] == [("PL-1-2026#0000", "Nova", "Mesa Diretora", "ok sim")]
    assert {r["item"] for r in registros(c, "visto")} == {"11", "12"}


def test_presenca_guarda_sessoes_lidas_e_nao_repete_erro(tmp_path, capsys):
    sessoes = [{"id": 1, "dataInicio": "2026-03-01T13:00:00.000Z", "tipoReuniao": TIPO}, {"id": 2, "dataInicio": "2026-03-02T13:00:00.000Z", "tipoReuniao": TIPO},
               {"id": 3, "dataInicio": "2026-03-03T13:00:00.000Z", "tipoReuniao": TIPO}, {"id": 4, "dataInicio": "2026-03-04T13:00:00.000Z", "tipoReuniao": {"id": 3}}]
    quadro = [{"id": 8, "evento": {"chave": "presenca"}}, {"id": 9, "evento": {"chave": "ausencia-justificada-x"}}]
    api = Api({"reuniao": dados(sessoes), "reuniao/presenca/1": dados(quadro), "reuniao/presenca/2": dados(quadro),
               "reuniao/presenca/3": RuntimeError("HTTP 500")})
    c = coletor(tmp_path, api)
    c.coletar_presenca()
    contagem = {(r["parlamentar"], r["ano"]): r for r in registros(c, "presenca")}
    assert contagem[("8", 2026)]["presencas"] == 2 and contagem[("9", 2026)]["detalhes"]["licenca"] == 2 and contagem[("8", 2026)]["sessoes"] == 2
    assert [r["item"] for r in registros(c, "falha")] == ["3"] and "erro em 1 sessões plenárias" in capsys.readouterr().err
    api.chamadas.clear()
    c2 = coletor(tmp_path, api, hoje=HOJE + timedelta(days=1))
    c2.coletar_presenca()
    assert api.de("reuniao/presenca/1") == [] and api.de("reuniao/presenca/3") == []


def test_presenca_prazo_esgotado_guarda_o_lido(tmp_path):
    sessoes = [{"id": 1, "dataInicio": "2026-03-01T13:00:00.000Z", "tipoReuniao": TIPO}, {"id": 2, "dataInicio": "2026-03-02T13:00:00.000Z", "tipoReuniao": TIPO}]

    def presenca(p):
        return dados([{"id": 8, "evento": {"chave": "presenca"}}])

    api = Api({"reuniao": dados(sessoes), "reuniao/presenca/1": presenca, "reuniao/presenca/2": PrazoEsgotado("fim")})
    c = coletor(tmp_path, api)
    c.sessoes_plenarias()
    with pytest.raises(PrazoEsgotado):
        c.coletar_presenca()
    assert [r["id_fonte"] for r in registros(c, "presenca_sessao")] == ["1"]


def test_votacoes_filtra_candidatas_e_guarda_existentes(tmp_path, capsys):
    a = amostra("estadual_rn_votacao")
    reuniao = a["processo"]["resultadoVotacao"]["reuniao"]["id"]
    ids = [str(v["parlamentar"]["id"]) for v in a["detalhe"]["votacao"]["dados"]]
    c = coletor(tmp_path)
    c.gravar([Parlamentar(fonte_id=comum.F_API, id_fonte=i, casa="alrn", uf="RN", nome=f"Dep {i}", detalhes={"ordem": n}) for n, i in enumerate(ids)])
    c._sessoes_plenarias = [{"id": reuniao}]
    vid = f"{a['processo']['id']}-{reuniao}"
    fora = {**a["processo"], "id": 1, "resultadoVotacao": {**a["processo"]["resultadoVotacao"], "reuniao": {"id": 1}}}
    sem_detalhe = {**a["processo"], "id": 2}
    api = Api({"processo/ultimas-votacoes": dados([a["processo"], fora, sem_detalhe]), f"processo/{a['processo']['id']}/detalhamento-votacao/{reuniao}": a["detalhe"],
               f"processo/2/detalhamento-votacao/{reuniao}": RuntimeError("HTTP 500")})
    c.json = api
    c.coletar_votacoes()
    votacao = registros(c, "votacao")[0]
    assert votacao["id_fonte"] == vid and votacao["resultado"] == "Aprovado" and votacao["detalhes"]["aprovada"] is True and votacao["proposicao"] == "PL-394-2026"
    assert len(registros(c, "voto")) == len(ids) and registros(c, "materia_votada")[0]["id_fonte"] == "PL-394-2026"
    assert "detalhe de 1 votações" in capsys.readouterr().err
    api.chamadas.clear()
    c.coletar_votacoes()
    assert api.de(f"processo/{a['processo']['id']}/detalhamento-votacao/{reuniao}") == []


def test_orgao_le_ano_a_ano_pula_encerrado_e_mantem_anterior(tmp_path, monkeypatch, capsys):
    a = amostra("estadual_rn_orgao")
    monkeypatch.setattr(leg.time, "sleep", lambda s: None)
    chamadas = []

    def registros_pncp(coletor, recurso, cnpj, ano):
        chamadas.append((recurso, ano))
        if ano == 2024:
            raise RuntimeError("HTTP 429")
        return a["contratos"] if recurso == "contratos" else a["atas"]

    monkeypatch.setattr(leg.pncp, "registros", registros_pncp)
    c = coletor(tmp_path, deputados=False)
    c.coletar_orgao()
    assert "contratos e atas de registro 2024" in capsys.readouterr().err
    assert {r["tipo"] for r in registros(c, "contrato", 2026)} == {"contrato", "ata"} and registros(c, "contrato", 2024) == []
    assert registros(c, "contrato", 2023)[0]["fonte_id"] == comum.F_PNCP
    chamadas.clear()
    c.coletar_orgao()
    assert (("contratos", 2023) not in chamadas) is True and ("contratos", 2026) in chamadas

    monkeypatch.setattr(leg.pncp, "registros", lambda *x, **k: [])
    with pytest.raises(RuntimeError, match="lista vazia"):
        c.orgao_do_ano(2026)
    assert registros(c, "contrato", 2026)


def test_pautas_e_atas_incremental_e_erro_vira_falha(tmp_path):
    a = amostra("estadual_rn_pauta")
    recente = f"{(HOJE - timedelta(days=1)).isoformat()}T13:00:00.000Z"
    sessoes = [{"id": 1, "numero": 1, "dataInicio": "2023-05-02T13:00:00.000Z", "tipoReuniao": TIPO},
               {"id": 2, "numero": 2, "dataInicio": recente, "tipoReuniao": TIPO},
               {"id": 3, "numero": 3, "dataInicio": "2023-06-02T13:00:00.000Z", "tipoReuniao": TIPO}]

    def processos(p):
        if p["reuniao"] == 3:
            raise RuntimeError("HTTP 500")
        return dados(a["fases"][str(p["faseReuniao"])])

    def videos(p):
        return dados([{"id": 90, "hash": "abc", "titulo": "Sessão", "ata": "<p>x</p>"}])

    api = Api({"processo": processos, "legis-videos/reuniao/1": videos, "legis-videos/reuniao/2": videos, "legis-videos/reuniao/3": videos})
    c = coletor(tmp_path, api)
    c._sessoes_plenarias = sessoes
    c.coletar_pautas_atas()
    assert {r["id_fonte"] for r in registros(c, "sessao", 2023)} == {"ordem-do-dia|1", "atas|90"}
    assert [r["item"] for r in registros(c, "falha", 2023)] == ["3"] and [r["item"] for r in registros(c, "visto", 2023)] == ["1"]
    pauta = next(r for r in registros(c, "sessao", 2023) if r["tipo"] == "pauta")
    assert pauta["fonte_id"] == comum.F_SITE and pauta["detalhes"]["processos"] and pauta["data"] == "2023-05-02"

    api.chamadas.clear()
    c2 = coletor(tmp_path, api)
    c2._sessoes_plenarias = sessoes
    c2.coletar_pautas_atas()
    assert {p["reuniao"] for p in api.de("processo")} == {2}
    assert [r["detalhes"]["reuniao"] for r in registros(c2, "sessao", 2026) if r["tipo"] == "ata"] == [2]


def test_normas_le_so_o_que_falta_e_incremental(tmp_path):
    a = amostra("estadual_rn_normas")
    lista = [p for p in a["lista"]]
    pid = lista[0]["id"]
    tram = a["tramitacao"]
    projeto = a["processo"]
    deputado = str(projeto["iniciativa"]["parlamentar"]["id"])

    def processos(params):
        return dados([{**p, "iniciativa": projeto["iniciativa"]} for p in lista] if params["tipoPropositura"] == 1 else [])

    rotas = {"processo": processos, f"processo/{projeto['id']}": projeto}
    for p in lista:
        rotas[f"processo/{p['id']}/tramitacao"] = tram if p["id"] == lista[0]["id"] else []
    api = Api(rotas)
    c = coletor(tmp_path, api)
    c.gravar([Parlamentar(fonte_id=comum.F_API, id_fonte=deputado, casa="alrn", uf="RN", nome="Dep", detalhes={"ordem": 5})])
    c.coletar_normas()
    normas = registros(c, "norma")
    assert len(normas) == 1 and normas[0]["detalhes"]["idsDeputados"] == [deputado] and normas[0]["url"]
    assert {r["item"] for r in registros(c, "visto")} == {str(p["id"]) for p in lista}
    c._completas.add("projetos")
    c.fechar_completa()
    assert not c.completa
    c.salvar_estado()

    api.chamadas.clear()
    c2 = coletor(tmp_path, api, hoje=HOJE + timedelta(days=1))
    c2.coletar_normas()
    assert api.de("processo")[0]["dataInicio"] == (HOJE - timedelta(days=1)).isoformat() and not [c for c, _ in api.chamadas if c.endswith("/tramitacao")]


def test_normas_erro_na_tramitacao_vira_aviso_e_nao_fecha_completa(tmp_path, capsys):
    a = amostra("estadual_rn_normas")
    p = a["lista"][0]
    deputado = str(p["iniciativa"]["parlamentar"]["id"])
    api = Api({"processo": lambda params: dados([p] if params["tipoPropositura"] == 1 else []), f"processo/{p['id']}/tramitacao": RuntimeError("HTTP 500")})
    c = coletor(tmp_path, api)
    c.gravar([Parlamentar(fonte_id=comum.F_API, id_fonte=deputado, casa="alrn", uf="RN", nome="Dep", detalhes={"ordem": 5})])
    c.coletar_normas()
    assert "erro na tramitação de 1 projetos" in capsys.readouterr().err and registros(c, "visto") == []
    assert "normas" not in c._completas


def test_rodar_roda_etapas_e_falha_de_uma_nao_para_as_outras(tmp_path, capsys):
    c = coletor(tmp_path, Api({"parlamentar": RuntimeError("HTTP 500")}), deputados=False)
    chamadas = []
    c.etapas = lambda: [("a", lambda: c.coletar_deputados()), ("b", lambda: chamadas.append("b"))]
    assert c.rodar() == 0 and chamadas == ["b"]
    assert c.estado["etapas_falhas"] == ["a"] and "deputados" not in capsys.readouterr().out
