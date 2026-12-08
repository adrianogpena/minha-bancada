import csv
import io
import json
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pytest

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais import df
from coleta.estaduais.df import comum, gastos
from nucleo.armazem import Armazem

HOJE = date(2026, 12, 1)
FIX = Path(contratos.SCRIPTS).parent / "tests" / "fixtures" / "contratos"
DEPUTADOS = [{"id": "1", "nome": "Chico Vigilante", "nomeCivil": "Francisco Domingos dos Santos"},
             {"id": "2", "nome": "Doutora Jane", "nomeCivil": "Jane Klebia do Nascimento Silva Reis"},
             {"id": "3", "nome": "Robério Negreiros", "nomeCivil": "Robério Bandeira de Negreiros Filho"}]
V26, V22, QUADRO, XLSX, LICIT = "https://x/v26.csv", "https://x/v22.csv", "https://x/q.csv", "https://x/c.xlsx", "https://x/l.csv"


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def xlsx(linhas):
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


def planilha_contratos():
    cab = {"A": "N°Contrato", "B": "ProcessoSEI", "C": "Arquivo (Contrato e aditivos)", "D": "NomeDaEmpresa", "E": "ObjetoDoContrato",
           "F": "Modalidade/Contratação", "G": "CNPJ", "L": "ValorDoContrato", "M": "Ano da contratação", "N": "Data Início do Contrato",
           "O": "Data Término do contrato"}
    base = {"A": "044-25", "B": "027422/2025-61", "C": "https://x/ct.pdf", "D": "2A ESQUADRIAS LTDA", "E": "Corrimão", "F": "Dispensa",
            "G": "33.520.545/0001-88", "L": "20999.77", "M": "45936", "N": "45936", "O": "46117"}
    return cab, base


def coletor(tmp_path, hoje=HOJE, deputados=DEPUTADOS, **kw):
    c = df.Coletor(base=tmp_path / "base", hoje=hoje, registro={}, **kw)
    if deputados:
        c.gravar([comum.parlamentar(d, n) for n, d in enumerate(deputados)])
    return c


def completa_ha(tmp_path, dias):
    Armazem(tmp_path / "base").salvar_estado(comum.CHAVE, {"completaEm": (HOJE - timedelta(days=dias)).isoformat()})


def rede(c, pacotes, arquivos):
    c.baixados = []

    def json_(url, **kw):
        return {"result": {"resources": pacotes[url]}}

    def baixar(url, **kw):
        c.baixados.append(url)
        r = arquivos[url]
        if isinstance(r, Exception):
            raise r
        return r

    c.json, c.baixar = json_, baixar


def registros(c, entidade, ano=None):
    return list(c.armazem.ler(c.CHAVE, entidade, ano))


def pacotes(modificado="2026-11-26"):
    return {comum.CKAN_VERBAS: [{"name": "Verbas - 2026", "url": V26, "last_modified": modificado}, {"name": "Verbas - 2022", "url": V22, "last_modified": modificado}],
            comum.CKAN_SERVIDORES: [{"name": "2026-10", "url": QUADRO, "last_modified": "2026-11-24"}],
            comum.CKAN_CONTRATOS: [{"name": "x", "url": XLSX, "last_modified": "2026-11-18"}],
            comum.CKAN_LICITACOES: [{"name": "x", "url": LICIT, "last_modified": "2026-11-11"}]}


def arquivos():
    cab, base = planilha_contratos()
    return {V26: "\n".join(amostra("estadual_df_verbas")["linhas"]).encode("utf-8"), QUADRO: "\n".join(amostra("estadual_df_servidores")["linhas"]).encode("utf-8"),
            XLSX: xlsx([cab, base]), LICIT: "\n".join(amostra("estadual_df_licitacoes")["linhas"]).encode("cp1252")}


# ---------------------------------------------------------------- leitura das células e colunas

def test_data_da_celula():
    assert gastos.data_da_celula("45301.0") == "2024-01-10"
    assert gastos.data_da_celula("2023-05-02 00:00:00") == "2023-05-02"
    assert gastos.data_da_celula("21/03/2025") == "2025-03-21"
    assert gastos.data_da_celula("1/16/2025") == "2025-01-16"
    assert gastos.data_da_celula("02/01/2026") is None
    assert gastos.data_da_celula("02/01/2026", dia_primeiro=True) == "2026-01-02"
    assert gastos.data_da_celula("29/08/205") is None
    assert gastos.data_da_celula("") is None


def test_valor_da_celula():
    assert gastos.valor_da_celula("R$ 5.600,00") == 5600.0
    assert gastos.valor_da_celula("219.95") == 219.95
    assert gastos.valor_da_celula("500") == 500.0
    assert gastos.valor_da_celula("I- Locação") is None


def test_campo_da_coluna_nunca_le_cpf():
    assert gastos.campo_da_coluna("CPF_PARLAMENTAR") is None
    assert gastos.campo_da_coluna("CPF do(a) Deputado(a)") is None
    assert gastos.campo_da_coluna("Nome do(a) Deputado(a)") == "deputado"
    assert gastos.campo_da_coluna("Nome do Estabelecimento") == "fornecedor"
    assert gastos.campo_da_coluna("NOME_PRESTADOR") == "fornecedor"
    assert gastos.campo_da_coluna("N° do Recibo ou Nota Fiscal") == "documento"
    assert gastos.campo_da_coluna("Data do Recibo/NF") == "data"


def test_verbas_do_csv_do_contrato(tmp_path):
    linhas = gastos.linhas_verbas("\n".join(amostra("estadual_df_verbas")["linhas"]).encode("utf-8"))
    assert linhas and all("cpf" not in "".join(lin).lower() for lin in linhas)
    itens, fora = gastos.itens_verba(coletor(tmp_path, deputados=None), linhas, 2026, [DEPUTADOS[2], DEPUTADOS[1]])
    assert fora == 0 and itens
    assert all(i["valor"] and i["data"].startswith("2026-") and i["mes"] and i["categoria"] and i["fonte"] == comum.PAGINA_VERBAS for i in itens)
    assert all(set(i) >= {"idDeputado", "mes", "categoria", "fornecedor", "cnpj", "valor", "fonte"} for i in itens)


def test_verbas_do_xlsx_com_linha_deslocada_e_ano_vizinho(tmp_path):
    cab = dict(zip("ABCDEFGHIJ", ["Nome do(a) Deputado(a)", "CPF do(a) Deputado(a)", "Nome do Estabelecimento", "CNPJ", "CPF",
                                  "N° do Recibo ou Nota Fiscal", "Data do Recibo/NF", "Valor", "Classificação", "Observação"], strict=True))
    normal = dict(zip("ABCDFGHI", ["Chico Vigilante", "111.111.111-11", "POSTO X", "37.189.518/0001-25", "19562", "45659", "219.95", "Combustível"], strict=True))
    deslocada = dict(zip("ABCDEFGH", ["Chico Vigilante", "111.111.111-11", "Loja Y", "37.189.518/0001-25", "27", "45688", "6862.69", "Locação"], strict=True))
    vizinha = {**normal, "G": "46024"}
    linhas = gastos.linhas_verbas(xlsx([cab, normal, deslocada, vizinha]))
    assert [(lin["valor"], lin["data"], lin["categoria"]) for lin in linhas] == [("219.95", "2025-01-02", "Combustível"), ("6862.69", "2025-01-31", "Locação"),
                                                                                  ("219.95", "2026-01-02", "Combustível")]
    assert all("cpf" not in lin for lin in linhas)
    itens, fora = gastos.itens_verba(coletor(tmp_path, deputados=None), linhas, 2025, DEPUTADOS)
    assert fora == 1 and [i["valor"] for i in itens] == [219.95, 6862.69]
    assert itens[0]["cnpj"] == "37189518000125" and itens[1]["documento"] == "27"


def test_recursos_por_ano_escolhe_o_mais_novo():
    recursos = [{"name": "Verbas - 2023", "url": "https://x/a.xlsx", "last_modified": "2024-08-14T12:24:09"},
                {"name": "Verbas - 2023", "url": "https://x/b.csv", "last_modified": "2024-08-14T12:24:11"},
                {"name": "Verbas - 2024 (Até maio)", "url": "https://x/c.csv", "last_modified": "2024-08-14"},
                {"name": "Dicionário", "url": "https://x/d.pdf", "last_modified": "2024-08-14"}]
    assert {a: r["url"] for a, r in gastos.recursos_por_ano(recursos).items()} == {2023: "https://x/b.csv", 2024: "https://x/c.csv"}
    assert gastos.recursos_por_ano(amostra("estadual_df_ckan_verbas")["result"]["resources"])


def test_recurso_mais_novo_da_relacao_nominal():
    recursos = [{"name": "2026-09", "url": "https://x/9.csv"}, {"name": "2026-10", "url": "https://x/10.csv"}, {"name": "Dicionário", "url": "https://x/d"}]
    assert gastos.recursos_por_ano([]) == {} and gastos.recurso_mais_novo(recursos)[0] == "2026-10"
    with pytest.raises(RuntimeError):
        gastos.recurso_mais_novo([{"name": "Dicionário", "url": "https://x/d"}])


# ---------------------------------------------------------------- gabinete, contratos e licitações

def test_servidores_do_gabinete_do_contrato(tmp_path):
    c = coletor(tmp_path, deputados=None)
    linhas = list(csv.DictReader(io.StringIO("\n".join(amostra("estadual_df_servidores")["linhas"]))))
    assert gastos.servidores_do_gabinete(c, linhas, []) == []
    assert gastos.conferir_servidores(amostra("estadual_df_servidores")) == ([], [])


def test_servidores_do_gabinete_filtra_deputado_desligado_e_mesa(tmp_path):
    c = coletor(tmp_path, deputados=None)
    base = {"CargoEfetivo": "", "CategoriaEfetivo": "", "Admissao": "2020-02-03", "Desligamento": ""}
    linhas = [{**base, "Matricula": "1", "Nome": "CHICO", "CargoFuncao": "DEPUTADO DISTRITAL", "Lotacao": "GABINETE DO DEPUTADO CHICO VIGILANTE"},
              {**base, "Matricula": "2", "Nome": "ANA SOUZA", "CargoFuncao": "ASSESSOR", "Lotacao": "GABINETE DO DEPUTADO CHICO VIGILANTE"},
              {**base, "Matricula": "3", "Nome": "JOSE LIMA", "CargoFuncao": "ASSESSOR", "Lotacao": "GABINETE DO DEPUTADO CHICO VIGILANTE", "Desligamento": "2026-01-01"},
              {**base, "Matricula": "4", "Nome": "RITA", "CargoEfetivo": "ANALISTA", "CargoFuncao": "", "Lotacao": "GABINETE DA DEPUTADA DOUTORA JANE"},
              {**base, "Matricula": "5", "Nome": "PAULO", "CargoFuncao": "ASSESSOR", "Lotacao": "GABINETE DA PRESIDENCIA"},
              {**base, "Matricula": "6", "Nome": "LUIZ", "CargoFuncao": "ASSESSOR", "Lotacao": "GABINETE DO DEPUTADO NINGUEM"}]
    itens = gastos.servidores_do_gabinete(c, linhas, DEPUTADOS)
    assert [(i["idDeputado"], i["nome"], i["cargo"], i["admissao"]) for i in itens] == [("1", "Ana Souza", "Assessor", "2020-02-03"), ("2", "Rita", "Analista", "2020-02-03")]
    assert all(i["id"].startswith("srv_") for i in itens)
    assert itens == gastos.servidores_do_gabinete(c, list(reversed(linhas)), DEPUTADOS)


def test_itens_contratos_tipo_ano_e_numero_repetido():
    cab, base = planilha_contratos()
    linhas = gastos.linhas_contratos(xlsx([cab, base, {**base, "A": "ATA 1-22", "F": "Ata de Registro de Preço", "M": "44774", "N": "44774"},
                                           {**base, "A": "ACT S/N", "B": "1", "D": "A", "L": "0"}, {**base, "A": "ACT S/N", "B": "1", "D": "B", "L": "0"}]))
    por_ano = gastos.itens_contratos(linhas)
    assert sorted(por_ano) == [2022, 2025]
    contrato = next(i for i in por_ano[2025].values() if i["numero"] == "044-25")
    assert (contrato["tipo"], contrato["cnpj"], contrato["valor"], contrato["inicio"], contrato["fim"]) == ("contrato", "33520545000188", 20999.77, "2025-10-06", "2026-04-05")
    assert contrato["arquivos"][0]["url"] == "https://x/ct.pdf" and contrato["fonte"] == "https://x/ct.pdf"
    assert next(iter(por_ano[2022].values()))["tipo"] == "ata_registro"
    sem_numero = [i for i in por_ano[2025].values() if i["numero"] == "ACT S/N"]
    assert len(sem_numero) == 2 and all(i["valor"] is None for i in sem_numero)
    assert all(iid.startswith("ctr_") for v in por_ano.values() for iid in v)


def test_itens_licitacoes_do_contrato():
    por_ano = gastos.itens_licitacoes("\n".join(amostra("estadual_df_licitacoes")["linhas"]))
    itens = [i for v in por_ano.values() for i in v.values()]
    assert itens and all(i["processo"] and i["modalidade"] and i["situacao"] and i["fonte"] == comum.PAGINA_LICITACOES for i in itens)
    assert all(iid.startswith("lic_") for v in por_ano.values() for iid in v)
    assert gastos.conferir_licitacoes(amostra("estadual_df_licitacoes")) == ([], [])


def test_conferir_contratos_de_api():
    assert gastos.conferir_verbas(amostra("estadual_df_verbas")) == ([], [])
    assert gastos.conferir_contratos(amostra("estadual_df_contratos")) == ([], [])
    falhas, _ = gastos.conferir_licitacoes({"linhas": ["Processo;Objeto", "1;x"]})
    assert any("ano" in f for f in falhas)


def test_contratos_declarados_e_amostras_gravadas():
    declarados = {d["nome"] for d in df.Coletor.CONTRATOS}
    assert declarados == {"estadual_df_ckan_verbas", "estadual_df_ckan_servidores", "estadual_df_ckan_contratos", "estadual_df_ckan_licitacoes", "estadual_df_proposicoes",
                          "estadual_df_verbas", "estadual_df_servidores", "estadual_df_contratos", "estadual_df_licitacoes"}
    assert all((FIX / f"{nome}.json").exists() for nome in declarados)


# ---------------------------------------------------------------- etapas: incremental, completa velha, prazo

def test_verbas_gravam_despesas_do_ano_do_recurso(tmp_path):
    c = coletor(tmp_path)
    rede(c, pacotes(), arquivos())
    gastos.verbas(c)
    despesas = registros(c, "despesa", 2026)
    assert despesas and all(d["tipo"] == "verba" and d["fonte_id"] == comum.F_VERBAS and d["url"] == comum.PAGINA_VERBAS and d["casa"] == "cldf" for d in despesas)
    assert all(d["parlamentar"] in ("2", "3") and d["categoria"] and d["valor"] and "ordem" in d["detalhes"] for d in despesas)
    assert not registros(c, "despesa", 2022) and V22 not in c.baixados
    assert comum.coleta_lida(c, "verbas", 2026)["recurso_modificado_em"] == "2026-11-26"


def test_verbas_incremental_so_baixa_quando_o_recurso_muda(tmp_path):
    completa_ha(tmp_path, 1)
    c = coletor(tmp_path)
    rede(c, pacotes(), arquivos())
    assert not c.completa
    gastos.verbas(c)
    assert c.baixados == [V26]
    c = coletor(tmp_path, deputados=None)
    rede(c, pacotes(), arquivos())
    gastos.verbas(c)
    assert c.baixados == []
    c = coletor(tmp_path, deputados=None)
    rede(c, pacotes("2026-11-30"), arquivos())
    gastos.verbas(c)
    assert c.baixados == [V26] and comum.coleta_lida(c, "verbas", 2026)["recurso_modificado_em"] == "2026-11-30"


def test_verbas_completa_velha_baixa_de_novo(tmp_path):
    completa_ha(tmp_path, 14)
    c = coletor(tmp_path)
    assert c.completa
    rede(c, pacotes(), arquivos())
    gastos.verbas(c)
    gastos.verbas(c)
    assert c.baixados == [V26, V26]


def test_verbas_ano_encerrado_nao_e_baixado(tmp_path):
    c = coletor(tmp_path)
    c.gravar([comum.coleta_arquivo("verbas", 2023, "2025-01-01", "2024-01-01")])
    pac = pacotes()
    pac[comum.CKAN_VERBAS].append({"name": "Verbas - 2023", "url": "https://x/v23.csv", "last_modified": "2026-11-26"})
    rede(c, pac, arquivos())
    gastos.verbas(c)
    assert "https://x/v23.csv" not in c.baixados and comum.encerrado(c, "verbas", 2023)


def test_verbas_sem_lancamento_ligado_avisa_e_mantem_o_anterior(tmp_path):
    c = coletor(tmp_path, deputados=[DEPUTADOS[0]])
    rede(c, pacotes(), arquivos())
    gastos.verbas(c)
    assert not registros(c, "despesa") and any("sem lançamento ligado" in a for a in c.avisos)


def test_gabinete_troca_a_lista_e_nao_baixa_recurso_igual(tmp_path):
    completa_ha(tmp_path, 1)
    c = coletor(tmp_path)
    linhas = ["Matricula,Nome,CargoFuncao,CargoEfetivo,CategoriaEfetivo,Lotacao,Admissao,Desligamento",
              "7,ANA SOUZA,ASSESSOR,,,GABINETE DO DEPUTADO CHICO VIGILANTE,2020-02-03,"]
    rede(c, pacotes(), {**arquivos(), QUADRO: "\n".join(linhas).encode("utf-8")})
    gastos.gabinete(c)
    servidores = registros(c, "servidor")
    assert [(s["id_fonte"], s["gabinete_de"], s["nome"], s["cargo"]) for s in servidores] == [("7", "1", "Ana Souza", "Assessor")]
    assert servidores[0]["detalhes"] == {"simbolo": "Assessor", "admissao": "2020-02-03"}
    coleta = comum.coleta_lida(c, "gabinete", None)
    assert (coleta["coletado_em"], coleta["referencia"]) == ("2026-12-01", "2026-10")
    c.baixados.clear()
    gastos.gabinete(c)
    assert c.baixados == []


def test_contratos_e_licitacoes_dividem_o_arquivo_do_ano(tmp_path):
    completa_ha(tmp_path, 1)
    c = coletor(tmp_path)
    rede(c, pacotes(), arquivos())
    gastos.contratos(c)
    gastos.licitacoes(c)
    por_tipo = {"contrato": [r for r in registros(c, "contrato", 2025) if r["tipo"] == "contrato"],
                "licitacao": [r for r in registros(c, "contrato", 2022) if r["tipo"] == "licitacao"]}
    assert [r["id_fonte"] for r in por_tipo["contrato"]] == ["044-25|027422/2025-61"] and por_tipo["licitacao"]
    assert por_tipo["contrato"][0]["documento"] == "33520545000188" and por_tipo["contrato"][0]["url"] == "https://x/ct.pdf"
    assert por_tipo["contrato"][0]["detalhes"]["modalidade"] == "Dispensa"
    assert all(r["fonte_id"] == comum.F_LICITACOES for r in por_tipo["licitacao"])
    c.baixados.clear()
    gastos.contratos(c)
    gastos.licitacoes(c)
    assert c.baixados == []
    assert len(registros(c, "contrato", 2025)) == len(por_tipo["contrato"]) and len(registros(c, "contrato", 2022)) == len(por_tipo["licitacao"])


def test_licitacoes_de_ano_encerrado_ficam_como_estao(tmp_path):
    c = coletor(tmp_path)
    ano = min(gastos.itens_licitacoes("\n".join(amostra("estadual_df_licitacoes")["linhas"])))
    assert ano < HOJE.year - 1
    c.gravar([comum.coleta_arquivo("licitacoes", ano, "2025-01-01", "2024-01-01")])
    rede(c, pacotes(), arquivos())
    gastos.licitacoes(c)
    assert not registros(c, "contrato", ano) and comum.coleta_lida(c, "licitacoes", ano)["coletado_em"] == "2025-01-01"


def test_planilha_sem_item_mantem_os_arquivos_anteriores(tmp_path):
    c = coletor(tmp_path)
    rede(c, pacotes(), {**arquivos(), XLSX: xlsx([planilha_contratos()[0]])})
    with pytest.raises(RuntimeError, match="sem item"):
        gastos.contratos(c)


def test_rodar_uma_etapa_que_falha_nao_derruba_as_outras(tmp_path):
    completa_ha(tmp_path, 1)
    c = coletor(tmp_path, deputados=None)
    c.deputados_do_tse = lambda uf: [{"id": "2", "nome": "Doutora Jane", "nomeCivil": "Jane Klebia do Nascimento Silva Reis", "foto": None, "email": None,
                                      "titular": True, "partido": "PT", "fonte": "https://t/2"},
                                     {"id": "3", "nome": "Robério Negreiros", "nomeCivil": "Robério Bandeira de Negreiros Filho", "foto": None, "email": None,
                                      "titular": True, "partido": "PL", "fonte": "https://t/3"},
                                     {"id": "4", "nome": "Ricardo Vale", "nomeCivil": "Ricardo Vale da Silva", "foto": None, "email": None,
                                      "titular": True, "partido": "PT", "fonte": "https://t/4"}]
    c.post = lambda url, **kw: pytest.fail("proposições sem rede")
    arqs = {**arquivos(), XLSX: RuntimeError("fora do ar")}
    rede(c, pacotes(), arqs)

    class Vazio:
        def json(self):
            return {"content": [], "totalElements": 0, "totalPages": 0}

    c.post = lambda url, **kw: Vazio()
    c.rodar()
    assert c.estado["etapas_falhas"] == ["contratos do órgão"]
    assert registros(c, "parlamentar") and registros(c, "despesa", 2026) and registros(c, "servidor") and registros(c, "contrato")
    assert not (tmp_path / "base" / comum.CHAVE / "despesa" / "2022.jsonl").exists() and V22 not in c.baixados
    assert c.estado["recursos"].get("contratos") is None and c.estado["recursos"]["licitacoes"] == "2026-11-11"
    assert c.estado.get("completaEm") != HOJE.isoformat()
    c.baixados.clear()
    c2 = df.Coletor(base=tmp_path / "base", hoje=HOJE, registro={})
    c2.deputados_do_tse = c.deputados_do_tse
    c2.post = c.post
    rede(c2, pacotes(), arqs)
    c2.rodar()
    assert c2.baixados == [XLSX]


def test_prazo_esgotado_numa_etapa_guarda_o_que_leu_e_termina(tmp_path):
    completa_ha(tmp_path, 1)
    c = coletor(tmp_path)
    arqs = {**arquivos(), V26: PrazoEsgotado("prazo de coleta esgotado")}
    rede(c, pacotes(), arqs)
    c.rodar()
    assert c.estado["etapas_falhas"] == ["verbas"]
    assert any("prazo esgotado; sem rodar: gabinete, contratos do órgão, licitações, proposições, concluir" in a for a in c.avisos)
    assert not registros(c, "contrato") and (tmp_path / "base" / comum.CHAVE / "_estado.json").exists()


def test_concluir_marca_a_completa_so_sem_avisos(tmp_path):
    c = coletor(tmp_path)
    assert c.completa
    c.concluir()
    assert not c.completa and c.estado["completaEm"] == HOJE.isoformat()
    c = coletor(tmp_path / "outra")
    c.avisos.append("falhou")
    c.concluir()
    assert c.completa
