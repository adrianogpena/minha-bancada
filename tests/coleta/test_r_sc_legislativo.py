from datetime import date

import pytest

from coleta.base import PrazoEsgotado
from coleta.estaduais.sc import comum, legislativo
from test_r_sc_apoio import DEPUTADOS, amostra, cartao_proposicao, cartao_sessao, coletor, fingir_get, lida, pagina_presenca


def guardar(c, ano, materias, coletado, completa=None, vistas=None, governo=None):
    comum.gravar_materias(c, ano, materias, vistas or {})
    comum.gravar_governo(c, ano, governo or {})
    c.gravar([comum.coleta_arquivo("materias", ano, coletado, completa), comum.coleta_arquivo("governo", ano, coletado)])


def materia(codigo="AB123", numero=9, **extra):
    return {"tipo": "PL", "numero": numero, "ano": 2026, "dataApresentacao": "2026-02-10", "ementa": "e", "situacao": "Em tramitação", "idFonte": codigo,
            "linkTexto": f"{comum.ELEGIS}/proposicoes/{codigo}/documentos", "fonte": f"{comum.ELEGIS}/proposicoes/{codigo}", "idsAutores": ["10"], "idsDeputados": ["10"], **extra}


def test_parse_deputados_do_contrato():
    a = amostra("estadual_sc_deputados")
    lista = legislativo.parse_deputados(a["html"])
    assert lista[0] == {"nomeCivil": "ALEXANDER BRASIL ALVES PEREIRA", "idContracheque": "10230"}
    assert legislativo._conferir_deputados(a) == ([], [])


def test_montar_deputados_usa_urna_e_partido_do_tse(tmp_path):
    eleitos = [{"id": "1", "nome": "Altair Silva", "nomeCivil": "Altair da Silva", "partido": "PP", "email": "A@X.COM"},
               {"id": "2", "nome": "Paulinha", "nomeCivil": "Ana Paula da Silva", "partido": "PODE", "email": None}]
    lista = [{"nomeCivil": "ALTAIR SILVA", "idContracheque": "11"}, {"nomeCivil": "PAULINHA", "idContracheque": "12"}, {"nomeCivil": "FULANO DE TAL", "idContracheque": "99"}]
    deputados = {d["id"]: d for d in legislativo.montar_deputados(lista, eleitos)}
    assert deputados["11"]["nome"] == "Altair Silva" and deputados["11"]["nomeCivil"] == "Altair da Silva" and deputados["11"]["partido"] == "PP"
    assert deputados["11"]["email"] == "a@x.com" and deputados["11"]["nomeFonte"] == "Altair Silva"
    assert deputados["12"]["nome"] == "Paulinha" and deputados["12"]["partido"] == "PODE"
    assert deputados["99"]["nome"] == "Fulano De Tal" and deputados["99"]["partido"] is None


def test_etapa_deputados_grava_e_sem_deputados_mantem_a_lista(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path, deputados=False)
    monkeypatch.setattr(c, "deputados_do_tse", lambda uf: [])
    fingir_get(monkeypatch, c, lambda url, params: amostra("estadual_sc_deputados")["html"])
    legislativo.deputados(c)
    gravados = comum.por_ordem(c.armazem.ler(c.CHAVE, "parlamentar"))
    assert len(gravados) == 2 and gravados[0]["fonte_id"] == comum.F_TRANSP and gravados[0]["uf"] == "SC" and gravados[0]["url"] == comum.DEPUTADOS_URL
    fingir_get(monkeypatch, c, lambda url, params: "<html></html>")
    legislativo.deputados(c)
    assert "nenhum deputado" in capsys.readouterr().err
    assert len(list(c.armazem.ler(c.CHAVE, "parlamentar"))) == 2


def test_parse_sessoes_e_presenca_do_contrato():
    a = amostra("estadual_sc_sessoes")
    sessoes = legislativo.parse_sessoes(a["lista"])
    assert len(sessoes) == 2 and all(s["codigo"] and s["data"] and "Sessão" in s["titulo"] for s in sessoes)
    assert {s["situacao"] for s in sessoes} <= {"Realizada", "Horário regimental"}
    assert a["total"] >= 2
    assert legislativo.parse_presenca(a["presenca"])["Altair Silva"] == "Presente"
    assert legislativo._conferir_sessoes(a) == ([], [])


def test_tipo_presenca():
    assert [legislativo.tipo_presenca(x) for x in ("Presente", "Ausência justificada", "Ausente", "Licença")] == ["presente", "licenca", "ausente", "licenca"]


def test_itens_presenca_soma_por_mes_e_ignora_sessao_vazia(tmp_path):
    c = coletor(tmp_path)
    sessoes = {
        "a": {"data": "2026-09-01", "presencas": {"Alex Brasil": "Presente", "Altair Silva": "Ausência justificada", "Desconhecido": "Presente"}},
        "b": {"data": "2026-09-02", "presencas": {"Alex Brasil": "Ausente", "Altair Silva": "Presente"}},
        "c": {"data": "2026-09-03", "presencas": {}},
        "d": {"data": "2026-10-01", "presencas": {"Alex Brasil": "Presente"}},
    }
    itens = {(i["idDeputado"], i["periodo"]): i for i in legislativo.itens_presenca(sessoes, DEPUTADOS, c.ligar)}
    assert itens[("10", "2026-09")] == {"idDeputado": "10", "periodo": "2026-09", "presente": 1, "ausente": 1, "licenca": 0, "totalSessoes": 2, "fonte": comum.SESSOES_URL}
    assert itens[("11", "2026-09")]["licenca"] == 1 and itens[("11", "2026-09")]["presente"] == 1
    assert itens[("10", "2026-10")]["totalSessoes"] == 1
    assert len(itens) == 3


def test_parsers_com_html_vazio():
    assert legislativo.parse_deputados("") == []
    assert legislativo.parse_sessoes("") == []
    assert legislativo.parse_presenca("") == {}
    assert legislativo.total_paginas('<a href="/sessoes-plenarias?page=2">2</a><a href="/sessoes-plenarias?page=7">7</a>') == 7
    assert legislativo.total_paginas("<html></html>") == 1


def test_conferir_com_falhas():
    assert legislativo._conferir_deputados({"html": ""}) == (["tabela de deputados sem linhas"], [])
    sem_situacao = '<div class="card card-alesc mb-4"><a href="/sessoes-plenarias/x1/presenca">v</a><h4 class="mb-1">T</h4>01/02/2026 ·</div>'
    assert legislativo._conferir_sessoes({"lista": sem_situacao, "presenca": ""}) == (["sessão sem data ou situação", "página de presença sem linhas"], [])
    assert legislativo._conferir_sessoes({"lista": "", "presenca": pagina_presenca(("A", "Presente"))}) == (["lista de sessões plenárias vazia"], [])


def test_presenca_incremental_pula_sessao_lida_e_para_na_data_antiga(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    c.gravar([comum.sessao("s1", {"data": "2026-03-10", "titulo": "Sessão s1", "presencas": {"Alex Brasil": "Ausente"}})])
    lista = (cartao_sessao("s1", "10/03/2026", "Realizada") + cartao_sessao("s4", "11/03/2026", "Realizada")
             + cartao_sessao("s2", "12/03/2026", "Horário regimental") + cartao_sessao("s3", "15/01/2023", "Realizada")
             + '<a href="/sessoes-plenarias?page=2">2</a>')

    def resposta(url, params):
        if url == comum.SESSOES_URL:
            return lista
        assert url == f"{comum.SESSOES_URL}/s4/presenca"
        return pagina_presenca(("Alex Brasil", "Presente"))

    chamadas = fingir_get(monkeypatch, c, resposta)
    legislativo.presenca(c)
    assert [p["page"] for u, p in chamadas if u == comum.SESSOES_URL] == [1]
    assert set(comum.sessoes_gravadas(c.armazem)) == {"s1", "s4"}
    itens = [comum.item_presenca(r) for r in c.armazem.ler(c.CHAVE, "presenca")]
    assert itens == [{"idDeputado": "10", "periodo": "2026-03", "presente": 1, "ausente": 1, "licenca": 0, "totalSessoes": 2, "fonte": comum.SESSOES_URL}]
    assert comum.coleta_lida(c, "presenca", None)["coletado_em"] == "2026-11-03"


def test_presenca_le_todas_as_paginas_da_lista(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    paginas = {1: cartao_sessao("s1", "10/03/2026", "Realizada") + '<a href="/sessoes-plenarias?page=2">2</a>',
               2: cartao_sessao("s2", "11/03/2026", "Realizada") + '<a href="/sessoes-plenarias?page=2">2</a>'}
    chamadas = fingir_get(monkeypatch, c, lambda url, params: paginas[params["page"]] if url == comum.SESSOES_URL else pagina_presenca(("Altair Silva", "Presente")))
    legislativo.presenca(c)
    assert [p["page"] for u, p in chamadas if u == comum.SESSOES_URL] == [1, 2]
    assert set(comum.sessoes_gravadas(c.armazem)) == {"s1", "s2"}


def test_presenca_sem_sessoes_grava_so_a_coleta(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    fingir_get(monkeypatch, c, lambda url, params: "")
    legislativo.presenca(c)
    assert comum.sessoes_gravadas(c.armazem) == {} and list(c.armazem.ler(c.CHAVE, "presenca")) == []
    assert comum.coleta_lida(c, "presenca", None) is not None


def test_proposicoes_da_pagina_le_cartao_completo_e_minimo():
    html = (cartao_proposicao("AB123", "PL./0667/2026", ["Deputado Alex Brasil", "Comissão de Finanças"])
            + '<div class="card card-alesc">sem link</div>'
            + '<div class="card card-alesc"><a href="/proposicoes/ZZ9">REQ/1/2026</a></div>')
    completo, minimo = legislativo.proposicoes_da_pagina(html)
    assert completo == {"codigo": "AB123", "tipo": "PL", "numero": 667, "ano": 2026, "ementa": "Dispõe sobre algo", "dataApresentacao": "2026-02-10",
                        "autores": ["Deputado Alex Brasil", "Comissão de Finanças"], "situacao": "Em tramitação"}
    assert minimo == {"codigo": "ZZ9", "tipo": "REQ", "numero": 1, "ano": 2026, "ementa": "", "dataApresentacao": None, "autores": [], "situacao": None}


def test_total_proposicoes():
    assert legislativo.total_proposicoes("Exibindo 1 - 10 de 1.234 registros") == 1234
    assert legislativo.total_proposicoes("<html></html>") == 0


def test_ler_proposicoes_pagina_a_pagina_ate_o_total(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    p1 = (cartao_proposicao("A1", "PL/1/2026", ["Deputado Alex Brasil"]) + cartao_proposicao("A2", "PL/2/2026", ["Deputado Alex Brasil"]) + "Exibindo 1 - 2 de 3")
    p2 = cartao_proposicao("A3", "PL/3/2026", ["Deputado Alex Brasil"]) + "Exibindo 3 - 3 de 3"
    chamadas = fingir_get(monkeypatch, c, lambda url, params: p1 if params["page"] == 1 else p2)
    assert [p["codigo"] for p in legislativo.ler_proposicoes(c, 2026)] == ["A1", "A2", "A3"]
    assert chamadas[0][1] == {"arquivados": 1, "inicio": "2026-01-01", "fim": "2026-12-31", "page": 1}
    legislativo.ler_proposicoes(c, 2026, "2026-05-01")
    assert chamadas[-1][1]["inicio"] == "2026-05-01"


def test_ler_proposicoes_pagina_vazia_encerra(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    chamadas = fingir_get(monkeypatch, c, lambda url, params: "")
    assert legislativo.ler_proposicoes(c, 2026) == [] and len(chamadas) == 1


def test_autor_deputado_e_do_governador():
    assert legislativo.autor_deputado("Deputado Jerry Comper") == "Jerry Comper"
    assert legislativo.autor_deputado(" Deputada Ana Paula ") == "Ana Paula"
    assert legislativo.autor_deputado("Governador do Estado") is None
    assert legislativo.autor_deputado(None) is None
    assert legislativo.do_governador({"autores": ["Comissão", "Governador do Estado"]}) is True
    assert legislativo.do_governador({"autores": ["Comissão"]}) is False


def test_separar_proposicoes_deputado_governador_e_demais(tmp_path):
    c = coletor(tmp_path)
    lidas = [lida("A1", 1, ["Deputado Alex Brasil", "Comissão"]), lida("G1", 2, ["Governador do Estado"]), lida("C1", 3, ["Comissão de Finanças"])]
    materias, governo = legislativo.separar_proposicoes(lidas, DEPUTADOS, c.ligar)
    assert list(materias) == ["PL-1-2026"] and list(governo) == ["PL-2-2026"]
    assert materias["PL-1-2026"]["idsDeputados"] == ["10"] and materias["PL-1-2026"]["idsAutores"] == ["10"]
    assert materias["PL-1-2026"]["fonte"] == f"{comum.ELEGIS}/proposicoes/A1" and materias["PL-1-2026"]["idFonte"] == "A1"
    assert governo["PL-2-2026"]["tipoDescricao"] == "PL"


def test_proposicoes_sem_arquivo_leitura_completa_e_separa_governo(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    monkeypatch.setattr(legislativo, "PRIMEIRO_ANO", 2026)
    chamadas = []
    lidas = [lida("A1", 1, ["Deputado Alex Brasil"]), lida("G1", 2, ["Governador do Estado"]), lida("C1", 3, ["Comissão"])]
    monkeypatch.setattr(legislativo, "ler_proposicoes", lambda c_, ano, inicio=None: chamadas.append((ano, inicio)) or lidas)
    legislativo.proposicoes(c)
    assert chamadas == [(2026, None)]
    materias, governo, _ = comum.materias_do_ano(c, 2026)
    assert list(materias) == ["PL-1-2026"] and list(governo) == ["PL-2-2026"]
    assert comum.coleta_lida(c, "materias", 2026)["completa_em"] == "2026-11-03"
    proposicao = next(r for r in c.armazem.ler(c.CHAVE, "proposicao", 2026) if r["id_fonte"] == "deputado|PL-1-2026")
    assert proposicao["fonte_id"] == comum.F_ELEGIS and proposicao["url"].endswith("/proposicoes/A1") and proposicao["numero"] == "1"


def test_proposicoes_incremental_junta_com_o_guardado(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    monkeypatch.setattr(legislativo, "PRIMEIRO_ANO", 2026)
    guardar(c, 2026, {"PL-9-2026": materia()}, "2026-11-01", "2026-11-01", governo={"MSG-8-2026": {"tipo": "MSG", "numero": 8, "ano": 2026, "tipoDescricao": "MSG"}})
    chamadas = []
    novas = [lida("A1", 1, ["Deputado Alex Brasil"]), lida("G1", 2, ["Governador do Estado"])]
    monkeypatch.setattr(legislativo, "ler_proposicoes", lambda c_, ano, inicio=None: chamadas.append((ano, inicio)) or novas)
    legislativo.proposicoes(c)
    assert chamadas == [(2026, "2026-10-31")]
    materias, governo, _ = comum.materias_do_ano(c, 2026)
    assert set(materias) == {"PL-9-2026", "PL-1-2026"} and set(governo) == {"MSG-8-2026", "PL-2-2026"}
    registro = comum.coleta_lida(c, "materias", 2026)
    assert registro["completa_em"] == "2026-11-01" and registro["coletado_em"] == "2026-11-03"


def test_proposicoes_completa_velha_rele_tudo_e_substitui(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    monkeypatch.setattr(legislativo, "PRIMEIRO_ANO", 2026)
    guardar(c, 2026, {"PL-9-2026": materia()}, "2026-10-01", "2026-10-01")
    chamadas = []
    monkeypatch.setattr(legislativo, "ler_proposicoes", lambda c_, ano, inicio=None: chamadas.append((ano, inicio)) or [lida("A1", 1, ["Deputado Alex Brasil"])])
    legislativo.proposicoes(c)
    assert chamadas == [(2026, None)]
    materias, _, _ = comum.materias_do_ano(c, 2026)
    assert list(materias) == ["PL-1-2026"] and comum.coleta_lida(c, "materias", 2026)["completa_em"] == "2026-11-03"


def test_proposicoes_completa_guarda_movimentos_e_vistas_do_que_continua(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    monkeypatch.setattr(legislativo, "PRIMEIRO_ANO", 2026)
    movimentos = [{"data": "2026-03-01", "texto": "Lido", "orgao": "Diretoria"}, {"data": "2026-03-02", "texto": "Arquivado"}]
    guardar(c, 2026, {"PL-1-2026": materia("A1", 1, movimentos=movimentos)}, "2026-10-01", "2026-10-01", vistas={"PL-1-2026": "2026-10-20"})
    monkeypatch.setattr(legislativo, "ler_proposicoes", lambda c_, ano, inicio=None: [lida("A1", 1, ["Deputado Alex Brasil"])])
    legislativo.proposicoes(c)
    materias, _, vistas = comum.materias_do_ano(c, 2026)
    assert materias["PL-1-2026"]["movimentos"] == movimentos and vistas == {"PL-1-2026": "2026-10-20"}


def test_proposicoes_completa_com_lista_vazia_mantem_o_arquivo(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    monkeypatch.setattr(legislativo, "PRIMEIRO_ANO", 2026)
    guardar(c, 2026, {"PL-9-2026": materia()}, "2026-10-01", "2026-10-01")
    monkeypatch.setattr(legislativo, "ler_proposicoes", lambda c_, ano, inicio=None: [])
    with pytest.raises(RuntimeError, match="lista vazia"):
        legislativo.proposicoes(c)
    assert list(comum.materias_do_ano(c, 2026)[0]) == ["PL-9-2026"]


def test_proposicoes_ano_encerrado_nao_e_lido(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    monkeypatch.setattr(legislativo, "PRIMEIRO_ANO", 2023)
    guardar(c, 2023, {"x": materia()}, "2026-10-01", "2026-11-01")
    anos = []
    monkeypatch.setattr(legislativo, "ler_proposicoes", lambda c_, ano, inicio=None: anos.append(ano) or [])
    legislativo.proposicoes(c)
    assert anos == [2024, 2025, 2026]


def test_parse_movimentos_do_contrato():
    achados = legislativo.parse_movimentos(amostra("estadual_sc_movimentos")["html"])
    assert len(achados) == 8
    assert achados[0] == {"data": "2026-11-25", "texto": "Encaminhado para leitura no Expediente", "orgao": "Diretoria Legislativa"}
    assert [m["data"] for m in achados] == sorted(m["data"] for m in achados)
    assert legislativo._conferir_movimentos(amostra("estadual_sc_movimentos")) == ([], [])


def test_precisa_movimentos():
    hoje = date(2026, 11, 28)
    assert legislativo.precisa_movimentos("PL-1-2026", 2026, {}, hoje)
    assert not legislativo.precisa_movimentos("PL-1-2026", 2026, {"PL-1-2026": "2026-11-27"}, hoje)
    assert legislativo.precisa_movimentos("PL-1-2026", 2026, {"PL-1-2026": "2026-01-01"}, hoje)
    assert not legislativo.precisa_movimentos("PL-1-2024", 2024, {"PL-1-2024": "2024-01-01"}, hoje)


def test_movimentos_grava_e_nao_rele(tmp_path, monkeypatch):
    c = coletor(tmp_path, hoje=date(2026, 11, 28))
    monkeypatch.setattr(legislativo, "PRIMEIRO_ANO", 2026)
    guardar(c, 2026, {"PL-1-2026": materia("abcde", 1)}, "2026-11-27", "2026-11-27")
    chamadas = fingir_get(monkeypatch, c, lambda url, params: amostra("estadual_sc_movimentos")["html"])
    legislativo.movimentos(c)
    legislativo.movimentos(c)
    materias, _, vistas = comum.materias_do_ano(c, 2026)
    assert len(materias["PL-1-2026"]["movimentos"]) == 8 and vistas == {"PL-1-2026": "2026-11-28"}
    assert [u for u, _ in chamadas] == [f"{comum.ELEGIS}/proposicoes/abcde"]
    tramitacao = next(iter(c.armazem.ler(c.CHAVE, "tramitacao", 2026)))
    assert tramitacao["proposicao"] == "deputado|PL-1-2026" and tramitacao["url"] == f"{comum.ELEGIS}/proposicoes/abcde"


def test_movimentos_falha_de_uma_pagina_so_avisa(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path)
    monkeypatch.setattr(legislativo, "PRIMEIRO_ANO", 2026)
    guardar(c, 2026, {"PL-1-2026": materia("a1", 1), "PL-2-2026": materia("a2", 2)}, "2026-11-01", "2026-11-01")

    def resposta(url, params):
        if url.endswith("/a1"):
            raise RuntimeError("fora do ar")
        return amostra("estadual_sc_movimentos")["html"]

    fingir_get(monkeypatch, c, resposta)
    legislativo.movimentos(c)
    assert "SC: movimentos de PL-1-2026: fora do ar" in capsys.readouterr().err
    materias, _, vistas = comum.materias_do_ano(c, 2026)
    assert "movimentos" not in materias["PL-1-2026"] and len(materias["PL-2-2026"]["movimentos"]) == 8 and set(vistas) == {"PL-2-2026"}


def test_movimentos_prazo_esgotado_guarda_o_lido_e_levanta(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    monkeypatch.setattr(legislativo, "PRIMEIRO_ANO", 2026)
    guardar(c, 2026, {"PL-1-2026": materia("a1", 1), "PL-2-2026": materia("a2", 2)}, "2026-11-01", "2026-11-01")

    def resposta(url, params):
        if url.endswith("/a2"):
            raise PrazoEsgotado("prazo")
        return amostra("estadual_sc_movimentos")["html"]

    fingir_get(monkeypatch, c, resposta)
    with pytest.raises(PrazoEsgotado):
        legislativo.movimentos(c)
    materias, _, vistas = comum.materias_do_ano(c, 2026)
    assert len(materias["PL-1-2026"]["movimentos"]) == 8 and set(vistas) == {"PL-1-2026"}


def test_rodar_etapa_que_falha_nao_derruba_as_outras(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path, deputados=False)
    monkeypatch.setattr(c, "deputados_do_tse", lambda uf: [])
    tabela = amostra("estadual_sc_deputados")["html"]

    def resposta(url, params):
        if url == comum.DEPUTADOS_URL and not params:
            return tabela
        raise RuntimeError("fora do ar")

    fingir_get(monkeypatch, c, resposta)
    assert c.rodar() == 0
    err = capsys.readouterr().err
    assert "presença" in err and "remuneração" in err and "regras da cota" in err
    assert len(list(c.armazem.ler(c.CHAVE, "parlamentar"))) == 2
