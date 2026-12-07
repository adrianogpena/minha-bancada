import json

import yaml

from coleta.__main__ import main


def escrever(pasta, chave, **campos):
    dados = {"chave": chave, "coletor": f"coleta.inexistente.{chave}", "grupo": "g", "frequencia": "diaria", "brasil": False, "prazo_min": 25, "fontes": []}
    dados.update(campos)
    (pasta / f"{chave}.yaml").write_text(yaml.safe_dump(dados), encoding="utf-8")


def test_matriz(tmp_path, capsys):
    escrever(tmp_path, "a", brasil=True, prazo_min=30)
    escrever(tmp_path, "b", frequencia="semanal")
    escrever(tmp_path, "c", frequencia="evento")
    escrever(tmp_path, "d", coletor="")
    assert main(["--matriz", "--registro", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out) == {"include": [{"chave": "a", "grupo": "g", "brasil": True, "prazo_min": 30}]}
    main(["--matriz", "--semanal", "--registro", str(tmp_path)])
    chaves = [i["chave"] for i in json.loads(capsys.readouterr().out)["include"]]
    assert chaves == ["a", "b"]


def test_chave_sem_modulo_so_avisa(tmp_path, capsys):
    escrever(tmp_path, "a")
    escrever(tmp_path, "b")
    assert main(["a", "--registro", str(tmp_path), "--base", str(tmp_path / "base")]) == 0
    assert "ainda não existe" in capsys.readouterr().err
    assert main(["--grupo", "g", "--registro", str(tmp_path), "--base", str(tmp_path / "base")]) == 0
    assert capsys.readouterr().err.count("ainda não existe") == 2
