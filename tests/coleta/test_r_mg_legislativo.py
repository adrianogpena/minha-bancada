import json
from datetime import date

import pytest

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais.mg import Coletor, comum, gastos, legislativo
from nucleo.armazem import Armazem

HOJE = date(2026, 10, 22)
FIX = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"
FICHA = "https://dadosabertos.almg.gov.br/api/v2/deputados/12193?formato=json"
DEPUTADOS = [{"id": "9", "nome": "Fulano de Tal", "nomeCivil": None}]


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, hoje=HOJE):
    return Coletor(base=tmp_path / "base", hoje=hoje, registro={})


def lidos(c, entidade, ano=None):
    return list(Armazem(c.base).ler(comum.CHAVE, entidade, ano))


def guardar_deputados(c, deputados=DEPUTADOS):
    c.substituir("parlamentar", None, [comum.parlamentar({"titular": True, **d}, i) for i, d in enumerate(deputados)])


def guardar_materias(c, anos, coletado="2026-10-20", completa="2026-10-15"):
    for ano in anos:
        c.gravar([comum.coleta_arquivo("materias", ano, coletado, completa)])


def usar_api(c, resposta):
    chamadas = []

    def json_falso(url, **kw):
        caminho = url.removeprefix(f"{comum.API}/")
        chamadas.append((caminho, kw["params"]))
        return resposta(caminho, kw["params"])

    c.json = json_falso
    return chamadas


def item_de_proposicao(**extra):
    return {"siglaTipoProjeto": "PL", "tipoProjeto": "PROJETO DE LEI", "numero": "1", "ano": "2026", "dataPublicacao": "2026-01-05",
            "ementa": "e", "autor": "Deputado Fulano de Tal   PT\n", **extra}


def test_montar_deputados_com_nome_civil_e_email_da_lista_telefonica():
    a = amostra("estadual_mg_deputados")
    d = legislativo.montar_deputados(a["em_exercicio"]["list"], a["lista_telefonica"]["list"])[0]
    assert d["id"] == "12193" and d["nome"] == "Adalclever Lopes" and d["nomeCivil"] == "ADALCLEVER RIBEIRO LOPES"
    assert d["email"] == "dep.adalclever.lopes@almg.gov.br" and d["partido"] == "PV" and d["titular"] is True and d["fonte"] == FICHA


def test_montar_deputados_sem_registro_na_lista_telefonica():
    d = legislativo.montar_deputados([{"id": 1, "nome": "Fulano", "partido": "PT"}], [])[0]
    assert d["nomeCivil"] is None and d["email"] is None


def test_itens_verba_uma_linha_por_nota():
    a = amostra("estadual_mg_verba")
    primeiro = gastos.itens_verba(a["mes"]["list"], "12193", 8)[0]
    assert primeiro["idDeputado"] == "12193" and primeiro["mes"] == 8 and primeiro["categoria"] == "Combustível e lubrificante"
    assert primeiro["fornecedor"] == "Auto Posto Capixaba Ltda." and primeiro["cnpj"] == "02783114000180"
    assert primeiro["valor"] == 200.0 and primeiro["data"] == "2026-08-06" and primeiro["documento"] == "9706" and primeiro["fonte"] == comum.VERBA_PAGINA


def test_itens_verba_sem_notas_usa_o_valor_do_tipo():
    itens = gastos.itens_verba([{"descTipoDespesa": "Aluguel", "valor": 1500.5, "listaDetalheVerba": []}], "7", 3)
    assert itens == [{"idDeputado": "7", "mes": 3, "categoria": "Aluguel", "fornecedor": None, "cnpj": None, "valor": 1500.5,
                      "data": None, "documento": None, "fonte": comum.VERBA_PAGINA}]


def test_meses_fechados_ordena_e_ignora_data_invalida():
    resp = {"listaFechamentoVerba": [{"dataReferencia": "2025-03-01"}, {"dataReferencia": "2025-02-01"}, {"dataReferencia": None}]}
    assert gastos.meses_fechados(resp) == [(2025, 2), (2025, 3)]
    assert gastos.meses_fechados({}) == []


def test_autores_deputados():
    autor = "Deputada Beatriz Cerqueira                 PT\nDeputada Bella Gonçalves                   PT\n"
    assert legislativo.autores_deputados(autor) == ["Beatriz Cerqueira", "Bella Gonçalves"]
    assert legislativo.autores_deputados("Governador do Estado\n") == []
    assert legislativo.autores_deputados("Deputado Rodrigo Lopes                     UNIÃO") == ["Rodrigo Lopes"]
    assert legislativo.autores_deputados("") == [] and legislativo.autores_deputados(None) == []


def test_materias_liga_autor_e_corta_ementa(tmp_path):
    deputados = [{"id": "1", "nome": "Beatriz Cerqueira", "nomeCivil": None}, {"id": "2", "nome": "Bella Gonçalves", "nomeCivil": None}]
    itens = [
        {"siglaTipoProjeto": "PL", "tipoProjeto": "PROJETO DE LEI", "numero": "5450", "ano": "2026", "dataPublicacao": "2026-04-09",
         "ementa": "palavra " * 100, "situacao": "Aguardando", "dominio": "Tramitação",
         "autor": "Deputada Beatriz Cerqueira                 PT\nDeputada Bella Gonçalves                   PT\n"},
        {"siglaTipoProjeto": "MSG", "numero": "1", "ano": "2026", "autor": "Governador do Estado\n"},
        {"siglaTipoProjeto": "PL", "numero": "2", "ano": "2026", "autor": "Deputado Desconhecido                      PT\n"},
    ]
    achadas = coletor(tmp_path).materias(itens, deputados)
    assert list(achadas) == ["PL-5450-2026"]
    m = achadas["PL-5450-2026"]
    assert m["idsDeputados"] == ["1", "2"] and m["numero"] == 5450 and m["dataApresentacao"] == "2026-04-09" and m["emTramitacao"] is True
    assert m["ementa"].endswith("...") and m["fonte"] == "https://www.almg.gov.br/atividade-parlamentar/projetos-de-lei/texto/?tipo=PL&num=5450&ano=2026"


def test_materias_sem_dominio_fica_sem_tramitacao_e_usa_assunto(tmp_path):
    itens = [
        {"siglaTipoProjeto": "RQN", "numero": "1", "ano": "2026", "assunto": "  Assunto   do requerimento ", "autor": "Deputado Fulano de Tal   PT\n"},
        {"siglaTipoProjeto": "PL", "numero": "2", "ano": "2026", "ementa": "e", "dominio": "Arquivada", "autor": "Deputado Fulano de Tal   PT\n"},
    ]
    achadas = coletor(tmp_path).materias(itens, DEPUTADOS)
    assert achadas["RQN-1-2026"]["emTramitacao"] is None and achadas["RQN-1-2026"]["ementa"] == "Assunto do requerimento"
    assert achadas["PL-2-2026"]["emTramitacao"] is False


def test_proposicoes_do_contrato(tmp_path):
    r = amostra("estadual_mg_proposicoes")["resultado"]
    assert r["erro"] is False and r["noOcorrencias"] > 0
    for i in r["listaItem"]:
        for campo in ("siglaTipoProjeto", "numero", "ano", "autor", "ementa", "dataPublicacao"):
            assert i.get(campo)
    deputados = [{"id": "x", "nome": n, "nomeCivil": None} for n in {a for i in r["listaItem"] for a in legislativo.autores_deputados(i["autor"])}]
    assert coletor(tmp_path).materias(r["listaItem"], deputados)


def test_movimentos_do_historico():
    itens = amostra("estadual_mg_proposicoes")["resultado"]["listaItem"]
    movs = legislativo.movimentos(itens[0])
    assert [m["data"] for m in movs] == ["2026-10-14", "2026-10-16"]
    assert movs[0]["orgao"] == "Plenário" and movs[0]["texto"].startswith("Proposição recebida em Plenário.")
    assert legislativo.movimentos({}) == [] and legislativo.movimentos({"listaHistoricoTramitacoes": [{"passo": 1}]}) == []


def test_janelas_do_ano_cobre_cada_mes_ate_hoje():
    assert legislativo.janelas_do_ano(2024, date(2024, 3, 10)) == [("20240101", "20240131"), ("20240201", "20240229"), ("20240301", "20240331")]
    assert legislativo.janelas_do_ano(2025, date(2026, 1, 1))[-1] == ("20251201", "20251231")
    assert legislativo.janelas_do_ano(2027, date(2026, 5, 1)) == []


def test_proposicoes_da_janela_pagina_ate_acabar(tmp_path):
    paginas = {1: [{"numero": str(n)} for n in range(100)], 2: [{"numero": "100"}]}
    c = coletor(tmp_path)
    chamadas = usar_api(c, lambda caminho, p: {"resultado": {"erro": False, "noOcorrencias": 101, "listaItem": paginas[p["p"]]}})
    assert len(c.proposicoes_da_janela("20260101", "20260131")) == 101
    assert chamadas[0][1]["ini"] == "20260101" and chamadas[0][1]["fim"] == "20260131" and chamadas[0][1]["formato"] == "json"


def test_proposicoes_da_janela_e_alteradas_com_erro_da_api_levantam(tmp_path):
    c = coletor(tmp_path)
    usar_api(c, lambda caminho, p: {"resultado": {"erro": True}})
    with pytest.raises(RuntimeError, match="página 1"):
        c.proposicoes_da_janela("20260101", "20260131")
    with pytest.raises(RuntimeError, match="alteradas"):
        c.proposicoes_alteradas(date(2026, 10, 20))


def test_proposicoes_alteradas_para_na_data_da_coleta_anterior(tmp_path):
    def item(n, ultima):
        return {"numero": str(n), "dataUltimaAcao": ultima}

    paginas = {1: [item(n, "2026-10-21") for n in range(100)], 2: [item(100, "2026-10-20"), item(101, "2026-10-19"), item(102, "2026-10-01")]}
    c = coletor(tmp_path)
    chamadas = usar_api(c, lambda caminho, p: {"resultado": {"erro": False, "noOcorrencias": 9999, "listaItem": paginas[p["p"]]}})
    itens = c.proposicoes_alteradas(date(2026, 10, 20))
    assert [i["numero"] for i in itens][-2:] == ["100", "101"] and len(itens) == 102   # 19/10 ainda entra (folga de 1 dia); 01/10 não
    params = chamadas[0][1]
    assert len(chamadas) == 2 and params["ord"] == 3 and params["ini"] == "20230101" and params["fim"] == "20261022"


def test_proposicoes_do_ano_junta_janelas_e_ano_futuro_nao_consulta(tmp_path):
    c = coletor(tmp_path, date(2026, 2, 10))
    janelas = []

    def janela(ini, fim):
        janelas.append((ini, fim))
        return [{"numero": ini}]

    c.proposicoes_da_janela = janela
    assert c.proposicoes_do_ano(2026) == [{"numero": "20260101"}, {"numero": "20260201"}]
    assert janelas == [("20260101", "20260131"), ("20260201", "20260228")]
    janelas.clear()
    assert c.proposicoes_do_ano(2027) == [] and janelas == []


def test_juntar_alteradas_troca_a_versao_antiga_de_ano():
    por_ano = {2025: {"PL-1-2025": {"situacao": "velha"}}, 2026: {}}
    nova = {"PL-1-2025": {"situacao": "nova", "dataApresentacao": "2026-01-05", "ano": 2025}, "PL-2-2022": {"dataApresentacao": "2022-01-01", "ano": 2022}}
    legislativo.juntar_alteradas(por_ano, nova)
    assert por_ano[2025] == {} and por_ano[2026]["PL-1-2025"]["situacao"] == "nova" and "PL-2-2022" not in por_ano[2025]


def test_rodar_grava_deputados_proposicoes_e_verbas_da_amostra(tmp_path):
    a, v = amostra("estadual_mg_deputados"), amostra("estadual_mg_verba")
    p = amostra("estadual_mg_proposicoes")["resultado"]
    c = coletor(tmp_path)

    def resposta(caminho, params):
        if caminho == "deputados/em_exercicio":
            return a["em_exercicio"]
        if caminho == "deputados/lista_telefonica":
            return a["lista_telefonica"]
        if caminho.endswith("/datas"):
            return {"listaFechamentoVerba": [{"dataReferencia": f"{HOJE.year}-01-01"}]}
        if caminho.startswith("prestacao_contas"):
            return v["mes"]
        return {"resultado": {"erro": False, "noOcorrencias": len(p["listaItem"]), "listaItem": p["listaItem"]}}

    usar_api(c, resposta)
    assert c.rodar() == 0 and c.estado["etapas_falhas"] == []
    assert lidos(c, "parlamentar")[0]["nome"] == "Adalclever Lopes"
    verbas = lidos(c, "despesa", HOJE.year)
    assert verbas and all(d["url"] == comum.VERBA_PAGINA and d["tipo"] == "verba" for d in verbas)
    assert {r["arquivo"] for r in lidos(c, "coleta_arquivo", HOJE.year)} == {"materias", "verbas"}
    assert c.estado["completaEm"] == HOJE.isoformat()


def test_deputados_troca_a_lista_e_lista_vazia_avisa_e_pula_as_outras_etapas(tmp_path):
    c = coletor(tmp_path)
    guardar_deputados(c)
    usar_api(c, lambda caminho, p: {"list": []})
    c.proposicoes_do_ano = lambda ano: pytest.fail("proposições sem deputados")
    assert c.rodar() == 0
    assert any("MG: lista de deputados vazia" in a for a in c.avisos)
    assert [d["id_fonte"] for d in lidos(c, "parlamentar")] == ["9"]
    assert not lidos(c, "coleta_arquivo")


def test_proposicoes_sem_arquivo_le_o_ano_pula_encerrado_e_avisa_erro(tmp_path):
    c = coletor(tmp_path, date(2026, 2, 10))
    guardar_deputados(c)
    guardar_materias(c, [2023], coletado="antigo", completa=None)
    anos = []

    def do_ano(ano):
        anos.append(ano)
        if ano == 2025:
            raise RuntimeError("API fora")
        return [item_de_proposicao()]

    c.proposicoes_do_ano = do_ano
    c.proposicoes()
    assert anos == [2024, 2025, 2026]
    assert any("MG: proposições 2025: RuntimeError: API fora" in a for a in c.avisos)
    assert comum.metadados(Armazem(c.base), "materias", 2023)["coletadoEm"] == "antigo"
    assert not comum.metadados(Armazem(c.base), "materias", 2025)
    for ano in (2024, 2026):
        meta = comum.metadados(Armazem(c.base), "materias", ano)
        assert meta == {"coletadoEm": "2026-02-10", "completaEm": "2026-02-10"}
        assert [r["id_fonte"] for r in lidos(c, "proposicao", 2026)] == ["PL-1-2026"]
    assert "completaEm" not in c.estado


def test_proposicoes_incremental_so_le_as_alteradas_e_completa_velha_le_tudo(tmp_path):
    p = amostra("estadual_mg_proposicoes")["resultado"]
    c = coletor(tmp_path)
    autores = sorted({a for i in p["listaItem"] for a in legislativo.autores_deputados(i["autor"])})
    guardar_deputados(c, [{"id": str(n), "nome": nome, "nomeCivil": None} for n, nome in enumerate(autores, 1)])
    guardar_materias(c, range(2023, 2027))

    def resposta(caminho, params):
        itens = [{**i, "dataUltimaAcao": "2026-10-21"} for i in p["listaItem"]]
        return {"resultado": {"erro": False, "noOcorrencias": len(itens), "listaItem": itens}}

    chamadas = usar_api(c, resposta)
    c.proposicoes()
    assert len(chamadas) == 1 and chamadas[0][1]["ord"] == 3
    assert comum.metadados(Armazem(c.base), "materias", 2026) == {"coletadoEm": "2026-10-22", "completaEm": "2026-10-15"}
    assert comum.metadados(Armazem(c.base), "materias", 2025)["coletadoEm"] == "2026-10-20"
    assert lidos(c, "proposicao", 2026)

    chamadas.clear()
    guardar_materias(c, [2026], coletado="2026-10-22", completa="2026-10-01")
    c.proposicoes()
    assert chamadas and all("ord" not in params for _, params in chamadas)
    assert comum.metadados(Armazem(c.base), "materias", 2026)["completaEm"] == "2026-10-22"
    assert c.estado["completaEm"] == "2026-10-22"


def test_proposicoes_incremental_com_erro_da_api_avisa_e_nao_grava(tmp_path):
    c = coletor(tmp_path)
    guardar_deputados(c)
    guardar_materias(c, range(2023, 2027))

    def quebra(desde):
        raise RuntimeError("API fora")

    c.proposicoes_alteradas = quebra
    c.proposicoes_do_ano = lambda ano: pytest.fail("leitura completa depois de erro nas alteradas")
    c.proposicoes()
    assert any("MG: proposições alteradas: RuntimeError: API fora" in a for a in c.avisos)
    assert all(comum.metadados(Armazem(c.base), "materias", ano)["coletadoEm"] == "2026-10-20" for ano in range(2023, 2027))


def test_proposicoes_incremental_so_regrava_ano_atual_e_anos_alterados(tmp_path):
    c = coletor(tmp_path)
    guardar_deputados(c)
    guardar_materias(c, range(2023, 2027))
    c.proposicoes_alteradas = lambda desde: [item_de_proposicao()]
    c.proposicoes()
    assert comum.metadados(Armazem(c.base), "materias", 2025)["coletadoEm"] == "2026-10-20"
    assert [r["id_fonte"] for r in lidos(c, "proposicao", 2026)] == ["PL-1-2026"]

    c.substituir("proposicao", 2025, comum.registros_do_ano({"PL-1-2026": {"situacao": "velha", "ano": 2026}}, {}, 2025)[0])
    c.proposicoes()
    assert lidos(c, "proposicao", 2025) == []
    assert comum.metadados(Armazem(c.base), "materias", 2025)["coletadoEm"] == "2026-10-22"


def test_proposicoes_prazo_esgotado_nao_vira_aviso_de_erro_da_api(tmp_path):
    c = coletor(tmp_path)
    guardar_deputados(c)
    guardar_materias(c, range(2023, 2027))

    def prazo(desde):
        raise PrazoEsgotado("prazo de coleta esgotado")

    c.proposicoes_alteradas = prazo
    with pytest.raises(PrazoEsgotado):
        c.proposicoes()
    assert not c.avisos


def test_verba_pula_mes_guardado_rele_recentes_e_avisa_falhas(tmp_path):
    c = coletor(tmp_path, date(2026, 3, 10))
    guardar_deputados(c, [{"id": "1", "nome": "Ana"}, {"id": "2", "nome": "Bia"}])
    nota = {"data": None}
    c.substituir("despesa", 2025, comum.despesas([{"idDeputado": "2", "mes": 5, "categoria": "x", **nota}], 2025))
    c.substituir("despesa", 2026, comum.despesas([{"idDeputado": "2", "mes": 1, "categoria": "x", **nota}, {"idDeputado": "2", "mes": 2, "categoria": "x", **nota}], 2026))
    lidas = []

    def resposta(caminho, params):
        if caminho.endswith("/1/datas"):
            raise RuntimeError("fora do ar")
        if caminho.endswith("/2/datas"):
            datas = ["2024-12-01", "2025-05-01", "2025-06-01", "2026-01-01", "2026-02-01"]
            return {"listaFechamentoVerba": [{"dataReferencia": d} for d in datas]}
        lidas.append(caminho)
        if caminho.endswith("/2025/6"):
            raise RuntimeError("mês quebrado")
        return {"list": [{"descTipoDespesa": "Aluguel", "valor": 10.0, "listaDetalheVerba": []}]}

    usar_api(c, resposta)
    c.verba()
    base = "prestacao_contas/verbas_indenizatorias/deputados/2"
    assert lidas == [f"{base}/2025/6", f"{base}/2026/2"]
    assert any("MG: verba de Ana: RuntimeError: fora do ar" in a for a in c.avisos) and any("MG: verba de Bia 6/2025" in a for a in c.avisos)
    assert [d["mes"] for d in lidos(c, "despesa", 2025)] == [5]
    itens_2026 = sorted(lidos(c, "despesa", 2026), key=lambda d: d["mes"])
    assert [d["mes"] for d in itens_2026] == [1, 2] and itens_2026[1]["valor"] == 10.0 and itens_2026[1]["categoria"] == "Aluguel"
    assert comum.metadados(Armazem(c.base), "verbas", 2026)["coletadoEm"] == "2026-03-10"


def test_verba_prazo_esgotado_grava_o_que_foi_lido_e_mantem_o_resto(tmp_path):
    c = coletor(tmp_path, date(2026, 3, 10))
    guardar_deputados(c, [{"id": "1", "nome": "Ana"}, {"id": "2", "nome": "Bia"}])
    c.substituir("despesa", 2026, comum.despesas([{"idDeputado": "2", "mes": 2, "categoria": "velha", "data": None}], 2026))

    def resposta(caminho, params):
        if caminho.endswith("/1/datas"):
            return {"listaFechamentoVerba": [{"dataReferencia": "2026-01-01"}]}
        if caminho.endswith("/2/datas"):
            raise PrazoEsgotado("prazo de coleta esgotado")
        return {"list": [{"descTipoDespesa": "Aluguel", "valor": 5.0, "listaDetalheVerba": []}]}

    usar_api(c, resposta)
    with pytest.raises(PrazoEsgotado):
        c.verba()
    assert {(d["parlamentar"], d["mes"], d["categoria"]) for d in lidos(c, "despesa", 2026)} == {("1", 1, "Aluguel"), ("2", 2, "velha")}


def test_despesas_com_linhas_iguais_ganham_ids_distintos_e_ida_e_volta_dos_itens(tmp_path):
    item = {"idDeputado": "1", "mes": 3, "categoria": "Aluguel", "fornecedor": "Ltda", "cnpj": "02783114000180", "valor": 10.0, "data": "2026-03-02",
            "documento": "7", "fonte": comum.VERBA_PAGINA}
    registros = comum.despesas([item, dict(item)], 2026)
    assert len({r.id_fonte for r in registros}) == 2
    assert [comum.item_antigo(r.model_dump(exclude_none=True)) for r in registros] == [item, item]


def test_contratos_do_pacote_tem_amostra():
    assert [d["nome"] for d in Coletor.CONTRATOS] == ["estadual_mg_deputados", "estadual_mg_verba", "estadual_mg_proposicoes"]
    assert all((FIX / f"{d['nome']}.json").exists() for d in Coletor.CONTRATOS)
