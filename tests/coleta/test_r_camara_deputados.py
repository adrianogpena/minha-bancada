import io
import json
import time
import zipfile
from datetime import date, timedelta

import pytest

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.camara import deputados as dep
from coleta.camara.deputados import portal
from coleta.camara.deputados.registros import API, F_DEPUTADO, id_despesa
from nucleo.esquemas import Parlamentar

HOJE = date(2026, 12, 7)
AMOSTRAS = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"
LONGE = lambda: time.monotonic() + 1000  # noqa: E731

DETALHE_DEP = {"dados": {
    "nomeCivil": "FULANO DA SILVA", "dataNascimento": "1980-02-03", "municipioNascimento": "Recife",
    "ufNascimento": "PE", "escolaridade": "Superior", "redeSocial": ["https://x.com/fulano"],
    "ultimoStatus": {"nomeEleitoral": "Fulano", "siglaPartido": "ABC", "siglaUf": "PE", "urlFoto": "http://foto",
                     "email": "dep@camara.leg.br", "situacao": "Exercício", "condicaoEleitoral": "Titular",
                     "gabinete": {"predio": "4", "sala": "", "andar": "2", "telefone": None, "email": "g@x", "extra": "x"}}}}


def coletor(tmp_path, hoje=HOJE):
    return dep.Coletor(base=tmp_path / "base", hoje=hoje, registro={})


def roteador(c, rotas: dict):
    """Troca `c.json`: rotas = {caminho da API: dict | callable(**params) | Exception}; o que não está nas rotas devolve lista vazia."""
    chamadas = []

    def falso(url, **kw):
        caminho = url[len(API):] if url.startswith(API) else url
        params = kw.get("params") or {}
        chamadas.append((caminho, params))
        r = rotas.get(caminho, {"dados": []})
        if isinstance(r, Exception):
            raise r
        return r(**params) if callable(r) else r

    c.json = falso
    return chamadas


def ficha(c, dados, ano=2025, cota=None, anterior=None):
    return c.ficha(dados, ano, cota, anterior or {}, LONGE())


# ---------------------------------------------------------------- ficha

def test_ficha_normaliza_campos(tmp_path):
    c = coletor(tmp_path)
    roteador(c, {"/deputados/7": DETALHE_DEP, "/deputados/7/despesas": {"dados": [
        {"mes": 3, "tipoDespesa": "Passagens", "valorLiquido": 120.5, "nomeFornecedor": "Cia", "dataDocumento": "2025-03-01", "urlDocumento": "http://nf"},
        {"mes": 4, "tipoDespesa": "Outros", "valorLiquido": None}], "links": []}})
    p, despesas = ficha(c, {"id": 7, "nome": "Fulano (lista)"})
    assert (p.nome, p.partido, p.uf, p.situacao, p.nome_civil, p.nascimento, p.email) == (
        "Fulano", "ABC", "PE", "Exercício", "FULANO DA SILVA", "1980-02-03", "dep@camara.leg.br")
    assert p.fonte_id == F_DEPUTADO and p.id_fonte == "7" and p.url == "https://www.camara.leg.br/deputados/7"
    assert p.detalhes["gabinete"] == {"predio": "4", "andar": "2", "email": "g@x"}
    assert p.detalhes["redesSociais"] == ["https://x.com/fulano"] and p.detalhes["naLista"] is True and p.detalhes["despesasAno"] == 2025
    assert [(d.mes, d.categoria, d.valor, d.fornecedor, d.data, d.detalhes) for d in despesas] == [
        (3, "Passagens", 120.5, "Cia", "2025-03-01", {"documento": "http://nf", "ordem": 0}), (4, "Outros", 0.0, None, None, {"documento": None, "ordem": 1})]
    assert despesas[0].url == "http://nf" and despesas[0].parlamentar == "7" and despesas[0].tipo == "cota" and despesas[0].ano == 2025


def test_ficha_usa_dados_da_lista_se_faltar_status(tmp_path):
    c = coletor(tmp_path)
    roteador(c, {"/deputados/7": {"dados": {"ultimoStatus": None}}})
    p, _ = ficha(c, {"id": 7, "nome": "Lista", "siglaPartido": "XYZ", "siglaUf": "SP"})
    assert (p.nome, p.partido, p.uf) == ("Lista", "XYZ", "SP")
    assert p.detalhes["gabinete"] == {} and p.detalhes["redesSociais"] == []


def test_ficha_despesas_falham_sem_derrubar(tmp_path):
    c = coletor(tmp_path)
    roteador(c, {"/deputados/7": DETALHE_DEP, "/deputados/7/despesas": RuntimeError("HTTP 503")})
    _, despesas = ficha(c, {"id": 7, "nome": "F"})
    assert despesas == [] and any("despesas de F" in a for a in c.avisos)


CSV_COTA = '''﻿"txtFornecedor";"txtCNPJCPF";"txtDescricao";"datEmissao";"vlrLiquido";"numMes";"numAno";"ideCadastro";"nuDeputadoId";"urlDocumento"
"Cia A";"02.964.380/0001-00";"Passagens";"2026-01-05T00:00:00";"100.5";"1";"2026";"7";"2227";"http://nf1"
"Cia B";"";"Combustíveis";"2026-02-05T00:00:00";"20";"2";"2026";"7";"2227";""
"Cia C";"1";"Outros";"2025-12-05T00:00:00";"5";"12";"2025";"7";"2227";""
"Cia D";"1";"Outros";"2026-01-05T00:00:00";"5";"1";"2026";"";"2227";""
'''


def zip_da_cota(texto=CSV_COTA):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Ano-2026.csv", texto.encode("utf-8"))
    return buf.getvalue()


def test_cota_csv_agrupa_por_deputado(tmp_path):
    c = coletor(tmp_path)
    pedidos = []
    c.baixar = lambda url, **k: pedidos.append(url) or zip_da_cota()
    cota = c.cota_csv(2026)
    assert pedidos == ["https://www.camara.leg.br/cotas/Ano-2026.csv.zip"]
    assert list(cota) == [7]
    assert [i["fornecedor"] for i in cota[7]] == ["Cia B", "Cia A"]
    assert cota[7][1] == {"mes": 1, "tipo": "Passagens", "valor": 100.5, "fornecedor": "Cia A", "cnpj": "02964380000100",
                          "data": "2026-01-05", "documento": "http://nf1"}
    assert cota[7][0]["documento"] is None


def test_cota_csv_cnpj_invalido_ou_mascarado_vira_none(tmp_path):
    c = coletor(tmp_path)
    texto = CSV_COTA.split("\n")[0] + '\n"A";"***.123.456-**";"x";"2026-01-01";"1";"1";"2026";"7";"1";""\n"B";"12345678000100";"x";"2026-01-01";"1";"1";"2026";"7";"1";""\n'
    c.baixar = lambda url, **k: zip_da_cota(texto)
    assert [i["cnpj"] for i in c.cota_csv(2026)[7]] == [None, None]


def test_ficha_usa_a_cota_do_csv_e_repetidas_ganham_ids_diferentes(tmp_path):
    c = coletor(tmp_path)
    roteador(c, {"/deputados/7": DETALHE_DEP})
    item = {"mes": 1, "tipo": "Passagens", "valor": 3.0, "fornecedor": "Cia", "cnpj": None, "data": "2026-01-02", "documento": None}
    _, despesas = ficha(c, {"id": 7, "nome": "F"}, 2026, {7: [item, dict(item)]})
    assert len({d.id_fonte for d in despesas}) == 2
    assert despesas[0].id_fonte == id_despesa(7, 2026, item, 0)
    assert despesas[0].url == "https://www.camara.leg.br/cotas/Ano-2026.csv.zip"


# ---------------------------------------------------------------- deputados (lista, gravação, prazo)

def parlamentar(did, nome="X", na_lista=True, **detalhes):
    return Parlamentar(fonte_id=F_DEPUTADO, id_fonte=str(did), casa="camara", nome=nome, detalhes={"naLista": True, **detalhes} if na_lista else detalhes)


def combinar(c, lista, ficha_falsa, cota=None):
    c.api_todos = lambda caminho, **p: lista
    c.cota_csv = lambda ano: cota if cota is not None else {}
    c.ficha = ficha_falsa


def test_deputados_grava_fichas_despesas_e_marca_a_lista(tmp_path):
    c = coletor(tmp_path)
    c.armazem.gravar(c.CHAVE, [parlamentar(9, "Antigo", despesasAno=2026)])
    item = {"mes": 1, "tipo": "T", "valor": 1.0, "fornecedor": None, "cnpj": None, "data": "2026-01-01", "documento": None}
    resultado = {1: (parlamentar(1, "A"), c.despesas_da_cota(1, 2026, [item])), 2: (parlamentar(2, "B"), [])}
    combinar(c, [{"id": 1, "nome": "A"}, {"id": 2, "nome": "B"}], lambda d, ano, cota, anterior, limite: resultado[d["id"]])
    c.deputados()
    por_id = {int(p["id_fonte"]): p for p in c.armazem.ler(c.CHAVE, "parlamentar")}
    assert sorted(por_id) == [1, 2, 9] and por_id[1]["detalhes"]["naLista"] and "naLista" not in por_id[9]["detalhes"]
    assert [d["parlamentar"] for d in c.armazem.ler(c.CHAVE, "despesa", 2026)] == ["1"]
    assert c.estado["completaEm"] == "2026-12-07"


def test_deputados_cota_sem_nenhum_deputado_cai_na_api(tmp_path):
    c = coletor(tmp_path)
    usadas = []
    combinar(c, [{"id": 1, "nome": "A"}], lambda d, ano, cota, anterior, limite: usadas.append(cota) or (parlamentar(1), []), cota={2227: [{}]})
    c.deputados()
    assert usadas == [None] and any("usando a API" in a for a in c.avisos)


def test_deputados_cota_do_csv_e_repassada_quando_serve(tmp_path):
    c = coletor(tmp_path)
    usadas = []
    cota = {1: [], 2227: []}
    combinar(c, [{"id": 1, "nome": "A"}], lambda d, ano, cota, anterior, limite: usadas.append(cota) or (parlamentar(1), []), cota=cota)
    c.deputados()
    assert usadas == [cota] and not c.avisos


def test_deputados_prazo_esgotado_mantem_ficha_anterior(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    c.armazem.gravar(c.CHAVE, [parlamentar(1, "A", na_lista=False), parlamentar(2, "B", na_lista=False)])
    c.api_todos = lambda caminho, **p: [{"id": 1, "nome": "A"}, {"id": 2, "nome": "B"}]
    c.cota_csv = lambda ano: {}
    monkeypatch.setattr(dep, "PRAZO_DEPUTADOS_MIN", -1)
    roteador(c, {})
    c.deputados()
    guardados = {p["id_fonte"]: p["detalhes"] for p in c.armazem.ler(c.CHAVE, "parlamentar")}
    assert set(guardados) == {"1", "2"} and all(d["naLista"] for d in guardados.values())
    assert any("prazo de -1 min" in a for a in c.avisos)


def test_deputados_prazo_da_base_guarda_o_que_leu_e_termina(tmp_path):
    c = coletor(tmp_path)
    c.armazem.gravar(c.CHAVE, [parlamentar(2, "B", na_lista=False)])
    c.api_todos = lambda caminho, **p: [{"id": 1, "nome": "A"}, {"id": 2, "nome": "B"}]
    c.cota_csv = lambda ano: {}

    def f(d, ano, cota, anterior, limite):
        if d["id"] == 2:
            raise PrazoEsgotado("fim")
        return parlamentar(1, "A"), []

    c.ficha = f
    with pytest.raises(PrazoEsgotado):
        c.deputados()
    assert {p["id_fonte"] for p in c.armazem.ler(c.CHAVE, "parlamentar")} == {"1", "2"}


def test_deputados_aborta_com_muitas_falhas(tmp_path):
    c = coletor(tmp_path)

    def quebra(d, ano, cota, anterior, limite):
        if d["id"] < 5:
            raise RuntimeError("API fora")
        return parlamentar(d["id"]), []

    c.armazem.gravar(c.CHAVE, [parlamentar(1, "A")])
    combinar(c, [{"id": i, "nome": str(i)} for i in range(10)], quebra)
    with pytest.raises(RuntimeError, match="Muitas falhas"):
        c.deputados()
    assert sorted(int(p["id_fonte"]) for p in c.armazem.ler(c.CHAVE, "parlamentar") if p["detalhes"].get("naLista")) == [1, 5, 6, 7, 8, 9]


def test_deputados_tolera_poucas_falhas(tmp_path):
    c = coletor(tmp_path)

    def quebra(d, ano, cota, anterior, limite):
        if d["id"] == 0:
            raise RuntimeError("API fora")
        return parlamentar(d["id"]), []

    combinar(c, [{"id": i, "nome": str(i)} for i in range(10)], quebra)
    c.deputados()
    assert sorted(int(p["id_fonte"]) for p in c.armazem.ler(c.CHAVE, "parlamentar") if p["detalhes"].get("naLista")) == list(range(1, 10))
    assert any("deputado 0" in a for a in c.avisos)


def test_rodar_etapa_que_falha_nao_derruba_as_outras(tmp_path):
    c = coletor(tmp_path)
    c.deputados = lambda: (_ for _ in ()).throw(RuntimeError("fora"))
    chamadas = []
    c.recursos = lambda: chamadas.append("recursos")
    c.orgaos = lambda: chamadas.append("orgaos")
    c.blocos = lambda: chamadas.append("blocos")
    c.presenca_eventos = lambda: chamadas.append("presenca")
    assert [n for n, _ in c.etapas()] == ["deputados", "recursos", "orgaos", "blocos", "presenca-eventos"]
    assert c.rodar() == 0 and chamadas == ["recursos", "orgaos", "blocos", "presenca"]
    assert c.armazem.estado(c.CHAVE)["etapas_falhas"] == ["deputados"]


# ---------------------------------------------------------------- complementos

ROTAS_COMPLEMENTOS = {
    "/deputados/7": DETALHE_DEP, "/deputados/7/despesas": {"dados": []}, "/deputados/7/frentes": {"dados": [
        {"id": 1, "titulo": " Frente A ", "idLegislatura": 57}, {"id": 2, "titulo": "Frente B", "idLegislatura": 56}]},
    "/deputados/7/profissoes": {"dados": [{"dataHora": "2019-02-06T18:58", "codTipoProfissao": 1, "titulo": " Empresário "},
                                          {"dataHora": None, "codTipoProfissao": None, "titulo": None}]},
    "/deputados/7/ocupacoes": {"dados": [{"titulo": " Diretor ", "entidade": "Cooperativa X", "entidadeUF": "AP", "entidadePais": "Brasil",
                                          "anoInicio": 2005, "anoFim": None}, {"titulo": None, "entidade": "Sem título"}]},
    "/deputados/7/mandatosExternos": {"dados": [{"cargo": "Vereador(a)", "siglaUf": "AP", "municipio": "Macapá", "anoInicio": "2009",
                                                 "anoFim": "2016", "siglaPartidoEleicao": "PMDB"}]},
    "/deputados/7/historico": {"dados": [
        {"idLegislatura": 56, "dataHora": "2019-02-01T11:45", "siglaPartido": "PR", "situacao": "Exercício"},
        {"idLegislatura": 57, "dataHora": "2023-02-01T00:00", "siglaPartido": "ABC", "situacao": "Exercício", "condicaoEleitoral": "Titular",
         "descricaoStatus": "Posse"}]},
    "/deputados/7/discursos": {"dados": [{"dataHoraInicio": "2026-09-02T11:36", "tipoDiscurso": "PELA ORDEM", "faseEvento": {"titulo": "Ordem do Dia"},
                                          "sumario": "Orientou&nbsp;a bancada.", "urlTexto": None, "urlVideo": "https://v/1", "transcricao": "longa"}]},
    "/deputados/7/eventos": {"dados": [{"id": 9, "dataHoraInicio": "2026-09-03T10:00", "descricaoTipo": "Audiência Pública Externa",
                                        "descricao": "Debate  sobre saúde", "orgaos": [{"sigla": "CSAUDE"}, {"sigla": "CCJC"}]},
                                       {"id": 8, "dataHoraInicio": "2025-05-01T09:00", "descricaoTipo": "Reunião Deliberativa", "descricao": None,
                                        "orgaos": []}]},
}


def test_ficha_guarda_so_frentes_da_legislatura_e_grava_complementos(tmp_path):
    c = coletor(tmp_path)
    chamadas = roteador(c, ROTAS_COMPLEMENTOS)
    d = ficha(c, {"id": 7, "nome": "F"})[0].detalhes
    assert d["frentes"] == [{"id": 1, "titulo": "Frente A"}]
    assert d["profissoes"] == [{"titulo": "Empresário", "desde": "2019-02-06"}]
    assert d["ocupacoes"] == [{"titulo": "Diretor", "entidade": "Cooperativa X", "uf": "AP", "inicio": 2005, "fim": None}]
    assert d["mandatosExternos"] == [{"cargo": "Vereador(a)", "uf": "AP", "municipio": "Macapá", "inicio": "2009", "fim": "2016", "partido": "PMDB"}]
    assert d["historico"] == [{"data": "2023-02-01", "partido": "ABC", "situacao": "Exercício", "condicao": "Titular", "descricao": "Posse"}]
    assert d["discursos"] == [{"data": "2026-09-02", "tipo": "PELA ORDEM", "fase": "Ordem do Dia", "sumario": "Orientou a bancada.", "link": "https://v/1"}]
    assert d["discursosResumo"] == {"total": 1, "porAno": {"2026": 1}, "porTipo": {"Pela Ordem": 1}, "temas": []}
    assert d["eventos"]["total"] == 2 and d["eventos"]["porAno"] == {"2026": 1, "2025": 1}
    assert d["eventos"]["recentes"][0] == {"id": 9, "data": "2026-09-03", "tipo": "Audiência Pública Externa", "titulo": "Debate sobre saúde", "orgao": "CSAUDE, CCJC"}
    assert d["complementosEm"] == "2026-12-07"
    discursos = [p for caminho, p in chamadas if caminho == "/deputados/7/discursos"]
    assert any(p.get("itens") == dep.DISCURSOS_RECENTES and p["dataInicio"] == dep.INICIO_LEGISLATURA for p in discursos)


def test_ficha_frentes_falham_sem_derrubar(tmp_path):
    c = coletor(tmp_path)
    roteador(c, {**ROTAS_COMPLEMENTOS, "/deputados/7/frentes": RuntimeError("fora")})
    d = ficha(c, {"id": 7, "nome": "F"})[0].detalhes
    assert "frentes" not in d and any("frentes" in a for a in c.avisos)


def test_complementos_leitura_incremental_so_pede_o_novo_e_soma_ao_guardado(tmp_path):
    c = coletor(tmp_path)
    corte = (HOJE - timedelta(days=10)).isoformat()
    novo_dia = HOJE.isoformat()
    anterior = {
        "complementosEm": (HOJE - timedelta(days=30)).isoformat(),
        "eventos": {"total": 5, "porAno": {"2025": 5}, "recentes": [{"id": 3, "data": "2025-12-01", "tipo": "T", "titulo": None, "orgao": None}]},
        "leituraIncremental": {
            "discursos": {"corte": corte, "completaEm": novo_dia, "base": {"porAno": {"2025": 4}, "porTipo": {"Pela Ordem": 4}, "palavras": {"saude": 3}}},
            "eventos": {"corte": corte, "completaEm": novo_dia, "base": {"porAno": {"2025": 5}}}}}
    chamadas = roteador(c, {
        **ROTAS_COMPLEMENTOS,
        "/deputados/7/discursos": lambda **p: {"dados": [{"dataHoraInicio": f"{novo_dia}T10:00", "tipoDiscurso": "PELA ORDEM", "sumario": "Saude publica"}]},
        "/deputados/7/eventos": lambda **p: {"dados": [{"id": 9, "dataHoraInicio": f"{novo_dia}T10:00", "descricaoTipo": "Audiência", "descricao": "Debate", "orgaos": []}]}})
    d = ficha(c, {"id": 7, "nome": "F"}, anterior=anterior)[0].detalhes
    pedidos = [p for caminho, p in chamadas if caminho in ("/deputados/7/eventos", "/deputados/7/discursos") and p.get("itens") != dep.DISCURSOS_RECENTES]
    assert pedidos and all(p["dataInicio"] == corte for p in pedidos)
    assert d["discursosResumo"]["total"] == 5 and d["discursosResumo"]["porTipo"] == {"Pela Ordem": 5} and d["discursosResumo"]["temas"] == [["saude", 4]]
    assert d["eventos"]["total"] == 6 and d["eventos"]["porAno"] == {"2026": 1, "2025": 5}
    assert [r["id"] for r in d["eventos"]["recentes"]] == [9, 3]
    assert d["leituraIncremental"]["eventos"]["base"] == {"porAno": {"2025": 5}}
    assert d["leituraIncremental"]["discursos"]["base"]["porAno"] == {"2025": 4}


def test_complementos_leitura_completa_quando_a_de_seguranca_venceu(tmp_path):
    c = coletor(tmp_path)
    velho = (HOJE - timedelta(days=dep.RENOVAR_COMPLETA_DIAS + 1)).isoformat()
    anterior = {"complementosEm": velho, "leituraIncremental": {"eventos": {"corte": velho, "completaEm": velho, "base": {"porAno": {"2025": 99}}}}}
    chamadas = roteador(c, ROTAS_COMPLEMENTOS)
    d = ficha(c, {"id": 7, "nome": "F"}, anterior=anterior)[0].detalhes
    assert any(caminho == "/deputados/7/eventos" and p["dataInicio"] == dep.INICIO_LEGISLATURA for caminho, p in chamadas)
    assert d["eventos"]["total"] == 2
    assert d["leituraIncremental"]["eventos"]["completaEm"] == HOJE.isoformat()


def test_complementos_recentes_nao_consultam_de_novo(tmp_path):
    c = coletor(tmp_path)
    anterior = {"profissoes": [{"titulo": "Médico", "desde": None}], "mandatosExternos": [], "historico": [], "discursos": [], "complementosEm": HOJE.isoformat()}
    chamadas = roteador(c, ROTAS_COMPLEMENTOS)
    d = ficha(c, {"id": 7, "nome": "F"}, anterior=anterior)[0].detalhes
    assert d["profissoes"] == [{"titulo": "Médico", "desde": None}]
    assert not any(caminho.endswith(("/profissoes", "/ocupacoes", "/historico", "/discursos", "/mandatosExternos")) for caminho, _ in chamadas)


def test_complemento_que_falha_mantem_o_anterior(tmp_path):
    c = coletor(tmp_path)
    antigo = (HOJE - timedelta(days=30)).isoformat()
    roteador(c, {**ROTAS_COMPLEMENTOS, "/deputados/7/discursos": RuntimeError("fora")})
    d = ficha(c, {"id": 7, "nome": "F"}, anterior={"discursos": [{"data": "2026-01-01"}], "complementosEm": antigo})[0].detalhes
    assert d["discursos"] == [{"data": "2026-01-01"}] and d["profissoes"] and d["complementosEm"] == antigo
    assert any("discursos" in a for a in c.avisos)


# ---------------------------------------------------------------- órgãos, blocos, presença

def test_orgaos_agrupa_por_deputado_e_ignora_sem_sigla_ou_id(tmp_path):
    c = coletor(tmp_path)
    uri = API + "/deputados/"
    c.arquivo = lambda caminho: [
        {"siglaOrgao": "CSAUDE", "nomeOrgao": "Comissão de Saúde", "nomePublicacaoOrgao": "Saúde", "uriDeputado": uri + "7", "cargo": "Titular",
         "dataInicio": "2025-03-01", "dataFim": ""},
        {"siglaOrgao": "", "uriDeputado": uri + "7"}, {"siglaOrgao": "X", "uriDeputado": "sem-id"}]
    c.orgaos()
    [o] = list(c.armazem.ler(c.CHAVE, "orgao_deputado"))
    assert (o["parlamentar"], o["sigla"], o["nome"], o["cargo"], o["inicio"], o.get("fim")) == ("7", "CSAUDE", "Saúde", "Titular", "2025-03-01", None)


def test_blocos_guardam_partidos_e_historico_so_muda_com_a_composicao(tmp_path):
    lista = [{"id": "1", "nome": "A, B", "federacao": False}, {"id": "2", "nome": "PL", "federacao": False}]
    c = coletor(tmp_path)
    c.api_todos = lambda caminho, **p: lista
    c.api = lambda caminho, **p: {"dados": [{"sigla": "A"}, {"sigla": "B"}] if caminho.endswith("/1/partidos") else []}
    c.blocos()
    assert [(b["nome"], b["partidos"]) for b in c.armazem.ler(c.CHAVE, "bloco")] == [("A, B", ["A", "B"]), ("PL", [])]
    c.hoje = date(2026, 12, 8)
    c.blocos()
    assert [h["desde"] for h in c.armazem.ler(c.CHAVE, "blocos_historico")] == ["2026-12-07"]
    lista.append({"id": "3", "nome": "NOVO", "federacao": True})
    c.hoje = date(2026, 12, 9)
    c.blocos()
    historico = list(c.armazem.ler(c.CHAVE, "blocos_historico"))
    assert [h["desde"] for h in historico] == ["2026-12-07", "2026-12-09"] and len(historico[1]["blocos"]) == 3


def test_tipo_evento_separa_sessoes_comissoes_e_outros():
    assert [dep.tipo_evento(t) for t in ("Sessão Deliberativa", "Reunião Deliberativa", "Audiência Pública", "Sessão Não Deliberativa Solene", None)] == [
        "sessoes", "comissoes", "comissoes", "outros", "outros"]


def arquivos_de_presenca(caminho):
    if caminho.startswith("eventos/"):
        return [{"id": 1, "descricaoTipo": "Sessão Deliberativa", "situacao": "Encerrada"}, {"id": 2, "descricaoTipo": "Sessão Deliberativa", "situacao": "Cancelada"},
                {"id": 3, "descricaoTipo": "Reunião Deliberativa", "situacao": "Encerrada (Final)"}]
    return [{"idEvento": 1, "idDeputado": 7}, {"idEvento": 1, "idDeputado": 7}, {"idEvento": 3, "idDeputado": 7}, {"idEvento": 9, "idDeputado": 8}]


def test_presenca_conta_por_tipo_sem_repetir_e_nao_baixa_ano_encerrado(tmp_path):
    c = coletor(tmp_path)
    for ano in (2023, 2024, 2025):
        c.armazem.caminho(c.CHAVE, "presenca", ano).parent.mkdir(parents=True, exist_ok=True)
        c.armazem.caminho(c.CHAVE, "presenca", ano).write_text("")
    pedidos = []
    c.arquivo = lambda caminho: pedidos.append(caminho) or arquivos_de_presenca(caminho)
    c.presenca_eventos()
    assert pedidos == ["eventos/json/eventos-2026.json", "eventosPresencaDeputados/json/eventosPresencaDeputados-2026.json"]
    registros = {r["id_fonte"]: r for r in c.armazem.ler(c.CHAVE, "presenca", 2026)}
    assert registros["2026"]["detalhes"] == {"sessoesDeliberativas": 1}
    assert (registros["2026-7"]["sessoes"], registros["2026-7"]["detalhes"]) == (1, {"comissoes": 1, "outros": 0})
    assert (registros["2026-8"]["sessoes"], registros["2026-8"]["detalhes"]) == (0, {"comissoes": 0, "outros": 1})


def test_presenca_ano_que_falha_mantem_o_guardado(tmp_path):
    c = coletor(tmp_path, hoje=date(2023, 6, 1))
    c.arquivo = lambda caminho: (_ for _ in ()).throw(RuntimeError("fora"))
    c.presenca_eventos()
    assert list(c.armazem.ler(c.CHAVE, "presenca")) == [] and any("presença em eventos de 2023" in a for a in c.avisos)


# ---------------------------------------------------------------- recursos do portal

def pagina_deputado(gasto="1.000,00"):
    return f"""<table id="percentualgastoverbagabinete"><tbody><tr><td>Gasto</td><td>{gasto}</td><td>50.00%</td></tr>
      <tr><td>Não utilizado</td><td>1.000,00</td><td>50.00%</td></tr></tbody></table>
      <table id="gastomensalverbagabinete"><tbody><tr><td>JAN</td><td>400,00</td><td>20.00%</td></tr><tr><td>MAR</td><td>600,00</td><td>30.00%</td></tr></tbody></table>
      <a href="x/verba-gabinete?ano=2026">mais</a> limite mensal de R$ 2.000,00 para pagar salários
      <section id="recursos-section"><div class="beneficio"><h3 class="beneficio__titulo">Salário mensal bruto <a>?</a></h3><a class="beneficio__info">R$ 46.366,19</a></div>
      <div class="beneficio"><h3 class="beneficio__titulo">Imóvel funcional <a>?</a></h3><span class="beneficio__info beneficio__info--centralizado">
        Faz uso desde 20/02/2019 </span></div></section>
      <div class="atualizacao-secao">Informações de recursos atualizadas em 29/10/2026 06:00</div>"""


class Pagina:
    def __init__(self, text):
        self.text = text


def test_recursos_le_pagina_e_ignora_salario():
    r = portal.ler_recursos_camara(pagina_deputado())
    assert r["beneficios"] == [["Imóvel funcional", "Faz uso desde 20/02/2019"]]
    assert r["verba"] == {"gasto": 1000.0, "naoUtilizado": 1000.0, "porMes": [[1, 400.0], [3, 600.0]], "limiteMensal": 2000.0}
    assert r["ano"] == 2026 and r["atualizadoEm"] == "2026-10-29T06:00"
    assert portal.ler_recursos_camara("<html>sem bloco</html>") is None


def test_pessoal_gabinete_conta_por_grupo_sem_nomes():
    linha = '<tr class="d-md-flex"><td scope="row">NOME %d</td><td class="alinhar-esquerda">%s</td><td>SP01</td></tr>'
    pagina = ('<h2>Pessoal de gabinete - 2026</h2><span class="titulo-secao__texto">Em exercício</span><table><tbody>'
              + linha % (1, "SECRETÁRIO PARLAMENTAR") + linha % (2, "SECRETÁRIO PARLAMENTAR") + linha % (3, "CARGO DE NATUREZA ESPECIAL")
              + '</tbody></table><span class="titulo-secao__texto">Histórico de contratação</span><table><tbody>' + linha % (4, "ANTIGO") + '</tbody></table>')
    assert portal.ler_pessoal_gabinete(pagina) == {"ano": 2026, "total": 3, "porGrupo": [("Secretário parlamentar", 2), ("Cargo de natureza especial", 1)]}
    assert portal.ler_pessoal_gabinete("<html></html>") is None


def test_verba_ano_e_presenca_plenario_leem_tabelas():
    verba = ('<table><tbody><tr><td>01</td><td class="d">125.478,69</td><td class="d">122.903,80</td></tr>'
             '<tr><td>02</td><td>133.170,54</td><td>131.610,99</td></tr></tbody></table>')
    assert portal.ler_verba_ano(verba) == [[1, 125478.69, 122903.8], [2, 133170.54, 131610.99]]
    assert portal.ler_verba_ano("<html></html>") is None
    linhas = [("Total de sessões deliberativas com Ordem do Dia iniciada, na Sessão Legislativa*", 127),
              ("Total de ausências não justificadas em sessões deliberativas com Ordem do Dia iniciada*", 10),
              ("Total de dias com sessões deliberativas realizadas no período", 121), ("Total de dias com presença nas sessões deliberativas", 105),
              ("Total de dias com ausências justificadas em sessões deliberativas", 7), ("Total de dias com ausências não justificadas em sessões deliberativas", 9)]
    pagina = "<table><tbody>" + "".join(f"<tr><td><b>{t}</b></td><td> {n} </td><td>1%</td></tr>" for t, n in linhas) + "</tbody></table>"
    assert portal.ler_presenca_plenario(pagina) == {"sessoesOD": 127, "ausenciasOD": 10, "dias": 121, "presentes": 105, "justificadas": 7, "naoJustificadas": 9}
    assert portal.ler_presenca_plenario("<table><tbody></tbody></table>") is None


def test_recursos_mantem_anterior_quando_pagina_falha_e_avisa_sem_bloco(tmp_path):
    c = coletor(tmp_path)
    c.armazem.gravar(c.CHAVE, [parlamentar(1), parlamentar(2), parlamentar(3), parlamentar(4, na_lista=False)])
    c.gravar([dep.RecursosDeputado(fonte_id="camara-deputados.camara_portal_recursos", id_fonte="2", parlamentar="2", recursos={"ano": 2025, "beneficios": [["Velho", "x"]]})])
    paginas = {"/1": Pagina(pagina_deputado()), "/3": Pagina("<html></html>")}

    def get(url, **k):
        if url.endswith("/2"):
            raise RuntimeError("HTTP 503")
        return paginas.get(url[url.rindex("/"):], Pagina("<html></html>"))

    c.get = get
    c.recursos()
    r = {d["parlamentar"]: d["recursos"] for d in c.armazem.ler(c.CHAVE, "recursos_deputado")}
    assert r["1"]["beneficios"] and r["2"]["beneficios"] == [["Velho", "x"]] and set(r) == {"1", "2"}
    assert r["1"]["verbaAnos"].keys() == {"2023", "2024", "2025"} and r["1"]["presenca"].keys() == {"2023", "2024", "2025", "2026"}
    assert any("sem o bloco" in a for a in c.avisos)


def test_recursos_sem_lista_de_deputados_falha(tmp_path):
    with pytest.raises(RuntimeError, match="lista de deputados vazia"):
        coletor(tmp_path).recursos()


# ---------------------------------------------------------------- contratos

@pytest.mark.parametrize("contrato", dep.Coletor.CONTRATOS, ids=lambda c: c["nome"])
def test_contrato_tem_amostra_com_os_campos_usados(contrato):
    arquivo = AMOSTRAS / f"{contrato['nome']}.json"
    if not arquivo.exists():
        pytest.skip("amostra ainda não gravada (MB_GRAVAR_AMOSTRAS=1)")
    amostra = json.loads(arquivo.read_text(encoding="utf-8"))["amostra"]
    if contrato.get("html"):
        falhas, _ = contrato["html"](amostra)
        assert falhas == []
        return
    forma = contratos._contrato_apis().forma(amostra)
    falhas, _ = contratos.comparar(forma, forma, contrato["usados"])
    assert falhas == []
