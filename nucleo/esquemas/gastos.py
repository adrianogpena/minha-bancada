from typing import Literal

from nucleo.esquemas.base import Registro
from nucleo.tipos import DataISO, Documento, Mes, NomeChave, Valor


class Despesa(Registro):
    ENTIDADE = "despesa"
    casa: str
    tipo: Literal["verba", "diaria", "remuneracao", "cota", "gabinete", "outro"]
    parlamentar: str | None = None
    nome: str | None = None
    ano: int | None = None
    mes: Mes = None
    data: DataISO = None
    valor: Valor = None
    categoria: str | None = None
    fornecedor: str | None = None
    documento: Documento = None


class Contrato(Registro):
    ENTIDADE = "contrato"
    orgao: str | None = None
    tipo: Literal["contrato", "ata", "licitacao", "dispensa"]
    numero: str | None = None
    objeto: str | None = None
    fornecedor: str | None = None
    documento: Documento = None
    valor: Valor = None
    inicio: DataISO = None
    fim: DataISO = None
    ano: int | None = None


class Servidor(Registro):
    ENTIDADE = "servidor"
    orgao: str | None = None
    matricula: str | None = None
    nome: str
    cargo: str | None = None
    lotacao: str | None = None
    gabinete_de: str | None = None
    ano: int | None = None
    mes: Mes = None
    remuneracao: Valor = None


class Fornecedor(Registro):
    ENTIDADE = "fornecedor"
    id: str | None = None   # id do núcleo (`for_...`) em site/dados/nucleo/fornecedores.json
    documento: Documento = None
    nome: str | None = None
    nome_chave: NomeChave = None


class Emenda(Registro):
    ENTIDADE = "emenda"
    autor: str | None = None
    ano: int | None = None
    numero: str | None = None
    valor_empenhado: Valor = None
    valor_pago: Valor = None
    funcao: str | None = None
    localidade: str | None = None


class Transferencia(Registro):
    ENTIDADE = "transferencia"
    origem: str | None = None
    destino: str | None = None
    ano: int | None = None
    data: DataISO = None
    valor: Valor = None
    finalidade: str | None = None
