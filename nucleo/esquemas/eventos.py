from typing import Any

from nucleo.esquemas.base import Registro
from nucleo.tipos import DataISO


class Evento(Registro):
    """Uma novidade do histórico diário: o que mudou nos dados entre duas execuções.

    `fonte_id` é a fonte dos dados que mudaram (ex.: `camara-proposicoes`, `estaduais-AC`), `url` o primeiro link para conferir
    (todos em `fontes`), `tipo` a categoria (nova, situacao, votacao, eleicao, ministro, lote), `data` o dia da coleta que a descobriu e
    `pessoa` o código do primeiro político do evento (o mesmo do feed: `dep:123`, `est:SP:5`, `pres`...).
    """

    ENTIDADE = "evento"
    data: DataISO = None
    tipo: str
    local: str
    titulo: str
    uf: str | None = None
    pessoa: str | None = None
    politicos: list[dict[str, Any]] = []
    texto: str | None = None
    mudanca: list[Any] | None = None
    resumo: str | None = None
    data_do_ato: str | None = None
    aproximada: bool = False
    fontes: list[list[str]] = []
    relevancia: int | None = None
    quantidade: int | None = None
    titulos: list[str] | None = None
    ordem: int = 0


class DiaEventos(Registro):
    """O dia do histórico: quando as coletas rodaram e a cobertura de cada local (o que não é evento, mas a página mostra)."""

    ENTIDADE = "dia_eventos"
    data: DataISO = None
    coleta_em: str | None = None
    coleta_anterior: str | None = None
    antes: str | None = None
    depois: str | None = None
    locais: dict[str, str] = {}
    cobertura: dict[str, dict[str, Any]] = {}
