import json
import sys
import types
from datetime import date
from pathlib import Path

import pytest

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais import se
from coleta.estaduais.se import comum, gastos

HOJE = date(2026, 6, 1)
FIX = Path(contratos.SCRIPTS).parent / "tests" / "fixtures" / "contratos"
DEPUTADOS = [{"id": "545", "nome": "Adailton Martins", "nomeCivil": "Adailton Martins de Oliveira Filho"},
             {"id": "562", "nome": "Áurea Ribeiro", "nomeCivil": "Josefa Aurea de Souza Ribeiro"},
             {"id": "574", "nome": "Pato Maravilha", "nomeCivil": "Carlos Alexandre Santos Costa"},
             {"id": "572", "nome": "Neto Batalha", "nomeCivil": "José Batalha de Goes Neto"},
             {"id": "548", "nome": "Ibrain de Valmir", "nomeCivil": "Ibrain Silva Monteiro"}]
ARQ = {"ano": 2026, "mes": 1, "id": "186576", "slug": "ressarcimento-dos-deputados-120"}
CABECALHO_PAGINA = '<h2 class="elementor-heading-title elementor-size-default">2026</h2>'


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, hoje=HOJE, deputados=DEPUTADOS):
    c = se.Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    if deputados:
        c.gravar([comum.parlamentar(d, n) for n, d in enumerate(deputados)])
    return c


def proximo_dia(c, hoje):
    c.salvar_estado()
    return se.Coletor(base=c.base, hoje=hoje, registro={})


def registros(c, entidade, ano=None):
    return list(c.armazem.ler(c.CHAVE, entidade, ano))


def fingir_pdfs(monkeypatch, c, paginas, pdfs):
    chamadas = []
    monkeypatch.setattr(gastos, "buscar_pagina", lambda c_, slug: (paginas[slug], "2026-04-08T09:35:54"))
    monkeypatch.setattr(gastos, "baixar_pdf", lambda c_, arquivo: chamadas.append(arquivo["id"]) or pdfs[arquivo["id"]])
    return chamadas


def test_arquivos_da_pagina_usa_o_rotulo_da_aba_e_o_ano():
    achados = gastos.arquivos_da_pagina(amostra("estadual_se_ressarcimento")["html"])
    assert achados == [{"ano": 2026, "mes": 1, "id": "186576", "slug": "ressarcimento-dos-deputados-120"},
                       {"ano": 2026, "mes": 2, "id": "186680", "slug": "ressarcimento-dos-deputados-121"}]
    assert comum.url_pdf(achados[0]) == "https://al.se.leg.br/download/ressarcimento-dos-deputados-120/?wpdmdl=186576"
    html = '<span class="elementor-tab-mobile-title">Janeiro</span><a data-downloadurl="https://al.se.leg.br/download/x-1/?wpdmdl=5">d</a>'
    assert gastos.arquivos_da_pagina(html) == []


def test_blocos_ressarcimento_do_contrato(tmp_path):
    c = coletor(tmp_path)
    pagamento, blocos = gastos.blocos_ressarcimento(c, amostra("estadual_se_ressarcimento")["linhas"])
    assert pagamento == (2026, 1)
    assert blocos[0]["deputado"] == "Adailton Martins" and blocos[0]["competencia"] == (2025, 12) and blocos[0]["total"] == 44384.63
    assert [v for _, v in blocos[0]["itens"]] == [27210.0, 4174.63, 13000.0]
    assert blocos[0]["itens"][0][0] == "Art. 4º I - Contratação de assessoria e consultoria"
    assert gastos._conferir_ressarcimento(amostra("estadual_se_ressarcimento")) == ([], [])


def test_ressarcimento_sem_r_cifrao_e_bloco_que_nao_fecha(tmp_path, capsys):
    c = coletor(tmp_path)
    linhas = ["Mês/Ano de Pagamento: 03/2023", "Deputado: Adailton Martins", "Competência: 02/2023",
              "1 Art. 4º I - Contratação de assessoria e consultoria 30.210,00", "2 Art. 4º VI - Locação de veículos automotores 9.300,00",
              "Total: 39.510,00", "Deputado: Áurea Ribeiro", "Competência: 02/2023", "3 Art. 4º I - Contratação de assessoria e consultoria 15.000,00",
              "Total: 20.000,00"]
    pagamento, blocos = gastos.blocos_ressarcimento(c, linhas)
    assert pagamento == (2023, 3) and [b["deputado"] for b in blocos] == ["Adailton Martins"]
    assert "Áurea Ribeiro descartado" in capsys.readouterr().err


def test_itens_ressarcimento_liga_e_confere_o_mes(tmp_path):
    c = coletor(tmp_path)
    itens = gastos.itens_ressarcimento(c, amostra("estadual_se_ressarcimento")["linhas"], ARQ, DEPUTADOS)
    assert {i["idDeputado"] for i in itens} == {"545", "562"}
    primeiro = itens[0]
    assert primeiro["mes"] == 1 and primeiro["competencia"] == "2025-12" and primeiro["valor"] == 27210.0 and primeiro["fornecedor"] is None
    assert primeiro["fonte"] == comum.url_pdf(ARQ) and primeiro["pdf"] == "186576"
    with pytest.raises(RuntimeError, match="a aba diz 2026-02"):
        gastos.itens_ressarcimento(c, amostra("estadual_se_ressarcimento")["linhas"], {**ARQ, "mes": 2}, DEPUTADOS)


def test_ressarcimento_bloco_sem_competencia_e_deputado_sem_ligacao(tmp_path):
    c = coletor(tmp_path)
    linhas = ["Mês/Ano de Pagamento: 01/2026", "Deputado: Adailton Martins", "1 Art. 4º I - Contratação X R$ 100,00", "Total: R$ 100,00",
              "Deputado: Fulano Desconhecido", "Competência: 12/2025", "1 Art. 4º I - Y 50,00", "Total: 50,00"]
    _, blocos = gastos.blocos_ressarcimento(c, linhas)
    assert [b["competencia"] for b in blocos] == [None, (2025, 12)]
    itens = gastos.itens_ressarcimento(c, linhas, ARQ, DEPUTADOS)
    assert [(i["idDeputado"], i["competencia"], i["valor"]) for i in itens] == [("545", None, 100.0)]


def test_servidores_da_folha_do_contrato():
    referencia, servidores = gastos.servidores_da_folha(amostra("estadual_se_folha")["linhas"])
    assert referencia == (2026, 1) and len(servidores) == 4
    adailton = servidores[0]
    assert adailton["matricula"] == "012746" and adailton["admissao"] == "2019-02-01" and adailton["cargo"] == "Deputado"
    assert (adailton["bruto"], adailton["descontos"], adailton["liquido"]) == (46407.03, 11697.13, 34709.9)
    assert adailton["lotacao"] == "GABINETE DO DEPUTADO ADAILTON MARTINS"
    assert gastos._conferir_folha(amostra("estadual_se_folha")) == ([], [])
    assert gastos.servidores_da_folha(["texto sem cabecalho"]) == (None, [])


def test_folha_lotacao_quebrada_em_varias_linhas():
    linhas = ["DETALHAMENTO DA FOLHA DE PAGAMENTO", "Referente a:", "JANEIRO/2026",
              "000587 JADSON MOYSES ARAUJO SALES 5.637,428.146,91 0,00 0,00 0,0027/05/1988", "COORDENADORIA GERAL DE ", "PAGAMENTO DE PESSOAL - ",
              "COGEPAG", "0,00 0,00 0,00 2.576,90 16.361,23 1.804,34 3.685,96 5.490,30 10.870,93Técnico Legislativo",
              "Página 3", "000588 JADSON SANTOS ALVES 4.718,488.146,91 0,00 0,00 0,0002/02/1987 CEDIDOS 0,00 0,00 0,00 1.408,33 14.273,72 1.801,15 "
              "2.133,93 3.935,08 10.338,64Técnico Legislativo"]
    referencia, servidores = gastos.servidores_da_folha(linhas)
    assert referencia == (2026, 1)
    assert servidores[0]["lotacao"] == "COORDENADORIA GERAL DE PAGAMENTO DE PESSOAL - COGEPAG" and servidores[0]["liquido"] == 10870.93
    assert servidores[1]["lotacao"] == "CEDIDOS"


def test_folha_descarta_linha_cujos_totais_nao_fecham():
    linha = ("000588 JADSON SANTOS ALVES 4.718,488.146,91 0,00 0,00 0,0002/02/1987 CEDIDOS 0,00 0,00 0,00 1.408,33 14.273,72 1.801,15 "
             "2.133,93 3.935,08 10.000,00Técnico Legislativo")
    assert gastos.servidores_da_folha(["JANEIRO/2026", linha])[1] == []


def test_remuneracao_dos_deputados_liga_por_nome_civil_ou_lotacao(tmp_path):
    c = coletor(tmp_path)
    _, servidores = gastos.servidores_da_folha(amostra("estadual_se_folha")["linhas"])
    itens = gastos.itens_remuneracao(c, servidores, {"ano": 2026, "mes": 1, "id": "184481", "slug": "subsidios-e-remunera"}, DEPUTADOS)
    assert [(i["idDeputado"], i["mes"], i["bruto"], i["liquido"]) for i in itens] == [("545", 1, 46407.03, 34709.9), ("574", 1, 46407.03, 34762.04)]
    assert itens[0]["componentes"] == {"descontos": 11697.13} and itens[0]["fonte"].endswith("?wpdmdl=184481")


def test_gabinete_repara_palavra_partida_e_exclui_o_deputado(tmp_path):
    c = coletor(tmp_path)
    _, servidores = gastos.servidores_da_folha(amostra("estadual_se_folha")["linhas"])
    itens = gastos.servidores_do_gabinete(c, servidores, DEPUTADOS)
    assert [(i["idDeputado"], i["matricula"], i["nome"]) for i in itens] == [("548", "002333", "Adelson Rosendo Lima Ribeiro"),
                                                                           ("572", "005911", "Adeildo Laurentino da Silva")]
    assert itens[1]["cargo"] == "COM - AUXILIAR DE GABINETE PARLAMENTAR" and itens[1]["id"].startswith("srv_")
    assert itens[1]["id"] == gastos.servidores_do_gabinete(c, servidores, DEPUTADOS)[1]["id"]


def test_remuneracao_e_gabinete_ignoram_servidor_sem_ligacao(tmp_path):
    c = coletor(tmp_path)
    deputado = {"matricula": "1", "nome": "FULANO DESCONHECIDO", "lotacao": "SECRETARIA", "cargo": "Deputado", "bruto": 1.0, "liquido": 1.0, "descontos": 0.0}
    assert gastos.itens_remuneracao(c, [deputado], {"ano": 2026, "mes": 1, "id": "x", "slug": "s"}, DEPUTADOS) == []
    assessores = [{"matricula": "2", "nome": "X", "lotacao": "GABINETE DO DEPUTADO NINGUEM SABE", "cargo": "Assessor", "admissao": None},
                  {"matricula": "3", "nome": "Y", "lotacao": None, "cargo": "Assessor", "admissao": None}]
    assert gastos.servidores_do_gabinete(c, assessores, DEPUTADOS) == []


def test_lotacao_cargo_titulo_e_reparar_nome():
    assert gastos.nome_da_lotacao(None) is None and gastos.nome_da_lotacao("SECRETARIA") is None
    assert gastos.nome_da_lotacao("GABINETE DA DEPUTADA ANA  SILVA") == "ANA SILVA"
    assert gastos.eh_deputado({"cargo": "Deputada"}) is True and gastos.eh_deputado({"cargo": None}) is False and gastos.eh_deputado({"cargo": "Assessor"}) is False
    assert comum.titulo("MARIA DA SILVA E SOUZA") == "Maria da Silva e Souza" and comum.titulo(None) == ""
    lista = [{"nome": "Cavalcante", "nomeCivil": None}, {"nome": "Outro", "nomeCivil": "Fulano de Tal"}]
    assert gastos.reparar_nome("CA VALCANTE", lista) == "Cavalcante"
    assert gastos.reparar_nome("FULANO DESCONHECIDO", lista) == "FULANO DESCONHECIDO"
    ambiguos = [{"nome": "Cavalcante", "nomeCivil": None}, {"nome": "Ca Valcante", "nomeCivil": None}]
    assert gastos.reparar_nome("CAVALCANTE", ambiguos) == "CAVALCANTE"


def test_itens_contratos_do_contrato_com_links():
    html = amostra("estadual_se_contratos")["html"]
    assert gastos.anos_da_pagina(html) == [2026]
    itens = gastos.itens_contratos(html, 2026)
    assert len(itens) == 3 and all(k.startswith("ctr_") for k in itens)
    primeiro = next(iter(itens.values()))
    assert primeiro["tipo"] == "contrato" and primeiro["fornecedor"] is None and primeiro["objeto"].startswith("1 Aditivo ao Contarto n 066 2024")
    assert primeiro["arquivos"][0]["url"].endswith("/?wpdmdl=191473") and primeiro["idFonte"].startswith("1-aditivo-ao-contarto")
    assert gastos.itens_contratos(html, 2025) == {}
    assert gastos._conferir_contratos(amostra("estadual_se_contratos")) == ([], [])


def test_ata_de_registro_de_precos_pelo_titulo_e_item_sem_link():
    html = ('<h2 class="elementor-heading-title elementor-size-default">2025</h2>'
            '<h3 class="package-title"><a href=\'https://al.se.leg.br/download/ata-1/\'>1 Aditivo Ata Registro de Precos n 01 2024 Alldoc</a></h3>'
            '<a data-downloadurl="https://al.se.leg.br/download/ata-1/?wpdmdl=9&#038;refresh=x">Download</a>')
    (item,) = gastos.itens_contratos(html, 2025).values()
    assert item["tipo"] == "ata_registro" and item["arquivos"][0]["url"] == "https://al.se.leg.br/download/ata-1/?wpdmdl=9"
    sem_link = CABECALHO_PAGINA + '<h3 class="package-title"><a href=\'https://al.se.leg.br/download/c-1/\'>Contrato 1</a></h3>'
    (item,) = gastos.itens_contratos(sem_link + '<a data-downloadurl="https://al.se.leg.br/download/outro/?wpdmdl=9">Download</a>', 2026).values()
    assert item["tipo"] == "contrato" and item["arquivos"] == []
    assert gastos._conferir_contratos({"html": ""}) == (["página de contratos sem item (título e link de download)"], [])
    assert gastos._conferir_contratos({"html": sem_link}) == (["item de contrato sem link wpdmdl"], [])


def test_conferir_com_falhas():
    assert len(gastos._conferir_ressarcimento({"html": "", "linhas": []})[0]) == 2
    assert len(gastos._conferir_folha({"html": "", "linhas": []})[0]) == 4


def test_buscar_pagina_devolve_html_e_data_ou_levanta(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    urls = []
    monkeypatch.setattr(c, "json", lambda url, **kw: urls.append(url) or [{"content": {"rendered": "<p>x</p>"}, "modified": "2026-01-01T00:00:00"}])
    assert gastos.buscar_pagina(c, "contratos") == ("<p>x</p>", "2026-01-01T00:00:00")
    assert urls == [comum.API_PAGINAS.format("contratos")]
    monkeypatch.setattr(c, "json", lambda url, **kw: [])
    with pytest.raises(RuntimeError, match="não existe mais"):
        gastos.buscar_pagina(c, "contratos")


def test_texto_do_pdf_junta_as_linhas_de_todas_as_paginas(monkeypatch):
    class Pagina:
        def __init__(self, texto):
            self.texto = texto

        def extract_text(self):
            return self.texto

    class Leitor:
        def __init__(self, conteudo):
            self.pages = [Pagina("a\nb"), Pagina(None), Pagina("c")]

    monkeypatch.setitem(sys.modules, "pypdf", types.SimpleNamespace(PdfReader=Leitor))
    assert comum.texto_do_pdf(b"x") == ["a", "b", "", "c"]


def test_baixar_pdf_usa_a_base_e_le_o_texto(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    baixados = []
    monkeypatch.setattr(c, "baixar", lambda url, **kw: baixados.append((url, kw["timeout"])) or b"pdf")
    monkeypatch.setattr(gastos, "texto_do_pdf", lambda conteudo: [conteudo.decode()])
    assert gastos.baixar_pdf(c, ARQ) == ["pdf"]
    assert baixados == [(comum.url_pdf(ARQ), 180)]


# ---------------------------------------------------------------- ressarcimento e folha (PDFs por mês)

def test_ressarcimento_incremental(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    linhas = amostra("estadual_se_ressarcimento")["linhas"]
    outro = [l.replace("01/2026", "02/2026") for l in linhas]
    chamadas = fingir_pdfs(monkeypatch, c, {"ressarcimento-dos-deputados": amostra("estadual_se_ressarcimento")["html"]}, {"186576": linhas, "186680": outro})
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO", 2026)
    gastos.ressarcimento(c)
    coleta = comum.coleta_lida(c, "verbas", 2026)
    assert chamadas == ["186576", "186680"] and coleta["detalhes"]["pdfs"] == {"186576": 1, "186680": 2}
    assert {r["mes"] for r in registros(c, "despesa", 2026)} == {1, 2} and coleta["completa_em"] == "2026-06-01" and coleta["coletado_em"] == "2026-06-01"
    c.marcar_completa()
    c2 = proximo_dia(c, date(2026, 6, 2))
    gastos.ressarcimento(c2)
    assert chamadas == ["186576", "186680"] and not c2.completa
    c3 = proximo_dia(c2, date(2026, 6, 20))
    assert c3.completa
    gastos.ressarcimento(c3)
    assert chamadas == ["186576", "186680"]


def test_ressarcimento_pdf_com_mes_diferente_da_aba_nao_entra(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path)
    linhas = amostra("estadual_se_ressarcimento")["linhas"]
    fingir_pdfs(monkeypatch, c, {"ressarcimento-dos-deputados": amostra("estadual_se_ressarcimento")["html"]}, {"186576": linhas, "186680": linhas})
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO", 2026)
    gastos.ressarcimento(c)
    assert comum.coleta_lida(c, "verbas", 2026)["detalhes"]["pdfs"] == {"186576": 1}
    assert "a aba diz 2026-02" in capsys.readouterr().err and c.avisos
    assert comum.coleta_lida(c, "verbas", 2026).get("completa_em") is None


def test_ano_encerrado_nao_e_baixado_de_novo(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    c.gravar([comum.coleta_arquivo("verbas", 2023, "2024-01-02")])
    html = amostra("estadual_se_ressarcimento")["html"].replace(">2026<", ">2023<")
    chamadas = fingir_pdfs(monkeypatch, c, {"ressarcimento-dos-deputados": html}, {})
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO", 2023)
    gastos.ressarcimento(c)
    assert chamadas == [] and comum.coleta_lida(c, "verbas", 2023)["coletado_em"] == "2024-01-02"


def test_ressarcimento_e_folha_sem_pdf_na_pagina_levantam(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    fingir_pdfs(monkeypatch, c, {"ressarcimento-dos-deputados": "<html></html>", "subsidio-e-remuneracoes": "<html></html>"}, {})
    with pytest.raises(RuntimeError, match="nenhum PDF de ressarcimento"):
        gastos.ressarcimento(c)
    with pytest.raises(RuntimeError, match="nenhum PDF da folha"):
        gastos.folha(c)
    assert registros(c, "despesa") == []


def test_ressarcimento_sem_deputados_avisa_e_nao_baixa(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path, deputados=None)
    chamadas = fingir_pdfs(monkeypatch, c, {}, {})
    gastos.ressarcimento(c)
    gastos.folha(c)
    assert chamadas == [] and "sem deputados gravados" in capsys.readouterr().err


def test_folha_grava_remuneracao_e_gabinete_do_ultimo_pdf(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    linhas = amostra("estadual_se_folha")["linhas"]
    fevereiro = [l.replace("JANEIRO/2026", "FEVEREIRO/2026") for l in linhas]
    chamadas = fingir_pdfs(monkeypatch, c, {"subsidio-e-remuneracoes": amostra("estadual_se_folha")["html"]}, {"184481": linhas, "186255": fevereiro})
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO_FOLHA", 2026)
    gastos.folha(c)
    assert comum.coleta_lida(c, "remuneracao", 2026)["detalhes"]["pdfs"] == {"184481": 1, "186255": 2}
    despesas = registros(c, "despesa", 2026)
    assert all(d["tipo"] == "remuneracao" for d in despesas)
    assert sorted((d["parlamentar"], d["mes"]) for d in despesas) == [("545", 1), ("545", 2), ("574", 1), ("574", 2)]
    gab = comum.coleta_lida(c, "gabinete", None)
    assert gab["detalhes"]["pdf"] == "186255" and gab["detalhes"]["referencia"] == "2026-02" and len(registros(c, "servidor")) == 2
    assert {s["gabinete_de"] for s in registros(c, "servidor")} == {"548", "572"}
    c.marcar_completa()
    gastos.folha(proximo_dia(c, date(2026, 6, 2)))
    assert chamadas == ["184481", "186255"]


def test_folha_sem_gabinete_ligado_levanta_depois_de_gravar_a_remuneracao(tmp_path, monkeypatch):
    c = coletor(tmp_path, deputados=[{"id": "999", "nome": "Outro", "nomeCivil": "Outro"}])
    linhas = amostra("estadual_se_folha")["linhas"]
    fingir_pdfs(monkeypatch, c, {"subsidio-e-remuneracoes": amostra("estadual_se_folha")["html"]},
                {"184481": linhas, "186255": [l.replace("JANEIRO/2026", "FEVEREIRO/2026") for l in linhas]})
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO_FOLHA", 2026)
    with pytest.raises(RuntimeError, match="gabinete não lido"):
        gastos.folha(c)
    assert registros(c, "despesa", 2026) == [] and comum.coleta_lida(c, "remuneracao", 2026) is not None
    assert registros(c, "servidor") == []


def test_folha_pdf_sem_servidor_avisa_e_nao_entra(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path)
    fingir_pdfs(monkeypatch, c, {"subsidio-e-remuneracoes": amostra("estadual_se_folha")["html"]}, {"184481": ["JANEIRO/2026"], "186255": ["FEVEREIRO/2026"]})
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO_FOLHA", 2026)
    with pytest.raises(RuntimeError, match="gabinete não lido"):
        gastos.folha(c)
    assert "nenhum servidor lido da folha" in capsys.readouterr().err
    assert comum.coleta_lida(c, "remuneracao", 2026)["detalhes"]["pdfs"] == {}


ARQUIVOS = [{"ano": 2026, "mes": 1, "id": "a", "slug": "s"}, {"ano": 2026, "mes": 2, "id": "b", "slug": "s"}, {"ano": 2025, "mes": 3, "id": "z", "slug": "s"}]


def ler_fingido(falham=(), lidos=None):
    def ler(arquivo, linhas):
        if lidos is not None:
            lidos.append(arquivo["id"])
        if arquivo["id"] in falham:
            raise ValueError("pdf quebrado")
        return [{"idDeputado": "545", "mes": arquivo["mes"], "pdf": arquivo["id"], "categoria": "c", "valor": 1.0}]
    return ler


def test_pdfs_do_ano_erro_de_pdf_nao_entra_e_nao_marca_completa(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path)
    monkeypatch.setattr(gastos, "baixar_pdf", lambda c_, a: ["linha"])
    gastos.pdfs_do_ano(c, "verbas", "verba", 2026, ARQUIVOS, ler_fingido({"a"}))
    coleta = comum.coleta_lida(c, "verbas", 2026)
    assert coleta["detalhes"]["pdfs"] == {"b": 2} and coleta.get("completa_em") is None and [r["detalhes"]["pdf"] for r in registros(c, "despesa", 2026)] == ["b"]
    assert "verbas 2026-01 (PDF a): pdf quebrado" in capsys.readouterr().err


def test_pdfs_do_ano_prazo_esgotado_grava_o_lido_e_levanta(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    monkeypatch.setattr(gastos, "baixar_pdf", lambda c_, a: ["linha"])

    def ler(arquivo, linhas):
        if arquivo["id"] == "b":
            raise PrazoEsgotado("fim")
        return [{"idDeputado": "545", "mes": arquivo["mes"], "pdf": arquivo["id"], "categoria": "c", "valor": 1.0}]

    with pytest.raises(PrazoEsgotado):
        gastos.pdfs_do_ano(c, "verbas", "verba", 2026, ARQUIVOS, ler)
    coleta = comum.coleta_lida(c, "verbas", 2026)
    assert coleta["detalhes"]["pdfs"] == {"a": 1} and coleta.get("completa_em") is None


def test_pdfs_do_ano_completa_rele_so_os_meses_recentes(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    monkeypatch.setattr(gastos, "baixar_pdf", lambda c_, a: ["linha"])
    arquivos = ARQUIVOS[:2] + [{"ano": 2026, "mes": 5, "id": "c", "slug": "s"}]
    c.gravar([comum.coleta_arquivo("verbas", 2026, "2026-05-01", completa_em="2026-05-01", pdfs={"a": 1, "b": 2, "c": 5})])
    lidos = []
    assert c.completa
    gastos.pdfs_do_ano(c, "verbas", "verba", 2026, arquivos, ler_fingido(lidos=lidos))
    assert lidos == ["c"] and comum.coleta_lida(c, "verbas", 2026)["completa_em"] == "2026-06-01"
    c.marcar_completa()
    c2 = proximo_dia(c, date(2026, 6, 2))
    gastos.pdfs_do_ano(c2, "verbas", "verba", 2026, arquivos, ler_fingido(lidos=lidos))
    assert lidos == ["c"]
    gastos.pdfs_do_ano(c2, "verbas", "verba", 2026, arquivos, ler_fingido(lidos=lidos), forcar=("a",))
    assert lidos == ["c", "a"]


# ---------------------------------------------------------------- contratos do órgão

def test_contratos_por_ano_so_quando_a_pagina_mudou(tmp_path, monkeypatch):
    c = coletor(tmp_path, hoje=date(2026, 8, 1))
    html = amostra("estadual_se_contratos")["html"]
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO", 2026)
    monkeypatch.setattr(gastos, "buscar_pagina", lambda c_, slug: (html, "2026-07-13T10:00:00"))
    gastos.contratos_do_orgao(c)
    assert len(registros(c, "contrato", 2026)) == 3 and comum.coleta_lida(c, "orgao", 2026)["atualizacao"] == "2026-07-13T10:00:00"
    c.substituir("contrato", 2026, [])
    gastos.contratos_do_orgao(c)
    assert registros(c, "contrato", 2026) == []
    monkeypatch.setattr(gastos, "buscar_pagina", lambda c_, slug: (html, "2026-08-01T10:00:00"))
    gastos.contratos_do_orgao(c)
    assert len(registros(c, "contrato", 2026)) == 3


def test_contratos_pagina_sem_anos_levanta_e_ano_sem_item_avisa(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path, hoje=date(2026, 8, 1))
    monkeypatch.setattr(gastos, "buscar_pagina", lambda c_, slug: ("<html></html>", None))
    with pytest.raises(RuntimeError, match="sem anos"):
        gastos.contratos_do_orgao(c)
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO", 2026)
    monkeypatch.setattr(gastos, "buscar_pagina", lambda c_, slug: (CABECALHO_PAGINA, "2026-07-13T10:00:00"))
    gastos.contratos_do_orgao(c)
    assert "contratos 2026: nenhum item" in capsys.readouterr().err
    assert comum.coleta_lida(c, "orgao", 2026) is None


def test_contratos_ano_encerrado_nao_e_gravado(tmp_path, monkeypatch):
    c = coletor(tmp_path, hoje=date(2026, 8, 1))
    c.gravar([comum.coleta_arquivo("orgao", 2023, "2024-01-02")])
    html = amostra("estadual_se_contratos")["html"].replace(">2026<", ">2023<")
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO", 2023)
    monkeypatch.setattr(gastos, "buscar_pagina", lambda c_, slug: (html, "2026-07-13T10:00:00"))
    gastos.contratos_do_orgao(c)
    assert registros(c, "contrato", 2023) == []


# ---------------------------------------------------------------- PNCP

def test_pncp_por_ano_pula_encerrado_mantem_o_do_portal_e_o_arquivo(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path, hoje=date(2026, 8, 1))
    registro = amostra("estadual_se_pncp")["contratos"][0]
    mei = {**registro, "numeroControlePNCP": "13170840000144-2-999999/2026", "tipoPessoa": "PF", "niFornecedor": "11144477735",
           "nomeRazaoSocialFornecedor": "FULANO DE TAL 11144477735", "objetoContrato": "[LICITANET] - [LICITANET] - Caixas"}
    anos = []

    def registros_pncp(c_, recurso, cnpj, ano):
        anos.append((recurso, cnpj, ano))
        return [registro, mei] if ano == 2026 else []

    monkeypatch.setattr(gastos.pncp, "registros", registros_pncp)
    monkeypatch.setattr(gastos.pncp.time, "sleep", lambda x: None)
    c.gravar([comum.coleta_arquivo("pncp", 2023, "2024-01-02")])
    portal = comum.contrato({"tipo": "contrato", "idFonte": "x", "objeto": "Do portal", "arquivos": [], "fonte": comum.PAGINAS["contratos"][1]}, 2025)
    pncp_antigo = comum.contrato_pncp({"idFonte": "13170840000144-2-1/2025", "fornecedor": "Antigo", "fonte": gastos.pncp.SITE}, 2025)
    c.gravar([portal, pncp_antigo])
    gastos.contratos_no_pncp(c)
    assert anos == [("contratos", comum.CNPJ_ORGAO, a) for a in (2024, 2025, 2026)]
    assert "SE: contratos no PNCP 2025" in capsys.readouterr().err
    assert {r["fonte_id"] for r in registros(c, "contrato", 2025)} == {comum.F_CONTRATOS, comum.F_PNCP}
    do_ano = registros(c, "contrato", 2026)
    fulano = next(r for r in do_ano if (r["fornecedor"] or "").startswith("FULANO"))
    assert fulano["fornecedor"] == "FULANO DE TAL" and fulano.get("documento") is None and fulano["objeto"] == "Caixas"
    assert "11144477735" not in json.dumps(do_ano)
    assert comum.coleta_lida(c, "pncp", 2026)["coletado_em"] == "2026-08-01"
    assert gastos._conferir_pncp(amostra("estadual_se_pncp")) == ([], [])


# ---------------------------------------------------------------- execução

def test_etapa_que_falha_nao_derruba_as_outras(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path)
    chamadas = []

    def ressarcimento(c_):
        raise RuntimeError("fora do ar")

    monkeypatch.setattr(gastos, "ressarcimento", ressarcimento)
    monkeypatch.setattr(se.legislativo, "deputados", lambda c_: chamadas.append("deputados"))
    monkeypatch.setattr(gastos, "folha", lambda c_: chamadas.append("folha"))
    monkeypatch.setattr(gastos, "contratos_do_orgao", lambda c_: chamadas.append("contratos"))
    monkeypatch.setattr(gastos, "contratos_no_pncp", lambda c_: chamadas.append("pncp"))
    c.rodar()
    assert chamadas == ["deputados", "folha", "contratos", "pncp"]
    assert "estaduais-se: ressarcimento: fora do ar" in capsys.readouterr().err
    assert c.estado["etapas_falhas"] == ["ressarcimento"] and "completaEm" not in c.estado
