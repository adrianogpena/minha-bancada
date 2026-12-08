import json
from datetime import date
from pathlib import Path

from coleta import contratos
from coleta.adaptadores import eloweb
from coleta.base import PrazoEsgotado
from coleta.estaduais import mt
from coleta.estaduais.mt import comum, gastos, legislativo as leg
from nucleo import identidades

HOJE = date(2026, 11, 2)
FIX = Path(contratos.SCRIPTS).parent / "tests" / "fixtures" / "contratos"

ELEITOS = [{"id": "1", "nome": "Beto Dois A Um", "nomeCivil": "Alberto Machado", "partido": "PL", "email": "beto@x.com", "foto": None, "titular": True,
            "fonte": "https://divulgacandcontas.tse.jus.br/divulga/#/candidato/2022/2040602022/MT/1"}]


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def servidor(matricula, nome, lotacao, situacao="ATIVO", cargo="DEPUTADO ESTADUAL"):
    return {"matricula": matricula, "nome": nome, "descricaoLotacao": lotacao, "situacao": situacao, "descricaoCargo": cargo}


def coletor(tmp_path, servidores=(), eleitos=ELEITOS):
    c = mt.Coletor(base=tmp_path / "base", hoje=HOJE, registro={})
    c.deputados_do_tse = lambda uf: eleitos

    def api(url, params=None, headers=None, timeout=None, **kw):
        assert url == f"{eloweb.API}/servidores" and params["cargo"] == "DEPUTADO" and headers == eloweb.cabecalhos(2026)
        return {"content": list(servidores), "last": True}

    c.json = api
    return c


def test_deputados_ativos_filtra_cargo_e_situacao():
    lista = [servidor(1, "A", "x"), servidor(2, "B", "x", situacao="EXONERADO"), servidor(3, "C", "x", cargo="ASSESSOR PARLAMENTAR")]
    assert [s["matricula"] for s in leg.deputados_ativos(lista)] == [1]


def test_deputados_ativos_do_contrato():
    assert leg.deputados_ativos(amostra("estadual_mt_servidores")["content"])
    assert leg.conferir_servidores(amostra("estadual_mt_servidores")) == ([], [])
    assert leg.conferir_servidores({"content": []}) == (["nenhum deputado ativo em /servidores?cargo=DEPUTADO"], [])
    assert "servidor sem nome" in leg.conferir_servidores({"content": [{"matricula": 1}]})[0]


def test_nome_do_gabinete():
    assert leg.nome_do_gabinete('GAB DEP FABIO TARDIN "FABINHO"') == "Fabio Tardin Fabinho"
    assert leg.nome_do_gabinete("WILSON SANTOS") == "Wilson Santos"
    assert leg.nome_do_gabinete("GAB DEP JULIO DE CAMPOS") == "Julio de Campos"


def test_montar_deputados_usa_tse_quando_o_nome_civil_casa():
    servidores = [servidor(100176, "ALBERTO MACHADO", "GAB DEP BETO DOIS A UM"), servidor(100213, "FRANCISCO GUARNIERI DE LIMA", "GAB DEP CHICO GUARNIERI")]
    a, b = leg.montar_deputados(servidores, ELEITOS)
    assert "MT" not in identidades._LOG
    assert a["nome"] == "Beto Dois A Um" and a["partido"] == "PL" and a["email"] == "beto@x.com" and a["id"] == "100176"
    assert a["nomeCivil"] == "Alberto Machado" and a["fonte"].endswith("/MT/1")
    assert b["nome"] == "Chico Guarnieri" and b["nomeCivil"] == "Francisco Guarnieri de Lima" and b["partido"] is None and b["fonte"] == comum.SERVIDORES_PAGINA


def test_etapa_deputados_grava_a_lista_e_troca_a_anterior(tmp_path):
    c = coletor(tmp_path, [servidor(100176, "ALBERTO MACHADO", "GAB DEP BETO DOIS A UM"), servidor(1, "FULANO", "x", situacao="EXONERADO")])
    leg.deputados(c)
    (p,) = list(c.armazem.ler(c.CHAVE, "parlamentar"))
    assert (p["id_fonte"], p["nome"], p["nome_civil"], p["partido"], p["casa"], p["uf"]) == ("100176", "Beto Dois A Um", "Alberto Machado", "PL", "almt", "MT")
    assert p["fonte_id"] == "estaduais-mt.mt_eloweb" and p["detalhes"] == {"titular": True, "ordem": 0}
    assert not (tmp_path / "base" / c.CHAVE / "ligacoes.json").exists()
    c.json = lambda *a, **k: {"content": [servidor(2, "OUTRO DEPUTADO", "GAB DEP OUTRO")], "last": True}
    leg.deputados(c)
    assert [r["id_fonte"] for r in c.armazem.ler(c.CHAVE, "parlamentar")] == ["2"]


def test_etapa_deputados_sem_ativo_avisa_e_nao_grava(tmp_path, capsys):
    c = coletor(tmp_path, [])
    leg.deputados(c)
    assert "nenhum deputado ativo" in capsys.readouterr().err
    assert c.avisos and not list(c.armazem.ler(c.CHAVE, "parlamentar"))


def test_etapas_e_contratos_registrados(tmp_path):
    assert [n for n, _ in coletor(tmp_path).etapas()] == ["deputados", "remuneração", "diárias", "gabinete", "contratos do órgão", "regras das diárias", "concluir"]
    assert [d["nome"] for d in mt.Coletor.CONTRATOS] == [f"estadual_mt_{x}" for x in ("servidores", "gabinete", "contratos", "publicacoes", "remuneracao", "diarias")]
    for d in mt.Coletor.CONTRATOS:
        assert d["html"](amostra(d["nome"])) == ([], []), d["nome"]


def test_rodar_isola_a_etapa_que_falha_e_para_no_prazo(tmp_path, monkeypatch):
    c = coletor(tmp_path, [servidor(100176, "ALBERTO MACHADO", "GAB DEP BETO DOIS A UM")])
    chamadas = []

    def falha(c_):
        raise RuntimeError("fora do ar")

    def prazo(c_):
        chamadas.append("diarias")
        raise PrazoEsgotado("fim")

    monkeypatch.setattr(gastos, "remuneracao", falha)
    monkeypatch.setattr(gastos, "diarias", prazo)
    c.rodar()
    estado = c.armazem.estado(c.CHAVE)
    assert chamadas == ["diarias"] and estado["etapas_falhas"] == ["remuneração", "diárias"]
    assert "estaduais-mt: remuneração: fora do ar" in estado["avisos"]
    assert any("diárias: prazo esgotado; sem rodar: gabinete" in a for a in estado["avisos"])
    assert [r["id_fonte"] for r in c.armazem.ler(c.CHAVE, "parlamentar")] == ["100176"]
    assert "completaEm" not in estado


def test_concluir_so_marca_a_completa_sem_avisos(tmp_path):
    c = coletor(tmp_path)
    assert c.completa
    c.avisos.append("falha")
    c.concluir()
    assert c.completa and "completaEm" not in c.estado
    c.avisos.clear()
    c.concluir()
    assert not c.completa and c.estado["completaEm"] == "2026-11-02"
