import json
from datetime import date

import pytest

from coleta import contratos as contratos_da_fonte
from coleta.base import PrazoEsgotado
from coleta.estaduais.sp import Coletor, comum, gastos, legislativo
from nucleo.armazem import Armazem

HOJE = date(2026, 12, 7)
AMOSTRAS = contratos_da_fonte.SCRIPTS.parent / "tests" / "fixtures" / "contratos"
CIVIL = "DANILO MASCARENHAS DE BALAS"
H = {c: c * 32 for c in "abcd"}


def amostra(nome):
    return json.loads((AMOSTRAS / f"estadual_sp_{nome}.json").read_text(encoding="utf-8"))["amostra"]


class Rede:
    """Respostas por URL: cada rota recebe os parâmetros e devolve o corpo (bytes) ou levanta."""

    def __init__(self):
        self.rotas = {}
        self.pedidos = []

    def baixar(self, url, **kw):
        self.pedidos.append(url)
        return self.rotas[url]()

    def get(self, url, **kw):
        raise AssertionError(f"get inesperado: {url}")


def coletor(tmp_path, hoje=HOJE):
    c = Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    c.rede = Rede()
    c.baixar, c.get = c.rede.baixar, c.rede.get
    c.deputados_do_tse = lambda uf: []
    return c


def lidos(c, entidade, ano=None):
    return list(Armazem(c.base).ler(comum.CHAVE, entidade, ano))


def com_deputados(c):
    c.substituir("parlamentar", None, [legislativo.parlamentar("300607", "https://x/300607", "Agente Federal Danilo Balas", None, "PL", None, None, 0, "1"),
                                       legislativo.parlamentar("300001", "https://x/300001", "Letícia Aguiar", None, "PP", None, None, 1, "2")])


@pytest.fixture(autouse=True)
def recorte(monkeypatch):
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO", 2026)
    monkeypatch.setattr(gastos, "_amostrados", set())


# ---------------------------------------------------------------- verba

XML_VERBA = (b"<despesas><despesa><Ano>2025</Ano><Matricula>300607</Matricula><Mes>3</Mes><Valor>9200.0</Valor><CNPJ>00192198000152</CNPJ>"
             b"<Deputado>Danilo</Deputado><Tipo>D - MATERIAIS</Tipo><Fornecedor>GRAFICA  PARATODOS</Fornecedor></despesa>"
             b"<despesa><Ano>2025</Ano><Matricula>999</Matricula><Mes>3</Mes><Valor>1.0</Valor><CNPJ>1</CNPJ><Deputado>X</Deputado><Tipo>A</Tipo>"
             b"<Fornecedor>F</Fornecedor></despesa></despesas>")


def test_itens_verba_so_dos_deputados_em_exercicio():
    itens = gastos.itens_verba(XML_VERBA, {"300607": "300607"})
    assert itens == [{"idDeputado": "300607", "mes": 3, "categoria": "D - MATERIAIS", "fornecedor": "GRAFICA PARATODOS", "cnpj": "00192198000152",
                      "valor": 9200.0, "fonte": comum.DESPESAS_PAGINA}]


def test_verba_do_contrato():
    assert gastos.conferir_verba(amostra("verba")) == ([], [])


def test_etapa_verba_grava_o_ano_e_nao_baixa_ano_encerrado(tmp_path, monkeypatch):
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO", 2024)
    c = coletor(tmp_path)
    com_deputados(c)
    Armazem(c.base).gravar(comum.CHAVE, [gastos.coleta_arquivo("verbas", 2024, "2026-01-01")])
    for ano in (2025, 2026):
        c.rede.rotas[gastos.VERBA_XML.format(ano=ano)] = lambda: XML_VERBA
    gastos.verba(c)
    assert c.rede.pedidos == [gastos.VERBA_XML.format(ano=2025), gastos.VERBA_XML.format(ano=2026)]
    (r,) = lidos(c, "despesa", 2026)
    assert r["tipo"] == "verba" and r["parlamentar"] == "300607" and r["mes"] == 3 and r["documento"] == "00192198000152" and r["fonte_id"] == gastos.F_VERBA
    assert r["url"] == comum.DESPESAS_PAGINA and lidos(c, "coleta_arquivo", 2026)[0]["coletado_em"] == "2026-12-07"


def test_etapa_verba_ano_com_erro_vira_aviso_e_mantem_o_outro_tipo(tmp_path, monkeypatch):
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO", 2025)
    c = coletor(tmp_path)
    com_deputados(c)
    Armazem(c.base).gravar(comum.CHAVE, gastos.remuneracoes([{"idDeputado": "300607", "mes": 7, "bruto": 10.0, "liquido": 8.0, "componentes": {}, "fonte": "https://f"}], 2026))

    def fora():
        raise RuntimeError("HTTP 500")

    c.rede.rotas[gastos.VERBA_XML.format(ano=2025)] = fora
    c.rede.rotas[gastos.VERBA_XML.format(ano=2026)] = lambda: XML_VERBA
    gastos.verba(c)
    assert any("verba 2025: HTTP 500" in a for a in c.avisos)
    assert {r["tipo"] for r in lidos(c, "despesa", 2026)} == {"verba", "remuneracao"} and not lidos(c, "despesa", 2025)


def test_etapa_verba_sem_deputados_so_avisa(tmp_path):
    c = coletor(tmp_path)
    gastos.verba(c)
    assert c.rede.pedidos == [] and any("sem deputados" in a for a in c.avisos)


# ---------------------------------------------------------------- remuneração

def tabela_folha(*linhas):
    return ("<table>" + "".join(f"<tr><td>{n}</td><td>R$ {b}</td><td>{t}</td><td>{liq}</td></tr>" for n, b, t, liq in linhas) + "</table>").encode("latin-1")


INDICE = b'<a href="x/folha-deputados-2026-07.html">jul</a><a href="x/folha-deputados-2026-08.html">ago</a><a href="x/folha-deputados-2022-12.html">velho</a>'


def rotas_folha(c):
    c.rede.rotas[comum.FOLHA_INDICE] = lambda: INDICE
    c.rede.rotas[comum.FOLHA.format(ano=2026, mes=7)] = lambda: tabela_folha((CIVIL, "30.000,00", "8.000,00", "22.000,00"), ("SEM PAR", "1,00", "0,00", "1,00"))
    c.rede.rotas[comum.FOLHA.format(ano=2026, mes=8)] = lambda: tabela_folha((CIVIL, "34.774,64", "9.000,00", "25.774,64"))


def test_folha_do_contrato():
    registro = amostra("folha")
    assert gastos.conferir_folha(registro) == ([], [])
    linhas = gastos.parse_folha(registro["linhas"])
    assert linhas[0]["bruto"] == 34774.64 and linhas[0]["liquido"] == linhas[0]["bruto"] - linhas[0]["tributos"]
    assert gastos.meses_da_folha('href=".../folha-deputados-2026-08.html" href=".../folha-deputados-2025-12.html"') == [(2025, 12), (2026, 8)]


def test_itens_folha_liga_pelo_nome_civil():
    linhas = [{"nome": CIVIL, "bruto": 34774.64, "tributos": 9000.0, "liquido": 25774.64}, {"nome": "SEM PAR", "bruto": 1.0, "tributos": 0.0, "liquido": 1.0}]
    assert gastos.itens_folha(linhas, {CIVIL: "300607"}, 2026, 8) == [
        {"idDeputado": "300607", "mes": 8, "bruto": 34774.64, "liquido": 25774.64, "componentes": {"Tributos": 9000.0}, "fonte": comum.FOLHA.format(ano=2026, mes=8)}]


def test_etapa_remuneracao_liga_nome_civil_e_so_rele_o_mes_mais_recente(tmp_path):
    c = coletor(tmp_path)
    com_deputados(c)
    rotas_folha(c)
    gastos.remuneracao(c)
    assert [(r["mes"], r["valor"]) for r in sorted(lidos(c, "despesa", 2026), key=lambda r: r["mes"])] == [(7, 30000.0), (8, 34774.64)]
    assert {d["id"]: d["nomeCivil"] for d in comum.deputados(c)} == {"300607": CIVIL, "300001": None}
    assert any("1 deputados sem nome civil" in a for a in c.avisos)
    assert json.loads((c.base / comum.CHAVE / "ligacoes.json").read_text(encoding="utf-8"))["nomes"] == {CIVIL: ["300607", "palavras", "baixa"]}
    assert lidos(c, "coleta_arquivo", 2026)[0]["coletado_em"] == "2026-12-07"
    c.rede.pedidos.clear()
    c.rede.rotas[comum.FOLHA.format(ano=2026, mes=8)] = lambda: tabela_folha((CIVIL, "35.000,00", "9.000,00", "26.000,00"))
    gastos.remuneracao(c)
    assert c.rede.pedidos == [comum.FOLHA_INDICE, comum.FOLHA.format(ano=2026, mes=8)]
    assert [(r["mes"], r["valor"]) for r in sorted(lidos(c, "despesa", 2026), key=lambda r: r["mes"])] == [(7, 30000.0), (8, 35000.0)]


def test_etapa_remuneracao_usa_o_tse_para_quem_sobrou(tmp_path):
    c = coletor(tmp_path)
    c.substituir("parlamentar", None, [legislativo.parlamentar("300001", "https://x/1", "Tica Mendes", None, "PP", None, None, 0, "2")])
    c.rede.rotas[comum.FOLHA_INDICE] = lambda: b"folha-deputados-2026-08.html"
    c.rede.rotas[comum.FOLHA.format(ano=2026, mes=8)] = lambda: tabela_folha(("MARIA LETICIA AGUIAR", "10,00", "1,00", "9,00"))
    gastos.remuneracao(c)
    assert {d["id"]: d["nomeCivil"] for d in comum.deputados(c)} == {"300001": None} and not lidos(c, "despesa", 2026)
    c.deputados_do_tse = lambda uf: [{"id": "1", "nome": "Tica Mendes", "nomeCivil": "MARIA LETICIA AGUIAR SILVA"}]
    gastos.remuneracao(c)
    assert {d["id"]: d["nomeCivil"] for d in comum.deputados(c)} == {"300001": "MARIA LETICIA AGUIAR"}
    assert [r["valor"] for r in lidos(c, "despesa", 2026)] == [10.0]


def test_etapa_remuneracao_mes_com_erro_vira_aviso(tmp_path):
    c = coletor(tmp_path)
    com_deputados(c)
    rotas_folha(c)

    def fora():
        raise RuntimeError("HTTP 500")

    c.rede.rotas[comum.FOLHA.format(ano=2026, mes=7)] = fora
    gastos.remuneracao(c)
    assert any("folha 2026-07: HTTP 500" in a for a in c.avisos) and [r["mes"] for r in lidos(c, "despesa", 2026)] == [8]


# ---------------------------------------------------------------- contratos e atas do órgão

CARTAO = ('<li class="card"><a href="/alesp/contratos/detalhe/?detContrato={h}"><strong>Processo Digital {n} / {ano}</strong></a>'
          '<b class="badge">Pregão</b><i style="color: #666">Obj {n}</i>')


def pagina_de_contratos(*cartoes, modulo="contratos"):
    return (f'<div class="modulo_{modulo}" style="display: none">' + "".join(CARTAO.format(h=H[h], n=n, ano=ano) for h, n, ano in cartoes) + "</div>").encode("latin-1")


def detalhe_html(contratada="MADARP LTDA. - 54.456.948/0001-85", valor="R$ 67.200,00"):
    linhas = {"PROCESSO": "144 / 2026", "CONTRATADA": contratada, "OBJETO": "Locação de contêineres", "MODALIDADE": "Pregão", "VIG&Ecirc;NCIA": "de 17/08/2026 a 30/06/2027",
              "VALOR TOTAL": valor, "ASSINATURA": "14/08/2026", "No. DO EMPENHO": "2026NE00712"}
    corpo = "".join(f"<tr><td><b>{k}</b></td><td><font>{v}</font></td></tr>" for k, v in linhas.items())
    corpo += '<tr><td><b>DOCUMENTOS</b></td><td><a href="https://www.al.sp.gov.br/repositorio/contratos/144-2026 Contrato.pdf"></a></td></tr>'
    return f'<table class="tabela"><tbody>{corpo}</tbody></table><h6>Informações Financeiras</h6><table><tr><td>1</td><td>2</td></tr></table>'.encode("latin-1")


def rota_detalhes(c, corpo=None):
    for h in H.values():
        c.rede.rotas[comum.DETALHE_CONTRATO.format(hash=h)] = corpo or (lambda: detalhe_html())


def itens_do_ano(c, ano):
    return {r["id_fonte"].partition("|")[2]: r for r in lidos(c, "contrato", ano)}


def test_contratos_do_contrato():
    assert gastos.conferir_contratos(amostra("contratos")) == ([], [])


def test_regras_do_contrato():
    assert gastos.conferir_regras(amostra("regras")) == ([], [])
    nova = gastos.regras_da_verba(amostra("regras")["trecho"])
    assert [d["ano"] for d in nova["documentos"]] == [2002, 2001, 2002] and nova["ano"] == 2002
    assert nova["documentos"][0]["url"] == "https://www.al.sp.gov.br/norma/?id=234"
    assert gastos.regras_da_verba("<p>sem links</p>") is None


def test_parse_listagem_separa_tipo_encerrado_e_aditamento():
    pagina = (
        '<div class="modulo_atas" style="display: none"><li class="card"><a href="/alesp/contratos/detalhe/?detContrato=' + "a" * 32 + '"> 1. <strong>Processo Digital 188 / 2026</strong></a>'
        '<b class="badge badge-secondary">Pregão para Registro de Preço</b><i style="color: #666">Leite &amp; derivados</i>'
        '<a href="https://www.al.sp.gov.br/repositorio/contratos/188-2026 ATA Leite.pdf">pdf</a>'
        '<ul class="tree"><li><a href="/alesp/contratos/detalhe/?detContrato=' + "b" * 32 + '"><strong>Processo Digital 188 / 2026 - 1º Aditamento</strong></a></li></ul></div>'
        '<div class="modulo_contratos_encerrado" style="display: none"><li class="card"><a href="/alesp/contratos/detalhe/?detContrato=' + "c" * 32 + '">'
        '<strong>Processo Digital 7 / 2021</strong></a><b class="badge">Pregão</b><i style="color: #666">Obra</i></div>'
        '<div id="blocoConvenio"><li class="card"><a href="https://www.al.sp.gov.br/alesp/convenio/?idContrato=1"><strong>Processo 1 / 2025</strong></a></div>'
    )
    a, c = gastos.parse_listagem(pagina)
    assert (a["modulo"], a["encerrado"], a["numero"], a["ano"], a["aditamentos"], a["objeto"]) == ("atas", False, 188, 2026, 1, "Leite & derivados")
    assert a["pdf"] == "https://www.al.sp.gov.br/repositorio/contratos/188-2026%20ATA%20Leite.pdf" and a["modalidade"] == "Pregão para Registro de Preço"
    assert (c["modulo"], c["encerrado"], c["ano"], c["pdf"]) == ("contratos", True, 2021, None)


def test_item_contrato_separa_cnpj_valor_e_vigencia():
    lista = {"hash": "a" * 32, "numero": 144, "ano": 2026, "modulo": "contratos", "encerrado": False, "modalidade": "Pregão", "objeto": "x", "pdf": None, "aditamentos": 0}
    iid, item = gastos.item_contrato(lista, gastos.parse_detalhe(detalhe_html().decode("latin-1")))
    assert iid.startswith("ctr_") and item["tipo"] == "contrato" and item["cnpj"] == "54456948000185" and item["fornecedor"] == "MADARP LTDA."
    assert (item["valor"], item["inicio"], item["fim"], item["assinatura"], item["numero"]) == (67200.0, "2026-08-17", "2027-06-30", "2026-08-14", "144/2026")
    assert item["arquivos"][0]["url"].endswith("144-2026%20Contrato.pdf") and item["fonte"].endswith("detContrato=" + "a" * 32)
    ata = gastos.item_contrato({**lista, "modulo": "atas"}, gastos.parse_detalhe(detalhe_html(valor="Sem Valor Registrado").decode("latin-1")))[1]
    assert ata["tipo"] == "ata_registro" and ata["valor"] is None
    assert gastos.item_contrato(lista, gastos.parse_detalhe(detalhe_html(contratada="JOAO DA SILVA").decode("latin-1")))[1]["cnpj"] is None


def test_etapa_contratos_incremental(tmp_path):
    c = coletor(tmp_path, hoje=date(2026, 11, 2))
    pagina = {"texto": pagina_de_contratos(("a", 1, 2026))}
    c.rede.rotas[comum.CONTRATOS_PAGINA] = lambda: pagina["texto"]
    rota_detalhes(c)
    gastos.contratos(c)
    assert c.rede.pedidos == [comum.CONTRATOS_PAGINA, comum.DETALHE_CONTRATO.format(hash=H["a"])]
    c.rede.pedidos.clear()
    pagina["texto"] = pagina_de_contratos(("a", 1, 2026), ("b", 2, 2026))
    c.hoje = date(2026, 11, 3)
    gastos.contratos(c)
    assert c.rede.pedidos == [comum.CONTRATOS_PAGINA, comum.DETALHE_CONTRATO.format(hash=H["b"])]
    assert set(itens_do_ano(c, 2026)) == {H["a"], H["b"]}
    r = itens_do_ano(c, 2026)[H["a"]]
    assert r["tipo"] == "contrato" and r["documento"] == "54456948000185" and r["fonte_id"] == gastos.F_CONTRATO_DETALHE and r["ano"] == 2026
    coleta = lidos(c, "coleta_arquivo", 2026)[0]
    assert coleta["coletado_em"] == "2026-11-03" and coleta["detalhes"]["lidos"] == {H["a"]: "2026-11-02", H["b"]: "2026-11-03"}


def test_etapa_contratos_pagina_vazia_nao_apaga(tmp_path):
    c = coletor(tmp_path)
    Armazem(c.base).gravar(comum.CHAVE, [gastos.contrato({"tipo": "contrato", "idFonte": "z", "fonte": "https://x"}, 2026)])
    c.rede.rotas[comum.CONTRATOS_PAGINA] = lambda: b"<html></html>"
    with pytest.raises(RuntimeError, match="mantém os arquivos anteriores"):
        gastos.contratos(c)
    assert [r["id_fonte"] for r in lidos(c, "contrato", 2026)] == ["contrato|z"]


def test_etapa_contratos_detalhe_com_erro_ou_sem_tabela_vira_aviso(tmp_path):
    c = coletor(tmp_path, hoje=date(2026, 11, 2))
    c.rede.rotas[comum.CONTRATOS_PAGINA] = lambda: pagina_de_contratos(("a", 1, 2026), ("b", 2, 2026), ("c", 3, 2026))
    rota_detalhes(c)

    def fora():
        raise RuntimeError("HTTP 500")

    c.rede.rotas[comum.DETALHE_CONTRATO.format(hash=H["a"])] = fora
    c.rede.rotas[comum.DETALHE_CONTRATO.format(hash=H["b"])] = lambda: b"<html>sem tabela</html>"
    gastos.contratos(c)
    assert any("1 detalhes de contrato sem resposta" in a for a in c.avisos) and any("1 contratos da página sem tabela no detalhe" in a for a in c.avisos)
    assert set(itens_do_ano(c, 2026)) == {H["b"], H["c"]}
    assert lidos(c, "coleta_arquivo", 2026)[0]["detalhes"]["lidos"].keys() == {H["b"], H["c"]}


def test_etapa_contratos_prazo_esgotado_mantem_o_que_ja_estava_gravado(tmp_path):
    c = coletor(tmp_path, hoje=date(2026, 11, 2))
    Armazem(c.base).gravar(comum.CHAVE, [gastos.contrato({"tipo": "contrato", "idFonte": "z", "fonte": "https://x", "encerrado": False, "aditamentos": 0}, 2026),
                                         gastos.coleta_arquivo("orgao", 2026, "2026-11-01", lidos={"z": "2026-11-01"})])
    c.rede.rotas[comum.CONTRATOS_PAGINA] = lambda: pagina_de_contratos(("a", 1, 2026))

    def esgotado():
        raise PrazoEsgotado("prazo de coleta esgotado")

    c.rede.rotas[comum.DETALHE_CONTRATO.format(hash=H["a"])] = esgotado
    with pytest.raises(PrazoEsgotado):
        gastos.contratos(c)
    assert [r["id_fonte"] for r in lidos(c, "contrato", 2026)] == ["contrato|z"]


def test_etapa_contratos_so_rele_ano_recente_e_mudanca_em_ano_antigo(tmp_path, monkeypatch):
    monkeypatch.setattr(gastos, "PRIMEIRO_ANO", 2023)
    c = coletor(tmp_path, hoje=date(2026, 11, 2))
    base = {"tipo": "contrato", "encerrado": False, "aditamentos": 0, "fonte": "https://x"}
    ano_dos = {"a": 2023, "b": 2026, "c": 2024}
    registros = [gastos.contrato({**base, "idFonte": H[h]}, ano) for h, ano in ano_dos.items()]
    lidos_por_ano = {2023: {H["a"]: "2000-01-01"}, 2026: {H["b"]: "2000-01-01"}, 2024: {H["c"]: "2024-01-01"}}
    Armazem(c.base).gravar(comum.CHAVE, registros + [gastos.coleta_arquivo("orgao", ano, "2026-01-01", lidos=v) for ano, v in lidos_por_ano.items()])
    encerrado = b'<div class="modulo_contratos_encerrado" style="display: none">' + CARTAO.format(h=H["c"], n=3, ano=2024).encode("latin-1") + b"</div>"
    c.rede.rotas[comum.CONTRATOS_PAGINA] = lambda: pagina_de_contratos(("a", 1, 2023), ("b", 2, 2026)) + encerrado
    rota_detalhes(c)
    gastos.contratos(c)
    assert sorted(p for p in c.rede.pedidos if "detContrato" in p) == sorted(comum.DETALHE_CONTRATO.format(hash=H[h]) for h in "bc")


# ---------------------------------------------------------------- regras da verba

def test_etapa_regras_grava_e_nao_apaga_sem_links(tmp_path):
    c = coletor(tmp_path)
    c.rede.rotas[comum.DESPESAS_PAGINA] = lambda: amostra("regras")["trecho"].encode("utf-8")
    gastos.regras(c)
    (r,) = lidos(c, "regra_ressarcimento")
    assert r["ano_documento"] == 2002 and len(r["documentos"]) == 3 and r["url"] == comum.DESPESAS_PAGINA and r["fonte_id"] == gastos.F_REGRAS
    c.rede.rotas[comum.DESPESAS_PAGINA] = lambda: b"<p>sem links</p>"
    with pytest.raises(RuntimeError, match="mantém o arquivo anterior"):
        gastos.regras(c)
    assert lidos(c, "regra_ressarcimento") == [r]


# ---------------------------------------------------------------- coletor

def test_coletor_tem_as_etapas_de_gastos_antes_de_concluir_e_os_contratos(tmp_path):
    c = Coletor(base=tmp_path / "base", hoje=HOJE, registro={})
    nomes = [n for n, _ in c.etapas()]
    assert nomes[-5:] == ["remuneração", "verba", "contratos e atas de registro de preço", "regras da verba", "concluir"]
    assert {"estadual_sp_verba", "estadual_sp_folha", "estadual_sp_contratos", "estadual_sp_regras"} <= {d["nome"] for d in Coletor.CONTRATOS}
