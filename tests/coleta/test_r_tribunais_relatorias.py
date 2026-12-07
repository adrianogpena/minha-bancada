import json
from datetime import date

import pytest
import requests

from coleta.executivo import relatorias as r
from coleta.executivo.relatorias import legado
from nucleo.armazem import Armazem
from nucleo.esquemas import MinistroTribunal


def coletor(tmp_path, **kw):
    c = r.Coletor(base=tmp_path / "base", hoje=date(2026, 11, 3), registro={}, **kw)
    c.pedidos = []
    return c


def acordao(numero, dia, relator="Ministro A", tipo="Relação", ano=2025):
    return {"numeroAcordao": numero, "anoAcordao": ano, "tipo": tipo, "colegiado": "Plenário", "dataSessao": dia, "relator": relator,
            "urlAcordao": f"https://tcu/{numero}"}


def tcu_api(c, paginas, erro=None, tamanho=2):
    r.PAGINA_TCU = tamanho

    def json_(url, **k):
        c.checar_prazo()
        c.pedidos.append(dict(k["params"]))
        if erro:
            raise erro
        i = k["params"]["inicio"] // k["params"]["quantidade"]
        return paginas[i] if i < len(paginas) else []

    c.json = json_


@pytest.fixture(autouse=True)
def _pagina_original():
    original = r.PAGINA_TCU
    yield
    r.PAGINA_TCU = original


def lido(c):
    dias, recentes, coletado = r.estruturas_tcu(c.gravados(r.FONTE_TCU))
    return {"dias": dias, "recentes": recentes, "coletadoEm": coletado}


def test_agregar_tcu_por_dia_e_relator():
    itens = [acordao(1, "28/10/2026", "RODRIGO PACHECO", "ACÓRDÃO"), acordao(2, "28/10/2026", "RODRIGO PACHECO", "ACÓRDÃO DE RELAÇÃO"),
             acordao(3, "27/10/2026", "ODAIR CUNHA", "ACÓRDÃO"), {"dataSessao": None, "relator": "SEM DATA", "tipo": "ACÓRDÃO"}]
    dias, recentes = r.agregar_tcu(itens)
    assert dias == {"2026-10-28": {"RODRIGO PACHECO": {"ACÓRDÃO": 1, "ACÓRDÃO DE RELAÇÃO": 1}}, "2026-10-27": {"ODAIR CUNHA": {"ACÓRDÃO": 1}}}
    assert [x["numero"] for x in recentes["RODRIGO PACHECO"]] == [2, 1]


def test_contar_stj_por_ano():
    itens = [{"ministroRelator": "HERMAN", "dataDecisao": "20240110"}, {"ministroRelator": "HERMAN", "dataDecisao": "20250102"},
             {"ministroRelator": "HERMAN", "dataDecisao": "20250103"}, {"ministroRelator": "", "dataDecisao": "20250103"},
             {"ministroRelator": "X", "dataDecisao": "None"}]
    assert r.contar_stj(itens) == {"HERMAN": {"2024": 1, "2025": 2}}


def test_recursos_stj_so_json_mensal_a_partir_de_2023():
    pacote = {"result": {"resources": [
        {"id": "a", "format": "JSON", "name": "20220531.json"}, {"id": "b", "format": "JSON", "name": "20230531.json"},
        {"id": "c", "format": "CSV", "name": "dicionario.csv"}, {"id": "d", "format": "ZIP", "name": "20240531.zip"},
        {"id": "e", "format": "JSON", "name": "20240630.json"}]}}
    assert [x["id"] for x in r.recursos_stj(pacote)] == ["b", "e"]


def test_tcu_primeira_coleta(tmp_path):
    c = coletor(tmp_path)
    tcu_api(c, [[acordao(10, "20/06/2025"), acordao(11, "20/06/2025", tipo="Acórdão")],
                [acordao(9, "19/06/2025", relator="Ministro B"), acordao(1, "10/12/2024"), acordao(2, "01/06/2025", relator=" ")],
                [acordao(0, "05/12/2024")]])
    c.tcu()
    saida = lido(c)
    assert saida["coletadoEm"] == "2026-11-03"
    assert saida["dias"] == {"2025-06-19": {"Ministro B": {"Relação": 1}}, "2025-06-20": {"Ministro A": {"Relação": 1, "Acórdão": 1}}}
    assert [x["numero"] for x in saida["recentes"]["Ministro A"]] == [11, 10]
    assert saida["recentes"]["Ministro B"] == [{"numero": 9, "ano": 2025, "tipo": "Relação", "colegiado": "Plenário", "data": "2025-06-19",
                                                 "url": "https://tcu/9"}]
    assert [p["inicio"] for p in c.pedidos] == [0, 2, 4]


def test_tcu_incremental_rele_so_os_ultimos_dias_e_mescla(tmp_path):
    c = coletor(tmp_path)
    antigo = {"2025-01-05": {"Ministro A": {"Relação": 3}}, "2025-06-10": {"Ministro A": {"Relação": 9}}}
    recentes = {"Ministro A": [{"numero": 5, "ano": 2025, "tipo": "Relação", "colegiado": "Plenário", "data": "2025-06-10", "url": "u5"},
                               {"numero": 10, "ano": 2025, "tipo": "Relação", "colegiado": "Plenário", "data": "2025-06-12", "url": "velha"}]}
    c.armazem.gravar(c.CHAVE, r.registros_tcu(antigo, recentes, "2026-11-01"))
    tcu_api(c, [[acordao(10, "12/06/2025"), acordao(12, "13/06/2025")], [acordao(3, "01/05/2025")]])
    c.tcu()
    saida = lido(c)
    assert saida["dias"] == {"2025-01-05": {"Ministro A": {"Relação": 3}}, "2025-06-12": {"Ministro A": {"Relação": 1}},
                             "2025-06-13": {"Ministro A": {"Relação": 1}}}
    assert [x["numero"] for x in saida["recentes"]["Ministro A"]] == [12, 10, 5]
    assert next(x for x in saida["recentes"]["Ministro A"] if x["numero"] == 10)["url"] == "https://tcu/10"


def test_tcu_prazo_esgotado_descarta_dia_parcial_grava_e_avisa(tmp_path):
    c = coletor(tmp_path)
    paginas = [[acordao(10, "20/06/2025"), acordao(11, "19/06/2025")], [acordao(12, "18/06/2025")]]
    tcu_api(c, paginas)
    base = c.json

    def json_(url, **k):
        if k["params"]["inicio"] == 2:
            c._fim = 0
        return base(url, **k)

    c.json = json_
    with pytest.raises(r.PrazoEsgotado):
        c.tcu()
    assert list(lido(c)["dias"]) == ["2025-06-20"]
    assert any("prazo esgotado em 2 acórdãos; só as sessões depois de 2025-06-19 foram gravadas" in a for a in c.avisos)


def test_tcu_sem_tempo_nao_le_nada_e_grava_vazio(tmp_path):
    c = coletor(tmp_path, prazo_min=-1)
    tcu_api(c, [[acordao(10, "20/06/2025")]])
    assert c.rodar() == 0
    assert c.pedidos == []
    assert lido(c)["dias"] == {} and lido(c)["recentes"] == {}
    assert any("prazo esgotado" in a for a in c.avisos)


def test_tcu_http_erro_nao_grava(tmp_path):
    c = coletor(tmp_path)
    tcu_api(c, [], erro=requests.HTTPError("500"))
    with pytest.raises(requests.HTTPError):
        c.tcu()
    assert c.gravados(r.FONTE_TCU) == []


def recurso(id_, nome, mod, formato="JSON"):
    return {"id": id_, "name": nome, "format": formato, "last_modified": mod, "url": f"https://stj/{id_}.json"}


def espelho(relator, dia):
    return {"ministroRelator": relator, "dataDecisao": dia}


def pacote(*recursos):
    return {"result": {"resources": list(recursos)}}


def stj_api(c, rotas):
    c.chamadas = []

    def json_(url, **k):
        c.checar_prazo()
        c.chamadas.append(url)
        for trecho, resposta in rotas.items():
            if url.endswith(trecho):
                if isinstance(resposta, Exception):
                    raise resposta
                return resposta
        raise AssertionError(url)

    c.json = json_


@pytest.fixture
def dois_orgaos(monkeypatch):
    monkeypatch.setattr(r, "STJ_ORGAOS", ["corte-especial", "primeira-turma"])


def stj_lido(c):
    return r.estruturas_stj(c.gravados(r.FONTE_STJ))


def test_stj_le_recursos_novos_e_filtra_nome_formato_e_ano(tmp_path, dois_orgaos):
    c = coletor(tmp_path)
    stj_api(c, {
        "espelhos-de-acordaos-corte-especial": pacote(
            recurso("r1", "20230115.json", "m1"), recurso("r2", "20220101.json", "m"), recurso("r3", "20230201.csv", "m", "CSV"),
            recurso("r4", "dicionario.json", "m")),
        "espelhos-de-acordaos-primeira-turma": pacote(recurso("r5", "20240301.json", "m5")),
        "r1.json": [espelho("Min X", "20230110"), espelho("Min X", "20230111"), espelho("Min Y", "20230112"), espelho("", "20230112"),
                    espelho("Min Z", "2023")],
        "r5.json": [espelho("Min X", "20240301")]})
    c.stj()
    recursos, coletado = stj_lido(c)
    assert coletado == "2026-11-03"
    assert recursos == {
        "r1": {"modificado": "m1", "nome": "20230115.json", "orgao": "corte-especial", "contagem": {"Min X": {"2023": 2}, "Min Y": {"2023": 1}}},
        "r5": {"modificado": "m5", "nome": "20240301.json", "orgao": "primeira-turma", "contagem": {"Min X": {"2024": 1}}}}
    assert sorted(u for u in c.chamadas if u.startswith("https://stj/r")) == ["https://stj/r1.json", "https://stj/r5.json"]


def test_stj_so_rele_recurso_modificado(tmp_path, dois_orgaos):
    c = coletor(tmp_path)
    c.armazem.gravar(c.CHAVE, r.registros_stj({
        "r1": {"modificado": "m1", "nome": "20230115.json", "orgao": "corte-especial", "contagem": {"Antigo": {"2023": 7}}},
        "r5": {"modificado": "velho", "nome": "20240301.json", "orgao": "primeira-turma", "contagem": {"Antigo": {"2024": 7}}}}, "2026-11-01"))
    stj_api(c, {
        "espelhos-de-acordaos-corte-especial": pacote(recurso("r1", "20230115.json", "m1")),
        "espelhos-de-acordaos-primeira-turma": pacote(recurso("r5", "20240301.json", "m5-novo")),
        "r5.json": [espelho("Min X", "20240301")]})
    c.stj()
    recursos, _ = stj_lido(c)
    assert recursos["r1"]["contagem"] == {"Antigo": {"2023": 7}}
    assert recursos["r5"]["modificado"] == "m5-novo" and recursos["r5"]["contagem"] == {"Min X": {"2024": 1}}
    assert "https://stj/r1.json" not in c.chamadas


def test_stj_erro_em_orgao_e_em_arquivo_so_avisa(tmp_path, dois_orgaos):
    c = coletor(tmp_path)
    stj_api(c, {
        "espelhos-de-acordaos-corte-especial": requests.HTTPError("500"),
        "espelhos-de-acordaos-primeira-turma": pacote(recurso("r5", "20240301.json", "m5"), recurso("r6", "20240401.json", "m6")),
        "r5.json": requests.HTTPError("502"),
        "r6.json": [espelho("Min X", "20240401")]})
    c.stj()
    assert list(stj_lido(c)[0]) == ["r6"]
    assert any("STJ corte-especial:" in a for a in c.avisos) and any("STJ primeira-turma 20240301.json:" in a for a in c.avisos)


def test_stj_prazo_esgotado_grava_o_lido_e_deixa_pendentes(tmp_path, dois_orgaos):
    c = coletor(tmp_path)
    stj_api(c, {
        "espelhos-de-acordaos-corte-especial": pacote(recurso("r1", "20230115.json", "m1"), recurso("r2", "20230215.json", "m2")),
        "r1.json": [espelho("Min X", "20230110")],
        "r2.json": [espelho("Min X", "20230210")]})
    base = c.json

    def json_(url, **k):
        if url.endswith("r2.json"):
            c._fim = 0
        return base(url, **k)

    c.json = json_
    with pytest.raises(r.PrazoEsgotado):
        c.stj()
    assert list(stj_lido(c)[0]) == ["r1"]
    assert any("1 arquivos ficaram para a próxima coleta" in a for a in c.avisos)


def test_legado_ida_e_volta(tmp_path):
    tcu = {"coletadoEm": "2026-11-03", "fonte": r.TCU_API,
           "dias": {"2025-06-19": {"Ministro B": {"Relação": 1}}, "2025-06-20": {"Ministro A": {"Relação": 1, "Acórdão": 1}}},
           "recentes": {"Ministro A": [{"numero": 11, "ano": 2025, "tipo": "Acórdão", "colegiado": "Plenário", "data": "2025-06-20", "url": "https://tcu/11"}],
                        "Ministro B": [{"numero": 9, "ano": 2025, "tipo": "Relação", "colegiado": "Plenário", "data": "2025-06-19", "url": "https://tcu/9"}]}}
    stj = {"coletadoEm": "2026-11-03", "fonte": r.STJ_URL,
           "recursos": {"r1": {"modificado": "m1", "nome": "20230115.json", "orgao": "corte-especial", "contagem": {"Min X": {"2023": 2}}},
                        "r5": {"modificado": "m5", "nome": "20240301.json", "orgao": "primeira-turma", "contagem": {}}}}
    (tmp_path / "dados" / "tribunais").mkdir(parents=True)
    (tmp_path / "dados" / "tribunais" / "relatorias_tcu.json").write_text(json.dumps(tcu), encoding="utf-8")
    (tmp_path / "dados" / "tribunais" / "relatorias_stj.json").write_text(json.dumps(stj), encoding="utf-8")
    registros = list(legado.migrar(tmp_path / "dados"))
    assert all(isinstance(x, MinistroTribunal) for x in registros)
    assert Armazem(tmp_path / "base").gravar(legado.PASTA, registros) == len(registros)
    legado.exportar(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "tribunais" / "relatorias_tcu.json").read_text(encoding="utf-8")) == tcu
    assert json.loads((tmp_path / "saida" / "tribunais" / "relatorias_stj.json").read_text(encoding="utf-8")) == stj
