from datetime import date

import pytest

from coleta.estaduais.sc import comum, gastos
from test_r_sc_apoio import DEPUTADOS, REGRAS_HTML, amostra, cartao_contrato, coletor, fingir_get, linha_servidor, opcao, tabela_deputados


def test_mes_anterior_na_virada_do_ano():
    assert gastos.mes_anterior(2026, 1) == (2025, 12)
    assert gastos.mes_anterior(2026, 5) == (2026, 4)


def test_parse_contracheque_do_contrato():
    a = amostra("estadual_sc_contracheque")
    cc = gastos.parse_contracheque(a["html"])
    assert cc["bruto"] == 34774.64 and cc["liquido"] == 23387.07
    assert cc["componentes"]["Subsídio"] == 34774.64 and cc["componentes"]["Previdência"] == -988.07
    assert gastos._conferir_contracheque(a) == ([], [])
    assert gastos.parse_contracheque("<html></html>") == {"bruto": None, "liquido": None, "componentes": {}}


def test_itens_remuneracao():
    itens = gastos.itens_remuneracao({"10": {"bruto": 1.0, "liquido": 0.5, "componentes": {"Subsídio": 1.0}}}, 9, 2026)
    assert itens == [{"idDeputado": "10", "mes": 9, "bruto": 1.0, "liquido": 0.5, "componentes": {"Subsídio": 1.0},
                      "fonte": "https://transparencia.alesc.sc.gov.br/deputados?ano=2026&mes=9"}]


def test_itens_gabinetes_do_contrato(tmp_path):
    c = coletor(tmp_path)
    a = amostra("estadual_sc_gabinetes")
    itens = gastos.itens_gabinetes(gastos.ler_csv(a["csv"]), DEPUTADOS, c.ligar)
    assert len(itens) == 2 and {i["idDeputado"] for i in itens} == {"12"}
    assert itens[0]["mes"] == 6 and itens[0]["categoria"] == "ALMOXARIFADO / Jornais e Revistas" and itens[0]["valor"] == 733.0
    assert itens[0]["data"] == "2026-06-26" and itens[0]["fonte"] == comum.GABINETES_PAGINA and itens[0]["fornecedor"] is None
    assert gastos._conferir_gabinetes(a) == ([], [])


def test_itens_diarias_so_deputados_e_com_relatorio_como_fonte(tmp_path):
    c = coletor(tmp_path)
    a = amostra("estadual_sc_diarias")
    itens = gastos.itens_diarias(gastos.ler_csv(a["csv"]), DEPUTADOS, c.ligar)
    assert [(i["idDeputado"], i["data"], i["valor"], i["quantidade"]) for i in itens] == [("13", "2026-10-19", 1078.0, 1.0), ("14", "2026-10-19", 1078.0, 1.0)]
    assert itens[0]["fonte"].startswith("https://diarias.alesc.sc.gov.br/prestacao-contas/")
    assert gastos._conferir_diarias(a) == ([], [])
    servidor = "Nome;Conta;Vínculo;Data;Quantidade;Valor;Relatório\nFULANO;1;Servidor;01/01/2026;1,0;10,00;http://x"
    assert gastos.itens_diarias(gastos.ler_csv(servidor), DEPUTADOS, c.ligar) == []


def test_conferir_csv_com_falhas():
    for conferir, rotulo in ((gastos._conferir_gabinetes, "gabinetes"), (gastos._conferir_diarias, "diárias")):
        falhas, _ = conferir({"csv": ""})
        assert len(falhas) == 8 and falhas[-1] == f"CSV de {rotulo} sem linhas"
    assert gastos._conferir_contracheque({"html": ""}) == (["contracheque sem bruto", "contracheque sem liquido", "contracheque sem componentes"], [])


def test_gabinetes_e_diarias_gravam_o_ano_e_pulam_ano_encerrado(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO", 2023)
    c.gravar([comum.coleta_arquivo("verbas", 2023, "2024-01-02"), comum.coleta_arquivo("diarias", 2023, "2024-01-02")])

    def resposta(url, params):
        return amostra("estadual_sc_diarias")["csv"] if "/diarias/" in url else amostra("estadual_sc_gabinetes")["csv"]

    chamadas = fingir_get(monkeypatch, c, resposta)
    gastos.gabinetes_e_diarias(c)
    urls = [u for u, _ in chamadas]
    assert f"{comum.GABINETES_PAGINA}/csv/2023" not in urls and f"{comum.GABINETES_PAGINA}/csv/2024" in urls and f"{comum.DIARIAS_PAGINA}/csv/2023" not in urls
    despesas = list(c.armazem.ler(c.CHAVE, "despesa", 2026))
    assert {d["tipo"] for d in despesas} == {"verba", "diaria"} and {d["parlamentar"] for d in despesas} == {"12", "13", "14"}
    assert comum.coleta_lida(c, "verbas", 2026)["coletado_em"] == "2026-11-03" and comum.coleta_lida(c, "diarias", 2023)["coletado_em"] == "2024-01-02"


def test_gabinetes_e_diarias_sem_deputados_gravados_avisa(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path, deputados=False)
    chamadas = fingir_get(monkeypatch, c, lambda url, params: "")
    gastos.gabinetes_e_diarias(c)
    assert chamadas == [] and "sem deputados gravados" in capsys.readouterr().err


def test_remuneracao_pula_meses_fechados_rele_recentes_e_ignora_contracheque_vazio(tmp_path, monkeypatch):
    c = coletor(tmp_path, hoje=date(2026, 3, 15))
    comum.trocar_despesas(c, 2025, "remuneracao", [{"idDeputado": "v", "mes": m, "bruto": 1.0} for m in range(1, 13)])
    comum.trocar_despesas(c, 2026, "remuneracao", [{"idDeputado": "velho1", "mes": 1, "bruto": 1.0}, {"idDeputado": "velho2", "mes": 2, "bruto": 1.0}])
    c.gravar([comum.coleta_arquivo("remuneracao", 2025, "2026-01-05"), comum.coleta_arquivo("remuneracao", 2026, "2026-03-14")])
    contracheque = amostra("estadual_sc_contracheque")["html"]

    def resposta(url, params):
        if url == comum.DEPUTADOS_URL:
            return tabela_deputados(("1", "A"), ("2", "B"))
        return contracheque if url.endswith("/1") else "<html></html>"

    chamadas = fingir_get(monkeypatch, c, resposta)
    gastos.remuneracao(c)
    assert [(p["ano"], p["mes"]) for u, p in chamadas if u == comum.DEPUTADOS_URL] == [(2026, 2), (2026, 3)]
    itens = comum.itens_gravados_de(c.armazem.ler(c.CHAVE, "despesa", 2026), "remuneracao")
    assert [(i["idDeputado"], i["mes"]) for i in itens] == [("velho1", 1), ("1", 2), ("1", 3)]
    assert len(comum.itens_gravados_de(c.armazem.ler(c.CHAVE, "despesa", 2025), "remuneracao")) == 12
    assert comum.coleta_lida(c, "remuneracao", 2026)["coletado_em"] == "2026-03-15"


def test_remuneracao_mantem_as_verbas_do_ano(tmp_path, monkeypatch):
    c = coletor(tmp_path, hoje=date(2026, 1, 20))
    comum.trocar_despesas(c, 2026, "verba", [{"idDeputado": "10", "mes": 1, "categoria": "X", "valor": 5.0, "data": "2026-01-05"}])
    fingir_get(monkeypatch, c, lambda url, params: tabela_deputados(("1", "A")) if url == comum.DEPUTADOS_URL else amostra("estadual_sc_contracheque")["html"])
    gastos.remuneracao(c)
    assert {d["tipo"] for d in c.armazem.ler(c.CHAVE, "despesa", 2026)} == {"verba", "remuneracao"}


def test_setores_de_gabinete_e_servidores_da_pagina():
    html = '<option value="">Todos</option>' + opcao(5, "GAB DEP Alex Brasil") + opcao(6, "DIRETORIA") + opcao(7, "GAB. DEP. Fulano Inexistente")
    assert gastos.setores_de_gabinete(html) == {"5": "Alex Brasil", "7": "Fulano Inexistente"}
    linhas = gastos.servidores_da_pagina(linha_servidor("Maria", "CC-1", "GAB DEP Alex Brasil", "900") + linha_servidor("João", "", "DIRETORIA", "901"))
    assert linhas == [{"nome": "Maria", "vinculo": "CC-1", "lotacao": "GAB DEP Alex Brasil", "matricula": "900"},
                      {"nome": "João", "vinculo": "", "lotacao": "DIRETORIA", "matricula": "901"}]


def test_gabinete_grava_servidores_sem_o_proprio_deputado(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    lista = opcao(5, "GAB DEP Alex Brasil") + opcao(7, "GAB DEP Fulano Inexistente")
    pagina = linha_servidor("Maria", "CC-1", "GAB DEP Alex Brasil", "900") + linha_servidor("Alex Brasil", "Deputado", "GAB DEP Alex Brasil", "901")
    chamadas = fingir_get(monkeypatch, c, lambda url, params: pagina if "setor_id" in params else lista)
    gastos.gabinete(c)
    assert [comum.item_servidor(r) for r in c.armazem.ler(c.CHAVE, "servidor")] == [{"idDeputado": "10", "matricula": "900", "nome": "Maria", "simbolo": "CC-1"}]
    assert [p["setor_id"] for u, p in chamadas if "setor_id" in p] == ["5", "5"]


def test_gabinete_recente_nao_baixa(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    c.gravar([comum.coleta_arquivo("gabinete", None, "2026-11-01")])
    chamadas = fingir_get(monkeypatch, c, lambda url, params: "")
    gastos.gabinete(c)
    assert chamadas == []


def test_gabinete_sem_servidor_ligado_levanta(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    lista = opcao(7, "GAB DEP Fulano Inexistente")
    fingir_get(monkeypatch, c, lambda url, params: lista if "setor_id" not in params else linha_servidor("Maria", "CC-1", "x", "900"))
    with pytest.raises(RuntimeError, match="nenhum servidor"):
        gastos.gabinete(c)
    assert list(c.armazem.ler(c.CHAVE, "servidor")) == []


def test_contratos_da_pagina_ata_e_contrato():
    html = (cartao_contrato("77", "12/2026", "Ata de Registro de Preço", "EMPRESA ALFA LTDA", "11.222.333/0001-81", "Material de expediente",
                            "R$ 1.000,00", "- Pregão", "01/01/2026 - 31/12/2026", "Vigente")
            + cartao_contrato("78", "13/2026", "Contrato", "BETA SERVICOS", "", "Limpeza", "R$ 50,00", "- ", "05/02/2026 -", "Vigente", download=False)
            + '<article class="card card-alesc">sem link</article>')
    itens = {i["idFonte"]: i for i in gastos.contratos_da_pagina(html).values()}
    assert set(itens) == {"77", "78"}
    ata, contrato = itens["77"], itens["78"]
    assert ata["tipo"] == "ata_registro" and ata["numero"] == "12/2026" and ata["fornecedor"] == "EMPRESA ALFA LTDA" and ata["cnpj"] == "11222333000181"
    assert ata["valor"] == 1000.0 and ata["objeto"] == "Material de expediente" and ata["inicio"] == "2026-01-01" and ata["fim"] == "2026-12-31"
    assert ata["modalidade"] == "Pregão" and ata["situacao"] == "Vigente" and ata["fonte"] == f"{comum.CONTRATOS_URL}/77"
    assert ata["arquivos"] == [{"nome": "Contrato (PDF)", "url": f"{comum.TRANSPARENCIA}/contratos/download/77"}]
    assert contrato["tipo"] == "contrato" and contrato["cnpj"] is None and contrato["fim"] is None and contrato["modalidade"] is None
    assert contrato["inicio"] == "2026-02-05" and contrato["arquivos"] == []
    assert set(gastos.contratos_da_pagina(html)) == {comum.item_contrato(comum.contrato(i, 2026).model_dump(mode="json"))[0] for i in itens.values()}


def cartao_unico():
    return cartao_contrato("77", "12/2026", "Contrato", "EMPRESA ALFA LTDA", "11.222.333/0001-81", "Objeto", "R$ 1,00", "- Pregão", "01/01/2026 - 31/12/2026", "Vigente")


def test_orgao_grava_e_para_na_pagina_repetida(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO", 2026)
    chamadas = fingir_get(monkeypatch, c, lambda url, params: cartao_unico())
    gastos.orgao(c)
    assert [p["page"] for u, p in chamadas] == [1, 2]
    contratos = list(c.armazem.ler(c.CHAVE, "contrato", 2026))
    assert len(contratos) == 1 and contratos[0]["url"] == f"{comum.CONTRATOS_URL}/77" and contratos[0]["tipo"] == "contrato"
    assert comum.coleta_lida(c, "orgao", 2026)["coletado_em"] == "2026-11-03"


def test_orgao_lista_vazia_mantem_o_anterior(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path)
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO", 2026)
    c.gravar([comum.contrato(i, 2026) for i in gastos.contratos_da_pagina(cartao_unico()).values()])
    fingir_get(monkeypatch, c, lambda url, params: "")
    gastos.orgao(c)
    assert "contratos 2026: lista vazia" in capsys.readouterr().err
    assert len(list(c.armazem.ler(c.CHAVE, "contrato", 2026))) == 1


def test_orgao_ano_encerrado_nao_e_baixado(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO", 2023)
    c.gravar([comum.coleta_arquivo("orgao", 2023, "2024-01-02")])
    chamadas = fingir_get(monkeypatch, c, lambda url, params: "")
    gastos.orgao(c)
    assert 2023 not in {p["ano_vigencia"] for u, p in chamadas}


def test_regras_da_cota_escolhe_o_ato_mais_novo_sobre_cotas():
    regra = gastos.regras_da_cota(REGRAS_HTML)
    assert regra["url"] == f"{comum.LEIS}/ato-normativo/legislativo/2" and regra["ano"] == 2023 and regra["titulo"] == "Ato da Mesa 5/2023"
    assert regra["fonte"] == f"{comum.REGRAS_URL}#gabinetes-parlamentares"
    assert [d["ano"] for d in regra["documentos"]] == [2019, 2023, 2024]


def test_regras_da_cota_sem_secao_ou_sem_ato_de_cota():
    assert gastos.regras_da_cota("<html></html>") is None
    sem_cota = '<section id="gabinetes-parlamentares"><a href="/ato-normativo/legislativo/3">Ato 8/2024</a><p class="fst-italic mb-2">Dispõe sobre férias</p></section>'
    assert gastos.regras_da_cota(sem_cota) is None


def test_regras_grava_e_levanta_sem_ato(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    fingir_get(monkeypatch, c, lambda url, params: REGRAS_HTML)
    gastos.regras(c)
    normas = comum.por_ordem(c.armazem.ler(c.CHAVE, "norma"))
    assert [n["ano"] for n in normas] == [2019, 2023, 2024] and normas[1]["url"].endswith("/legislativo/2")
    fingir_get(monkeypatch, c, lambda url, params: "<html></html>")
    with pytest.raises(RuntimeError, match="sem ato sobre as cotas"):
        gastos.regras(c)
    assert len(list(c.armazem.ler(c.CHAVE, "norma"))) == 3
