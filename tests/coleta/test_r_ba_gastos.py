import io
import json
import zipfile
from datetime import date

import pytest

from coleta import contratos
from coleta.estaduais import ba
from coleta.estaduais.ba import comum, gastos
from nucleo.esquemas import Parlamentar

HOJE = date(2026, 12, 7)
FIX = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"

DEPUTADOS = [
    ("910629", "Adolfo Menezes", "ADOLFO EMANUEL MONTEIRO DE MENEZES"),
    ("921263", "Alex da Piatã", "Alex da Piatã"),
    ("921264", "Jurailton Santos", "Jurailton Santos"),
]


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, hoje=HOJE, deputados=True):
    c = ba.Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    if deputados:
        c.gravar([Parlamentar(fonte_id=comum.F_DEPUTADOS, id_fonte=i, casa="alba", uf="BA", nome=n, nome_civil=civil, detalhes={"titular": True, "ordem": k})
                  for k, (i, n, civil) in enumerate(DEPUTADOS)])
    return c


def registros(c, entidade, ano=None):
    return list(c.armazem.ler(c.CHAVE, entidade, ano))


def avisos(capsys):
    return capsys.readouterr().err


def xlsx(linhas):
    textos = []

    def indice(t):
        if t not in textos:
            textos.append(t)
        return textos.index(t)

    corpo = ""
    for n, linha in enumerate(linhas, 1):
        corpo += f'<row r="{n}">' + "".join(f'<c r="{col}{n}" t="s"><v>{indice(t)}</v></c>' for col, t in linha.items()) + "</row>"
    compartilhados = "".join(f"<si><t>{t}</t></si>" for t in textos)
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        z.writestr("xl/sharedStrings.xml", f"<sst {ns}>{compartilhados}</sst>")
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>{corpo}</sheetData></worksheet>")
    return saida.getvalue()


def test_contratos_e_etapas_registrados(tmp_path):
    nomes = [c["nome"] for c in ba.Coletor.CONTRATOS]
    assert nomes[-3:] == ["estadual_ba_verba", "estadual_ba_contratos", "estadual_ba_regras"]
    for c in ba.Coletor.CONTRATOS[-3:]:
        falhas, _ = c["html"](amostra(c["nome"]))
        assert falhas == [], c["nome"]
    assert [n for n, _ in coletor(tmp_path, deputados=False).etapas()][-3:] == ["verba", "contratos do órgão", "regras da verba"]


def test_xlsx_linhas_aparam_e_descartam_vazias():
    conteudo = xlsx([{"A": " x ", "B": "  "}, {"A": "  "}, {"C": "y"}])
    assert gastos.xlsx_linhas(conteudo) == [{"A": "x"}, {"C": "y"}]


# ---------------------------------------------------------------- verba

def test_itens_verba_da_amostra():
    linhas = amostra("estadual_ba_verba")["linhas"]
    itens, sem_par = gastos.itens_verba(linhas, lambda nomes: {n: "7" for n in nomes}, 2026)
    assert itens and sem_par == set()
    primeiro = itens[0]
    assert primeiro["valor"] > 0 and 1 <= primeiro["mes"] <= 12 and primeiro["categoria"] and primeiro["fornecedor"] is None and primeiro["cnpj"] is None
    assert primeiro["fonte"].startswith("https://www.al.ba.gov.br/transparencia/verbas-idenizatorias?ano=2026&deputado=")


def test_itens_verba_sem_par_e_sem_cabecalho():
    linhas = [{"B": "N° PROCESSO", "F": "DEPUTADO (A)", "G": "CATEGORIA", "H": "VALOR (R$)", "E": "DATA"},
              {"B": "1", "E": "46235.0", "F": "  Fulano   Qualquer ", "G": "Consultorias", "H": "10500.0"},
              {"B": "2", "E": "46235.0", "F": "Adolfo Menezes", "G": "Consultorias", "H": "100.5"}]
    ids = {"Adolfo Menezes": "910629"}
    itens, sem_par = gastos.itens_verba(linhas, lambda nomes: {n: ids[n] for n in nomes if n in ids}, 2026)
    assert [i["idDeputado"] for i in itens] == ["910629"] and itens[0]["valor"] == 100.5 and itens[0]["mes"] == 8 and itens[0]["processo"] == "2"
    assert sem_par == {"Fulano Qualquer"}
    assert gastos.itens_verba([{"A": "x"}], lambda n: {}, 2026) == ([], set())


def test_despesas_verba_ids_unicos_para_linhas_repetidas():
    itens = [{"idDeputado": "1", "mes": 1, "categoria": "A", "processo": "9", "notaFiscal": None, "valor": 5.0, "fonte": "u"}] * 2
    ids = [d.id_fonte for d in gastos.despesas_verba(itens, 2026)]
    assert ids == ["1|1|A|9|None|5.0", "1|1|A|9|None|5.0#2"]


def linhas_verba(nomes):
    cab = {"B": "N° PROCESSO", "C": "N° NF", "E": "DATA", "F": "DEPUTADO (A)", "G": "CATEGORIA", "H": "VALOR (R$)"}
    return [{"B": "Transparência"}, cab] + [{"B": str(100 + k), "C": str(k), "E": "46235.0", "F": n, "G": "Consultorias", "H": "10.5"} for k, n in enumerate(nomes)]


def test_coletar_verba_grava_por_ano_e_avisa_sem_par(tmp_path, capsys):
    c = coletor(tmp_path, hoje=date(2024, 6, 1))
    pedidos = []
    c.baixar = lambda url, params=None, **k: pedidos.append((url, params["ano"])) or xlsx(linhas_verba(["Adolfo Menezes", "Fulano Qualquer"]))
    c.coletar_verba()
    assert pedidos == [(comum.VERBA_EXCEL, 2023), (comum.VERBA_EXCEL, 2024)]
    for ano in (2023, 2024):
        [d] = registros(c, "despesa", ano)
        assert d["tipo"] == "verba" and d["parlamentar"] == "910629" and d["mes"] == 8 and d["valor"] == 10.5 and d["categoria"] == "Consultorias"
        assert d["detalhes"] == {"ordem": 0, "processo": "100", "notaFiscal": "0"} and d["url"].endswith(f"?ano=2023&deputado=910629&mes=8".replace("2023", str(ano)))
        assert [r["coletado_em"] for r in registros(c, "coleta_arquivo", ano)] == ["2024-06-01"]
    assert "BA: verba 2023 sem deputado atual (1): ['Fulano Qualquer']" in avisos(capsys)


def test_coletar_verba_ano_passado_so_na_completa_e_ano_corrente_sempre(tmp_path):
    c = coletor(tmp_path, hoje=date(2025, 3, 1))
    pedidos = []
    c.baixar = lambda url, params=None, **k: pedidos.append(params["ano"]) or xlsx(linhas_verba(["Adolfo Menezes"]))
    c.coletar_verba()
    assert pedidos == [2023, 2024, 2025]
    pedidos.clear()
    c.completa = False
    c.coletar_verba()
    assert pedidos == [2025]
    pedidos.clear()
    c.completa = True
    c.coletar_verba()
    assert pedidos == [2024, 2025]


def test_coletar_verba_ano_encerrado_sem_itens_nao_grava_mas_ano_corrente_sim(tmp_path):
    c = coletor(tmp_path, hoje=date(2024, 6, 1))
    c.baixar = lambda url, params=None, **k: xlsx([{"A": "sem cabeçalho"}])
    c.coletar_verba()
    assert registros(c, "despesa", 2023) == [] and registros(c, "coleta_arquivo", 2023) == []
    assert [r["coletado_em"] for r in registros(c, "coleta_arquivo", 2024)] == ["2024-06-01"]


def test_coletar_verba_sem_deputados_levanta(tmp_path):
    with pytest.raises(RuntimeError, match="sem deputados"):
        coletor(tmp_path, deputados=False).coletar_verba()


# ---------------------------------------------------------------- contratos do órgão

def test_contratos_da_pagina_e_registro():
    itens = gastos.contratos_da_pagina(amostra("estadual_ba_contratos")["html"])
    primeiro = next(iter(itens.values()))
    assert primeiro["numero"] == "037/2026" and primeiro["inicio"] == "2026-11-01" and primeiro["valor"] == 37859.49
    assert primeiro["cnpj"] is None and primeiro["modalidade"] == "Pregão Eletrônico" and primeiro["situacao"] == "Ativo"
    assert primeiro["fonte"].endswith("/detalhar/110100012600000433") and primeiro["nomeChave"] == "LUCAS PINHEIRO MATOS LAVANDERIA"
    r = gastos.contrato(primeiro)
    assert r.id_fonte == "110100012600000433" and r.tipo == "contrato" and r.ano == 2026 and r.detalhes["modalidade"] == "Pregão Eletrônico"
    ident, item = gastos.item_contrato(r.model_dump())
    assert ident.startswith("ctr_") and item == primeiro


def pagina_contratos(*linhas):
    return "".join(
        f'<tr class="table-itens"><td><a href="/transparencia/contratos-convenios/detalhar/{i}"><span>{n}</span></a></td><td>{d}</td><td>EMPRESA {i}</td>'
        f'<td>Dispensa</td><td>Ativo</td><td>R$ 1.000,00</td><td><a>--</a></td><td><a href="/fserver/a{i}.pdf">x</a></td></tr>' for i, n, d in linhas).encode()


def test_coletar_contratos_pagina_ate_acabar_e_grava_por_ano(tmp_path):
    c = coletor(tmp_path)
    paginas = {0: pagina_contratos(("1", "001/2026", "01/02/2026"), ("2", "002/2024", "05/03/2024")), 1: pagina_contratos(("2", "002/2024", "05/03/2024"), ("3", "003/2026", "02/02/2026")),
               2: b""}
    pedidos = []

    def baixar(url, params=None, **k):
        pedidos.append(params)
        return paginas[params["page"]]

    c.baixar = baixar
    c.coletar_contratos()
    assert [p["page"] for p in pedidos] == [0, 1, 2] and pedidos[0] == {"dataInicio": "2023-01-01", "dataFim": "2026-12-31", "page": 0, "size": 200}
    assert sorted(r["id_fonte"] for r in registros(c, "contrato", 2026)) == ["1", "3"] and [r["id_fonte"] for r in registros(c, "contrato", 2024)] == ["2"]
    assert registros(c, "contrato", 2026)[0]["detalhes"]["arquivos"] == [{"url": "https://www.al.ba.gov.br/fserver/a1.pdf", "nome": "Anexo", "data": None}]
    assert [r["coletado_em"] for r in registros(c, "coleta_arquivo", 2024)] == ["2026-12-07"]


def test_coletar_contratos_ano_encerrado_nao_regrava_e_completa_regrava(tmp_path):
    c = coletor(tmp_path)
    html = {"v": pagina_contratos(("1", "001/2026", "01/02/2026"), ("2", "002/2024", "05/03/2024"))}
    c.baixar = lambda url, params=None, **k: html["v"] if params["page"] == 0 else b""
    c.completa = False
    c.coletar_contratos()
    html["v"] = pagina_contratos(("1", "001/2026-A", "01/02/2026"), ("2", "002/2024-A", "05/03/2024"))
    c.coletar_contratos()
    assert registros(c, "contrato", 2026)[0]["numero"] == "001/2026-A" and registros(c, "contrato", 2024)[0]["numero"] == "002/2024"
    c.completa = True
    c.coletar_contratos()
    assert registros(c, "contrato", 2024)[0]["numero"] == "002/2024-A"


def test_coletar_contratos_pagina_sem_linhas_levanta_e_mantem_o_gravado(tmp_path):
    c = coletor(tmp_path)
    c.baixar = lambda url, params=None, **k: pagina_contratos(("1", "001/2026", "01/02/2026")) if params["page"] == 0 else b""
    c.coletar_contratos()
    c.baixar = lambda url, params=None, **k: b""
    with pytest.raises(RuntimeError, match="sem linhas"):
        c.coletar_contratos()
    assert len(registros(c, "contrato", 2026)) == 1


# ---------------------------------------------------------------- regras da verba

def test_normas_da_verba_e_regras(tmp_path):
    html = amostra("estadual_ba_regras")["html"]
    normas = gastos.normas_da_verba(html)
    assert normas[0]["ano"] == 2023 and normas[0]["url"].startswith("https://www.al.ba.gov.br/fserver/") and normas[0]["url"].endswith(".pdf")
    c = coletor(tmp_path)
    c.baixar = lambda url, **k: html.encode()
    c.coletar_regras()
    [r] = registros(c, "regra_ressarcimento")
    assert r["ano_documento"] == 2023 and r["url_documento"] == normas[0]["url"] and r["url"] == comum.REGRAS_PAGINA and len(r["documentos"]) == len(normas)


def test_regras_sem_normas_levanta_e_nao_grava(tmp_path):
    assert gastos.normas_da_verba("<html></html>") == []
    c = coletor(tmp_path)
    c.baixar = lambda url, **k: b"<html></html>"
    with pytest.raises(RuntimeError, match="nenhuma norma"):
        c.coletar_regras()
    assert registros(c, "regra_ressarcimento") == []
