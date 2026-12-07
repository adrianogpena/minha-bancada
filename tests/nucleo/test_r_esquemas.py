import pytest
from pydantic import ValidationError

from nucleo.esquemas import Despesa, Parlamentar, Presenca, Proposicao

BASE = {"fonte_id": "alpa", "id_fonte": "7"}


def test_extra_proibido():
    with pytest.raises(ValidationError):
        Parlamentar(**BASE, casa="al-pa", nome="Ana", inventado=1)


def test_chave_e_ano():
    p = Proposicao(**BASE, casa="al-pa", ano=2020)
    assert p.chave == "alpa|7" and p.ano == 2020
    d = Despesa(**BASE, casa="al-pa", tipo="verba", data="05/03/2024")
    assert d.ano == 2024 and d.data == "2024-03-05"
    assert Parlamentar(**BASE, casa="al-pa", nome="Ana").ano is None


def test_despesa_normaliza():
    d = Despesa(**BASE, casa="al-pa", tipo="verba", valor="1.234,56", documento="11.222.333/0001-81", mes="janeiro")
    assert (d.valor, d.documento, d.mes) == (1234.56, "11222333000181", 1)
    with pytest.raises(ValidationError):
        Despesa(**BASE, casa="al-pa", tipo="outra")


def test_presenca_e_detalhes():
    pr = Presenca(**BASE, ano=2024, mes="mar", detalhes={"x": 1})
    assert pr.mes == 3 and pr.detalhes == {"x": 1}
