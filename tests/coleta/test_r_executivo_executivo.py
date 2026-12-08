import json
from datetime import date

import pytest

from coleta.base import RAIZ, PrazoEsgotado
from coleta.executivo import executivo as ex
from coleta.executivo.executivo import legado
from nucleo.armazem import Armazem
from nucleo.esquemas import Proposicao

FIX = RAIZ / "tests" / "fixtures" / "contratos"


@pytest.mark.parametrize("sit,esperado", [
    ("Transformado na Lei Ordinária 15421/2026", True), ("Vetado totalmente", True), ("Perdeu a Eficácia", True),
    ("Arquivada", True), ("Aguardando Sanção", False), ("", False), (None, False),
    ("Pronta para Pauta (transformada)", False),
])
def test_final(sit, esperado):
    assert ex.final(sit) is esperado


def test_desfecho_extrai_lei_e_veto_parcial():
    assert ex.desfecho([
        {"despacho": "Remeta-se", "descricaoSituacao": "Em tramitação", "dataHora": "2025-01-01T10:00"},
        {"despacho": "Transformado na Lei Ordinária 15421/2026. Vetado parcialmente.", "descricaoSituacao": "Transformado em Norma Jurídica",
         "dataHora": "2026-05-06T12:00"}]) == {"tramitacaoLida": True, "norma": "Lei Ordinária 15421/2026", "dataNorma": "2026-05-06", "veto": "parcial"}


def test_desfecho_remessa_a_sancao_razoes_do_veto_e_edicao_da_mp():
    r = ex.desfecho([
        {"despacho": "Publicação da Medida Provisória no Diário Oficial da União.", "dataHora": "2026-03-19T00:00"},
        {"despacho": "Recebido Ofício que comunica remessa de Projeto de Lei à sanção.", "dataHora": "2026-05-28T00:00"},
        {"despacho": "Transformado na Lei Ordinária 15421/2026. Vetado parcialmente. MSC-PE 499/26. Razões do veto: DOU 02/06/2026 PÁG 07 COL 01.",
         "descricaoSituacao": "Transformado em Norma Jurídica", "dataHora": "2026-06-01T12:00"}])
    assert r["dataEdicao"] == "2026-03-19" and r["remessa"] == "2026-05-28"
    assert r["razoesVeto"] == "DOU 02/06/2026 PÁG 07 COL 01" and r["mensagemVeto"] == "499/26"


def test_desfecho_emenda_constitucional_e_veto_total():
    r = ex.desfecho([{"despacho": "Transformada na Emenda Constitucional 130/2025", "dataHora": "2025-02-02T00:00"}])
    assert r["norma"] == "Emenda Constitucional 130/2025" and r["veto"] is None
    assert ex.desfecho([{"despacho": "Vetado totalmente.", "descricaoSituacao": "Aguardando Apreciação de Veto", "dataHora": "2025-02-02T00:00"}]) == \
        {"tramitacaoLida": True, "norma": None, "dataNorma": "2025-02-02", "veto": "total"}


def test_desfecho_sem_norma():
    assert ex.desfecho([{"despacho": "Aguarda", "descricaoSituacao": "Em tramitação"}]) == {"tramitacaoLida": True}


def prop_api(id_, sit, tipo="PL"):
    return {"dados": {"siglaTipo": tipo, "numero": id_, "ano": 2026, "ementa": f" ementa {id_} ", "dataApresentacao": "2026-03-01T09:00",
                      "urlInteiroTeor": "http://pdf", "statusProposicao": {"descricaoSituacao": sit, "dataHora": "2026-04-02T10:00"}}}


def coletor(tmp_path, hoje=date(2026, 12, 1)):
    return ex.Coletor(base=tmp_path / "base", hoje=hoje, registro={})


def test_detalhar(tmp_path):
    c = coletor(tmp_path)
    c.json = lambda url, **k: prop_api(5, "Aguardando Parecer")
    assert c.detalhar({"id": 5}) == {"id": 5, "tipo": "PL", "numero": 5, "ano": 2026, "ementa": "ementa 5", "dataApresentacao": "2026-03-01",
                                     "situacao": "Aguardando Parecer", "dataSituacao": "2026-04-02", "inteiroTeor": "http://pdf"}


def test_detalhar_busca_desfecho_so_quando_transformada(tmp_path):
    c = coletor(tmp_path)
    chamadas = []

    def json_(url, **k):
        chamadas.append(url)
        if url.endswith("/tramitacoes"):
            return {"dados": [{"despacho": "Transformado na Lei Ordinária 1/2026", "dataHora": "2026-05-01T00:00"}]}
        return prop_api(5, "Transformado em Norma Jurídica")

    c.json = json_
    assert c.detalhar({"id": 5})["norma"] == "Lei Ordinária 1/2026"
    assert any(u.endswith("/tramitacoes") for u in chamadas)


def preparar(c, listados, detalhes, consultados=None):
    c.todos = lambda **p: listados if p["siglaTipo"] == "PL" and p["ano"] == c.hoje.year else []

    def detalhar(p):
        if consultados is not None:
            consultados.append(p["id"])
        r = detalhes[p["id"]]
        if isinstance(r, Exception):
            raise r
        return r

    c.detalhar = detalhar


def guardado(c):
    return {r.id_fonte: ex.item(r) for r in c.armazem.ler_modelos(c.CHAVE, Proposicao)}


def test_grava_o_que_encontra(tmp_path):
    c = coletor(tmp_path)
    preparar(c, [{"id": 1}, {"id": 2}], {i: {"id": i, "tipo": "PL", "numero": i, "ano": 2026, "ementa": "e", "dataApresentacao": f"2026-0{i}-01",
                                             "situacao": "Em tramitação"} for i in (1, 2)})
    c.proposicoes()
    assert sorted(guardado(c)) == ["1", "2"] and c.contagem == {"proposicao": 2}


def test_incremental_reaproveita_finais_sem_consultar(tmp_path):
    c = coletor(tmp_path)
    c.armazem.gravar(c.CHAVE, [ex.registro({"id": 1, "dataApresentacao": "2026-01-01", "situacao": "Arquivada", "ano": 2026})])
    consultados = []
    preparar(c, [{"id": 1}, {"id": 2}], {2: {"id": 2, "dataApresentacao": "2026-02-01", "situacao": "x", "ano": 2026}}, consultados)
    c.proposicoes()
    assert consultados == [2] and sorted(guardado(c)) == ["1", "2"]


def test_transformada_sem_tramitacao_lida_e_consultada_de_novo(tmp_path):
    c = coletor(tmp_path)
    c.armazem.gravar(c.CHAVE, [ex.registro({"id": 1, "dataApresentacao": "2026-01-01", "situacao": "Transformado em Norma Jurídica", "ano": 2026})])
    consultados = []
    preparar(c, [{"id": 1}], {1: {"id": 1, "dataApresentacao": "2026-01-01", "situacao": "Transformado em Norma Jurídica", "ano": 2026, "tramitacaoLida": True}},
             consultados)
    c.proposicoes()
    assert consultados == [1] and guardado(c)["1"]["tramitacaoLida"] is True


def test_erro_de_detalhe_mantem_versao_antiga_e_vazio_nao_apaga(tmp_path):
    c = coletor(tmp_path)
    c.armazem.gravar(c.CHAVE, [ex.registro({"id": 1, "dataApresentacao": "2026-01-01", "situacao": "Em tramitação", "ano": 2026})])
    preparar(c, [{"id": 1}], {1: RuntimeError("HTTP 500")})
    c.proposicoes()
    assert guardado(c)["1"]["situacao"] == "Em tramitação" and c.avisos
    c.todos = lambda **p: (_ for _ in ()).throw(RuntimeError("API fora"))
    c.proposicoes()
    assert guardado(c)["1"]["situacao"] == "Em tramitação"


def test_prazo_esgotado_grava_o_que_leu_e_sinaliza(tmp_path):
    c = coletor(tmp_path)
    preparar(c, [{"id": 1}, {"id": 2}], {1: {"id": 1, "dataApresentacao": "2026-01-01", "situacao": "x", "ano": 2026}, 2: PrazoEsgotado("fim")})
    with pytest.raises(PrazoEsgotado):
        c.proposicoes()
    assert sorted(guardado(c)) == ["1"]


def test_amostra_real_do_contrato():
    amostra = json.loads((FIX / "camara_executivo.json").read_text(encoding="utf-8"))["amostra"]
    assert amostra["dados"][0]["id"] and ex.CONTRATOS[0]["nome"] == "camara_executivo"


ANTIGO = [
    {"id": 20, "tipo": "PL", "numero": 4952, "ano": 2026, "ementa": "Transforma", "dataApresentacao": "2026-08-10", "situacao": "Transformado em Norma Jurídica",
     "dataSituacao": "2026-10-01", "inteiroTeor": "http://pdf", "tramitacaoLida": True, "norma": "Lei Ordinária 15521/2026", "dataNorma": "2026-09-25",
     "veto": None, "remessa": "2026-09-04"},
    {"id": 30, "tipo": "MPV", "numero": 1, "ano": 2025, "ementa": "Medida", "dataApresentacao": "2025-03-01", "situacao": None, "dataSituacao": "2025-03-01",
     "inteiroTeor": None, "dataEdicao": "2025-03-02"},
    {"id": 10, "tipo": "PL", "numero": 6120, "ano": 2026, "ementa": "Outro", "dataApresentacao": "2026-12-04", "situacao": "Em tramitação",
     "dataSituacao": "2026-12-04", "inteiroTeor": "http://pdf2"}]


def test_legado_ida_e_volta(tmp_path):
    (tmp_path / "dados").mkdir()
    (tmp_path / "dados" / "executivo.json").write_text(json.dumps(ANTIGO), encoding="utf-8")
    assert Armazem(tmp_path / "base").gravar(legado.PASTA, legado.migrar(tmp_path / "dados")) == 3
    legado.exportar(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "executivo.json").read_text(encoding="utf-8")) == [ANTIGO[2], ANTIGO[0], ANTIGO[1]]
