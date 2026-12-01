import json

import coletar_tse_titulos as c


def test_grava_so_os_registros_e_nao_baixa_de_novo_sem_mudanca(tmp_path, monkeypatch):
    monkeypatch.setattr(c.coletar_tse_eleitos, "DADOS", tmp_path)
    for ano, sq, nome in (("2014", "7", "Ana Souza"), ("2022", "10", "Ana Souza Lima")):
        (tmp_path / ano).mkdir()
        (tmp_path / ano / "SP.json").write_text(json.dumps([{"sequencial": sq, "nome": nome, "nascimento": "1980-01-02"}]))
    baixados = []

    def titulos(ano, sequenciais):
        baixados.append(ano)
        return {sq: "123456789012" for sq in sequenciais}

    monkeypatch.setattr(c, "titulos_do_ano", titulos)
    c.coletar()
    texto = (tmp_path / "mesma_pessoa.json").read_text()
    assert json.loads(texto)["grupos"] == [["2014:7", "2022:10"]] and "123456789012" not in texto
    c.coletar()
    assert baixados == [2014, 2022]


def test_titulo_vazio_mascarado_ou_zerado_vale_como_ausente():
    assert [c.titulo_valido(v) for v in ("", "#NULO#", "-4", "000000000000", "****56789012", "12345678901")] == [
        None, None, None, None, None, "012345678901"]
