from typing import Literal

from pydantic import BaseModel, ConfigDict

TipoFonte = Literal["REST", "SAPL", "CKAN", "eloweb", "Scriptcase", "SUAP", "PNCP", "HTML", "PDF", "CSV", "ZIP"]
SituacaoFonte = Literal["ativa", "instavel", "fora", "bloqueada"]


class Fonte(BaseModel):
    """Um endpoint ou portal externo que um coletor consulta."""

    model_config = ConfigDict(extra="forbid")

    id: str
    nome: str
    host: str
    tipo: TipoFonte
    endpoints: list[str] = []
    entidades: list[str] = []
    conexoes: int = 2
    pausa: float = 0
    situacao: SituacaoFonte = "ativa"
    detalhe: str = ""


class Coletor(BaseModel):
    """Um coletor e as fontes que ele consulta (um arquivo fontes/<chave>.yaml)."""

    model_config = ConfigDict(extra="forbid")

    chave: str
    coletor: str = ""
    uf: str | None = None
    grupo: str
    frequencia: Literal["diaria", "semanal", "evento"] = "diaria"
    brasil: bool = False
    prazo_min: int = 25
    fontes: list[Fonte] = []
