from typing import Any

from nucleo.esquemas.base import Registro
from nucleo.tipos import DataISO, Valor


class Partido(Registro):
    ENTIDADE = "partido"
    id: str
    sigla: str
    nome: str | None = None
    numero: int | None = None


class Pessoa(Registro):
    ENTIDADE = "pessoa"
    id: str
    nome: str
    nascimento: DataISO = None
    fontes: dict[str, Any] = {}


class Candidatura(Registro):
    ENTIDADE = "candidatura"
    id: str
    eleicao: int
    sequencial: str
    pessoa: str
    cargo: str
    uf: str | None = None
    local: str | None = None
    partido: str | None = None
    federacao: str | None = None
    numero: int | None = None
    resultado: str | None = None
    situacao: str | None = None
    votos: int | None = None
    percentual: float | None = None
    bens: Valor = None
    chapa: str | None = None
    receitas: Valor = None
    despesas: Valor = None
    origens: dict[str, float] | None = None
    custo_voto: Valor = None


class Disputa(Registro):
    ENTIDADE = "disputa"
    id: str
    eleicao: int
    cargo: str
    uf: str | None = None
    local: str | None = None
    turno: int | None = None
    candidaturas: list[str] = []


class Mandato(Registro):
    ENTIDADE = "mandato"
    id: str
    pessoa: str
    cargo: str
    uf: str | None = None
    municipio: str | None = None
    inicio: DataISO = None
    fim: DataISO = None
    condicao: str = "titular"
    eleicao: int | None = None
    partido_eleicao: str | None = None
    partido: str | None = None
    confirmado: bool | None = None
    inicio_aproximado: bool | None = None
    mudou_partido: bool = False
    titular_de: str | None = None
    fontes: dict[str, Any] = {}
