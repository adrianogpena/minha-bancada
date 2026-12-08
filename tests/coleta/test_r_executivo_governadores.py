import json
from datetime import date

import pytest

from coleta.executivo import governadores as gv
from coleta.executivo.governadores import legado
from nucleo.armazem import Armazem
from nucleo.esquemas import Proposicao

HOST = gv.ASSEMBLEIAS["PB"]
AUTORES = [{"id": 1, "nome": "Deputado X"}, {"id": 7, "nome": "Governador do Estado"}]
TIPOS = [{"id": 1, "sigla": "PL", "descricao": "Projeto de Lei"}, {"id": 2, "sigla": "REQ", "descricao": "Requerimento"}, {"id": 3, "sigla": "VET", "descricao": "Veto"}]


def materia(id_, tipo, ano, autores, numero=1):
    return {"id": id_, "tipo": tipo, "numero": numero, "ano": ano, "data_apresentacao": f"{ano}-02-01", "ementa": f" ementa {id_} ", "em_tramitacao": True,
            "texto_original": f"http://{HOST}/media/{id_}.pdf", "autores": autores}


MATERIAS = [materia(10, 1, 2026, [7]), materia(11, 1, 2026, [1]), materia(12, 3, 2026, [7, 1], numero=399), materia(13, 2, 2026, [7]),
            materia(20, 1, 2025, [7])]


class Sapl:
    def __init__(self):
        self.pedidas = []

    def __call__(self, url, params=None, **k):
        params = params or {}
        self.pedidas.append((url, dict(params)))
        if url.endswith("/base/autor/"):
            return {"results": AUTORES, "pagination": {"next_page": None}}
        if url.endswith("/tipomaterialegislativa/"):
            return {"results": TIPOS, "pagination": {"next_page": None}}
        itens = [m for m in MATERIAS if m["ano"] == params["ano"] and m["tipo"] == params["tipo"]]
        return {"results": itens, "pagination": {"next_page": None}}


def coletor(tmp_path, hoje=date(2026, 12, 1)):
    c = gv.Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    c.sapl = Sapl()
    c.json = c.sapl
    return c


def guardadas(c, ano):
    return {r.id_fonte: r for r in c.armazem.ler_modelos(c.CHAVE, Proposicao, ano)}


def test_so_projeto_veto_e_mensagem_do_governador(tmp_path):
    c = coletor(tmp_path)
    c.assembleia("PB", HOST)
    achadas = guardadas(c, 2026)
    assert sorted(achadas) == ["10", "12"] and sorted(guardadas(c, 2025)) == ["20"]
    r = achadas["12"]
    assert (r.fonte_id, r.casa, r.tipo, r.numero, r.situacao, r.data) == ("governadores.sapl_PB", "alpb", "VET", "399", "Em tramitação", "2026-02-01")
    assert r.ementa == "ementa 12" and r.detalhes["idsAutores"] == [7, 1] and r.detalhes["coletadoEm"] == "2026-12-01"
    assert r.url == f"https://{HOST}/media/12.pdf"
    assert c.estado["governo"] == {f"PB/{a}": "2026-12-01" for a in (2023, 2024, 2025, 2026)}


def test_ano_antigo_recente_nao_e_relido_e_o_corrente_sim(tmp_path):
    c = coletor(tmp_path)
    c.assembleia("PB", HOST)
    c.salvar_estado()
    c2 = coletor(tmp_path, hoje=date(2026, 12, 5))
    c2.assembleia("PB", HOST)
    anos = {p["ano"] for url, p in c2.sapl.pedidas if url.endswith("/materia/materialegislativa/")}
    assert anos == {2026}


def test_ano_antigo_e_relido_depois_de_sete_dias(tmp_path):
    c = coletor(tmp_path)
    c.assembleia("PB", HOST)
    c.salvar_estado()
    c2 = coletor(tmp_path, hoje=date(2026, 12, 9))
    c2.assembleia("PB", HOST)
    anos = {p["ano"] for url, p in c2.sapl.pedidas if url.endswith("/materia/materialegislativa/")}
    assert anos == {2023, 2024, 2025, 2026}


def test_relida_troca_so_a_propria_uf(tmp_path):
    c = coletor(tmp_path)
    c.armazem.gravar(c.CHAVE, [gv.registro("AM", gv.ASSEMBLEIAS["AM"], "99", {"tipo": "PL", "numero": 1, "ano": 2026}, 2026)])
    c.assembleia("PB", HOST)
    assert sorted(guardadas(c, 2026)) == ["10", "12", "99"]


def test_sem_autor_do_governo_falha(tmp_path):
    c = coletor(tmp_path)
    c.json = lambda url, params=None, **k: {"results": [{"id": 1, "nome": "Deputado X"}], "pagination": {"next_page": None}}
    with pytest.raises(RuntimeError):
        c.assembleia("PB", HOST)


def test_uma_etapa_por_assembleia(tmp_path):
    assert [n for n, _ in coletor(tmp_path).etapas()] == [f"governo {uf}" for uf in gv.ASSEMBLEIAS]


def test_legado_ida_e_volta(tmp_path):
    antigo = {"coletadoEm": "2026-12-01", "materias": {
        "144925": {"tipo": "VET", "tipoDescricao": "Veto", "numero": 399, "ano": 2026, "dataApresentacao": "2026-01-13", "ementa": "Veto Parcial\r\nx",
                   "situacao": "Em tramitação", "emTramitacao": True, "linkTexto": "https://sapl.al.pb.leg.br/media/a.pdf", "idsAutores": [74]},
        "144926": {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": 1, "ano": 2026, "dataApresentacao": None, "ementa": "",
                   "situacao": "Tramitação encerrada", "emTramitacao": False, "linkTexto": None, "idsAutores": []}}}
    for uf in ("PB", "AM"):
        pasta = tmp_path / "dados" / "estaduais" / uf
        pasta.mkdir(parents=True)
        (pasta / "governo_2026.json").write_text(json.dumps(antigo), encoding="utf-8")
    (tmp_path / "dados" / "estaduais" / "CE").mkdir()
    (tmp_path / "dados" / "estaduais" / "CE" / "governo_2026.json").write_text(json.dumps(antigo), encoding="utf-8")
    assert Armazem(tmp_path / "base").gravar(legado.PASTA, legado.migrar(tmp_path / "dados")) == 4
    legado.exportar(tmp_path / "base", tmp_path / "saida")
    for uf in ("PB", "AM"):
        assert json.loads((tmp_path / "saida" / "estaduais" / uf / "governo_2026.json").read_text(encoding="utf-8")) == antigo
    assert not (tmp_path / "saida" / "estaduais" / "CE").exists()
