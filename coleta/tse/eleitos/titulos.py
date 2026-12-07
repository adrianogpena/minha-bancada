"""Títulos de eleitor do TSE: só para agrupar quem é a mesma pessoa. O número nunca é gravado nem impresso."""

import zlib
from collections.abc import Iterable
from pathlib import Path

from coleta.tse.eleitos.leitura import linhas_csv

COLUNA = "NR_TITULO_ELEITORAL_CANDIDATO"


def titulo_valido(valor: str | None) -> str | None:
    """Só dígitos, de 10 a 13; vazio, mascarado ou repetido (zeros) vale como ausente."""
    v = (valor or "").strip()
    return v.zfill(12) if v.isdigit() and 10 <= len(v) <= 13 and len(set(v)) > 1 else None


def chaves_das_pessoas(eleitos: Iterable[tuple[int, dict]]) -> dict[str, tuple]:
    """{"ano:sequencial": chave da pessoa} dos eleitos (dicts no formato antigo, com sequencial, nome e nascimento)."""
    from nucleo import identidades   # aqui dentro: módulo grande, carregado só quando os títulos rodam

    return {f"{ano}:{e['sequencial']}": identidades.chave_pessoa(ano, e) for ano, e in eleitos}


def assinatura(chaves: dict[str, tuple]) -> int:
    return zlib.crc32("\n".join(f"{r}|{'|'.join(c)}" for r, c in sorted(chaves.items())).encode("utf-8"))


def titulos_do_zip(caminho: Path, ano: int, sequenciais: set[str]) -> dict[str, str]:
    """{sequencial: título} dos eleitos do ano, lidos do consulta_cand."""
    achados = {}
    for lin in linhas_csv(caminho):
        if COLUNA not in lin:
            raise RuntimeError(f"coluna {COLUNA} ausente no consulta_cand de {ano}")
        sq = lin.get("SQ_CANDIDATO")
        if sq in sequenciais and (t := titulo_valido(lin[COLUNA])):
            achados[sq] = t
    if not achados:
        raise RuntimeError(f"nenhum título válido no consulta_cand de {ano}")
    return achados


def agrupar(registros: dict) -> tuple[list[list[str]], int]:
    """(grupos de "ano:sequencial", chaves recusadas por terem mais de um título)."""
    from nucleo import identidades

    return identidades.grupos_mesma_pessoa(registros)
