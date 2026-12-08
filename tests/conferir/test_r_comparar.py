import json

import pytest

from conferir import comparar
from gerar import fatias


def montar(raiz, total=10.0, itens=(1, 2), pessoa="pes_000000000001", coletado="2026-01-01"):
    arquivos = {
        "meta.json": {"geradoEm": coletado},
        "deputado/101.json": {"coletadoEm": coletado, "total": total, "despesas": [{"id": i, "valor": 5} for i in itens]},
        "tramitacao/900.json": {"eventos": ["a"]},
        "tramitacao/901.json": {"eventos": ["b"]},
        "nucleo/pessoas.json": [{"id": pessoa, "fontes": {"camara": 101}, "ligacao": {"camara": ["cpf", "alta"]}}],
    }
    for nome, conteudo in arquivos.items():
        (raiz / nome).parent.mkdir(parents=True, exist_ok=True)
        (raiz / nome).write_text(json.dumps(conteudo), encoding="utf-8")
    return raiz


def achados(res, pasta):
    return {t: v for t, v in res["pastas"][pasta]["achados"].items() if v}


def test_iguais_a_menos_de_data_ordem_e_fatias_nao_tem_diferenca(tmp_path):
    antes = montar(tmp_path / "antes")
    depois = montar(tmp_path / "depois", total=10, itens=(2, 1), coletado="2026-02-02")
    fatias.fatiar(depois)

    res = comparar.comparar(antes, depois)

    assert comparar.total(res) == 0, comparar.markdown(res)
    assert res["pastas"]["tramitacao"]["antes"] == res["pastas"]["tramitacao"]["depois"] == 2
    assert "Sem diferenças" in comparar.markdown(res)


def test_acusa_id_sumido_valor_alterado_e_ligacao_que_mudou(tmp_path):
    antes = montar(tmp_path / "antes")
    depois = montar(tmp_path / "depois", total=10.01, itens=(1,), pessoa="pes_000000000002")
    (depois / "tramitacao" / "901.json").unlink()
    fatias.fatiar(depois)

    res = comparar.comparar(antes, depois)

    assert achados(res, "deputado") == {"id sumiu": ["101.json despesas[id=2]"], "valor numérico": ["101.json total: 10 -> 10.01"]}
    assert achados(res, "tramitacao") == {"arquivo sumiu": ["901"]}
    assert res["ligacoes"]["mudou"] == ["camara|101: pes_000000000001 -> pes_000000000002"]


def test_par_trocado_de_valores_simples_e_diferenca(tmp_path):
    achado = {t: [] for t in comparar.TIPOS}
    comparar.diferencas({"ligacao": ["cpf", "alta"]}, {"ligacao": ["alta", "cpf"]}, "x", achado)
    assert len(achado["outro valor"]) == 2


def test_main_grava_o_relatorio(tmp_path):
    antes = montar(tmp_path / "antes")
    saida = tmp_path / "rel.md"
    assert comparar.main(["--antes", str(antes), "--depois", str(antes), "--saida", str(saida)]) == 0
    assert "Sem diferenças" in saida.read_text(encoding="utf-8")


def test_pasta_sem_dados_e_erro(tmp_path):
    with pytest.raises(SystemExit):
        comparar.comparar(montar(tmp_path / "antes"), tmp_path / "nada")
