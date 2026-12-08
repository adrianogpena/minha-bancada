import json
import re
from datetime import date

import pytest

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais.ce import Coletor, comum, legislativo
from nucleo.armazem import Armazem

HOJE = date(2026, 12, 7)
FIX = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"

DEPUTADOS = [
    ("agenor-neto", "Agenor Neto", "Agenor Gomes de Araújo Neto"),
    ("ap-luiz-henrique", "Ap Luiz Henrique", "Luiz Henrique Castelo Lima"),
    ("dra-silvana", "Dra. Silvana", "Silvana Oliveira de Sousa"),
    ("larissa-gaspar", "Larissa Gaspar", "Larissa Maria Fernandes Gaspar da Costa"),
    ("jeova-mota", "Jeová Mota", "Jeová Mota"),
]


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, baixar=None, hoje=HOJE, **kw):
    c = Coletor(base=tmp_path / "base", hoje=hoje, registro={}, **kw)
    c.baixar = baixar or (lambda url, **k: pytest.fail(f"rede inesperada: {url}"))
    return c


def semear(c):
    c.gravar([legislativo.parlamentar(i, f"{comum.SITE}/deputados/{i}", nome, civil, None, None, None, True, k)
              for k, (i, nome, civil) in enumerate(DEPUTADOS)])


def lidos(c, entidade, ano=None):
    return list(Armazem(c.base).ler(comum.CHAVE, entidade, ano))


# ---------------------------------------------------------------- leitores

def test_cartoes_titulares_e_suplentes():
    lista = legislativo.cartoes(amostra("estadual_ce_deputados")["lista"])
    assert lista[0] == {"id": "agenor-neto", "nome": "Agenor Neto", "foto": "https://www.al.ce.gov.br/image/389109", "partido": "MDB", "titular": True}
    assert [d["titular"] for d in lista] == [True, True, True, False, False]


def test_ficha():
    assert legislativo.ficha(amostra("estadual_ce_deputados")["ficha"]) == {"nomeCivil": "Agenor Gomes de Araújo Neto",
                                                                           "email": "gabdepagenor.neto@al.ce.gov.br"}


def test_ligar_ignora_pontos(tmp_path):
    c = coletor(tmp_path)
    semear(c)
    ligados = c.ligar(["DEP AGENOR NETO", "AP. LUIZ HENRIQUE", "DRA.SILVANA", "Gulherme Landim"], comum.deputados(c))
    assert ligados == {"DEP AGENOR NETO": "agenor-neto", "AP. LUIZ HENRIQUE": "ap-luiz-henrique", "DRA.SILVANA": "dra-silvana"}


def test_votacoes_da_pagina():
    lista = legislativo.votacoes_da_pagina(amostra("estadual_ce_votacoes_lista")["html"] + "</td></tr>")
    assert lista[0]["data"] == "2026-07-14" and lista[0]["sessao"].startswith("63")
    assert lista[0]["xlsx"].endswith(".xlsx") and lista[0]["pdf"].endswith(".pdf") and lista[0]["id"] in lista[0]["xlsx"]


def test_votacao_do_xlsx():
    dados = legislativo.votacao_do_xlsx(amostra("estadual_ce_votacao_xlsx")["linhas"])
    assert dados["data"] == "2026-07-14" and dados["aprovada"] is True and dados["tipo"] == "PL"
    assert (dados["numero"], dados["ano"]) == ("69", 2026)
    assert dados["apuracao"] == {"sim": "23", "nao": "6", "abstencao": "1"}
    assert ("LARISSA GASPAR", "PT", "não") in dados["votos"] and ("DE ASSIS DINIZ", "PT", "sim") in dados["votos"]
    assert all(nome != "ROMEU ALDIGUERI" for nome, _, _ in dados["votos"])


def test_votacao_data_com_espacos():
    linhas = [{"A": "Presidente: X   Data: 03 /03/2026   Horário: 12:18"}, {"A": "Processo: NOMINAL   Resultado: REJEITADO"},
              {"A": "MATÉRIA - 03/2026 - Projeto de Lei Complementar oriundo da Mensagem"},
              {"A": "1", "B": "AGENOR NETO", "C": "MDB", "E": "NÃO (V)"}]
    dados = legislativo.votacao_do_xlsx(linhas)
    assert dados["data"] == "2026-03-03" and dados["aprovada"] is False and dados["tipo"] == "PLC"
    assert legislativo.votacao_do_xlsx(linhas[:3]) is None


@pytest.mark.parametrize("texto,esperado", [
    ("AUTORIA: DEPUTADO BRUNO PEDROSA, COAUTORIA: DEPUTADO SIMÃO PEDRO", ["BRUNO PEDROSA", "SIMÃO PEDRO"]),
    ("Autoria: Deputado Danniel Oliveira.", ["Danniel Oliveira"]),
    ("ALMIR BIE COAUTORIA SÉRGIO AGUIAR", ["ALMIR BIE", "SÉRGIO AGUIAR"]),
    ("DRA. SILVANA", ["DRA. SILVANA"]),
    ("A / B E C", ["A", "B", "C"]),
])
def test_autores(texto, esperado):
    assert legislativo.autores(texto) == esperado


def test_movimento():
    assert legislativo.movimento("Em 02.02.23 - Departamento Legislativo") == {"data": "2023-02-02", "texto": "Departamento Legislativo"}
    assert legislativo.movimento("EM 07.06.2023 - Plenário") == {"data": "2023-06-07", "texto": "Plenário"}
    assert legislativo.movimento("sem data") == {"data": None, "texto": "sem data"}


def test_proposicoes_da_pagina():
    html = amostra("estadual_ce_proposicoes")["html"]
    assert legislativo.ultima_pagina(html) > 1
    itens = legislativo.proposicoes_da_pagina(html)
    assert itens[0]["numero"] == 2 and itens[0]["ano"] == 2023 and itens[0]["autor"] == "LEONARDO PINHEIRO"
    assert itens[0]["dataApresentacao"] == "2023-02-02" and itens[0]["situacao"] == "Lei 18.393"
    assert itens[0]["linkTexto"].endswith("pl2_23.htm")


def test_tipo_da_materia():
    assert legislativo.tipo_da_materia("Projeto de Lei Complementar oriundo da Mensagem")[0] == "PLC"
    assert legislativo.tipo_da_materia("Proposta de Emenda à Constituição n.º 1")[0] == "PEC"
    assert legislativo.tipo_da_materia("algo sem tipo") == ("MAT", None)


def test_decodificar():
    assert comum.decodificar("ação".encode("utf-8-sig")) == "ação"
    assert comum.decodificar("ação".encode("cp1252")) == "ação"
    assert comum.decodificar("ação".encode("cp1252"), "cp1252") == "ação"
    assert comum.decodificar("ação".encode("utf-8"), "latin-1") == "aÃ§Ã£o"


def bloco_proposicao(numero, autor, entrada="02.02.25", ementa="Ementa", movimento="Em 02.02.25 - Leitura"):
    return ("N&ordm; do Proj.:</b></font><br><font face='Verdana'>" + numero + " </font></td>"
            "<font><b>Autor:</b></font><br><font face='Verdana'>" + autor + "</font></td>"
            "<font><b>Entrada:</b></font><br><font face='Verdana'>" + entrada + "</font></td>"
            "<font><b>Ementa:</b></font><br><font face='Verdana'><a href='http://x/" + numero.replace("/", "_") + ".htm'>" + ementa + "</a></font>"
            "<font><b>Localiza&ccedil;&atilde;o:</b></font>&nbsp;<font>LEGIS</font><br><font face='Verdana'>" + movimento + "</font>")


def test_proposicoes_da_pagina_sem_numero_e_sem_localizacao():
    html = "N&ordm; do Proj.:</b></font><br><font>sem numero</font>" + bloco_proposicao("7/25", "A").replace("Localiza", "Outro")
    itens = legislativo.proposicoes_da_pagina(html)
    assert len(itens) == 1 and itens[0]["numero"] == 7 and itens[0]["ano"] == 2025 and itens[0]["situacao"] is None
    assert legislativo.campo_proposicao("sem campo", "Autor:") == ""
    assert legislativo.ultima_pagina("sem paginacao") == 1


def test_contratos_do_coletor():
    assert [c["nome"] for c in Coletor.CONTRATOS] == [f"estadual_ce_{x}" for x in ("deputados", "votacoes_lista", "votacao_xlsx", "proposicoes", "vdp", "pessoal", "diarias")]
    for c in Coletor.CONTRATOS:
        falhas, _ = c["html"](amostra(c["nome"]))
        assert falhas == [], c["nome"]


# ---------------------------------------------------------------- deputados

def paginas_deputados():
    a = amostra("estadual_ce_deputados")
    paginas = {comum.LISTA_URL: a["lista"]}
    for d in legislativo.cartoes(a["lista"]):
        paginas[f"{comum.SITE}/deputados/{d['id']}"] = a["ficha"]
    return paginas


def test_deputados_grava_no_formato_comum(tmp_path):
    paginas = paginas_deputados()
    c = coletor(tmp_path, lambda url, **k: paginas[url].encode("utf-8"))
    legislativo.deputados(c)
    lista = comum.deputados(c)
    assert len(lista) == 5 and [d["titular"] for d in lista] == [True, True, True, False, False]
    assert lista[0]["id"] == "agenor-neto" and lista[0]["nomeCivil"] == "Agenor Gomes de Araújo Neto" and lista[0]["fonte"].endswith("/deputados/agenor-neto")
    registro = lidos(c, "parlamentar")[0]
    assert registro["fonte_id"] == comum.F_DEPUTADOS and registro["legislatura"] == comum.LEGISLATURA and registro["uf"] == "CE"
    assert c.ligar(["DEP AGENOR NETO"], lista) == {"DEP AGENOR NETO": "agenor-neto"}


def test_deputados_sem_cartoes_levanta(tmp_path):
    c = coletor(tmp_path, lambda url, **k: b"<html></html>")
    with pytest.raises(RuntimeError, match="sem cartões"):
        legislativo.deputados(c)
    assert lidos(c, "parlamentar") == []


def test_deputados_ficha_com_falha_avisa_e_segue(tmp_path, capsys):
    paginas = paginas_deputados()
    primeiro = legislativo.cartoes(paginas[comum.LISTA_URL])[0]["id"]

    def baixar(url, **k):
        if url.endswith(f"/deputados/{primeiro}"):
            raise RuntimeError("ficha caiu")
        return paginas[url].encode("utf-8")

    c = coletor(tmp_path, baixar)
    legislativo.deputados(c)
    lista = comum.deputados(c)
    assert lista[0]["nomeCivil"] is None and lista[0]["email"] is None and lista[0]["id"] == primeiro
    assert lista[1]["nomeCivil"] == "Agenor Gomes de Araújo Neto"
    assert f"CE: ficha de {primeiro}: ficha caiu" in capsys.readouterr().err
    assert c.avisos


def test_deputados_fichas_guardadas_so_voltam_na_completa(tmp_path):
    paginas = paginas_deputados()
    pedidos = []

    def baixar(url, **k):
        pedidos.append(url)
        return paginas[url].encode("utf-8")

    c = coletor(tmp_path, baixar)
    legislativo.deputados(c)
    assert len(pedidos) == 6
    c.marcar_completa()
    pedidos.clear()
    legislativo.deputados(c)
    assert pedidos == [comum.LISTA_URL]
    c.completa = True
    pedidos.clear()
    legislativo.deputados(c)
    assert len(pedidos) == 6


# ---------------------------------------------------------------- votações

def lista_votacoes():
    return amostra("estadual_ce_votacoes_lista")["html"] + "</td></tr>"


def rede_votacoes(chamadas=None):
    html = lista_votacoes()

    def baixar(url, **k):
        if chamadas is not None:
            chamadas.append(url)
        return html.encode("utf-8") if url == comum.VOTACOES_URL else b"x"

    return baixar


def test_votacoes_grava_votos_ligados(tmp_path, monkeypatch):
    monkeypatch.setattr(comum, "xlsx_linhas", lambda conteudo: amostra("estadual_ce_votacao_xlsx")["linhas"])
    c = coletor(tmp_path, rede_votacoes())
    semear(c)
    legislativo.votacoes(c)
    primeira = legislativo.votacoes_da_pagina(lista_votacoes())[0]
    v = next(r for r in lidos(c, "votacao") if r["id_fonte"] == primeira["id"])
    assert v["detalhes"]["sim"] == 23 and v["detalhes"]["nao"] == 6 and v["detalhes"]["abstencoes"] == 1 and v["detalhes"]["aprovada"] is True
    assert v["url"] == primeira["pdf"] and v["data"] == "2026-07-14" and v["proposicao"] == primeira["id"] and v["fonte_id"] == comum.F_TRANSP
    votos = {(r["parlamentar"], r["voto"]) for r in lidos(c, "voto") if r["votacao"] == primeira["id"]}
    assert ("larissa-gaspar", "não") in votos and ("jeova-mota", "sim") in votos
    assert any(r["nome"] == "LARISSA GASPAR" and r["partido"] == "PT" for r in lidos(c, "voto"))
    materia = next(r for r in lidos(c, "proposicao", 2026) if r["id_fonte"] == primeira["id"])
    assert materia["tipo"] == "PL" and materia["numero"] == "69" and materia["fonte_id"] == comum.F_TRANSP


def test_votacoes_ja_lida_nao_baixa_e_xlsx_invalido_avisa(tmp_path, monkeypatch, capsys):
    lista = legislativo.votacoes_da_pagina(lista_votacoes())
    chamadas = []

    def xlsx_linhas(conteudo):
        raise ValueError("xlsx quebrado")

    monkeypatch.setattr(comum, "xlsx_linhas", xlsx_linhas)
    c = coletor(tmp_path, rede_votacoes(chamadas))
    semear(c)
    c.gravar([legislativo.votacao(lista[0]["id"], {"sim": 1, "data": "2026-07-14"})])
    legislativo.votacoes(c)
    assert lista[0]["xlsx"] not in chamadas and lista[1]["xlsx"] in chamadas
    assert f"CE: votação {lista[1]['id']}: xlsx quebrado" in capsys.readouterr().err
    assert [r["id_fonte"] for r in lidos(c, "votacao")] == [lista[0]["id"]]


def test_votacoes_nao_repete_o_que_ja_foi_gravado(tmp_path, monkeypatch):
    monkeypatch.setattr(comum, "xlsx_linhas", lambda conteudo: amostra("estadual_ce_votacao_xlsx")["linhas"])
    chamadas = []
    c = coletor(tmp_path, rede_votacoes(chamadas))
    semear(c)
    legislativo.votacoes(c)
    primeiras = len(chamadas)
    assert primeiras > 1
    chamadas.clear()
    legislativo.votacoes(c)
    assert chamadas == [comum.VOTACOES_URL]


def test_votacoes_prazo_esgotado_sobe(tmp_path, monkeypatch):
    def baixar(url, **k):
        if url == comum.VOTACOES_URL:
            return lista_votacoes().encode("utf-8")
        raise PrazoEsgotado("acabou")

    c = coletor(tmp_path, baixar)
    semear(c)
    with pytest.raises(PrazoEsgotado):
        legislativo.votacoes(c)


def test_votacoes_pagina_sem_materias_levanta(tmp_path):
    c = coletor(tmp_path, lambda url, **k: b"<html></html>")
    semear(c)
    with pytest.raises(RuntimeError, match="sem matérias"):
        legislativo.votacoes(c)


def test_votacoes_sem_deputados_avisa_e_nao_baixa(tmp_path):
    c = coletor(tmp_path)
    legislativo.votacoes(c)
    assert c.avisos == ["CE: votações sem deputados gravados"]


# ---------------------------------------------------------------- proposições

ULTIMA = "<a href='x?absolutepage=2'>&Uacute;ltima</a>"


def rede_proposicoes(paginas, quebra=()):
    def baixar(url, **k):
        tabela, opcao = re.search(r"tabela=(\w+)&opcao=(\w)", url).groups()
        pagina = re.search(r"absolutepage=(\d+)", url)
        n = pagina.group(1) if pagina else None
        if (tabela, opcao, n) in quebra:
            raise RuntimeError("fora do ar")
        return paginas.get((tabela, opcao, n), "").encode("utf-8")

    return baixar


def paginas_padrao():
    return {
        ("projeto_lei", "T", None): ULTIMA + bloco_proposicao("10/2025", "AGENOR NETO") + bloco_proposicao("11/2025", "FULANO ALHEIO")
                                    + bloco_proposicao("5/2020", "AGENOR NETO") + bloco_proposicao("99/2099", "AGENOR NETO", entrada="03.04.25"),
        ("projeto_lei", "T", "2"): bloco_proposicao("12/2025", "AGENOR NETO, COAUTORIA: DRA. SILVANA"),
        ("projeto_lei", "D", None): bloco_proposicao("10/2025", "AGENOR NETO", movimento="EM 07.06.25 - Plenário, Aprovado"),
        ("projeto_mens", "T", None): bloco_proposicao("3/2025", "PODER EXECUTIVO"),
    }


def test_proposicoes_grava_por_ano_separa_governo_e_tramitacao(tmp_path, capsys):
    c = coletor(tmp_path, rede_proposicoes(paginas_padrao(), quebra={("projeto_indi", "D", None)}))
    semear(c)
    legislativo.proposicoes(c)
    por_id = {r["id_fonte"]: r for r in lidos(c, "proposicao", 2025)}
    assert set(por_id) == {"PL-10-2025", "PL-12-2025", "PL-99-2025", "MSG-3-2025"}
    assert not lidos(c, "proposicao", 2020)
    pl10 = por_id["PL-10-2025"]
    assert pl10["detalhes"]["emTramitacao"] is False and pl10["situacao"] == "EM 07.06.25 - Plenário, Aprovado" and pl10["data"] == "2025-02-02"
    assert [a["id_fonte"] for a in pl10["autores"]] == ["agenor-neto"] and pl10["detalhes"]["linkTexto"] == "http://x/10_2025.htm"
    assert [a["id_fonte"] for a in por_id["PL-12-2025"]["autores"]] == ["agenor-neto", "dra-silvana"] and por_id["PL-12-2025"]["detalhes"]["emTramitacao"] is True
    assert por_id["PL-99-2025"]["ano"] == 2025 and por_id["MSG-3-2025"]["autores"] == []
    assert [(t["proposicao"], t["data"], t["descricao"]) for t in lidos(c, "tramitacao", 2025) if t["proposicao"] == "PL-10-2025"] == [
        ("PL-10-2025", "2025-06-07", "Plenário, Aprovado")]
    assert {r["arquivo"] for r in lidos(c, "coleta_arquivo", 2025)} == {"materias", "governo"}
    err = capsys.readouterr().err
    assert "autores sem deputado da lista (1): ['FULANO ALHEIO']" in err
    assert any("proposições projeto_indi/D: fora do ar" in a for a in c.avisos)


def test_proposicoes_pagina_com_falha_avisa_e_nao_apaga_o_gravado(tmp_path):
    c = coletor(tmp_path, rede_proposicoes(paginas_padrao()))
    semear(c)
    legislativo.proposicoes(c)
    assert len(lidos(c, "proposicao", 2025)) == 4
    c2 = coletor(tmp_path, rede_proposicoes({("projeto_lei", "T", None): ULTIMA + bloco_proposicao("1/2025", "AGENOR NETO")},
                                            quebra={("projeto_lei", "T", "2")}))
    legislativo.proposicoes(c2)
    assert any("proposições projeto_lei/T página 2: fora do ar" in a for a in c2.avisos)
    assert {r["id_fonte"] for r in lidos(c2, "proposicao", 2025)} == {"PL-10-2025", "PL-12-2025", "PL-99-2025", "MSG-3-2025", "PL-1-2025"}


def test_proposicoes_leitura_completa_substitui_e_guarda_materias_votadas(tmp_path, monkeypatch):
    monkeypatch.setattr(comum, "xlsx_linhas", lambda conteudo: amostra("estadual_ce_votacao_xlsx")["linhas"])
    c = coletor(tmp_path, rede_votacoes())
    semear(c)
    legislativo.votacoes(c)
    c.baixar = rede_proposicoes(paginas_padrao())
    legislativo.proposicoes(c)
    c.baixar = rede_proposicoes({("projeto_lei", "T", None): bloco_proposicao("1/2026", "AGENOR NETO")})
    legislativo.proposicoes(c)
    ids = {(r["fonte_id"], r["id_fonte"]) for r in lidos(c, "proposicao")}
    assert (comum.F_PROPOSICOES, "PL-1-2026") in ids and (comum.F_PROPOSICOES, "PL-10-2025") in ids
    assert any(f == comum.F_TRANSP for f, _ in ids)
    assert {r["id_fonte"] for r in lidos(c, "proposicao", 2026) if r["fonte_id"] == comum.F_PROPOSICOES} == {"PL-1-2026"}


def test_proposicoes_sem_deputados_avisa(tmp_path):
    c = coletor(tmp_path)
    legislativo.proposicoes(c)
    assert c.avisos == ["CE: proposições sem deputados gravados"]


# ---------------------------------------------------------------- coletor

def test_etapas_e_concluir(tmp_path):
    c = coletor(tmp_path)
    assert [nome for nome, _ in c.etapas()] == ["deputados", "votações", "proposições", "verba", "remuneração", "diárias", "contratos e atas", "regras da VDP", "gabinete", "concluir"]
    assert c.completa is True
    c.concluir()
    assert c.completa is False and c.estado["completaEm"] == HOJE.isoformat()


def test_concluir_com_aviso_nao_marca_completa(tmp_path):
    c = coletor(tmp_path)
    c.avisar("CE: algo falhou")
    c.concluir()
    assert c.completa is True and "completaEm" not in c.estado


def test_rodar_isola_a_etapa_que_falha(tmp_path):
    paginas = paginas_deputados()

    def baixar(url, **k):
        if url == comum.VOTACOES_URL:
            raise RuntimeError("votações fora")
        if url in paginas:
            return paginas[url].encode("utf-8")
        return b""

    c = coletor(tmp_path, baixar)
    c.json = lambda url, **k: {"data": []}
    assert c.rodar() == 0
    assert len(lidos(c, "parlamentar")) == 5
    assert c.estado["etapas_falhas"][0] == "votações" and "deputados" not in c.estado["etapas_falhas"]
    assert any("votações fora" in a for a in c.avisos)
    assert "completaEm" not in c.estado
