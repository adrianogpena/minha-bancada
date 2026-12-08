from datetime import date

import pytest
from apoio_r_tse_zip import zip_csv

from coleta.tse import eleitos as pacote
from coleta.tse.eleitos import modelos, titulos

HOJE = date(2026, 12, 7)
TITULO = "123456789012"


def eleito(ano, sq, nome, nascimento="1980-01-02"):
    return modelos.de_legado(ano, {"sequencial": sq, "nome": nome, "nascimento": nascimento, "cargo": "DEPUTADO FEDERAL", "uf": "SP"})


@pytest.fixture
def coletor(tmp_path, monkeypatch):
    c = pacote.Coletor(base=tmp_path / "base", anos=[], cache=tmp_path / "cache", hoje=HOJE, registro={})
    c.gravar([eleito(2014, "7", "Ana Souza"), eleito(2022, "10", "Ana Souza Lima")])
    c.baixados = []

    def baixar(url, **kw):
        c.baixados.append(url)
        caminho = tmp_path / "servidor" / f"cand_{len(c.baixados)}.zip"
        zip_csv(caminho, {"consulta_cand_BRASIL.csv": [{"SQ_CANDIDATO": sq, "NR_TITULO_ELEITORAL_CANDIDATO": TITULO} for sq in ("7", "10")]})
        return caminho.read_bytes()

    monkeypatch.setattr(c, "baixar", baixar)
    return c


def test_grava_so_os_grupos_e_nao_baixa_de_novo_sem_mudanca(coletor, tmp_path):
    coletor.titulos()
    grupos = [g["detalhes"]["membros"] for g in coletor.armazem.ler("tse-eleitos", "mesma_pessoa")]
    assert grupos == [["2014:7", "2022:10"]]
    for arq in (tmp_path / "base").rglob("*"):
        if arq.is_file():
            assert TITULO not in arq.read_text(encoding="utf-8")
    coletor.titulos()
    assert [u.rsplit("_", 1)[-1] for u in coletor.baixados] == ["2014.zip", "2022.zip"]


def test_eleito_novo_refaz_os_grupos(coletor):
    coletor.titulos()
    coletor.limpar_cache()
    coletor.gravar([eleito(2022, "11", "Outra Pessoa", "1990-05-05")])
    coletor.titulos()
    assert len(coletor.baixados) == 4


def test_sem_titulo_valido_levanta(coletor, monkeypatch):
    monkeypatch.setattr(coletor, "baixar", lambda url, **kw: (_ for _ in ()).throw(RuntimeError("404")))
    with pytest.raises(RuntimeError):
        coletor.titulos()
    assert list(coletor.armazem.ler("tse-eleitos", "mesma_pessoa")) == []


def test_titulo_vazio_mascarado_ou_zerado_vale_como_ausente():
    assert [titulos.titulo_valido(v) for v in ("", "#NULO#", "-4", "000000000000", "****56789012", "12345678901")] == [
        None, None, None, None, None, "012345678901"]
