import json

from gerar import estaduais as ge


def escrever(pasta, nome, obj):
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / nome).write_text(json.dumps(obj), encoding="utf-8")


def base(pasta, host="sapl.exemplo.leg.br", fonte_dep=None):
    dep = {"id": 1, "nome": "Ana", "nomeCivil": "Ana Silva", "foto": None, "email": None, "titular": True}
    if fonte_dep:
        dep["fonte"] = fonte_dep
    escrever(pasta, "deputados.json", {"host": host, "deputados": [dep]})
    escrever(pasta, "votacoes.json", {"votacoes": {}})
    escrever(pasta, "materias_2024.json", {"materias": {"9": {
        "idsDeputados": [1], "tipo": "PL", "tipoDescricao": "Projeto", "numero": 1, "ano": 2024,
        "dataApresentacao": "2024-02-01", "ementa": "x", "situacao": "Em tramitação"}}})


def preparar(tmp_path, monkeypatch):
    monkeypatch.setattr(ge, "BRUTO", tmp_path / "bruto")
    monkeypatch.setattr(ge, "SAIDA", tmp_path / "saida")
    return tmp_path / "bruto"


def test_uf_sapl_sem_arquivos_novos(tmp_path, monkeypatch):
    bruto = preparar(tmp_path, monkeypatch)
    pasta = bruto / "AC"
    base(pasta)
    ge.gerar_assembleia("AC", pasta)
    saida = json.loads((tmp_path / "saida" / "estadual" / "AC" / "1.json").read_text(encoding="utf-8"))
    assert set(saida) == {"id", "host", "foto", "email", "titular", "votos", "proposicoes"}
    assert saida["host"] == "sapl.exemplo.leg.br"
    assert "fonte" not in saida["proposicoes"][0]


def test_uf_com_todos_os_arquivos_novos(tmp_path, monkeypatch):
    bruto = preparar(tmp_path, monkeypatch)
    pasta = bruto / "GO"
    base(pasta, host=None, fonte_dep="https://dep/1")
    escrever(pasta, "verbas_2024.json", {"fonte": "https://verba", "itens": (
        [{"idDeputado": 1, "mes": 1, "categoria": "Combustível", "fornecedor": f"F{i}", "cnpj": f"{i}", "valor": 10 + i, "fonte": "u"} for i in range(12)]
        + [{"idDeputado": 1, "mes": 2, "categoria": "Aluguel", "fornecedor": "F0", "cnpj": "0", "valor": 5, "fonte": "u"}])})
    escrever(pasta, "verbas_2020.json", {"fonte": "https://verba", "itens": [{"idDeputado": 1, "mes": 1, "categoria": "Velho", "valor": 999}]})
    escrever(pasta, "remuneracao_2024.json", {"fonte": "https://rem", "itens": [
        {"idDeputado": 1, "mes": 1, "bruto": 100, "liquido": 80, "componentes": [], "fonte": "a"},
        {"idDeputado": 1, "mes": 3, "bruto": 120, "liquido": 90, "componentes": [], "fonte": "b"}]})
    escrever(pasta, "presenca.json", {"fonte": "https://pres", "itens": [
        {"idDeputado": 1, "periodo": "2024", "presente": 10, "ausente": 2, "licenca": 0, "totalSessoes": 12}]})
    escrever(pasta, "diarias_2024.json", {"fonte": "https://dia", "itens": [
        {"idDeputado": 1, "data": "2024-05-01", "valor": 100}, {"idDeputado": 1, "data": "2024-06-01", "valor": 50}]})
    escrever(pasta, "emendas_2024.json", {"fonte": "https://em", "itens": [
        {"idDeputado": 1, "ano": 2024, "empenhado": 1000, "pago": 400}, {"idDeputado": 1, "ano": 2024, "empenhado": 500, "pago": 100}]})
    ge.gerar_assembleia("GO", pasta)
    s = json.loads((tmp_path / "saida" / "estadual" / "GO" / "1.json").read_text(encoding="utf-8"))
    assert s["host"] is None and s["fonte"] == "https://dep/1"
    verba = s["verba"]
    assert verba["fonte"] == "https://verba"
    assert [a["ano"] for a in verba["anos"]] == [2024]
    a = verba["anos"][0]
    assert len(a["fornecedores"]) == 10 and a["fornecedores"][0]["fornecedor"] == "F11"
    assert a["categorias"][0]["id"] == "combustivel" and a["categorias"][0]["categoria"] == "Combustíveis e lubrificantes"
    assert a["categorias"][0]["originais"][0][0] == "Combustível" and a["categorias"][1]["id"] == "imovel"
    assert [m["mes"] for m in a["meses"]] == [1, 2]
    assert s["remuneracao"]["mes"] == 3 and s["remuneracao"]["bruto"] == 120
    assert s["presenca"]["periodos"][0]["presente"] == 10
    assert s["diarias"]["anos"] == [{"ano": 2024, "total": 150.0, "quantidade": 2}]
    assert s["emendas"]["anos"] == [{"ano": 2024, "empenhado": 1500.0, "pago": 500.0, "quantidade": 2}]


def test_emendas_trazem_pagamentos_ligados_pelo_numero(tmp_path, monkeypatch):
    bruto = preparar(tmp_path, monkeypatch)
    pasta = bruto / "BA"
    base(pasta, host=None)
    escrever(pasta, "emendas_2025.json", {"fonte": "https://em", "itens": [
        {"idDeputado": 1, "ano": 2025, "numero": "N1", "empenhado": 1000, "pago": 400}]})
    escrever(pasta, "pagamentos_2026.json", {"fonte": "https://em", "itens": [
        {"numero": "N1", "data": "2026-01-20", "credor": "A", "objeto": "o1", "valor": 10.5, "empenho": "E1", "efetivado": False},
        {"numero": "N1", "data": "2026-02-23", "credor": "B", "objeto": "o2", "valor": 20, "empenho": "E1", "efetivado": True},
        {"numero": "N9", "data": "2026-03-01", "credor": "C", "objeto": "o3", "valor": 1, "empenho": "E2", "efetivado": True}]})
    ge.gerar_assembleia("BA", pasta)
    s = json.loads((tmp_path / "saida" / "estadual" / "BA" / "1.json").read_text(encoding="utf-8"))
    assert [p["credor"] for p in s["emendas"]["pagamentos"]] == ["B", "A"]
    assert s["emendas"]["pagamentos"][0] == {"data": "2026-02-23", "credor": "B", "objeto": "o2", "valor": 20, "empenho": "E1", "efetivado": True}


def test_verba_de_ce_e_ms_traz_lancamentos_so_do_ano_atual(tmp_path, monkeypatch):
    bruto = preparar(tmp_path, monkeypatch)
    item = {"idDeputado": 1, "mes": 2, "categoria": "Combustível", "fornecedor": "F", "cnpj": "1", "valor": 10, "documento": "NF-1",
            "emissao": "2026-02-03", "fonte": "https://comprovante"}
    for uf in ("MS", "GO"):
        pasta = bruto / uf
        base(pasta, host=None)
        escrever(pasta, "verbas_2026.json", {"fonte": "https://verba", "itens": [item, {**item, "mes": 3, "documento": None, "emissao": None, "empenho": "2026NE1", "descricao": "d"}]})
        escrever(pasta, "verbas_2025.json", {"fonte": "https://verba", "itens": [item]})
        ge.gerar_assembleia(uf, pasta)
    ms = json.loads((tmp_path / "saida" / "estadual" / "MS" / "1.json").read_text(encoding="utf-8"))["verba"]["anos"]
    assert "lancamentos" not in ms[0] and len(ms[1]["lancamentos"]) == 2
    assert ms[1]["lancamentos"][0]["documento"] == "NF-1" and ms[1]["lancamentos"][0]["emissao"] == "2026-02-03"
    assert ms[1]["lancamentos"][1] == {"mes": 3, "categoria": "Combustível", "fornecedor": "F", "cnpj": "1", "valor": 10, "empenho": "2026NE1", "descricao": "d", "fonte": "https://comprovante"}
    go = json.loads((tmp_path / "saida" / "estadual" / "GO" / "1.json").read_text(encoding="utf-8"))["verba"]["anos"]
    assert all("lancamentos" not in a for a in go)


def test_total_de_autores_conta_quem_nao_e_deputado(tmp_path, monkeypatch):
    bruto = preparar(tmp_path, monkeypatch)
    pasta = bruto / "AC"
    escrever(pasta, "deputados.json", {"host": "h", "deputados": [
        {"id": 1, "nome": "Ana", "titular": True}, {"id": 2, "nome": "Bia", "titular": True}]})
    escrever(pasta, "votacoes.json", {"votacoes": {}})
    escrever(pasta, "materias_2024.json", {"materias": {"9": {
        "idsDeputados": [1, 2], "idsAutores": [5, 6, 7], "tipo": "PL", "tipoDescricao": "Projeto", "numero": 1, "ano": 2024,
        "dataApresentacao": "2024-02-01", "ementa": "x", "situacao": "Em tramitação"}}})
    ge.gerar_assembleia("AC", pasta)
    p = json.loads((tmp_path / "saida" / "estadual" / "AC" / "1.json").read_text(encoding="utf-8"))["proposicoes"][0]
    assert p["coautores"] == ["Bia"] and p["totalAutores"] == 3


def test_normas_na_ficha_do_deputado(tmp_path, monkeypatch):
    bruto = preparar(tmp_path, monkeypatch)
    pasta = bruto / "AC"
    base(pasta)
    escrever(pasta, "normas_2026.json", {"normas": {
        "10": {"tipo": "Lei Ordinária", "numero": 5, "ano": 2026, "data": "2026-03-01", "ementa": "A", "situacao": "Publicada", "idsDeputados": [1], "fonte": "https://n/10"},
        "11": {"tipo": "Resolução", "numero": 2, "ano": 2026, "data": "2026-05-01", "ementa": "B", "situacao": None, "idsDeputados": [1], "fonte": "https://n/11"}}})
    ge.gerar_assembleia("AC", pasta)
    saida = json.loads((tmp_path / "saida" / "estadual" / "AC" / "1.json").read_text(encoding="utf-8"))
    assert [n["id"] for n in saida["normas"]] == ["11", "10"]
    assert saida["normas"][0]["fonte"] == "https://n/11"


def test_votacao_recebe_pauta_e_ata_do_dia(tmp_path, monkeypatch):
    bruto = preparar(tmp_path, monkeypatch)
    pasta = bruto / "AC"
    base(pasta)
    escrever(pasta, "votacoes.json", {"votacoes": {"v1": {
        "idMateria": 1, "data": "2026-10-21", "votos": [], "sim": 1, "nao": 0, "abstencoes": 0, "aprovada": True}}})
    escrever(pasta, "pautas_2026.json", {"itens": {
        "a": {"tipo": "atas", "data": "2026-10-21", "arquivos": [{"nome": "Ata 88", "url": "https://x/ata.pdf"}]},
        "b": {"tipo": "ccj", "data": "2026-10-21", "arquivos": [{"nome": "CCJ", "url": "https://x/ccj.pdf"}]},
        "c": {"tipo": "ordem-do-dia", "data": "2026-10-22", "arquivos": [{"nome": "Outra", "url": "https://x/o.pdf"}]}}})
    ge.gerar_assembleia("AC", pasta)
    v = json.loads((tmp_path / "saida" / "votacoes_estadual_AC.json").read_text(encoding="utf-8"))[0]
    assert v["documentos"] == [["Ata da sessão: Ata 88", "https://x/ata.pdf"]]


def test_gabinete_na_ficha_do_deputado(tmp_path, monkeypatch):
    bruto = preparar(tmp_path, monkeypatch)
    pasta = bruto / "AC"
    base(pasta)
    escrever(pasta, "gabinete.json", {"coletadoEm": "2026-10-31", "fonte": "https://g/pessoal", "itens": [
        {"idDeputado": 1, "matricula": "2", "nome": "B", "simbolo": "G-7"},
        {"idDeputado": 1, "matricula": "1", "nome": "A", "simbolo": "G-7"},
        {"idDeputado": 1, "matricula": "3", "nome": "C", "simbolo": "G-3"}]})
    ge.gerar_assembleia("AC", pasta)
    g = json.loads((tmp_path / "saida" / "estadual" / "AC" / "1.json").read_text(encoding="utf-8"))["gabinete"]
    assert g["total"] == 3 and g["coletadoEm"] == "2026-10-31" and g["fonte"] == "https://g/pessoal"
    assert g["simbolos"] == [{"simbolo": "G-3", "quantidade": 1}, {"simbolo": "G-7", "quantidade": 2}]
    assert [s["nome"] for s in g["servidores"]] == ["C", "A", "B"] and "matricula" not in g["servidores"][0]


def test_orgao_agrupa_fornecedor_e_separa_valor_registrado(tmp_path, monkeypatch):
    bruto = preparar(tmp_path, monkeypatch)
    pasta = bruto / "PR"
    base(pasta)
    escrever(tmp_path / "saida" / "nucleo", "fornecedores.json", [{"id": "for_23324543"}])

    def item(tipo, nome, cnpj, valor, inicio):
        return {"tipo": tipo, "fornecedor": nome, "nomeChave": nome, "cnpj": cnpj, "valor": valor, "inicio": inicio, "arquivos": []}

    escrever(pasta, "orgao_2026.json", {"itens": {
        "ctr_a": item("contrato", "CS", "23324543000160", 100.0, "2026-01-01"),
        "ctr_b": item("ata_adesao", "CS", "23324543000160", 50.0, "2026-02-01"),
        "ctr_c": item("ata_registro", "CS", "23324543000160", 900.0, "2026-03-01"),
        "ctr_d": item("contrato", "SEM CNPJ", None, 10.0, "2026-04-01")}})
    escrever(pasta, "regras_ressarcimento.json", {"url": "https://r.pdf", "ano": 2025, "fonte": "https://f"})
    escrever(bruto / "PA", "deputados.json", {"deputados": []})
    escrever(bruto / "PA", "leis_2026.json", {"fonte": "https://leis", "normas": {"7": {"tipo": "Lei", "numero": "1", "ano": 2026}}})
    escrever(bruto / "MG", "deputados.json", {"deputados": []})
    ge.gerar()
    o = json.loads((tmp_path / "saida" / "orgao" / "PR.json").read_text(encoding="utf-8"))
    cs, sem = o["fornecedores"]
    assert cs["contratos"] == 2 and cs["valorContratado"] == 150.0 and cs["atas"] == 1 and cs["valorRegistrado"] == 900.0 and cs["idFornecedor"] == "for_23324543"
    assert sem["nome"] == "SEM CNPJ" and "idFornecedor" not in sem
    assert [i["id"] for i in o["itens"]] == ["ctr_d", "ctr_c", "ctr_b", "ctr_a"]
    assert o["regrasRessarcimento"] == {"ano": 2025, "fonte": "https://f", "documentos": [{"ano": 2025, "titulo": "Texto da regra do ressarcimento", "url": "https://r.pdf"}]}
    indice = json.loads((tmp_path / "saida" / "assembleias.json").read_text(encoding="utf-8"))
    assert indice == [{"uf": "PA", "normas": 1}, {"uf": "PR", "contratos": 2, "atas": 2, "fornecedores": 2, "regras": 1}]


def test_regras_com_documentos_ficam_como_estao():
    r = {"ano": 2024, "fonte": "https://f", "documentos": [{"titulo": "Res. 1", "url": "https://r"}]}
    assert ge.regras_em_documentos(r) is r and ge.regras_em_documentos(None) is None
    assert ge.regras_em_documentos({"ano": 2025})["documentos"] == []


def test_etapa_padrao_da_situacao_por_uf():
    assert ge.etapa_estadual("MG", "Aguardando parecer em comissão") == "comissao"
    assert ge.etapa_estadual("MG", "Pronto para ordem do dia em Plenário") == "plenario"
    assert ge.etapa_estadual("MG", "Transformado em norma jurídica com veto parcial") == "norma"
    assert ge.etapa_estadual("GO", "Aprovado - Respondido") == "aprovada"
    assert ge.etapa_estadual("SC", "Arquive-se conforme determina o Regimento Interno") == "arquivada"
    assert ge.etapa_estadual("MG", "Anexado") is None
    assert ge.etapa_estadual("AC", "Em tramitação") is None
    assert ge.etapa_estadual("MG", None) is None


def test_tabela_de_situacoes_so_usa_etapas_conhecidas():
    for uf, tabela in ge.SITUACOES.items():
        if uf not in ("_comentario", "etapas", "regras"):
            assert set(tabela.values()) <= set(ge.SITUACOES["etapas"]), uf
    for uf, regras in ge.SITUACOES["regras"].items():
        if uf != "_comentario":
            assert {etapa for _, etapa in regras} <= set(ge.SITUACOES["etapas"]), uf


def test_etapa_de_situacao_em_texto_livre_ba_e_ce():
    assert ge.etapa_estadual("BA", "16/07/2024 - Distribuido para relatoria ao Deputado(a) DEPUTADA IVANA BASTOS") == "comissao"
    assert ge.etapa_estadual("BA", "10/05/2024 - Publicada a Lei nº 14.500, de 9/5/2024, no Diário Oficial Eletrônico do Legislativo") == "norma"
    assert ge.etapa_estadual("BA", "20/03/2024 - Retirado de tramitação, a pedido do autor.") == "arquivada"
    assert ge.etapa_estadual("BA", "12/02/2025 - Incluída na Pauta - Data Inicial: 13/02/2025 08:00:00") is None
    assert ge.etapa_estadual("CE", "Em 16.06.26 - Plenário, favorável/aprovado") == "aprovada"
    assert ge.etapa_estadual("CE", "Lei 18.500") == "norma"
    assert ge.etapa_estadual("CE", "Em 05.03.25 - 3ª Reunião Ordinária da Comissão de Constituição, Justiça e Redação, relator Dep. X") == "comissao"
    assert ge.etapa_estadual("CE", "Em 03.02.25 - Leitura no expediente.") == "apresentada"
    assert ge.etapa_estadual("CE", "") is None


def test_proposicao_recebe_etapa_so_quando_a_tabela_conhece(tmp_path, monkeypatch):
    bruto = preparar(tmp_path, monkeypatch)
    pasta = bruto / "MG"
    escrever(pasta, "deputados.json", {"host": "h", "deputados": [{"id": 1, "nome": "Ana", "titular": True}]})
    escrever(pasta, "votacoes.json", {"votacoes": {}})
    mat = {"idsDeputados": [1], "tipo": "PL", "tipoDescricao": "Projeto", "numero": 1, "ano": 2024, "dataApresentacao": "2024-02-01", "ementa": "x"}
    escrever(pasta, "materias_2024.json", {"materias": {
        "9": {**mat, "situacao": "Aguardando sanção"}, "8": {**mat, "numero": 2, "situacao": "Anexado"}}})
    ge.gerar_assembleia("MG", pasta)
    ps = {p["id"]: p for p in json.loads((tmp_path / "saida" / "estadual" / "MG" / "1.json").read_text(encoding="utf-8"))["proposicoes"]}
    assert ps["9"]["etapa"] == "aprovada" and "etapa" not in ps["8"]


def test_pautas_ganham_especie_e_ambito_e_entram_no_indice(tmp_path, monkeypatch):
    bruto = preparar(tmp_path, monkeypatch)
    pasta = bruto / "SP"
    base(pasta)
    comum = {"titulo": "t", "arquivos": [{"nome": "a", "url": "https://x/a.pdf"}]}
    escrever(pasta, "pautas_2026.json", {"fonte": "https://x", "itens": {
        "a": {**comum, "tipo": "atas", "origem": "comissao", "data": "2026-02-01"},
        "b": {**comum, "tipo": "ccj", "data": "2026-03-01", "id": None},
        "c": {"tipo": "pauta", "titulo": "p", "data": None, "prazoEmendas": "2026-12-01", "arquivos": [], "fonte": "https://x/p",
              "idsDeputados": ["1"], "processos": [{"tipo": "PL", "numero": "2", "ano": 2026, "ementa": "e", "idsDeputados": []}]}}})
    indice = {}
    ge.gerar_assembleia("SP", pasta, indice)
    assert indice["SP"] == {"uf": "SP", "pautas": 3}
    itens = json.loads((tmp_path / "saida" / "pautas" / "SP.json").read_text(encoding="utf-8"))["itens"]
    assert [(i["especie"], i["ambito"]) for i in itens] == [("pauta", "plenario"), ("pauta", "comissao"), ("ata", "comissao")]
    assert itens[0]["projetos"] == [{"tipo": "PL", "numero": "2", "ano": 2026, "ementa": "e"}]
    assert itens[1]["comissao"] == "Comissão de Constituição e Justiça" and "projetos" not in itens[1]


def test_pncp_completa_item_do_portal_sem_duplicar():
    def portal(titulo=None, numero=None, processo=None, id_fonte="a"):
        return {"tipo": "contrato", "idFonte": id_fonte, "numero": numero, "titulo": titulo, "processo": processo, "fornecedor": None,
                "nomeChave": None, "cnpj": None, "valor": None, "arquivos": [{"url": f"https://al.exemplo/{id_fonte}", "nome": "PDF"}]}

    def pncp(numero, fornecedor, controle, processo=None, tipo="Contrato (termo inicial)"):
        return {"tipo": "contrato", "idFonte": controle, "numero": numero, "fornecedor": fornecedor, "nomeChave": fornecedor.lower(),
                "cnpj": None, "valor": 10.0, "assinatura": "2025-01-02", "processo": processo, "tipoContrato": tipo,
                "arquivos": [{"url": f"https://pncp.exemplo/{controle}", "nome": "Contrato no PNCP"}]}

    itens = {"p1": portal("Contrato nº 028 2024 ALFA COMERCIO E SERVICOS LTDA"),
             "p2": portal("1 Aditivo ao Contrato n 029 2024 BETA", id_fonte="b"),
             "p3": portal("Contrato n 025 2024 JOSE ANTONIO", id_fonte="c"),
             "p4": portal("Cont029 2025 Jose Carlos Santos Curso ALESE", id_fonte="d")}
    ge.juntar_pncp("SE", itens, {"n1": pncp("28/2024", "ALFA LTDA", "1"), "n2": pncp("29/2024", "BETA LTDA", "2"),
                                 "n3": pncp("25/2024", "INSTITUTO DE PREVIDENCIA", "3"),
                                 "n4": pncp("29/2025", "JOSE CARLOS SANTOS", "4")})
    assert set(itens) == {"p1", "p2", "p3", "p4", "n2", "n3"} and itens["p4"]["pncp"] == "n4"
    assert itens["p1"]["valor"] == 10.0 and itens["p1"]["pncp"] == "n1" and len(itens["p1"]["arquivos"]) == 2
    assert itens["p2"]["valor"] is None and itens["p3"]["valor"] is None

    itens = {"p1": portal(numero="19/2024", processo="1/2024"), "p2": portal(numero="06/2025", processo="30/2024", id_fonte="b")}
    ge.juntar_pncp("RR", itens, {"n1": pncp("00019/2024", "POLIS", "1", processo="19/2024"),
                                 "n2": pncp("6/2025", "DINAMICA", "2", processo="99/2025"),
                                 "n3": pncp("00006/2025", "OUTRA", "3", processo="00030/2024"),
                                 "n4": pncp("6/2025", "OUTRA", "4", processo="6/2025"),
                                 "n5": pncp("19/2024", "UNALE", "5", processo="19/2024", tipo="Empenho")})
    assert set(itens) == {"p1", "p2", "n2", "n5"}
    assert itens["p1"]["pncp"] == "n1" and itens["p2"]["pncp"] == "n3"
    assert [a["url"][-1] for a in itens["p2"]["arquivos"]] == ["3", "4", "b"]


def test_proposicao_recebe_pauta_recente_por_tipo_numero_e_ano(tmp_path, monkeypatch):
    bruto = preparar(tmp_path, monkeypatch)
    pasta = bruto / "AC"
    base(pasta)
    materia = {"tipo": "PL", "numero": 5, "ano": 2026, "ementa": "e", "situacao": None, "idsDeputados": [1], "dataApresentacao": "2026-02-01"}
    escrever(pasta, "materias_2026.json", {"materias": {"a": materia, "b": {**materia, "numero": 6}}})
    pl = {"tipo": "PL", "numero": 5, "ano": 2026}
    escrever(pasta, "pautas_2026.json", {"coletadoEm": "2026-11-09", "itens": {
        "ordem-do-dia|1": {"tipo": "ordem-do-dia", "titulo": "Sessão 1", "arquivos": [], "data": "2026-11-04", "fonte": "https://x/1",
                           "processos": [{**pl, "fase": 2}, {**pl, "numero": 99, "fase": 1}]},
        "ccj|2": {"tipo": "ccj", "titulo": "Reunião 2", "arquivos": [], "data": "2026-11-08", "processos": [{**pl, "url": "https://x/2.pdf"}, {**pl, "url": "https://x/3.pdf"}]},
        "ordem-do-dia|0": {"tipo": "ordem-do-dia", "titulo": "Velha", "arquivos": [], "data": "2026-10-01", "fonte": "https://x/0", "processos": [{**pl, "numero": 6}]}}})
    ge.gerar_assembleia("AC", pasta)
    ps = {p["id"]: p for p in json.loads((tmp_path / "saida" / "estadual" / "AC" / "1.json").read_text(encoding="utf-8"))["proposicoes"]}
    assert ps["a"]["pautas"] == [
        {"data": "2026-11-08", "sessao": "Comissão de Constituição e Justiça · Reunião 2", "fonte": "https://x/2.pdf"},
        {"data": "2026-11-04", "sessao": "Sessão 1", "fase": "expediente", "fonte": "https://x/1"}]
    assert "pautas" not in ps["b"]
