import json
import os

from nucleo import armazem as modulo
from nucleo.armazem import Armazem
from nucleo.esquemas import Despesa, Parlamentar


def dep(id_fonte, nome="A", **kw):
    return Parlamentar(fonte_id="camara", id_fonte=id_fonte, casa="camara", nome=nome, **kw)


def desp(id_fonte, ano, valor=1.0):
    return Despesa(fonte_id="camara", id_fonte=id_fonte, casa="camara", tipo="cota", ano=ano, valor=valor)


def test_ordem_estavel_e_formato(tmp_path):
    a = Armazem(tmp_path)
    a.gravar("camara", [dep("3", "Çé"), dep("1"), dep("2")])
    arquivo = tmp_path / "camara" / "parlamentar" / "sem-ano.jsonl"
    linhas = arquivo.read_text(encoding="utf-8").splitlines()
    assert [json.loads(x)["id_fonte"] for x in linhas] == ["1", "2", "3"]
    assert "Çé" in linhas[2]
    assert "url" not in linhas[0]
    assert list(json.loads(linhas[0])) == sorted(json.loads(linhas[0]))
    antes = arquivo.read_bytes()
    a.gravar("camara", [dep("2"), dep("3", "Çé"), dep("1")])
    assert arquivo.read_bytes() == antes


def test_juncao_por_chave_o_novo_substitui(tmp_path):
    a = Armazem(tmp_path)
    a.gravar("camara", [dep("1", "Velho"), dep("2")])
    assert a.gravar("camara", [dep("1", "Novo"), dep("3")]) == 2
    lidos = {d["id_fonte"]: d["nome"] for d in a.ler("camara", "parlamentar")}
    assert lidos == {"1": "Novo", "2": "A", "3": "A"}


def test_separa_por_ano_e_entidade(tmp_path):
    a = Armazem(tmp_path)
    a.gravar("camara", [desp("1", 2023), desp("2", 2024), desp("3", 2024), dep("1")])
    assert a.anos("camara", "despesa") == [2023, 2024]
    assert [d["id_fonte"] for d in a.ler("camara", "despesa", 2024)] == ["2", "3"]
    assert [d["id_fonte"] for d in a.ler("camara", "despesa")] == ["1", "2", "3"]
    assert a.anos("camara", "nada") == []


def test_substituir_troca_o_ano_inteiro(tmp_path):
    a = Armazem(tmp_path)
    a.gravar("camara", [desp("1", 2024), desp("2", 2024), desp("9", 2023)])
    a.substituir("camara", "despesa", 2024, [desp("2", 2024, 5.0), desp("7", 2024)])
    assert [(d["id_fonte"], d["valor"]) for d in a.ler("camara", "despesa", 2024)] == [("2", 5.0), ("7", 1.0)]
    assert [d["id_fonte"] for d in a.ler("camara", "despesa", 2023)] == ["9"]
    a.substituir("camara", "despesa", 2024, [])
    assert a.anos("camara", "despesa") == [2023]


def test_escrita_atomica_nao_deixa_arquivo_pela_metade(tmp_path, monkeypatch):
    a = Armazem(tmp_path)
    a.gravar("camara", [dep("1")])
    arquivo = tmp_path / "camara" / "parlamentar" / "sem-ano.jsonl"
    antes = arquivo.read_bytes()

    def falha(origem, destino):
        raise OSError("falhou")

    monkeypatch.setattr(modulo.os, "replace", falha)
    try:
        a.gravar("camara", [dep("2")])
    except OSError:
        pass
    assert arquivo.read_bytes() == antes
    monkeypatch.undo()
    assert os.path.exists(arquivo)


def test_ida_e_volta_com_modelos(tmp_path):
    a = Armazem(tmp_path)
    originais = [dep("1", partido="PT", uf="SP"), dep("2")]
    a.gravar("camara", originais)
    assert list(a.ler_modelos("camara", Parlamentar)) == originais


def test_estado_e_versao(tmp_path):
    a = Armazem(tmp_path)
    assert a.estado("camara") == {}
    a.salvar_estado("camara", {"completaEm": "2026-12-01"})
    assert a.estado("camara") == {"completaEm": "2026-12-01"}
    assert a.versao_esquema() is None
    a.salvar_versao_esquema()
    assert a.versao_esquema() == modulo.VERSAO_ESQUEMA
    assert (tmp_path / "versao_esquema").read_text().strip() == "1"


def test_arquivo_grande_continua_em_partes(tmp_path, monkeypatch):
    monkeypatch.setattr(modulo, "LIMITE_BYTES", 1)
    a = Armazem(tmp_path)
    a.gravar("camara", [desp("1", 2024), desp("2", 2024), desp("3", 2024)])
    pasta = tmp_path / "camara" / "despesa"
    assert sorted(p.name for p in pasta.iterdir()) == ["2024.2.jsonl", "2024.3.jsonl", "2024.jsonl"]
    assert a.anos("camara", "despesa") == [2024]
    assert [d["id_fonte"] for d in a.ler("camara", "despesa")] == ["1", "2", "3"]
    a.substituir("camara", "despesa", 2024, [desp("4", 2024)])
    assert [p.name for p in pasta.iterdir()] == ["2024.jsonl"]
