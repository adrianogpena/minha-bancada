import json
from datetime import date

import pytest

from coleta import contratos
from coleta.estaduais.pa import Coletor, comum, gastos, legislativo
from nucleo.armazem import Armazem

HOJE = date(2026, 12, 7)
AMOSTRAS = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"


def amostra(nome):
    return json.loads((AMOSTRAS / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def cartao(idd, nome, partido, presente, licenciado, ausente):
    return (f"card-frequencia-deputados\"><div><img src=\"/x/{nome}.png\" /><h3><b>{nome} ({partido})</b></h3>"
            f"<a href='/Institucional/Deputado/{idd}'>ficha</a><p><b>Presente: </b>{presente}</p><p><b>Licenciado: </b>{licenciado}</p>"
            f"<p><b>Ausente: </b>{ausente}</p></div>")


def pagina_frequencia(total=4, *cartoes):
    return f"<h3>Total de sessões: {total}</h3>" + "".join(cartoes)


CARTOES = (cartao(1024, "Adriano Coelho", "MDB", 3, 1, 0), cartao(1011, "Ana Cunha", "MDB", 2, 0, 2))
FICHA = "<span>Nome completo: <b>Marco Adriano</b></span><a href='mailto:A@B.C'>x</a>"


class Resp:
    def __init__(self, text="", dados=None):
        self.text, self._dados = text, dados

    def json(self):
        return self._dados


class Rede:
    def __init__(self):
        self.paginas = {comum.FREQUENCIA_URL: pagina_frequencia(4, *CARTOES), comum.FICHA_URL.format(1024): FICHA, comum.FICHA_URL.format(1011): FICHA,
                        comum.VOTACOES_PAGINA: "", comum.PAUTAS["ordem-do-dia"][0]: "", comum.PAUTAS["atas"][0]: ""}
        self.posts = {}
        self.normas = {}
        self.pedidos = []

    def get(self, url, **kw):
        self.pedidos.append(("get", url))
        return Resp(self.paginas[url])

    def post(self, url, data=None, **kw):
        self.pedidos.append(("post", url, (data or {}).get("ano"), (data or {}).get("mes")))
        return Resp(self.posts[url](data))

    def json(self, url, params=None, **kw):
        self.pedidos.append(("json", params["ano"], params["tipo"], params["numero"]))
        return {"status": True, "resultados": self.normas.get((params["ano"], params["tipo"]), lambda n: [])(params["numero"])}


def coletor(tmp_path, rede=None, hoje=HOJE, **kw):
    c = Coletor(base=tmp_path / "base", hoje=hoje, registro={}, **kw)
    rede = rede or Rede()
    c.get, c.post, c.json, c.rede = rede.get, rede.post, rede.json, rede
    return c


@pytest.fixture(autouse=True)
def recorte(monkeypatch):
    monkeypatch.setattr(comum, "PRIMEIRO_ANO", 2026)
    monkeypatch.setattr(comum, "PRIMEIRO_MES", (2026, 9))
    monkeypatch.setattr(comum, "PRIMEIRO_ANO_LEGISLATIVO", 2026)


def lidos(c, entidade, ano=None):
    return list(Armazem(c.base).ler(comum.CHAVE, entidade, ano))


def lista_html(*pares):
    return "".join(f"<a class='pauta-item-title' href='/Legislativo/DetalhesVotacaoNominal?IdProposicao={p}&IdVotacao={v}'>27/10/2026 - PROJETO DE LEI N º 5/2026 - 1º TURNO</a>"
                   f"<a class='download-button' href='/Legislativo/DetalhesVotacaoNominal?IdProposicao={p}&IdVotacao={v}&type=DOC'>x</a>" for p, v in pares)


def html_ata(*itens):
    return "".join(f"<a class='pauta-item-title' target='_blank' href='https://downloads.alepa.pa.gov.br/Ata/{i}.PDF'>{d} - ATA DA {i} SESSÃO</a>"
                   f"<a class='download-button' href='https://downloads.alepa.pa.gov.br/Ata/{i}.PDF'>x</a>" for i, d in itens)


# ---------------------------------------------------------------- leitores

def test_parse_cartoes_do_contrato():
    pagina = legislativo.parse_cartoes(amostra("estadual_pa_frequencia")["trecho"])
    assert pagina["totalSessoes"] == 4
    assert pagina["deputados"][0] == {
        "id": "1024", "nome": "Adriano Coelho", "partido": "MDB",
        "foto": "https://alepa.quartertec.com.br/Content/Portal/PerfilAgentePolitico/DEPUTADO_Adriano%20Coelho.png",
        "ficha": "https://alepa.pa.gov.br/Institucional/Deputado/1024", "presente": 3, "licenciado": 1, "ausente": 0}
    assert legislativo.conferir_frequencia(amostra("estadual_pa_frequencia")) == ([], [])


def test_parse_cartoes_deputado_sem_ficha():
    html = ("card-frequencia-deputados\"><div><img src=\"x.png\" /><h3><b>Fulano (PL)</b></h3>"
            "<p><b>Presente: </b>1</p><p><b>Licenciado: </b>0</p><p><b>Ausente: </b>2</p></div>")
    d = legislativo.parse_cartoes(html)["deputados"][0]
    assert d["id"] is None and d["ficha"] is None and d["ausente"] == 2
    assert legislativo.id_deputado(d) == "sem-fulano"


def test_parse_ficha_do_contrato():
    a = amostra("estadual_pa_ficha")
    assert legislativo.parse_ficha(a["trecho"] + a["email"]) == {"nomeCivil": "Marco Adriano Alburquerque Coelho",
                                                                 "email": "dep.adrianocoelho@alepa.pa.gov.br"}
    assert legislativo.conferir_ficha(a) == ([], [])


def test_parse_votacao_do_contrato():
    a = amostra("estadual_pa_votacao_nominal")
    assert legislativo.parse_lista_votacoes(a["lista"]) == [{"idProposicao": "16339", "idVotacao": "8869", "data": "2026-10-27",
                                                             "titulo": "PROJETO DE LEI COMPLEMENTAR N º 10/2026 - 1º TURNO"}]
    lido = legislativo.parse_votacao(a["detalhe"])
    assert lido["resultado"] == "APROVADA" and lido["turno"] == "1º TURNO" and lido["data"] == "2026-10-27" and lido["sessaoNumero"] == "29"
    assert lido["votos"]["SIM"][0] == ["ANDRÉIA XARÃO", "MDB"] and lido["votos"]["NAO VOTARAM"][0] == ["ADRIANO COELHO", "MDB"]
    assert lido["quantidades"] == {"SIM": 25, "NAO": 0, "ABSTENCAO": 0, "NAO VOTARAM": 16}
    assert legislativo.conferir_votacao(a) == ([], [])


def test_parse_pautas_e_atas_do_contrato():
    registro = amostra("estadual_pa_pautas_atas")
    pauta = legislativo.parse_pautas("ordem-do-dia", registro["ordem-do-dia"])[0]
    assert pauta["tipo"] == "ordem-do-dia" and pauta["data"] and pauta["id"].isdigit()
    assert pauta["arquivos"][0]["url"] == f"https://alepa.pa.gov.br/Legislativo/DetalhesPauta?Id={pauta['id']}"
    ata = legislativo.parse_pautas("atas", registro["atas"])[0]
    assert ata["arquivos"][0]["url"] == f"https://downloads.alepa.pa.gov.br/Ata/{ata['id']}.PDF"
    assert legislativo.conferir_pautas(registro) == ([], [])


def test_normas_do_contrato_e_contratos_do_coletor():
    assert legislativo.conferir_normas(amostra("estadual_pa_normas")) == ([], [])
    assert legislativo.parse_norma({"id": 1, "numero": " "}) is None
    assert {d["nome"] for d in Coletor.CONTRATOS} >= {"estadual_pa_frequencia", "estadual_pa_ficha", "estadual_pa_votacao_nominal", "estadual_pa_normas",
                                                      "estadual_pa_pautas_atas"}


def test_materia_votada_e_id_estavel_da_votacao():
    assert legislativo.materia_votada("PROJETO DE LEI COMPLEMENTAR N º 10/2026", "1º TURNO") == {
        "tipo": "PLC", "tipoDescricao": "Projeto de lei complementar (1º turno)", "numero": 10, "ano": 2026, "ementa": None}
    a = amostra("estadual_pa_votacao_nominal")
    item = legislativo.parse_lista_votacoes(a["lista"])[0]
    lido = legislativo.parse_votacao(a["detalhe"])
    ligacao = {"ADRIANO COELHO": "1024", "ANA CUNHA": "1011", "ANDRÉIA XARÃO": "sem-nome"}
    vid, v, m, nomes = legislativo.votacao_gravada(lido, item, ligacao)
    assert vid == legislativo.votacao_gravada(lido, item, ligacao)[0] and vid.startswith("vot_") and v["idMateria"] == vid
    assert v["votos"] == [["1011", "não votou"], ["1024", "não votou"], ["sem-nome", "sim"]] and nomes[0] == ("ANA CUNHA", "MDB")
    assert (v["sim"], v["nao"], v["aprovada"], v["idProposicao"], v["idVotacao"]) == (25, 0, True, "16339", "8869")
    assert v["fonte"] == comum.VOTACAO_URL.format("16339", "8869") and m["tipo"] == "PLC"


# ---------------------------------------------------------------- deputados

def test_deputados_grava_e_reaproveita_a_ficha(tmp_path):
    c = coletor(tmp_path)
    legislativo.deputados(c)
    adriano, ana = sorted(lidos(c, "parlamentar"), key=lambda r: r["detalhes"]["ordem"])
    assert (adriano["id_fonte"], adriano["fonte_id"], adriano["url"]) == ("1024", comum.F_ALEPA, comum.FICHA_URL.format(1024))
    assert adriano["nome"] == "Adriano Coelho" and adriano["nome_civil"] == "Marco Adriano" and adriano["email"] == "a@b.c" and adriano["partido"] == "MDB"
    assert adriano["foto"] == "/x/Adriano%20Coelho.png" and adriano["detalhes"] == {"titular": True, "ordem": 0} and ana["detalhes"]["ordem"] == 1
    c2 = coletor(tmp_path)
    legislativo.deputados(c2)
    assert [p for p in c2.rede.pedidos if "Deputado" in p[1]] == []
    assert comum.deputados(c2)[0]["nomeCivil"] == "Marco Adriano"


def test_deputados_lista_vazia_avisa_e_mantem_a_anterior(tmp_path):
    c = coletor(tmp_path)
    legislativo.deputados(c)
    c2 = coletor(tmp_path)
    c2.rede.paginas[comum.FREQUENCIA_URL] = "<html></html>"
    legislativo.deputados(c2)
    assert any("nenhum deputado" in a for a in c2.avisos) and len(lidos(c2, "parlamentar")) == 2


def test_deputados_ficha_fora_do_ar_entra_sem_nome_civil(tmp_path):
    c = coletor(tmp_path)

    def get(url, **kw):
        if "Deputado" in url:
            raise OSError("fora")
        return Resp(c.rede.paginas[url])

    c.get = get
    legislativo.deputados(c)
    assert [r.get("nome_civil") for r in lidos(c, "parlamentar")] == [None, None]


# ---------------------------------------------------------------- presença

def test_presenca_incremental_e_mes_sem_sessoes(tmp_path):
    c = coletor(tmp_path)
    legislativo.deputados(c)
    paginas = {"9": pagina_frequencia(4, *CARTOES), "10": pagina_frequencia(5, *CARTOES), "11": pagina_frequencia(0), "12": pagina_frequencia(2, CARTOES[0])}
    c.rede.posts[comum.FREQUENCIA_URL] = lambda data: paginas[data["mes"]]
    legislativo.presencas(c)
    registros = lidos(c, "presenca", 2026)
    assert len(registros) == 5 and {r["mes"] for r in registros} == {9, 10, 12}
    r = next(r for r in registros if r["id_fonte"] == "1024|2026-09")
    assert (r["parlamentar"], r["sessoes"], r["presencas"], r["ausencias"], r["detalhes"]) == ("1024", 4, 3, 0, {"licenca": 1})
    assert [p[3] for p in c.rede.pedidos if p[0] == "post"] == ["9", "10", "11", "12"]

    c2 = coletor(tmp_path)
    c2.completa = False
    paginas["12"] = pagina_frequencia(3, *CARTOES)
    paginas["9"] = pagina_frequencia(9, *CARTOES)
    c2.rede.posts[comum.FREQUENCIA_URL] = lambda data: paginas[data["mes"]]
    legislativo.presencas(c2)
    assert sorted(p[3] for p in c2.rede.pedidos if p[0] == "post") == ["11", "12"]
    assert len(lidos(c2, "presenca", 2026)) == 6 and next(r for r in lidos(c2, "presenca", 2026) if r["id_fonte"] == "1011|2026-12")["sessoes"] == 3
    assert next(r for r in lidos(c2, "presenca", 2026) if r["id_fonte"] == "1024|2026-09")["sessoes"] == 4

    c3 = coletor(tmp_path)
    c3.completa = True
    c3.rede.posts[comum.FREQUENCIA_URL] = lambda data: paginas[data["mes"]]
    legislativo.presencas(c3)
    assert [p[3] for p in c3.rede.pedidos if p[0] == "post"] == ["9", "10", "11", "12"]
    assert next(r for r in lidos(c3, "presenca", 2026) if r["id_fonte"] == "1024|2026-09")["sessoes"] == 9


# ---------------------------------------------------------------- votações

def montar_votacoes(tmp_path, completa=False, hoje=HOJE):
    detalhe = amostra("estadual_pa_votacao_nominal")["detalhe"]
    c = coletor(tmp_path, hoje=hoje)
    legislativo.deputados(c)
    c.completa = completa
    listas = {"9": lista_html(("1", "10")), "10": lista_html(("1", "10"), ("2", "20")), "11": "", "12": ""}
    c.rede.posts[comum.VOTACOES_LISTA_URL] = lambda data: listas[data["mes"]]
    for p, v in (("1", "10"), ("2", "20"), ("3", "30")):
        c.rede.paginas[comum.VOTACAO_URL.format(p, v)] = detalhe
    return c, listas


def test_votacoes_incremental(tmp_path):
    c, listas = montar_votacoes(tmp_path)
    legislativo.votacoes(c)
    pedidos = c.rede.pedidos
    assert [p[3] for p in pedidos if p[0] == "post"] == ["9", "10", "11", "12"]
    assert [p[1][-12:] for p in pedidos if p[0] == "get" and "Detalhes" in p[1]] == ["IdVotacao=10", "IdVotacao=10", "IdVotacao=20"]
    assert len(lidos(c, "votacao", 2026)) == 2 and {r["id_fonte"] for r in lidos(c, "proposicao")} == {r["id_fonte"] for r in lidos(c, "votacao", 2026)}
    meses = {r["id_fonte"]: r for r in lidos(c, "mes_votacoes")}
    assert set(meses) == {"2026-09", "2026-10", "2026-11", "2026-12"} and meses["2026-10"]["lidas"] == ["1|10", "2|20"] and meses["2026-10"]["lido_em"] == "2026-12-07"
    votos = lidos(c, "voto", 2026)
    assert {v["parlamentar"] for v in votos} == {"1011", "1024", "sem-nome"}
    assert all(v["url"].startswith(comum.ALEPA) for v in votos) and any(v["nome"] == "ANA CUNHA" and v["partido"] == "MDB" for v in votos)
    ids = [r["id_fonte"] for r in lidos(c, "voto", 2026)]
    assert len(ids) == len(set(ids)) and any(i.endswith("|sem-nome|2") for i in ids)


def test_votacoes_so_relista_os_meses_recentes_e_os_que_faltam(tmp_path):
    c, listas = montar_votacoes(tmp_path)
    legislativo.votacoes(c)
    c2, listas2 = montar_votacoes(tmp_path)
    listas2["12"] = lista_html(("3", "30"))
    c2.rede.pedidos.clear()
    legislativo.votacoes(c2)
    assert [p[3] for p in c2.rede.pedidos if p[0] == "post"] == ["11", "12"]
    assert [p[1][-12:] for p in c2.rede.pedidos if p[0] == "get" and "Detalhes" in p[1]] == ["IdVotacao=30"]
    assert len(lidos(c2, "votacao", 2026)) == 3

    c3, _ = montar_votacoes(tmp_path, completa=True)
    legislativo.votacoes(c3)
    assert [p[3] for p in c3.rede.pedidos if p[0] == "post"] == ["9", "10", "11", "12"]
    assert [p for p in c3.rede.pedidos if p[0] == "get" and "Detalhes" in p[1]] == []


def test_votacoes_sem_deputados_avisa(tmp_path):
    c = coletor(tmp_path)
    legislativo.votacoes(c)
    assert any("sem deputados" in a for a in c.avisos)


# ---------------------------------------------------------------- pautas e atas

def test_pautas_e_atas_incremental_e_completa(tmp_path):
    meses = {"8": html_ata((1, "04/08/2026")), "9": html_ata((2, "01/09/2026")), "10": html_ata((3, "06/10/2026"))}
    c = coletor(tmp_path, hoje=date(2026, 10, 31))
    c.rede.posts[comum.PAUTAS["atas"][1]] = lambda data: meses.get(data["mes"], "")
    c.rede.posts[comum.PAUTAS["ordem-do-dia"][1]] = lambda data: ""
    legislativo.pautas_e_atas(c)
    assert len([p for p in c.rede.pedidos if p[0] == "post"]) == 20
    sessoes = lidos(c, "sessao", 2026)
    assert {r["id_fonte"] for r in sessoes} == {"atas|1", "atas|2", "atas|3"}
    ata = next(r for r in sessoes if r["id_fonte"] == "atas|3")
    assert (ata["tipo"], ata["data"], ata["url"], ata["detalhes"]["id"]) == ("ata", "2026-10-06", "https://downloads.alepa.pa.gov.br/Ata/3.PDF", "3")
    assert "atas|2026-10" in {r["id_fonte"] for r in lidos(c, "mes_pautas", 2026)}

    meses["10"] = html_ata((3, "06/10/2026"), (4, "27/10/2026"))
    c2 = coletor(tmp_path, hoje=date(2026, 11, 1))
    c2.completa = False
    c2.rede.posts = c.rede.posts
    legislativo.pautas_e_atas(c2)
    assert {p[3] for p in c2.rede.pedidos if p[0] == "post"} == {"10", "11"}
    assert {r["id_fonte"] for r in lidos(c2, "sessao", 2026)} == {"atas|1", "atas|2", "atas|3", "atas|4"}

    c3 = coletor(tmp_path, hoje=date(2026, 11, 1))
    c3.completa = True
    c3.rede.posts = c.rede.posts
    legislativo.pautas_e_atas(c3)
    assert len([p for p in c3.rede.pedidos if p[0] == "post"]) == 22


def test_pautas_ano_encerrado_nao_e_lido_de_novo(tmp_path, monkeypatch):
    monkeypatch.setattr(comum, "PRIMEIRO_ANO_LEGISLATIVO", 2024)
    c = coletor(tmp_path, hoje=date(2024, 3, 1))
    c.rede.posts[comum.PAUTAS["atas"][1]] = lambda data: html_ata((1, "04/01/2024"))
    c.rede.posts[comum.PAUTAS["ordem-do-dia"][1]] = lambda data: ""
    legislativo.pautas_e_atas(c)
    c2 = coletor(tmp_path, hoje=date(2026, 3, 1))
    c2.rede.posts = c.rede.posts
    legislativo.pautas_e_atas(c2)
    assert {p[2] for p in c2.rede.pedidos if p[0] == "post"} == {"2025", "2026"}


# ---------------------------------------------------------------- normas

def resposta_normas(todas, tipo="Lei Ordinária"):
    def f(numero):
        achados = [n for n in todas if numero in n]
        return [{"id": int(n), "numero": n, "ano": "2026", "tipo": tipo, "ementa": f"Lei {n}", "link_pdf": f"https://x/{n}.pdf"} for n in achados[:comum.NORMAS_LIMITE]]

    return f


def test_normas_parte_resposta_cheia(tmp_path):
    todas = [str(n) for n in range(100, 175)]
    c = coletor(tmp_path)
    c.rede.normas[(2026, 3)] = resposta_normas(todas)
    achadas = legislativo.normas_do_tipo(c, 2026, 3)
    assert sorted(achadas) == sorted(todas) and c.rede.pedidos[0] == ("json", 2026, 3, "") and len(c.rede.pedidos) > 1
    assert achadas["100"] == {"tipo": "Lei Ordinária", "numero": "100", "ano": 2026, "ementa": "Lei 100", "link": "https://x/100.pdf", "fonte": comum.NORMAS_PAGINA}


def test_normas_etapa_regras_de_releitura(tmp_path):
    c = coletor(tmp_path)
    c.rede.normas[(2026, 4)] = resposta_normas(["10", "11"])
    legislativo.normas(c)
    registros = lidos(c, "norma", 2026)
    assert [r["id_fonte"] for r in registros] == ["10", "11"] and registros[0]["url"] == "https://x/10.pdf" and registros[0]["ano"] == 2026
    assert registros[0]["detalhes"] == {"ano": 2026, "link": "https://x/10.pdf", "fonte": comum.NORMAS_PAGINA}
    assert len([p for p in c.rede.pedidos if p[0] == "json"]) == len(comum.NORMAS_TIPOS)

    recente = coletor(tmp_path, hoje=date(2026, 12, 10))
    recente.completa = False
    legislativo.normas(recente)
    assert recente.rede.pedidos == []

    velha = coletor(tmp_path, hoje=date(2026, 12, 20))
    velha.completa = False
    velha.rede.normas[(2026, 4)] = resposta_normas(["10", "11", "12"])
    legislativo.normas(velha)
    assert len(lidos(velha, "norma", 2026)) == 3

    completa = coletor(tmp_path, hoje=date(2026, 12, 21))
    completa.completa = True
    completa.rede.normas[(2026, 4)] = resposta_normas(["10", "11"])
    legislativo.normas(completa)
    assert not completa.avisos and len([p for p in completa.rede.pedidos if p[0] == "json"]) == len(comum.NORMAS_TIPOS)

    vazia = coletor(tmp_path, hoje=date(2026, 12, 30))
    vazia.completa = True
    legislativo.normas(vazia)
    assert any("lista vazia" in a for a in vazia.avisos)


def test_normas_ano_encerrado_nao_e_lido_de_novo(tmp_path, monkeypatch):
    monkeypatch.setattr(comum, "PRIMEIRO_ANO_LEGISLATIVO", 2024)
    c = coletor(tmp_path, hoje=date(2024, 5, 1))
    c.rede.normas[(2024, 4)] = lambda n: [{"id": 1, "numero": "1", "ano": "2024", "tipo": "Lei", "ementa": "e", "link_pdf": "https://x/1.pdf"}] if not n else []
    legislativo.normas(c)
    c2 = coletor(tmp_path, hoje=date(2026, 12, 1))
    legislativo.normas(c2)
    assert {p[1] for p in c2.rede.pedidos} == {2025, 2026}


# ---------------------------------------------------------------- execução

def test_prazo_esgotado_guarda_o_estado_e_termina(tmp_path):
    c = Coletor(base=tmp_path / "base", hoje=HOJE, registro={}, prazo_min=0)
    assert c.rodar() == 0
    assert any("prazo esgotado" in a for a in c.avisos) and c.armazem.estado(comum.CHAVE)["etapas_falhas"] == ["deputados"]
    assert "completaEm" not in c.armazem.estado(comum.CHAVE)


def test_rodar_marca_completa_so_sem_avisos(tmp_path, monkeypatch):
    monkeypatch.setattr(gastos, "etapas", lambda coletor: [])
    c = coletor(tmp_path)
    c.rede.posts = {comum.FREQUENCIA_URL: lambda d: pagina_frequencia(4, *CARTOES), comum.VOTACOES_LISTA_URL: lambda d: "",
                    comum.PAUTAS["atas"][1]: lambda d: "", comum.PAUTAS["ordem-do-dia"][1]: lambda d: ""}
    assert c.rodar() == 0
    assert not c.avisos and c.armazem.estado(comum.CHAVE)["completaEm"] == "2026-12-07" and c.completa is False

    ruim = coletor(tmp_path / "outro")
    assert ruim.rodar() == 0
    assert ruim.avisos and "completaEm" not in ruim.armazem.estado(comum.CHAVE) and ruim.completa is True
