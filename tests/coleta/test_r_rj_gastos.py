import io
import json
import zipfile
from datetime import date

import pytest
import requests

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais.rj import Coletor, comum, gastos
from nucleo import ids
from nucleo.armazem import Armazem

HOJE = date(2026, 11, 2)
AMOSTRAS = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"
DEPUTADOS = [{"id": "1", "nome": "Alan Lopes", "nomeCivil": "Alan Lopes Santana"}, {"id": "2", "nome": "Tia Ju", "nomeCivil": "Julia Silva"}]
CABECALHO_EMENDAS = {"A": "Emenda", "B": "Autor", "D": "Valor", "M": "Objeto"}


class Resp:
    def __init__(self, conteudo: bytes):
        self.content = conteudo


def amostra(nome):
    return json.loads((AMOSTRAS / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, rotas=(), deputados=DEPUTADOS, hoje=HOJE, completa=False):
    c = Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    c.completa = completa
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


def xlsx(linhas, aba="Impositivas"):
    strings, celulas = [], []
    for i, linha in enumerate(linhas, 1):
        cs = ""
        for col, v in linha.items():
            strings.append(v)
            cs += f'<c r="{col}{i}" t="s"><v>{len(strings) - 1}</v></c>'
        celulas.append(f'<row r="{i}">{cs}</row>')
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{ns}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                                      f'<sheets><sheet name="{aba}" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                                 '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{ns}"><sheetData>{"".join(celulas)}</sheetData></worksheet>')
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{ns}">' + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
    return buf.getvalue()


def pagina_de_emendas(*anos):
    return "".join(f'<div id="collapse-{ano}"><a href="/download-spic?file=ano{ano}"><i><span>excel</span></i></a></div>' for ano in anos)


def pagina_relatorio(*anos):
    return "".join(f'<div id="collapse-{a}"><div class="row linha-mes"><div class="mes-label">Contratos</div>'
                   f'<a href="/download-spic?file={a}">PDF</a></div></div>' for a in anos)


def linha_contrato(numero, valor, cnpj="10479861000158", objeto="LOCAÇÃO DE VEÍCULOS"):
    return (f"{numero} Despesa {objeto} ASSEMBLEIA LEGISLATIVA 00 - Pregão Presencial {cnpj} - SERV-RIO SERVICOS \n"
            f"LTDA Em Vigor R$ {valor}\n")


def test_coletor_registra_contratos_e_etapas_de_gastos():
    c = Coletor(base=None, registro={})
    assert [nome for nome, _ in c.etapas()][-3:] == ["emendas", "contratos e atas de registro", "normas"]
    for d in c.CONTRATOS[-2:]:
        falhas, _ = d["html"](amostra(d["nome"]))
        assert falhas == [], d["nome"]
    assert [d["nome"] for d in c.CONTRATOS][-2:] == ["estadual_rj_emendas", "estadual_rj_orgao"]


def test_ler_xlsx_por_aba():
    abas = gastos.xlsx_abas(xlsx([{"A": "Emenda", "B": "Autor"}, {"A": "7", "B": "Alan Lopes"}]))
    assert abas == {"Impositivas": [{"A": "Emenda", "B": "Autor"}, {"A": "7", "B": "Alan Lopes"}]}


def test_links_emendas_e_itens_do_contrato(tmp_path):
    a = amostra("estadual_rj_emendas")
    links = gastos.links_emendas(a["pagina"])
    assert 2026 in links and links[2026].startswith(comum.TRANSPARENCIA + "/download-spic?file=")
    registros = gastos.emendas_da_aba(a["linhas"])
    assert [r["autor"] for r in registros] == ["Alan Lopes", "Alan Lopes"]
    itens = gastos.itens_emendas(coletor(tmp_path), registros, DEPUTADOS, comum.EMENDAS_URL, 2026)
    assert len(itens) == 2 and itens[0]["idDeputado"] == "1" and itens[0]["valor"] == 950367.0 and itens[0]["fonte"] == comum.EMENDAS_URL


def test_coletar_emendas_pula_ano_encerrado_e_grava_os_demais(tmp_path):
    c = coletor(tmp_path, [("report/121", pagina_de_emendas(2023, 2026)),
                           ("file=ano2026", xlsx([CABECALHO_EMENDAS, {"A": "1", "B": "Alan Lopes", "D": "1000", "M": "Obra"},
                                                  {"A": "2", "B": "Desconhecido", "D": "5", "M": "Outra"}])),
                           ("file=ano2023", xlsx([CABECALHO_EMENDAS, {"A": "9", "B": "Tia Ju", "D": "7", "M": "Antiga"}]))])
    c.gravar([comum.coleta_arquivo(comum.F_TRANSPARENCIA, "emendas", 2023, "2026-10-01")])
    gastos.coletar_emendas(c)
    assert not any("ano2023" in u for u in c.pedidos)
    assert lidos(c, "emenda", 2023) == []
    emenda, = lidos(c, "emenda", 2026)
    assert (emenda["autor"], emenda["numero"], emenda["id_fonte"], emenda["url"]) == ("1", "1", "1|1", comum.EMENDAS_URL)
    assert emenda["detalhes"] == {"ordem": 0, "objeto": "Obra", "orgao": None, "beneficiario": None, "valor": 1000.0}
    assert comum.coletado_em(c.armazem, "emendas", 2026) == "2026-11-02"


def test_coletar_emendas_completa_le_o_ano_encerrado_de_novo(tmp_path):
    c = coletor(tmp_path, [("report/121", pagina_de_emendas(2023)), ("file=ano2023", xlsx([CABECALHO_EMENDAS, {"A": "9", "B": "Tia Ju", "D": "7", "M": "Antiga"}]))],
                completa=True)
    c.gravar([comum.coleta_arquivo(comum.F_TRANSPARENCIA, "emendas", 2023, "2026-10-01")])
    gastos.coletar_emendas(c)
    assert [r["numero"] for r in lidos(c, "emenda", 2023)] == ["9"]


def test_coletar_emendas_planilha_sem_aba_impositivas_marca_o_ano_lido(tmp_path):
    c = coletor(tmp_path, [("report/121", pagina_de_emendas(2026)), ("file=ano2026", xlsx([{"A": "x"}], aba="Outra"))])
    gastos.coletar_emendas(c)
    assert lidos(c, "emenda", 2026) == [] and comum.arquivo_gravado(c, "emendas", 2026)


def test_coletar_emendas_erro_http_nao_grava(tmp_path):
    c = coletor(tmp_path, [("report/121", requests.HTTPError("503"))])
    with pytest.raises(requests.HTTPError):
        gastos.coletar_emendas(c)
    assert lidos(c, "emenda") == [] and lidos(c, "coleta_arquivo") == []


def test_emenda_repetida_na_planilha_ganha_id_proprio(tmp_path):
    itens = [{"idDeputado": "1", "ano": 2026, "numero": "5", "fonte": "u"}] * 2
    assert [e.id_fonte for e in gastos.emendas(itens)] == ["1|5", "1|5#2"]


def test_parse_relatorio_contratos_do_contrato(tmp_path):
    linhas, ilegiveis = gastos.parse_relatorio_contratos(amostra("estadual_rj_orgao")["relatorio"])
    assert linhas and not ilegiveis
    itens = gastos.contratos_do_relatorio(coletor(tmp_path), linhas, "https://x/pdf", 2026)
    assert all(len(i["cnpj"]) == 14 and i["valor"] > 0 and i["fornecedor"] and i["arquivos"][0]["url"] == "https://x/pdf" for i in itens.values())


def test_parse_relatorio_contratos_linha_ambigua_e_documento_invalido(tmp_path, capsys):
    texto = linha_contrato("01/2026", "1.000,50") + "02/2026 Despesa OBJETO SEM COLUNAS R$ 10,00 " + linha_contrato("03/2026", "2,00", cnpj="403200")
    linhas, ilegiveis = gastos.parse_relatorio_contratos(texto)
    assert ilegiveis == ["02/2026"] and [linha["numero"] for linha in linhas] == ["01/2026", "03/2026"]
    itens = list(gastos.contratos_do_relatorio(coletor(tmp_path), linhas, "https://x/pdf", 2026).values())
    assert [(i["numero"], i["valor"], i["modalidade"], i["fornecedor"]) for i in itens] == [("01/2026", 1000.5, "Pregão Presencial", "SERV-RIO SERVICOS LTDA")]
    assert "sem CNPJ válido" in capsys.readouterr().err


def rotas_orgao():
    return [("report/118", pagina_relatorio(2024, 2026)), ("report/51", ""),
            ("file=2024", linha_contrato("01/2024", "10,00") + linha_contrato("02/20024", "7,00", objeto="GRÁFICA") + linha_contrato("03/2024", "5,00", objeto="ÁGUA")),
            ("file=2026", linha_contrato("01/2024", "20,00") + linha_contrato("02/2024", "7,00", objeto="GRÁFICA"))]


def test_coletar_orgao_vale_o_relatorio_mais_novo_e_pula_o_encerrado(tmp_path, monkeypatch):
    monkeypatch.setattr(gastos, "texto_pdf", lambda conteudo: conteudo.decode("utf-8"))
    for dia, pedidos_2024 in ((1, 1), (2, 0)):
        c = coletor(tmp_path, rotas_orgao(), hoje=date(2026, 11, dia))
        gastos.coletar_orgao(c)
        assert sum("file=2024" in u for u in c.pedidos) == pedidos_2024
        assert [r["numero"] for r in lidos(c, "contrato", 2024)] == ["03/2024"]
        assert sorted((r["numero"], r["valor"]) for r in lidos(c, "contrato", 2026)) == [("01/2024", 20.0), ("02/2024", 7.0)]
    assert comum.arquivo_gravado(c, "orgao_lido", 2024) and comum.coletado_em(c.armazem, "orgao", 2026) == "2026-11-02"


def test_coletar_orgao_completa_le_o_ano_encerrado_de_novo(tmp_path, monkeypatch):
    monkeypatch.setattr(gastos, "texto_pdf", lambda conteudo: conteudo.decode("utf-8"))
    gastos.coletar_orgao(coletor(tmp_path, rotas_orgao()))
    c = coletor(tmp_path, rotas_orgao(), completa=True)
    gastos.coletar_orgao(c)
    assert sum("file=2024" in u for u in c.pedidos) == 1


def test_coletar_orgao_relatorio_ilegivel_continua_como_link(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(gastos, "texto_pdf", lambda conteudo: conteudo.decode("utf-8"))
    c = coletor(tmp_path, [("report/118", pagina_relatorio(2026)), ("report/51", ""), ("file=2026", "outro formato")])
    gastos.coletar_orgao(c)
    assert [r["id_fonte"] for r in lidos(c, "contrato", 2026)] == ["relatorio-2026"] and not comum.arquivo_gravado(c, "orgao_lido", 2026)
    assert "linhas ilegíveis" in capsys.readouterr().err


def test_coletar_orgao_junta_com_o_que_ja_estava_gravado(tmp_path, monkeypatch):
    a = amostra("estadual_rj_orgao")
    c = coletor(tmp_path, [("report/118", a["contratos"]), ("report/51", a["atas"]), ("download-spic", "x")])
    c.gravar([gastos.contrato({"tipo": "contrato", "idFonte": "antigo", "numero": "9/2026", "fonte": "u", "arquivos": []}, 2026),
              comum.coleta_arquivo(comum.F_CONTRATOS, "orgao", 2026, "2026-10-01")])
    monkeypatch.setattr(gastos, "texto_pdf", lambda conteudo: a["relatorio"])
    gastos.coletar_orgao(c)
    registros = lidos(c, "contrato", 2026)
    assert "antigo" in {r["id_fonte"] for r in registros} and len(registros) > 1 and comum.coletado_em(c.armazem, "orgao", 2026) == "2026-11-02"
    assert {r["tipo"] for r in lidos(c, "contrato")} <= {"contrato", "ata"}


def test_coletar_orgao_erro_http_nao_grava(tmp_path):
    c = coletor(tmp_path, [("report/118", requests.ConnectionError("fora do ar"))])
    with pytest.raises(requests.ConnectionError):
        gastos.coletar_orgao(c)
    assert lidos(c, "contrato") == [] and lidos(c, "coleta_arquivo") == []


def test_coletar_orgao_prazo_esgotado_na_leitura_do_pdf_propaga(tmp_path):
    c = coletor(tmp_path, [("report/118", pagina_relatorio(2026)), ("report/51", ""), ("file=2026", PrazoEsgotado("prazo"))])
    with pytest.raises(PrazoEsgotado):
        gastos.coletar_orgao(c)
    assert lidos(c, "contrato") == []


def test_id_do_contrato_vem_da_mesma_string_de_fonte_do_coletor_antigo():
    iid, item = gastos.item_orgao("contrato", "01/2026|10479861000158", fornecedor_nome="X LTDA", documento="10479861000158", valor=1.0, fonte="u")
    assert iid == ids.gerar_id("ctr", "alerj_rj_contrato", "01/2026|10479861000158") and item["cnpj"] == "10479861000158"
    assert gastos.item_contrato(gastos.contrato(item, 2026).model_dump())[0] == iid


def test_etapa_de_emendas_sem_deputados_nao_roda(tmp_path):
    c = coletor(tmp_path, [], deputados=[])
    nome, etapa = next(e for e in gastos.etapas(c) if e[0] == "emendas")
    etapa()
    assert c.pedidos == []


def test_etapas_guardam_a_completa_do_inicio(tmp_path, monkeypatch):
    c = coletor(tmp_path, [("report/121", pagina_de_emendas(2023)), ("file=ano2023", xlsx([CABECALHO_EMENDAS, {"A": "9", "B": "Tia Ju", "D": "7", "M": "Antiga"}]))],
                completa=True)
    c.gravar([comum.coleta_arquivo(comum.F_TRANSPARENCIA, "emendas", 2023, "2026-10-01")])
    etapa = dict(gastos.etapas(c))["emendas"]
    c.marcar_completa()
    etapa()
    assert [r["numero"] for r in lidos(c, "emenda", 2023)] == ["9"]
