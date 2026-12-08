import io
import json
from datetime import date
from pathlib import Path

import pytest

from coleta.base import PrazoEsgotado
from coleta.estaduais import ms
from coleta.estaduais.ms import comum, gastos, legislativo

HOJE = date(2026, 11, 3)
FIX = Path(__file__).resolve().parent.parent / "fixtures" / "contratos"
DEPUTADOS = [
    {"id": "1", "nome": "Roberto Hashioka", "nomeCivil": "Roberto Hashioka Soler"},
    {"id": "2", "nome": "Coronel David", "nomeCivil": "Carlos Alberto David dos Santos"},
    {"id": "13", "nome": "Londres Machado", "nomeCivil": "Londres Machado"},
]
ARQUIVO_PDF = {"ano": 2026, "mes": 9, "id": "abc", "url": "https://x/uploads/abc.pdf"}


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, hoje=HOJE, deputados=DEPUTADOS):
    c = ms.Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    if deputados:
        c.gravar([comum.parlamentar(d, n) for n, d in enumerate(deputados)])
    return c


def registros(c, entidade, ano=None):
    return list(c.armazem.ler(c.CHAVE, entidade, ano))


def portal(monkeypatch, modulo, paginas):
    chamadas = []

    def pasta_do_portal(c, pasta):
        chamadas.append(str(pasta))
        valor = paginas[str(pasta)]
        if isinstance(valor, Exception):
            raise valor
        pastas, arquivos = valor
        return list(pastas), list(arquivos)

    monkeypatch.setattr(modulo, "pasta_do_portal", pasta_do_portal)
    return chamadas


def test_contratos_registrados():
    assert [d["nome"] for d in ms.Coletor.CONTRATOS] == ["estadual_ms_ceap", "estadual_ms_diarias", "estadual_ms_pauta", "estadual_ms_ordem_do_dia",
                                                         "estadual_ms_portal", "estadual_ms_folha"]
    for d in ms.Coletor.CONTRATOS:
        falhas, _ = d["html"](amostra(d["nome"]))
        assert falhas == [], d["nome"]


def test_linhas_csv_pula_metadados():
    linhas = comum.linhas_csv(amostra("estadual_ms_ceap")["csv"], "DEPUTADO")
    assert linhas and linhas[0]["DEPUTADO"] == "DEP. HASHIOKA" and "VALOR (R$)" in linhas[0]


def test_itens_ceap(tmp_path):
    linhas = comum.linhas_csv(amostra("estadual_ms_ceap")["csv"], "DEPUTADO")
    ligacao = coletor(tmp_path).ligar(sorted({linha["DEPUTADO"] for linha in linhas}), DEPUTADOS)
    itens, sem_par = gastos.itens_ceap(linhas, ligacao, "http://pagina")
    assert itens[0]["idDeputado"] == "1" and itens[0]["mes"] == 1 and itens[0]["valor"] == 99.9
    assert itens[0]["cnpj"] == "16551514000175" and itens[0]["emissao"] == "2026-01-10"
    assert itens[0]["fonte"].startswith("http://www.transparencia.al.ms.gov.br/arquivo/") and itens[0]["fonte"].endswith(".pdf")
    assert sem_par == set()


def test_ceap_sem_par_e_sem_comprovante():
    itens, sem_par = gastos.itens_ceap([{"DEPUTADO": "Dep. Fulano", "VALOR (R$)": "R$ 1,00"},
                                        {"DEPUTADO": "DEP. HASHIOKA", "MES": "Março", "VALOR (R$)": "R$ 1.000,50", "COMPROVANTE": ""}],
                                       {"DEP. HASHIOKA": "1"}, "http://pagina")
    assert sem_par == {"Fulano"}
    assert itens == [{"idDeputado": "1", "mes": 3, "categoria": None, "fornecedor": None, "cnpj": None, "valor": 1000.5, "documento": None, "emissao": None,
                      "fonte": "http://pagina"}]


def test_diarias_sem_despesa_e_emissao_iso():
    assert gastos.linhas_diarias(amostra("estadual_ms_diarias")["csv"]) == []
    texto = "Mês;Ano;Informação\nJaneiro;2024;Viagem a Brasília\nFevereiro;2024;\"Não houve despesa com a concessão de diárias nesse período.\"\n"
    assert [linha["MES"] for linha in gastos.linhas_diarias(texto)] == ["Janeiro"]
    assert gastos.emissao_iso("10/01/2026") == "2026-01-10" and gastos.emissao_iso("") is None


CABECALHO_CEAP = "Deputado;Ano;Mes;Categoria;CPF/CNPJ;Fornecedor;Documento;Emissao;\"Valor (R$)\";Comprovante\n"


def csv_ceap(ano, linhas=True):
    texto = f"\"Portal\"\n\n{CABECALHO_CEAP}"
    if linhas:
        texto += f"\"DEP. HASHIOKA\";{ano};Janeiro;Software;16.551.514/0001-75;Provedor Ltda;BOL-1;10/01/{ano};\"R$ 99,90\";http://x/{ano}.pdf\n"
        texto += f"\"Dep. Fulano\";{ano};Janeiro;Software;;Outro Ltda;BOL-2;11/01/{ano};\"R$ 1,00\";\n"
    return texto.encode("utf-8")


def test_verbas_pulam_ano_passado_gravado_e_avisam_sem_par(monkeypatch, tmp_path):
    c = coletor(tmp_path)
    monkeypatch.setattr(gastos, "ANO_INICIAL", 2025)
    comum.guardar(c, "verbas", 2025, {"coletadoEm": "2025-12-31", "fonte": comum.CEAP_PAGINA, "itens": []})
    pedidos = []
    c.baixar = lambda url, **kw: pedidos.append(url) or csv_ceap(2026)
    gastos.verbas(c)
    assert pedidos == [comum.CEAP_CSV.format(ano=2026)]
    gravado = comum.conteudo(c.armazem, "verbas", 2026)
    assert gravado["coletadoEm"] == "2026-11-03" and gravado["fonte"] == comum.CEAP_PAGINA and len(gravado["itens"]) == 1
    assert gravado["itens"][0]["idDeputado"] == "1" and gravado["itens"][0]["mes"] == 1 and gravado["itens"][0]["valor"] == 99.9
    assert gravado["itens"][0]["fonte"] == "http://x/2026.pdf"
    assert comum.conteudo(c.armazem, "verbas", 2025)["itens"] == []
    assert any("CEAP sem deputado eleito em 2022 (1): ['Fulano']" in a for a in c.avisos)
    (r,) = registros(c, "despesa", 2026)
    assert (r["tipo"], r["casa"], r["parlamentar"], r["ano"], r["documento"], r["data"], r["fonte_id"]) == (
        "verba", "alems", "1", 2026, "16551514000175", "2026-01-10", "estaduais-ms.ms_transparencia")


def test_verbas_ano_passado_sem_itens_nao_grava_e_atual_vazio_grava(monkeypatch, tmp_path):
    c = coletor(tmp_path)
    monkeypatch.setattr(gastos, "ANO_INICIAL", 2025)
    c.baixar = lambda url, **kw: csv_ceap(0, linhas=False)
    gastos.verbas(c)
    assert comum.conteudo(c.armazem, "verbas", 2025) is None
    assert comum.conteudo(c.armazem, "verbas", 2026)["itens"] == []
    assert c.avisos == []


def test_verbas_erro_de_download_propaga_sem_gravar(monkeypatch, tmp_path):
    c = coletor(tmp_path)
    monkeypatch.setattr(gastos, "ANO_INICIAL", 2026)

    def baixar(url, **kw):
        raise PrazoEsgotado("prazo de coleta esgotado")

    c.baixar = baixar
    with pytest.raises(PrazoEsgotado):
        gastos.verbas(c)
    assert c.armazem.anos(c.CHAVE, "despesa") == [] and c.armazem.anos(c.CHAVE, "coleta_arquivo") == []


def test_verbas_preservam_a_remuneracao_do_mesmo_ano(monkeypatch, tmp_path):
    c = coletor(tmp_path)
    monkeypatch.setattr(gastos, "ANO_INICIAL", 2026)
    item = {"idDeputado": "13", "mes": 9, "bruto": 10.0, "liquido": 8.0, "componentes": {"descontos": 2.0}, "matricula": "01-1", "pdf": "abc", "fonte": "https://x/abc.pdf"}
    comum.guardar(c, "remuneracao", 2026, {"coletadoEm": "2026-11-01", "completaEm": None, "fonte": "f", "pdfs": {"abc": 9}, "itens": [item]})
    c.baixar = lambda url, **kw: csv_ceap(2026)
    gastos.verbas(c)
    assert sorted(r["tipo"] for r in registros(c, "despesa", 2026)) == ["remuneracao", "verba"]
    assert comum.conteudo(c.armazem, "remuneracao", 2026)["itens"] == [item]


def test_diarias_so_contam_e_avisam_quando_ha_dados(tmp_path, capsys):
    c = coletor(tmp_path)
    sem_despesa = "Mês;Ano;Informação\nJaneiro;2026;\"Não houve despesa\"\n"
    com_despesa = "Mês;Ano;Informação\nJaneiro;2026;Viagem a Brasília\nFevereiro;2026;Viagem a Corumbá\n"
    pedidos = []
    c.baixar = lambda url, **kw: pedidos.append(url) or (com_despesa if "ano=2026" in url else sem_despesa).encode("utf-8")
    gastos.diarias(c)
    assert pedidos == [comum.DIARIAS_CSV.format(ano=2025), comum.DIARIAS_CSV.format(ano=2026)]
    saida = capsys.readouterr()
    assert "MS: diárias 2025: 0 lançamentos (portal: sem despesa)" in saida.out and "MS: diárias 2026: 2 lançamentos" in saida.out
    assert any("diárias 2026 têm 2 linhas" in a for a in c.avisos) and not any("2025 têm" in a for a in c.avisos)


def linhas_folha():
    return amostra("estadual_ms_folha")["texto"].split("\n")


def test_folha_do_pdf_fecha_a_conta():
    referencia, folha, deputados = gastos.folha_do_pdf(linhas_folha())
    assert referencia == (2026, 9) and folha == "Deputado Estadual"
    assert [d["ok"] for d in deputados] == [True, True, True]
    primeiro = deputados[0]
    assert primeiro["nome"] == "LONDRES MACHADO" and primeiro["matricula"] == "01-000150"
    assert primeiro["creditos"] == {"SUBSÍDIO": 34774.64, "PLANO DE ASSIST. MEDICO-SOCIAL": 13425.82}
    assert primeiro["debitos"]["INSS"] == 988.09 and primeiro["totalDebito"] == 9492.39 and primeiro["liquido"] == 38708.07


def test_folha_conta_que_nao_fecha_nao_vira_dado():
    texto = amostra("estadual_ms_folha")["texto"].replace("38.708,07", "38.708,00").split("\n")
    _, _, deputados = gastos.folha_do_pdf(texto)
    assert [d["ok"] for d in deputados] == [False, False, True]


def test_folha_com_subtotal_partido_em_duas_linhas():
    linhas = ["Referência : Junho/2024   Folha : Deputado Estadual", "ZECA TESTE" + " " * 60 + "01-000999", "",
              "    Evento" + " " * 40 + "Crédito" + " " * 20 + "Débito",
              "    SUBSÍDIO" + " " * 40 + "100,00", "    INSS" + " " * 70 + "10,00",
              "    FAP/UNALE - 35ª CHAMADA DO" + " " * 50 + "5,00", "    FAP  Sub Total >>>" + " " * 60 + "85,00",
              " " * 50 + "100,00" + " " * 21 + "15,00"]
    referencia, _, deputados = gastos.folha_do_pdf(linhas)
    assert referencia == (2024, 6) and deputados[0]["ok"] and "FAP/UNALE - 35ª CHAMADA DO FAP" in deputados[0]["debitos"]


def test_itens_remuneracao_liga_pelo_nome(tmp_path):
    _, _, pdf = gastos.folha_do_pdf(linhas_folha())
    itens = gastos.itens_remuneracao(coletor(tmp_path), pdf, {"mes": 9, "id": "abc", "url": "https://x/uploads/abc.pdf"}, DEPUTADOS)
    assert [i["idDeputado"] for i in itens] == ["13"]
    assert itens[0]["bruto"] == 48200.46 and itens[0]["liquido"] == 38708.07 and itens[0]["fonte"] == "https://x/uploads/abc.pdf"
    assert itens[0]["componentes"]["Subsídio"] == 34774.64 and itens[0]["componentes"]["descontos"] == 9492.39


def test_ler_pasta_do_portal():
    anos, meses = amostra("estadual_ms_portal")["anos"], amostra("estadual_ms_portal")["meses"]
    assert comum.ler_pasta(anos)[0][:2] == [("1202", "2020"), ("1302", "2021")]
    assert comum.ler_pasta(meses)[1][0] == ("Setembro", "https://www.transparencia.al.ms.gov.br/uploads/0971a140a253946b7edbb77d3bec3fd5.pdf")
    assert comum.ler_pasta("<html></html>") == ([], [])
    assert comum.ler_pasta("<tbody><tr><td><a href=\"https://x/uploads/a.pdf\">a</a></td></tr></tbody>") == ([], [])


def test_pasta_do_ano_pdf_arquivo_e_id_do_pdf(monkeypatch):
    portal(monkeypatch, comum, {str(comum.ATAS_SESSAO): ([("1202", "2020"), ("1500", " 2026 ")], [])})
    assert comum.pasta_do_ano(None, comum.ATAS_SESSAO, 2026) == "1500" and comum.pasta_do_ano(None, comum.ATAS_SESSAO, 2031) is None
    assert comum.pdf_arquivo("Titulo", "https://x/uploads/abc.pdf") == {"nome": "Titulo", "url": "https://x/uploads/abc.pdf", "data": None}
    assert comum.id_do_pdf("https://x/uploads/abc.pdf") == "abc"


def test_pdfs_sob_profundidade_e_pasta_vazia(monkeypatch):
    chamadas = portal(monkeypatch, comum, {"raiz": ([("sub", "Sub")], [("A", "u/a.pdf")]), "sub": ([("fundo", "Fundo")], [("B", "u/b.pdf")]),
                                           "fundo": ([], [("C", "u/c.pdf")]), "vazia": ([], [])})
    assert comum.pdfs_sob(None, "raiz", 0) == [("A", "u/a.pdf")]
    assert chamadas == ["raiz"]
    assert comum.pdfs_sob(None, "raiz", 1) == [("A", "u/a.pdf"), ("B", "u/b.pdf")]
    assert comum.pdfs_sob(None, "raiz", 2) == [("A", "u/a.pdf"), ("B", "u/b.pdf"), ("C", "u/c.pdf")]
    assert comum.pdfs_sob(None, "vazia") == []


def test_arquivos_da_folha_ordena_por_mes_e_ignora_titulo_sem_mes(monkeypatch):
    paginas = {str(comum.REMUNERACAO): ([("1302", "2025"), ("1500", "2026")], []),
               "1500": ([], [("Setembro", "https://x/uploads/b.pdf"), ("Janeiro", "https://x/uploads/z.pdf"),
                             ("Janeiro", "https://x/uploads/a.pdf"), ("Resumo", "https://x/uploads/c.pdf")])}
    portal(monkeypatch, comum, paginas)
    portal(monkeypatch, gastos, paginas)
    assert gastos.arquivos_da_folha(None, 2026) == [
        {"ano": 2026, "mes": 1, "id": "a", "url": "https://x/uploads/a.pdf"}, {"ano": 2026, "mes": 1, "id": "z", "url": "https://x/uploads/z.pdf"},
        {"ano": 2026, "mes": 9, "id": "b", "url": "https://x/uploads/b.pdf"}]
    assert gastos.arquivos_da_folha(None, 2031) == []


def test_texto_do_pdf_le_paginas_e_rejeita_arquivo_invalido():
    pypdf = pytest.importorskip("pypdf")
    escritor = pypdf.PdfWriter()
    escritor.add_blank_page(width=200, height=200)
    saida = io.BytesIO()
    escritor.write(saida)
    assert gastos.texto_do_pdf(saida.getvalue()) == [""]
    with pytest.raises(Exception):
        gastos.texto_do_pdf(b"isto nao e um pdf")


def configurar_folha(monkeypatch, c, ano_inicial=2026):
    monkeypatch.setattr(gastos, "ANO_INICIAL", ano_inicial)
    monkeypatch.setattr(gastos, "texto_do_pdf", lambda conteudo: linhas_folha())
    lidos = []
    c.baixar = lambda url, **kw: lidos.append(url) or b""
    return lidos


def test_remuneracao_so_le_pdf_novo(monkeypatch, tmp_path):
    c = coletor(tmp_path, hoje=date(2026, 11, 2))
    lidos = configurar_folha(monkeypatch, c)
    monkeypatch.setattr(gastos, "arquivos_da_folha", lambda c_, ano: [ARQUIVO_PDF])
    gastos.remuneracao(c)
    dados = comum.conteudo(c.armazem, "remuneracao", 2026)
    assert dados["pdfs"] == {"abc": 9} and [i["idDeputado"] for i in dados["itens"]] == ["13"]
    (r,) = [r for r in registros(c, "despesa", 2026) if r["tipo"] == "remuneracao"]
    assert (r["parlamentar"], r["mes"], r["valor"], r["detalhes"]["liquido"], r["id_fonte"], r["casa"]) == ("13", 9, 48200.46, 38708.07, "abc|13", "alems")
    gastos.remuneracao(c)
    assert lidos == ["https://x/uploads/abc.pdf"]


def test_remuneracao_ano_encerrado_nao_e_relido_e_sem_pdf_avisa(monkeypatch, tmp_path):
    c = coletor(tmp_path)
    configurar_folha(monkeypatch, c, 2024)
    comum.guardar(c, "remuneracao", 2024, {"coletadoEm": "2025-01-01", "completaEm": "2025-01-01", "fonte": "f", "pdfs": {}, "itens": []})
    anos = []
    monkeypatch.setattr(gastos, "arquivos_da_folha", lambda c_, ano: anos.append(ano) or [])
    gastos.remuneracao(c)
    assert anos == [2025, 2026]
    assert any("remuneração 2025: nenhum PDF mensal" in a for a in c.avisos) and any("remuneração 2026: nenhum PDF mensal" in a for a in c.avisos)
    assert c.armazem.anos(c.CHAVE, "coleta_arquivo") == [2024]


def test_remuneracao_pdf_de_outro_mes_vira_falha_sem_dado(monkeypatch, tmp_path):
    c = coletor(tmp_path)
    lidos = configurar_folha(monkeypatch, c)
    monkeypatch.setattr(gastos, "arquivos_da_folha", lambda c_, ano: [{**ARQUIVO_PDF, "mes": 8}])
    gastos.remuneracao(c)
    dados = comum.conteudo(c.armazem, "remuneracao", 2026)
    assert lidos == ["https://x/uploads/abc.pdf"] and dados["pdfs"] == {} and dados["itens"] == [] and dados["completaEm"] is None
    assert any("PDF abc" in a for a in c.avisos) and any(a.startswith("estaduais-ms:") for a in c.avisos)


def test_remuneracao_prazo_esgotado_grava_e_propaga(monkeypatch, tmp_path):
    c = coletor(tmp_path)
    configurar_folha(monkeypatch, c)
    monkeypatch.setattr(gastos, "arquivos_da_folha", lambda c_, ano: [ARQUIVO_PDF])

    def baixar(url, **kw):
        raise PrazoEsgotado("prazo de coleta esgotado")

    c.baixar = baixar
    with pytest.raises(PrazoEsgotado):
        gastos.remuneracao(c)
    dados = comum.conteudo(c.armazem, "remuneracao", 2026)
    assert dados["pdfs"] == {} and dados["completaEm"] is None


def test_remuneracao_rele_mes_recente_so_na_completa_velha(monkeypatch, tmp_path):
    c = coletor(tmp_path)
    lidos = configurar_folha(monkeypatch, c)
    monkeypatch.setattr(gastos, "texto_do_pdf", lambda conteudo: [linha.replace("Setembro", "Outubro") for linha in linhas_folha()])
    monkeypatch.setattr(gastos, "arquivos_da_folha", lambda c_, ano: [{**ARQUIVO_PDF, "mes": 10}])
    guardado = {"coletadoEm": "2026-10-01", "completaEm": "2026-10-01", "fonte": "f", "pdfs": {"abc": 10},
                "itens": [{"mes": 10, "idDeputado": "13", "pdf": "abc", "bruto": 1.0, "liquido": 1.0, "componentes": {}, "matricula": "01-1", "fonte": "https://x/uploads/abc.pdf"}]}
    comum.guardar(c, "remuneracao", 2026, guardado)
    assert c.completa
    gastos.remuneracao(c)
    dados = comum.conteudo(c.armazem, "remuneracao", 2026)
    assert lidos == ["https://x/uploads/abc.pdf"] and dados["completaEm"] == "2026-11-03" and len(dados["itens"]) == 1
    assert dados["itens"][0]["bruto"] == 48200.46 and dados["itens"][0]["mes"] == 10
    assert any("2 de 3 deputados do PDF ficaram de fora" in a for a in c.avisos)
    comum.guardar(c, "remuneracao", 2026, {**guardado, "completaEm": "2026-11-01"})
    c.completa = False
    antes = comum.conteudo(c.armazem, "remuneracao", 2026)
    gastos.remuneracao(c)
    assert lidos == ["https://x/uploads/abc.pdf"] and comum.conteudo(c.armazem, "remuneracao", 2026) == antes


def test_contrato_so_com_documento_de_contrato():
    docs = [("01 - ETP - INEX 001-2026", "https://x/uploads/a.pdf"), ("03 - CONTRATO ADMINISTRATIVO Nº 004-2026", "https://x/uploads/b.pdf")]
    iid, item = gastos.item_contrato("Inexigibilidade", 2026, "001", "5293", docs)
    assert iid.startswith("ctr_") and item["tipo"] == "contrato" and item["numero"] == "001/2026" and item["fornecedor"] is None and item["cnpj"] is None
    assert item["arquivos"][1]["url"] == "https://x/uploads/b.pdf" and item["fonte"].endswith("/gerdocumento/5293")
    assert gastos.item_contrato("Inexigibilidade", 2026, "002", "5294", docs[:1] + [("MINUTA DE CONTRATO", "https://x/uploads/c.pdf")]) is None
    assert gastos.item_contrato("Pregão", 2026, "001", "5307", docs[:1]) is None


def test_ata_de_adesao():
    iid, adesao = gastos.item_ata_adesao(2026, "Atas de Adesão 2026", "https://x/uploads/022f.pdf", "5325")
    assert iid.startswith("ctr_") and adesao["tipo"] == "ata_adesao" and adesao["cnpj"] is None


def configurar_orgao(monkeypatch, pdfs, pastas_ano):
    monkeypatch.setattr(gastos, "ANO_INICIAL", 2024)
    monkeypatch.setattr(gastos, "MODALIDADES", {"Dispensa": 1231, "Pregão": 1232})
    chamadas = {"ano": [], "pdfs": []}

    def pasta_do_ano(c, raiz, ano):
        chamadas["ano"].append((raiz, ano))
        return pastas_ano.get((raiz, ano))

    def pdfs_sob(c, pasta, profundidade=1):
        chamadas["pdfs"].append((pasta, profundidade))
        valor = pdfs[pasta]
        if isinstance(valor, Exception):
            raise valor
        return list(valor)

    monkeypatch.setattr(gastos, "pasta_do_ano", pasta_do_ano)
    monkeypatch.setattr(gastos, "pdfs_sob", pdfs_sob)
    return chamadas


PASTAS_ORGAO = {(1231, 2026): "A1", (comum.ATAS_ADESAO, 2026): "AD"}


def test_orgao_grava_contratos_e_atas_de_adesao_e_respeita_vistos(monkeypatch, tmp_path):
    c = coletor(tmp_path)
    comum.guardar(c, "orgao", 2024, {"coletadoEm": "2025-01-01", "fonte": "f", "vistos": {}, "itens": {}})
    velho_id, velho = gastos.item_contrato("Pregão", 2026, "000", "p0", [("CONTRATO Nº 0", "https://x/uploads/c0.pdf")])
    comum.guardar(c, "orgao", 2026, {"coletadoEm": "2026-11-02", "fonte": "f", "vistos": {"p3": "2026-11-02", "p4": "2026-09-01"}, "itens": {velho_id: velho}})
    pdfs = {"p1": [("03 - CONTRATO Nº 1", "https://x/uploads/c1.pdf")], "p2": [("ETP", "https://x/uploads/e2.pdf")],
            "p4": [("CONTRATO Nº 4", "https://x/uploads/c4.pdf")], "AD": [("Ata de Adesão 1", "https://x/uploads/ad1.pdf")]}
    chamadas = configurar_orgao(monkeypatch, pdfs, PASTAS_ORGAO)
    portal(monkeypatch, gastos, {"A1": ([("p1", "001"), ("p2", "002"), ("p3", "003"), ("p4", "004")], [])})
    gastos.orgao(c)
    assert (1231, 2024) not in chamadas["ano"] and (1231, 2025) in chamadas["ano"] and (1232, 2026) in chamadas["ano"]
    assert chamadas["pdfs"] == [("p1", 0), ("p2", 0), ("p4", 0), ("AD", 1)]
    gravado = comum.conteudo(c.armazem, "orgao", 2026)
    assert gravado["coletadoEm"] == "2026-11-03" and gravado["fonte"] == comum.PORTAL.format(52)
    assert gravado["vistos"] == {"p1": "2026-11-03", "p2": "2026-11-03", "p3": "2026-11-02", "p4": "2026-11-03"}
    assert sorted(i["tipo"] for i in gravado["itens"].values()) == ["ata_adesao", "contrato", "contrato", "contrato"]
    assert {i["numero"] for i in gravado["itens"].values() if i.get("modalidade") == "Dispensa"} == {"001/2026", "004/2026"}
    assert c.armazem.anos(c.CHAVE, "contrato") == [2026]
    assert sorted(r["tipo"] for r in registros(c, "contrato", 2026)) == ["ata", "contrato", "contrato", "contrato"]


def test_orgao_segunda_rodada_no_mesmo_dia_so_le_adesao(monkeypatch, tmp_path):
    c = coletor(tmp_path)
    chamadas = configurar_orgao(monkeypatch, {"p1": [("CONTRATO Nº 1", "https://x/uploads/c1.pdf")], "AD": []}, PASTAS_ORGAO)
    portal(monkeypatch, gastos, {"A1": ([("p1", "001")], [])})
    gastos.orgao(c)
    chamadas["pdfs"].clear()
    gastos.orgao(c)
    assert chamadas["pdfs"] == [("AD", 1)]


def test_orgao_erro_no_meio_grava_o_lido_e_propaga(monkeypatch, tmp_path):
    c = coletor(tmp_path)
    configurar_orgao(monkeypatch, {"p1": [("CONTRATO Nº 1", "https://x/uploads/c1.pdf")], "p2": RuntimeError("pdf quebrado")}, PASTAS_ORGAO)
    portal(monkeypatch, gastos, {"A1": ([("p1", "001"), ("p2", "002")], [])})
    with pytest.raises(RuntimeError, match="pdf quebrado"):
        gastos.orgao(c)
    gravado = comum.conteudo(c.armazem, "orgao", 2026)
    assert len(gravado["itens"]) == 1 and list(gravado["vistos"]) == ["p1"]


def test_regras_da_verba_como_link(monkeypatch, tmp_path):
    c = coletor(tmp_path)
    portal(monkeypatch, gastos, {str(comum.REGRAS_PASTA): ([], [("ATO 52-2019 - MESA DIRETORA - CEAP", "https://x/uploads/ato.pdf")])})
    gastos.regras(c)
    (r,) = registros(c, "regra_ressarcimento")
    regra = comum.item_regra(r)
    assert regra["url"] == "https://x/uploads/ato.pdf" and [d["url"] for d in regra["documentos"]] == [comum.CEAP_PAGINA, "https://x/uploads/ato.pdf"]
    assert regra["fonte"] == comum.PORTAL.format(comum.REGRAS_PASTA)


def test_regras_sem_ato_levanta_e_mantem_o_anterior(monkeypatch, tmp_path):
    c = coletor(tmp_path)
    c.substituir("regra_ressarcimento", None, [comum.regra({"url": "u", "ano": 1, "titulo": "t", "fonte": "f", "documentos": []})])
    portal(monkeypatch, gastos, {str(comum.REGRAS_PASTA): ([], [])})
    with pytest.raises(RuntimeError, match="nenhum ato da CEAP"):
        gastos.regras(c)
    assert comum.item_regra(registros(c, "regra_ressarcimento")[0])["ano"] == 1


def test_decodificar():
    assert comum.decodificar("ação".encode("utf-8")) == "ação"
    assert comum.decodificar("ação".encode("cp1252")) == "ação"


ETAPAS = [("legislativo", "deputados"), ("gastos", "verbas"), ("gastos", "diarias"), ("legislativo", "pautas"), ("legislativo", "atas"), ("gastos", "remuneracao"),
          ("gastos", "orgao"), ("gastos", "regras")]


def test_rodar_executa_as_etapas_na_ordem_e_isola_o_erro(monkeypatch, tmp_path):
    c = coletor(tmp_path, deputados=None)
    chamadas = []
    for modulo, nome in ETAPAS:
        def etapa(c_, nome=nome):
            chamadas.append(nome)
            if nome == "pautas":
                raise RuntimeError("pauta fora")

        monkeypatch.setattr({"legislativo": legislativo, "gastos": gastos}[modulo], nome, etapa)
    c.rodar()
    assert chamadas == [nome for _, nome in ETAPAS]
    assert "estaduais-ms: pautas: pauta fora" in c.avisos and c.estado["etapas_falhas"] == ["pautas"]
    assert "completaEm" not in c.estado


def test_rodar_sem_falha_marca_a_leitura_completa(monkeypatch, tmp_path):
    c = coletor(tmp_path, deputados=None)
    for modulo, nome in ETAPAS:
        monkeypatch.setattr({"legislativo": legislativo, "gastos": gastos}[modulo], nome, lambda c_: None)
    c.avisar("MS: aviso de dado, que não conta")
    c.rodar()
    assert c.estado["completaEm"] == "2026-11-03"
