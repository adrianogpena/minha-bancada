from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

from nucleo.tipos import DataISO, Valor


class Gravado(BaseModel):
    """Registro do núcleo como é gravado em site/dados/nucleo/: os nomes dos campos são os do arquivo (camelCase onde o arquivo usa)."""

    model_config = ConfigDict(extra="forbid")
    ENTIDADE: ClassVar[str] = "gravado"

    @classmethod
    def de_dict(cls, dado: dict):
        return cls.model_validate(dado)

    def para_dict(self) -> dict:
        """Só as chaves que vieram no dado, já normalizadas."""
        return self.model_dump(exclude_unset=True)


class Partido(Gravado):
    ENTIDADE = "partido"
    id: str
    sigla: str
    nome: str | None = None
    numero: int | None = None
    outrasSiglas: list[str] | None = None
    sucessor: str | None = None
    atual: str | None = None
    conhecido: bool | None = None


class Pessoa(Gravado):
    ENTIDADE = "pessoa"
    id: str
    nome: str
    nascimento: str | None = None
    genero: str | None = None
    nomes: list[str] | None = None
    partido: str | None = None
    fontes: dict[str, Any] | None = None
    ligacao: Any = None
    semNome: bool | None = None


class Candidatura(Gravado):
    ENTIDADE = "candidatura"
    id: str
    eleicao: int
    sequencial: str
    pessoa: str | None = None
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
    custoVoto: Valor = None


class Disputa(Gravado):
    """Uma disputa (cargo + local de uma eleição); o arquivo guarda {id da disputa: campos}."""

    ENTIDADE = "disputa"
    id: str | None = None
    cargo: str
    local: str | None = None
    uf: str | None = None
    vagas: int | None = None
    turnos: Any = None
    totalVotosPartidos: int | float | None = None
    partidos: dict[str, list] | None = None
    coligacoes: list[dict[str, Any]] | None = None


class Mandato(Gravado):
    ENTIDADE = "mandato"
    id: str
    pessoa: str | None = None
    cargo: str
    uf: str | None = None
    municipio: str | None = None
    inicio: DataISO = None
    fim: DataISO = None
    condicao: str | None = None
    eleicao: int | None = None
    status: str | None = None
    partidoEleicao: str | None = None
    partido: str | None = None
    confirmado: bool | None = None
    inicioAproximado: bool | None = None
    mudouPartido: bool | None = None
    titularDe: str | None = None
    pasta: str | None = None
    semPrazo: bool | None = None
    fontes: dict[str, Any] | None = None
