import json
from datetime import date

import pytest

from coleta import contratos
from coleta import senado as sen
from coleta.senado import legislaturas, parsers
from coleta.senado.registros import (
    CAMARA_API, CAMARA_TODOS, SENADO, SENADO_ADM, ProcessoSenado, ids_camara_do_senado, parlamentar_do_senado, proposicao_e_autoria, votacao_e_votos)
from nucleo.esquemas import Proposicao, Votacao

HOJE = date(2026, 11, 20)
AMOSTRAS = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"


def amostra(nome):
    return json.loads((AMOSTRAS / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, hoje=HOJE, **kw):
    return sen.Coletor(base=tmp_path / "base", hoje=hoje, registro={}, **kw)


def rotear(c, rotas: dict):
    """Troca `c.json`: rotas = {caminho: dict | lista | callable(**params) | Exception}; caminho sem rota levanta."""
    chamadas = []

    def falso(url, **kw):
        caminho = url
        for prefixo in (SENADO_ADM, SENADO, CAMARA_API):
            if url.startswith(prefixo):
                caminho = url[len(prefixo):]
                break
        params = kw.get("params") or {}
        chamadas.append((caminho, params))
        if caminho not in rotas:
            raise RuntimeError(f"sem rota para {caminho}")
        r = rotas[caminho]
        if isinstance(r, Exception):
            raise r
        return r(**params) if callable(r) else r

    c.json = falso
    return chamadas


def com_senadores(c, lista):
    c.substituir("parlamentar", None, [parlamentar_do_senado(s, i) for i, s in enumerate(lista)])


LISTA_SENADORES = {"ListaParlamentarEmExercicio": {"Parlamentares": {"Parlamentar": [
    {"IdentificacaoParlamentar": {"CodigoParlamentar": "5001", "NomeParlamentar": "Sena Dor", "NomeCompletoParlamentar": "Sena Dor Completo",
                                  "SiglaPartidoParlamentar": "ABC", "UfParlamentar": "PE", "UrlFotoParlamentar": "http://f", "UrlPaginaParlamentar": "http://p",
                                  "EmailParlamentar": "S@senado.leg.br", "SexoParlamentar": "Feminino"},
     "Mandato": {"DescricaoParticipacao": "Titular", "PrimeiraLegislaturaDoMandato": {"DataFim": "2027-01-31"},
                 "SegundaLegislaturaDoMandato": {"DataFim": "2031-01-31"}, "Titular": {"NomeParlamentar": "Titular X"},
                 "Exercicios": {"Exercicio": [{"DataInicio": "2019-02-01", "DataFim": "2020-01-01"}, {"DataInicio": "2021-05-05"}]}}},
    {"IdentificacaoParlamentar": {"CodigoParlamentar": "5002", "NomeParlamentar": "Outro"}, "Mandato": {"UfParlamentar": "SP"}},
]}}}


# ---------------------------------------------------------------- votos e votações

@pytest.mark.parametrize("sigla,desc,esperado", [
    ("Sim", None, "sim"), ("Não", "Não", "nao"), ("Abstenção", None, "abstencao"), ("Presidente (art. 51 RISF)", None, "art17"), ("Votou", None, "secreto"),
    ("NCom", "Não Compareceu", "ausente"), ("P-NRV", "Presente – Não registrou voto", "ausente"), ("NA", "Dispositivo não citado", "ausente"),
    ("AP", "Atividade parlamentar", "ausente"), ("LS", "Licença saúde", "ausente"), ("LP", "Licença Particular", "ausente"),
    ("LAP", "Licença paternidade ou ao adotante", "ausente"), ("MIS", "Missão da Casa no País/exterior", "ausente"),
    (None, "Voto contrário", "nao"), (None, "Voto a favor", "sim"), (None, "Licença", "ausente"), (None, "Obstrução", "obstrucao"),
    ("XX", "Presente sem voto", "ausente"), (None, "Xyz", "outro"), (None, None, "outro"),
])
def test_tipo_voto_senado(sigla, desc, esperado):
    assert parsers.tipo_voto_senado(sigla, desc) == esperado


@pytest.mark.parametrize("texto,esperado", [
    ("Aprovado", 1), ("APROVADA", 1), ("A", 1), ("Rejeitada", 0), ("Prejudicado", 0), ("R", 0), ("P", 0), ("Retirado", None), (None, None), ("", None)])
def test_resultado_senado(texto, esperado):
    assert parsers.resultado_senado(texto) == esperado


def votacao_senado(**extra):
    base = {
        "codigoSessaoVotacao": 7106, "dataSessao": "2026-10-14", "codigoMateria": 174386, "idProcesso": 9056435,
        "identificacao": "PEC 221/2019", "sigla": "PEC", "numero": "221", "ano": 2019, "ementa": " Altera o art. 7º ",
        "descricaoVotacao": " Votação nominal da PEC 221/2019. ", "resultadoVotacao": "A", "votacaoSecreta": "N",
        "votos": [
            {"codigoParlamentar": 5672, "siglaVotoParlamentar": "Sim", "descricaoVotoParlamentar": None},
            {"codigoParlamentar": 5982, "siglaVotoParlamentar": "Não", "descricaoVotoParlamentar": None},
            {"codigoParlamentar": 6358, "siglaVotoParlamentar": "P-NRV", "descricaoVotoParlamentar": "Presente – Não registrou voto"},
            {"codigoParlamentar": 1, "siglaVotoParlamentar": "Abstenção", "descricaoVotoParlamentar": None},
            {"siglaVotoParlamentar": "Sim"},
        ],
    }
    return {**base, **extra}


def test_normalizar_votacao_senado():
    v = parsers.normalizar_votacao_senado(votacao_senado())
    assert v["id"] == "7106" and v["data"] == "2026-10-14" and v["hora"] is None
    assert v["proposicao"] == "PEC 221/2019" and v["propId"] == 174386
    assert v["ementa"] == "Altera o art. 7º" and v["descricao"] == "Votação nominal da PEC 221/2019."
    assert v["aprovada"] == 1 and v["resultadoTexto"] == "A"
    assert v["secreta"] is False and v["totais"] is None and v["sessao"] is None and v["processo"] == 9056435
    assert v["votos"] == [["5672", "sim", "Sim|"], ["5982", "nao", "Não|"],
                          ["6358", "ausente", "P-NRV|Presente – Não registrou voto"], ["1", "abstencao", "Abstenção|"]]


def test_normalizar_votacao_senado_guarda_secreta_placar_oficial_e_sessao():
    v = parsers.normalizar_votacao_senado(votacao_senado(
        votacaoSecreta="S", totalVotosSim=40, totalVotosNao=3, totalVotosAbstencao=None, numeroSessao=113, siglaTipoSessao="DOR", sequencialVotacao=4415,
        votos=[{"codigoParlamentar": 1, "siglaVotoParlamentar": "Votou", "descricaoVotoParlamentar": "Votou"}]))
    assert v["secreta"] is True and v["totais"] == {"sim": 40, "nao": 3}
    assert v["sessao"] == {"numero": 113, "tipo": "DOR", "votacao": 4415}
    assert v["votos"] == [["1", "secreto", "Votou|Votou"]]


def test_normalizar_votacao_senado_rejeitada_sem_ementa_sem_votos_e_sem_data():
    v = parsers.normalizar_votacao_senado(votacao_senado(resultadoVotacao="R", ementa=None))
    assert v["aprovada"] == 0 and v["ementa"] is None
    assert parsers.normalizar_votacao_senado(votacao_senado(votos=[])) is None
    assert parsers.normalizar_votacao_senado(votacao_senado(votos=None)) is None
    assert parsers.normalizar_votacao_senado(votacao_senado(dataSessao=None)) is None


@pytest.mark.parametrize("autoria,nome,esperado", [
    ("Senador Alan Rick (UNIÃO/AC), Senador Flávio Arns (PSB/PR)", "Alan Rick", True),
    ("Senador Alan Rick (UNIÃO/AC), Senador Flávio Arns (PSB/PR)", "Flávio Arns", False),
    ("Senadora Damares Alves (REPUBLICANOS/DF)", "damares alves", True),
    ("Líder do PL Carlos Portinho (PL/RJ)", "Carlos Portinho", False),
    ("Câmara dos Deputados", "Alan Rick", False), (None, "Alan Rick", False), ("Senador Alan Rick (UNIÃO/AC)", None, False),
])
def test_primeiro_autor_senado(autoria, nome, esperado):
    assert parsers.primeiro_autor_senado(autoria, nome) is esperado


def processo(**extra):
    base = {"id": 9056435, "codigoMateria": 174386, "identificacao": "PEC 221/2019", "ementa": " Altera o art. 7º ", "autoria": "Senador Alan Rick (UNIÃO/AC)",
            "dataApresentacao": "2026-05-28", "situacaoAtual": "AGUARDANDO DESPACHO", "dataSituacaoAtual": "2026-06-01", "tramitando": "Sim"}
    return {**base, **extra}


def test_autoria_senado():
    assert parsers.autoria_senado(processo(), "Alan Rick") == {
        "id": "174386", "processo": 9056435, "tipo": "PEC", "numero": "221", "ano": 2019, "ementa": "Altera o art. 7º", "principal": True,
        "dataApresentacao": "2026-05-28", "situacao": "AGUARDANDO DESPACHO", "dataSituacao": "2026-06-01"}
    a = parsers.autoria_senado(processo(identificacao="R.S 1.234/2024"), "x")
    assert a["tipo"] == "R.S" and a["numero"] == "1234"


@pytest.mark.parametrize("extra", [{"identificacao": "PL 1/2018"}, {"identificacao": "sem numero"}, {"codigoMateria": None}, {"identificacao": None}])
def test_autoria_senado_descarta_o_que_o_site_nao_mostra(extra):
    assert parsers.autoria_senado(processo(**extra), "x") is None


def registro():
    return parsers.processo_senado(amostra("senado_processo_detalhe"), amostra("senado_relatoria_materia"), amostra("senado_emendas"))


def test_processo_senado_com_a_amostra_real():
    r = registro()
    assert r["apelido"] == "Ajuste fiscal" and r["tramitando"] is False
    assert r["texto"] == "38df22dd-1022-46cf-ac9d-d24f038d1d0d"
    assert r["autores"] == [["581", "Jaques Wagner", "SENADOR", "PT", "BA"]]
    assert r["outrasCasas"] == [["CD", "PLP", 299, 2026, True]]
    assert r["deliberacao"] == {"data": "2026-11-18", "tipo": "Aprovada pelo Plenário", "destino": "À Câmara dos Deputados"}
    assert r["despachos"] == [["2026-11-11", "Ao Plenário", ["PLEN"], False]]
    assert "norma" not in r
    assert r["relatorias"][0][:4] == ["4994", "Eduardo Braga", "MDB", "AM"] and r["relatorias"][0][7:9] == ["2026-11-11", "2026-11-18"]
    assert [e[0] for e in r["emendas"]] == ["1", "2"] and r["emendas"][0][6] == "531a5911-8467-42a5-9fd7-71e8c13c5edf"
    assert all(len(i) == 3 and len(i[0]) == 16 for i in r["informes"])
    assert all(d[1] not in parsers.DOCS_FORA and "/" not in d[4] for d in r["documentos"])
    assert r["situacoes"][0][2] == "AGDESP"
    assert "LEI KANDIR" in r["indexacao"] and "ALTERAÇÃO" not in r["indexacao"]


def test_processo_senado_norma_gerada_e_documento_de_outro_site():
    d = {**amostra("senado_processo_detalhe"), "normaGerada": {"codigo": 43749703, "descricao": "Decreto Legislativo nº 386 de 03/09/2026",
                                                                "dataAssinatura": "2026-09-03", "veiculoPublicacao": "DOU"}}
    d["documento"] = {**d["documento"], "url": "https://outro.exemplo/x.pdf"}
    r = parsers.processo_senado(d, [], [])
    assert r["norma"] == {"codigo": 43749703, "descricao": "Decreto Legislativo nº 386 de 03/09/2026", "data": "2026-09-03", "publicacao": "DOU"}
    assert r["texto"] == "https://outro.exemplo/x.pdf" and "relatorias" not in r and "emendas" not in r


def test_indexacao_e_orientacoes_senado():
    assert parsers.indexacao_senado(" ALTERAÇÃO ,  LEI KANDIR ,  DISTRITO FEDERAL (DF) . ALTERAÇÃO ,  LEI KANDIR ,  META FISCAL .") == [
        "LEI KANDIR", "DISTRITO FEDERAL (DF)", "META FISCAL"]
    assert parsers.indexacao_senado(None) == []
    o = parsers.orientacoes_senado(amostra("senado_orientacoes"))
    assert o[4431]["PSDB"] == "Sim" and o[4431]["PSD"] == "Não" and o[4432]["Governo"] == "Sim"
    duas = {"votacoes": [{"sequencialVotacao": 1, "orientacoesLideranca": [
        {"partido": "PT", "voto": "SIM", "dataHora": "2026-01-01T10:00:00"}, {"partido": "PT", "voto": "LIBERADO", "dataHora": "2026-01-01T09:00:00"}]}]}
    assert parsers.orientacoes_senado(duas) == {1: {"PT": "Sim"}}
    assert parsers.orientacoes_senado(None) == {}


# ---------------------------------------------------------------- senadores

def test_senadores_normaliza(tmp_path):
    c = coletor(tmp_path)
    rotear(c, {"/senador/lista/atual.json": LISTA_SENADORES})
    c.senadores()
    p = {r["id_fonte"]: r for r in c.armazem.ler("senado", "parlamentar")}
    a, b = p["5001"], p["5002"]
    assert (a["partido"], a["uf"], a["nome"], a["nome_civil"], a["email"], a["casa"], a["url"]) == (
        "ABC", "PE", "Sena Dor", "Sena Dor Completo", "s@senado.leg.br", "senado", "http://p")
    assert a["detalhes"] == {"titular": "Titular X", "exercicioDesde": "2021-05-05", "genero": "Feminino", "participacao": "Titular",
                             "fimMandato": "2031-01-31", "ordem": 0}
    assert b["uf"] == "SP" and b["detalhes"]["fimMandato"] is None and b["detalhes"]["exercicioDesde"] is None
    assert b["url"].endswith("/5002")
    assert c.senadores_guardados() == [{"id": "5001", "nome": "Sena Dor", "uf": "PE"}, {"id": "5002", "nome": "Outro", "uf": "SP"}]


def test_senadores_um_so_vem_como_dict_e_http_erro_propaga(tmp_path):
    c = coletor(tmp_path)
    unico = {"ListaParlamentarEmExercicio": {"Parlamentares": {"Parlamentar": LISTA_SENADORES["ListaParlamentarEmExercicio"]["Parlamentares"]["Parlamentar"][1]}}}
    rotear(c, {"/senador/lista/atual.json": unico})
    c.senadores()
    assert len(c.senadores_guardados()) == 1
    rotear(c, {"/senador/lista/atual.json": RuntimeError("HTTP 503")})
    with pytest.raises(RuntimeError, match="503"):
        c.senadores()
    assert len(c.senadores_guardados()) == 1


def test_etapa_sem_senadores_guardados_falha_sem_apagar(tmp_path):
    c = coletor(tmp_path)
    c.gravar([proposicao_e_autoria("1", {"id": "9", "processo": 1, "tipo": "PL", "numero": "1", "ano": 2024, "principal": True}, 0)[0]])
    with pytest.raises(RuntimeError, match="senadores vazia"):
        c.autorias()
    assert [p["id_fonte"] for p in c.armazem.ler("senado", "proposicao")] == ["9"]


# ---------------------------------------------------------------- cota e recursos

def test_ceaps_agrupa_por_senador_ordena_e_ignora_sem_codigo(tmp_path):
    c = coletor(tmp_path)
    rotear(c, {"/senadores/despesas_ceaps/2026": [
        {"codSenador": 1, "mes": 1, "tipoDespesa": "Aluguel", "valorReembolsado": 100, "fornecedor": "A", "cpfCnpj": "02.964.380/0001-00", "data": "2025-01-05"},
        {"codSenador": 1, "mes": 3, "tipoDespesa": "Passagem", "valorReembolsado": None, "fornecedor": "B", "data": "2025-03-05"},
        {"codSenador": None, "valorReembolsado": 5}]})
    c.ceaps()
    itens = sorted(c.armazem.ler("senado", "despesa", 2026), key=lambda d: d["detalhes"]["ordem"])
    assert [d["data"] for d in itens] == ["2025-03-05", "2025-01-05"]
    assert {d["parlamentar"] for d in itens} == {"1"} and itens[0]["valor"] == 0
    assert itens[1].get("documento") == "02964380000100" and "documento" not in itens[0] and itens[0]["tipo"] == "cota"


def test_ceaps_resposta_vazia_mantem_o_que_havia(tmp_path):
    c = coletor(tmp_path)
    rotear(c, {"/senadores/despesas_ceaps/2026": [{"codSenador": 1, "mes": 1, "tipoDespesa": "A", "valorReembolsado": 1, "data": "2026-01-02"}]})
    c.ceaps()
    rotear(c, {"/senadores/despesas_ceaps/2026": []})
    c.ceaps()
    assert len(list(c.armazem.ler("senado", "despesa", 2026))) == 1 and c.avisos


def test_recursos_liga_escritorio_por_nome_e_uf_e_ignora_zerados(tmp_path):
    c = coletor(tmp_path)
    com_senadores(c, [{"id": "7", "nome": "João Álvares", "uf": "AC"}])
    recursos = {"data": [{"gastosNaoInclusos": {"despesas": [{"recurso": "Correios", "valor": 10}, {"recurso": "Material", "valor": 0}], "totalValor": 10},
                         "beneficios": [{"beneficio": "Imóvel Funcional", "utilizacao": "Utilizou"}], "pessoal": [{"local": "Gabinete", "quantidade": 3}]}]}
    escritorios = {"data": [{"parlamentar": {"nome": "JOAO ALVARES", "estado": "AC"}, "setor": {"nome": "Escritório 1", "endereco": "Rua A", "telefone": None}},
                            {"parlamentar": {"nome": "JOAO ALVARES", "estado": "SP"}, "setor": {"endereco": "Rua B"}}]}
    rotear(c, {"/senadores/7/recursos-utilizados": recursos, "/senadores/escritorios-apoio": escritorios})
    c.recursos()
    [r] = list(c.armazem.ler("senado", "recursos_senador", 2026))
    assert r["recursos"]["foraCota"] == [["Correios", 10]] and r["recursos"]["pessoal"] == [["Gabinete", 3]]
    assert r["escritorios"] == [{"nome": "Escritório 1", "endereco": "Rua A"}]


def test_aposentados_e_ficha_e_atividade(tmp_path):
    c = coletor(tmp_path)
    rotear(c, {"/senadores/aposentados": [{"nome": " Ex Um ", "tipo": "EX-SENADOR IPC", "dataInicial": "1983-02-01", "remuneracao": "30.416,22"},
                                          {"nome": "", "tipo": "x"}]})
    c.aposentados()
    [a] = list(c.armazem.ler("senado", "aposentado"))
    assert (a["nome"], a["valor"], a["inicio"], a["coletado_em"]) == ("Ex Um", 30416.22, "1983-02-01", "2026-11-20")
    rotear(c, {"/senadores/aposentados": []})
    with pytest.raises(RuntimeError, match="aposentados vazia"):
        c.aposentados()

    com_senadores(c, [{"id": "1", "nome": "A", "uf": "AC"}, {"id": "2", "nome": "B", "uf": "SP"}])
    comissoes = {"MembroComissaoParlamentar": {"Parlamentar": {"MembroComissoes": {"Comissao": {
        "IdentificacaoComissao": {"CodigoComissao": "1", "SiglaComissao": "CAE"}, "DescricaoParticipacao": "Titular", "DataInicio": "2025-03-01"}}}}}
    rotear(c, {"/senador/1/comissoes.json": comissoes, "/senador/1/mandatos.json": {}, "/senador/2/comissoes.json": RuntimeError("HTTP 503"),
               "/senador/2/mandatos.json": {}})
    c.ficha()
    assert [f["parlamentar"] for f in c.armazem.ler("senado", "ficha")] == ["1"] and c.avisos
    rotear(c, {"/senador/1/comissoes.json": RuntimeError("fora"), "/senador/1/mandatos.json": {}, "/senador/2/comissoes.json": {}, "/senador/2/mandatos.json": {}})
    c.ficha()
    fichas = {f["parlamentar"]: f for f in c.armazem.ler("senado", "ficha")}
    assert sorted(fichas) == ["1", "2"] and fichas["1"]["comissoes"][0]["sigla"] == "CAE"   # o que falhou fica como estava


def test_atividade_cada_fonte_falha_sozinha_e_mantem_o_anterior(tmp_path):
    c = coletor(tmp_path, hoje=date(2026, 3, 1))
    com_senadores(c, [{"id": "1", "nome": "A", "uf": "AC"}])
    cargos = {"CargoParlamentar": {"Parlamentar": {"Cargos": {"Cargo": {"IdentificacaoComissao": {"SiglaComissao": "CCJ", "NomeComissao": "Constituição"},
                                                                          "DescricaoCargo": "Presidente", "DataInicio": "2025-03-01"}}}}}
    base = {"/composicao/lideranca": [{"casa": "SF", "codigoParlamentar": 1, "descricaoTipoLideranca": "Líder", "siglaPartidoFiliacao": "ABC"}],
            "/processo/relatoria": [], "/senador/1/licencas.json": {}, "/senador/1/apartes.json": {}}
    base["/senador/1/discursos.json"] = {}
    rotear(c, {**base, "/senador/1/cargos.json": cargos})
    c.atividade()
    [r] = list(c.armazem.ler("senado", "atividade"))
    assert r["atividade"]["cargos"][0]["cargo"] == "Presidente" and r["atividade"]["liderancas"][0]["cargo"] == "Líder"
    rotear(c, {**base, "/senador/1/cargos.json": RuntimeError("HTTP 500"), "/composicao/lideranca": RuntimeError("HTTP 500")})
    c.atividade()
    [r] = list(c.armazem.ler("senado", "atividade"))
    assert r["atividade"]["cargos"][0]["cargo"] == "Presidente" and r["atividade"]["liderancas"][0]["cargo"] == "Líder" and c.avisos


# ---------------------------------------------------------------- votações guardadas

def votacao_s(codigo, data, voto="Sim", **extra):
    return {"codigoSessaoVotacao": codigo, "dataSessao": data, "identificacao": "PL 1/2025", "codigoMateria": 10, "resultadoVotacao": "A",
            "votos": [{"codigoParlamentar": 1, "siglaVotoParlamentar": voto, "descricaoVotoParlamentar": None}], **extra}


@pytest.fixture
def desde_2026(monkeypatch):
    monkeypatch.setattr(sen, "ANO_INICIAL", 2026)


def test_votacoes_consulta_o_endpoint_por_datas_e_grava_votos(tmp_path, desde_2026):
    c = coletor(tmp_path)
    chamadas = rotear(c, {"/votacao": [votacao_s(1, "2026-01-10"), {"semVotos": True}]})
    c.votacoes()
    assert chamadas == [("/votacao", {"dataInicio": "2026-01-01", "dataFim": "2026-11-20"})]
    [v] = list(c.armazem.ler("senado", "votacao", 2026))
    assert v["id_fonte"] == "1" and v["data"] == "2026-01-10" and v["detalhes"]["propId"] == 10
    [x] = list(c.armazem.ler("senado", "voto", 2026))
    assert (x["votacao"], x["parlamentar"], x["voto"], x["detalhes"]) == ("1", "1", "sim", {"rotulo": "Sim|", "ordem": 0})


def test_votacoes_so_guarda_as_do_proprio_ano_e_preserva_o_guardado(tmp_path, desde_2026):
    c = coletor(tmp_path)
    antiga, votos = votacao_e_votos(parsers.normalizar_votacao_senado(votacao_s(0, "2026-01-01")))
    c.gravar([antiga, *votos])
    rotear(c, {"/votacao": [votacao_s(1, "2026-02-01"), votacao_s(2, "2025-12-31")]})
    c.votacoes()
    assert sorted(v["id_fonte"] for v in c.armazem.ler("senado", "votacao", 2026)) == ["0", "1"]
    assert sorted(v["parlamentar"] + v["votacao"] for v in c.armazem.ler("senado", "voto", 2026)) == ["10", "11"]


def test_votacoes_releitura_troca_os_votos_da_votacao_e_mantem_a_orientacao(tmp_path, desde_2026):
    c = coletor(tmp_path)
    rotear(c, {"/votacao": [votacao_s(1, "2026-02-01", sequencialVotacao=5)]})
    c.votacoes()
    [v] = list(c.armazem.ler_modelos("senado", Votacao, 2026))
    v.detalhes = {**v.detalhes, "orientacoes": {"PT": "Sim"}}
    c.gravar([v])
    rotear(c, {"/votacao": [votacao_s(1, "2026-02-01", voto="Não", sequencialVotacao=5)]})
    c.votacoes()
    [v] = list(c.armazem.ler("senado", "votacao", 2026))
    assert v["detalhes"]["orientacoes"] == {"PT": "Sim"}
    assert [x["voto"] for x in c.armazem.ler("senado", "voto", 2026)] == ["nao"]


def test_votacoes_reclassifica_o_que_ja_estava_guardado(tmp_path, desde_2026):
    c = coletor(tmp_path)
    votacao, votos = votacao_e_votos({"id": "0", "data": "2026-01-01", "votos": [["1", "nao", "P-NRV|Presente – Não registrou voto"]]})
    c.gravar([votacao, *votos])
    rotear(c, {"/votacao": []})
    c.votacoes()
    assert [x["voto"] for x in c.armazem.ler("senado", "voto", 2026)] == ["ausente"]


def test_votacoes_sem_resultado_ou_com_erro_avisam_sem_derrubar(tmp_path, desde_2026):
    c = coletor(tmp_path)
    rotear(c, {"/votacao": []})
    c.votacoes()
    assert any("2026" in a for a in c.avisos)
    rotear(c, {"/votacao": RuntimeError("HTTP 502")})
    c.votacoes()
    assert any("502" in a for a in c.avisos) and not c.armazem.caminho("senado", "votacao", 2026).exists()


def test_votacoes_incremental_so_le_o_ano_recente_e_a_completa_le_tudo(tmp_path, monkeypatch):
    monkeypatch.setattr(sen, "ANO_INICIAL", 2023)
    c = coletor(tmp_path)
    c.estado["completaEm"] = "2026-11-15"
    c.completa = False
    for ano in (2023, 2024, 2025, 2026):
        v, votos = votacao_e_votos({"id": str(ano), "data": f"{ano}-03-01", "votos": [["1", "sim", "Sim|"]]})
        c.gravar([v, *votos])
    chamadas = rotear(c, {"/votacao": lambda **p: [votacao_s(int(p["dataInicio"][:4]) * 10, p["dataInicio"][:4] + "-04-01")]})
    c.votacoes()
    assert [p["dataInicio"][:4] for _, p in chamadas] == ["2025", "2026"]
    outro = coletor(tmp_path, hoje=date(2026, 12, 20))
    assert outro.completa is True
    chamadas = rotear(outro, {"/votacao": lambda **p: [votacao_s(int(p["dataInicio"][:4]) * 10, p["dataInicio"][:4] + "-04-01")]})
    outro.votacoes()
    assert [p["dataInicio"][:4] for _, p in chamadas] == ["2023", "2024", "2025", "2026"]
    assert outro.estado["completaEm"] == "2026-12-20" and outro.completa is False


def test_orientacoes_grava_e_deixa_dia_recente_sem_orientacao_para_depois(tmp_path):
    c = coletor(tmp_path)
    novos = []
    for sid, data, seq, extra in (("7117", "2026-11-18", 4431, {}), ("7200", "2026-11-19", 9999, {}), ("7000", "2026-10-01", 1, {}), ("6000", "2026-09-01", 2, {"orientacoes": {}})):
        v, _ = votacao_e_votos({"id": sid, "data": data, "sessao": {"votacao": seq}, "votos": [["1", "sim", "Sim|"]], **extra}, extra.get("orientacoes"))
        novos.append(v)
    c.gravar(novos)
    dias = []
    rotear(c, {f"/plenario/votacao/orientacaoBancada/{d}": (lambda d=d, **p: dias.append(d) or amostra("senado_orientacoes")) for d in ("20261001", "20261118", "20261119", "20260901")})
    c.orientacoes()
    assert sorted(dias) == ["20261001", "20261118", "20261119"]
    v = {r["id_fonte"]: r["detalhes"] for r in c.armazem.ler("senado", "votacao", 2026)}
    assert v["7117"]["orientacoes"]["PSDB"] == "Sim" and "orientacoes" not in v["7200"] and v["7000"]["orientacoes"] == {}


# ---------------------------------------------------------------- autorias e detalhe das matérias

def processo_s(cod, identificacao, **extra):
    return {"id": cod * 10, "codigoMateria": cod, "identificacao": identificacao, "ementa": f" Ementa {cod} ", "autoria": "Senador Sena Dor (ABC/PE), Senador Outro (XYZ/SP)",
            "dataApresentacao": "2024-03-04", "situacaoAtual": "ARQUIVADA", "dataSituacaoAtual": "2025-01-02", "tramitando": "Não", **extra}


def test_autorias_com_situacao_das_materias(tmp_path):
    c = coletor(tmp_path)
    com_senadores(c, [{"id": "5001", "nome": "Sena Dor", "uf": "PE"}])
    chamadas = rotear(c, {"/processo": [processo_s(111, "PL 10/2024"), processo_s(112, "REQ 5/2025", autoria="Senador Outro (XYZ/SP), Senador Sena Dor (ABC/PE)"),
                                        processo_s(113, "PL 1/2018"), processo_s(114, "PL 3/2025", situacaoAtual="AGUARDANDO DESPACHO", dataSituacaoAtual="2025-06-01")]})
    c.autorias()
    assert chamadas == [("/processo", {"codigoParlamentarAutor": "5001"})]
    autorias = sorted(c.armazem.ler("senado", "autoria"), key=lambda a: a["detalhes"]["ordem"])
    assert [a["proposicao"] for a in autorias] == ["112", "114", "111"]
    assert [a["principal"] for a in autorias] == [False, True, True] and autorias[2]["total_autores"] == 2
    materias = {p["id_fonte"]: p for p in c.armazem.ler("senado", "proposicao")}
    assert sorted(materias) == ["111", "112", "114"] and materias["111"]["ementa"] == "Ementa 111" and materias["111"]["situacao"] == "ARQUIVADA"
    assert materias["111"]["detalhes"] == {"processo": 1110, "dataSituacao": "2025-01-02"} and materias["114"]["situacao"] == "AGUARDANDO DESPACHO"


def test_autorias_coautoria_vira_uma_materia_so_e_falha_individual_nao_apaga(tmp_path):
    c = coletor(tmp_path)
    com_senadores(c, [{"id": "1", "nome": "A", "uf": "AC"}, {"id": "2", "nome": "B", "uf": "SP"}])
    rotear(c, {"/processo": [processo_s(111, "PL 10/2024")]})
    c.autorias()
    assert len(list(c.armazem.ler("senado", "proposicao"))) == 1 and len(list(c.armazem.ler("senado", "autoria"))) == 2
    c.gravar([Proposicao(fonte_id="senado.senado_processos", id_fonte="999", casa="senado", tipo="PL", numero="1", ano=2024, situacao="APROVADA",
                         detalhes={"processo": 1})])

    def por_senador(**p):
        if p["codigoParlamentarAutor"] == "1":
            raise RuntimeError("HTTP 503")
        return [processo_s(111, "PL 10/2024"), processo_s(112, "PL 11/2024")]

    rotear(c, {"/processo": por_senador})
    c.autorias()
    assert sorted(p["id_fonte"] for p in c.armazem.ler("senado", "proposicao")) == ["111", "112", "999"] and c.avisos
    assert sorted(a["id_fonte"] for a in c.armazem.ler("senado", "autoria")) == ["1|111", "2|111", "2|112"]
    rotear(c, {"/processo": [processo_s(111, "PL 10/2024")]})
    c.autorias()
    assert sorted(p["id_fonte"] for p in c.armazem.ler("senado", "proposicao")) == ["111"]


def test_autorias_de_ex_senador_saem_com_as_materias(tmp_path):
    c = coletor(tmp_path)
    com_senadores(c, [{"id": "1", "nome": "A", "uf": "AC"}, {"id": "2", "nome": "B", "uf": "SP"}])
    rotear(c, {"/processo": [processo_s(111, "PL 10/2024")]})
    c.autorias()
    com_senadores(c, [{"id": "2", "nome": "B", "uf": "SP"}])
    c.autorias()
    assert sorted(a["id_fonte"] for a in c.armazem.ler("senado", "autoria")) == ["2|111"]
    assert sorted(p["id_fonte"] for p in c.armazem.ler("senado", "proposicao")) == ["111"]


def com_materia(c, atualizado):
    proposicao, autoria = proposicao_e_autoria("581", {"id": "176328", "processo": 9127383, "tipo": "PLP", "numero": "299", "ano": 2026, "atualizadoEm": atualizado,
                                                      "principal": True}, 0)
    req, _ = proposicao_e_autoria("581", {"id": "9", "processo": 1, "tipo": "REQ", "numero": "1", "ano": 2026}, 1)
    c.gravar([proposicao, autoria, req])


def test_processos_incremental_e_id_da_camara(tmp_path):
    c = coletor(tmp_path)
    senado, camara = [], []
    rotas = {"/processo/9127383": amostra("senado_processo_detalhe"), "/processo/relatoria": amostra("senado_relatoria_materia"),
             "/processo/emenda": amostra("senado_emendas"), "/proposicoes": lambda **p: camara.append(p) or {"dados": [{"id": 2655570}]}}

    def rodar():
        senado.clear()
        chamadas = rotear(c, rotas)
        c.processos()
        senado.extend(ch for ch in chamadas if ch[0].startswith("/processo"))

    com_materia(c, "2026-11-19T18:15:33.79")
    rodar()
    [r] = list(c.armazem.ler_modelos("senado", ProcessoSenado, 2026))
    assert r.id_fonte == "176328" and r.camara == "2655570" and r.camara_numero == "PLP 299/2026" and r.processo == 9127383
    assert r.consultado_em == "2026-11-20" and r.detalhe["apelido"] == "Ajuste fiscal"
    assert len(senado) == 3 and camara == [{"siglaTipo": "PLP", "numero": 299, "ano": 2026}]
    assert ids_camara_do_senado(c.armazem) == {"2655570"}

    rodar()
    assert senado == []

    com_materia(c, "2026-11-20T08:00:00")
    rodar()
    assert len(senado) == 3 and len(camara) == 1
    assert next(c.armazem.ler("senado", "processo", 2026))["atualizado_em"] == "2026-11-20T08:00:00"


def test_processos_sem_marca_relê_depois_de_sete_dias_enquanto_tramita(tmp_path):
    c = coletor(tmp_path)
    proposicao, _ = proposicao_e_autoria("581", {"id": "176328", "processo": 9127383, "tipo": "PLP", "numero": "299", "ano": 2026, "principal": True}, 0)
    c.gravar([proposicao])
    detalhe = {**amostra("senado_processo_detalhe"), "tramitando": "Sim"}
    chamadas = rotear(c, {"/processo/9127383": detalhe, "/processo/relatoria": [], "/processo/emenda": [], "/proposicoes": {"dados": []}})
    c.processos()
    n = len(chamadas)
    c.processos()
    assert len(chamadas) == n
    depois = coletor(tmp_path, hoje=date(2026, 11, 28))
    chamadas = rotear(depois, {"/processo/9127383": detalhe, "/processo/relatoria": [], "/processo/emenda": [], "/proposicoes": {"dados": []}})
    depois.processos()
    assert [ch[0] for ch in chamadas][0] == "/processo/9127383"


def test_processos_sem_autorias_falha(tmp_path):
    with pytest.raises(RuntimeError, match="sem autorias"):
        coletor(tmp_path).processos()


# ---------------------------------------------------------------- prazo, estado e contrato

def test_prazo_esgotado_guarda_o_estado_e_encerra(tmp_path):
    c = coletor(tmp_path, prazo_min=-1)
    assert c.rodar() == 0
    estado = c.armazem.estado("senado")
    assert estado["etapas_falhas"] == ["senadores"] and any("prazo esgotado" in a for a in estado["avisos"])


def test_etapa_que_falha_nao_derruba_as_outras(tmp_path):
    c = coletor(tmp_path)
    rotear(c, {"/senador/lista/atual.json": RuntimeError("HTTP 503")})
    chamadas = []
    c.etapas = lambda: [("senadores", c.senadores), ("outra", lambda: chamadas.append(1))]
    c.rodar()
    assert chamadas == [1] and c.armazem.estado("senado")["etapas_falhas"] == ["senadores"]


@pytest.mark.parametrize("contrato", sen.Coletor.CONTRATOS, ids=lambda c: c["nome"])
def test_contrato_tem_amostra_com_os_campos_usados(contrato):
    arquivo = AMOSTRAS / f"{contrato['nome']}.json"
    if not arquivo.exists():
        pytest.skip("amostra ainda não gravada (MB_GRAVAR_AMOSTRAS=1)")
    forma = contratos._contrato_apis().forma(json.loads(arquivo.read_text(encoding="utf-8"))["amostra"])
    falhas, _ = contratos.comparar(forma, forma, contrato["usados"])
    assert falhas == []


# ---------------------------------------------------------------- legislaturas

def fontes_legislaturas(c, pedidos, senadores=("5",)):
    linha = {"id": 7, "nome": "Ana Souza", "siglaUf": "SP"}
    mandato = {"UfParlamentar": "BA", "PrimeiraLegislaturaDoMandato": {"NumeroLegislatura": "55"}, "SegundaLegislaturaDoMandato": {"NumeroLegislatura": "56"}}
    lista = {"ListaParlamentarLegislatura": {"Parlamentares": {"Parlamentar": [
        {"IdentificacaoParlamentar": {"CodigoParlamentar": s, "NomeParlamentar": "Beto", "NomeCompletoParlamentar": "Beto Lima"}, "Mandatos": {"Mandato": mandato}}
        for s in senadores]}}}
    detalhe = {"DetalheParlamentar": {"Parlamentar": {"DadosBasicosParlamentar": {"DataNascimento": "1956-09-04"}}}}
    todos = {"dados": [{"uri": f"{CAMARA_API}/deputados/7", "nome": "ANA SOUZA", "nomeCivil": "Ana Maria Souza", "dataNascimento": "1970-01-02"}]}
    rotas = {"/deputados": lambda **p: pedidos.append(("deputados", p["idLegislatura"])) or {"dados": [linha, linha]}, CAMARA_TODOS: lambda **p: pedidos.append(("todos", None)) or todos,
             "/senador/lista/legislatura/55/57": lista}
    rotas.update({f"/senador/{s}": (lambda s=s, **p: pedidos.append(("nascimento", s)) or detalhe) for s in ("5", "6")})
    rotear(c, rotas)


def test_legislaturas_junta_as_casas_e_depois_le_so_o_novo(tmp_path):
    c = coletor(tmp_path, hoje=date(2026, 12, 1))
    pedidos = []
    fontes_legislaturas(c, pedidos)
    saida = legislaturas.coletar(c)
    assert saida["camara"] == [{"id": "7", "nomeCivil": "Ana Maria Souza", "nascimento": "1970-01-02", "nomes": ["ANA SOUZA", "Ana Souza"],
                                "vinculos": [["SP", 55], ["SP", 56], ["SP", 57]]}]
    assert saida["encerradas"] == [55, 56]
    assert saida["senado"] == [{"id": "5", "nomeCivil": "Beto Lima", "nascimento": "1956-09-04", "nomes": ["Beto"], "vinculos": [["BA", 55], ["BA", 56]]}]

    outro = coletor(tmp_path, hoje=date(2026, 12, 2))
    pedidos.clear()
    fontes_legislaturas(outro, pedidos, ("5", "6"))
    de_novo = legislaturas.coletar(outro)
    assert de_novo["camara"] == saida["camara"] and de_novo["coletadoEm"] == "2026-12-02"
    assert [p for p in pedidos if p[0] == "deputados"] == [("deputados", 57)] and not [p for p in pedidos if p[0] == "todos"]
    assert [p for p in pedidos if p[0] == "nascimento"] == [("nascimento", "6")]


def test_legislaturas_falha_de_uma_casa_vira_aviso_e_mantem_a_outra(tmp_path):
    c = coletor(tmp_path, hoje=date(2026, 12, 1))
    fontes_legislaturas(c, [])
    legislaturas.coletar(c)
    outro = coletor(tmp_path, hoje=date(2026, 12, 2))
    rotear(outro, {"/deputados": RuntimeError("HTTP 500"), "/senador/lista/legislatura/55/57": RuntimeError("HTTP 500")})
    saida = legislaturas.coletar(outro)
    assert len(outro.avisos) == 2 and saida["camara"] and saida["senado"] and saida["coletadoEm"] == "2026-12-01"
