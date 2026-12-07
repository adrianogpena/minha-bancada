import json
from datetime import date

import pytest
import requests

from coleta.base import RAIZ
from coleta.executivo import tribunais as t
from coleta.executivo.tribunais import legado
from nucleo.armazem import Armazem
from nucleo.esquemas import MinistroTribunal
from nucleo.ids import gerar_id

FIXTURES = RAIZ / "tests" / "fixtures" / "tribunais"

TABELA_STF = """<table class="wikitable"><tbody>
<tr><th>Ordem</th><th>Ministro</th><th>Nascimento</th><th>Indicação presidencial</th><th>Data da posse</th></tr>
<tr><td>1</td><td><a href="/wiki/Gilmar_Mendes" title="Gilmar Mendes">Gilmar Ferreira Mendes</a><sup>[1]</sup></td><td>30 de dezembro de 1955</td>
<td>Fernando Henrique Cardoso</td><td><span style="display:none">20020620</span>20 de junho de 2002 (24 anos)</td></tr>
<tr><td>2</td><td><a href="/wiki/C%C3%A1rmen_L%C3%BAcia">Cármen Lúcia Antunes Rocha</a></td><td>19 de abril de 1954</td>
<td>Luiz Inácio Lula da Silva</td><td>21 de junho de 2006</td></tr></tbody></table>"""

TABELA_TSE = """<table class="wikitable"><tbody>
<tr><th>Nome</th><th>Origem</th><th>Início</th></tr>
<tr><th colspan="3">Ministros titulares</th></tr>
<tr><td><a href="/wiki/Nunes_Marques">Kassio Nunes Marques</a> (Presidente)</td><td>STF</td><td>25 de maio de 2023</td></tr>
<tr><th colspan="3">Ministros substitutos</th></tr>
<tr><td>Nauê Bernardo Pinheiro de Azevedo</td><td>Jurista</td><td>março de 2026</td></tr></tbody></table>"""

NOMES_TSE = ["Ana Souza Lima", "Bruno Costa Reis", "Carla Dias Melo", "Diego Alves Neto", "Elisa Rocha Prado"]


def pagina_wiki(nomes):
    cab = "<tr><th>Nome</th><th>Posse</th><th>Nomeação</th></tr>"
    linhas = "".join(f'<tr><td><a href="/wiki/{n.replace(" ", "_")}" title="x">{n}</a></td><td>3 de agosto de 2023</td><td>Lula</td></tr>' for n in nomes)
    return {"parse": {"text": f'<table class="wikitable">{cab}{linhas}</table>'}}


def coletor(tmp_path, **kw):
    return t.Coletor(base=tmp_path / "base", hoje=date(2026, 11, 3), registro={}, **kw)


def com_rede(c, rotas):
    chamadas = []

    def json_(url, **k):
        chamadas.append(url)
        for trecho, resposta in rotas.items():
            if trecho in url:
                if isinstance(resposta, Exception):
                    raise resposta
                return resposta
        raise AssertionError(url)

    c.json = json_
    c.baixar = lambda url, **k: json_(url, **k)
    c.chamadas = chamadas
    return c


def test_ler_tabela_stf():
    lista = t.ler_tabelas(TABELA_STF)
    assert [m["nome"] for m in lista] == ["Gilmar Ferreira Mendes", "Cármen Lúcia Antunes Rocha"]
    assert lista[0]["posse"] == "2002-06-20" and lista[0]["nomeadoPor"] == "Fernando Henrique Cardoso"
    assert lista[0]["wiki"] == "Gilmar_Mendes" and lista[1]["wiki"] == "Cármen_Lúcia"
    assert lista[1]["nascimento"] == "1954-04-19"


def test_ler_tabela_tse_com_grupos_e_data_incompleta():
    lista = t.ler_tabelas(TABELA_TSE)
    assert [(m["nome"], m["categoria"]) for m in lista] == [("Kassio Nunes Marques", "Ministros titulares"),
                                                            ("Nauê Bernardo Pinheiro de Azevedo", "Ministros substitutos")]
    assert lista[0]["vaga"] == "STF"
    assert lista[1]["posse"] is None and lista[1]["posseTexto"] == "março de 2026"


def test_data_extenso():
    assert t.data_extenso("4 de abril 2018") == "2018-04-04"
    assert t.data_extenso("1º de agosto de 2025") == "2025-08-01"
    assert t.data_extenso("22/12/2014") == "2014-12-22"
    assert t.data_extenso("2007") is None


def test_atualizar_mantem_entrada_e_fecha_saida():
    anterior = {"atuais": [{"nome": "A Silva", "vistoDesde": "2026-01-01"}, {"nome": "B Souza", "vistoDesde": "2026-01-01"}], "anteriores": []}
    r = t.atualizar(anterior, [{"nome": "A Silva"}, {"nome": "C Lima"}], "2026-10-30")
    assert r["atuais"] == [{"nome": "A Silva", "vistoDesde": "2026-01-01"}, {"nome": "C Lima", "vistoDesde": "2026-10-30"}]
    assert r["anteriores"] == [{"nome": "B Souza", "vistoDesde": "2026-01-01", "vistoAte": "2026-10-30"}]


def test_atualizar_ao_trocar_de_fonte_compara_pelo_id_sem_saida_falsa():
    antigo = {"nome": "Maria Elizabeth Rocha", "wiki": "Maria_Elizabeth_Rocha", "vistoDesde": "2026-01-01"}
    novo = {"nome": "Maria Elizabeth Guimarães Teixeira Rocha", "wiki": "Maria_Elizabeth_Rocha"}
    r = t.atualizar({"atuais": [antigo], "anteriores": []}, [novo], "2026-12-01", "STM")
    assert r["atuais"][0]["vistoDesde"] == "2026-01-01" and r["anteriores"] == []
    sem_wiki = {"nome": "Artur Vidigal de Oliveira", "vistoDesde": "2026-02-02"}
    r = t.atualizar({"atuais": [sem_wiki], "anteriores": []}, [{"nome": "Artur Vidigal de Oliveira Filho", "nomeWiki": "Artur Vidigal de Oliveira"}],
                    "2026-12-01", "STM")
    assert r["atuais"][0]["vistoDesde"] == "2026-02-02" and r["anteriores"] == []


def test_ler_stj_oficial_sem_marcacao_nem_cargo():
    lista = t.ler_stj(t.html_oficial((FIXTURES / "stj_ministros.html").read_bytes()))
    assert lista == [{"nome": "Antonio Carlos Ferreira", "matricula": "0001209"}, {"nome": "Benedito Gonçalves", "matricula": "0001196"},
                     {"nome": "Antonio Herman de Vasconcellos e Benjamin", "matricula": "0001184"}]


def test_ler_stm_oficial_nome_do_alt_e_nomeacao_iso():
    lista = t.ler_stm((FIXTURES / "stm_composicao.html").read_text(encoding="utf-8"))
    assert [m["nome"] for m in lista] == ["Maria Elizabeth Guimarães Teixeira Rocha", "Francisco Joseli Parente Camelo", "Flavio Marcus Lancia Barbosa"]
    assert [m["nomeacao"] for m in lista] == ["2007-03-07", "2015-04-29", "2025-11-28"]


def test_unir_oficial_completa_com_wikipedia_e_mantem_id():
    oficiais = [{"nome": "Maria Elizabeth Guimarães Teixeira Rocha", "nomeacao": "2007-03-07"}, {"nome": "Artur Vidigal de Oliveira", "nomeacao": "2015-01-01"}]
    wiki = [{"nome": "Maria Elizabeth Rocha", "wiki": "Maria_Elizabeth_Rocha", "posse": "2007-03-27", "nomeadoPor": "Lula"},
            {"nome": "Artur Vidigal de Oliveira", "wiki": None, "posse": "2015-02-02", "vaga": "Exército"}]
    antigos = [t.id_ministro("STM", m) for m in wiki]
    unidos = t.unir_oficial("STM", oficiais, wiki, {"atuais": wiki})
    assert unidos[0]["nome"] == "Maria Elizabeth Guimarães Teixeira Rocha" and unidos[0]["posse"] == "2007-03-27" and unidos[0]["nomeacao"] == "2007-03-07"
    assert unidos[1]["vaga"] == "Exército" and unidos[1]["nomeWiki"] == "Artur Vidigal de Oliveira"
    assert [t.id_ministro("STM", m) for m in unidos] == antigos


def test_unir_oficial_sem_wikipedia_mantem_campos_anteriores():
    anterior = {"atuais": [{"nome": "Ministro Antigo da Silva", "wiki": "Ministro_Antigo", "posse": "2010-01-01", "nomeadoPor": "X"}]}
    unidos = t.unir_oficial("STJ", [{"nome": "Ministro Antigo da Silva", "matricula": "0001"}], [], anterior)
    assert unidos[0]["posse"] == "2010-01-01" and unidos[0]["wiki"] == "Ministro_Antigo"


def test_stj_so_no_site_oficial_usa_matricula():
    assert t.id_ministro("STJ", {"nome": "Fulano de Tal", "matricula": "0001999"}) == gerar_id("mtr", "stj", "0001999")


def test_coleta_monta_composicao_e_grava(tmp_path):
    c = com_rede(coletor(tmp_path), {"Tribunal_Superior_Eleitoral": pagina_wiki(NOMES_TSE)})
    c.tribunal("TSE")
    assert c.chamadas == [t.WIKI + "Tribunal_Superior_Eleitoral"]
    comp = t.composicao(c.gravados("TSE"))
    assert comp["anteriores"] == [] and len(comp["atuais"]) == 5
    assert comp["atuais"][0] == {"nome": "Ana Souza Lima", "wiki": "Ana_Souza_Lima", "posse": "2023-08-03", "posseTexto": "3 de agosto de 2023",
                                 "nomeadoPor": "Lula", "vistoDesde": "2026-11-03"}
    primeiro = next(r for r in c.gravados("TSE") if r.nome == "Ana Souza Lima")
    assert primeiro.fonte_id == "tribunais.tse_composicao" and primeiro.id_fonte.startswith("mtr_")
    assert primeiro.url == "https://pt.wikipedia.org/wiki/Ana_Souza_Lima" and primeiro.inicio == "2023-08-03"


def test_incremental_fecha_quem_saiu_e_mantem_vistodesde(tmp_path):
    c = com_rede(coletor(tmp_path), {"Tribunal_Superior_Eleitoral": pagina_wiki(NOMES_TSE)})
    antes = {"atuais": [{"nome": "Ana Souza Lima", "wiki": "Ana_Souza_Lima", "vistoDesde": "2025-01-01"},
                        {"nome": "Zeca Saiu Antes", "vistoDesde": "2025-01-01"}],
             "anteriores": [{"nome": "Velho Ministro", "vistoAte": "2024-01-01"}]}
    c.armazem.gravar("tribunais", t.para_registros("TSE", antes, "2026-10-01"))
    c.tribunal("TSE")
    comp = t.composicao(c.gravados("TSE"))
    assert comp["atuais"][0]["vistoDesde"] == "2025-01-01" and comp["atuais"][1]["vistoDesde"] == "2026-11-03"
    assert [x["nome"] for x in comp["anteriores"]] == ["Velho Ministro", "Zeca Saiu Antes"]
    assert comp["anteriores"][-1]["vistoAte"] == "2026-11-03"


def test_tribunal_nao_apaga_os_outros(tmp_path):
    c = com_rede(coletor(tmp_path), {"Tribunal_Superior_Eleitoral": pagina_wiki(NOMES_TSE)})
    c.armazem.gravar("tribunais", t.para_registros("STF", {"atuais": [{"nome": "Gilmar Ferreira Mendes", "wiki": "Gilmar_Mendes"}]}, "2026-10-01"))
    c.tribunal("TSE")
    assert len(c.gravados("STF")) == 1 and len(c.gravados("TSE")) == 5


def test_poucos_ministros_falha_sem_apagar_a_lista_anterior(tmp_path):
    c = com_rede(coletor(tmp_path), {"Tribunal_Superior_Eleitoral": pagina_wiki(NOMES_TSE)})
    c.tribunal("TSE")
    c.json = lambda url, **k: pagina_wiki(NOMES_TSE[:3])
    assert c.rodar() == 0
    assert len(c.gravados("TSE")) == 5
    assert any("TSE: só 3 ministros reconhecidos" in a for a in c.avisos)


def test_pagina_sem_tabela_e_http_erro_avisam_e_seguem(tmp_path):
    c = coletor(tmp_path)
    c.json = lambda url, **k: {"parse": {"text": "<p>nada</p>"}} if "Eleitoral" in url else (_ for _ in ()).throw(requests.HTTPError("503"))
    with pytest.raises(RuntimeError, match="só 0 ministros"):
        c.tribunal("TSE")
    with pytest.raises(requests.HTTPError):
        c.tribunal("STF")


def test_stm_oficial_com_wikipedia_fora_do_ar_usa_so_o_site(tmp_path):
    c = coletor(tmp_path)

    def json_(url, **k):
        raise requests.ConnectionError("fora")

    html = (FIXTURES / "stm_composicao.html").read_bytes()
    c.json = json_
    c.baixar = lambda url, **k: html
    antigo = t.TRIBUNAIS["STM"]
    t.TRIBUNAIS["STM"] = antigo[:3] + (3,)
    try:
        c.tribunal("STM")
    finally:
        t.TRIBUNAIS["STM"] = antigo
    comp = t.composicao(c.gravados("STM"))
    assert [m["nome"] for m in comp["atuais"]][0] == "Maria Elizabeth Guimarães Teixeira Rocha"
    assert any("Wikipédia falhou" in a for a in c.avisos)


def test_prazo_esgotado_interrompe_as_etapas(tmp_path):
    c = coletor(tmp_path, prazo_min=-1)
    assert c.rodar() == 0
    assert c.gravados("STF") == []


def test_legado_ida_e_volta(tmp_path):
    antigo = {"coletadoEm": "2026-11-03", "tribunais": {
        "STF": {"nome": "Supremo Tribunal Federal", "fonte": "https://portal.stf.jus.br/ostf/ministros/",
                "wikipedia": "https://pt.wikipedia.org/wiki/Supremo_Tribunal_Federal",
                "atuais": [{"nome": "Gilmar Ferreira Mendes", "wiki": "Gilmar_Mendes", "posse": "2002-06-20", "posseTexto": "20 de junho de 2002",
                            "nomeadoPor": "Fernando Henrique Cardoso", "nascimento": "1955-12-30", "vistoDesde": "2026-10-30"},
                           {"nome": "Sem Link Nenhum", "wiki": None, "posse": None, "posseTexto": "março de 2026", "categoria": "Ministros substitutos",
                            "vistoDesde": "2026-10-30"}],
                "anteriores": [{"nome": "Velho Ministro", "wiki": "Velho_Ministro", "posse": "1990-01-01", "posseTexto": "1º de janeiro de 1990",
                                "vistoDesde": "2026-10-30", "vistoAte": "2026-11-03"},
                               {"nome": "Velho Ministro", "wiki": "Velho_Ministro", "posse": "1990-01-01", "posseTexto": "1º de janeiro de 1990",
                                "vistoDesde": "2026-11-01", "vistoAte": "2026-11-02"}]},
        "STJ": {"nome": "Superior Tribunal de Justiça", "fonte": "https://www.stj.jus.br/web/verMinistrosSTJ?parametro=1",
                "wikipedia": "https://pt.wikipedia.org/wiki/Superior_Tribunal_de_Justiça", "composicaoOficial": True,
                "atuais": [{"nome": "Benedito Gonçalves", "matricula": "0001196", "vistoDesde": "2026-10-30"},
                           {"nome": "Artur Vidigal", "nomeWiki": "Artur Vidigal de Oliveira", "matricula": "0001", "posse": "2015-02-02",
                            "vaga": "Exército", "vistoDesde": "2026-10-30"}],
                "anteriores": []}}}
    (tmp_path / "dados" / "tribunais").mkdir(parents=True)
    (tmp_path / "dados" / "tribunais" / "tribunais.json").write_text(json.dumps(antigo), encoding="utf-8")
    registros = list(legado.migrar(tmp_path / "dados"))
    assert all(isinstance(r, MinistroTribunal) for r in registros)
    assert Armazem(tmp_path / "base").gravar(legado.PASTA, registros) == 6
    legado.exportar(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "tribunais" / "tribunais.json").read_text(encoding="utf-8")) == antigo
