import sys
from pathlib import Path

from nucleo.fontes import carregar, hosts_brasil, por_host

PASTA = Path(__file__).resolve().parents[2] / "fontes"


def test_todos_os_yaml_carregam():
    registro = carregar(PASTA)
    assert len(registro) == len(list(PASTA.glob("*.yaml")))
    assert all(chave == c.chave for chave, c in registro.items())


def test_coletor_segue_coleta():
    for c in carregar(PASTA).values():
        assert c.coletor == "" or c.coletor.startswith("coleta.")


def test_nenhuma_chave_repetida():
    chaves = [p.stem for p in PASTA.glob("*.yaml")]
    assert len(chaves) == len(set(chaves))
    assert sorted(carregar(PASTA)) == sorted(chaves)


def test_ids_de_fonte_unicos():
    ids = [f.id for c in carregar(PASTA).values() for f in c.fontes]
    assert len(ids) == len(set(ids))


def test_hosts_so_brasil_tem_fonte_brasil():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    from coleta_comum import HOSTS_SO_BRASIL

    registro = carregar(PASTA)
    assert HOSTS_SO_BRASIL <= hosts_brasil(registro)
    assert HOSTS_SO_BRASIL <= set(por_host(registro))
