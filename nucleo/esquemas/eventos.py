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


class Pauta(Registro):
    """Um compromisso do calendário legislativo: sessão do Plenário ou reunião de comissão, com os itens da pauta.

    `id_fonte` é o id do evento na Casa. Cada item da pauta guarda só o rótulo ("PL 123/2025") e, quando a fonte traz, o id da
    proposição na Casa (`prop`); ementa e autores saem da proposição, no `gerar`. `itens_em` é o dia em que a pauta foi lida (a pauta
    muda até a sessão; depois dela não é lida de novo).
    """

    ENTIDADE = "pauta"
    casa: str
    data: DataISO = None
    hora: str | None = None
    tipo: str | None = None
    orgao: str | None = None
    orgao_nome: str | None = None
    situacao: str | None = None
    titulo: str | None = None
    local: str | None = None
    itens: list[dict[str, Any]] = []
    itens_em: DataISO = None
