import json

from gerar import calendario
from nucleo.armazem import Armazem
from nucleo.esquemas import Pauta, Votacao


def gravar(caminho, obj):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def montar(tmp_path):
    base, saida = tmp_path / "base", tmp_path / "site"
    a = Armazem(base)
    a.gravar("calendario", [
        Pauta(fonte_id="calendario.camara_eventos", id_fonte="1", url="https://camara/1", casa="camara", data="2026-12-10", hora="14:00", tipo="Sessão Deliberativa", orgao="PLEN",
              situacao="Convocada", titulo="Sessão", itens=[{"ordem": 2, "rotulo": "REQ 1/2026", "prop": 7}, {"ordem": 1, "rotulo": "PL 5/2026", "prop": 9, "relator": "Fulano"}]),
        Pauta(fonte_id="calendario.senado_agenda", id_fonte="55", url="https://senado/55", casa="senado", data="2026-12-10", hora="09:00", orgao="CCJ", situacao="Realizada",
              itens=[{"ordem": 1, "rotulo": "PL 0033/2025", "resultado": "Aprovado"}, {"ordem": 2, "rotulo": "PL 999/2025"}]),
        Pauta(fonte_id="calendario.camara_eventos", id_fonte="2", casa="camara", data="2027-01-05", orgao="CE")])
    a.gravar("senado", [Votacao(fonte_id="senado.senado_votacoes", id_fonte="77", casa="senado", data="2026-12-02", proposicao="PL 33/2025", resultado="A", detalhes={"hora": "10:00", "aprovada": 1})])
    gravar(saida / "proposicoes.json", [
        {"k": "c-9", "c": "c", "t": "PL", "n": 5, "a": 2026, "e": "Ementa do cinco"}, {"k": "s-33", "c": "s", "t": "PL", "n": "33", "a": 2025, "e": "Ementa do 33"}])
    gravar(saida / "proposicao" / "c-2026.json", {"9": {"au": [{"id": "5"}, {"id": "4", "p": 1}]}})
    gravar(saida / "proposicao" / "s-2025.json", {"33": {"au": [{"id": "88", "p": 1}]}})
    gravar(saida / "votacoes.json", [{"id": "9-1", "data": "2026-12-04", "hora": "12:43", "descricao": "Aprovada a PEC", "proposicao": "PEC 34/2024", "aprovada": 1, "placar": {"sim": 465}}])
    gravar(saida / "votacao_senado" / "77.json", {"placar": {"sim": 50, "nao": 10}})
    return base, saida


def test_grava_um_arquivo_por_mes_e_o_indice(tmp_path):
    base, saida = montar(tmp_path)
    assert calendario.salvar(base, saida) == 2
    assert json.loads((saida / "calendario" / "indice.json").read_text(encoding="utf-8")) == {"meses": ["2026-12", "2027-01"]}
    assert json.loads((saida / "calendario" / "2027-01.json").read_text(encoding="utf-8"))["eventos"][0]["o"] == "CE"


def test_item_ganha_chave_ementa_e_autores_com_principal_primeiro(tmp_path):
    base, saida = montar(tmp_path)
    mes = calendario.construir(base, saida)["2026-12"]
    camara = next(e for e in mes["eventos"] if e["c"] == "c")
    assert [i["r"] for i in camara["i"]] == ["PL 5/2026", "REQ 1/2026"]
    assert camara["i"][0] == {"r": "PL 5/2026", "o": 1, "rl": "Fulano", "k": "c-9", "e": "Ementa do cinco", "au": ["4", "5"]}
    assert camara["i"][1] == {"r": "REQ 1/2026", "o": 2}


def test_item_do_senado_liga_pelo_rotulo_sem_zeros_e_guarda_o_resultado(tmp_path):
    base, saida = montar(tmp_path)
    senado = next(e for e in calendario.construir(base, saida)["2026-12"]["eventos"] if e["c"] == "s")
    assert senado["i"][0] == {"r": "PL 0033/2025", "o": 1, "res": "Aprovado", "k": "s-33", "e": "Ementa do 33", "au": ["88"]}
    assert "k" not in senado["i"][1]


def test_votacoes_das_duas_casas_com_placar(tmp_path):
    base, saida = montar(tmp_path)
    votos = calendario.construir(base, saida)["2026-12"]["votacoes"]
    assert [(v["c"], v["d"], v["pl"], v["ok"]) for v in votos] == [("s", "2026-12-02", {"sim": 50, "nao": 10, "abstencao": 0}, 1), ("c", "2026-12-04", {"sim": 465, "nao": 0, "abstencao": 0}, 1)]


def test_sem_nada_nao_grava(tmp_path):
    assert calendario.salvar(tmp_path / "base", tmp_path / "site") == 0
    assert not (tmp_path / "site" / "calendario").exists()
