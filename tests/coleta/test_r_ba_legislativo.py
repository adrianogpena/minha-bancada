import io
import json
import zipfile
from datetime import date, timedelta

import pytest

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais import ba
from coleta.estaduais.ba import comum, legislativo as leg
from nucleo.esquemas import Parlamentar

HOJE = date(2026, 12, 7)
FIX = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"

DEPUTADOS = [
    ("910629", "Adolfo Menezes", "ADOLFO EMANUEL MONTEIRO DE MENEZES"),
    ("921263", "Alex da Piatã", "Alex da Piatã"),
    ("921264", "Antonio Henrique Júnior", "Antonio Henrique Júnior"),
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


def test_contratos_e_etapas_registrados(tmp_path):
    assert [c["nome"] for c in ba.Coletor.CONTRATOS[:4]] == [f"estadual_ba_{x}" for x in ("deputados", "proposicoes", "emendas", "presenca")]
    for c in ba.Coletor.CONTRATOS[:4]:
        falhas, _ = c["html"](amostra(c["nome"]))
        assert falhas == [], c["nome"]
    assert [nome for nome, _ in coletor(tmp_path, deputados=False).etapas()][:4] == ["deputados", "proposições", "emendas", "presença"]


def test_cadeia_do_ckan_junta_certifi_e_intermediario(tmp_path):
    c = coletor(tmp_path, deputados=False)
    arquivo = c.CADEIAS[comum.CKAN_HOST]
    texto = arquivo.read_text(encoding="ascii")
    assert comum.INTERMEDIARIO_CKAN.read_text().strip() in texto and texto.count("BEGIN CERTIFICATE") > 10


def test_parsers_de_deputados():
    lista = leg.cartoes(amostra("estadual_ba_deputados")["lista"])
    assert lista[0]["id"] == "910629" and lista[0]["nome"] and lista[0]["partido"]
    assert lista[0]["foto"].startswith("https://www.al.ba.gov.br/fserver/")
    dados = leg.ficha(amostra("estadual_ba_deputados")["ficha"])
    assert dados["nomeCivil"] and dados["email"].endswith("@alba.ba.gov.br")


def test_parsers_de_proposicoes():
    a = amostra("estadual_ba_proposicoes")
    p = leg.proposicoes_da_lista(a["lista"])[0]
    assert p["slug"] == f"PL.-{p['numero']}-{p['ano']}" and p["sigla"] == "PL" and p["ementa"] and p["linkTexto"].startswith("http")
    assert leg.ultima_pagina(a["lista"]) > 1
    d = leg.detalhe_proposicao(a["detalhe"])
    assert d["autor"].startswith("DEPUTADO") and d["ementa"] and len(d["dataApresentacao"]) == 10
    assert d["situacao"] and "Recebido" not in d["situacao"]
    assert d["movimentos"][0] == {"data": "2025-01-24", "texto": "Recebimento Proposição PaperLess"}
    assert leg.movimento("sem data") == {"data": None, "texto": "sem data"}
    assert leg.autores("DEPUTADO A, DEPUTADA B E DEPUTADO C") == ["A", "B", "C"] and leg.autores("PODER EXECUTIVO") == ["PODER EXECUTIVO"]


def test_itens_pagamentos_e_url_do_zip():
    csv_texto = amostra("estadual_ba_emendas")["pagamentos"]
    numero = csv_texto.splitlines()[1].split(";")[9].strip('"')
    por_ano = leg.itens_pagamentos(csv_texto, {numero})
    assert list(por_ano) == [2026]
    primeiro = por_ano[2026][0]
    assert primeiro["numero"] == numero and primeiro["data"] == "2026-01-20" and primeiro["valor"] == 500000.0 and primeiro["efetivado"] is False
    assert sorted(leg.itens_pagamentos(csv_texto, {numero}, 2025)) == [2025, 2026] and leg.itens_pagamentos(csv_texto, {"outra"}) == {}
    assert leg.url_zip_emendas({"result": {"resources": [{"format": "PNG", "url": "a"}, {"format": "ZIP", "url": "b"}]}}) == "b"


def test_itens_emendas_sem_par_sem_ano_e_valores():
    texto = ("Nome do Deputado;Ano Exercício;Ação do Programa;Órgão;Unidade Orçamentária;NUM_CODIGO;Valor Orçado Atual;Valor Empenhado;Valor Liquidado;Valor Pago\n"
             "Adolfo  Menezes;2025;Obra  X;SEC;UO 1;123;1.000,00;500,50;400,00;300,00\n"
             "Fulano Qualquer;2025;Obra Y;SEC;UO 1;124;1,00;1,00;1,00;1,00\n"
             "Adolfo Menezes;;Obra Z;SEC;UO 1;125;1,00;1,00;1,00;1,00\n"
             "Alex da Piatã;2024;;;;;;;;\n")
    ids = {"Adolfo Menezes": "910629", "Alex da Piatã": "921263"}
    por_ano, sem_par = leg.itens_emendas(texto, lambda nomes: {n: ids[n] for n in nomes if n in ids})
    assert sem_par == {"Fulano Qualquer"} and sorted(por_ano) == [2024, 2025]
    assert por_ano[2025][0] == {"idDeputado": "910629", "ano": 2025, "objeto": "Obra X", "orgao": "SEC", "unidade": "UO 1", "numero": "123", "orcado": 1000.0,
                                "empenhado": 500.5, "liquidado": 400.0, "pago": 300.0, "fonte": comum.EMENDAS_PAGINA}
    assert por_ano[2024][0]["objeto"] is None and por_ano[2024][0]["numero"] is None
    assert leg.itens_emendas("", lambda nomes: {}) == ({}, set())


def pagina_frequencia(data, linhas):
    corpo = "".join(f'<tr class="table-itens"><td><span>{n}</span></td><td><span>{r}</span></td></tr>' for n, r in linhas)
    return f'<div class="titulo-presidente">1ª Sessão Ordinária - {data} às 14:00</div><table>{corpo}</table>'.encode()


def test_parsers_de_presenca():
    a = amostra("estadual_ba_presenca")
    assert leg.sessoes_da_lista(a["lista"]) == [{"id": "6420", "numero": "52º", "tipo": "Ordinária", "data": "2025-06-18"}]
    f = leg.frequencia_da_sessao(a["frequencia"])
    assert f["data"] == "2025-06-18" and f["presencas"]["Adolfo Menezes"] is False and f["presencas"]["Alan Sanches"] is True
    assert leg.frequencia_da_sessao("<html></html>") is None
    contagem = {}
    mudadas = leg.somar_presenca(contagem, {"data": "2025-06-10", "presencas": {"Adolfo Menezes": True, "Fulano": True}}, {"Adolfo Menezes": "910629"})
    leg.somar_presenca(contagem, {"data": "2025-06-11", "presencas": {"Adolfo Menezes": False}}, {"Adolfo Menezes": "910629"})
    assert mudadas == {("910629", "2025"), ("910629", "2025-06")} and contagem[("910629", "2025")] == [1, 1]


# ---------------------------------------------------------------- deputados

def test_coletar_deputados_grava_parlamentares_na_ordem_da_pagina(tmp_path):
    c = coletor(tmp_path, deputados=False)
    a = amostra("estadual_ba_deputados")
    c.baixar = lambda url, **kw: a["lista"].encode() if url == comum.LISTA_URL else a["ficha"].encode()
    c.coletar_deputados()
    lista = registros(c, "parlamentar")
    assert lista and lista[0]["url"].startswith(f"{comum.FICHA_URL}/") and lista[0]["nome_civil"] and lista[0]["email"]
    assert [r["detalhes"]["ordem"] for r in sorted(lista, key=lambda r: r["detalhes"]["ordem"])] == list(range(len(lista)))
    assert comum.deputados(c)[0]["id"] == "910629" and comum.deputados(c)[0]["fonte"] == lista[0]["url"]


def test_coletar_deputados_sem_cartoes_levanta_e_ficha_com_falha_avisa(tmp_path, capsys):
    c = coletor(tmp_path, deputados=False)
    c.baixar = lambda url, **kw: b"<html></html>"
    with pytest.raises(RuntimeError, match="sem cartões"):
        c.coletar_deputados()
    a = amostra("estadual_ba_deputados")

    def baixar(url, **kw):
        if url == comum.LISTA_URL:
            return a["lista"].encode()
        raise RuntimeError("ficha fora")

    c.baixar = baixar
    c.coletar_deputados()
    assert "BA: ficha de 910629: ficha fora" in avisos(capsys)
    assert registros(c, "parlamentar")[0].get("nome_civil") is None


def test_etapa_sem_deputados_gravados_levanta(tmp_path):
    with pytest.raises(RuntimeError, match="sem deputados"):
        coletor(tmp_path, deputados=False).coletar_emendas()


# ---------------------------------------------------------------- proposições

def linha_lista(slug, ementa="Ementa"):
    return (f'<tr class="table-itens"><a href="/atividade-legislativa-nova/proposicao/{slug}">x</a><span class="fe-html-ativ">{ementa}</span>'
            f'<a href="https://x/t.pdf">texto</a></tr>')


def test_listar_proposicoes_pagina_deduplica_e_isola_falhas(tmp_path, capsys):
    ultima = '<a href="?page=2&amp;size=20" title="Última Página">u</a>'
    paginas = {("PL.", 0): ultima + linha_lista("PL.-1-2025") + linha_lista("PL.-2-2025"),
               ("PL.", 2): linha_lista("PL.-2-2025", "Ementa nova") + linha_lista("PL.-3-2025"), ("PEC", 0): linha_lista("PEC-9-2024")}
    pedidos = []

    def baixar(url, params=None, **k):
        pedidos.append((params["tipo"], params["page"]))
        if params["tipo"] == "PLC" or (params["tipo"], params["page"]) == ("PL.", 1):
            raise RuntimeError("fora do ar")
        return paginas.get((params["tipo"], params["page"]), "").encode("utf-8")

    c = coletor(tmp_path)
    c.baixar = baixar
    achados = c.listar_proposicoes()
    assert set(achados) == {"PL.-1-2025", "PL.-2-2025", "PL.-3-2025", "PEC-9-2024"} and achados["PL.-2-2025"]["ementa"] == "Ementa nova"
    assert sorted(set(pedidos)) == sorted({("PL.", 0), ("PL.", 1), ("PL.", 2), ("PLC", 0), ("PEC", 0), ("PDL", 0), ("PRS", 0)})
    err = avisos(capsys)
    assert "BA: proposições PLC: fora do ar" in err and "BA: proposições PL. página 1: fora do ar" in err


def test_listar_proposicoes_parametros_da_consulta(tmp_path):
    pedidos = []
    c = coletor(tmp_path)
    c.baixar = lambda url, params=None, **k: pedidos.append((url, params)) or b""
    assert c.listar_proposicoes() == {}
    assert len(pedidos) == len(leg.TIPOS) and pedidos[0][0] == comum.PROPOSICOES
    assert pedidos[0][1] == {"dataInicio": "01/01/2023", "dataFim": "07/12/2026", "size": 20, "tipo": "PL.", "page": 0}


def test_precisa_detalhe_ano_corrente_renova_escalonado_e_ano_encerrado_nao(tmp_path):
    c = coletor(tmp_path, hoje=date(2026, 10, 22))
    velha = (c.hoje - timedelta(days=40)).isoformat()
    assert c.precisa_detalhe("PL-1-2026", 2026, {})
    assert not c.precisa_detalhe("PL-1-2026", 2026, {"PL-1-2026": c.hoje.isoformat()})
    assert c.precisa_detalhe("PL-1-2026", 2026, {"PL-1-2026": velha})
    assert not c.precisa_detalhe("PL-1-2025", 2025, {"PL-1-2025": velha})


def detalhe_html(autor, entrada="10/02/2025", ementa="Dispõe sobre algo"):
    return (f'Autor: <span>{autor}</span><strong>Data de Entrada:</strong> <span>{entrada}</span><strong>Ementa:</strong> <span>{ementa}</span>'
            '<div class="inter-title">TRAMITAÇÃO</div><span>10/02/2025 - Recebido</span><span>11/02/2025 - Aprovado em plenário</span></div></div></div>').encode("utf-8")


def item_lista(n, ano, sigla="PL"):
    return {"slug": f"{sigla}.-{n}-{ano}", "sigla": sigla, "numero": n, "ano": ano, "ementa": "da lista", "linkTexto": "https://x/t.pdf"}


def test_coletar_proposicoes_liga_autor_grava_tramitacao_vistas_e_avisa(tmp_path, capsys):
    ano = HOJE.year
    c = coletor(tmp_path)
    lista = {i["slug"]: i for i in (item_lista(1, ano), item_lista(2, ano), item_lista(3, ano), item_lista(4, ano, "PEC"))}
    detalhes = {f"PL.-1-{ano}": detalhe_html("DEPUTADO ADOLFO MENEZES, DEPUTADO ALEX DA PIATÃ"), f"PL.-2-{ano}": detalhe_html("PODER EXECUTIVO"),
                f"PEC.-4-{ano}": detalhe_html("DEPUTADO ADOLFO MENEZES", ementa="")}

    def baixar(url, **k):
        slug = url.rsplit("/", 1)[1]
        if slug not in detalhes:
            raise RuntimeError("detalhe fora")
        return detalhes[slug]

    c.listar_proposicoes = lambda: lista
    c.baixar = baixar
    c.coletar_proposicoes()
    props = {r["id_fonte"]: r for r in registros(c, "proposicao", ano)}
    assert set(props) == {f"PL-1-{ano}", f"PEC-4-{ano}"}
    p = props[f"PL-1-{ano}"]
    assert p["detalhes"]["idsDeputados"] == ["910629", "921263"] and p["detalhes"]["tipoDescricao"] == "Projeto de Lei" and p["tipo"] == "PL"
    assert [a["id_fonte"] for a in p["autores"]] == ["910629", "921263"] and p["autores"][0]["nome"] == "Adolfo Menezes"
    assert p["data"] == "2025-02-10" and p["ementa"] == "Dispõe sobre algo" and p["situacao"] == "11/02/2025 - Aprovado em plenário" and p["numero"] == "1"
    assert p["url"] == f"{comum.PROPOSICAO}/PL.-1-{ano}" and p["detalhes"]["linkTexto"] == "https://x/t.pdf" and p["fonte_id"] == comum.F_PROPOSICOES
    assert props[f"PEC-4-{ano}"]["ementa"] == "da lista"
    tram = [r for r in registros(c, "tramitacao", ano) if r["proposicao"] == f"PL-1-{ano}"]
    assert [(t["data"], t["descricao"]) for t in tram] == [("2025-02-10", "Recebido"), ("2025-02-11", "Aprovado em plenário")]
    assert {v["id_fonte"] for v in registros(c, "vista_proposicao", ano)} == {f"PL-1-{ano}", f"PL-2-{ano}", f"PEC-4-{ano}"}
    assert registros(c, "coleta_arquivo", ano)[0]["coletado_em"] == HOJE.isoformat()
    err = avisos(capsys)
    assert "BA: proposição PL.-3-" in err and "autores sem deputado da lista (1): ['PODER EXECUTIVO']" in err
    assert (c.base / c.CHAVE / "ligacoes.json").exists()


def test_coletar_proposicoes_nao_rele_o_que_ja_viu_nem_perde_o_guardado(tmp_path, capsys):
    ano = HOJE.year
    c = coletor(tmp_path)
    lista = {i["slug"]: i for i in (item_lista(1, ano), item_lista(2, ano))}
    lidos = []
    c.listar_proposicoes = lambda: lista
    c.baixar = lambda url, **k: lidos.append(url.rsplit("/", 1)[1]) or detalhe_html("DEPUTADO ADOLFO MENEZES")
    c.coletar_proposicoes()
    assert sorted(lidos) == [f"PL.-1-{ano}", f"PL.-2-{ano}"]
    lidos.clear()
    c.coletar_proposicoes()
    assert lidos == []
    assert {r["id_fonte"] for r in registros(c, "proposicao", ano)} == {f"PL-1-{ano}", f"PL-2-{ano}"}


def test_coletar_proposicoes_releitura_que_falha_mantem_o_gravado(tmp_path, capsys):
    ano = HOJE.year
    c = coletor(tmp_path)
    lista = {i["slug"]: i for i in (item_lista(1, ano), item_lista(2, ano), item_lista(5, ano))}
    c.listar_proposicoes = lambda: lista
    c.baixar = lambda url, **k: detalhe_html("DEPUTADO ADOLFO MENEZES")
    c.coletar_proposicoes()
    antigas = {v["id_fonte"]: v["dia"] for v in registros(c, "vista_proposicao", ano)}
    c.armazem.substituir(c.CHAVE, "vista_proposicao", ano, [leg.Vista(fonte_id=comum.F_PROPOSICOES, id_fonte=k, ano=ano, dia="2020-01-01") for k in antigas])
    lidos = []

    def baixar(url, **k):
        lidos.append(url.rsplit("/", 1)[1])
        raise RuntimeError("fora do ar")

    c.baixar = baixar
    c.coletar_proposicoes()
    assert len(lidos) == 3 and {r["id_fonte"] for r in registros(c, "proposicao", ano)} == {f"PL-1-{ano}", f"PL-2-{ano}", f"PL-5-{ano}"}
    assert {v["dia"] for v in registros(c, "vista_proposicao", ano)} == {"2020-01-01"}
    assert f"BA: proposição PL.-2-{ano}: fora do ar" in avisos(capsys)


# ---------------------------------------------------------------- emendas

def zip_emendas(**arquivos):
    mini = io.BytesIO()
    with zipfile.ZipFile(mini, "w") as z:
        for nome, conteudo in arquivos.items():
            z.writestr(nome, conteudo)
    return mini.getvalue()


def pacote_ckan(*recursos):
    return {"result": {"resources": list(recursos)}}


def configurar_emendas(c, zip_bytes, pacote=None):
    pedidos = []
    c.json = lambda url, **k: pedidos.append(url) or (pacote or pacote_ckan({"format": "ZIP", "url": "https://x/z.zip"}))
    c.baixar = lambda url, **k: pedidos.append(url) or zip_bytes
    return pedidos


def test_coletar_emendas_grava_emendas_e_pagamentos_por_ano(tmp_path):
    a = amostra("estadual_ba_emendas")
    nome = a["csv"].splitlines()[1].split(";")[8].strip('" ')
    c = coletor(tmp_path)
    c.gravar([Parlamentar(fonte_id=comum.F_DEPUTADOS, id_fonte="9", casa="alba", nome=nome, detalhes={"ordem": 9})])
    configurar_emendas(c, zip_emendas(**{comum.EMENDAS_CSV: a["csv"], comum.PAGAMENTOS_CSV: a["pagamentos"]}))
    c.coletar_emendas()
    emendas = [r for ano in c.armazem.anos(c.CHAVE, "emenda") for r in registros(c, "emenda", ano)]
    assert emendas and all(r["autor"] == "9" and r["url"] == comum.EMENDAS_PAGINA and r["fonte_id"] == comum.F_EMENDAS for r in emendas)
    assert all(r["valor_empenhado"] is not None and r["detalhes"]["objeto"] for r in emendas)
    assert registros(c, "transferencia") == []


def test_coletar_emendas_grava_pagamentos_pelo_ano_do_pagamento(tmp_path, monkeypatch):
    a = amostra("estadual_ba_emendas")
    numero = a["pagamentos"].splitlines()[1].split(";")[9].strip('"')
    c = coletor(tmp_path)
    configurar_emendas(c, zip_emendas(**{comum.EMENDAS_CSV: a["csv"], comum.PAGAMENTOS_CSV: a["pagamentos"]}))
    monkeypatch.setattr(leg, "itens_emendas", lambda texto, ligar: ({2025: [{"idDeputado": "9", "ano": 2025, "numero": numero, "fonte": comum.EMENDAS_PAGINA}]}, set()))
    c.coletar_emendas()
    pagamentos = registros(c, "transferencia", 2026)
    assert len(pagamentos) == 2 and all(t["origem"] == "BA" and t["data"].startswith("2026") and t["detalhes"]["numero"] == numero for t in pagamentos)
    assert registros(c, "transferencia", 2025) == [] and registros(c, "coleta_arquivo", 2026)


def test_coletar_emendas_substitui_o_ano_inteiro(tmp_path, monkeypatch):
    a = amostra("estadual_ba_emendas")
    c = coletor(tmp_path)
    configurar_emendas(c, zip_emendas(**{comum.EMENDAS_CSV: a["csv"], comum.PAGAMENTOS_CSV: a["pagamentos"]}))
    monkeypatch.setattr(leg, "itens_emendas", lambda texto, ligar: ({2025: [{"idDeputado": "9", "ano": 2025, "numero": "nova", "fonte": comum.EMENDAS_PAGINA}]}, set()))
    c.armazem.gravar(c.CHAVE, [leg.emenda({"idDeputado": "1", "ano": 2025, "numero": "velha", "fonte": comum.EMENDAS_PAGINA}, 0)])
    c.coletar_emendas()
    assert {r["id_fonte"] for r in registros(c, "emenda", 2025)} == {"nova"}


def test_coletar_emendas_zip_sem_csv_levanta_sem_gravar(tmp_path):
    c = coletor(tmp_path)
    configurar_emendas(c, zip_emendas(**{"outro.csv": "x"}))
    with pytest.raises(KeyError):
        c.coletar_emendas()
    assert registros(c, "emenda") == []


def test_coletar_emendas_pacote_sem_zip_levanta_e_nao_baixa_arquivo(tmp_path):
    c = coletor(tmp_path)
    pedidos = configurar_emendas(c, b"", pacote_ckan({"format": "CSV", "url": "u"}))
    with pytest.raises(RuntimeError, match="sem recurso ZIP"):
        c.coletar_emendas()
    assert pedidos == [comum.EMENDAS_API]


def test_coletar_emendas_avisa_sem_par(tmp_path, capsys):
    a = amostra("estadual_ba_emendas")
    c = coletor(tmp_path)
    configurar_emendas(c, zip_emendas(**{comum.EMENDAS_CSV: a["csv"], comum.PAGAMENTOS_CSV: a["pagamentos"]}))
    c.coletar_emendas()
    assert registros(c, "emenda") == [] and "BA: emendas sem deputado atual" in avisos(capsys)


# ---------------------------------------------------------------- presença

def configurar_presenca(c, sessoes, paginas):
    lidos = []

    def baixar(url, **k):
        lidos.append(url.rsplit("/", 1)[1])
        valor = paginas[lidos[-1]]
        if isinstance(valor, Exception):
            raise valor
        return valor

    c.listar_sessoes = lambda desde: sessoes
    c.baixar = baixar
    return lidos


def contagem_de(c, periodo="2025", pid="910629"):
    r = next(r for r in registros(c, "presenca") if r["id_fonte"] == f"{pid}|{periodo}")
    return r["presencas"], r["ausencias"], r["sessoes"]


def test_coletar_presenca_nao_rele_sessao_lida_e_soma_o_novo(tmp_path):
    c = coletor(tmp_path)
    sessoes = {"1": {"id": "1", "data": "2025-06-10"}, "2": {"id": "2", "data": "2025-06-11"}}
    paginas = {"1": pagina_frequencia("10/06/2025", [("Adolfo Menezes", "Sim")]), "2": pagina_frequencia("11/06/2025", [("Adolfo Menezes", "Não")])}
    lidos = configurar_presenca(c, sessoes, paginas)
    c.coletar_presenca()
    assert len(lidos) == 2 and {r["id_fonte"]: r["data"] for r in registros(c, "sessao")} == {"1": "2025-06-10", "2": "2025-06-11"}
    assert contagem_de(c) == (1, 1, 2) and contagem_de(c, "2025-06") == (1, 1, 2)
    lidos.clear()
    sessoes["3"] = {"id": "3", "data": "2025-06-12"}
    paginas["3"] = pagina_frequencia("12/06/2025", [("Adolfo Menezes", "Sim")])
    c.coletar_presenca()
    assert lidos == ["3"] and contagem_de(c) == (2, 1, 3)
    lidos.clear()
    c.coletar_presenca()
    assert lidos == [] and contagem_de(c) == (2, 1, 3)


def test_coletar_presenca_ignora_sessao_com_data_diferente_ou_vazia(tmp_path):
    c = coletor(tmp_path)
    sessoes = {"1": {"id": "1", "data": "2025-06-10"}, "2": {"id": "2", "data": "2025-06-11"}, "3": {"id": "3", "data": "2025-06-12"}}
    paginas = {"1": pagina_frequencia("09/06/2025", [("Adolfo Menezes", "Sim")]), "2": pagina_frequencia("11/06/2025", []),
               "3": pagina_frequencia("12/06/2025", [("Adolfo Menezes", "Sim")])}
    configurar_presenca(c, sessoes, paginas)
    c.coletar_presenca()
    assert {r["id_fonte"]: r["data"] for r in registros(c, "sessao")} == {"2": "2025-06-11", "3": "2025-06-12"}


def test_coletar_presenca_sessao_com_falha_nao_entra_em_lidas(tmp_path, capsys):
    c = coletor(tmp_path)
    sessoes = {"1": {"id": "1", "data": "2025-06-10"}, "2": {"id": "2", "data": "2025-06-11"}}
    configurar_presenca(c, sessoes, {"1": pagina_frequencia("10/06/2025", [("Adolfo Menezes", "Sim")]), "2": RuntimeError("fora do ar")})
    c.coletar_presenca()
    assert [r["id_fonte"] for r in registros(c, "sessao")] == ["1"] and "BA: frequência da sessão 2: fora do ar" in avisos(capsys)


def test_coletar_presenca_nenhuma_sessao_lida_levanta(tmp_path):
    c = coletor(tmp_path)
    configurar_presenca(c, {}, {})
    with pytest.raises(RuntimeError, match="nenhuma sessão lida"):
        c.coletar_presenca()


def test_coletar_presenca_prazo_esgotado_guarda_o_lido_e_avisa(tmp_path, capsys):
    c = coletor(tmp_path)
    c.gravar([leg.sessao_lida("0", "2025-06-01")])
    sessoes = {"1": {"id": "1", "data": "2025-06-10"}}
    configurar_presenca(c, sessoes, {"1": PrazoEsgotado("prazo de coleta esgotado")})
    c.coletar_presenca()
    assert [r["id_fonte"] for r in registros(c, "sessao")] == ["0"] and "prazo esgotado na presença" in avisos(capsys)


def test_listar_sessoes_varre_cada_ano(tmp_path):
    def pagina(ano):
        return (f'<td width="100"><span>1º</span></td><td><span>Ordinária</span></td><td><span>10/06/{ano}</span></td>'
                f'<a href="/atividade-legislativa/frequencia-sessao/{ano}">x</a>')

    chamadas = []

    def baixar(url, params=None, **k):
        ano = int(params["dataInicio"][:4])
        chamadas.append((ano, params["page"]))
        return pagina(ano).encode()

    c = coletor(tmp_path, hoje=date(2025, 8, 1))
    c.baixar = baixar
    achadas = c.listar_sessoes(2024)
    assert list(achadas) == ["2024", "2025"] and achadas["2025"]["data"] == "2025-06-10"
    assert chamadas == [(2024, 0), (2024, 1), (2025, 0), (2025, 1)]
    assert c.listar_sessoes(2026) == {}


def test_rodar_isola_a_etapa_que_falha(tmp_path, capsys):
    c = coletor(tmp_path, deputados=False)
    c.coletar_deputados = lambda: (_ for _ in ()).throw(RuntimeError("página fora"))
    c.coletar_proposicoes = c.coletar_emendas = c.coletar_presenca = c.coletar_verba = c.coletar_contratos = c.coletar_regras = lambda: None
    assert c.rodar() == 0
    assert c.estado["etapas_falhas"] == ["deputados"] and "estaduais-ba: deputados: página fora" in avisos(capsys)
