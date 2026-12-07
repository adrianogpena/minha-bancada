from pydantic import BaseModel

from nucleo import ids
from nucleo.tipos import Cnpj, Cpf, DataISO, Documento, Mes, NomeChave, Valor


class Modelo(BaseModel):
    cnpj: Cnpj = None
    cpf: Cpf = None
    doc: Documento = None
    data: DataISO = None
    valor: Valor = None
    mes: Mes = None
    nome: NomeChave = None


def test_cnpj_com_zero_a_esquerda_restaurado():
    assert Modelo(cnpj="11222333000181").cnpj == "11222333000181"
    assert Modelo(cnpj=1234567800124).cnpj == "01234567800124"
    assert Modelo(cnpj="01.234.567/8001-24").cnpj == "01234567800124"


def test_documento_invalido_zerado_ou_mascarado_vira_none():
    assert Modelo(cpf="***.123.456-**").cpf is None
    assert Modelo(doc="00000000000000").doc is None
    assert Modelo(doc="12345678901").doc is None
    assert Modelo(doc="11.222.333/0001-81").doc == "11222333000181"
    assert Modelo(cpf="11222333000181").cpf is None


def test_data_e_valor_e_mes_do_brasil():
    m = Modelo(data="31/12/2024", valor="1.234,56", mes="Março")
    assert (m.data, m.valor, m.mes) == ("2024-12-31", 1234.56, 3)
    assert Modelo(data="2026-01-31T10:00:00").data == "2026-01-31"
    assert Modelo(data="31/02/2024").data is None
    assert Modelo(mes=7).mes == 7 and Modelo(mes=13).mes is None


def test_nome_chave():
    assert Modelo(nome="Tim S.A.").nome == "TIM"


def test_fatia_estavel():
    assert ids.fatia("camara|1", 256) == ids.fatia("camara|1", 256)
    assert len(ids.fatia("x", 256)) == 2
    assert ids.fatia("abc", 16) == "0" + format(__import__("zlib").crc32(b"abc") % 16, "x")
