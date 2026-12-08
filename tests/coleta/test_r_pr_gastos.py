import json
from datetime import date

import pytest

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais.pr import Coletor, comum, gastos
from coleta.estaduais.pr import legislativo as leg
from nucleo import fontes
from nucleo.armazem import Armazem

HOJE = date(2026, 10, 31)
AMOSTRAS = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"

DEPUTADOS = [
    {"id": "alexandre-curi", "nome": "ALEXANDRE CURI", "nomeCivil": "ALEXANDRE MARANHAO KHURY", "partido": "REP"},
    {"id": "ana-julia", "nome": "ANA JÚLIA", "nomeCivil": None, "partido": "PT"},
    {"id": "luis-raimundo-corti", "nome": "LUIS CORTI", "nomeCivil": "LUIS RAIMUNDO CORTI", "partido": "PSD"},
]


class ErroHTTP(Exception):
    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.response = type("R", (), {"status_code": status})()


class Resp:
    def __init__(self, valor):
        self.valor = valor
        self.content = valor if isinstance(valor, bytes) else (valor if isinstance(valor, str) else json.dumps(valor)).encode("utf-8")
        self.text = valor if isinstance(valor, str) else self.content.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.content)


def amostra(nome):
    return json.loads((AMOSTRAS / f"estadual_pr_{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, rotas=(), hoje=HOJE, completa=False, deputados=DEPUTADOS):
    c = Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    c.completa = completa
    c.pedidos = []

    def achar(metodo, url, kw):
        c.pedidos.append((metodo, url, kw))
        for trecho, valor in rotas:
            if trecho in url:
                if callable(valor):
                    valor = valor(url, kw)
                if isinstance(valor, Exception):
                    raise valor
                return Resp(valor)
        raise AssertionError(f"url fora das rotas: {url}")

    c.get = lambda url, **kw: achar("get", url, kw)
    c.post = lambda url, **kw: achar("post", url, kw)
    if deputados:
        c.armazem.substituir(c.CHAVE, "parlamentar", None, [leg.registro_parlamentar({**d, "foto": None, "email": None, "titular": True, "fonte": f"http://f/{d['id']}"}, n)
                                                             for n, d in enumerate(deputados)])
    return c


def lidos(c, entidade, ano=None):
    return list(Armazem(c.base).ler(comum.CHAVE, entidade, ano))


def meses_da_api(ate):
    return {"meses": {str(m): m for m in range(1, ate + 1)}}


def pedidos_de(c, trecho):
    return [kw["params"] for metodo, url, kw in c.pedidos if trecho in url and "meses" not in url]


# ---------------------------------------------------------------- contratos de API

@pytest.mark.parametrize("nome", ["remuneracao", "diarias", "gabinete", "orgao"])
def test_amostras_passam_pelo_conferidor(nome):
    registro = next(x for x in gastos.CONTRATOS_GASTOS if x["nome"] == f"estadual_pr_{nome}")
    assert registro["html"](amostra(nome)) == ([], [])
    assert registro in Coletor.CONTRATOS


def test_conferidores_apontam_mudanca_de_formato():
    gab = amostra("gabinete")
    assert gastos.conferir_gabinete({"linhas": [["X"], *gab["linhas"][1:]]})[0]
    assert gastos.conferir_diarias({"linhas": []})[0] == ["nenhuma diária de deputado"]
    assert gastos.conferir_orgao({"contratos": [], "atas": [], "adesoes": []})[0]


def test_componentes_somam_o_que_a_fonte_traz():
    itens, bruto, liquido = gastos.componentes(amostra("remuneracao")["detalhe"])
    assert bruto == 34774.64 and liquido == 25403.99
    assert itens == {"Subsídio Deputado": 34774.64, "Descontos Obrigatórios": 9370.65}


# ---------------------------------------------------------------- diárias

def test_diarias_so_de_deputado_ligadas_pelo_nome_civil(tmp_path):
    c = coletor(tmp_path)
    linhas = [
        {"emitido": "Luis Raimundo Corti", "cargo_funcao": "DEPUTADO", "data_saida": "04/08/2026", "data_retorno": "05/08/2026",
         "destino": "Brasília", "motivo": "Evento", "valor": "521.10", "quantidade_autorizada": "0,5", "protocolo": "1-1.2026"},
        {"emitido": "Luis Raimundo Corti", "cargo_funcao": "GS4", "data_saida": "04/08/2026", "valor": "10"},
        {"emitido": "Outra Pessoa", "cargo_funcao": "DEPUTADA", "data_saida": "04/08/2026", "valor": "10"},
    ]
    itens = gastos.itens_diarias(c, linhas, comum.deputados(c))
    assert itens == [{"idDeputado": "luis-raimundo-corti", "data": "2026-08-04", "dataRetorno": "2026-08-05", "destino": "Brasília", "motivo": "Evento",
                      "valor": 521.1, "quantidade": "0,5", "protocolo": "1-1.2026", "fonte": comum.DIARIAS_PAGINA}]


def guardar_diarias(c, ano=2026, meses=range(1, 11)):
    itens = [{"idDeputado": "ana-julia", "mes": m, "data": f"{ano}-{m:02d}-01", "protocolo": str(m), "valor": 10.0, "fonte": comum.DIARIAS_PAGINA} for m in meses]
    c.armazem.substituir(c.CHAVE, "despesa", ano, gastos.diarias(itens, ano))
    c.armazem.gravar(c.CHAVE, [comum.coleta_arquivo(gastos.F_DIARIAS, "diarias", ano, "2026-10-30")])


def rotas_diarias(linhas=None, meses=10):
    return [("/api/diarias/meses", meses_da_api(meses)), ("/api/diarias", lambda url, kw: (linhas or {}).get(kw["params"]["mes"], []))]


def test_diarias_incremental_le_so_meses_que_faltam_e_os_recentes(tmp_path):
    c = coletor(tmp_path, rotas_diarias(), hoje=date(2026, 10, 22))
    guardar_diarias(c, meses=[m for m in range(1, 11) if m != 5])
    gastos.diarias_etapa(c, 2026)
    assert [p["mes"] for p in pedidos_de(c, "/api/diarias")] == [5, 9, 10]
    assert sorted(d["mes"] for d in lidos(c, "despesa", 2026)) == [1, 2, 3, 4, 6, 7, 8]
    assert [r["coletado_em"] for r in lidos(c, "coleta_arquivo", 2026)] == ["2026-10-22"]


def test_diarias_completa_rele_todos_os_meses_e_grava_as_lidas(tmp_path):
    linha = {"emitido": "Luis Raimundo Corti", "cargo_funcao": "DEPUTADO", "data_saida": "04/10/2026", "data_retorno": "05/10/2026", "destino": "Brasília",
             "motivo": "Evento", "valor": "100,00", "quantidade_autorizada": "1", "protocolo": "9-1.2026"}
    c = coletor(tmp_path, rotas_diarias({10: [linha]}), completa=True)
    guardar_diarias(c)
    gastos.diarias_etapa(c, 2026)
    assert [p["mes"] for p in pedidos_de(c, "/api/diarias")] == list(range(1, 11))
    [d] = lidos(c, "despesa", 2026)
    assert (d["tipo"], d["parlamentar"], d["mes"], d["data"], d["valor"], d["detalhes"]["protocolo"]) == ("diaria", "luis-raimundo-corti", 10, "2026-10-04", 100.0, "9-1.2026")
    assert d["url"] == comum.DIARIAS_PAGINA and d["fonte_id"] == gastos.F_DIARIAS


def test_diarias_ano_encerrado_nao_e_baixado_de_novo(tmp_path):
    c = coletor(tmp_path, [("/api/diarias/meses", meses_da_api(0)), ("/api/diarias", [])], hoje=date(2028, 3, 1))
    c.armazem.gravar(c.CHAVE, [comum.coleta_arquivo(gastos.F_DIARIAS, "diarias", 2026, "2027-12-31")])
    dict(gastos.etapas(c))["diárias"]()
    assert sorted({kw["params"]["ano"] for _, _, kw in c.pedidos}) == [2027, 2028]


def test_etapa_de_diarias_isola_o_ano_que_falha_e_deixa_subir_o_prazo(tmp_path):
    c = coletor(tmp_path, [("/api/diarias/meses", ErroHTTP(500))])
    dict(gastos.etapas(c))["diárias"]()
    assert any(a.startswith("PR: diárias 2026") for a in c.avisos)
    c = coletor(tmp_path / "outro", [("/api/diarias/meses", PrazoEsgotado("fim"))])
    with pytest.raises(PrazoEsgotado):
        dict(gastos.etapas(c))["diárias"]()


# ---------------------------------------------------------------- remuneração

def test_detalhe_remuneracao_espera_429_e_desiste_depois_de_seis(tmp_path, monkeypatch):
    esperas = []
    monkeypatch.setattr(gastos.time, "sleep", esperas.append)
    respostas = [ErroHTTP(429), ErroHTTP(429), {"valores": []}]
    c = coletor(tmp_path, [("/api/remuneracao/77", lambda url, kw: respostas.pop(0))])
    r = {"matricula": 77, "id": 5}
    assert gastos.detalhe_remuneracao(c, r, 10, 2026, {"X-CSRF-TOKEN": "t"}) == {"valores": []}
    assert esperas == [5, 10]
    _, url, kw = c.pedidos[0]
    assert url == f"{comum.PORTAL}/api/remuneracao/77" and kw["data"] == {"t": comum.TIPO_REMUNERACAO, "mes": 10, "ano": 2026, "id": 5}
    assert kw["headers"] == {"X-CSRF-TOKEN": "t"}

    esperas.clear()
    c = coletor(tmp_path / "outro", [("/api/remuneracao/77", ErroHTTP(429))])
    with pytest.raises(ErroHTTP):
        gastos.detalhe_remuneracao(c, r, 10, 2026, {})
    assert len(c.pedidos) == 6 and esperas == [5, 10, 15, 20, 25]


def test_detalhe_remuneracao_nao_repete_outro_erro(tmp_path):
    c = coletor(tmp_path, [("/api/remuneracao/77", ErroHTTP(500))])
    with pytest.raises(ErroHTTP):
        gastos.detalhe_remuneracao(c, {"matricula": 77, "id": 5}, 10, 2026, {})
    assert len(c.pedidos) == 1


DETALHE = {"valores": [["Total Bruto", "Valor Bruto (- Descontos Obrigatórios)", "Subsídio (1)"], ["35.000,00", "30.000,00", "20.000,00"]]}


def rotas_remuneracao(paginas, meses=10):
    return [(comum.REMUNERACAO_PAGINA, '<meta name="csrf-token" content="tok123">'),
            ("/api/remuneracao/meses", meses_da_api(meses)),
            ("/api/remuneracao/", DETALHE),
            ("/api/remuneracao", lambda url, kw: paginas[kw["params"]["page"]])]


def test_remuneracao_do_mes_pagina_liga_pelo_gabinete_e_pula_sem_par(tmp_path):
    paginas = {1: {"remuneracoes": [{"id": 1, "matricula": 11, "nome": "ALEXANDRE MARANHAO KHURY", "lotacao": "GAB. DEP. ALEXANDRE CURI"},
                                    {"id": 2, "matricula": 22, "nome": "FULANO SEM PAR", "lotacao": "SETOR X"}], "last_page": 2},
               2: {"remuneracoes": [{"id": 3, "matricula": 33, "nome": "ANA JULIA RIBEIRO", "lotacao": "GAB. DEP. ANA JÚLIA"}], "last_page": 2}}
    c = coletor(tmp_path, rotas_remuneracao(paginas))
    itens = gastos.remuneracao_do_mes(c, 2026, 10, comum.deputados(c))
    assert [(i["idDeputado"], i["mes"], i["bruto"], i["liquido"], i["componentes"]) for i in itens] == [
        ("alexandre-curi", 10, 35000.0, 30000.0, {"Subsídio": 20000.0}), ("ana-julia", 10, 35000.0, 30000.0, {"Subsídio": 20000.0})]
    posts = [(url, kw) for m, url, kw in c.pedidos if m == "post"]
    assert [url for url, _ in posts] == [f"{comum.PORTAL}/api/remuneracao/11", f"{comum.PORTAL}/api/remuneracao/33"]
    assert posts[0][1]["headers"]["X-CSRF-TOKEN"] == "tok123"
    assert itens[0]["fonte"] == comum.REMUNERACAO_PAGINA


def test_remuneracao_do_mes_sem_token_envia_cabecalho_vazio(tmp_path):
    c = coletor(tmp_path, [(comum.REMUNERACAO_PAGINA, "<html></html>"), ("/api/remuneracao", {"remuneracoes": [], "last_page": 0})])
    assert gastos.remuneracao_do_mes(c, 2026, 10, comum.deputados(c)) == []
    assert c.pedidos[1][2]["headers"]["X-CSRF-TOKEN"] == ""


def test_remuneracao_rele_ultimo_mes_so_uma_vez_por_semana(tmp_path, monkeypatch):
    lidos_ = []
    monkeypatch.setattr(gastos, "remuneracao_do_mes", lambda c, ano, mes, deps, amostra=None: lidos_.append(mes) or [{"idDeputado": "ana-julia", "mes": mes}])
    anterior = [{"idDeputado": "ana-julia", "mes": 8}, {"idDeputado": "ana-julia", "mes": 9}]
    marca = {"mes": 9, "dia": "2026-10-20"}
    c = coletor(tmp_path, [("/api/remuneracao/meses", {"meses": {"8": 8, "9": 9}})], hoje=date(2026, 10, 22))
    itens, nova = gastos.remuneracao_do_ano(c, 2026, comum.deputados(c), anterior, marca)
    assert lidos_ == [] and nova == marca and len(itens) == 2
    c.hoje = date(2026, 10, 27)
    itens, nova = gastos.remuneracao_do_ano(c, 2026, comum.deputados(c), anterior, marca)
    assert lidos_ == [9] and nova == {"mes": 9, "dia": "2026-10-27"} and len(itens) == 2
    c.hoje = date(2026, 10, 22)
    itens, nova = gastos.remuneracao_do_ano(c, 2026, comum.deputados(c), [], None)
    assert lidos_ == [9, 8, 9] and nova == {"mes": 9, "dia": "2026-10-22"}


def test_remuneracao_etapa_grava_e_nao_repete_a_leitura_no_mesmo_dia(tmp_path):
    paginas = {1: {"remuneracoes": [{"id": 1, "matricula": 11, "nome": "X", "lotacao": "GAB. DEP. ALEXANDRE CURI"}], "last_page": 1}}
    c = coletor(tmp_path, rotas_remuneracao(paginas, meses=2))
    gastos.remuneracao(c)
    despesas = lidos(c, "despesa", 2026)
    assert [(d["tipo"], d["parlamentar"], d["mes"], d["valor"], d["detalhes"]["liquido"]) for d in despesas] == [
        ("remuneracao", "alexandre-curi", 1, 35000.0, 30000.0), ("remuneracao", "alexandre-curi", 2, 35000.0, 30000.0)]
    [marca] = lidos(c, "coleta_arquivo", 2026)
    assert marca["detalhes"]["ultimoMesLidoEm"] == {"mes": 2, "dia": "2026-10-31"}
    posts = len([1 for m, _, _ in c.pedidos if m == "post"])
    gastos.remuneracao(c)
    assert len([1 for m, _, _ in c.pedidos if m == "post"]) == posts


def test_remuneracao_etapa_mantem_as_diarias_do_mesmo_ano(tmp_path):
    c = coletor(tmp_path, rotas_remuneracao({1: {"remuneracoes": [], "last_page": 1}}, meses=1))
    guardar_diarias(c, meses=[1])
    gastos.remuneracao(c)
    assert [d["tipo"] for d in lidos(c, "despesa", 2026)] == ["diaria"]


# ---------------------------------------------------------------- gabinete

LINHAS_GABINETE = [["FUNCIONARIO", "NOME", "SIGLA", "LOTAÇÃO CARGO"],
                   ["1", "FULANO  DA SILVA", "G-7", "GAB. DEP. ANA JÚLIA"],
                   ["2", "BELTRANO", "G-3", "GAB. DEP. LUIS CORTI"],
                   ["3", "CICLANO", "G-3", "LIDERANÇA DO PSD"],
                   ["4", "SEM LOTACAO", "SDP", ""],
                   ["5", "DE OUTRO", "G-1", "GAB. DEP. NINGUEM CONHECIDO"],
                   ["6", "SEM SIMBOLO", "", "GAB. DEP. ANA JÚLIA"]]


def test_servidores_do_gabinete_liga_so_lotacao_de_deputado(tmp_path):
    c = coletor(tmp_path)
    assert gastos.servidores_do_gabinete(c, LINHAS_GABINETE, comum.deputados(c)) == [
        {"idDeputado": "ana-julia", "matricula": "6", "nome": "SEM SIMBOLO", "simbolo": None},
        {"idDeputado": "ana-julia", "matricula": "1", "nome": "FULANO DA SILVA", "simbolo": "G-7"},
        {"idDeputado": "luis-raimundo-corti", "matricula": "2", "nome": "BELTRANO", "simbolo": "G-3"}]


def test_gabinete_decodifica_utf8_grava_servidores_e_rejeita_lista_vazia(tmp_path):
    corpo = json.dumps([["F", "N", "S", "L"], ["1", "JOSÉ", "G-1", "GAB. DEP. ANA JÚLIA"]], ensure_ascii=False).encode("utf-8")
    c = coletor(tmp_path, [("/api/remuneracao/recente", corpo)])
    gastos.gabinete(c)
    [s] = lidos(c, "servidor")
    assert (s["nome"], s["gabinete_de"], s["matricula"], s["cargo"], s["url"]) == ("JOSÉ", "ana-julia", "1", "G-1", comum.GABINETE_PAGINA)
    assert c.pedidos[0][2]["headers"] == comum.CABECALHO_AJAX
    assert [r["arquivo"] for r in lidos(c, "coleta_arquivo")] == ["gabinete"]
    for vazio in ([], [["F", "N", "S", "L"]], {"erro": 1}):
        c = coletor(tmp_path / "v", [("/api/remuneracao/recente", json.dumps(vazio).encode("utf-8"))])
        with pytest.raises(RuntimeError, match="vazia"):
            gastos.gabinete(c)


def test_gabinete_sem_servidor_ligado_mantem_o_arquivo_anterior(tmp_path):
    corpo = json.dumps([["F", "N", "S", "L"], ["1", "X", "G-1", "LIDERANÇA"]]).encode("utf-8")
    c = coletor(tmp_path, [("/api/remuneracao/recente", corpo)])
    c.armazem.substituir(c.CHAVE, "servidor", None, gastos.servidores([{"idDeputado": "ana-julia", "matricula": "9", "nome": "ANTIGO", "simbolo": None}]))
    with pytest.raises(RuntimeError, match="nenhum servidor"):
        gastos.gabinete(c)
    assert [s["nome"] for s in lidos(c, "servidor")] == ["ANTIGO"]


# ---------------------------------------------------------------- contratos e atas do órgão

def test_fornecedor_do_orgao_tira_cnpj_so_quando_valido():
    assert gastos.fornecedor_do_orgao("CS CAD CAM SERVICOS DE SOFTWARE LTDA - 23.324.543/0001-60") == ("CS CAD CAM SERVICOS DE SOFTWARE LTDA", "23324543000160")
    assert gastos.fornecedor_do_orgao("ACME - FILIAL SUL") == ("ACME - FILIAL SUL", None)
    assert gastos.fornecedor_do_orgao("EMPRESA - 11.111.111/1111-11") == ("EMPRESA - 11.111.111/1111-11", None)


LINHA = {"id": 7, "publicado": 1, "fornecedor": "ACME LTDA", "objeto": "  serviço   x ", "contrato": "001/2026", "valor": 10.5, "fiscal": "Fulano",
         "gestor": "Beltrano", "inicio_vigencia": "2026-10-01T03:00:00.000000Z", "fim_vigencia": "2027-10-01T03:00:00.000000Z",
         "anexos": [{"nome_documento": "Contrato.pdf", "url": "https://x/y.pdf"}]}


def test_itens_do_orgao_id_estavel_sem_servidores_e_sem_despublicados():
    a = gastos.itens_do_orgao("contrato", [LINHA, {**LINHA, "id": 8, "publicado": 0}, {**LINHA, "id": 9, "deleted_at": "2026-10-02"}])
    b = gastos.itens_do_orgao("contrato", [LINHA])
    assert list(a) == list(b) and len(a) == 1
    item = next(iter(a.values()))
    assert item["objeto"] == "serviço x" and item["inicio"] == "2026-10-01" and item["fim"] == "2027-10-01" and item["arquivos"] == [{"nome": "Contrato.pdf", "url": "https://x/y.pdf"}]
    assert "fiscal" not in item and "gestor" not in item
    assert next(iter(gastos.itens_do_orgao("ata_registro", [LINHA]))) != next(iter(a))


def rotas_orgao(contratos_, atas=(), adesoes=()):
    paginas = {1: {"data": contratos_, "last_page": 1}}
    return [("/contratos/contratos", lambda url, kw: {"contratos": paginas[kw["params"]["page"]]}), ("atas-registro-preco", {"data": list(atas)}),
            ("atas-adesao", {"data": list(adesoes)})]


def test_contratos_do_ano_percorre_as_paginas(tmp_path):
    paginas = {1: {"data": [{"id": 1}], "last_page": 2}, 2: {"data": [{"id": 2}], "last_page": 2}}
    c = coletor(tmp_path, [("/contratos/contratos", lambda url, kw: {"contratos": paginas[kw["params"]["page"]]})])
    assert [x["id"] for x in gastos.contratos_do_ano(c, 2026)] == [1, 2]


def test_orgao_grava_contratos_e_atas_com_o_tipo_antigo(tmp_path):
    ata = {**LINHA, "id": 3, "fornecedor": "BETA SA - 23.324.543/0001-60", "contrato": None}
    c = coletor(tmp_path, rotas_orgao([LINHA], atas=[ata], adesoes=[{**ata, "id": 4}]))
    gastos.orgao(c, 2026)
    registros = lidos(c, "contrato", 2026)
    assert sorted((r["tipo"], r["detalhes"]["tipo"], r["id_fonte"], r["fonte_id"]) for r in registros) == [
        ("ata", "ata_adesao", "4", gastos.F_ATAS_ADESAO), ("ata", "ata_registro", "3", gastos.F_ATAS_REGISTRO), ("contrato", "contrato", "7", gastos.F_CONTRATOS)]
    contrato = next(r for r in registros if r["tipo"] == "contrato")
    assert (contrato["numero"], contrato["valor"], contrato["inicio"], contrato["url"]) == ("001/2026", 10.5, "2026-10-01", comum.CONTRATOS_URL)
    assert next(r for r in registros if r["id_fonte"] == "4")["documento"] == "23324543000160"
    assert [r["arquivo"] for r in lidos(c, "coleta_arquivo", 2026)] == ["orgao"]


def test_orgao_ano_encerrado_nao_e_baixado_e_lista_vazia_mantem_o_anterior(tmp_path):
    c = coletor(tmp_path, rotas_orgao([]), hoje=date(2028, 3, 1))
    c.armazem.gravar(c.CHAVE, [comum.coleta_arquivo(gastos.F_CONTRATOS, "orgao", 2026, "2027-12-31")])
    gastos.orgao(c, 2026)
    assert c.pedidos == []

    c = coletor(tmp_path / "outro", rotas_orgao([]))
    c.armazem.gravar(c.CHAVE, [gastos.contrato(next(iter(gastos.itens_do_orgao("contrato", [LINHA]).values())), 2026)])
    with pytest.raises(RuntimeError, match="lista vazia"):
        gastos.orgao(c, 2026)
    assert len(lidos(c, "contrato", 2026)) == 1


# ---------------------------------------------------------------- regras do ressarcimento

PAGINA_REGRAS = ('<a href="https://x/ressarcimento_da_atividade_parlamentar/2019/Resolução 11.pdf">a</a>'
                 '<a href="https://x/ressarcimento_da_atividade_parlamentar/2024/Ato 5 de 2024.pdf">b</a>'
                 '<a href="https://x/outra/2025/z.pdf">c</a>')


def test_regras_do_ressarcimento_pega_a_resolucao_mais_nova(tmp_path):
    c = coletor(tmp_path, [("ressarcimento-atividade-parlamentar", PAGINA_REGRAS.encode("utf-8"))])
    assert gastos.regras_do_ressarcimento(c) == {"url": "https://x/ressarcimento_da_atividade_parlamentar/2024/Ato%205%20de%202024.pdf", "ano": 2024,
                                                 "fonte": comum.RESSARCIMENTO_REGRAS_PAGINA}
    gastos.regras_ressarcimento(c)
    [r] = lidos(c, "regra_ressarcimento")
    assert r["ano_documento"] == 2024 and r["url"].endswith("Ato%205%20de%202024.pdf") and r["detalhes"]["fonte"] == comum.RESSARCIMENTO_REGRAS_PAGINA


def test_regras_sem_pdf_levanta_e_mantem_o_anterior(tmp_path):
    c = coletor(tmp_path, [("ressarcimento-atividade-parlamentar", b"<p>sem pdf</p>")])
    c.armazem.substituir(c.CHAVE, "regra_ressarcimento", None, [gastos.regra({"url": "https://x/a.pdf", "ano": 2023, "fonte": "f"})])
    assert gastos.regras_do_ressarcimento(c) is None
    with pytest.raises(RuntimeError, match="nenhum PDF"):
        gastos.regras_ressarcimento(c)
    assert [r["ano_documento"] for r in lidos(c, "regra_ressarcimento")] == [2023]


# ---------------------------------------------------------------- endpoints que vêm vazios

def rotas_vazias(ressarcimento=False, passagens=False, estoque=False):
    return [("ressarcimento/meses", {"meses": {"3": 3} if ressarcimento else {}}), ("/api/ressarcimento", {"data": [{"id": 1}] if ressarcimento else []}),
            ("/api/passagens", [{"id": 1}] if passagens else []), ("estoque/meses", {"meses": {"3": 3} if estoque else {}})]


def test_publicados_no_ano_so_acusa_o_que_passou_a_ter_dados(tmp_path):
    c = coletor(tmp_path, rotas_vazias())
    assert gastos.publicados_no_ano(c) == []
    gastos.avisar_publicados(c)
    assert c.avisos == []
    c = coletor(tmp_path / "b", rotas_vazias(True, True, True))
    assert gastos.publicados_no_ano(c) == ["ressarcimento", "passagens", "estoque"]
    posts = [kw["data"] for m, _, kw in c.pedidos if m == "post"]
    assert posts == [{"ano": 2026, "mes": 3}]
    gastos.avisar_publicados(c)
    assert "PR: ressarcimento, passagens, estoque passaram a trazer registros" in c.avisos[0]


def test_publicados_no_ano_propaga_erro_de_rede(tmp_path):
    c = coletor(tmp_path, [("ressarcimento/meses", ErroHTTP(500))])
    with pytest.raises(ErroHTTP):
        gastos.publicados_no_ano(c)


# ---------------------------------------------------------------- etapas

def test_etapas_de_gastos_vem_depois_das_legislativas_e_antes_de_concluir(tmp_path):
    rotulos = [r for r, _ in coletor(tmp_path).etapas()]
    assert rotulos[0] == "deputados" and rotulos[-1] == "concluir"
    assert rotulos[-7:-1] == ["diárias", "contratos e atas", "remuneração", "gabinete", "regras do ressarcimento", "fontes vazias"]


def test_fontes_dos_registros_de_gastos_existem_no_cadastro():
    ids = {f.id for f in fontes.carregar()[comum.CHAVE].fontes}
    assert {gastos.F_TRANSPARENCIA, gastos.F_DIARIAS, gastos.F_CONTRATOS, gastos.F_ATAS_REGISTRO, gastos.F_ATAS_ADESAO} <= ids
