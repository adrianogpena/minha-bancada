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


HOSTS_SO_BRASIL = {
    "ww4.al.rs.gov.br", "www.al.rs.gov.br", "www.al.ap.gov.br", "www.al.ap.leg.br", "www.al.ma.leg.br", "sistemas.al.ma.leg.br",
    "www.al.es.gov.br", "www3.al.es.gov.br", "aleselegis.al.se.leg.br", "alegodigital.al.go.leg.br", "portal.al.go.leg.br",
    "www.al.mt.gov.br", "albalegis.nopapercloud.com.br", "sapl.al.rr.leg.br", "camara.rio", "www.cmbh.mg.gov.br",
    "www.camarapoa.rs.gov.br", "www.in.gov.br",
}


def test_hosts_so_brasil_tem_fonte_brasil():
    registro = carregar(PASTA)
    assert HOSTS_SO_BRASIL <= hosts_brasil(registro)
    assert HOSTS_SO_BRASIL <= set(por_host(registro))
