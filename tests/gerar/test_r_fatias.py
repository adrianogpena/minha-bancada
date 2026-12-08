import json

from gerar import fatias
from nucleo.ids import fatia


def _gravar(caminho, obj):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj), encoding="utf-8")


def test_escolher_n_potencia_de_dois():
    assert fatias.escolher_n(0) == 1
    assert fatias.escolher_n(1_000_000) == 1
    assert fatias.escolher_n(1_000_001) == 2
    assert fatias.escolher_n(5_000_000) == 8


def test_fatiar_e_ler_de_volta(tmp_path):
    ids = [f"p{i}" for i in range(40)]
    for i in ids:
        _gravar(tmp_path / "tramitacao" / f"{i}.json", {"eventos": [i]})
    for i in ("a", "b"):
        _gravar(tmp_path / "estadual" / "PA" / f"{i}.json", {"x": i})
    _gravar(tmp_path / "deputados.json", [1])

    manifesto = fatias.fatiar(tmp_path)

    assert manifesto == {"tramitacao": 1, "estadual/PA": 1}
    assert json.loads((tmp_path / "fatias.json").read_text()) == manifesto
    assert sorted(p.name for p in (tmp_path / "tramitacao").iterdir()) == ["00.json"]
    for i in ids:
        assert fatias.ler_fatia(tmp_path, "tramitacao", i) == {"eventos": [i]}
    assert fatias.ler_fatia(tmp_path, "estadual/PA", "b") == {"x": "b"}
    assert fatias.ler_fatia(tmp_path, "tramitacao", "inexistente") is None
    assert (tmp_path / "deputados.json").exists()


def test_fatia_com_varias_partes_e_estavel(tmp_path, monkeypatch):
    monkeypatch.setattr(fatias, "FATIA_MAX", 200)
    ids = [f"id{i}" for i in range(60)]
    for i in ids:
        _gravar(tmp_path / "votacao" / f"{i}.json", {"v": i * 3})

    manifesto = fatias.fatiar(tmp_path)

    n = manifesto["votacao"]
    assert n > 1 and n & (n - 1) == 0
    for arq in (tmp_path / "votacao").iterdir():
        assert len(arq.stem) == 2
        assert set(json.loads(arq.read_text())) == {i for i in ids if fatia(i, n) == arq.stem}
    for i in ids:
        assert fatias.ler_fatia(tmp_path, "votacao", i) == {"v": i * 3}


def test_pasta_ausente_fica_fora_do_manifesto(tmp_path):
    assert fatias.fatiar(tmp_path) == {}
    assert json.loads((tmp_path / "fatias.json").read_text()) == {}
