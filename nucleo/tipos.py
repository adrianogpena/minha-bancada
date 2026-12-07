"""Tipos pydantic que normalizam na entrada (ver nucleo.normalizar). Valor inválido vira None."""

from typing import Annotated

from pydantic import BeforeValidator

from nucleo import normalizar


def _documento(bruto, tipo: str | None = None) -> str | None:
    if bruto is None:
        return None
    achado = normalizar.documento(bruto)
    if achado is None or (tipo and achado[0] != tipo):
        return None
    return achado[1]


def _cnpj(bruto):
    return _documento(bruto, "cnpj")


def _cpf(bruto):
    return _documento(bruto, "cpf")


def _data(bruto):
    if bruto is None:
        return None
    texto = str(bruto)
    return normalizar.data_iso(texto) or normalizar.data_br_iso(texto)


def _valor(bruto):
    return normalizar.valor_br(bruto)


def _mes(bruto):
    return None if bruto is None else normalizar.mes_numero(bruto)


def _nome_chave(bruto):
    return None if bruto is None else normalizar.nome_chave(str(bruto))


Cnpj = Annotated[str | None, BeforeValidator(_cnpj)]
Cpf = Annotated[str | None, BeforeValidator(_cpf)]
Documento = Annotated[str | None, BeforeValidator(_documento)]
DataISO = Annotated[str | None, BeforeValidator(_data)]
Valor = Annotated[float | None, BeforeValidator(_valor)]
Mes = Annotated[int | None, BeforeValidator(_mes)]
NomeChave = Annotated[str | None, BeforeValidator(_nome_chave)]
