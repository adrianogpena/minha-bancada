import json
import shutil
from pathlib import Path

import pytest

from acompanhar import eventos as h
from acompanhar import legado
from coleta import legado as coleta_legado
from nucleo.armazem import Armazem
from nucleo.esquemas import DiaEventos, Evento


def evento(titulo, local="BR", categoria="nova", **extra):
    return {"local": local, "categoria": categoria, "titulo": titulo, "relevancia": 2, **extra}


def dia(data, *eventos, **extra):
    contagem: dict = {}
    for e in eventos:
        contagem.setdefault(e["local"], {})[e["categoria"]] = contagem.get(e["local"], {}).get(e["categoria"], 0) + e.get("quantidade", 1)
    return {"data": data, "coletaEm": f"{data}T07:00:00-03:00", "locais": {c: c for c in contagem},
            "contagem": contagem, "cobertura": {"BR": {"nome": "Federal", "mudou": True, "itens": len(eventos), "status": "novidade"}}, "eventos": list(eventos)}


def completo():
    return dia("2026-01-02",
               evento("PL 1/2026", uf="SP", politicos=[{"codigo": "dep:1", "nome": "Ana", "pagina": "deputado.html?id=1"}], texto="Ementa", resumo="Em tramitação",
                      dataDoAto="2026-01-01", fontes=[["Ficha", "https://x/1"], ["API", "https://x/2"]]),
               evento("PL 2/2026", categoria="situacao", mudanca=["A", "B"], dataDoAtoAproximada=True, relevancia=3),
               evento("PL 2/2026", categoria="situacao", mudanca=["A", "B"], dataDoAtoAproximada=True, relevancia=3),
               evento("Lote", categoria="lote", quantidade=5, titulos=["REQ 1/2026", "REQ 2/2026"], relevancia=1),
               evento("Projeto de Lei 3/2026", local="UF:AC", uf="AC", fontes=[["Matéria", "https://sapl.al.ac.leg.br/materia/3"]]),
               evento("Eleito", local="UF:AC", categoria="eleicao", mudanca=["X", "Y"], extraDesconhecido={"a": 1}),
               ) | {"antes": "abc", "depois": "def", "coletaAnterior": "2026-01-01T07:00:00-03:00", "campoNovo": 7}


@pytest.fixture
def base(tmp_path):
    return tmp_path / "base"


def test_grava_so_acrescimo_e_o_mesmo_dia_nao_duplica(base):
    d = completo()
    assert h.gravar_dia(base, d) == 6
    assert h.gravar_dia(base, d) == 0
    assert len(list(h.ler_eventos(base))) == 6
    d2 = {**d, "eventos": [d["eventos"][0], evento("PL 9/2026")]}
    assert h.gravar_dia(base, d2) == 1
    titulos = [e.titulo for e in h.ler_eventos(base)]
    assert len(titulos) == 7 and "Lote" in titulos and "PL 9/2026" in titulos
    assert len(h.ler_dias(base)) == 1


def test_arquivo_mensal_ordenado_por_data_e_id_com_uma_linha_por_evento(base):
    h.gravar_dia(base, dia("2026-01-31", evento("B"), evento("A")))
    h.gravar_dia(base, dia("2026-02-01", evento("C")))
    h.gravar_dia(base, dia("2026-01-05", evento("D")))
    assert sorted(p.name for p in (base / "eventos").glob("*.jsonl")) == ["2026-01.jsonl", "2026-02.jsonl", "dias.jsonl"]
    linhas = [json.loads(x) for x in (base / "eventos" / "2026-01.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(linhas) == 3
    assert [(x["data"], x["id_fonte"]) for x in linhas] == sorted((x["data"], x["id_fonte"]) for x in linhas)
    assert all(x["fonte_id"] and x["tipo"] == "nova" for x in linhas)


def test_ler_eventos_por_intervalo_de_dias(base):
    for data in ("2026-01-30", "2026-01-31", "2026-02-01", "2026-03-01"):
        h.gravar_dia(base, dia(data, evento(f"PL {data}")))
    assert [e.data for e in h.ler_eventos(base, "2026-01-31", "2026-02-28")] == ["2026-01-31", "2026-02-01"]
    assert [e.data for e in h.ler_eventos(base, inicio="2026-02-01")] == ["2026-02-01", "2026-03-01"]
    assert [e.data for e in h.ler_eventos(base, fim="2026-01-30")] == ["2026-01-30"]
    assert [e.titulo for e in h.eventos_do_dia(base, "2026-03-01")] == ["PL 2026-03-01"]
    assert [x.data for x in h.ler_dias(base, "2026-02-01", "2026-02-28")] == ["2026-02-01"]


def test_evento_traz_fonte_url_tipo_data_e_pessoa(base):
    h.gravar_dia(base, completo())
    ev = {e.titulo: e for e in h.ler_eventos(base)}
    e = ev["PL 1/2026"]
    assert isinstance(e, Evento) and e.fonte_id == "camara-proposicoes" and e.tipo == "nova" and e.data == "2026-01-02" and e.ano == 2026
    assert e.url == "https://x/1" and e.pessoa == "dep:1" and e.id_fonte.startswith("evt_")
    assert ev["Projeto de Lei 3/2026"].fonte_id == "estaduais-AC" and ev["Eleito"].fonte_id == "tse" and ev["Lote"].tipo == "lote"


def test_ida_e_volta_do_dia_pelo_registro(base):
    d = completo()
    h.gravar_dia(base, d)
    eventos = h.eventos_do_dia(base, "2026-01-02")
    dia_ = h.ler_dias(base)[0]
    assert isinstance(dia_, DiaEventos)
    assert h.dia_dos_registros(eventos, dia_, "2026-01-02") == d


def test_ida_e_volta_de_dados_historico(tmp_path):
    dados = tmp_path / "dados"
    (dados / "historico").mkdir(parents=True)
    dias = [completo(), dia("2026-01-03", evento("PL 5/2026", uf="MG", local="UF:MG"))]
    for d in dias:
        (dados / "historico" / f"{d['data']}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    (dados / "historico" / "indice.json").write_text(json.dumps([h.resumo_indice(d) for d in reversed(dias)]), encoding="utf-8")
    base = tmp_path / "base"
    assert legado.importar(dados, base) == 7
    assert legado.importar(dados, base) == 0
    destino = tmp_path / "volta"
    legado.exportar(base, destino)
    for d in dias:
        assert json.loads((destino / "historico" / f"{d['data']}.json").read_text(encoding="utf-8")) == d
    assert json.loads((destino / "historico" / "indice.json").read_text(encoding="utf-8")) == json.loads((dados / "historico" / "indice.json").read_text(encoding="utf-8"))


def test_migrar_e_exportar_pelo_contrato_do_legado(tmp_path):
    dados = tmp_path / "dados"
    (dados / "historico").mkdir(parents=True)
    d = completo()
    (dados / "historico" / "2026-01-02.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    assert legado.ARQUIVOS == ["historico/**"]
    registros = list(legado.migrar(dados))
    assert sum(isinstance(r, Evento) for r in registros) == 6 and sum(isinstance(r, DiaEventos) for r in registros) == 1
    assert coleta_legado.migrar_tudo(dados, Armazem(tmp_path / "armazem"), registro={}) == {"acompanhar": 7}
    base = tmp_path / "base"
    legado.importar(dados, base)
    coleta_legado.exportar_tudo(base, tmp_path / "saida", registro={})
    assert json.loads((tmp_path / "saida" / "historico" / "2026-01-02.json").read_text(encoding="utf-8")) == d


def test_registrar_compara_duas_bases_e_nao_duplica_o_mesmo_dia(tmp_path, monkeypatch):
    def salvar(base, caminho, obj):
        arq = base / "arvore" / caminho
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(obj), encoding="utf-8")

    monkeypatch.setattr(coleta_legado, "exportar_tudo", lambda b, destino, registro=None: shutil.copytree(Path(b) / "arvore", destino, dirs_exist_ok=True))
    monkeypatch.setattr(h, "SITE_DADOS", tmp_path / "site")
    antes, depois = tmp_path / "antes", tmp_path / "depois"
    salvar(antes, "executivo.json", [{"id": 3, "tipo": "PL", "numero": 9, "ano": 2026, "ementa": "E", "situacao": "Aguardando", "dataSituacao": "2026-01-01"}])
    salvar(depois, "executivo.json", [{"id": 3, "tipo": "PL", "numero": 9, "ano": 2026, "ementa": "E", "situacao": "Sancionada", "dataSituacao": "2026-01-02"}])
    primeira = h.registrar(tmp_path / "ausente", depois, "2026-01-01", coleta_em="2026-01-01T07:00:00-03:00")
    assert primeira["eventos"] == [] and primeira["coletaEm"] == "2026-01-01T07:00:00-03:00"
    d = h.registrar(antes, depois, "2026-01-02", coleta_em="2026-01-02T07:00:00-03:00")
    assert [e["titulo"] for e in d["eventos"]] == ["PL 9/2026"] and d["coletaAnterior"] == "2026-01-01T07:00:00-03:00"
    h.registrar(antes, depois, "2026-01-02", coleta_em="2026-01-02T08:00:00-03:00")
    assert [(e.titulo, e.fonte_id, e.tipo) for e in h.ler_eventos(depois)] == [("PL 9/2026", "executivo", "situacao")]
    assert [x.data for x in h.ler_dias(depois)] == ["2026-01-01", "2026-01-02"]
