"""Registros do coletor tse-eleitos e a conversão de/para o formato antigo (dados/tse/<ano>/<UF>.json).

O eleito do formato antigo vira `Eleito`: os campos que o núcleo lê ficam tipados e o resto, com o mesmo nome de chave, em `detalhes`.
`para_legado` refaz o dict antigo (chaves sem valor voltam como None, que o armazém não grava).
"""

from typing import Any

from nucleo.esquemas.base import Registro
from nucleo.tipos import DataISO

FONTE_ID = "tse-eleitos.tse_consulta_cand"
FONTE_MARCA = "tse-eleitos"
MARCA_TITULOS = "mesma_pessoa"

# chaves do eleito, na ordem em que o coletor antigo as gravava
CHAVES = ["sequencial", "nome", "urna", "cargo", "situacao", "partido", "federacao", "numero", "uf", "unidadeEleitoral", "municipio",
          "nascimento", "genero", "instrucao", "ocupacao", "corRaca", "coligacao", "composicaoColigacao", "estadoCivil", "ufNascimento",
          "nomeSocial", "email", "eleicao", "resultado", "sequencialChapa", "titular", "votos", "bens", "totalBens", "redes", "foto"]
CAMPOS = {"cargo", "uf", "nome", "partido", "situacao", "nascimento"}
CHAVES_DE_VOTO = ("turno", "data", "votos", "percentual")


class Eleito(Registro):
    """Candidato eleito (ou finalista de 2º turno) de uma eleição; `id_fonte` é o sequencial do TSE."""

    ENTIDADE = "eleito"
    cargo: str
    uf: str | None = None
    nome: str | None = None
    partido: str | None = None
    situacao: str | None = None
    nascimento: DataISO = None


class Marca(Registro):
    """Marca da coleta de um ano (o `_coleta.json` antigo): `id_fonte` é o ano; `detalhes` traz coletadoEm, eleitos, versao e modificados.
    A marca `mesma_pessoa` (sem ano) guarda a assinatura dos títulos."""

    ENTIDADE = "marca"


class MesmaPessoa(Registro):
    """Grupo de registros do TSE que são a mesma pessoa (pelo título de eleitor, que nunca é gravado); `detalhes["membros"]` = "ano:sequencial"."""

    ENTIDADE = "mesma_pessoa"


def url_ficha(ano: int, e: dict) -> str:
    if e.get("eleicao") and e.get("uf"):
        return f"https://divulgacandcontas.tse.jus.br/divulga/#/candidato/{ano}/{e['eleicao']}/{e['uf']}/{e['sequencial']}"
    return "https://dadosabertos.tse.jus.br/dataset/candidatos-" + str(ano)


def de_legado(ano: int, e: dict) -> Eleito:
    detalhes = {k: v for k, v in e.items() if k not in CAMPOS and k != "sequencial"}
    return Eleito(fonte_id=FONTE_ID, id_fonte=str(e["sequencial"]), ano=ano, url=url_ficha(ano, e), cargo=e["cargo"], uf=e.get("uf"),
                  nome=e.get("nome"), partido=e.get("partido"), situacao=e.get("situacao"), nascimento=e.get("nascimento"),
                  detalhes=detalhes)


def para_legado(r: dict) -> dict:
    """O dict antigo de um registro `eleito` lido do armazém."""
    detalhes = r.get("detalhes") or {}
    saida: dict[str, Any] = {}
    for k in CHAVES:
        if k == "sequencial":
            saida[k] = r["id_fonte"]
        elif k in CAMPOS:
            saida[k] = r.get(k)
        else:
            saida[k] = detalhes.get(k)
    saida["votos"] = [{c: v.get(c) for c in CHAVES_DE_VOTO} for v in (saida["votos"] or [])]
    saida["bens"] = saida["bens"] or []
    saida["redes"] = saida["redes"] or []
    return saida


def marca(ano: int, **detalhes) -> Marca:
    return Marca(fonte_id=FONTE_MARCA, id_fonte=str(ano), ano=ano, detalhes=detalhes)


def marca_titulos(assinatura: int) -> Marca:
    return Marca(fonte_id=FONTE_MARCA, id_fonte=MARCA_TITULOS, detalhes={"assinatura": assinatura})


def grupo(membros: list[str]) -> MesmaPessoa:
    return MesmaPessoa(fonte_id=FONTE_MARCA, id_fonte=membros[0], url="https://dadosabertos.tse.jus.br/dataset/candidatos-2024",
                       detalhes={"membros": membros})
