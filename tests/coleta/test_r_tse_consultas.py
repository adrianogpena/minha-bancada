import json
from datetime import date
from types import SimpleNamespace

import pytest
import requests
from apoio_r_tse_zip import zip_csv

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.tse import consultas as pacote
from coleta.tse.consultas import leitura, modelos
from coleta.tse.consultas.legado import exportar
from coleta.tse.eleitos import modelos as modelos_eleitos
from nucleo.armazem import Armazem
from nucleo.esquemas.fontes import Coletor as Cadastro

HOJE = date(2026, 12, 7)
REGISTRO = {"tse-consultas": Cadastro(chave="tse-consultas", grupo="tse")}


class Resp:
    def __init__(self, corpo):
        self.corpo = corpo
        self.status_code = 200
        self.headers = {"Content-Length": str(len(corpo))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def close(self):
        pass

    def iter_content(self, n):
        yield self.corpo[:5]
        yield self.corpo[5:]


class Rede:
    """Responde ao `get` do coletor com ZIPs montados na hora; arquivo ausente vira HTTP 404."""

    def __init__(self, tmp_path, arquivos):
        self.arquivos = {}
        for nome, csvs in arquivos.items():
            caminho = tmp_path / "zips" / nome
            zip_csv(caminho, csvs)
            self.arquivos[nome] = caminho.read_bytes()
        self.pedidos = []

    def __call__(self, url, **kw):
        nome = url.rsplit("/", 1)[-1]
        self.pedidos.append(nome)
        if nome not in self.arquivos:
            raise requests.HTTPError("404", response=SimpleNamespace(status_code=404))
        return Resp(self.arquivos[nome])


def eleito(sq, cargo, uf="SP", ue="71072", partido="AAA", chapa=None):
    return {"sequencial": sq, "cargo": cargo, "uf": uf, "unidadeEleitoral": ue, "partido": partido, "sequencialChapa": chapa, "nome": f"Eleito {sq}",
            "situacao": "eleito"}


def semear_eleitos(base, ano, lista):
    Armazem(base).substituir("tse-eleitos", "eleito", ano, [modelos_eleitos.de_legado(ano, e) for e in lista])


def coletor(tmp_path, rede=None, **kw):
    kw.setdefault("anos", [2024])
    c = pacote.Coletor(base=tmp_path / "base", hoje=HOJE, registro=REGISTRO, cache=tmp_path / "cache", **kw)
    if rede is not None:
        c.get = rede
    return c


def exportado(tmp_path):
    saida = tmp_path / "saida"
    exportar(tmp_path / "base", saida)
    return saida


def ler(caminho):
    return json.loads(caminho.read_text(encoding="utf-8"))


def lido(tmp_path, pasta, ano, uf):
    return ler(exportado(tmp_path) / "tse" / pasta / str(ano) / f"{uf}.json")


def linha_coligacao(partido, tipo, nome, cargo="Prefeito", situacao="DEFERIDO", ue="71072"):
    return {"DS_CARGO": cargo, "SG_UE": ue, "SG_PARTIDO": partido, "TP_AGREMIACAO": tipo, "NM_COLIGACAO": nome,
            "DS_COMPOSICAO_COLIGACAO": "AAA / BBB", "DS_SITUACAO": situacao}


def zip_coligacao():
    return {"consulta_coligacao_2024_SP.csv": [linha_coligacao("AAA", "COLIGAÇÃO", "UNIÃO POR SP"), linha_coligacao("BBB", "COLIGAÇÃO", "UNIÃO POR SP"),
                                               linha_coligacao("AAA", "COLIGAÇÃO", "X", cargo="1º Suplente de Senador"),
                                               linha_coligacao("CCC", "PARTIDO ISOLADO", "#NULO", ue="1")],
            "consulta_coligacao_2024_RJ.csv": [linha_coligacao("ZZZ", "COLIGAÇÃO", "SEM ELEITO")],
            "consulta_coligacao_2024_BRASIL.csv": [linha_coligacao("AAA", "COLIGAÇÃO", "IGNORADO")]}


# ================================================================ resumos de cada conjunto

def test_coligacoes_so_dos_partidos_eleitos_e_sem_suplentes(tmp_path):
    semear_eleitos(tmp_path / "base", 2024, [eleito("10", "PREFEITO")])
    c = coletor(tmp_path, Rede(tmp_path, {"consulta_coligacao_2024.zip": zip_coligacao()}))
    c.conjunto("coligacoes")
    assert c.avisos == []
    sp = lido(tmp_path, "coligacoes", 2024, "SP")
    assert sp == {"PREFEITO|71072": {"coligacoes": [["C", "UNIÃO POR SP", "AAA / BBB", "Deferido"]], "coligacaoDoPartido": {"AAA": 0}}}
    assert lido(tmp_path, "coligacoes", 2024, "RJ") == {}
    assert not (exportado(tmp_path) / "tse" / "coligacoes" / "2024" / "BRASIL.json").exists()
    assert ler(exportado(tmp_path) / "tse" / "coligacoes" / "2024" / "_coleta.json")["versao"] == pacote.VERSAO["coligacoes"]


def test_coligacoes_trata_nulo():
    assert leitura.limpo("#NULO") == "" and leitura.limpo("x") == "x"
    assert leitura.TIPOS_AGREMIACAO["FEDERAÇÃO"] == "F"


def test_partidos_soma_legenda_e_nominais_so_em_cargos_proporcionais(tmp_path):
    def linha(cargo, partido, leg, nom, fed="#NULO", ue="71072"):
        return {"DS_CARGO": cargo, "SG_UE": ue, "SG_PARTIDO": partido, "SG_FEDERACAO": fed,
                "QT_TOTAL_VOTOS_LEG_VALIDOS": leg, "QT_VOTOS_NOMINAIS_VALIDOS": nom}

    rede = Rede(tmp_path, {"votacao_partido_munzona_2024.zip": {
        "votacao_partido_munzona_2024_SP.csv": [linha("Vereador", "AAA", 10, 90, fed="FED"), linha("Vereador", "AAA", 5, 5, fed="FED"),
                                                linha("Vereador", "BBB", "#NULO", 40), linha("Prefeito", "AAA", 0, 999)],
        "votacao_partido_munzona_2024_BRASIL.csv": [linha("Vereador", "AAA", 1, 1)]}})
    coletor(tmp_path, rede).conjunto("partidos")
    assert lido(tmp_path, "partidos", 2024, "SP") == {"VEREADOR|71072": {"totalVotos": 150, "partidos": {"AAA": [15, 95, "FED"], "BBB": [0, 40, ""]}}}


def test_inteiro_aceita_lixo():
    assert leitura.inteiro("12") == 12 and leitura.inteiro("#NULO") == 0 and leitura.inteiro(None) == 0


def test_disputa_soma_turnos_e_junta_vagas(tmp_path):
    def detalhe(turno, aptos, comp, abst, br, nu, val, ue="71072"):
        return {"SG_UF": "SP", "DS_CARGO": "Prefeito", "SG_UE": ue, "NR_TURNO": turno, "QT_APTOS": aptos, "QT_COMPARECIMENTO": comp,
                "QT_ABSTENCOES": abst, "QT_VOTOS_BRANCOS": br, "QT_TOTAL_VOTOS_NULOS": nu, "QT_TOTAL_VOTOS_VALIDOS": val}

    rede = Rede(tmp_path, {
        "detalhe_votacao_munzona_2024.zip": {
            "detalhe_votacao_munzona_2024_SP.csv": [detalhe(1, 100, 80, 20, 5, 5, 70), detalhe(1, 50, 40, 10, 1, 2, 37), detalhe(2, 100, 90, 10, 0, 0, 90)],
            "detalhe_votacao_munzona_2024_BRASIL.csv": [detalhe(1, 999, 999, 0, 0, 0, 999)]},
        "consulta_vagas_2024.zip": {"consulta_vagas_2024_SP.csv": [{"SG_UF": "SP", "DS_CARGO": "Prefeito", "SG_UE": "71072", "QT_VAGA": 1}]}})
    coletor(tmp_path, rede).conjunto("disputa")
    d = lido(tmp_path, "disputa", 2024, "SP")["PREFEITO|71072"]
    assert d["vagas"] == 1
    assert d["turnos"]["1"] == {"aptos": 150, "comparecimento": 120, "abstencoes": 30, "brancos": 6, "nulos": 7, "validos": 107}
    assert d["turnos"]["2"]["validos"] == 90


def test_faixa_etaria_pelos_codigos_do_tse():
    f = leitura.faixa
    assert f(1500) is None
    assert (f(1617), f(1824), f(2529), f(7579), f(9999)) == (0, 1, 2, 7, 7)
    assert [f(c) for c in (1600, 1800, 2500, 3500, 4500, 5500, 6500, 7500)] == list(range(8))


def test_eleitorado_soma_por_municipio_e_total_da_uf(tmp_path):
    def linha(mun, genero, faixa, escolaridade, n):
        return {"CD_MUNICIPIO": mun, "CD_GENERO": genero, "CD_FAIXA_ETARIA": faixa, "CD_GRAU_ESCOLARIDADE": escolaridade, "QT_ELEITORES": n}

    rede = Rede(tmp_path, {"perfil_eleitorado_2024.zip": {
        "perfil_eleitorado_2024_SP.csv": [linha(1, 4, 2529, 1, 10), linha(1, 2, 7579, 8, 5), linha(2, 3, 1617, 0, 7)],
        "perfil_eleitorado_2024_BRASIL.csv": [linha(9, 4, 2529, 1, 1000)]}})
    coletor(tmp_path, rede).conjunto("eleitorado")
    sp = lido(tmp_path, "eleitorado", 2024, "SP")
    assert sp["1"]["total"] == 15 and sp["1"]["porGenero"] == [5, 10]
    assert sp["1"]["porFaixaEtaria"][2] == 10 and sp["1"]["porFaixaEtaria"][7] == 5
    assert sp["1"]["porEscolaridade"][0] == 10 and sp["1"]["porEscolaridade"][7] == 5
    assert sp["2"]["porGenero"] == [0, 0] and sp["2"]["porEscolaridade"] == [0] * 8
    assert sp["_uf"]["total"] == 22


def zip_contas():
    def rec(sq, sq_rec, valor, origem, doador="", cpf="#NULO", rfb="#NULO"):
        return {"SQ_CANDIDATO": sq, "SQ_RECEITA": sq_rec, "VR_RECEITA": valor, "DS_ORIGEM_RECEITA": origem,
                "NM_DOADOR": doador, "NM_DOADOR_RFB": rfb, "NR_CPF_CNPJ_DOADOR": cpf}

    return {
        "receitas_candidatos_2024_BRASIL.csv": [
            rec("10", "r1", "1.000,00", "Recursos de partido político", "Partido A", "111"),
            rec("10", "r2", "300,00", "Recursos de pessoas físicas", "Maria", "222"),
            rec("10", "r3", "200,00", "Recursos de pessoas físicas", "Maria", "222"),
            rec("10", "r6", "40,00", "Recursos de pessoas jurídicas", "TIM S A", "02.421.421/0001-11"),
            rec("10", "r4", "50,00", "Recursos próprios", "Ele mesmo", "333"),
            rec("99", "r5", "5,00", "Recursos de pessoas físicas", "Fora da lista", "444")],
        "receitas_candidatos_doador_originario_2024_BRASIL.csv": [
            {"SQ_RECEITA": "r1", "NM_DOADOR_ORIGINARIO": "Empresa X", "NM_DOADOR_ORIGINARIO_RFB": "#NULO", "NR_CPF_CNPJ_DOADOR_ORIGINARIO": "555",
             "VR_RECEITA": "700,00"},
            {"SQ_RECEITA": "r2", "NM_DOADOR_ORIGINARIO": "Não é repasse", "NM_DOADOR_ORIGINARIO_RFB": "#NULO", "NR_CPF_CNPJ_DOADOR_ORIGINARIO": "666",
             "VR_RECEITA": "1,00"}],
        "despesas_contratadas_candidatos_2024_BRASIL.csv": [
            {"SQ_CANDIDATO": "10", "SQ_DESPESA": "d1", "VR_DESPESA_CONTRATADA": "400,00", "DS_ORIGEM_DESPESA": "Publicidade"},
            {"SQ_CANDIDATO": "10", "SQ_DESPESA": "d2", "VR_DESPESA_CONTRATADA": "100,00", "DS_ORIGEM_DESPESA": "#NULO"},
            {"SQ_CANDIDATO": "99", "SQ_DESPESA": "d3", "VR_DESPESA_CONTRATADA": "9,00", "DS_ORIGEM_DESPESA": "Outra"}],
        "despesas_pagas_candidatos_2024_BRASIL.csv": [{"SQ_DESPESA": "d1", "VR_PAGTO_DESPESA": "250,00"}, {"SQ_DESPESA": "d3", "VR_PAGTO_DESPESA": "9,00"}]}


ELEITOS_2024 = [eleito("10", "PREFEITO"), eleito("11", "VICE-PREFEITO", chapa="10"), eleito("20", "VEREADOR")]


def test_valor_e_nulo():
    assert leitura.valor("1.234,56") == 1234.56 and leitura.valor("") == 0.0 and leitura.valor("x") == 0.0
    assert leitura.nulo("#NULO#") is None and leitura.nulo("-1") is None and leitura.nulo(" Ana ") == "Ana"


def test_contas_resume_receitas_doadores_originarios_e_despesas(tmp_path):
    semear_eleitos(tmp_path / "base", 2024, ELEITOS_2024)
    rede = Rede(tmp_path, {"prestacao_de_contas_eleitorais_candidatos_2024.zip": zip_contas()})
    coletor(tmp_path, rede).conjunto("contas")
    sp = lido(tmp_path, "contas", 2024, "SP")
    assert list(sp) == ["10"]
    c = sp["10"]
    assert c["receitas"] == 1590.0 and c["despesasContratadas"] == 500.0 and c["despesasPagas"] == 250.0
    assert c["origensReceita"][0] == ["Recursos de partido político", 1000.0]
    assert c["principaisDoadores"] == [["Partido A", "Recursos de partido político", 1000.0], ["Maria", "Recursos de pessoas físicas", 500.0],
                                      ["TIM S A", "Recursos de pessoas jurídicas", 40.0]]
    assert c["doadoresPJ"] == [["02421421000111", "TIM S A", "Recursos de pessoas jurídicas", 40.0]]
    assert c["originariosPJ"] == []
    assert c["doadoresOriginarios"] == [["Empresa X", 700.0]]
    assert c["gastosPorCategoria"] == [["Publicidade", 400.0], ["Não informada", 100.0]]
    assert ler(exportado(tmp_path) / "tse" / "contas" / "2024" / "_coleta.json")["prestacoes"] == 1


def test_coordenada_descarta_zero_e_menos_um():
    c = leitura.coordenada
    assert c("-23.55052") == -23.5505 and c("0") is None and c("-1") is None and c("abc") is None


def rede_de_secoes(tmp_path):
    def v(sq, turno, mun, nm, local, nl, votos):
        return {"SQ_CANDIDATO": sq, "NR_TURNO": turno, "QT_VOTOS": votos, "SG_UF": "SP", "CD_MUNICIPIO": mun, "NM_MUNICIPIO": nm,
                "NR_ZONA": 1, "NR_LOCAL_VOTACAO": local, "NM_LOCAL_VOTACAO": nl}

    return Rede(tmp_path, {
        "eleitorado_local_votacao_2022.zip": {"eleitorado_local_votacao_2022.csv": [
            {"SG_UF": "SP", "CD_MUNICIPIO": 1, "NR_ZONA": 1, "NR_LOCAL_VOTACAO": 10, "NR_LATITUDE": "-23.5", "NR_LONGITUDE": "-46.6"},
            {"SG_UF": "SP", "CD_MUNICIPIO": 1, "NR_ZONA": 1, "NR_LOCAL_VOTACAO": 11, "NR_LATITUDE": "-1", "NR_LONGITUDE": "-1"}]},
        "votacao_secao_2022_SP.zip": {"votacao_secao_2022_SP.csv": [
            v("1", 1, 1, "Santos", 10, "Escola A", 100), v("1", 1, 2, "Campinas", 20, "Escola C", 999),
            v("1", 2, 1, "Santos", 10, "Escola A", 60), v("1", 2, 1, "Santos", 11, "Escola B", 40), v("1", 2, 2, "Campinas", 20, "Escola C", 30),
            v("3", 1, 1, "Santos", 10, "Escola A", 7), v("77", 1, 1, "Santos", 10, "Escola A", 5)]}})


ELEITOS_2022 = [eleito("1", "GOVERNADOR"), eleito("2", "VICE-GOVERNADOR", chapa="1"), eleito("3", "PRESIDENTE")]


def test_secoes_votos_por_local_municipio_e_ultimo_turno(tmp_path):
    semear_eleitos(tmp_path / "base", 2022, ELEITOS_2022)
    c = coletor(tmp_path, rede_de_secoes(tmp_path), anos=[2022], ufs_de_secao=["SP", "BR"])
    c.conjunto("secoes")
    assert c.avisos == []
    sp = lido(tmp_path, "secoes", 2022, "SP")
    assert set(sp) == {"1", "3"}
    g = sp["1"]
    assert g["turno"] == 2 and g["totalVotos"] == 130
    assert g["locaisDeVotacao"] == [["Escola A", -23.5, -46.6, 60], ["Escola B", None, None, 40], ["Escola C", None, None, 30]]
    assert g["municipios"] == [["Santos", 100], ["Campinas", 30]]
    assert g["votosPorMunicipio"] == [[1, 100], [2, 30]]
    p = sp["3"]
    assert p["totalVotos"] == 7 and "locaisDeVotacao" not in p and p["municipios"] == [["Santos", 7]] and "votosPorMunicipio" not in p
    assert not list((tmp_path / "cache" / "tse").glob("*.zip"))


# ================================================================ incremental, completa, prazo

def preparar(tmp_path, ano=2024, eleitos=None):
    semear_eleitos(tmp_path / "base", ano, eleitos or [eleito("10", "PREFEITO")])
    return Rede(tmp_path, {f"consulta_coligacao_{ano}.zip": {f"consulta_coligacao_{ano}_SP.csv": zip_coligacao()["consulta_coligacao_2024_SP.csv"]}})


def test_incremental_ano_encerrado_nao_baixa_de_novo(tmp_path):
    rede = preparar(tmp_path)
    coletor(tmp_path, rede).conjunto("coligacoes")
    assert rede.pedidos == ["consulta_coligacao_2024.zip"]
    rede2 = preparar(tmp_path)
    c = coletor(tmp_path, rede2)
    assert c.completa
    c.conjunto("coligacoes")
    assert rede2.pedidos == []


def test_completa_velha_refaz_o_ano_recente(tmp_path):
    rede = preparar(tmp_path, 2025)
    coletor(tmp_path, rede, anos=[2025]).conjunto("coligacoes")
    rede2 = preparar(tmp_path, 2025)
    c = coletor(tmp_path, rede2, anos=[2025])
    c.estado["completaEm"] = "2026-12-01"
    c.completa = False
    c.conjunto("coligacoes")
    assert rede2.pedidos == []
    c.completa = True
    c.conjunto("coligacoes")
    assert rede2.pedidos == ["consulta_coligacao_2025.zip"]


def test_versao_antiga_e_forcar_refazem(tmp_path):
    rede = preparar(tmp_path)
    coletor(tmp_path, rede).conjunto("coligacoes")
    armazem = Armazem(tmp_path / "base")
    marca = next(m for m in armazem.ler("tse-consultas", "marca", 2024))
    marca["detalhes"]["versao"] = 0
    armazem.substituir("tse-consultas", "marca", 2024, [modelos.Marca.model_validate(marca)])
    rede2 = preparar(tmp_path)
    coletor(tmp_path, rede2).conjunto("coligacoes")
    assert rede2.pedidos == ["consulta_coligacao_2024.zip"]
    rede3 = preparar(tmp_path)
    coletor(tmp_path, rede3).conjunto("coligacoes")
    assert rede3.pedidos == []
    rede4 = preparar(tmp_path)
    coletor(tmp_path, rede4, forcar=True).conjunto("coligacoes")
    assert rede4.pedidos == ["consulta_coligacao_2024.zip"]


def test_mudou_a_lista_de_eleitos_refaz_o_que_depende_dela(tmp_path):
    coletor(tmp_path, preparar(tmp_path)).conjunto("coligacoes")
    rede = preparar(tmp_path, eleitos=[eleito("10", "PREFEITO"), eleito("12", "VEREADOR", partido="BBB")])
    coletor(tmp_path, rede).conjunto("coligacoes")
    assert rede.pedidos == ["consulta_coligacao_2024.zip"]


def test_ano_que_falha_nao_derruba_os_outros(tmp_path):
    semear_eleitos(tmp_path / "base", 2024, [eleito("10", "PREFEITO")])
    semear_eleitos(tmp_path / "base", 2022, [eleito("10", "PREFEITO")])
    rede = Rede(tmp_path, {"consulta_coligacao_2024.zip": {"consulta_coligacao_2024_SP.csv": zip_coligacao()["consulta_coligacao_2024_SP.csv"]}})
    c = coletor(tmp_path, rede, anos=[2022, 2024])
    c.conjunto("coligacoes")
    assert any("coligacoes 2022" in a for a in c.avisos)
    assert list(Armazem(tmp_path / "base").ler("tse-consultas", "coligacao", 2024))
    assert not list(Armazem(tmp_path / "base").ler("tse-consultas", "coligacao", 2022))


def test_sem_eleitos_na_base_avisa_e_orienta(tmp_path):
    c = coletor(tmp_path, Rede(tmp_path, {}))
    c.conjunto("contas")
    assert any("tse-eleitos" in a for a in c.avisos)


def test_prazo_esgotado_guarda_o_que_leu_e_termina(tmp_path):
    c = coletor(tmp_path, Rede(tmp_path, {}), prazo_min=0)
    with pytest.raises(PrazoEsgotado):
        c.conjunto("partidos")
    assert c.rodar() == 0
    assert any("prazo esgotado" in a for a in c.avisos)
    assert c.estado["etapas_falhas"] == ["coligacoes"]


def test_rodar_com_conjunto_sem_arquivo_nao_marca_a_releitura_completa(tmp_path):
    semear_eleitos(tmp_path / "base", 2024, [eleito("10", "PREFEITO")])
    zips = {"consulta_coligacao_2024.zip": {"consulta_coligacao_2024_SP.csv": zip_coligacao()["consulta_coligacao_2024_SP.csv"]}}
    c = coletor(tmp_path, Rede(tmp_path, zips))
    assert c.rodar() == 0
    assert "completaEm" not in c.estado
    assert c.contagem["coligacao"] == 1
    assert c.estado["etapas_falhas"] == []


def test_contratos_e_etapas(tmp_path):
    nomes = [d["nome"] for d in contratos.descobrir_contratos(REGISTRO) if d["nome"].startswith("tse_") and d["nome"] != "tse_consulta_cand"]
    assert {"tse_consulta_coligacao", "tse_votacao_partido_munzona", "tse_detalhe_votacao_munzona", "tse_perfil_eleitorado",
            "tse_votacao_secao_2024", "tse_eleitorado_locais_votacao", "tse_consulta_vagas"} <= set(nomes)
    assert [n for n, _ in coletor(tmp_path).etapas()] == ["coligacoes", "partidos", "disputa", "eleitorado", "contas", "secoes", "fechamento"]
