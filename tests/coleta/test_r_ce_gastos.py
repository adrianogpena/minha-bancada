import base64
import json
from datetime import date

import pytest

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais.ce import Coletor, comum, gastos, legislativo
from nucleo import ids
from nucleo.armazem import Armazem

HOJE = date(2026, 12, 7)
FIX = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"

DEPUTADOS = [
    ("agenor-neto", "Agenor Neto", "Agenor Gomes de Araújo Neto"),
    ("ap-luiz-henrique", "Ap Luiz Henrique", "Luiz Henrique Castelo Lima"),
    ("dra-silvana", "Dra. Silvana", "Silvana Oliveira de Sousa"),
]
VDP_CABECALHO = [";;;", "DEPUTADO;PERIODO;EMPENHO;DESCRICAO;CNPJ;CREDOR;VALOR"]


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, baixar=None, hoje=HOJE, completa=False, **kw):
    c = Coletor(base=tmp_path / "base", hoje=hoje, registro={}, **kw)
    c.completa = completa
    c.baixar = baixar or (lambda url, **k: pytest.fail(f"rede inesperada: {url}"))
    c.json = lambda url, **k: pytest.fail(f"rede inesperada: {url}")
    return c


def semear(c):
    c.gravar([legislativo.parlamentar(i, f"{comum.SITE}/deputados/{i}", nome, civil, None, None, None, True, k)
              for k, (i, nome, civil) in enumerate(DEPUTADOS)])


def lidos(c, entidade, ano=None):
    return list(Armazem(c.base).ler(comum.CHAVE, entidade, ano))


def csv_vdp(mes, ano=2026):
    linhas = [*VDP_CABECALHO,
              f"DEP AGENOR NETO;{mes}/{ano};{ano}NE1;ALIMENTACAO  DO MES;47866934000174;TICKET SERVICOS S/A;4.000,00",
              f"DEP FULANO DE TAL;{mes}/{ano};{ano}NE2;COMBUSTIVEL;;POSTO X;1,00"]
    return "\n".join(linhas) + "\n"


def semear_verbas(c, meses, ano=2026, marcar=True):
    itens = []
    for mes in meses:
        itens += gastos.itens_vdp(gastos.linhas_csv(csv_vdp(mes, ano), "DEPUTADO"), {"DEP AGENOR NETO": "agenor-neto"},
                                  f"{comum.VDP_PAGINA}?mes={mes}&ano={ano}")[0]
        itens[-1]["valor"] = float(mes)
    c.gravar(gastos.verbas(itens, ano))
    if marcar:
        c.gravar([gastos.coleta_arquivo("verbas", ano, "2026-12-01")])


def pedidos_csv(pedidos):
    def baixar(url, **k):
        pedidos.append((url, k.get("params")))
        mes, ano = int(k["params"]["mes"]), k["params"]["ano"]
        return csv_vdp(mes, ano).encode("utf-8")
    return baixar


# ---------------------------------------------------------------- leitores

def test_vdp_itens():
    linhas = gastos.linhas_csv(amostra("estadual_ce_vdp")["csv"], "DEPUTADO")
    itens, sem_par = gastos.itens_vdp(linhas, {"DEP AGENOR NETO": "agenor-neto"}, "http://fonte")
    assert itens[0]["idDeputado"] == "agenor-neto" and itens[0]["mes"] == 10 and itens[0]["valor"] == 4000.0
    assert itens[0]["categoria"] is None
    assert itens[0]["descricao"].startswith("REFERE-SE A DISPONIBILIZACAO DO BENEFICIO ALIMENTACAO")
    assert itens[0]["cnpj"] == "47866934000174" and itens[0]["fonte"] == "http://fonte" and itens[0]["fornecedor"] == "TICKET SERVICOS S/A"
    assert "AGENOR NETO" not in sem_par


def test_vdp_sem_par_e_cabecalho_sem_dados():
    itens, sem_par = gastos.itens_vdp([{"DEPUTADO": "DEP FULANO", "PERIODO": "10/2026", "VALOR": "1,00"}], {}, "f")
    assert itens == [] and sem_par == {"FULANO"}
    assert gastos.linhas_csv(";;;\nDEPUTADO;PERIODO;EMPENHO;DESCRICAO;CNPJ;CREDOR;VALOR\n", "DEPUTADO") == []


def test_remuneracao_so_deputados():
    linhas = gastos.linhas_csv(amostra("estadual_ce_pessoal")["csv"], "NOME")
    itens, _ = gastos.itens_remuneracao(linhas, {linha["NOME"]: "agenor-neto" for linha in linhas}, 2026, 9)
    assert itens[0]["idDeputado"] == "agenor-neto" and itens[0]["bruto"] == 39993.14 and itens[0]["liquido"] == 30621.93
    assert itens[0]["componentes"]["descontosLegais"] == 9371.21 and itens[0]["mes"] == 9
    assert itens[0]["fonte"].endswith("pessoal?mes=09&ano=2026")
    assert gastos.itens_remuneracao([{"NOME": "SEM PAR", "CATEGORIA": "DEPUTADOS"}, {"NOME": "X", "CATEGORIA": "SERVIDOR"}], {}, 2026, 1) == ([], {"SEM PAR"})


def test_diarias():
    linhas = gastos.linhas_csv(amostra("estadual_ce_diarias")["csv"], "BENEFICIARIO")
    nome = linhas[0]["BENEFICIARIO"]
    itens, sem_par = gastos.itens_diarias(linhas, {nome: "agenor-neto"}, 2026)
    assert itens[0]["idDeputado"] == "agenor-neto" and itens[0]["data"] == "2026-10-19" and itens[0]["valor"] == 360.0
    assert nome not in sem_par and len(sem_par) == len({linha["BENEFICIARIO"] for linha in linhas}) - 1
    itens, sem_par = gastos.itens_diarias([{"BENEFICIARIO": "A", "DATA PAGAMENTO": "xx", "VALOR": "abc"}, {"BENEFICIARIO": "B"}], {"A": "dep-a"}, 2026)
    assert sem_par == {"B"} and itens[0]["data"] is None and itens[0]["valor"] is None and itens[0]["motivo"] is None


def test_contratos_registrados_e_conferidos():
    nomes = {x["nome"] for x in Coletor.CONTRATOS}
    assert {"estadual_ce_vdp", "estadual_ce_pessoal", "estadual_ce_diarias", "estadual_ce_deputados"} <= nomes
    for item in gastos.CONTRATOS_GASTOS:
        assert item["html"](amostra(item["nome"])) == ([], [])


def test_etapas_de_gastos_ficam_depois_dos_deputados_e_antes_de_concluir(tmp_path):
    rotulos = [r for r, _ in coletor(tmp_path).etapas()]
    assert rotulos[:3] == ["deputados", "votações", "proposições"] and rotulos[-1] == "concluir"
    assert rotulos[3:-1] == ["verba", "remuneração", "diárias", "contratos e atas", "regras da VDP", "gabinete"]


# ---------------------------------------------------------------- verba (mensal, incremental)

def test_meses_a_ler(tmp_path):
    c = coletor(tmp_path)
    assert gastos.meses_a_ler(c, "verbas", 2026, "verba") == list(range(1, 13))
    semear_verbas(c, range(1, 10))
    assert gastos.meses_a_ler(c, "verbas", 2026, "verba") == [10, 11, 12]
    semear_verbas(c, [10, 11, 12])
    assert gastos.meses_a_ler(c, "verbas", 2026, "verba") == [11, 12]
    c.completa = True
    assert gastos.meses_a_ler(c, "verbas", 2026, "verba") == list(range(1, 13))
    assert gastos.meses_a_ler(c, "verbas", 2027, "verba") == []


def test_verba_incremental_le_so_meses_que_faltam_e_recentes(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(gastos, "ANO_VDP", 2026)
    pedidos = []
    c = coletor(tmp_path, pedidos_csv(pedidos))
    semear(c)
    semear_verbas(c, range(1, 10))
    gastos.verba(c)
    assert sorted(p["mes"] for _, p in pedidos) == [10, 11, 12] and all(u == gastos.CSV_VDP and p["ano"] == 2026 for u, p in pedidos)
    itens = [gastos.item_verba(r) for r in gastos.despesas_gravadas(c, 2026, "verba")]
    assert [i["mes"] for i in itens] == list(range(1, 13))
    assert [i["valor"] for i in itens[:9]] == [float(m) for m in range(1, 10)] and itens[9]["valor"] == 4000.0
    assert itens[11]["fonte"] == f"{comum.VDP_PAGINA}?mes=12&ano=2026" and itens[11]["cnpj"] == "47866934000174"
    assert all(d["tipo"] == "verba" for d in lidos(c, "despesa", 2026))
    assert "VDP sem deputado atual (1): ['FULANO DE TAL']" in capsys.readouterr().err
    pedidos.clear()
    gastos.verba(c)
    assert sorted(p["mes"] for _, p in pedidos) == [11, 12]


def test_verba_completa_velha_le_todos_os_meses_e_anos_encerrados_ficam(tmp_path, monkeypatch):
    monkeypatch.setattr(gastos, "ANO_VDP", 2024)
    pedidos = []
    c = coletor(tmp_path, pedidos_csv(pedidos), completa=True)
    semear(c)
    c.gravar(gastos.verbas([{"idDeputado": "agenor-neto", "mes": 5, "valor": 9.0, "fonte": f"{comum.VDP_PAGINA}?mes=5&ano=2024"}], 2024))
    c.gravar([gastos.coleta_arquivo("verbas", 2024, "2025-01-10")])
    gastos.verba(c)
    assert {p["ano"] for _, p in pedidos} == {2025, 2026} and len(pedidos) == 24
    assert [gastos.item_verba(r)["valor"] for r in gastos.despesas_gravadas(c, 2024, "verba")] == [9.0]
    assert len(lidos(c, "despesa", 2025)) == 12 and len(lidos(c, "despesa", 2026)) == 12


def test_verba_mes_com_falha_avisa_e_mantem_o_que_havia(tmp_path, monkeypatch):
    monkeypatch.setattr(gastos, "ANO_VDP", 2026)
    c = coletor(tmp_path, completa=True)
    semear(c)
    semear_verbas(c, [2])

    def baixar(url, **k):
        if k["params"]["mes"] == 2:
            raise RuntimeError("fora do ar")
        return csv_vdp(k["params"]["mes"]).encode("utf-8")

    c.baixar = baixar
    gastos.verba(c)
    assert any("CE: verba 2026-02: fora do ar" in a for a in c.avisos)
    itens = [gastos.item_verba(r) for r in gastos.despesas_gravadas(c, 2026, "verba")]
    assert len(itens) == 12 and next(i for i in itens if i["mes"] == 2)["valor"] == 2.0


def test_verba_prazo_esgotado_grava_o_lido_e_levanta(tmp_path, monkeypatch):
    monkeypatch.setattr(gastos, "ANO_VDP", 2026)

    def baixar(url, **k):
        if k["params"]["mes"] >= 3:
            raise PrazoEsgotado("prazo de coleta esgotado")
        return csv_vdp(k["params"]["mes"]).encode("utf-8")

    c = coletor(tmp_path, baixar, hoje=date(2026, 4, 10), completa=True)
    semear(c)
    with pytest.raises(PrazoEsgotado):
        gastos.verba(c)
    assert [gastos.item_verba(r)["mes"] for r in gastos.despesas_gravadas(c, 2026, "verba")] == [1, 2]
    assert gastos.marca_de(c.armazem, "verbas", 2026) is not None


def test_verba_sem_deputados_levanta(tmp_path):
    with pytest.raises(RuntimeError, match="sem deputados"):
        gastos.verba(coletor(tmp_path))


# ---------------------------------------------------------------- remuneração e diárias

def test_remuneracao_so_deputados_ligados(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(gastos, "ANO_REMUNERACAO", 2026)
    texto = ("MATRICULA;NOME;CATEGORIA;DESCONTOS LEGAIS;REMUNERACAO BRUTA;REMUNERACAO LIQUIDA\n"
             "1;AGENOR GOMES DE ARAUJO NETO;DEPUTADOS;1.000,00;10.000,00;9.000,00\n"
             "2;FULANO DE TAL;DEPUTADOS;1,00;2,00;1,00\n3;BELTRANO;SERVIDOR;1,00;2,00;1,00\n")
    pedidos = []
    c = coletor(tmp_path, lambda url, **k: pedidos.append((url, k["params"])) or texto.encode("utf-8"), hoje=date(2026, 2, 10))
    semear(c)
    gastos.remuneracao(c)
    assert sorted(pedidos, key=lambda p: p[1]["mes"]) == [(gastos.CSV_PESSOAL, {"mes": "01", "ano": 2026}), (gastos.CSV_PESSOAL, {"mes": "02", "ano": 2026})]
    itens = [gastos.item_remuneracao(r) for r in gastos.despesas_gravadas(c, 2026, "remuneracao")]
    assert [i["mes"] for i in itens] == [1, 2] and {i["idDeputado"] for i in itens} == {"agenor-neto"}
    assert itens[0]["bruto"] == 10000.0 and itens[0]["liquido"] == 9000.0 and itens[0]["componentes"] == {"descontosLegais": 1000.0}
    assert "remuneração sem deputado atual (1): ['FULANO DE TAL']" in capsys.readouterr().err


def csv_diarias(ano):
    return (f"BENEFICIARIO;DESCRICAO;DATA PAGAMENTO;EMPENHO;VALOR\nDEP AGENOR NETO;DIARIA PARA   BRASILIA;19/10/{ano};{ano}NE9;360.00\n"
            f"OUTRO SERVIDOR;DIARIA;19/10/{ano};{ano}NE8;100.00\n")


def test_diarias_um_pedido_por_ano_e_ano_anterior_so_quando_precisa(tmp_path, monkeypatch):
    monkeypatch.setattr(gastos, "ANO_REMUNERACAO", 2025)
    pedidos = []
    c = coletor(tmp_path, lambda url, **k: pedidos.append(k["params"]["ano"]) or csv_diarias(k["params"]["ano"]).encode("utf-8"))
    semear(c)
    gastos.diarias_etapa(c)
    assert sorted(pedidos) == [2025, 2026]
    for ano in (2025, 2026):
        [item] = [gastos.item_diaria(r) for r in gastos.despesas_gravadas(c, ano, "diaria")]
        assert item["idDeputado"] == "agenor-neto" and item["motivo"] == "DIARIA PARA BRASILIA" and item["data"] == f"{ano}-10-19"
        assert item["valor"] == 360.0 and item["fonte"] == f"{comum.DIARIAS_PAGINA}?ano={ano}"
    pedidos.clear()
    gastos.diarias_etapa(c)
    assert pedidos == [2026]
    c.completa = True
    pedidos.clear()
    gastos.diarias_etapa(c)
    assert sorted(pedidos) == [2025, 2026]
    c.completa = False
    c.hoje = date(2027, 1, 5)
    pedidos.clear()
    gastos.diarias_etapa(c)
    assert sorted(pedidos) == [2026, 2027]


def test_diarias_ano_encerrado_nao_baixa(tmp_path, monkeypatch):
    monkeypatch.setattr(gastos, "ANO_REMUNERACAO", 2024)
    pedidos = []
    c = coletor(tmp_path, lambda url, **k: pedidos.append(k["params"]["ano"]) or csv_diarias(k["params"]["ano"]).encode("utf-8"), completa=True)
    semear(c)
    c.gravar([gastos.coleta_arquivo("diarias", 2024, "2025-01-10")])
    gastos.diarias_etapa(c)
    assert sorted(pedidos) == [2025, 2026]


# ---------------------------------------------------------------- contratos e atas do órgão

def linha_contrato(**extra):
    base = {"id_contrato": 7, "especie_contrato": "CONTRATO", "contratado_contrato": "EMPRESA  X LTDA", "cpfcnpj_contrato": "47866934000174",
            "valorvencedor_contrato": "1.000,50", "objeto_contrato": "Servico  de teste", "iniciovigencia_contrato": "01/02/2025",
            "fimvigencia_contrato": "31/01/2026", "numero_contrato": "10", "ano_contrato": 2025, "aditivos": [{}, {}]}
    return {**base, **extra}


def test_tipo_orgao():
    assert gastos.tipo_orgao("ATA DE REGISTRO DE PRECOS") == "ata_registro"
    assert gastos.tipo_orgao("Ata  de  registro") == "ata_registro"
    assert gastos.tipo_orgao("CONTRATO") == "contrato"
    assert gastos.tipo_orgao(None) == "contrato"


def test_itens_do_orgao_contrato_ata_e_repeticao_por_lote():
    linhas = [linha_contrato(), linha_contrato(), linha_contrato(id_contrato=8, especie_contrato="ATA DE REGISTRO DE PRECO", cpfcnpj_contrato="123"),
              {"numero_contrato": "1"}, linha_contrato(id_contrato=None)]
    itens = gastos.itens_do_orgao(linhas)
    assert len(itens) == 2
    contrato = next(i for i in itens.values() if i["idFonte"] == "7")
    ata = next(i for i in itens.values() if i["idFonte"] == "8")
    assert contrato["tipo"] == "contrato" and contrato["numero"] == "10/2025" and contrato["fornecedor"] == "EMPRESA X LTDA"
    assert contrato["cnpj"] == "47866934000174" and contrato["valor"] == 1000.5 and contrato["inicio"] == "2025-02-01" and contrato["fim"] == "2026-01-31"
    assert contrato["aditivos"] == 2 and contrato["objeto"] == "Servico de teste" and contrato["fonte"] == comum.CONTRATOS_PAGINA
    assert ata["tipo"] == "ata_registro" and ata["cnpj"] is None
    assert all(k.startswith("ctr_") for k in itens)
    assert list(itens)[0] == ids.gerar_id("ctr", "alece_ce_contrato", "7")


def test_itens_do_orgao_ano_absurdo_vale_como_ausente_sem_mudar_o_id():
    [(iid, item)] = gastos.itens_do_orgao([linha_contrato(iniciovigencia_contrato="26/06/0202")]).items()
    assert item["inicio"] is None and item["fim"] == "2026-01-31"
    assert list(gastos.itens_do_orgao([linha_contrato()])) == [iid]


def test_contratos_do_ano_pagina_ate_a_ultima(tmp_path):
    respostas = {1: {"data": [{"id_contrato": 1}], "pagination": {"last_page": 2}}, 2: {"data": [{"id_contrato": 2}], "pagination": {"last_page": 2}}}
    pedidos = []
    c = coletor(tmp_path)
    c.json = lambda url, **k: pedidos.append(k["params"]) or respostas[k["params"]["page"]]
    assert gastos.contratos_do_ano(c, 2025) == [{"id_contrato": 1}, {"id_contrato": 2}]
    assert pedidos == [{"ano_contrato": 2025, "page": 1}, {"ano_contrato": 2025, "page": 2}]
    c.json = lambda url, **k: {"data": None}
    assert gastos.contratos_do_ano(c, 2025) == []


def test_orgao_ano_encerrado_lista_vazia_e_gravacao(tmp_path):
    c = coletor(tmp_path, hoje=date(2026, 11, 3))
    c.gravar([gastos.contrato(next(iter(gastos.itens_do_orgao([linha_contrato()]).values())), ano) for ano in (2023, 2025)])
    c.gravar([gastos.coleta_arquivo("orgao", 2023, "2024-01-01")])
    pedidos = []
    c.json = lambda url, **k: pedidos.append(k["params"]["ano_contrato"]) or {"data": [linha_contrato()] if k["params"]["ano_contrato"] in (2024, 2026) else []}
    for etapa, funcao in gastos.etapas(c):
        if etapa == "contratos e atas":
            funcao()
    assert pedidos == [2024, 2025, 2026]
    assert any("contratos 2025: API devolveu lista vazia" in a for a in c.avisos)
    assert len(lidos(c, "contrato", 2025)) == 1 and len(lidos(c, "contrato", 2023)) == 1
    for ano in (2024, 2026):
        [r] = lidos(c, "contrato", ano)
        assert r["id_fonte"] == "7" and r["ano"] == ano and r["detalhes"]["tipo"] == "contrato" and r["tipo"] == "contrato" and r["documento"] == "47866934000174"
        assert gastos.marca_de(c.armazem, "orgao", ano)["coletado_em"] == "2026-11-03"


def test_orgao_erro_da_api_vira_aviso_do_ano(tmp_path):
    c = coletor(tmp_path, hoje=date(2026, 11, 3))

    def api(url, **k):
        raise RuntimeError("API fora")

    c.json = api
    [funcao] = [f for r, f in gastos.etapas(c) if r == "contratos e atas"]
    funcao()
    assert [a for a in c.avisos if "API fora" in a] == [f"CE: contratos e atas {ano}: API fora" for ano in range(2023, 2027)]


# ---------------------------------------------------------------- regras da verba

PAGINA_VDP = ('<ul><li><a href="/atos/343.pdf">Ato Normativo 343/2024</a> (vigente)</li>'
              '<li><a href="/atos/200.pdf">Ato Normativo 200/2020</a>&nbsp;(revogado)</li>'
              '<li><a href="/atos/400.pdf">Ato sem ano</a> (vigente)</li></ul>')


def test_regras_da_vdp():
    regra = gastos.regras_da_vdp(PAGINA_VDP)
    assert regra["url"] == "/atos/343.pdf" and regra["ano"] == 2024 and regra["titulo"] == "Ato Normativo 343/2024"
    assert [d["vigente"] for d in regra["documentos"]] == [True, False, True] and regra["documentos"][2]["ano"] is None
    assert gastos.regras_da_vdp("<li><a href='/x.pdf'>Ato 2020</a> (revogado)</li>") is None
    assert gastos.regras_da_vdp("") is None


def test_regras_grava_e_sem_vigente_levanta(tmp_path):
    c = coletor(tmp_path, lambda url, **k: PAGINA_VDP.encode("utf-8"))
    gastos.regras(c)
    [r] = lidos(c, "regra_ressarcimento")
    assert r["ano_documento"] == 2024 and gastos.item_regra(r)["documentos"][1]["url"] == "/atos/200.pdf"
    c.baixar = lambda url, **k: b"<html></html>"
    with pytest.raises(RuntimeError, match="nenhum normativo vigente"):
        gastos.regras(c)
    assert len(lidos(c, "regra_ressarcimento")) == 1


# ---------------------------------------------------------------- gabinete

def modal(matricula, nome, lotacao, cargo="ASSESSOR", nivel="- DNS-3", ano=2026, mes=9):
    campos = [matricula, nome, lotacao, "EM EXERCICIO", cargo, nivel, "x", "y", str(ano), str(mes), "doc"]
    return f'<tr data-bs-remuneracao="{base64.b64encode("_".join(campos).encode("latin-1")).decode()}"></tr>'


def test_registros_pessoal_ignora_base64_invalido_e_registro_curto():
    curto = base64.b64encode(b"a_b_c").decode()
    registros = gastos.registros_pessoal(modal("1", "A", "L") + f'<tr data-bs-remuneracao="{curto}"></tr><tr data-bs-remuneracao="@@@"></tr>')
    assert len(registros) == 1 and registros[0][:3] == ["1", "A", "L"] and registros[0][8:10] == ["2026", "9"]


def test_ultima_pagina_pessoal():
    assert gastos.ultima_pagina_pessoal('<a href="?mes=09&amp;ano=2026&amp;page=3">3</a><a href="?page=12">') == 12
    assert gastos.ultima_pagina_pessoal("sem links") == 1


def test_servidores_do_gabinete_liga_deputado_id_estavel_e_ordena(tmp_path):
    c = coletor(tmp_path)
    semear(c)
    registros = gastos.registros_pessoal(
        modal("20", "Maria  Souza", "GABINETE DEPUTADO AGENOR NETO", cargo="CHEFE", nivel="- DNS-1")
        + modal("10", "Joao Lima", "GABINETE DEPUTADA DRA. SILVANA", nivel="")
        + modal("30", "Ana Alheia", "GABINETE DEPUTADO FULANO INEXISTENTE") + modal("40", "Beto Diretoria", "DIRETORIA ADMINISTRATIVA")
        + modal("20", "Maria  Souza", "GABINETE DEPUTADO AGENOR NETO", cargo="CHEFE", nivel="- DNS-1"))
    itens = gastos.servidores_do_gabinete(c, registros, comum.deputados(c))
    assert [i["matricula"] for i in itens] == ["20", "10"]
    assert itens[0] == {"idDeputado": "agenor-neto", "matricula": "20", "nome": "Maria Souza", "simbolo": "DNS-1", "cargo": "CHEFE"}
    assert itens[1]["idDeputado"] == "dra-silvana" and itens[1]["simbolo"] == "ASSESSOR"
    assert gastos.servidores_do_gabinete(c, registros, []) == []


def paginas_gabinete(mes=9, pedidos=None):
    p1 = '<a href="?page=2">2</a>' + modal("20", "Maria Souza", "GABINETE DEPUTADO AGENOR NETO", mes=mes)
    p2 = modal("10", "Joao Lima", "GABINETE DEPUTADA DRA. SILVANA", mes=mes) + modal("40", "Beto", "DIRETORIA", mes=mes)

    def baixar(url, **k):
        params = k.get("params")
        if pedidos is not None:
            pedidos.append(params)
        if params is None:
            return modal("1", "Sem", "DIRETORIA", mes=mes).encode("latin-1")
        assert params["mes"] == f"{mes:02d}" and params["ano"] == 2026
        return (p1 if params["page"] == 1 else p2).encode("latin-1")

    return baixar


def test_gabinete_le_as_paginas_e_grava(tmp_path, capsys):
    c = coletor(tmp_path, paginas_gabinete(), hoje=date(2026, 11, 3))
    semear(c)
    gastos.gabinete(c)
    servidores = lidos(c, "servidor")
    assert {r["gabinete_de"] for r in servidores} == {"agenor-neto", "dra-silvana"} and len(servidores) == 2
    assert all(r["ano"] == 2026 and r["mes"] == 9 and r["url"] == f"{comum.PESSOAL_PAGINA}?mes=09&ano=2026" for r in servidores)
    marca = gastos.marca_de(c.armazem, "gabinete", None)
    assert marca["coletado_em"] == "2026-11-03" and marca["detalhes"] == {"ano": 2026, "mes": 9}
    assert "gabinetes 2 servidores de 2 deputados (09/2026)" in capsys.readouterr().out


def test_gabinete_mes_ja_coletado_recente_nao_rele_mas_foto_velha_ou_mes_novo_rele(tmp_path):
    pedidos = []
    c = coletor(tmp_path, paginas_gabinete(pedidos=pedidos), hoje=date(2026, 11, 3))
    semear(c)
    c.gravar([gastos.coleta_arquivo("gabinete", None, "2026-10-20", {"ano": 2026, "mes": 9})])
    gastos.gabinete(c)
    assert pedidos == [None] and lidos(c, "servidor") == []
    c.gravar([gastos.coleta_arquivo("gabinete", None, "2026-09-01", {"ano": 2026, "mes": 9})])
    gastos.gabinete(c)
    assert gastos.marca_de(c.armazem, "gabinete", None)["coletado_em"] == "2026-11-03" and len(lidos(c, "servidor")) == 2
    c.gravar([gastos.coleta_arquivo("gabinete", None, "2026-11-02", {"ano": 2026, "mes": 8})])
    pedidos.clear()
    gastos.gabinete(c)
    assert len(pedidos) == 3 and gastos.marca_de(c.armazem, "gabinete", None)["detalhes"]["mes"] == 9


def test_gabinete_sem_registros_ou_sem_servidor_ligado_mantem_o_anterior(tmp_path):
    c = coletor(tmp_path, lambda url, **k: b"<html></html>", hoje=date(2026, 11, 3))
    semear(c)
    c.gravar(gastos.servidores([{"idDeputado": "agenor-neto", "matricula": "9", "nome": "Fulano", "simbolo": "S", "cargo": "C"}], 2026, 8))
    with pytest.raises(RuntimeError, match="sem registros"):
        gastos.gabinete(c)
    c.baixar = paginas_gabinete()
    Armazem(c.base).substituir(comum.CHAVE, "parlamentar", None, [legislativo.parlamentar("outro", None, "Outro Nome", "Outro Nome Civil", None, None, None, True, 0)])
    with pytest.raises(RuntimeError, match="nenhum servidor ligado"):
        gastos.gabinete(c)
    assert [r["matricula"] for r in lidos(c, "servidor")] == ["9"]


def test_concluir_so_marca_completa_sem_avisos(tmp_path):
    c = coletor(tmp_path, completa=True)
    c.avisar("falha")
    c.concluir()
    assert "completaEm" not in c.estado
    c.avisos.clear()
    c.concluir()
    assert c.estado["completaEm"] == HOJE.isoformat()
