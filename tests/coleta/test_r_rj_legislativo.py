import json
from datetime import date

import pytest
import requests

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais.rj import Coletor, comum, legislativo
from nucleo.armazem import Armazem

HOJE = date(2026, 11, 2)
AMOSTRAS = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"
BASE = comum.BASE

DEPUTADOS = [
    {"id": "1", "nome": "Alan Lopes", "nomeCivil": "Alan Lopes Santana"},
    {"id": "2", "nome": "Jair Bittencourt", "nomeCivil": "Jair de Siqueira Bittencourt Junior"},
    {"id": "3", "nome": "Dr Deodalto", "nomeCivil": "Deodalto Jose Ferreira"},
    {"id": "4", "nome": "Yuri", "nomeCivil": "Yuri Lucas Carius de Moura Almeida"},
]
DEPUTADOS_NOMES = [{"id": "1", "nome": "Alan Lopes", "nomeCivil": "Alan Lopes Santana"}, {"id": "2", "nome": "Tia Ju", "nomeCivil": "Julia Silva"}]


class Resp:
    def __init__(self, conteudo: bytes):
        self.content = conteudo


def amostra(nome):
    return json.loads((AMOSTRAS / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, rotas=(), deputados=DEPUTADOS_NOMES, hoje=HOJE):
    c = Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    c.ESPERA_QUEDA = 0
    c.pedidos = []
    c.deputados_do_tse = lambda uf: deputados

    def get(url, **kw):
        c.pedidos.append(url)
        for trecho, conteudo in rotas:
            if trecho in url:
                if isinstance(conteudo, Exception):
                    raise conteudo
                return Resp(conteudo if isinstance(conteudo, bytes) else conteudo.encode("utf-8"))
        raise AssertionError(f"url fora das rotas: {url}")

    c.get = get
    return c


def lidos(c, entidade, ano=None):
    return list(Armazem(c.base).ler(comum.CHAVE, entidade, ano))


def pagina(*linhas):
    return "<table>" + "".join(linhas) + "</table>"


def linha_norma(numero, ano, autoria, unid):
    return (f'<tr valign="top"><td align="center"></td><td><a href="/contlei.nsf/v/{unid}?OpenDocument&amp;Highlight=0,{ano}">{numero}</a></td>'
            f'<td>{ano}</td><td></td><td>Em Vigor</td><td>EMENTA {numero}</td><td>{autoria}</td></tr>')


def test_coletor_junta_etapas_e_contratos():
    c = Coletor(base=None, registro={})
    assert [nome for nome, _ in c.etapas()][:5] == ["deputados", "presença", "normas", "proposições", "pautas e atas"]
    assert c.CHAVE == "estaduais-rj" and c.UF == "RJ" and c.RENOVAR_COMPLETA_DIAS == 7
    assert {d["nome"] for d in c.CONTRATOS} >= {"estadual_rj_presenca", "estadual_rj_normas", "estadual_rj_proposicoes", "estadual_rj_pautas"}


def test_links_presenca_e_periodo():
    html = '<a href="/ordemdia.nsf/x/abc?OpenDocument">10/15/2026</a> <a href="/ordemdia.nsf/presint?OpenForm">x</a>'
    assert legislativo.links_presenca(html) == [{"url": f"{comum.PRESENCA_BASE}/ordemdia.nsf/x/abc?OpenDocument", "data": "2026-10-15"}]
    assert legislativo.periodo_do_mes(9, "2026-10-15") == "2026-09"
    assert legislativo.periodo_do_mes(12, "2027-01-08") == "2026-12"


def test_parse_presenca_do_contrato():
    a = amostra("estadual_rj_presenca")
    doc = legislativo.parse_presenca(a["html"], a["publicado"])
    assert doc["periodo"] == "2026-09" and doc["totalSessoes"] == 14 and doc["faltas"] == {"ALAN LOPES": 1, "JAIR BITTENCOURT": 1}
    assert legislativo.conferir_presenca(a) == ([], [])


def test_presenca_grava_por_ano_e_calcula_presentes(tmp_path):
    a = amostra("estadual_rj_presenca")
    lista = '<a href="/ordemdia.nsf/x/abc?OpenDocument">10/15/2026</a>'
    c = coletor(tmp_path, [("presint", lista), ("abc?OpenDocument", a["html"])], deputados=DEPUTADOS)
    legislativo.presenca(c)
    alan, jair = lidos(c, "presenca", 2026)
    assert (alan["parlamentar"], alan["ano"], alan["mes"], alan["sessoes"], alan["presencas"], alan["ausencias"]) == ("1", 2026, 9, 14, 13, 1)
    assert jair["parlamentar"] == "2" and alan["url"].endswith("abc?OpenDocument") and alan["detalhes"]["ordem"] == 0
    assert alan["id_fonte"] == f"{alan['url']}|1" or alan["id_fonte"].endswith("|1")
    assert lidos(c, "coleta_arquivo")[0]["arquivo"] == "presenca"


def test_datas_e_horas_do_domino():
    assert legislativo.data_us_iso("10/14/2026") == "2026-10-14"
    assert legislativo.data_us_iso("13/14/2026") is None and legislativo.data_us_iso("") is None and legislativo.data_us_iso(None) is None
    assert legislativo.hora_24("03:00:00 PM") == "15:00" and legislativo.hora_24("10:30:00 AM") == "10:30" and legislativo.hora_24("12:00:00 AM") == "00:00"
    assert legislativo.hora_24(None) is None and legislativo.hora_24("sem hora") is None


def test_decodificar_url_busca_e_consulta_nome():
    assert comum.decodificar("Comissão".encode("utf-8")) == "Comissão"
    assert comum.decodificar("Comissão".encode("cp1252")) == "Comissão"
    assert comum.decodificar("Comissão".encode("utf-8").decode("cp1252").encode("utf-8")) == "Comissão"
    assert comum.consulta_nome("Dr. Pedro Ricardo") == '"pedro ricardo"'
    url = comum.url_busca("/contlei.nsf/abc", '2026 AND "Verônica Lima"')
    assert url.endswith("SearchMax=0&SearchOrder=4&Query=2026+AND+%22Veronica+Lima%22") and url.startswith(BASE + "/contlei.nsf/abc?SearchView")


def test_parse_normas_do_contrato():
    a = amostra("estadual_rj_normas")
    leis = legislativo.parse_normas(a["lei"], "lei")
    assert [(n["numero"], n["ano"], n["situacao"]) for n in leis] == [(11347, 2026, "Em Vigor"), (11346, 2026, "Em Vigor"), (11345, 2026, "Em Vigor")]
    assert leis[0]["autoria"] == ["Carlos Minc"] and leis[1]["autoria"] == ["Martha Rocha", "Tia Ju"]
    assert leis[0]["url"].startswith(BASE + "/contlei.nsf/") and "Highlight" not in leis[0]["url"]
    decretos = legislativo.parse_normas(a["dec"], "dec")
    assert decretos[0]["numero"] == 3 and decretos[0]["situacao"] is None
    assert legislativo.data_da_norma(a["documento"]) == "2026-10-14" and legislativo.data_da_norma("<p>sem data</p>") is None
    assert legislativo.conferir_normas(a) == ([], [])
    assert legislativo.nomes_de_deputados(["Tia Ju", "COMISSÃO DE ORÇAMENTO", "Mesa Diretora", "PODER EXECUTIVO"]) == ["Tia Ju"]


def test_id_norma_e_estavel():
    assert legislativo.id_norma("lei", 11347, 2026) == legislativo.id_norma("lei", 11347, 2026)
    assert legislativo.id_norma("lei", 11347, 2026) != legislativo.id_norma("lc", 11347, 2026) and legislativo.id_norma("lei", 1, 2026).startswith("nor_")


def test_normas_le_so_anos_abertos_e_a_data_uma_vez(tmp_path):
    rotas = [(comum.NORMAS["lei"]["visao"] + "?SearchView", pagina(linha_norma(5, 2026, "Alan Lopes,Tia Ju", "b" * 32), linha_norma(4, 2025, "Mesa Diretora", "a" * 32))),
             ("/contlei.nsf/a99e", pagina()), ("/contlei.nsf/1103", pagina()), ("/contlei.nsf/8037", pagina()),
             ("/contlei.nsf/v/", "<b>Data da Lei</b> 10/14/2026")]
    c = coletor(tmp_path, rotas)
    c.gravar([comum.coleta_arquivo(comum.F_CONTLEI, "normas", 2023, "2026-01-01")])
    legislativo.normas(c)
    assert not any("Query=2023" in u for u in c.pedidos)
    n = next(r for r in lidos(c, "norma", 2026) if r["id_fonte"] == legislativo.id_norma("lei", 5, 2026))
    assert n["detalhes"]["idsDeputados"] == ["1", "2"] and n["data"] == "2026-10-14" and n["tipo"] == "Lei ordinária" and n["url"].endswith("?OpenDocument")
    assert [r["id_fonte"] for r in lidos(c, "norma", 2026)] == [n["id_fonte"]]
    outra = lidos(c, "norma", 2025)[0]
    assert outra["detalhes"]["idsDeputados"] == [] and outra["detalhes"]["autoria"] == ["Mesa Diretora"]
    c2 = coletor(tmp_path, rotas)
    legislativo.normas(c2)
    assert not any("OpenDocument" in u for u in c2.pedidos) and not any("Query=2024" in u for u in c2.pedidos)


def test_normas_do_ano_divide_a_busca_no_teto(tmp_path):
    c = coletor(tmp_path, [("Query=2026+AND+%22alan+lopes%22", pagina(linha_norma(7, 2026, "Alan Lopes", "c" * 32))),
                           ("Query=2026", pagina(linha_norma(8, 2026, "Tia Ju", "d" * 32), linha_norma(9, 2026, "Tia Ju", "e" * 32)))])
    c.LIMITE_BUSCA = 2
    normas = legislativo.normas_do_ano(c, "res", 2026, [DEPUTADOS_NOMES[0]])
    assert [n["numero"] for n in normas] == [9, 8, 7] and len(c.pedidos) == 2


def test_prazo_esgotado_na_data_da_norma_guarda_o_que_leu(tmp_path):
    rotas = [(comum.NORMAS["lei"]["visao"] + "?SearchView", pagina(linha_norma(5, 2026, "Alan Lopes", "b" * 32))),
             ("/contlei.nsf/a99e", pagina()), ("/contlei.nsf/1103", pagina()), ("/contlei.nsf/8037", pagina()), ("/contlei.nsf/v/", PrazoEsgotado("fim"))]
    c = coletor(tmp_path, rotas)
    with pytest.raises(PrazoEsgotado):
        legislativo.normas(c)
    assert [r["numero"] for r in lidos(c, "norma", 2026)] == ["5"]
    assert any(r["arquivo"] == "normas" and r["ano"] == 2026 for r in lidos(c, "coleta_arquivo", 2026))


def test_pegar_repete_depois_de_conexao_derrubada(tmp_path):
    c = coletor(tmp_path)
    chamadas = []

    def get(url, **kw):
        chamadas.append(url)
        if len(chamadas) < 3:
            raise requests.ConnectionError("Remote end closed connection")
        return Resp(b"ok")

    c.get = get
    assert comum.pegar(c, "http://x") == "ok" and len(chamadas) == 3

    def sempre(url, **kw):
        raise requests.ConnectionError("fim")

    c.get = sempre
    with pytest.raises(requests.ConnectionError):
        comum.pegar(c, "http://x")


def test_parse_proposicoes_e_juntar_do_contrato():
    a = amostra("estadual_rj_proposicoes")
    linhas = legislativo.parse_proposicoes(a["busca"])
    assert linhas[0]["cadastro"] == "20260600691" and linhas[0]["data"] == "2026-08-26" and linhas[0]["autor"] == "Carlos Minc"
    assert "=>" not in linhas[0]["ementa"] and "Highlight" not in linhas[0]["url"]
    assert [x["cadastro"] for x in legislativo.parse_proposicoes(a["lista"])][:2] == ["20260308467", "20260308466"]
    assert legislativo.conferir_proposicoes(a) == ([], [])
    registros = {}
    legislativo.juntar_proposicoes(registros, linhas)
    legislativo.juntar_proposicoes(registros, [{"cadastro": "20260700001", "url": "u", "ementa": "x", "data": None, "autor": "Alan Lopes"}])
    assert "20260700001" not in registros
    r = registros["20240600292"]
    assert r["autores"][:2] == ["Jair Bittencourt", "Carlos Minc"]
    item = legislativo.item_proposicao(r, {"Jair Bittencourt": "2", "Carlos Minc": "9"})
    assert item["tipo"] == "INDLEG" and item["numero"] == 292 and item["ano"] == 2024 and item["idsDeputados"] == ["2", "9"] and item["dataApresentacao"] == "2024-05-23"


PROPOSICAO_DEPUTADOS = [{"id": "9", "nome": "Carlos Minc", "nomeCivil": "Carlos Minc"}, {"id": "2", "nome": "Jair Bittencourt", "nomeCivil": "Jair Bittencourt"}]


def rotas_proposicoes():
    a = amostra("estadual_rj_proposicoes")
    return [("Internet/", a["lista"]), (comum.PROPOSICOES_VISAO, a["busca"])]


def buscas(c, inicio=0):
    return len([u for u in c.pedidos[inicio:] if "SearchView" in u])


def test_proposicoes_so_le_quando_ha_novidade_e_a_completa_velha_le_tudo(tmp_path):
    c = coletor(tmp_path, rotas_proposicoes(), deputados=PROPOSICAO_DEPUTADOS)
    legislativo.proposicoes(c)
    assert buscas(c) == 2 and len([u for u in c.pedidos if "Internet/" in u]) == len(comum.PROPOSICOES_LISTAS)
    p = next(r for r in lidos(c, "proposicao", 2024) if r["id_fonte"] == "20240600292")
    assert p["detalhes"]["idsDeputados"] == ["2", "9"] and p["numero"] == "292"
    estado = lidos(c, "estado_proposicoes")[0]
    assert estado["completa_em"] == "2026-11-02" and "20260308467" in estado["topo"] and {v["id_fonte"] for v in lidos(c, "vista_deputado")} == {"9", "2"}
    c2 = coletor(tmp_path, rotas_proposicoes(), deputados=PROPOSICAO_DEPUTADOS, hoje=date(2026, 11, 3))
    legislativo.proposicoes(c2)
    assert buscas(c2) == 0
    c3 = coletor(tmp_path, rotas_proposicoes(), deputados=PROPOSICAO_DEPUTADOS, hoje=date(2026, 11, 10))
    legislativo.proposicoes(c3)
    assert buscas(c3) == 2 and c3.completa is False


def test_proposicoes_le_quando_o_topo_traz_cadastro_novo(tmp_path):
    c = coletor(tmp_path, rotas_proposicoes(), deputados=PROPOSICAO_DEPUTADOS[:1])
    legislativo.proposicoes(c)
    Armazem(c.base).gravar(comum.CHAVE, [legislativo.EstadoProposicoes(fonte_id=comum.F_SCPRO, id_fonte="estado", completa_em="2026-11-02", topo=["20260308466"])])
    c2 = coletor(tmp_path, rotas_proposicoes(), deputados=PROPOSICAO_DEPUTADOS[:1], hoje=date(2026, 11, 3))
    legislativo.proposicoes(c2)
    assert buscas(c2) == 1


def test_parse_pautas_do_contrato():
    a = amostra("estadual_rj_pautas")
    pauta = legislativo.parse_pautas(a["ordem-do-dia"], "ordem-do-dia")
    assert (pauta[0]["data"], pauta[0]["titulo"], pauta[0]["hora"]) == ("2026-11-05", "Sessão Plenária 10:30", "10:30")
    assert pauta[0]["arquivos"] == [{"nome": "Pauta da sessão", "url": pauta[0]["fonte"]}] and len(pauta[0]["id"]) == 32
    comissao = legislativo.parse_pautas(a["ata-comissao"], "ata-comissao")
    assert comissao[0]["comissao"].startswith("Comissão de Agricultura") and comissao[0]["titulo"] == "1ª Reunião EXTRAORDINÁRIA"
    assert legislativo.parse_pautas(a["ata-comissao-temporaria"], "ata-comissao-temporaria")[0]["titulo"] == "ATA DA 4ª AUDIÊNCIA PÚBLICA"
    assert legislativo.conferir_pautas(a) == ([], [])
    assert legislativo.conferir_ordem_do_dia(amostra("estadual_rj_ordem_do_dia")) == ([], [])


def test_pautas_grava_por_ano_e_pula_ano_encerrado(tmp_path):
    a = amostra("estadual_rj_pautas")
    c = coletor(tmp_path, [(comum.PAUTAS[t]["visao"], a[t]) for t in comum.PAUTAS])
    c.gravar([comum.coleta_arquivo(comum.F_PAUTA["ordem-do-dia"], "pautas", 2023, "2026-01-01")])
    legislativo.pautas(c)
    assert not any("Query=2023" in u for u in c.pedidos)
    sessoes = lidos(c, "sessao", 2026)
    chaves = [r["id_fonte"] for r in sessoes if r["id_fonte"].startswith("ordem-do-dia|")]
    assert len(chaves) == 3 and next(r for r in sessoes if r["id_fonte"] == chaves[0])["detalhes"]["arquivos"][0]["nome"] == "Pauta da sessão"
    assert {r["detalhes"]["tipo"] for r in sessoes} >= {"ata-comissao", "ata-comissao-temporaria"} and {r["tipo"] for r in sessoes} == {"pauta", "ata"}
    assert any(r["arquivo"] == "pautas" and r["ano"] == 2024 for r in lidos(c, "coleta_arquivo", 2024))
    antes = len(c.pedidos)
    c2 = coletor(tmp_path, [(comum.PAUTAS[t]["visao"], a[t]) for t in comum.PAUTAS])
    legislativo.pautas(c2)
    assert not any("Query=2024" in u for u in c2.pedidos) and antes > 0


def test_deputados_grava_eleitos_e_sem_eleitos_avisa_e_pula_as_demais(tmp_path):
    c = coletor(tmp_path, deputados=[{"id": "7", "nome": "Ana", "nomeCivil": "Ana Souza", "foto": None, "email": None, "titular": True, "partido": "PSD", "fonte": "http://f"}])
    legislativo.deputados(c)
    r = lidos(c, "parlamentar")[0]
    assert (r["id_fonte"], r["nome_civil"], r["uf"], r["fonte_id"], r["legislatura"]) == ("7", "Ana Souza", "RJ", comum.F_DEPUTADOS, comum.LEGISLATURA)
    vazio = coletor(tmp_path / "v", deputados=[])
    for nome, etapa in legislativo.etapas(vazio):
        etapa()
    assert len(vazio.avisos) == 1 and "sem eleitos" in vazio.avisos[0] and vazio.pedidos == []
