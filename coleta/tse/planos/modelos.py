"""Registro do coletor tse-planos: o plano de governo que cada candidato a presidente registrou no TSE."""

from nucleo.esquemas.base import Registro

FONTE_ID = "tse-planos.tse_proposta_governo"


class PlanoGoverno(Registro):
    """Plano de governo de uma candidatura (PDF no TSE). `id_fonte` é o sequencial da candidatura.

    `detalhes`: `paginas` (do PDF), `bytes`, `arquivo` (nome dentro do ZIP do TSE) e `eixos` (do sumário do PDF: número, título e página;
    vazio quando o sumário não foi reconhecido)."""

    ENTIDADE = "plano_governo"
    cargo: str
    uf: str
    nome: str | None = None
    partido: str | None = None
    situacao: str | None = None
