import io
import json

import pytest

from infra.cloudflare import enviar_r2


class S3Falso:
    class exceptions:
        class NoSuchKey(Exception):
            pass

    def __init__(self):
        self.objetos = {}
        self.enviados = []
        self.apagados = []
        self.falhar = set()

    def get_object(self, Bucket, Key):
        if Key not in self.objetos:
            raise self.exceptions.NoSuchKey(Key)
        return {"Body": io.BytesIO(self.objetos[Key])}

    def put_object(self, Bucket, Key, Body, **cabecalhos):
        if Key in self.falhar:
            raise OSError(Key)
        self.objetos[Key] = Body
        self.enviados.append((Key, cabecalhos))

    def delete_objects(self, Bucket, Delete):
        for objeto in Delete["Objects"]:
            self.objetos.pop(objeto["Key"], None)
            self.apagados.append(objeto["Key"])
        return {}


def gravar(pasta, arquivos):
    for caminho, texto in arquivos.items():
        (pasta / caminho).parent.mkdir(parents=True, exist_ok=True)
        (pasta / caminho).write_text(texto, encoding="utf-8")


def chaves(cliente):
    return sorted(chave for chave, _ in cliente.enviados)


def manifesto(cliente):
    return json.loads(cliente.objetos["dados/_hashes.json"])


def sincronizar(cliente, pasta):
    cliente.enviados.clear()
    cliente.apagados.clear()
    return enviar_r2.sincronizar(cliente, "balde", pasta, "dados/")


def test_envia_so_o_que_mudou_e_apaga_o_que_saiu(tmp_path):
    cliente = S3Falso()
    gravar(tmp_path, {"a.json": "1", "p/b.json": "2", "c.json": "3"})

    assert sincronizar(cliente, tmp_path) == {"enviados": 3, "apagados": 0, "iguais": 0}
    assert chaves(cliente) == ["dados/_hashes.json", "dados/a.json", "dados/c.json", "dados/p/b.json"]
    assert dict(cliente.enviados)["dados/a.json"] == {
        "ContentType": "application/json; charset=utf-8",
        "CacheControl": "public, max-age=300",
    }

    gravar(tmp_path, {"p/b.json": "outro", "d.json": "4"})
    (tmp_path / "c.json").unlink()

    assert sincronizar(cliente, tmp_path) == {"enviados": 2, "apagados": 1, "iguais": 1}
    assert chaves(cliente) == ["dados/_hashes.json", "dados/d.json", "dados/p/b.json"]
    assert cliente.apagados == ["dados/c.json"]
    assert sorted(manifesto(cliente)) == ["a.json", "d.json", "p/b.json"]


def test_envio_que_falha_vai_de_novo_na_proxima(tmp_path):
    cliente = S3Falso()
    gravar(tmp_path, {"a.json": "1", "b.json": "2"})
    cliente.falhar = {"dados/b.json"}

    with pytest.raises(OSError):
        sincronizar(cliente, tmp_path)
    assert list(manifesto(cliente)) == ["a.json"]

    cliente.falhar = set()
    assert sincronizar(cliente, tmp_path) == {"enviados": 1, "apagados": 0, "iguais": 1}


def test_pasta_vazia_nao_apaga_o_bucket(tmp_path):
    cliente = S3Falso()
    gravar(tmp_path / "dados", {"a.json": "1"})
    sincronizar(cliente, tmp_path / "dados")

    with pytest.raises(SystemExit):
        sincronizar(cliente, tmp_path / "sumiu")
    assert "dados/a.json" in cliente.objetos


def test_linha_de_comando_imprime_a_contagem(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MB_R2_BUCKET", "balde")
    gravar(tmp_path, {"a.json": "1"})

    enviar_r2.main(["--pasta", str(tmp_path), "--prefixo", "dados/"], cliente=S3Falso())

    assert capsys.readouterr().out == "R2: 1 enviados, 0 apagados, 0 iguais\n"
