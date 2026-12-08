import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from coleta import contratos
from coleta.adaptadores import eloweb
from coleta.base import PrazoEsgotado
from coleta.estaduais import mt
from coleta.estaduais.mt import comum, gastos

HOJE = date(2026, 11, 2)
FIX = Path(contratos.SCRIPTS).parent / "tests" / "fixtures" / "contratos"

DEPUTADOS = [{"id": "1", "nome": "Dilmar Dal Bosco", "nomeCivil": "Dilmar Dal Bosco"}, {"id": "2", "nome": "Julio Campos", "nomeCivil": "Julio Campos"}]

REGISTRO_CONTRATO = {"contrato": 5, "nome": "EMPRESA ALFA", "cnpjCpf": "11222333000181", "valorContratado": 10.0, "tipoAto": 1, "inicioVigencia": "2026-01-01",
                     "terminoVigencia": "2026-12-31", "objeto": "o", "displayContrato": "5/2026"}


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def erro_http(status):
    e = requests.HTTPError(str(status))
    e.response = SimpleNamespace(status_code=status)
    return e


class Api:
    def __init__(self, rotas):
        self.rotas, self.chamadas = rotas, []

    def __call__(self, url, params=None, headers=None, timeout=None, **kw):
        caminho = url.removeprefix(eloweb.API)
        self.chamadas.append((caminho, dict(params or {}), headers))
        rota = self.rotas[caminho]
        if isinstance(rota, Exception):
            raise rota
        return rota(params or {}) if callable(rota) else rota

    def de(self, caminho):
        return [p for c, p, _ in self.chamadas if c == caminho]

    @property
    def caminhos(self):
        return [c for c, _, _ in self.chamadas]


def pagina(*itens, ultima=True):
    return {"content": list(itens), "last": ultima}


def coletor(tmp_path, api=None, hoje=HOJE, deputados=DEPUTADOS, base=None):
    c = mt.Coletor(base=base or tmp_path / "base", hoje=hoje, registro={})
    if deputados:
        c.gravar([comum.parlamentar({"id": d["id"], "nome": d["nome"], "nomeCivil": d["nomeCivil"], "partido": None, "fonte": comum.SERVIDORES_PAGINA}, n)
                  for n, d in enumerate(deputados)])
    if api is not None:
        c.json = api
    return c


def registros(c, entidade, ano=None):
    return list(c.armazem.ler(c.CHAVE, entidade, ano))


def ler_coleta(c, arquivo, ano):
    return comum.coleta_lida(c, arquivo, ano)


# ---------------------------------------------------------------- remuneração

def test_itens_remuneracao_do_contrato():
    r = amostra("estadual_mt_remuneracao")
    itens = gastos.itens_remuneracao({"dadosFinanceiros": r["dadosFinanceiros"]}, "7", r["ano"])
    assert itens and all(i["idDeputado"] == "7" and 1 <= i["mes"] <= 12 for i in itens)
    assert itens[0]["liquido"] == round(itens[0]["bruto"] - itens[0]["componentes"]["descontos"], 2)
    assert gastos.conferir_remuneracao(r) == ([], [])


def test_itens_remuneracao_ignora_outro_ano():
    detalhe = {"dadosFinanceiros": [{"anoCompetencia": 2025, "mesCompetencia": 1, "vencimentos": 10.0, "descontos": 2.0}]}
    assert gastos.itens_remuneracao(detalhe, "1", 2026) == []
    assert gastos.itens_remuneracao({}, "1", 2026) == []


def test_remuneracao_grava_o_ano_e_o_404_vira_ano_vazio_lido(tmp_path):
    detalhe = {"dadosFinanceiros": [{"anoCompetencia": 2026, "mesCompetencia": 1, "vencimentos": 100.0, "descontos": 20.0, "salarioBase": 80.0,
                                     "outrosProventos": 20.0, "descricaoTipoFolha": "Folha Normal"}]}

    def servidor(params):
        raise erro_http(404)

    api = Api({"/servidores/1": lambda p: detalhe, "/servidores/2": servidor})
    c = coletor(tmp_path, api)
    gastos.remuneracao(c)
    (d,) = registros(c, "despesa", 2026)
    assert (d["tipo"], d["parlamentar"], d["mes"], d["valor"], d["ano"], d["url"]) == ("remuneracao", "1", 1, 100.0, 2026, comum.SERVIDORES_PAGINA)
    assert d["detalhes"]["liquido"] == 80.0 and d["detalhes"]["componentes"] == {"salarioBase": 80.0, "outrosProventos": 20.0, "descontos": 20.0}
    assert not registros(c, "despesa", 2023) and ler_coleta(c, "remuneracao", 2023)["coletado_em"] == "2026-11-02"
    assert {h["exercicio"] for _, _, h in api.chamadas} == {"2023", "2024", "2025", "2026"} and api.chamadas[0][2] == eloweb.cabecalhos(2023)


def test_remuneracao_nao_le_ano_encerrado_nem_sem_deputados(tmp_path):
    api = Api({"/servidores/1": {"dadosFinanceiros": []}, "/servidores/2": {"dadosFinanceiros": []}})
    c = coletor(tmp_path, api)
    c.gravar([comum.coleta_arquivo("remuneracao", 2023, "2026-01-01")])
    gastos.remuneracao(c)
    assert {int(h["exercicio"]) for _, _, h in api.chamadas} == {2024, 2025, 2026}
    sem = coletor(tmp_path, Api({}), deputados=None, base=tmp_path / "outra")
    gastos.remuneracao(sem)
    assert sem.avisos == ["MT: remuneração: sem deputados gravados (etapa deputados)"]


# ---------------------------------------------------------------- diárias

def test_itens_diarias_so_de_deputados(tmp_path):
    reg = amostra("estadual_mt_diarias")["content"]
    nome = reg[0]["nome"]
    c = coletor(tmp_path)
    itens = gastos.itens_diarias(c, reg, [{"id": "9", "nome": "X", "nomeCivil": nome.title()}])
    assert itens and all(i["idDeputado"] == "9" for i in itens)
    primeiro = itens[0]
    assert primeiro["fonte"] == comum.DIARIAS_PAGINA and primeiro["data"] and primeiro["valor"] is not None
    assert "\n" not in (primeiro["motivo"] or "")
    assert gastos.itens_diarias(c, reg, [{"id": "9", "nome": "Y", "nomeCivil": "Outra Pessoa"}]) == []
    assert gastos.conferir_diarias(amostra("estadual_mt_diarias")) == ([], [])


def diaria(nome="DILMAR DAL BOSCO", saida="2026-02-01"):
    return {"nome": nome, "dataSaida": saida, "dataRetorno": "2026-02-02", "destino": "BRASILIA / DF", "valorDiarias": 500.0, "valorPassagem": 0.0,
            "quantidadeDiarias": 2.0, "motivo": "REUNIAO\r\n X", "displayEmpenho": "1/2026", "valorAnulado": 0.0, "situacaoCancelamento": "Não cancelado"}


def test_diarias_trocam_so_o_proprio_tipo_e_o_ano_vazio_fica_lido(tmp_path):
    api = Api({"/diarias": lambda p: pagina(diaria(), diaria("ASSESSOR QUALQUER")) if p["exercicio"] == 2026 else pagina(), "/servidores/1": {"dadosFinanceiros": [
        {"anoCompetencia": 2026, "mesCompetencia": 2, "vencimentos": 1.0, "descontos": 0.5}]}, "/servidores/2": {}})
    c = coletor(tmp_path, api)
    gastos.remuneracao(c)
    gastos.diarias(c)
    por_tipo = {d["tipo"]: d for d in registros(c, "despesa", 2026)}
    assert set(por_tipo) == {"remuneracao", "diaria"}
    dia = por_tipo["diaria"]
    assert (dia["parlamentar"], dia["data"], dia["valor"], dia["ano"]) == ("1", "2026-02-01", 500.0, 2026)
    assert dia["detalhes"] == {"ordem": 0, "dataFim": "2026-02-02", "destino": "BRASILIA / DF", "motivo": "REUNIAO X", "passagem": 0.0, "quantidade": 2.0,
                               "anulado": 0.0, "situacao": "Não cancelado", "empenho": "1/2026"}
    api2 = Api({"/diarias": lambda p: pagina(diaria(saida="2026-03-01")) if p["exercicio"] == 2026 else pagina()})
    c.json = api2
    gastos.diarias(c)
    assert {d["tipo"] for d in registros(c, "despesa", 2026)} == {"remuneracao", "diaria"}
    assert [d["data"] for d in registros(c, "despesa", 2026) if d["tipo"] == "diaria"] == ["2026-03-01"]
    assert not registros(c, "despesa", 2023) and ler_coleta(c, "diarias", 2023)


def test_diarias_nao_le_ano_encerrado(tmp_path):
    api = Api({"/diarias": pagina()})
    c = coletor(tmp_path, api)
    c.gravar([comum.coleta_arquivo("diarias", 2023, "2026-01-01")])
    gastos.diarias(c)
    assert {int(h["exercicio"]) for _, _, h in api.chamadas} == {2024, 2025, 2026}
    assert api.de("/diarias")[0]["dataInicial"] == "2024-01-01" and api.de("/diarias")[0]["dataFinal"] == "2024-12-31"


# ---------------------------------------------------------------- gabinete

def test_servidores_do_gabinete_so_ativos_de_deputado_ligado(tmp_path):
    reg = amostra("estadual_mt_gabinete")["content"]
    c = coletor(tmp_path)
    itens = gastos.servidores_do_gabinete(c, reg, DEPUTADOS)
    assert [i["matricula"] for i in itens] == [50063, 50071]
    assert all(i["idDeputado"] == "1" and i["id"].startswith("srv_") for i in itens)
    assert itens[0]["nome"] == "Abiqueila Pires França" and itens[0]["simbolo"] == "AP-2"
    assert gastos.servidores_do_gabinete(c, reg, DEPUTADOS) == itens
    assert gastos.conferir_gabinete(amostra("estadual_mt_gabinete")) == ([], [])


def test_lotacao_liga_por_palavras_sem_de(tmp_path):
    c = coletor(tmp_path)
    reg = [{"matricula": 1, "nome": "ANA", "descricaoLotacao": "GAB DEP JULIO DE CAMPOS", "situacao": "ATIVO", "descricaoCargo": "X", "faixa": "AP-1"}]
    assert [i["idDeputado"] for i in gastos.servidores_do_gabinete(c, reg, DEPUTADOS)] == ["2"]
    assert gastos.servidores_do_gabinete(c, reg, [{"id": "3", "nome": "Outro", "nomeCivil": "Outro"}]) == []


def test_gabinete_grava_servidores_e_levanta_sem_servidor_ligado(tmp_path):
    reg = amostra("estadual_mt_gabinete")["content"]
    api = Api({"/servidores": pagina(*reg)})
    c = coletor(tmp_path, api)
    gastos.gabinete(c)
    servidores = registros(c, "servidor")
    assert [(s["id_fonte"], s["matricula"], s["gabinete_de"], s["cargo"]) for s in servidores] == [
        ("50063", "50063", "1", "ASSESSOR PARLAMENTAR"), ("50071", "50071", "1", "ASSESSOR DE IMPRENSA DE GABINETE")]
    assert servidores[0]["detalhes"] == {"simbolo": "AP-2"} and ler_coleta(c, "gabinete", None)["coletado_em"] == "2026-11-02"
    assert api.de("/servidores") == [{"entidade": 1, "exercicio": 2026, "lotacao": "GAB", "page": 0, "size": 500}]
    c.json = Api({"/servidores": pagina()})
    with pytest.raises(RuntimeError, match="nenhum servidor"):
        gastos.gabinete(c)
    assert len(registros(c, "servidor")) == 2


# ---------------------------------------------------------------- contratos e atas

def test_itens_contratos_separa_contrato_e_ata_com_links():
    r = amostra("estadual_mt_contratos")
    arquivos = {gastos.chave_do_contrato(r["content"][1], 2026): gastos.arquivos_do_contrato(r["arquivos"], 2026)}
    itens = gastos.itens_contratos(r["content"], 2026, arquivos)
    por_tipo = {i["tipo"]: i for i in itens}
    ata = por_tipo["ata_registro"]
    assert set(por_tipo) == {"contrato", "ata_registro"}
    assert ata["cnpj"] == "50390402000118" or ata["cnpj"] is None
    assert ata["valor"] == 316125.0 and ata["inicio"] == "2026-07-15" and ata["fonte"] == comum.CONTRATOS_PAGINA and ata["numero"] == "202645/2026"
    assert ata["arquivos"][0]["url"].endswith("/files/arquivo/93826?entidade=1&exercicio=2026") and ata["arquivos"][0]["data"] == "2026-07-20"
    assert por_tipo["contrato"]["arquivos"] == []
    assert gastos.conferir_contratos(r) == ([], [])


def test_itens_contratos_cnpj_invalido_e_registros_sem_chave():
    reg = [{**REGISTRO_CONTRATO, "cnpjCpf": "12345"}, {"contrato": None, "nome": "X"}, {"contrato": 6, "nome": " "}]
    (item,) = gastos.itens_contratos(reg, 2026)
    assert item["cnpj"] is None and item["tipo"] == "contrato" and item["idFonte"] == "2026|5" and item["valor"] == 10.0 and item["nomeChave"] == "EMPRESA ALFA"
    (cpf,) = gastos.itens_contratos([{**REGISTRO_CONTRATO, "cnpjCpf": "52998224725"}], 2026)
    assert cpf["cnpj"] is None


def test_arquivos_do_contrato_lista_vazia_e_item_sem_id():
    assert gastos.arquivos_do_contrato([], 2026) == [] and gastos.arquivos_do_contrato(None, 2026) == []
    assert gastos.arquivos_do_contrato([{"nomeArquivo": "x"}], 2026) == []


def test_ultima_atualizacao_do_modulo_de_contratos(tmp_path):
    c = coletor(tmp_path, Api({"/contratos/ultimas-atualizacoes": [{"modulo": 3, "ultimoAcesso": "x"}, {"modulo": "10", "ultimoAcesso": "t1"}]}))
    assert gastos.ultima_atualizacao(c, 2026) == "t1"
    c.json = Api({"/contratos/ultimas-atualizacoes": [{"modulo": 3, "ultimoAcesso": "x"}]})
    assert gastos.ultima_atualizacao(c, 2026) is None
    c.json = Api({"/contratos/ultimas-atualizacoes": {}})
    assert gastos.ultima_atualizacao(c, 2026) is None


def api_contratos(reg, atualizacao):
    return Api({"/contratos": pagina(*reg), "/contratos/arquivos": [{"idArquivo": 7, "nomeArquivo": "a.pdf", "dataPublicacao": "2026-01-02"}],
                "/contratos/ultimas-atualizacoes": [{"modulo": "10", "ultimoAcesso": atualizacao}]})


def fechar(c):
    """Como a coleta termina bem: `concluir` marca a completa e a base guarda o estado."""
    c.concluir()
    c.salvar_estado()


def test_contratos_incremental_e_completa_velha(tmp_path):
    reg = amostra("estadual_mt_contratos")["content"]
    api = api_contratos(reg, "t1")
    c = coletor(tmp_path, api)
    assert c.completa
    gastos.contratos_do_ano(c, 2026, "t1")
    assert len(registros(c, "contrato", 2026)) == 2
    coleta = ler_coleta(c, "orgao", 2026)
    assert coleta["atualizacao"] == "t1" and coleta["completa_em"] == "2026-11-02"
    assert api.caminhos.count("/contratos/arquivos") == 2
    fechar(c)

    c = coletor(tmp_path, api, hoje=date(2026, 11, 3), deputados=None)
    assert not c.completa
    api.chamadas.clear()
    gastos.contratos_do_ano(c, 2026, "t1")
    assert api.chamadas == []

    c = coletor(tmp_path, api, hoje=date(2026, 11, 4), deputados=None)
    gastos.contratos_do_ano(c, 2026, "t2")
    assert api.caminhos == ["/contratos"] and ler_coleta(c, "orgao", 2026)["atualizacao"] == "t2"
    assert ler_coleta(c, "orgao", 2026)["completa_em"] == "2026-11-02"

    api.chamadas.clear()
    c = coletor(tmp_path, api, hoje=date(2026, 11, 20), deputados=None)
    assert c.completa
    gastos.contratos_do_ano(c, 2026, "t2")
    assert api.caminhos == ["/contratos"] and ler_coleta(c, "orgao", 2026)["completa_em"] == "2026-11-20"


def test_contratos_ano_encerrado_nao_e_lido(tmp_path):
    api = api_contratos([], "t")
    c = coletor(tmp_path, api)
    c.gravar([comum.coleta_arquivo("orgao", 2023, "2026-01-01")])
    gastos.contratos_do_ano(c, 2023, None)
    assert api.chamadas == []


def test_contratos_atas_e_contratos_de_mesmo_numero_ficam_separados(tmp_path):
    ata = {**REGISTRO_CONTRATO, "tipoAto": 2, "descricaoTipoAto": "Registro de Preço"}
    c = coletor(tmp_path, api_contratos([REGISTRO_CONTRATO, ata], "t"))
    gastos.contratos_do_ano(c, 2026, "t")
    assert sorted(r["id_fonte"] for r in registros(c, "contrato", 2026)) == ["ata_registro|2026|5", "contrato|2026|5"]
    assert {r["tipo"] for r in registros(c, "contrato", 2026)} == {"contrato", "ata"}
    assert [(p["tipoAto"]) for p in c.json.de("/contratos/arquivos")] == [1, 2]


def test_contratos_registro_gravado_com_links_e_detalhes(tmp_path):
    reg = {**REGISTRO_CONTRATO, "descricaoTipoLicitacao": "Dispensa", "displayLicitacao": "3/2026", "situacao": "Vigente", "valorAditivo": 0.0}
    c = coletor(tmp_path, api_contratos([reg], "t"))
    gastos.contratos_do_ano(c, 2026, "t")
    (r,) = registros(c, "contrato", 2026)
    assert (r["fonte_id"], r["url"], r["numero"], r["documento"], r["fornecedor"], r["valor"], r["inicio"], r["ano"]) == (
        "estaduais-mt.mt_eloweb_contratos", comum.CONTRATOS_PAGINA, "5/2026", "11222333000181", "EMPRESA ALFA", 10.0, "2026-01-01", 2026)
    assert r["detalhes"] == {"modalidade": "Dispensa", "numeroModalidade": "3/2026", "situacao": "Vigente", "valorAditivo": 0.0,
                             "arquivos": [{"url": f"{eloweb.API}/files/arquivo/7?entidade=1&exercicio=2026", "nome": "a.pdf", "data": "2026-01-02"}]}


def test_contratos_erro_nos_arquivos_vira_aviso_e_o_item_fica_sem_link(tmp_path, capsys):
    api = Api({"/contratos": pagina(REGISTRO_CONTRATO), "/contratos/arquivos": erro_http(404)})
    c = coletor(tmp_path, api)
    gastos.contratos_do_ano(c, 2026, None)
    (r,) = registros(c, "contrato", 2026)
    assert "arquivos" not in r["detalhes"]
    assert "arquivos do contrato 2026|5" in capsys.readouterr().err and len(c.avisos) == 1


def test_contratos_prazo_esgotado_nos_arquivos_propaga_sem_gravar(tmp_path):
    api = Api({"/contratos": pagina(REGISTRO_CONTRATO), "/contratos/arquivos": PrazoEsgotado("fim")})
    c = coletor(tmp_path, api)
    with pytest.raises(PrazoEsgotado):
        gastos.contratos_do_ano(c, 2026, None)
    assert not registros(c, "contrato", 2026) and ler_coleta(c, "orgao", 2026) is None


def test_contratos_lista_vazia_com_dado_anterior_levanta(tmp_path):
    c = coletor(tmp_path, Api({"/contratos": pagina()}))
    c.gravar([comum.contrato({"tipo": "contrato", "idFonte": "2026|1", "fornecedor": "X", "arquivos": []}, 2026), comum.coleta_arquivo("orgao", 2026, "2026-11-01")])
    with pytest.raises(RuntimeError, match="lista vazia"):
        gastos.contratos_do_ano(c, 2026, None)
    assert len(registros(c, "contrato", 2026)) == 1


def test_contratos_ano_sem_dado_e_sem_anterior_fica_lido_e_vazio(tmp_path):
    c = coletor(tmp_path, Api({"/contratos": pagina()}))
    gastos.contratos_do_ano(c, 2026, None)
    assert not registros(c, "contrato", 2026) and ler_coleta(c, "orgao", 2026)["coletado_em"] == "2026-11-02"


def test_contratos_nao_busca_de_novo_os_arquivos_ja_guardados(tmp_path):
    c = coletor(tmp_path)
    guardado = {"tipo": "contrato", "idFonte": "2026|5", "fornecedor": "EMPRESA ALFA", "arquivos": [{"url": "u", "nome": "n", "data": None}]}
    c.gravar([comum.contrato(guardado, 2026), comum.coleta_arquivo("orgao", 2026, "2026-11-01", "2026-11-01", "t1")])
    c.marcar_completa()
    api = Api({"/contratos": pagina(REGISTRO_CONTRATO)})
    c.json = api
    gastos.contratos_do_ano(c, 2026, "t2")
    assert api.caminhos == ["/contratos"]
    (r,) = registros(c, "contrato", 2026)
    assert r["detalhes"]["arquivos"] == [{"url": "u", "nome": "n", "data": None}]


def test_contratos_passa_atualizacao_so_ao_ano_corrente_e_isola_falha(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(comum, "PRIMEIRO_ANO", 2025)
    monkeypatch.setattr(gastos, "ultima_atualizacao", lambda c_, ano: "t9")
    chamadas = []

    def contratos_do_ano(c_, ano, atualizacao):
        chamadas.append((ano, atualizacao))
        if ano == 2025:
            raise RuntimeError("fora do ar")

    monkeypatch.setattr(gastos, "contratos_do_ano", contratos_do_ano)
    c = coletor(tmp_path, hoje=date(2026, 11, 3))
    gastos.contratos(c)
    assert chamadas == [(2025, None), (2026, "t9")]
    assert "MT: contratos 2025: fora do ar" in capsys.readouterr().err


def test_contratos_prazo_esgotado_nao_vira_aviso_de_ano(tmp_path, monkeypatch):
    monkeypatch.setattr(gastos, "ultima_atualizacao", lambda c_, ano: None)

    def contratos_do_ano(c_, ano, atualizacao):
        raise PrazoEsgotado("fim")

    monkeypatch.setattr(gastos, "contratos_do_ano", contratos_do_ano)
    with pytest.raises(PrazoEsgotado):
        gastos.contratos(coletor(tmp_path))


# ---------------------------------------------------------------- regras das diárias

def test_regras_das_diarias_resolucao_primeiro():
    r = amostra("estadual_mt_publicacoes")
    regra = gastos.regras_das_diarias(r["grupos"], 2026)
    assert regra["titulo"].startswith("Resolução Administrativa") and regra["url"].endswith("/files/arquivo/92472?entidade=1&exercicio=2026")
    assert [d["titulo"] for d in regra["documentos"]][1] == "Tabela Diárias Atualizada.xlsx" and regra["fonte"] == comum.PUBLICACOES_PAGINA
    assert gastos.regras_das_diarias({"outro": [{"valor": "PORTARIAS", "arquivos": [{"idArquivo": 1}]}]}, 2026) is None
    assert gastos.conferir_publicacoes(r) == ([], [])


def test_grupos_por_nome_aninhado_e_arquivos_do_grupo():
    arvore = {"a": [{"b": {"valor": "Legislações de Diárias", "x": []}}], "valor": 5}
    assert [g["valor"] for g in gastos.grupos_por_nome(arvore, gastos.GRUPO_DIARIAS)] == ["Legislações de Diárias"]
    assert gastos.grupos_por_nome(arvore, "inexistente") == []
    assert gastos.arquivos_do_grupo({"valor": "x"}) == [] and gastos.arquivos_do_grupo("texto") == [] and gastos.arquivos_do_grupo([]) == []
    assert [a["idArquivo"] for a in gastos.arquivos_do_grupo({"n": [{"idArquivo": 0}, {"k": {"idArquivo": 1}}]})] == [0, 1]


def test_regras_das_diarias_sem_resolucao_vale_o_mais_novo():
    arvore = [{"valor": "Legislações de Diárias", "arquivos": [{"idArquivo": 1, "nomeArquivo": "Tabela A.xlsx", "dataArquivo": "2024-01-05"},
                                                              {"idArquivo": 2, "nomeArquivo": "Tabela B.xlsx", "dataArquivo": "2025-02-01"},
                                                              {"idArquivo": 3, "nomeArquivo": "Sem data.xlsx"}]}]
    regra = gastos.regras_das_diarias(arvore, 2026)
    assert regra["titulo"] == "Tabela B.xlsx" and regra["ano"] == 2025
    assert [d["ano"] for d in regra["documentos"]] == [2025, 2024, None]


def test_regras_grava_e_levanta_sem_grupo(tmp_path):
    arvore = {"grupos": [{"valor": "Legislações de Diárias", "arquivos": [{"idArquivo": 1, "nomeArquivo": "Resolução 1", "dataArquivo": "2023-03-01"}]}]}
    c = coletor(tmp_path, Api({"/publicacoes": arvore}))
    gastos.regras(c)
    (r,) = registros(c, "regra_ressarcimento")
    assert (r["titulo"], r["ano_documento"], r["url"], r["fonte_id"]) == ("Resolução 1", 2023, comum.PUBLICACOES_PAGINA, "estaduais-mt.mt_eloweb")
    c.json = Api({"/publicacoes": {}})
    with pytest.raises(RuntimeError, match="não achado"):
        gastos.regras(c)
    assert len(registros(c, "regra_ressarcimento")) == 1


# ---------------------------------------------------------------- conjunto

def test_conferir_com_falhas():
    assert gastos.conferir_gabinete({"content": []}) == (["/servidores?lotacao=GAB sem lotação de deputado"], [])
    assert "servidor de gabinete sem nome" in gastos.conferir_gabinete({"content": [{"matricula": 1}]})[0]
    assert gastos.conferir_contratos({"content": [], "ano": 2026, "arquivos": [], "atualizacoes": []}) == (
        ["/contratos sem contrato nem ata no ano", "/contratos sem ata de registro de preço (descricaoTipoAto)", "/contratos/arquivos sem idArquivo",
         "/contratos/ultimas-atualizacoes sem o módulo 10"], [])
    assert gastos.conferir_publicacoes({"grupos": [], "ano": 2026}) == (['/publicacoes sem o grupo "Legislações de Diárias" com arquivos'], [])
    assert gastos.conferir_remuneracao({"matricula": 1, "ano": 2026, "dadosFinanceiros": []}) == (["/servidores/{matrícula} sem dadosFinanceiros do ano"], [])
    sem_valores = {"matricula": 1, "ano": 2026, "dadosFinanceiros": [{"anoCompetencia": 2026, "mesCompetencia": 1, "vencimentos": None, "descontos": None}]}
    assert gastos.conferir_remuneracao(sem_valores) == (["folha sem vencimentos ou descontos"], [])
    assert gastos.conferir_diarias({"content": []}) == (["/diarias sem registros no ano"], [])
    assert "diária sem dataSaida" in gastos.conferir_diarias({"content": [{"nome": "x"}]})[0]


def test_rodar_completo_com_etapas_que_falham_e_ano_encerrado_pulado(tmp_path, monkeypatch):
    sv = {"matricula": 100176, "nome": "ALBERTO MACHADO", "descricaoLotacao": "GAB DEP BETO", "situacao": "ATIVO", "descricaoCargo": "DEPUTADO ESTADUAL"}
    api = Api({"/servidores": pagina(sv), "/servidores/100176": {}, "/diarias": pagina()})
    c = mt.Coletor(base=tmp_path / "base", hoje=HOJE, registro={})
    c.json = api
    c.deputados_do_tse = lambda uf: []
    c.gravar([comum.coleta_arquivo("remuneracao", 2023, "2026-01-01"), comum.coleta_arquivo("diarias", 2023, "2026-01-01")])

    def falha(c_):
        raise RuntimeError("fora do ar")

    chamadas = []
    monkeypatch.setattr(gastos, "gabinete", falha)
    monkeypatch.setattr(gastos, "contratos", lambda c_: chamadas.append("contratos"))
    monkeypatch.setattr(gastos, "regras", falha)
    c.rodar()
    estado = c.armazem.estado(c.CHAVE)
    assert {int(h["exercicio"]) for caminho, _, h in api.chamadas if caminho == "/diarias"} == {2024, 2025, 2026}
    assert [r["id_fonte"] for r in registros(c, "parlamentar")] == ["100176"]
    assert chamadas == ["contratos"] and estado["etapas_falhas"] == ["gabinete", "regras das diárias"]
    assert "estaduais-mt: gabinete: fora do ar" in estado["avisos"] and "estaduais-mt: regras das diárias: fora do ar" in estado["avisos"]
    assert "completaEm" not in estado
