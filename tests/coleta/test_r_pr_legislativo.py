import io
import json
import zipfile
from datetime import date

import pytest

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais.pr import Coletor, comum, legislativo as leg
from nucleo import fontes
from nucleo.armazem import Armazem

HOJE = date(2026, 10, 31)
AMOSTRAS = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"

DEPUTADOS = [
    {"id": "alexandre-curi", "nome": "ALEXANDRE CURI", "nomeCivil": "ALEXANDRE MARANHAO KHURY", "partido": "REP"},
    {"id": "ana-julia", "nome": "ANA JÚLIA", "nomeCivil": None, "partido": "PT"},
    {"id": "doutor-antenor", "nome": "DOUTOR ANTENOR", "nomeCivil": None, "partido": "PT"},
    {"id": "luis-raimundo-corti", "nome": "LUIS CORTI", "nomeCivil": None, "partido": "PSD"},
    {"id": "pedro-paulo-bazana", "nome": "PEDRO PAULO BAZANA", "nomeCivil": None, "partido": "PSD"},
    {"id": "marcia-huculak", "nome": "SECRETÁRIA MÁRCIA", "nomeCivil": None, "partido": "PSD"},
    {"id": "anibelli-neto", "nome": "ANIBELLI NETO", "nomeCivil": None, "partido": "MDB"},
]
DEPUTADOS_VOTO = [
    {"id": "arilson-maroldi-chiorato", "nome": "ARILSON CHIORATO", "nomeCivil": "ARILSON MAROLDI CHIORATO", "partido": "PT"},
    {"id": "artagao-junior", "nome": "ARTAGÃO JUNIOR", "nomeCivil": "ARTAGAO DE MATTOS LEAO JUNIOR", "partido": "PSD"},
]


class ErroHTTP(Exception):
    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.response = type("R", (), {"status_code": status})()


class Resp:
    def __init__(self, valor):
        self.content = valor if isinstance(valor, bytes) else json.dumps(valor).encode("utf-8")
        self.valor = valor

    def json(self):
        if isinstance(self.valor, bytes):
            raise ValueError("sem JSON")
        return self.valor


def amostra(nome):
    return json.loads((AMOSTRAS / f"estadual_pr_{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, rotas=(), hoje=HOJE, completa=None):
    c = Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    c.pedidos = []
    if completa is not None:
        c.completa = completa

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
    c.baixar = lambda url, **kw: achar("baixar", url, kw).content
    return c


def gravar_deputados(c, deputados=DEPUTADOS):
    c.armazem.substituir(c.CHAVE, "parlamentar", None, [leg.registro_parlamentar({**d, "foto": None, "email": None, "titular": True, "fonte": f"http://f/{d['id']}"}, n)
                                                         for n, d in enumerate(deputados)])


def lidos(c, entidade, ano=None):
    return list(Armazem(c.base).ler(comum.CHAVE, entidade, ano))


def test_coletor_junta_etapas_e_contratos():
    c = Coletor(base=None, registro={})
    assert [nome for nome, _ in c.etapas()] == ["deputados", "pautas e atas", "proposições", "normas", "votações", "presença", "diárias", "contratos e atas",
                                                  "remuneração", "gabinete", "regras do ressarcimento", "fontes vazias", "concluir"]
    assert c.CHAVE == "estaduais-pr" and c.UF == "PR" and c.RENOVAR_COMPLETA_DIAS == 14
    assert {d["nome"] for d in c.CONTRATOS} == {f"estadual_pr_{n}" for n in ("deputados", "presenca", "proposicoes", "votacoes", "pautas", "normas",
                                                                              "remuneracao", "diarias", "gabinete", "orgao")}


def test_fontes_dos_registros_existem_no_cadastro():
    ids = {f.id for f in fontes.carregar()[comum.CHAVE].fontes}
    assert {comum.F_SITE, comum.F_WEBSERVICES, comum.F_PRESENCA, comum.F_VOTACOES, comum.F_PAUTAS} <= ids


@pytest.mark.parametrize("nome", ["deputados", "presenca", "proposicoes", "votacoes", "pautas", "normas"])
def test_contratos_conferem_as_amostras(nome):
    conferir = next(d["html"] for d in Coletor.CONTRATOS if d["nome"] == f"estadual_pr_{nome}")
    assert conferir(amostra(nome)) == ([], [])


def test_parse_deputados_do_contrato():
    achados = leg.parse_deputados(amostra("deputados")["html"])
    assert achados[0]["id"] == "alexandre-curi" and achados[0]["partido"] and achados[0]["foto"].startswith("https://")
    assert achados[0]["fonte"] == "https://www.assembleia.pr.leg.br/deputados/perfil/alexandre-curi"


def test_etapa_deputados_grava_nome_civil_da_lotacao_do_gabinete(tmp_path):
    rotas = [("deputados/conheca", amostra("deputados")["html"].encode("utf-8")), ("api/remuneracao/meses", {"meses": {"8": 8, "9": 9}}),
             ("api/remuneracao", {"remuneracoes": [{"nome": "ALEXANDRE MARANHAO KHURY", "lotacao": "GAB. DEP. ALEXANDRE CURI"}, {"nome": "OUTRO", "lotacao": "GAB. DEP. FULANO"}]})]
    c = coletor(tmp_path, rotas)
    leg.deputados(c)
    pedido = next(kw for _, url, kw in c.pedidos if url.endswith("/api/remuneracao"))
    assert pedido["params"]["mes"] == 9 and pedido["params"]["t"] == comum.TIPO_REMUNERACAO
    registros = lidos(c, "parlamentar")
    assert registros[0]["id_fonte"] == "alexandre-curi" and registros[0]["nome_civil"] == "ALEXANDRE MARANHAO KHURY"
    assert registros[0]["detalhes"] == {"ordem": 0, "titular": True} and registros[0]["casa"] == "alep" and registros[0]["uf"] == "PR"
    assert [d["id"] for d in comum.deputados(c)] == [r["id_fonte"] for r in registros]


def test_etapa_deputados_lista_vazia_levanta(tmp_path):
    c = coletor(tmp_path, [("deputados/conheca", b"<html></html>")])
    with pytest.raises(RuntimeError, match="vazia"):
        leg.deputados(c)
    assert lidos(c, "parlamentar") == []


def test_presenca_conta_por_ano_e_mes(tmp_path):
    sessoes = [
        {"data": "20/10/2026", "linhas": [["PRESENTES", "JUSTIFICADOS", "AUSENTES", "TOTAL"], ["ADEMAR TRAIANO", "ANA JÚLIA DO PT ", "BAZANA", ""],
                                          ["ALEXANDRE CURI", "", "", ""], ["", "5", "1", "48"]]},
        {"data": "05/11/2026", "linhas": [["PRESENTES", "JUSTIFICADOS", "AUSENTES", "TOTAL"], ["ANA JÚLIA DO PT", "", "BAZANA", ""]]},
    ]
    contagem = leg.contar_presenca(sessoes)
    assert not {"1", "5", "48"} & set(contagem)
    assert contagem["ANA JÚLIA DO PT"] == {"2026": [1, 1, 0], "2026-10": [0, 1, 0], "2026-11": [1, 0, 0]}
    c = coletor(tmp_path)
    itens = {(i["idDeputado"], i["periodo"]): i for i in leg.itens_presenca(c, contagem, DEPUTADOS[:2] + DEPUTADOS[4:5])}
    ana = itens[("ana-julia", "2026")]
    assert (ana["presente"], ana["licenca"], ana["ausente"], ana["totalSessoes"]) == (1, 1, 0, 2)
    bazana = itens[("pedro-paulo-bazana", "2026-10")]
    assert (bazana["presente"], bazana["ausente"], bazana["totalSessoes"]) == (0, 1, 1)
    assert bazana["fonte"] == comum.PRESENCA_PAGINA


@pytest.mark.parametrize("resposta, esperado, corrigido", [(["ALEXANDRE CURI", "", ""], 1, True), (["", "5", "1"], 99, False)])
def test_presenca_sem_marca_rele_desde_o_primeiro_ano(tmp_path, resposta, esperado, corrigido):
    def sessoes(url, kw):
        return {"sessoes": [{"data": f"05/02/{kw['params']['ano']}", "linhas": [[], resposta]}]}

    c = coletor(tmp_path, [("api/presenca/ano", sessoes)], hoje=date(2026, 11, 30))
    antigos = [{"idDeputado": "alexandre-curi", "periodo": "2023", "presente": 99}]
    itens, marca = leg.presenca_atualizada(c, DEPUTADOS, {"itens": antigos})
    assert [kw["params"]["ano"] for _, _, kw in c.pedidos] == [2023, 2024, 2025, 2026] and marca is corrigido
    assert next(i["presente"] for i in itens if i["periodo"] == "2023") == esperado


def test_etapa_presenca_grava_por_ano_e_guarda_a_marca(tmp_path):
    sessoes = {"sessoes": [{"data": "05/02/2026", "linhas": [["PRESENTES", "JUSTIFICADOS", "AUSENTES"], ["ALEXANDRE CURI", "", "ANA JÚLIA"]]}]}
    c = coletor(tmp_path, [("api/presenca/ano", sessoes)])
    gravar_deputados(c)
    leg.presenca(c)
    registros = lidos(c, "presenca", 2026)
    assert {(r["id_fonte"], r["presencas"], r["ausencias"], r["sessoes"]) for r in registros} == {
        ("alexandre-curi|2026", 1, 0, 1), ("alexandre-curi|2026-02", 1, 0, 1), ("ana-julia|2026", 0, 1, 1), ("ana-julia|2026-02", 0, 1, 1)}
    assert all("mes" not in r for r in registros if r["id_fonte"].endswith("|2026"))
    assert comum.arquivo(c.armazem, "presenca", None)["detalhes"] == {"semTotais": True}


def test_materias_liga_autores_e_ignora_quem_nao_e_deputado(tmp_path):
    lista = [
        {"codigo": 10, "numero": 54, "ano": 2025, "autor": "DEPUTADA ANA JÚLIA, DEPUTADO BAZANA", "dataRecebimento": "2025-02-17T19:08:35.000+0000",
         "tipoProposicao": "PROJETO DE LEI", "ementa": "CONCEDE  O TÍTULO.", "status": "TRAMITANDO"},
        {"codigo": 11, "numero": 1, "ano": 2025, "autor": "PODER EXECUTIVO", "dataRecebimento": "2025-02-17T19:08:35.000+0000",
         "tipoProposicao": "PROJETO DE LEI", "ementa": "x", "status": "ARQUIVADA"},
        {"codigo": 12, "numero": 2, "ano": 2025, "autor": "DEPUTADO ANA JÚLIA", "dataRecebimento": None, "tipoProposicao": "INDICAÇÃO",
         "ementa": "palavra " * 100, "status": "ARQUIVADA"},
    ]
    c = coletor(tmp_path)
    achadas = leg.materias(c, lista, DEPUTADOS)
    assert sorted(achadas) == ["10", "12"]
    m = achadas["10"]
    assert m["idsDeputados"] == ["ana-julia", "pedro-paulo-bazana"] and m["tipo"] == "PRO" and m["emTramitacao"] is True
    assert m["dataApresentacao"] == "2025-02-17" and m["ementa"] == "CONCEDE O TÍTULO." and m["fonte"] == comum.PROPOSICOES_PAGINA
    assert m["autores"] == [("ana-julia", "DEPUTADA ANA JÚLIA"), ("pedro-paulo-bazana", "DEPUTADO BAZANA")]
    assert achadas["12"]["ementa"].endswith("...") and achadas["12"]["emTramitacao"] is False and achadas["12"]["dataApresentacao"] is None
    r = leg.registro_proposicao("10", m, 2025).model_dump(exclude_none=True)
    assert [a["id_fonte"] for a in r["autores"]] == ["ana-julia", "pedro-paulo-bazana"] and r["numero"] == "54" and r["ano"] == 2025
    assert leg.item_proposicao(r)["numero"] == 54 and leg.item_proposicao(r)["idsDeputados"] == ["ana-julia", "pedro-paulo-bazana"]


def webservice(lista):
    return lambda url, kw: {"sucesso": True, "lista": lista}


def test_etapa_proposicoes_le_so_o_ano_corrente_e_mantem_o_arquivo_se_vier_vazio(tmp_path):
    lista = [{"codigo": 10, "numero": 54, "ano": 2026, "autor": "DEPUTADA ANA JÚLIA", "dataRecebimento": "2026-02-17T19:08:35.000+0000",
              "tipoProposicao": "PROJETO DE LEI", "ementa": "x", "status": "TRAMITANDO"}]
    c = coletor(tmp_path, [("proposicao/filtrar", webservice(lista))])
    gravar_deputados(c)
    leg.por_ano(c, "proposições", lambda ano: leg.proposicoes(c, ano))
    assert [kw["json"] for _, _, kw in c.pedidos] == [{"ano": 2026}]
    assert [r["id_fonte"] for r in lidos(c, "proposicao", 2026)] == ["10"]
    assert comum.arquivo(c.armazem, "materias", 2026)["coletado_em"] == "2026-10-31"

    vazio = coletor(tmp_path, [("proposicao/filtrar", webservice([]))])
    leg.por_ano(vazio, "proposições", lambda ano: leg.proposicoes(vazio, ano))
    assert [r["id_fonte"] for r in lidos(vazio, "proposicao", 2026)] == ["10"]
    assert any("lista vazia" in a for a in vazio.avisos)


def test_etapa_proposicoes_ano_encerrado_nao_baixa_de_novo(tmp_path):
    c = coletor(tmp_path, [("proposicao/filtrar", webservice([]))], hoje=date(2028, 3, 1))
    gravar_deputados(c)
    c.gravar([comum.coleta_arquivo(comum.F_WEBSERVICES, "materias", 2026, "2027-01-01")])
    leg.proposicoes(c, 2026)
    assert c.pedidos == []
    leg.proposicoes(c, 2027)
    assert len(c.pedidos) == 1


def test_webservice_tenta_de_novo_so_em_erro_de_rede(tmp_path, monkeypatch):
    esperas = []
    monkeypatch.setattr(leg.time, "sleep", esperas.append)

    class ConnectionError(Exception):
        pass

    respostas = [ConnectionError("caiu"), ConnectionError("lento"), {"sucesso": True, "lista": [{"codigo": 1}]}]
    c = coletor(tmp_path, [("proposicao/filtrar", lambda url, kw: respostas.pop(0))])
    assert leg.proposicoes_do_ano(c, 2026) == [{"codigo": 1}]
    assert esperas == [15, 15] and c.pedidos[0][1] == f"{comum.API_PROPOSICOES}/proposicao/filtrar" and c.pedidos[0][2]["json"] == {"ano": 2026}

    sempre = coletor(tmp_path, [("proposicao/filtrar", lambda url, kw: ConnectionError("caiu"))])
    with pytest.raises(ConnectionError):
        leg.proposicoes_do_ano(sempre, 2026)
    erro = coletor(tmp_path, [("proposicao/filtrar", {"sucesso": False, "erro": "falhou"})])
    with pytest.raises(RuntimeError, match="proposicao/filtrar 2026: falhou"):
        leg.proposicoes_do_ano(erro, 2026)
    assert leg.proposicoes_do_ano(coletor(tmp_path, [("proposicao/filtrar", {"sucesso": True, "lista": None})]), 2026) == []
    nao_rede = coletor(tmp_path, [("proposicao/filtrar", lambda url, kw: ValueError("outro"))])
    with pytest.raises(ValueError):
        leg.proposicoes_do_ano(nao_rede, 2026)
    assert len(nao_rede.pedidos) == 1


def test_normas_so_de_deputado_ligado(tmp_path):
    lista = [
        {"codigo": 1, "numero": 23051, "ano": 2026, "data": "2026-03-19T03:00:00.000+0000", "ementa": "CONCEDE  O TÍTULO.",
         "autores": "DEPUTADO ALEXANDRE CURI, DEPUTADA ANA JÚLIA", "descricaoTipoNormaLegal": "Lei", "tipoMovimentacao": "SANCIONADO(A)"},
        {"codigo": 2, "numero": 1, "ano": 2026, "data": None, "ementa": "x", "autores": "COMISSÃO EXECUTIVA", "descricaoTipoNormaLegal": "Lei"},
    ]
    c = coletor(tmp_path, [("norma-legal/filtrar", webservice(lista))])
    gravar_deputados(c)
    achadas = leg.normas(c, lista, DEPUTADOS)
    assert list(achadas) == ["1"]
    assert achadas["1"] == {"tipo": "Lei", "numero": 23051, "ano": 2026, "data": "2026-03-19", "ementa": "CONCEDE O TÍTULO.", "situacao": "SANCIONADO(A)",
                            "idsDeputados": ["alexandre-curi", "ana-julia"], "fonte": comum.NORMAS_PAGINA}
    leg.por_ano(c, "normas", lambda ano: leg.normas_legais(c, ano))
    (r,) = lidos(c, "norma", 2026)
    assert r["numero"] == "23051" and r["tipo"] == "Lei" and r["detalhes"]["idsDeputados"] == ["alexandre-curi", "ana-julia"]
    assert leg.item_norma(r) == achadas["1"]


def test_planilha_nominal_e_ignora_outros_tipos():
    linhas = amostra("votacoes")["linhas"]
    v = leg.votacao_da_planilha(linhas)
    assert v["titulo"].endswith("/2026") and v["item"].startswith("2") and v["resultado"] and len(v["votos"]) >= 2
    assert leg.votacao_da_planilha([{**lin, "B": "SIMBÓLICA"} if lin.get("A") == "TIPO VOTAÇÃO:" else lin for lin in linhas]) is None


def zip_com(*nomes):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in nomes:
            z.writestr(n, b"x")
    return buf.getvalue()


def test_votacoes_do_zip_liga_deputado_grava_pdf_como_fonte_e_deixa_sem_par_de_fora(tmp_path, monkeypatch):
    linhas = amostra("votacoes")["linhas"]
    monkeypatch.setattr(comum, "xlsx_linhas", lambda conteudo: linhas)
    zipado = zip_com("SESSAO--ITEM-134-33638-PROJETO DE LEI.xlsx", "leiame.txt")
    pdfs = {"2": "https://storage2/item2.pdf"}
    c = coletor(tmp_path)
    votacoes, materias, sem_par = leg.votacoes_do_zip(c, zipado, "1763", "2026-10-05", pdfs, "https://storage2/s.zip", DEPUTADOS_VOTO)
    ((vid, v),) = votacoes.items()
    assert vid == leg.ids.gerar_id("vot", "alep_pr", "1763|33638") and v["idMateria"] == vid
    assert v["data"] == "2026-10-05" and v["fonte"] == "https://storage2/item2.pdf" and v["fonteZip"] == "https://storage2/s.zip"
    assert {i for i, _ in v["votos"]} <= {"arilson-maroldi-chiorato", "artagao-junior", "sem-nome"} and v["votos"]
    assert dict(v["votos"])["artagao-junior"] == "sim" and dict(v["votos"])["arilson-maroldi-chiorato"] == "não votou"
    assert sem_par and not sem_par & {"ARTAGAO DE MATTOS LEAO JUNIOR"}
    assert materias[vid]["tipo"] == "PRO" and materias[vid]["numero"] == 134 and materias[vid]["ano"] == 2026 and "turno" in materias[vid]["tipoDescricao"]
    sem_pdf = leg.votacoes_do_zip(c, zipado, "1763", "2026-10-05", {}, "https://storage2/s.zip", DEPUTADOS_VOTO)[0][vid]
    assert sem_pdf["fonte"] == "https://storage2/s.zip"


def test_aprovada_e_voto_normalizado():
    assert [comum.aprovada(x) for x in ("APROVADO", "NÃO APROVADO", "REJEITADO", "EM VOTAÇÃO", None)] == [True, False, False, None, None]
    assert [leg.voto_normalizado(x) for x in ("SIM", "NÃO", "ABSTENÇÃO", "NÃO VOTOU")] == ["sim", "não", "abstenção", "não votou"]


def test_precisa_ler_sessao():
    hoje = date(2026, 10, 31)
    assert leg.precisa_ler(None, "2026-02-01", hoje, False)
    com_zip = {"data": "2026-02-01", "zip": True, "semPar": 0}
    assert not leg.precisa_ler(com_zip, "2026-02-01", hoje, False) and not leg.precisa_ler(com_zip, "2026-02-01", hoje, True)
    assert not leg.precisa_ler({**com_zip, "semPar": 2}, "2026-02-01", hoje, False) and leg.precisa_ler({**com_zip, "semPar": 2}, "2026-02-01", hoje, True)
    assert leg.precisa_ler({"data": "2026-10-20", "zip": False}, "2026-10-20", hoje, False)
    assert not leg.precisa_ler({"data": "2026-02-01", "zip": False}, "2026-02-01", hoje, False)
    assert leg.precisa_ler({"data": "2026-02-01", "zip": False}, "2026-02-01", hoje, True)


def preparar_votacoes(monkeypatch, sessoes, zips, zip_falso):
    monkeypatch.setattr(leg, "sessoes_do_ano", lambda c, ano, completa: sessoes)
    monkeypatch.setattr(leg, "zip_da_sessao", lambda c, sid: zips[sid])
    monkeypatch.setattr(leg, "pdfs_da_sessao", lambda *a: {})
    monkeypatch.setattr(leg, "votacoes_do_zip", zip_falso)


def test_votacoes_do_ano_incremental_completa_velha_e_troca_da_sessao_relida(tmp_path, monkeypatch):
    lidas = []
    sessoes = [("1", "2026-02-10", 2, "10"), ("2", "2026-09-10", 9, "10"), ("3", "2026-10-27", 10, "27")]
    zips = {"1": "u/1.zip", "2": None, "3": "u/3.zip"}

    def zip_falso(c, conteudo, sid, data, pdfs, url, deputados):
        lidas.append(sid)
        return {f"v{sid}": {"data": data, "sessao": sid, "votos": []}}, {f"v{sid}": {"tipo": "PRO"}}, set()

    preparar_votacoes(monkeypatch, sessoes, zips, zip_falso)
    c = coletor(tmp_path, [("u/", b"zip")], completa=True)
    votos, mats, estado, completa = leg.votacoes_do_ano(c, 2026, DEPUTADOS_VOTO, {})
    assert completa and lidas == ["1", "3"] and sorted(votos) == ["v1", "v3"] and sorted(mats) == ["v1", "v3"]
    assert estado["2"]["zip"] is False and estado["1"]["zip"] is True

    lidas.clear()
    arquivo = {"sessoes": estado, "votacoes": votos, "materiasVotadas": mats}
    zips["2"], zips["3"] = "u/2.zip", "u/3.zip"
    c.completa = False
    votos, mats, estado, completa = leg.votacoes_do_ano(c, 2026, DEPUTADOS_VOTO, arquivo)
    assert not completa and lidas == [] and sorted(votos) == ["v1", "v3"]

    c.completa = True
    votos, mats, estado, completa = leg.votacoes_do_ano(c, 2026, DEPUTADOS_VOTO, arquivo)
    assert completa and lidas == ["2"] and sorted(votos) == ["v1", "v2", "v3"] and sorted(mats) == ["v1", "v2", "v3"]


def test_votacoes_do_ano_avisa_nomes_sem_par_e_guarda_sessao_sem_zip(tmp_path, monkeypatch):
    sessoes = [("1", "2026-10-20", 10, "20"), ("2", "2026-10-21", 10, "21")]
    preparar_votacoes(monkeypatch, sessoes, {"1": "u/1.zip", "2": None},
                      lambda *a: ({"v1": {"sessao": "1", "votos": []}}, {"v1": {"tipo": "PRO"}}, {"ZULU", "ALFA"}))
    c = coletor(tmp_path, [("u/1.zip", b"zip")])
    votos, mats, estado, completa = leg.votacoes_do_ano(c, 2026, DEPUTADOS_VOTO, {})
    assert estado == {"1": {"data": "2026-10-20", "zip": True, "lidoEm": "2026-10-31", "semPar": 2}, "2": {"data": "2026-10-21", "zip": False, "lidoEm": "2026-10-31"}}
    assert c.avisos == ["PR: votos de nomes sem deputado ligado (não gravados): ALFA, ZULU"] and list(votos) == ["v1"]

    arquivo = {"sessoes": {"1": {"data": "2026-10-20", "zip": True, "semPar": 1}}, "votacoes": {"velho": {"sessao": "1"}, "outro": {"sessao": "9"}},
               "materiasVotadas": {"velho": {"tipo": "X"}, "outro": {"tipo": "Y"}}}
    preparar_votacoes(monkeypatch, sessoes[:1], {"1": "u/1.zip"}, lambda *a: ({"novo": {"sessao": "1"}}, {"novo": {"tipo": "PRO"}}, set()))
    c.completa = True
    votos, mats, estado, completa = leg.votacoes_do_ano(c, 2026, DEPUTADOS_VOTO, arquivo)
    assert sorted(votos) == ["novo", "outro"] and sorted(mats) == ["novo", "outro"]


def test_sessoes_do_ano_completa_lista_todos_os_meses_e_incremental_so_os_recentes(tmp_path):
    def api(url, kw):
        mes = kw["params"].get("mes")
        if url.endswith("/meses"):
            return {"meses": {"1": 1, "9": 9, "10": 10}}
        return ["05"] if url.endswith("/datas") else [mes * 100]

    c = coletor(tmp_path, [("api/votacoes", api)])
    assert leg.sessoes_do_ano(c, 2026, True) == [("100", "2026-01-05", 1, "05"), ("900", "2026-09-05", 9, "05"), ("1000", "2026-10-05", 10, "05")]
    c.pedidos.clear()
    assert leg.sessoes_do_ano(c, 2026, False) == [("900", "2026-09-05", 9, "05"), ("1000", "2026-10-05", 10, "05")]
    assert not any(kw["params"].get("mes") == 1 for _, _, kw in c.pedidos)


def test_zip_da_sessao_trata_erro_5xx_e_corpo_sem_json(tmp_path):
    def zip_de(valor):
        return leg.zip_da_sessao(coletor(tmp_path, [("dados-abertos", lambda url, kw: valor)]), "55")

    assert zip_de({"arquivo": "https://storage2/s.zip"}) == "https://storage2/s.zip"
    assert zip_de({"arquivo": ""}) is None and zip_de(b"<html>") is None
    assert zip_de(ErroHTTP(404)) is None
    with pytest.raises(ErroHTTP):
        zip_de(ErroHTTP(503))
    c = coletor(tmp_path, [("dados-abertos", {"arquivo": None})])
    leg.zip_da_sessao(c, "55")
    assert c.pedidos[0][2]["params"] == {"sessao": "55"}


def test_pdfs_da_sessao_indexa_pelo_numero_do_item(tmp_path):
    itens = [{"item": "ITEM 2 - PL", "arquivo": "https://x/2.pdf"}, {"item": "ITEM 3", "arquivo": None}, {"item": "Mesa", "arquivo": "https://x/m.pdf"},
             {"item": None, "arquivo": "https://x/n.pdf"}]
    c = coletor(tmp_path, [("api/votacoes", itens)])
    assert leg.pdfs_da_sessao(c, 2026, 10, "05", "55") == {"2": "https://x/2.pdf"}
    assert c.pedidos[0][1] == comum.VOTACOES_API and c.pedidos[0][2]["params"] == {"ano": 2026, "mes": 10, "data": "05", "sessao": "55"}


def test_etapa_votacoes_grava_votos_estado_e_so_relê_o_que_falta(tmp_path, monkeypatch):
    linhas = amostra("votacoes")["linhas"]
    monkeypatch.setattr(comum, "xlsx_linhas", lambda conteudo: linhas)
    zipado = zip_com("SESSAO--ITEM-134-33638-PROJETO DE LEI.xlsx")

    def api(url, kw):
        if url.endswith("/meses"):
            return {"meses": {"10": 10}}
        if url.endswith("/datas"):
            return ["05"]
        if url.endswith("/sessoes"):
            return [1763]
        if "dados-abertos" in url:
            return {"arquivo": "https://storage2/s.zip"}
        return [{"item": "ITEM 2 - PL", "arquivo": "https://storage2/item2.pdf"}]

    c = coletor(tmp_path, [("storage2/s.zip", zipado), ("api/votacoes", api)], completa=True)
    gravar_deputados(c, [{**d, "email": None} for d in DEPUTADOS_VOTO])
    leg.votacoes(c)
    (v,) = lidos(c, "votacao", 2026)
    assert v["id_fonte"] == leg.ids.gerar_id("vot", "alep_pr", "1763|33638") and v["proposicao"] == v["id_fonte"] and v["detalhes"]["sessao"] == "1763"
    votos = lidos(c, "voto", 2026)
    assert votos and {x["votacao"] for x in votos} == {v["id_fonte"]} and sorted(x["detalhes"]["ordem"] for x in votos) == list(range(len(votos)))
    assert lidos(c, "estado_sessao_votacao", 2026)[0]["zip"] is True and lidos(c, "materia_votada", 2026)[0]["numero"] == 134
    assert comum.arquivo(c.armazem, "votacoes", None)["detalhes"] == {"completaEm": "2026-10-31"}

    c2 = coletor(tmp_path, [("storage2/s.zip", zipado), ("api/votacoes", api)], completa=False)
    leg.votacoes(c2)
    assert not any(url.endswith("s.zip") for _, url, _ in c2.pedidos)
    assert len(lidos(c2, "voto", 2026)) == len(votos)
    assert comum.arquivo(c2.armazem, "votacoes", None)["detalhes"] == {"completaEm": "2026-10-31"}


def test_pautas_do_contrato():
    falhas, _ = leg.conferir_pautas(amostra("pautas"))
    assert falhas == []


def test_itens_pauta_normaliza_fuso_arquivos_e_comissoes():
    ordem = {"s1": [{"id": 7, "publicado": True, "titulo": " 14ª  SESSÃO ", "data_sessao": "2026-11-03T01:30:00.000000Z", "arquivo": None,
                     "arquivos": [{"titulo": "PDF", "url": "https://x/a.pdf"}, {"titulo": "PDF", "url": "https://x/a.pdf"}, {"titulo": "sem", "url": None}]},
                    {"id": 8, "publicado": False, "titulo": "rascunho", "data_sessao": "2026-11-04T12:00:00Z", "arquivos": [{"url": "https://x/b.pdf"}]},
                    {"id": 9, "publicado": True, "titulo": "sem arquivo", "data_sessao": "2026-11-05T12:00:00Z", "arquivos": []}]}
    assert leg.itens_pauta("ordem-do-dia", ordem) == [{"id": "7", "tipo": "ordem-do-dia", "titulo": "14ª SESSÃO", "data": "2026-11-02",
                                                       "arquivos": [{"nome": "PDF", "url": "https://x/a.pdf"}]}]
    comissoes = {"s": {"Comissão X": [{"comissao": "Comissão X", "data": "2026-11-03", "nome_reuniao": "5ª Reunião",
                                      "arquivos": {"pauta": [{"titulo": "p", "url": "https://x/c.pdf"}], "ata": []}}]}}
    item = leg.itens_pauta("comissoes", comissoes)[0]
    assert item["id"] is None and item["comissao"] == "Comissão X" and item["arquivos"][0]["url"] == "https://x/c.pdf"
    assert leg.chave_pauta(item) == "comissoes|Comissão X|2026-11-03|5ª Reunião"


PAGINAS = {1: {"s": [{"id": 3, "titulo": "nova", "data_sessao": "2026-10-28T15:00:00Z", "arquivos": [{"url": "https://x/3.pdf"}]}]},
           2: {"s": [{"id": 2, "titulo": "velha", "data_sessao": "2026-02-10T15:00:00Z", "arquivos": [{"url": "https://x/2.pdf"}]}]},
           3: {"s": [{"id": 1, "titulo": "mais velha", "data_sessao": "2026-02-03T15:00:00Z", "arquivos": [{"url": "https://x/1.pdf"}]}]}}


def rotas_pautas():
    return [("ordem-do-dia/ajax", lambda url, kw: {"data": PAGINAS.get(kw["params"]["page"])}), ("/ajax", {"data": None})]


def test_pautas_do_ano_incremental_para_na_pagina_antiga(tmp_path):
    c = coletor(tmp_path, rotas_pautas())
    todas = leg.pautas_do_ano(c, 2026, {}, True)
    assert sorted(i["id"] for i in todas.values()) == ["1", "2", "3"]
    c.pedidos.clear()
    anterior = {leg.chave_pauta(i): i for i in todas.values() if i["id"] == "1"}
    inc = leg.pautas_do_ano(c, 2026, anterior, False)
    pedidas = [(url.rsplit("/", 2)[-2], kw["params"]["page"]) for _, url, kw in c.pedidos]
    assert sorted(i["id"] for i in inc.values()) == ["1", "2", "3"]
    assert ("ordem-do-dia", 3) not in pedidas and ("ordem-do-dia", 2) in pedidas


def test_etapa_pautas_grava_sessoes_e_guarda_completa_em(tmp_path, monkeypatch):
    monkeypatch.setattr(leg, "texto_do_pdf", lambda conteudo: "Projeto de Lei nº 5/2026")
    c = coletor(tmp_path, rotas_pautas() + [("https://x/", b"pdf")], completa=True)
    leg.pautas(c, 2026)
    registros = {r["id_fonte"]: r for r in lidos(c, "sessao", 2026)}
    assert sorted(registros) == ["ordem-do-dia|1", "ordem-do-dia|2", "ordem-do-dia|3"]
    r = registros["ordem-do-dia|3"]
    assert r["tipo"] == "pauta" and r["data"] == "2026-10-28" and r["url"] == "https://x/3.pdf" and r["detalhes"]["processos"][0]["numero"] == 5
    assert comum.arquivo(c.armazem, "pautas", 2026)["detalhes"] == {"completaEm": "2026-10-31"}

    c2 = coletor(tmp_path, rotas_pautas() + [("https://x/", b"pdf")], completa=False, hoje=date(2026, 11, 2))
    leg.pautas(c2, 2026)
    assert comum.arquivo(c2.armazem, "pautas", 2026)["detalhes"] == {"completaEm": "2026-10-31"}
    assert not any(m == "baixar" for m, _, _ in c2.pedidos)
    assert len(lidos(c2, "sessao", 2026)) == 3


def test_projetos_do_texto_le_os_formatos_das_pautas():
    texto = ("PAUTA DA COMISSÃO\n01 – PROJETO DE LEI 782/2026\n02 – EMENDA DE PLENARIO AO PROJETO DE \nLEI 1016/2025\n"
             "Item 1 – 2º Turno do Projeto de Lei nº 1.016/2025.\nItem 2 – Projeto de Lei Complementar n.º 14/2026\n"
             "Altera a Lei nº 19.701/2018.\n**Em Anexo:\nPL Nº 347/2025")
    assert leg.projetos_do_texto(texto) == [{"tipo": "PRO", "numero": 782, "ano": 2026}, {"tipo": "PRO", "numero": 1016, "ano": 2025},
                                            {"tipo": "PLC", "numero": 14, "ano": 2026}]
    ata = "COMISSÃO X\nAos três dias do mês de novembro reuniram-se para deliberar o Projeto de Lei nº 119/2023."
    assert leg.projetos_do_texto(ata) == []


def test_ler_processos_baixa_so_pdf_novo_de_pauta_recente(tmp_path, monkeypatch):
    def pdf(url, kw):
        return RuntimeError("HTTP 500") if "erro" in url else b"pdf"

    c = coletor(tmp_path, [("https://x/", pdf)], hoje=date(2026, 11, 9))
    monkeypatch.setattr(leg, "texto_do_pdf", lambda conteudo: "Projeto de Lei nº 5/2026")

    def item(tipo, data, *arquivos):
        return {"tipo": tipo, "data": data, "arquivos": [{"nome": n, "url": u} for n, u in arquivos]}

    itens = {"nova": item("ccj", "2026-11-03", ("Pauta", "https://x/novo.pdf"), ("RF PL 1-2025", "https://x/rf.pdf"),
                          ("SEI_1_Ata_de_Comissao", "https://x/ata.pdf"), ("DOC", "https://x/a.docx"), ("Anexo", "https://x/erro.pdf")),
             "lida": item("ordem-do-dia", "2026-11-04", ("PDF", "https://x/lido.pdf")),
             "velha": item("ccj", "2026-02-03", ("Pauta", "https://x/velho.pdf")),
             "atas": item("atas", "2026-11-04", ("Ata 1", "https://x/1.pdf"))}
    lido = {"tipo": "PRO", "numero": 9, "ano": 2025, "url": "https://x/lido.pdf"}
    anterior = {"lida": {"lidos": ["https://x/lido.pdf"], "processos": [lido]}}
    assert leg.ler_processos(c, itens, anterior) == 1
    assert [url for _, url, _ in c.pedidos] == ["https://x/novo.pdf", "https://x/erro.pdf"]
    assert itens["nova"]["lidos"] == ["https://x/novo.pdf"]
    assert itens["nova"]["processos"] == [{"tipo": "PRO", "numero": 5, "ano": 2026, "url": "https://x/novo.pdf"}]
    assert itens["lida"]["processos"] == [lido]
    assert "lidos" not in itens["velha"] and "lidos" not in itens["atas"]


def test_ano_com_erro_so_avisa_e_o_prazo_esgotado_para_a_coleta(tmp_path):
    c = coletor(tmp_path, [("proposicao/filtrar", {"sucesso": False, "erro": "falhou"})], hoje=date(2027, 2, 1))
    gravar_deputados(c)
    leg.por_ano(c, "proposições", lambda ano: leg.proposicoes(c, ano))
    assert [a[:34] for a in c.avisos] == ["PR: proposições 2026: proposicao/f", "PR: proposições 2027: proposicao/f"]

    parado = coletor(tmp_path, [("proposicao/filtrar", lambda url, kw: PrazoEsgotado("fim"))])
    gravar_deputados(parado)
    with pytest.raises(PrazoEsgotado):
        leg.por_ano(parado, "proposições", lambda ano: leg.proposicoes(parado, ano))
    parado.etapas = lambda: [("proposições", lambda: leg.por_ano(parado, "proposições", lambda ano: leg.proposicoes(parado, ano))), ("normas", lambda: None)]
    parado.rodar()
    assert any("prazo esgotado; sem rodar: normas" in a for a in parado.avisos)


def test_concluir_marca_a_completa_so_sem_avisos(tmp_path):
    c = coletor(tmp_path, completa=True)
    c.concluir()
    assert c.completa is False and c.estado["completaEm"] == "2026-10-31"
    c2 = coletor(tmp_path / "outro", completa=True)
    c2.avisar("algo falhou")
    c2.concluir()
    assert c2.completa is True and "completaEm" not in c2.estado
