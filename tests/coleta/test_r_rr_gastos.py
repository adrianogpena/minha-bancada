import json
import zipfile
from datetime import date
from io import BytesIO
from types import SimpleNamespace

import pytest

from coleta import contratos
from coleta.adaptadores import pncp
from coleta.estaduais.rr import Coletor, comum, gastos, legislativo

HOJE = date(2026, 6, 15)
FIX = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"
DEPUTADOS = [
    {"id": "angela", "nome": "Angela Águida Portella", "nomeCivil": "Angela Águida Portella Alves"},
    {"id": "joilma", "nome": "Joilma Teodora", "nomeCivil": "Joilma Teodora de Araújo Silva"},
    {"id": "marcos", "nome": "Marcos Jorge", "nomeCivil": "Marcos Jorge de Lima"},
]
NS_TABELA = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
NS_TEXTO = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
CAB_PESSOAL = ["Matrícula", "Nome", "Desc. Vínculo", "Dt. Admissão", "Cargo", "Função", "Setor", "Unidade"]
CAB_DIARIAS = ["NOME", "CARGO", "DESTINO", "FINALIDADE", "PERÍODO", "VALOR"]


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def odt(linhas):
    corpo = "".join("<table:table-row>" + "".join(f"<table:table-cell><text:p>{c}</text:p></table:table-cell>" for c in linha) + "</table:table-row>"
                    for linha in linhas)
    xml = (f'<?xml version="1.0"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="{NS_TABELA}" '
           f'xmlns:text="{NS_TEXTO}"><office:body><office:text><table:table>{corpo}</table:table></office:text></office:body></office:document-content>')
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("content.xml", xml)
    return buf.getvalue()


def xlsx(linhas):
    strings, celulas = [], []
    for n, linha in enumerate(linhas, 1):
        cs = ""
        for i, v in enumerate(linha):
            if v == "":
                continue
            strings.append(v)
            cs += f'<c r="{chr(65 + i)}{n}" t="s"><v>{len(strings) - 1}</v></c>'
        celulas.append(f'<row r="{n}">{cs}</row>')
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{ns}">' + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{ns}"><sheetData>{"".join(celulas)}</sheetData></worksheet>')
    return buf.getvalue()


def coletor(tmp_path, hoje=HOJE, deputados=DEPUTADOS, completa=False):
    c = Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    if deputados:
        c.gravar([legislativo.parlamentar({"slug": d["id"], "url": f"{comum.SITE}/deputados/{d['id']}/", "foto": None},
                                          {"nome": d["nome"], "nomeCivil": d["nomeCivil"], "partido": None, "email": None}, n)
                  for n, d in enumerate(deputados)])
    if not completa:
        c.marcar_completa()
    return c


def proximo(c, hoje=None, completa=False):
    c.salvar_estado()
    novo = Coletor(base=c.base, hoje=hoje or c.hoje, registro={})
    novo.completa = completa
    return novo


def arquivo(nome, tipo, url=None, pasta="P"):
    return {"nome": nome, "tipo": tipo, "url": url or f"http://x/{nome}", "caminho": f"{pasta}/{nome}"}


def instalar(monkeypatch, c, raizes, pastas, conteudos=None):
    chamadas, baixados = [], []

    class ListaFalsa:
        def __init__(self, coletor, pagina):
            self.raiz = raizes[pagina]

        def pasta(self, caminho):
            chamadas.append(caminho)
            return pastas[caminho]

    monkeypatch.setattr(gastos, "Lista", ListaFalsa)
    c.baixar = lambda url, **kw: baixados.append(url) or conteudos[url]
    return chamadas, baixados


def registros(c, entidade, ano=None):
    return list(c.armazem.ler(c.CHAVE, entidade, ano))


def resposta(texto=None, dados=None):
    return SimpleNamespace(text=texto, json=lambda: dados)


# ---------------------------------------------------------------- leitores e contratos com amostra real

def test_entradas_da_listagem_do_contrato():
    a = amostra("estadual_rr_listagem")
    pastas, _ = comum.entradas(a["raiz"])
    assert [n for n, _ in pastas] == ["Ano 2025", "Ano 2026"]
    _, arquivos = comum.entradas(a["pasta"])
    assert {x["tipo"] for x in arquivos} == {"odt", "pdf"} and all("&#038;" not in x["url"] and "wpdf_download" in x["url"] for x in arquivos)
    assert gastos._conferir_listagem(a) == ([], [])


def test_amostras_reais_conferem():
    assert gastos._conferir_verba(amostra("estadual_rr_verba")) == ([], [])
    assert gastos._conferir_diarias(amostra("estadual_rr_diarias")) == ([], [])
    assert gastos._conferir_gabinete(amostra("estadual_rr_gabinete")) == ([], [])
    assert gastos._conferir_contratos(amostra("estadual_rr_contratos")) == ([], [])
    assert gastos._conferir_licitacoes(amostra("estadual_rr_licitacoes")) == ([], [])
    assert gastos._conferir_pncp(amostra("estadual_rr_pncp")) == ([], [])
    assert {d["nome"] for d in Coletor.CONTRATOS} == {"estadual_rr_deputados", "estadual_rr_listagem", "estadual_rr_verba", "estadual_rr_diarias",
                                                       "estadual_rr_gabinete", "estadual_rr_contratos", "estadual_rr_licitacoes", "estadual_rr_pncp"}


def test_conferir_com_falhas():
    assert gastos._conferir_listagem({"raiz": "", "pasta": ""})[0]
    assert gastos._conferir_verba({"arquivo": "x.odt", "linhas": [["9.9", "novo", "5,00"]]})[0] == ["nome do ODT fora do padrão"]
    assert gastos._conferir_verba({"arquivo": "Dep. A - Janeiro 2026.odt", "linhas": [["9.9", "novo", "5,00"]]}) == ([], ["item de despesa novo: 9.9"])
    assert "planilha de diárias sem linha de deputado" in gastos._conferir_diarias({"linhas": [["x"]]})[0][0]
    assert gastos._conferir_gabinete({"linhas": [["x"]]})[0] == ["planilha de pessoal sem o cabeçalho (Matrícula, Nome, Setor...)"]
    assert gastos._conferir_contratos({"pasta": "P", "arquivos": []})[0] == ["pasta de processo sem arquivo 'CONTRATO NN-AAAA'"]
    assert gastos._conferir_licitacoes({t: {"linhas": [["x"]]} for t in gastos.TIPOS_LICITACAO})[0]
    assert gastos._conferir_pncp({"contratos": []})[0] == ["PNCP /contratos sem contrato do órgão no ano"]


def test_numero_do_mes_e_ano_da_pasta():
    assert comum.numero_do_mes("01 - Janeiro de 2026") == 1
    assert comum.numero_do_mes("09-Setembro de 2025") == 9
    assert comum.numero_do_mes("Março") == 3
    assert comum.ano_da_pasta("Ano 2026") == 2026


def test_nome_do_arquivo():
    assert gastos.nome_do_arquivo("Dep. Angela Aguida Portela Alves -Janeiro 2026.odt") == "Angela Aguida Portela Alves"
    assert gastos.nome_do_arquivo("Dep.Tayla Ribeiro Peres Silva - Janeiro 2026.pdf") == "Tayla Ribeiro Peres Silva"
    assert gastos.nome_do_arquivo("RESUMO GERAL.pdf") is None


def test_parse_verba_do_contrato_e_linhas_odf():
    itens = gastos.parse_verba(amostra("estadual_rr_verba")["linhas"])
    assert itens and all(i["valor"] > 0 and i["grupo"] for i in itens)
    assert {i["item"]: i["categoria"] for i in itens}["4.1"] == "Consultoria e assessoria de imprensa"
    assert gastos.linhas_odf(odt([["ITEM", "DESCRICAO", "VALOR"], ["4.1", "Consultoria", "5.000,00"], ["", ""]])) == [
        ["ITEM", "DESCRICAO", "VALOR"], ["4.1", "Consultoria", "5.000,00"]]
    assert gastos.parse_verba([["4.1", "x", "0,00"], ["xx", "y", "5,00"], ["9.9", " Nova ", "5,00"]]) == [
        {"item": "9.9", "categoria": "Nova", "grupo": gastos.GRUPOS["9"], "valor": 5.0}]


def test_linhas_xlsx_preenche_colunas_vazias_e_escolhe_leitor_pelo_tipo():
    linhas = gastos.linhas_xlsx(xlsx([["MAT", "NOME", "CARGO"], ["1", "", "DEPUTADO"]]))
    assert linhas == [["MAT", "NOME", "CARGO"], ["1", "", "DEPUTADO"]]
    assert gastos.linhas_planilha(xlsx([["a"]]), "xlsx") == [["a"]]
    assert gastos.linhas_planilha(odt([["a"]]), "ods") == [["a"]]


def test_periodo_para_datas():
    assert gastos.periodo_para_datas("25/02 A 01/03/2026") == ("2026-02-25", "2026-03-01")
    assert gastos.periodo_para_datas("17 A 20/07/26") == ("2026-07-17", "2026-07-20")
    assert gastos.periodo_para_datas("15 E 16/6/2026") == ("2026-06-15", "2026-06-16")
    assert gastos.periodo_para_datas("46197") == ("2026-06-24", "2026-06-24")
    assert gastos.periodo_para_datas("30 A 02/03/2026") == (None, "2026-03-02")
    assert gastos.periodo_para_datas("sem data") == (None, None)


def test_registros_diarias_so_de_deputados(tmp_path):
    linhas = [["MAT", "NOME", "CARGO", "DESTINO", "FINALIDADE", "PERÍODO", "PGTO", "VALOR"],
              ["1", "JOILMA TEODORA DE ARAUJO SILVA", "DEPUTADA", "BRASÍLIA- DF", "REUNIAO", "05/02/2026", "45720", "1250"],
              ["2", "FULANO", "SG- I SUP. GERAL", "BRASÍLIA- DF", "VISITA", "05/02/2026", "45720", "800"]]
    registros_ = gastos.registros_diarias(linhas)
    assert [r["nome"] for r in registros_] == ["JOILMA TEODORA DE ARAUJO SILVA"] and gastos.registros_diarias([["x"]]) == []
    itens = gastos.itens_diarias(coletor(tmp_path), registros_, DEPUTADOS, "P/d.pdf")
    assert [(i["idDeputado"], i["data"], i["valor"], i["fonte"], i["arquivo"]) for i in itens] == [
        ("joilma", "2026-02-05", 1250.0, comum.DIARIAS_PAGINA, "P/d.pdf")]


def test_ligacao_usa_a_tabela_da_base(tmp_path):
    c = coletor(tmp_path)
    ligados = gastos.ligador(c)(["Angela Aguida Portela Alves", "Marcos Jorge de Lima", "Alguem Qualquer"], DEPUTADOS)
    assert ligados == {"Angela Aguida Portela Alves": "angela", "Marcos Jorge de Lima": "marcos"}
    assert json.loads((c.base / c.CHAVE / "ligacoes.json").read_text(encoding="utf-8"))["nomes"]["Marcos Jorge de Lima"][0] == "marcos"
    assert gastos.ligador_de_amostra()(["Marcos Jorge de Lima"], DEPUTADOS) == {"Marcos Jorge de Lima": "marcos"}


def test_servidores_do_gabinete_liga_ao_deputado_e_ignora_outros_setores(tmp_path):
    linhas = [CAB_PESSOAL,
              ["36499", "ABADI JONATHAN ALMEIDA", "COMISSIONADOS", "01/04/2026", "FS-11 Secretario Parlamentar ", "x", "GAB. DEP. JOILMA TEODORA", "x"],
              ["36499", "ABADI JONATHAN ALMEIDA", "COMISSIONADOS", "01/04/2026", "FS-11 Secretario Parlamentar ", "x", "GAB. DEP. JOILMA TEODORA", "x"],
              ["3416252", "ABRAAO DE CASTELO", "ADIDOS/ CEDIDOS", "13/08/2024", "MOTORISTA", "MOTORISTA", "GAB. DEP. MARCOS JORGE", "x"],
              ["", "SEM MATRICULA", "C", "01/01/2026", "FS-1 Chefe", "x", "GAB. DEP. MARCOS JORGE", "x"],
              ["10", "FULANO", "COMISSIONADOS", "01/01/2026", "FS-1 Chefe", "x", "GAB. DEP. SEM PAR NENHUM", "x"],
              ["11", "CICLANO", "COMISSIONADOS", "01/01/2026", "FS-1 Chefe", "x", "GABINETE DA PRESIDENCIA ", "x"]]
    ligar = gastos.ligador(coletor(tmp_path))
    itens = gastos.servidores_do_gabinete(ligar, linhas, DEPUTADOS)
    assert [(i["idDeputado"], i["matricula"], i["nome"], i["simbolo"], i["cargo"], i["admissao"]) for i in itens] == [
        ("joilma", "36499", "Abadi Jonathan Almeida", "FS-11", "Secretario Parlamentar", "2026-04-01"),
        ("marcos", "3416252", "Abraao de Castelo", None, "MOTORISTA", "2024-08-13")]
    assert itens[0]["id"].startswith("srv_") and itens[0]["id"] == gastos.servidores_do_gabinete(ligar, linhas[:2], DEPUTADOS)[0]["id"]
    assert gastos.servidores_do_gabinete(ligar, [["x"]], DEPUTADOS) == []
    assert gastos.simbolo_do_cargo("FS-11 Secretario  Parlamentar") == ("FS-11", "Secretario Parlamentar") and gastos.simbolo_do_cargo(None) == (None, None)
    assert gastos.titulo("MARIA DA SILVA") == "Maria da Silva"


def arq(nome):
    return {"nome": nome, "tipo": "pdf", "url": f"http://x/{nome}", "caminho": f"P/{nome}"}


def test_contratos_da_pasta_um_por_numero_com_links_e_sem_fornecedor():
    pasta = "Processo Eletrônico nº 97-2024"
    arquivos = [arq("CONTRATO 11-2025.pdf"), arq("CONTRATO 11-2025 PUBLICACAO DO CONTRATO.pdf"), arq("CONTRATO 12-2025.pdf"),
                arq("PRIMEIRO TERMO ADITIVO CONTRATO 12-2025.pdf"), arq("PUBLICAÇÃO DO CONTRATO 83-2025.pdf")]
    itens = gastos.contratos_da_pasta(pasta, arquivos, "http://fonte")
    por_numero = {i["numero"]: i for i in itens.values()}
    assert sorted(por_numero) == ["11/2025", "12/2025"] and all(k.startswith("ctr_") for k in itens)
    assert [x["nome"] for x in por_numero["11/2025"]["arquivos"]] == ["Contrato", "Publicação: contrato"]
    assert [x["nome"] for x in por_numero["12/2025"]["arquivos"]] == ["Contrato", "Termo aditivo"]
    assert por_numero["11/2025"]["processo"] == "97/2024" and por_numero["11/2025"]["fornecedor"] is None and por_numero["11/2025"]["tipo"] == "contrato"
    assert gastos.contratos_da_pasta(pasta, arquivos, "http://fonte") == itens


def test_contratos_da_pasta_casos_de_borda():
    unico = gastos.contratos_da_pasta("Processo Eletrônico nº 83-2025", [arq("CONTRATO 23-2025.pdf"), arq("PUBLICACAO DO CONTRATO 83-2025.pdf")], "f")
    assert [len(i["arquivos"]) for i in unico.values()] == [2]
    assert gastos.contratos_da_pasta("Processo Eletrônico nº 51-2026", [arq("EMPENHO 767-2026.pdf")], "f") == {}
    varios = gastos.contratos_da_pasta("Pasta sem numero", [arq("CONTRATO 11-2025.pdf"), arq("CONTRATO 12-2025.pdf"), arq("TERMO ADITIVO CONTRATO 99-2025.pdf"),
                                                           arq("SOLTO.pdf"), arquivo("CONTRATO 13-2025.docx", "docx")], "http://fonte")
    assert sorted(i["numero"] for i in varios.values()) == ["11/2025", "12/2025"]
    assert all(len(i["arquivos"]) == 1 and i["processo"] is None for i in varios.values())
    ordenados = gastos.contratos_da_pasta("Processo nº 007-2024", [arq("CONTRATO 0003-2025.pdf"), arq("CONTRATO 10-2024.pdf")], "f")
    assert [i["numero"] for i in ordenados.values()] == ["10/2024", "03/2025"] and {i["processo"] for i in ordenados.values()} == {"7/2024"}


def test_rotulo_do_arquivo():
    assert gastos.rotulo_do_arquivo("PRIMEIRO TERMO ADITIVO CONTRATO 12-2025.pdf") == "Termo aditivo"
    assert gastos.rotulo_do_arquivo("TERMO DE APOSTILAMENTO 12-2025.pdf") == "Termo de apostilamento"
    assert gastos.rotulo_do_arquivo("TERMO DE RERRATIFICAÇÃO.pdf") == "Termo de rerratificação"
    assert gastos.rotulo_do_arquivo("EMPENHO 767-2026.pdf") == "Documento"
    assert gastos.rotulo_do_arquivo("PUBLICACAO DO ADITIVO.pdf") == "Publicação: termo aditivo"


def test_itens_licitacoes_colunas_pelo_cabecalho():
    licitacoes = [["LICITAÇÕES - 2026"], ["SETEMBRO"],
                  ["Nº DO PROCESSO", "Nº DO EDITAL", "MODALIDADE/ FORMA/ PROCEDIMENTO", "OBJETO", "DESPESA MÁXIMA ACEITÁVEL / VALOR ESTIMADO",
                   "VENCEDOR (ES)", "DATA", "VALOR HOMOLOGADO", "SITUAÇÃO"],
                  ["18/2025", "90014/2025", "PREGÃO ELETRÔNICO", "Conexão de dados", "5007156.84", "LOTE ÚNICO: GRZ LTDA CNPJ: 07.872.397/0001-50", "46044", "2770116",
                   "HOMOLOGADO"],
                  ["22/2025", "90003/2025", "PREGÃO ELETRÔNICO", "Outsourcing", "7585200", "DOALE ED.Nº 4724", "46288", "-", "ABERTO"],
                  ["Fonte da informação: SCP"]]
    itens = gastos.itens_licitacoes(licitacoes, "licitacao", "http://pdf", 9)
    assert len(itens) == 2 and all(k.startswith("lic_") for k in itens)
    homologada, aberta = sorted(itens.values(), key=lambda i: i["processo"])
    assert (homologada["cnpj"], homologada["data"], homologada["valorEstimado"], homologada["valorHomologado"], homologada["edital"]) == (
        "07872397000150", "2026-01-22", 5007156.84, 2770116.0, "90014/2025")
    assert (aberta["vencedor"], aberta["referenciaDiario"], aberta["valorHomologado"], aberta["fonte"]) == (None, "DOALE ED.Nº 4724", None, "http://pdf")


def test_itens_licitacoes_contratacao_direta_repetido_e_linha_incompleta():
    linhas = [["DISPENSAS / INEXIGIBILIDADES"],
              ["PROCEDIMENTO", "PROCESSO", "MODALIDADE/ FORMA/ PROCEDIMENTO", "OBJETO", "VENCEDOR (ES)", "DATA", "VALOR HOMOLOGADO", "SITUAÇÃO"],
              ["001/2024", "23/2024", "DISPENSA ELETRÔNICA", "Materiais", "-", "29/01/2025", "-", "REVOGADA"],
              ["001/2025", "23/2024", "DISPENSA ELETRÔNICA", "Materiais", "-", "45702", "54128.88", "ABERTA"],
              ["001/2025", "23/2024", "DISPENSA ELETRÔNICA", "Outro", "-", "45702", "1,00", "ABERTA"],
              ["002/2025", "", "DISPENSA", "Sem processo", "-", "45702", "1,00", "ABERTA"]]
    itens = gastos.itens_licitacoes(linhas, "contratacao_direta", "f", 1)
    assert sorted((i["procedimento"], i["data"], i["valorHomologado"]) for i in itens.values()) == [
        ("001/2024", "2025-01-29", None), ("001/2025", "2025-02-14", 1.0), ("001/2025", "2025-02-14", 54128.88)]
    assert gastos.itens_licitacoes([["x"]], "licitacao", "f", 1) == {}


def test_tipo_da_planilha_e_cnpj_do_texto():
    assert gastos.tipo_da_planilha("LICITAÇÕES SETEMBRO.xlsx") == "licitacao"
    assert gastos.tipo_da_planilha("CONTRATAÇÕES DIRETAS SETEMBRO.XLSX") == "contratacao_direta"
    assert gastos.tipo_da_planilha("LICITAÇÕES SETEMBRO.pdf") is None and gastos.tipo_da_planilha("OUTRA.xlsx") is None
    assert gastos.cnpj_do_texto("LOTE ÚNICO: GRZ LTDA CNPJ: 07.872.397/0001-50") == "07872397000150"
    assert gastos.cnpj_do_texto("CNPJ 07.872.397/0001-50 e 07.872.397/0001-51") is None
    assert gastos.cnpj_do_texto(None) is None


def test_registros_do_esquema_guardam_o_que_o_antigo_gravava():
    verba = gastos.despesas_verba([{"idDeputado": "angela", "mes": 1, "categoria": "c", "fornecedor": None, "cnpj": None, "valor": 5.0, "item": "4.1",
                                     "grupo": "g", "fonte": comum.VERBAS_PAGINA, "arquivo": "P/a.pdf"}] * 2, 2026)
    assert verba[0].id_fonte != verba[1].id_fonte and verba[1].id_fonte.endswith("#2") and verba[0].detalhes["item"] == "4.1"
    assert verba[0].tipo == "verba" and verba[0].url == comum.VERBAS_PAGINA and verba[0].fonte_id == comum.F_TRANSPARENCIA
    licitacao = gastos.licitacao({"tipo": "contratacao_direta", "idFonte": "001/2026|2/2026", "processo": "2/2026", "objeto": "o", "vencedor": "X LTDA",
                                  "cnpj": "07872397000150", "valorHomologado": 9.0, "data": "2026-01-02", "mes": 1, "fonte": "f"}, 2026)
    assert licitacao.tipo == "dispensa" and licitacao.numero == "2/2026" and licitacao.documento == "07872397000150" and licitacao.detalhes["data"] == "2026-01-02"


# ---------------------------------------------------------------- lista de arquivos (POST)

def test_lista_le_credenciais_raiz_e_posta_a_pasta(tmp_path):
    c = coletor(tmp_path)
    pedidos = []
    pagina = ('<script>var w = {"wpdf_nonce":"abc"};</script><div data-sid="9"></div>'
              '<li data-type="folder" data-name="Ano 2026" data-path="Ano 2026/"></li>')
    c.get = lambda url, **kw: pedidos.append(("get", url)) or resposta(pagina)

    def post(url, **kw):
        pedidos.append(("post", url, kw["data"]))
        return resposta(dados={"inner_content": '<li class="file_record" data-name="a.pdf" data-file-type="PDF"><a href="http://x/a?wpdf_download=true&#038;i=1"></a></li>'})

    c.post = post
    lista = gastos.Lista(c, comum.VERBAS_PAGINA)
    assert lista.raiz[0] == [("Ano 2026", "Ano 2026/")] and (lista.nonce, lista.sid) == ("abc", "9")
    pastas, arquivos = lista.pasta("Ano 2026/01 - Janeiro/")
    assert pastas == [] and arquivos == [{"nome": "a.pdf", "tipo": "pdf", "url": "http://x/a?wpdf_download=true&i=1", "caminho": "Ano 2026/01 - Janeiro/a.pdf"}]
    assert pedidos[1][1] == comum.AJAX and pedidos[1][2] == {"action": "wpdf_load_folder_data", "folder_name": "01 - Janeiro", "folder_path": "Ano 2026/01 - Janeiro/",
                                                             "sid": "9", "wpdf_nonce": "abc"}


def test_lista_sem_credenciais_levanta(tmp_path):
    c = coletor(tmp_path)
    c.get = lambda url, **kw: resposta("<html></html>")
    with pytest.raises(RuntimeError, match="sem lista de arquivos"):
        gastos.Lista(c, comum.VERBAS_PAGINA)


# ---------------------------------------------------------------- verbas

MARCOS_ODT = arquivo("Dep. Marcos Jorge de Lima - Março 2026.odt", "odt", "http://x/m.odt")
ANGELA_ODT = arquivo("Dep. Angela Aguida Portela Alves - Maio 2026.odt", "odt", "http://x/a.odt")


def verbas_antigas(c):
    gastos.trocar_despesas(c, 2026, "verba", [{"idDeputado": "marcos", "mes": 1, "categoria": "c", "fornecedor": None, "cnpj": None, "valor": 1.0, "item": "1.1",
                                                "grupo": "g", "fonte": comum.VERBAS_PAGINA, "arquivo": "P/x.pdf"},
                                               {"idDeputado": "angela", "mes": 5, "categoria": "c", "fornecedor": None, "cnpj": None, "valor": 2.0, "item": "9.9",
                                                "grupo": "g", "fonte": comum.VERBAS_PAGINA, "arquivo": "P/y.pdf"}])
    c.gravar([gastos.coleta_arquivo("verbas", 2026, "2026-06-01", meses=[1, 5])])


def test_verbas_incremental_le_meses_novos_e_recentes_e_pula_os_antigos(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path)
    verbas_antigas(c)
    raizes = {comum.VERBAS_PAGINA: ([("Ano 2026", "V26/")], [])}
    pastas = {"V26/": ([(f"{m:02d} - Mes", f"V{m}") for m in range(1, 6)], []),
              "V2": ([], []), "V4": ([], [arquivo("RESUMO GERAL.pdf", "pdf")]), "V3": ([], [MARCOS_ODT]), "V5": ([], [ANGELA_ODT])}
    conteudos = {"http://x/m.odt": odt([["6.1", "z", "7.500,00"]]), "http://x/a.odt": odt([["4.1", "x", "5.000,00"]])}
    chamadas, baixados = instalar(monkeypatch, c, raizes, pastas, conteudos)
    gastos.verbas(c)
    assert "V1" not in chamadas and {"V2", "V3", "V4", "V5"} <= set(chamadas) and sorted(baixados) == ["http://x/a.odt", "http://x/m.odt"]
    itens = gastos.itens_gravados(c, "verba", 2026)
    assert [(i["mes"], i["idDeputado"], i["item"], i["valor"]) for i in itens] == [(1, "marcos", "1.1", 1.0), (3, "marcos", "6.1", 7500.0),
                                                                                  (5, "angela", "4.1", 5000.0)]
    coleta = registros(c, "coleta_arquivo", 2026)[0]
    assert coleta["detalhes"]["meses"] == [1, 3, 4, 5] and coleta["coletado_em"] == "2026-06-15"
    assert {i["fonte"] for i in itens[1:]} == {comum.VERBAS_PAGINA} and itens[1]["arquivo"] == "P/" + MARCOS_ODT["nome"]
    assert "verbas 2026 3 lançamentos em 4 meses" in capsys.readouterr().out


def test_verbas_completa_le_todos_os_meses(tmp_path, monkeypatch):
    c = coletor(tmp_path, completa=True)
    verbas_antigas(c)
    raizes = {comum.VERBAS_PAGINA: ([("Ano 2026", "V26/")], [])}
    pastas = {"V26/": ([("01 - Janeiro", "V1"), ("03 - Março", "V3")], []), "V1": ([], []), "V3": ([], [MARCOS_ODT])}
    chamadas, _ = instalar(monkeypatch, c, raizes, pastas, {"http://x/m.odt": odt([["6.1", "z", "7.500,00"]])})
    gastos.verbas(c)
    assert chamadas == ["V26/", "V1", "V3"]
    assert [(i["mes"], i["item"]) for i in gastos.itens_gravados(c, "verba", 2026)] == [(1, "1.1"), (3, "6.1"), (5, "9.9")]


def test_verbas_ano_encerrado_nao_e_visto_de_novo_e_so_o_link_expirado_e_trocado(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    gastos.trocar_despesas(c, 2024, "verba", [])
    c.gravar([gastos.coleta_arquivo("verbas", 2024, "2025-01-01", meses=[1])])
    antigo = {"idDeputado": "marcos", "mes": 1, "categoria": "c", "fornecedor": None, "cnpj": None, "valor": 1.0, "item": "1.1", "grupo": "g",
              "fonte": "https://x/?wpdf_download=true&wpdf_id=1", "arquivo": "P/velho.pdf"}
    gastos.trocar_despesas(c, 2026, "verba", [antigo])
    c.gravar([gastos.coleta_arquivo("verbas", 2026, "2026-06-01", meses=[1])])
    raizes = {comum.VERBAS_PAGINA: ([("Ano 2024", "V24/"), ("Ano 2026", "V26/")], [])}
    pdf = arquivo("Dep. Marcos Jorge de Lima - Janeiro 2026.pdf", "pdf")
    pastas = {"V24/": ([("01 - Janeiro", "V24-1")], []), "V26/": ([("01 - Janeiro", "V1")], []), "V1": ([], [pdf, arquivo(pdf["nome"].replace(".pdf", ".odt"), "odt")])}
    chamadas, baixados = instalar(monkeypatch, c, raizes, pastas)
    gastos.verbas(c)
    assert "V24-1" not in chamadas and baixados == []
    (item,) = gastos.itens_gravados(c, "verba", 2026)
    assert item["fonte"] == comum.VERBAS_PAGINA and item["arquivo"] == "P/" + pdf["nome"] and item["valor"] == 1.0


def test_verbas_sem_deputados_avisa_e_mes_com_falha_nao_derruba_o_resto(tmp_path, monkeypatch, capsys):
    vazio = coletor(tmp_path / "a", deputados=None)
    gastos.verbas(vazio)
    assert "RR: verbas: sem deputados gravados" in capsys.readouterr().err
    c = coletor(tmp_path / "b")
    raizes = {comum.VERBAS_PAGINA: ([("Ano 2026", "V26/")], [])}
    pastas = {"V26/": ([("01 - Janeiro", "V1"), ("03 - Março", "V3")], []), "V3": ([], [MARCOS_ODT])}
    chamadas, _ = instalar(monkeypatch, c, raizes, pastas, {"http://x/m.odt": odt([["6.1", "z", "7.500,00"]])})
    gastos.verbas(c)
    assert "RR: verbas 2026-01" in capsys.readouterr().err
    assert [(i["mes"], i["item"]) for i in gastos.itens_gravados(c, "verba", 2026)] == [(3, "6.1")]
    assert registros(c, "coleta_arquivo", 2026)[0]["detalhes"]["meses"] == [3]


def test_verbas_prazo_esgotado_grava_o_que_leu_e_levanta(tmp_path, monkeypatch):
    from coleta.base import PrazoEsgotado

    c = coletor(tmp_path)
    raizes = {comum.VERBAS_PAGINA: ([("Ano 2026", "V26/")], [])}
    pastas = {"V26/": ([("01 - Janeiro", "V1"), ("03 - Março", "V3")], []), "V1": ([], [MARCOS_ODT])}
    instalar(monkeypatch, c, raizes, pastas, {"http://x/m.odt": odt([["6.1", "z", "7.500,00"]])})
    original = gastos.Lista.pasta

    def pasta(self, caminho):
        if caminho == "V3":
            raise PrazoEsgotado("fim")
        return original(self, caminho)

    monkeypatch.setattr(gastos.Lista, "pasta", pasta)
    with pytest.raises(PrazoEsgotado):
        gastos.verbas(c)
    assert [(i["mes"], i["item"]) for i in gastos.itens_gravados(c, "verba", 2026)] == [(1, "6.1")]


# ---------------------------------------------------------------- diárias

def diarias_fixture(monkeypatch, c):
    jan = xlsx([CAB_DIARIAS, ["JOILMA TEODORA DE ARAUJO SILVA", "DEPUTADA", "BRASÍLIA", "REUNIAO", "05/02/2026", "1250"],
                ["JOILMA TEODORA DE ARAUJO SILVA", "DEPUTADA", "BRASÍLIA", "REUNIAO", "28/12/2025", "300"],
                ["MARCOS JORGE DE LIMA", "DEPUTADO", "BRASÍLIA", "REUNIAO", "05/03/2023", "10"],
                ["FULANO DESCONHECIDO", "DEPUTADO", "BRASÍLIA", "REUNIAO", "05/02/2026", "10"],
                ["ASSESSOR X", "ASSESSOR", "BRASÍLIA", "REUNIAO", "05/02/2026", "10"]])
    fev = odt([CAB_DIARIAS, ["MARCOS JORGE DE LIMA", "DEPUTADO", "BOA VISTA", "VISITA", "46100", "900"]])
    raizes = {comum.DIARIAS_PAGINA: ([("Ano 2023", "D23/"), ("Ano 2026", "D26/")], [])}
    pastas = {"D23/": ([("10 - Outubro", "D23/10")], []), "D23/10": ([], []), "D26/": ([("01 - Janeiro", "D1"), ("02 - Fevereiro", "D2")], []),
              "D1": ([], [arquivo("SEM EFEITO.pdf", "pdf", "http://x/se.pdf", "D1"), arquivo("DIARIAS JAN.pdf", "pdf", "http://x/j.pdf", "D1"),
                          arquivo("DIARIAS JAN.xlsx", "xlsx", "http://x/j.xlsx", "D1"), arquivo("DIARIAS SEM EFEITO.xlsx", "xlsx", "http://x/se.xlsx", "D1")]),
              "D2": ([], [arquivo("DIARIAS FEV.ods", "ods", "http://x/f.ods", "D2")])}
    return instalar(monkeypatch, c, raizes, pastas, {"http://x/j.xlsx": jan, "http://x/f.ods": fev})


def test_diarias_dividem_por_ano_da_data_pulam_encerrado_e_sem_efeito(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path)
    gastos.trocar_despesas(c, 2023, "diaria", [])
    c.gravar([gastos.coleta_arquivo("diarias", 2023, "2024-01-01", pastas=[])])
    chamadas, baixados = diarias_fixture(monkeypatch, c)
    gastos.diarias(c)
    assert "D23/10" not in chamadas and sorted(baixados) == ["http://x/f.ods", "http://x/j.xlsx"]
    d26 = gastos.itens_gravados(c, "diaria", 2026)
    assert [(i["data"], i["idDeputado"], i["arquivo"]) for i in d26] == [("2026-02-05", "joilma", "D1/DIARIAS JAN.pdf"), ("2026-03-19", "marcos", "D2/DIARIAS FEV.ods")]
    assert [(i["data"], i["valor"]) for i in gastos.itens_gravados(c, "diaria", 2025)] == [("2025-12-28", 300.0)]
    assert registros(c, "despesa", 2023) == []
    captura = capsys.readouterr()
    assert "diária de 'FULANO DESCONHECIDO' não casou" in captura.err
    assert "diárias 2026 2 registros" in captura.out and "diárias 2025 1 registros" in captura.out
    assert registros(c, "coleta_arquivo", 2026)[0]["detalhes"]["pastas"] == ["D1", "D2"]


def test_diarias_incremental_nao_baixa_mes_antigo_e_completa_baixa_de_novo(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    diarias_fixture(monkeypatch, c)
    gastos.diarias(c)
    antes = gastos.itens_gravados(c, "diaria", 2026)
    assert registros(c, "coleta_arquivo", 2026)[0]["detalhes"]["pastas"] == ["D1", "D2"]
    c2 = proximo(c)
    _, baixados = diarias_fixture(monkeypatch, c2)
    gastos.diarias(c2)
    assert baixados == [] and gastos.itens_gravados(c2, "diaria", 2026) == antes
    c3 = proximo(c2, completa=True)
    _, baixados = diarias_fixture(monkeypatch, c3)
    gastos.diarias(c3)
    assert sorted(baixados) == ["http://x/f.ods", "http://x/j.xlsx"] and gastos.itens_gravados(c3, "diaria", 2026) == antes


def test_diarias_mes_recente_e_relido_e_troca_so_os_itens_da_pasta(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    marcos = {"idDeputado": "marcos", "data": "2026-06-01", "dataFim": "2026-06-01", "destino": "X", "motivo": "Y", "valor": 1.0, "fonte": comum.DIARIAS_PAGINA,
              "arquivo": "Ano 2026/06-Junho/velho.pdf"}
    outra = {**marcos, "data": "2026-03-01", "arquivo": "Ano 2026/03-Março/outro.pdf"}
    gastos.trocar_despesas(c, 2026, "diaria", [outra, marcos])
    c.gravar([gastos.coleta_arquivo("diarias", 2026, "2026-06-01", pastas=["Ano 2026/03-Março", "Ano 2026/06-Junho"])])
    nova = xlsx([CAB_DIARIAS, ["JOILMA TEODORA DE ARAUJO SILVA", "DEPUTADA", "BOA VISTA", "REUNIAO", "10/06/2026", "500"]])
    raizes = {comum.DIARIAS_PAGINA: ([("Ano 2026", "A26/")], [])}
    pastas = {"A26/": ([("03-Março", "Ano 2026/03-Março/"), ("06-Junho", "Ano 2026/06-Junho/")], []),
              "Ano 2026/03-Março/": ([], []), "Ano 2026/06-Junho/": ([], [{**arquivo("JUN.xlsx", "xlsx", "http://x/jun.xlsx"), "caminho": "Ano 2026/06-Junho/JUN.xlsx"}])}
    _, baixados = instalar(monkeypatch, c, raizes, pastas, {"http://x/jun.xlsx": nova})
    gastos.diarias(c)
    assert baixados == ["http://x/jun.xlsx"]
    assert [(i["data"], i["idDeputado"]) for i in gastos.itens_gravados(c, "diaria", 2026)] == [("2026-03-01", "marcos"), ("2026-06-10", "joilma")]


def test_diarias_falha_de_um_mes_avisa_e_nao_marca_a_pasta_como_lida(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path)
    chamadas, baixados = diarias_fixture(monkeypatch, c)
    original = c.baixar

    def baixar(url, **kw):
        if url.endswith("f.ods"):
            raise RuntimeError("fora do ar")
        return original(url, **kw)

    c.baixar = baixar
    gastos.diarias(c)
    assert "RR: diárias 2026-02: fora do ar" in capsys.readouterr().err
    assert [i["idDeputado"] for i in gastos.itens_gravados(c, "diaria", 2026)] == ["joilma"]


# ---------------------------------------------------------------- gabinete

PESSOAL = xlsx([CAB_PESSOAL, ["36499", "ABADI JONATHAN", "COMISSIONADOS", "01/04/2026", "FS-11 Secretario", "x", "GAB. DEP. JOILMA TEODORA", "x"]])


def test_gabinete_usa_planilha_do_mes_mais_novo_que_tem_servidores(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path)
    raizes = {comum.GESTAO_PAGINA: ([("Ano 2026", "G26/")], [])}
    pastas = {"G26/": ([("01 - Janeiro", "G1/"), ("02 - Fevereiro", "G2/")], []),
              "G1/": ([], [arquivo("CONSULTA SERVIDORES.xlsx", "xlsx", "http://x/p.xlsx")]), "G2/": ([], [arquivo("Resumo.pdf", "pdf"), arquivo("OUTRA.xlsx", "xlsx")])}
    instalar(monkeypatch, c, raizes, pastas, {"http://x/p.xlsx": PESSOAL})
    gastos.gabinete(c)
    (servidor,) = registros(c, "servidor")
    assert servidor["gabinete_de"] == "joilma" and servidor["id_fonte"] == "36499"
    assert servidor["detalhes"] == {"simbolo": "FS-11", "vinculo": "COMISSIONADOS", "admissao": "2026-04-01"}
    assert servidor["url"] == comum.GESTAO_PAGINA and servidor["nome"] == "Abadi Jonathan"
    coleta = registros(c, "coleta_arquivo")[0]
    assert coleta["detalhes"]["referencia"] == "2026-01" and coleta["coletado_em"] == "2026-06-15"
    assert "gabinetes 1 servidores de 1 deputados (01/2026)" in capsys.readouterr().out


def test_gabinete_falha_sem_planilha_ou_sem_servidor_ligado_e_mantem_o_anterior(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    raizes = {comum.GESTAO_PAGINA: ([("Ano 2026", "G26/")], [])}
    pastas = {"G26/": ([("01 - Janeiro", "G1/")], []), "G1/": ([], [arquivo("Resumo.pdf", "pdf")])}
    instalar(monkeypatch, c, raizes, pastas)
    with pytest.raises(RuntimeError, match="sem planilha"):
        gastos.gabinete(c)
    pastas["G1/"] = ([], [arquivo("CONSULTA SERVIDORES.xlsx", "xlsx", "http://x/p.xlsx")])
    outro = xlsx([CAB_PESSOAL, ["1", "FULANO", "C", "01/04/2026", "FS-1 A", "x", "GAB. DEP. SEM PAR NENHUM", "x"]])
    instalar(monkeypatch, c, raizes, pastas, {"http://x/p.xlsx": outro})
    with pytest.raises(RuntimeError, match="nenhum servidor"):
        gastos.gabinete(c)
    assert registros(c, "servidor") == []


def test_gabinete_refaz_a_lista_inteira(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    c.gravar([gastos.servidor({"idDeputado": "marcos", "matricula": "99", "nome": "Saiu", "cargo": None, "simbolo": None, "vinculo": None, "admissao": None})])
    raizes = {comum.GESTAO_PAGINA: ([("Ano 2026", "G26/")], [])}
    pastas = {"G26/": ([("01 - Janeiro", "G1/")], []), "G1/": ([], [arquivo("CONSULTA SERVIDORES.xlsx", "xlsx", "http://x/p.xlsx")])}
    instalar(monkeypatch, c, raizes, pastas, {"http://x/p.xlsx": PESSOAL})
    gastos.gabinete(c)
    assert [r["id_fonte"] for r in registros(c, "servidor")] == ["36499"]


# ---------------------------------------------------------------- contratos do órgão

def test_contratos_pula_ano_encerrado_e_pasta_sem_ano_e_avisa_falha_sem_perder_o_anterior(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path, hoje=date(2025, 6, 1))
    c.gravar([gastos.coleta_arquivo("orgao", 2022, "2023-01-01")])
    anterior = gastos.contrato({"tipo": "contrato", "idFonte": "1/2025", "numero": "1/2025", "arquivos": [], "fonte": comum.CONTRATOS_PAGINA}, 2025)
    c.gravar([anterior, gastos.coleta_arquivo("orgao", 2025, "2025-01-01")])
    raizes = {comum.CONTRATOS_PAGINA: ([("Ano 2022", "C22/"), ("Outros", "CX/"), ("Ano 2025", "C25/"), ("Ano 2024", "C24/")], [])}
    pastas = {"C25/": ([("Processo nº 1-2025", "P1/")], []), "P1/": ([], [arq("EMPENHO 1-2025.pdf")]),
              "C24/": ([("Processo nº 5-2024", "P5/")], []), "P5/": ([], [arq("CONTRATO 02-2024.pdf")])}
    chamadas, _ = instalar(monkeypatch, c, raizes, pastas)
    gastos.contratos_do_orgao(c)
    assert "C22/" not in chamadas and "CX/" not in chamadas
    assert [r["id_fonte"] for r in registros(c, "contrato", 2025)] == ["1/2025"]
    assert "RR: contratos 2025: 2025 sem contrato na lista; mantém o arquivo anterior" in capsys.readouterr().err
    (novo,) = registros(c, "contrato", 2024)
    assert novo["numero"] == "02/2024" and novo["fonte_id"] == comum.F_CONTRATOS and novo["url"] == comum.CONTRATOS_PAGINA
    assert novo["detalhes"]["processo"] == "5/2024" and novo["detalhes"]["arquivos"][0]["arquivo"] == "P/CONTRATO 02-2024.pdf"
    assert registros(c, "coleta_arquivo", 2024)[0]["coletado_em"] == "2025-06-01"


def test_contratos_ano_sem_contrato_e_sem_anterior_grava_so_a_coleta(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    raizes = {comum.CONTRATOS_PAGINA: ([("Ano 2026", "C26/")], [])}
    instalar(monkeypatch, c, raizes, {"C26/": ([], [])})
    gastos.contratos_do_orgao(c)
    assert registros(c, "contrato", 2026) == [] and len(registros(c, "coleta_arquivo", 2026)) == 1


def test_contrato_com_link_expirado_nao_e_encerrado(tmp_path):
    c = coletor(tmp_path, hoje=date(2026, 6, 1))
    velho = gastos.contrato({"tipo": "contrato", "idFonte": "1/2023", "numero": "1/2023", "fonte": comum.CONTRATOS_PAGINA,
                             "arquivos": [{"url": "https://x/?wpdf_download=true&wpdf_id=1", "nome": "Contrato", "data": None}]}, 2023)
    c.gravar([velho, gastos.coleta_arquivo("orgao", 2023, "2024-01-01")])
    assert not gastos.encerrado_contrato(c, "orgao", comum.F_CONTRATOS, 2023)
    c.substituir("contrato", 2023, [gastos.contrato({"tipo": "contrato", "idFonte": "1/2023", "numero": "1/2023", "fonte": comum.CONTRATOS_PAGINA, "arquivos": []}, 2023)])
    assert gastos.encerrado_contrato(c, "orgao", comum.F_CONTRATOS, 2023)


# ---------------------------------------------------------------- licitações e contratações diretas

def test_licitacoes_le_mes_mais_novo_de_cada_tipo_e_usa_pdf_como_fonte(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path, hoje=date(2026, 6, 1))
    c.gravar([gastos.coleta_arquivo("licitacoes", 2023, "2024-01-01", referencia={})])
    anterior = gastos.licitacao({"tipo": "licitacao", "idFonte": "x", "processo": "1/2025", "objeto": "o", "fonte": comum.LICITACOES_PAGINA}, 2025)
    c.gravar([anterior])
    lic = xlsx([["PROCESSO", "OBJETO", "DATA", "SITUAÇÃO"], ["1/2026", "Obj jan", "46044", "ABERTA"]])
    direta = xlsx([["PROCEDIMENTO", "PROCESSO", "OBJETO", "VENCEDOR (ES)", "DATA", "SITUAÇÃO"], ["001/2026", "3/2026", "Limpeza", "DOALE ED 1", "46044", "HOMOLOGADA"]])
    raizes = {comum.LICITACOES_PAGINA: ([("Ano 2023", "L23/"), ("Ano 2024", "L24/"), ("Ano 2025", "L25/"), ("Ano 2026", "L26/")], [])}
    pastas = {"L23/": ([("12 - Dezembro", "L23/12")], []), "L24/": ([("03 - Março", "L24/3")], []), "L25/": ([("03 - Março", "L25/3")], []),
              "L26/": ([("01 - Janeiro", "L26/1"), ("02 - Fevereiro", "L26/2")], []),
              "L24/3": ([], [arquivo("x.pdf", "pdf")]), "L25/3": ([], []),
              "L26/1": ([], [arquivo("LICITACOES JAN.xlsx", "xlsx", "http://x/l.xlsx")]),
              "L26/2": ([], [arquivo("CONTRATACOES DIRETAS FEV.xlsx", "xlsx", "http://x/d.xlsx"), arquivo("CONTRATACOES DIRETAS FEV.pdf", "pdf", "http://x/d.pdf")])}
    chamadas, _ = instalar(monkeypatch, c, raizes, pastas, {"http://x/l.xlsx": lic, "http://x/d.xlsx": direta})
    gastos.licitacoes(c)
    assert "L23/12" not in chamadas and {"L26/1", "L26/2", "L24/3", "L25/3"} <= set(chamadas)
    grav = registros(c, "contrato", 2026)
    por_tipo = {r["tipo"]: r for r in grav}
    assert {r["url"] for r in grav} == {comum.LICITACOES_PAGINA} and {r["fonte_id"] for r in grav} == {comum.F_LICITACOES}
    assert por_tipo["licitacao"]["detalhes"]["arquivo"] == "P/LICITACOES JAN.xlsx" and por_tipo["dispensa"]["detalhes"]["arquivo"] == "P/CONTRATACOES DIRETAS FEV.pdf"
    assert por_tipo["dispensa"]["detalhes"]["referenciaDiario"] == "DOALE ED 1" and por_tipo["licitacao"]["detalhes"]["mes"] == 1
    assert por_tipo["dispensa"]["id_fonte"] == "contratacao_direta|001/2026|3/2026" and por_tipo["dispensa"]["numero"] == "3/2026"
    assert registros(c, "coleta_arquivo", 2026)[0]["detalhes"]["referencia"] == {"contratacao_direta": "2026-02", "licitacao": "2026-01"}
    assert registros(c, "contrato", 2024) == [] and [r["id_fonte"] for r in registros(c, "contrato", 2025)] == ["licitacao|x"]
    captura = capsys.readouterr()
    assert "RR: licitações 2025: 2025 sem planilha de licitações na lista; mantém o arquivo anterior" in captura.err
    assert "2026 licitações 1 e contratações diretas 1 do órgão" in captura.out


def test_licitacoes_do_ano_para_no_mes_que_completa_os_dois_tipos(tmp_path, monkeypatch):
    c = coletor(tmp_path, hoje=date(2026, 6, 1))
    lic = xlsx([["PROCESSO", "OBJETO"], ["1/2026", "A"]])
    direta = xlsx([["PROCEDIMENTO", "PROCESSO", "OBJETO"], ["001/2026", "2/2026", "B"]])
    pastas = {"M3": ([], [arquivo("LICITACOES.xlsx", "xlsx", "http://x/l.xlsx"), arquivo("DIRETAS.xlsx", "xlsx", "http://x/d.xlsx")]), "M2": ([], [])}
    chamadas, _ = instalar(monkeypatch, c, {"p": ([], [])}, pastas, {"http://x/l.xlsx": lic, "http://x/d.xlsx": direta})
    gastos.licitacoes_do_ano(c, gastos.Lista(c, "p"), 2026, [(3, "M3"), (2, "M2")])
    assert chamadas == ["M3"]
    assert registros(c, "coleta_arquivo", 2026)[0]["detalhes"]["referencia"] == {"licitacao": "2026-03", "contratacao_direta": "2026-03"}


def test_licitacoes_planilha_ja_lida_so_volta_quando_o_mes_muda_ou_na_completa(tmp_path, monkeypatch):
    lic = xlsx([["PROCESSO", "OBJETO"], ["1/2026", "A"]])
    pastas = {"M1": ([], [arquivo("LICITACOES.xlsx", "xlsx", "http://x/l.xlsx")]), "M2": ([], [arquivo("LICITACOES.xlsx", "xlsx", "http://x/l2.xlsx")])}
    conteudos = {"http://x/l.xlsx": lic, "http://x/l2.xlsx": xlsx([["PROCESSO", "OBJETO"], ["1/2026", "A"], ["2/2026", "B"]])}
    c = coletor(tmp_path, hoje=date(2026, 11, 1))
    _, baixados = instalar(monkeypatch, c, {"p": ([], [])}, pastas, conteudos)
    gastos.licitacoes_do_ano(c, gastos.Lista(c, "p"), 2026, [(1, "M1")])
    assert baixados == ["http://x/l.xlsx"]
    c2 = proximo(c)
    _, baixados = instalar(monkeypatch, c2, {"p": ([], [])}, pastas, conteudos)
    gastos.licitacoes_do_ano(c2, gastos.Lista(c2, "p"), 2026, [(1, "M1")])
    assert baixados == [] and len(registros(c2, "contrato", 2026)) == 1
    _, baixados = instalar(monkeypatch, c2, {"p": ([], [])}, pastas, conteudos)
    gastos.licitacoes_do_ano(c2, gastos.Lista(c2, "p"), 2026, [(1, "M1"), (2, "M2")])
    assert baixados == ["http://x/l2.xlsx"] and len(registros(c2, "contrato", 2026)) == 2
    c3 = proximo(c2, completa=True)
    _, baixados = instalar(monkeypatch, c3, {"p": ([], [])}, pastas, conteudos)
    gastos.licitacoes_do_ano(c3, gastos.Lista(c3, "p"), 2026, [(1, "M1"), (2, "M2")])
    assert baixados == ["http://x/l2.xlsx"]


# ---------------------------------------------------------------- PNCP

def contrato_pncp(numero, ano=2026, doc="33257856000104"):
    return {"numeroControlePNCP": f"{comum.CNPJ_ORGAO}-2-{numero:06d}/{ano}", "numeroContratoEmpenho": str(numero), "anoContrato": ano, "objetoContrato": "Locação",
            "valorGlobal": 100.5, "niFornecedor": doc, "nomeRazaoSocialFornecedor": "ACME LTDA", "dataVigenciaInicio": "2026-01-01", "dataVigenciaFim": "2027-01-01"}


def test_pncp_grava_por_ano_mantem_outras_fontes_e_ano_vazio_mantem_o_anterior(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(pncp.time, "sleep", lambda s: None)
    c = coletor(tmp_path)
    c.gravar([gastos.coleta_arquivo("pncp", 2023, "2024-01-01"), gastos.coleta_arquivo("pncp", 2024, "2025-01-01")])
    portal = gastos.contrato({"tipo": "contrato", "idFonte": "1/2026", "numero": "1/2026", "arquivos": [], "fonte": comum.CONTRATOS_PAGINA}, 2026)
    c.gravar([portal])
    c.gravar(pncp.itens_do_orgao(comum.F_PNCP, [contrato_pncp(1, 2025)], ano=2025))
    lidos = []

    def registros_pncp(coletor_, recurso, cnpj, ano):
        lidos.append(ano)
        return {2025: [], 2026: [contrato_pncp(7)]}[ano]

    monkeypatch.setattr(pncp, "registros", registros_pncp)
    gastos.contratos_no_pncp(c)
    assert lidos == [2025, 2026]
    assert [r["id_fonte"] for r in registros(c, "contrato", 2025)] == [f"{comum.CNPJ_ORGAO}-2-000001/2025"]
    assert {r["fonte_id"] for r in registros(c, "contrato", 2026)} == {comum.F_PNCP, comum.F_CONTRATOS}
    assert "contratos no PNCP 2025: PNCP devolveu lista vazia para 2025" in capsys.readouterr().err
    pncp26 = next(r for r in registros(c, "contrato", 2026) if r["fonte_id"] == comum.F_PNCP)
    assert pncp26["documento"] == "33257856000104" and pncp26["valor"] == 100.5


# ---------------------------------------------------------------- etapas

def test_etapas_e_a_releitura_completa_so_vale_sem_avisos(tmp_path):
    c = coletor(tmp_path, completa=True)
    assert [n for n, _ in c.etapas()] == ["deputados", "verbas", "diárias", "gabinete", "contratos do órgão", "licitações e contratações diretas",
                                         "contratos no PNCP", "concluir"]
    c.avisar("falha")
    gastos.concluir(c)
    assert c.completa
    c.avisos.clear()
    gastos.concluir(c)
    assert not c.completa and c.estado["completaEm"] == HOJE.isoformat()


def test_etapa_que_falha_nao_derruba_as_outras(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path)
    chamadas = []
    monkeypatch.setattr(legislativo, "deputados", lambda coletor_: chamadas.append("deputados"))
    for nome in ("verbas", "diarias", "contratos_do_orgao", "licitacoes", "contratos_no_pncp", "concluir"):
        monkeypatch.setattr(gastos, nome, lambda coletor_, nome=nome: chamadas.append(nome))

    def gabinete(coletor_):
        raise RuntimeError("pessoal fora do ar")

    monkeypatch.setattr(gastos, "gabinete", gabinete)
    assert c.rodar() == 0
    assert chamadas == ["deputados", "verbas", "diarias", "contratos_do_orgao", "licitacoes", "contratos_no_pncp", "concluir"]
    assert "estaduais-rr: gabinete: pessoal fora do ar" in capsys.readouterr().err
    assert c.estado["etapas_falhas"] == ["gabinete"]
