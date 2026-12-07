from nucleo.esquemas.base import Registro
from nucleo.tipos import DataISO, Valor


class Ministro(Registro):
    ENTIDADE = "ministro"
    nome: str
    cargo: str | None = None
    orgao: str | None = None
    inicio: DataISO = None
    fim: DataISO = None


class Agenda(Registro):
    ENTIDADE = "agenda"
    nome: str | None = None
    cargo: str | None = None
    orgao: str | None = None
    data: DataISO = None
    descricao: str | None = None


class Viagem(Registro):
    ENTIDADE = "viagem"
    nome: str | None = None
    cargo: str | None = None
    orgao: str | None = None
    data: DataISO = None
    destino: str | None = None
    valor: Valor = None


class OrcamentoOrgao(Registro):
    ENTIDADE = "orcamento_orgao"
    orgao: str
    ano: int
    valor: Valor = None


class MinistroTribunal(Registro):
    ENTIDADE = "ministro_tribunal"
    nome: str
    cargo: str | None = None
    orgao: str | None = None
    inicio: DataISO = None
    fim: DataISO = None


class Obra(Registro):
    ENTIDADE = "obra"
    nome: str | None = None
    orgao: str | None = None
    ano: int | None = None
    data: DataISO = None
    valor: Valor = None


class Lei(Registro):
    ENTIDADE = "lei"
    nome: str | None = None
    orgao: str | None = None
    ano: int | None = None
    data: DataISO = None
    valor: Valor = None
