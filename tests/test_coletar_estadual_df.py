import csv
import io
import json
import zipfile
from datetime import date

import coleta_comum as comum
import coletar_estadual_df as df
from conftest import RAIZ

FIX = RAIZ / "tests" / "fixtures" / "contratos"
DEPUTADOS = [{"id": "1", "nome": "Chico Vigilante", "nomeCivil": "Francisco Domingos dos Santos"},
             {"id": "2", "nome": "Doutora Jane", "nomeCivil": "Jane Klebia do Nascimento Silva Reis"},
             {"id": "3", "nome": "Robério Negreiros", "nomeCivil": "Robério Bandeira de Negreiros Filho"}]


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def xlsx(linhas):
    """XLSX mínimo: cada linha é {coluna: texto}; todo texto vai em sharedStrings."""
    textos, linhas_xml = [], []
    for n, lin in enumerate(linhas, 1):
        celulas = []
        for coluna, valor in lin.items():
            textos.append(valor)
            celulas.append(f'<c r="{coluna}{n}" t="s"><v>{len(textos) - 1}</v></c>')
        linhas_xml.append(f'<row r="{n}">{"".join(celulas)}</row>')
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{ns}" xmlns:r="{rel}"><sheets><sheet name="CKAN" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{ns}"><sheetData>{"".join(linhas_xml)}</sheetData></worksheet>')
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{ns}">' + "".join(f"<si><t>{t}</t></si>" for t in textos) + "</sst>")
    return saida.getvalue()


def test_eleitos_incluem_deputado_distrital(tmp_path):
    arq = tmp_path / "DF.json"
    arq.write_text(json.dumps([
        {"cargo": "DEPUTADO DISTRITAL", "situacao": "eleito", "sequencial": "10", "nome": "FULANO DE TAL", "urna": "FULANO"},
        {"cargo": "DEPUTADO DISTRITAL", "situacao": "suplente", "sequencial": "11", "nome": "CICLANO"},
        {"cargo": "DEPUTADO FEDERAL", "situacao": "eleito", "sequencial": "12", "nome": "BELTRANO"}]), encoding="utf-8")
    assert [d["id"] for d in comum.deputados_do_tse(arq, df.TSE_FICHA)] == ["10"]


def test_data_da_celula():
    assert df.data_da_celula("45301.0") == "2024-01-10"
    assert df.data_da_celula("2023-05-02 00:00:00") == "2023-05-02"
    assert df.data_da_celula("21/03/2025") == "2025-03-21"
    assert df.data_da_celula("1/16/2025") == "2025-01-16"
    assert df.data_da_celula("02/01/2026") is None
    assert df.data_da_celula("02/01/2026", dia_primeiro=True) == "2026-01-02"
    assert df.data_da_celula("29/08/205") is None
    assert df.data_da_celula("") is None


def test_valor_da_celula():
    assert df.valor_da_celula("R$ 5.600,00") == 5600.0
    assert df.valor_da_celula("219.95") == 219.95
    assert df.valor_da_celula("500") == 500.0
    assert df.valor_da_celula("I- Locação") is None


def test_campo_da_coluna_nunca_le_cpf():
    assert df.campo_da_coluna("CPF_PARLAMENTAR") is None
    assert df.campo_da_coluna("CPF do(a) Deputado(a)") is None
    assert df.campo_da_coluna("Nome do(a) Deputado(a)") == "deputado"
    assert df.campo_da_coluna("Nome do Estabelecimento") == "fornecedor"
    assert df.campo_da_coluna("NOME_PRESTADOR") == "fornecedor"
    assert df.campo_da_coluna("N° do Recibo ou Nota Fiscal") == "documento"
    assert df.campo_da_coluna("Data do Recibo/NF") == "data"


def test_verbas_do_csv_do_contrato():
    texto = "\n".join(amostra("estadual_df_verbas")["linhas"]).encode("utf-8")
    linhas = df.linhas_verbas(texto)
    assert linhas and all("cpf" not in "".join(lin) .lower() for lin in linhas)
    itens, fora = df.itens_verba(linhas, 2026, [{"id": "3", "nome": "Robério Negreiros", "nomeCivil": "Robério Bandeira de Negreiros Filho"},
                                                  {"id": "2", "nome": "Doutora Jane", "nomeCivil": "Jane Klebia do Nascimento Silva Reis"}])
    assert fora == 0 and itens
    assert all(i["valor"] and i["data"].startswith("2026-") and i["mes"] and i["categoria"] and i["fonte"] == df.PAGINA_VERBAS for i in itens)
    assert all(set(i) >= {"idDeputado", "mes", "categoria", "fornecedor", "cnpj", "valor", "fonte"} for i in itens)


def test_verbas_do_xlsx_com_linha_deslocada_e_ano_vizinho():
    cab = dict(zip("ABCDEFGHIJ", ["Nome do(a) Deputado(a)", "CPF do(a) Deputado(a)", "Nome do Estabelecimento", "CNPJ", "CPF",
                                  "N° do Recibo ou Nota Fiscal", "Data do Recibo/NF", "Valor", "Classificação", "Observação"], strict=True))
    normal = dict(zip("ABCDFGHI", ["Chico Vigilante", "111.111.111-11", "POSTO X", "37.189.518/0001-25", "19562", "45659", "219.95", "Combustível"], strict=True))
    deslocada = dict(zip("ABCDEFGH", ["Chico Vigilante", "111.111.111-11", "Loja Y", "37.189.518/0001-25", "27", "45688", "6862.69", "Locação"], strict=True))
    vizinha = {**normal, "G": "46024"}
    linhas = df.linhas_verbas(xlsx([cab, normal, deslocada, vizinha]))
    assert [(lin["valor"], lin["data"], lin["categoria"]) for lin in linhas] == [("219.95", "2025-01-02", "Combustível"),
                                                                                  ("6862.69", "2025-01-31", "Locação"),
                                                                                  ("219.95", "2026-01-02", "Combustível")]
    assert all("cpf" not in lin for lin in linhas)
    itens, fora = df.itens_verba(linhas, 2025, DEPUTADOS)
    assert fora == 1 and [i["valor"] for i in itens] == [219.95, 6862.69]
    assert itens[0]["cnpj"] == "37189518000125" and itens[1]["documento"] == "27"


def test_recursos_por_ano_escolhe_o_mais_novo():
    recursos = [{"name": "Verbas - 2023", "url": "https://x/a.xlsx", "last_modified": "2024-08-14T12:24:09"},
                {"name": "Verbas - 2023", "url": "https://x/b.csv", "last_modified": "2024-08-14T12:24:11"},
                {"name": "Verbas - 2024 (Até maio)", "url": "https://x/c.csv", "last_modified": "2024-08-14"},
                {"name": "Dicionário", "url": "https://x/d.pdf", "last_modified": "2024-08-14"}]
    achados = df.recursos_por_ano(recursos)
    assert {a: r["url"] for a, r in achados.items()} == {2023: "https://x/b.csv", 2024: "https://x/c.csv"}
    assert df.recursos_por_ano(amostra("estadual_df_ckan_verbas")["result"]["resources"])


def test_recurso_mais_novo_da_relacao_nominal():
    recursos = [{"name": "2026-09", "url": "https://x/9.csv"}, {"name": "2026-10", "url": "https://x/10.csv"}, {"name": "Dicionário", "url": "https://x/d"}]
    assert df.recurso_mais_novo(recursos)[0] == "2026-10"


def test_servidores_do_gabinete_do_contrato():
    texto = "\n".join(amostra("estadual_df_servidores")["linhas"])
    linhas = list(csv.DictReader(io.StringIO(texto)))
    assert df.servidores_do_gabinete(linhas, []) == []
    assert df._conferir_servidores(amostra("estadual_df_servidores")) == ([], [])


def test_servidores_do_gabinete_filtra_deputado_desligado_e_mesa():
    base = {"CargoEfetivo": "", "CategoriaEfetivo": "", "Admissao": "2020-02-03", "Desligamento": ""}
    linhas = [{**base, "Matricula": "1", "Nome": "CHICO", "CargoFuncao": "DEPUTADO DISTRITAL", "Lotacao": "GABINETE DO DEPUTADO CHICO VIGILANTE"},
              {**base, "Matricula": "2", "Nome": "ANA SOUZA", "CargoFuncao": "ASSESSOR", "Lotacao": "GABINETE DO DEPUTADO CHICO VIGILANTE"},
              {**base, "Matricula": "3", "Nome": "JOSE LIMA", "CargoFuncao": "ASSESSOR", "Lotacao": "GABINETE DO DEPUTADO CHICO VIGILANTE", "Desligamento": "2026-01-01"},
              {**base, "Matricula": "4", "Nome": "RITA", "CargoEfetivo": "ANALISTA", "CargoFuncao": "", "Lotacao": "GABINETE DA DEPUTADA DOUTORA JANE"},
              {**base, "Matricula": "5", "Nome": "PAULO", "CargoFuncao": "ASSESSOR", "Lotacao": "GABINETE DA PRESIDENCIA"},
              {**base, "Matricula": "6", "Nome": "LUIZ", "CargoFuncao": "ASSESSOR", "Lotacao": "GABINETE DO DEPUTADO NINGUEM"}]
    itens = df.servidores_do_gabinete(linhas, DEPUTADOS)
    assert [(i["idDeputado"], i["nome"], i["cargo"], i["admissao"]) for i in itens] == [
        ("1", "Ana Souza", "Assessor", "2020-02-03"), ("2", "Rita", "Analista", "2020-02-03")]
    assert all(i["id"].startswith("srv_") for i in itens)
    assert itens == df.servidores_do_gabinete(list(reversed(linhas)), DEPUTADOS)


def test_itens_contratos_tipo_ano_e_numero_repetido():
    cab = {"A": "N°Contrato", "B": "ProcessoSEI", "C": "Arquivo (Contrato e aditivos)", "D": "NomeDaEmpresa", "E": "ObjetoDoContrato",
           "F": "Modalidade/Contratação", "G": "CNPJ", "L": "ValorDoContrato", "M": "Ano da contratação", "N": "Data Início do Contrato",
           "O": "Data Término do contrato"}
    base = {"A": "044-25", "B": "027422/2025-61", "C": "https://x/ct.pdf", "D": "2A ESQUADRIAS LTDA", "E": "Corrimão", "F": "Dispensa",
            "G": "33.520.545/0001-88", "L": "20999.77", "M": "45936", "N": "45936", "O": "46117"}
    linhas = df.linhas_contratos(xlsx([cab, base, {**base, "A": "ATA 1-22", "F": "Ata de Registro de Preço", "M": "44774", "N": "44774"},
                                       {**base, "A": "ACT S/N", "B": "1", "D": "A", "L": "0"}, {**base, "A": "ACT S/N", "B": "1", "D": "B", "L": "0"}]))
    por_ano = df.itens_contratos(linhas)
    assert sorted(por_ano) == [2022, 2025]
    contrato = next(i for i in por_ano[2025].values() if i["numero"] == "044-25")
    assert (contrato["tipo"], contrato["cnpj"], contrato["valor"], contrato["inicio"], contrato["fim"]) == ("contrato", "33520545000188", 20999.77, "2025-10-06", "2026-04-05")
    assert contrato["arquivos"][0]["url"] == "https://x/ct.pdf" and contrato["fonte"] == "https://x/ct.pdf"
    assert next(iter(por_ano[2022].values()))["tipo"] == "ata_registro"
    sem_numero = [i for i in por_ano[2025].values() if i["numero"] == "ACT S/N"]
    assert len(sem_numero) == 2 and all(i["valor"] is None for i in sem_numero)


def test_itens_licitacoes_do_contrato():
    por_ano = df.itens_licitacoes("\n".join(amostra("estadual_df_licitacoes")["linhas"]))
    itens = [i for v in por_ano.values() for i in v.values()]
    assert itens and all(i["processo"] and i["modalidade"] and i["situacao"] and i["fonte"] == df.PAGINA_LICITACOES for i in itens)
    assert all(iid.startswith("lic_") for v in por_ano.values() for iid in v)
    assert df._conferir_licitacoes(amostra("estadual_df_licitacoes")) == ([], [])


def test_conferir_contratos_de_api():
    assert df._conferir_verbas(amostra("estadual_df_verbas")) == ([], [])
    assert df._conferir_contratos(amostra("estadual_df_contratos")) == ([], [])
    falhas, _ = df._conferir_licitacoes({"linhas": ["Processo;Objeto", "1;x"]})
    assert any("Ano" in f or "ano" in f for f in falhas)


def test_coletar_grava_o_que_a_fonte_traz_e_nao_baixa_de_novo(tmp_path, monkeypatch):
    csv_verbas = "\n".join(amostra("estadual_df_verbas")["linhas"]).encode("utf-8")
    csv_serv = "\n".join(amostra("estadual_df_servidores")["linhas"]).encode("utf-8")
    pacotes = {df.CKAN_VERBAS: [{"name": "Verbas - 2026", "url": "https://x/v26.csv", "last_modified": "2026-11-26"},
                                {"name": "Verbas - 2022", "url": "https://x/v22.csv", "last_modified": "2026-11-26"}],
               df.CKAN_SERVIDORES: [{"name": "2026-10", "url": "https://x/q.csv", "last_modified": "2026-11-24"}],
               df.CKAN_CONTRATOS: [{"name": "x", "url": "https://x/c.xlsx", "last_modified": "2026-11-18"}],
               df.CKAN_LICITACOES: [{"name": "x", "url": "https://x/l.csv", "last_modified": "2026-11-11"}]}
    arquivos = {"https://x/v26.csv": csv_verbas, "https://x/q.csv": csv_serv,
                "https://x/l.csv": "\n".join(amostra("estadual_df_licitacoes")["linhas"]).encode("cp1252")}
    baixados = []

    def baixar(s, recurso):
        baixados.append(recurso["url"])
        if recurso["url"] == "https://x/c.xlsx":
            raise RuntimeError("fora do ar")
        return arquivos[recurso["url"]]

    deputados = [{"id": "2", "nome": "Doutora Jane", "nomeCivil": "Jane Klebia do Nascimento Silva Reis", "foto": None, "email": None, "titular": True},
                 {"id": "3", "nome": "Robério Negreiros", "nomeCivil": "Robério Bandeira de Negreiros Filho", "foto": None, "email": None, "titular": True}]
    monkeypatch.setattr(comum, "DADOS", tmp_path)
    monkeypatch.setattr(df, "deputados_do_tse", lambda: deputados)
    monkeypatch.setattr(df, "pacote", lambda s, url: pacotes[url])
    monkeypatch.setattr(df, "baixar", baixar)
    monkeypatch.setattr(df, "_post_ple", lambda s, url, corpo: {"content": [], "totalElements": 0, "totalPages": 0})
    df.coletar()
    pasta = tmp_path / "DF"
    verbas = json.loads((pasta / "verbas_2026.json").read_text(encoding="utf-8"))
    assert verbas["recursoModificadoEm"] == "2026-11-26" and verbas["itens"] and verbas["fonte"] == df.PAGINA_VERBAS
    assert not (pasta / "verbas_2022.json").exists() and "https://x/v22.csv" not in baixados
    assert (pasta / "deputados.json").exists() and (pasta / "licitacoes_2022.json").exists() and not list(pasta.glob("orgao_*.json"))
    baixados.clear()
    df.coletar()
    assert "https://x/v26.csv" not in baixados
    assert comum.ano_encerrado(2022, date(2026, 12, 1), pasta / "licitacoes_2022.json")


def test_autores_ple_separa_deputados_e_deixa_orgaos_de_fora():
    assert df.autores_ple("Deputado Pepa, Deputada Doutora Jane, Deputado Pepa") == ["Deputado Pepa", "Deputada Doutora Jane"]
    assert df.autores_ple("Deputado Martins Machado, Mesa Diretora") == ["Deputado Martins Machado"]
    assert df.autores_ple("Deputado João Cardoso ") == ["Deputado João Cardoso"]
    assert df.autores_ple("Poder Executivo") == []
    assert df.autores_ple("Comissão de Economia, Orçamento e Finanças") == []
    assert df.autores_ple(None) == []


def test_itens_proposicoes_ple_so_com_deputado_distrital():
    base = amostra("estadual_df_proposicoes")["content"][0]
    itens = [{**base, "id": 1, "autoria": "Deputada Doutora Jane, Deputado Robério Negreiros"},
             {**base, "id": 2, "autoria": "Poder Executivo", "siglaNumeroAno": "PL 9/2026"},
             {**base, "id": 3, "autoria": "Deputado Robério Negreiros", "siglaNumeroAno": "PL 40876"}]
    materias = df.itens_proposicoes_ple(itens, DEPUTADOS, {1: df.PAGINA_DOCUMENTO_PLE + "7"})
    assert list(materias) == ["1"]
    m = materias["1"]
    assert (m["tipo"], m["tipoDescricao"], m["numero"], m["ano"]) == ("PL", "Projeto de Lei", 2541, 2026)
    assert m["idsDeputados"] == ["2", "3"] and m["idsAutores"] == ["Deputada Doutora Jane", "Deputado Robério Negreiros"]
    assert m["linkTexto"] == m["fonte"] == "https://ple.cl.df.gov.br/#/visualizar-documento/7" and m["emTramitacao"] is None


def test_coletar_proposicoes_confere_total_e_nao_busca_link_de_novo(tmp_path, monkeypatch):
    base = amostra("estadual_df_proposicoes")["content"][0]
    chamadas = []

    def post(s, url, corpo):
        chamadas.append((url.split("?")[0], corpo))
        if url.startswith(df.FILTRO_PLE):
            if corpo.get("tipoProposicao") != "Projeto de Lei":
                return {"content": [], "totalElements": 0, "totalPages": 0}
            return {"content": [{**base, "id": 1, "autoria": "Deputado Robério Negreiros"}], "totalElements": 1, "totalPages": 1}
        return {"content": [{"id": 50, "idProposicao": 1, "nomeTipoDocumento": "Despacho"}, {"id": 40, "idProposicao": 1, "nomeTipoDocumento": "Projeto de Lei"}]}

    monkeypatch.setattr(df, "_post_ple", post)
    monkeypatch.setattr(df, "PAUSA_PLE", 0)
    pasta = tmp_path
    df.coletar_proposicoes(None, DEPUTADOS, pasta, date(2026, 12, 1))
    assert sorted(p.name for p in pasta.glob("materias_*.json")) == ["materias_2023.json", "materias_2024.json", "materias_2025.json", "materias_2026.json"]
    materias = json.loads((pasta / "materias_2026.json").read_text(encoding="utf-8"))["materias"]
    assert materias["1"]["linkTexto"].endswith("/visualizar-documento/40")
    chamadas.clear()
    df.coletar_proposicoes(None, DEPUTADOS, pasta, date(2026, 12, 1))
    assert not [c for c in chamadas if c[0] == df.DOCUMENTOS_PLE]
    assert comum.ano_encerrado(2023, date(2026, 12, 1), pasta / "materias_2023.json")

    def incompleto(s, url, corpo):
        return {"content": [], "totalElements": 3, "totalPages": 1}

    monkeypatch.setattr(df, "_post_ple", incompleto)
    antes = (pasta / "materias_2026.json").read_text(encoding="utf-8")
    df.coletar_proposicoes(None, DEPUTADOS, pasta, date(2026, 12, 1))
    assert (pasta / "materias_2026.json").read_text(encoding="utf-8") == antes
