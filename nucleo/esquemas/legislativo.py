from typing import Literal

from pydantic import BaseModel, ConfigDict

from nucleo.esquemas.base import Registro
from nucleo.tipos import DataISO, Mes


class Autor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nome: str
    id_fonte: str | None = None


class Parlamentar(Registro):
    ENTIDADE = "parlamentar"
    casa: str
    uf: str | None = None
    nome: str
    nome_civil: str | None = None
    partido: str | None = None
    foto: str | None = None
    situacao: str | None = None
    legislatura: str | None = None
    nascimento: DataISO = None
    email: str | None = None


class Proposicao(Registro):
    ENTIDADE = "proposicao"
    casa: str
    tipo: str | None = None
    numero: str | None = None
    ano: int | None = None
    ementa: str | None = None
    data: DataISO = None
    situacao: str | None = None
    autores: list[Autor] = []


class Tramitacao(Registro):
    ENTIDADE = "tramitacao"
    proposicao: str
    casa: str
    data: DataISO = None
    orgao: str | None = None
    descricao: str | None = None
    situacao: str | None = None


class Votacao(Registro):
    ENTIDADE = "votacao"
    casa: str
    data: DataISO = None
    descricao: str | None = None
    proposicao: str | None = None
    resultado: str | None = None


class Voto(Registro):
    ENTIDADE = "voto"
    votacao: str
    parlamentar: str | None = None
    nome: str | None = None
    voto: str | None = None
    partido: str | None = None


class Presenca(Registro):
    ENTIDADE = "presenca"
    parlamentar: str | None = None
    nome: str | None = None
    ano: int | None = None
    mes: Mes = None
    data: DataISO = None
    sessoes: int | None = None
    presencas: int | None = None
    ausencias: int | None = None


class Norma(Registro):
    ENTIDADE = "norma"
    casa: str
    tipo: str | None = None
    numero: str | None = None
    ano: int | None = None
    data: DataISO = None
    ementa: str | None = None
    proposicao: str | None = None


class Sessao(Registro):
    ENTIDADE = "sessao"
    casa: str
    data: DataISO = None
    tipo: Literal["pauta", "ata", "sessao"] = "sessao"
    titulo: str | None = None
