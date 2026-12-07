"""Registros do coletor tse-consultas e a conversão de/para o formato antigo (dados/tse/<conjunto>/<ano>/<UF>.json e _coleta.json).

Cada entrada de um arquivo antigo (`{local: resumo}`) vira um registro `Resumo`: `uf` e `local` (a chave dentro do arquivo) ficam tipados e o
resumo inteiro, com as mesmas chaves do coletor antigo, vai em `detalhes`. A marca de cada conjunto e ano (o `_coleta.json` antigo) é um `Marca`;
`detalhes["ufs"]` guarda quais arquivos de UF existiam (um arquivo antigo pode ser `{}`) e `detalhes["assinatura"]` os eleitos de que o resumo depende.
"""

from nucleo.esquemas.base import Registro

FONTE_MARCA = "tse-consultas"
EXTRAS_DA_MARCA = ("ufs", "assinatura")   # só do coletor novo: não voltam no `_coleta.json` antigo


class Resumo(Registro):
    """Resumo de um local (ou de um eleito) numa eleição; `id_fonte` = "ano|UF|local"."""

    uf: str
    local: str


class Coligacao(Resumo):
    ENTIDADE = "coligacao"


class VotosPartidos(Resumo):
    ENTIDADE = "votos_partidos"


class Comparecimento(Resumo):
    ENTIDADE = "comparecimento"


class Eleitorado(Resumo):
    ENTIDADE = "eleitorado"


class Contas(Resumo):
    ENTIDADE = "contas"


class Secoes(Resumo):
    ENTIDADE = "secoes"


class Marca(Registro):
    """Marca da coleta de um conjunto e ano: `id_fonte` = "conjunto:ano"; `detalhes` = o `_coleta.json` antigo (+ `ufs`, `assinatura`)."""

    ENTIDADE = "marca"


# conjunto -> (classe, id da fonte, pasta antiga em dados/tse/, página do conjunto no portal de dados abertos do TSE)
CONJUNTOS = {
    "coligacoes": (Coligacao, "tse-consultas.tse_consulta_coligacao", "coligacoes", "https://dadosabertos.tse.jus.br/dataset/candidatos-{ano}"),
    "partidos": (VotosPartidos, "tse-consultas.tse_votacao_partido_munzona", "partidos", "https://dadosabertos.tse.jus.br/dataset/resultados-{ano}"),
    "disputa": (Comparecimento, "tse-consultas.tse_detalhe_votacao_munzona", "disputa", "https://dadosabertos.tse.jus.br/dataset/resultados-{ano}"),
    "eleitorado": (Eleitorado, "tse-consultas.tse_perfil_eleitorado", "eleitorado", "https://dadosabertos.tse.jus.br/dataset/eleitorado-{ano}"),
    "contas": (Contas, "tse-consultas.tse_prestacao_contas", "contas",
               "https://dadosabertos.tse.jus.br/dataset/prestacao-de-contas-eleitorais-{ano}"),
    "secoes": (Secoes, "tse-consultas.tse_votacao_secao", "secoes", "https://dadosabertos.tse.jus.br/dataset/resultados-{ano}"),
}


def resumo(conjunto: str, ano: int, uf: str, local: str, dados: dict) -> Resumo:
    classe, fonte_id, _, pagina = CONJUNTOS[conjunto]
    return classe(fonte_id=fonte_id, id_fonte=f"{ano}|{uf}|{local}", ano=ano, url=pagina.format(ano=ano), uf=uf, local=str(local), detalhes=dados)


def marca(conjunto: str, ano: int, **detalhes) -> Marca:
    return Marca(fonte_id=FONTE_MARCA, id_fonte=f"{conjunto}:{ano}", ano=ano, detalhes=detalhes)


def coleta_antiga(marca_gravada: dict) -> dict:
    """O `_coleta.json` antigo de uma marca lida do armazém."""
    return {k: v for k, v in (marca_gravada.get("detalhes") or {}).items() if k not in EXTRAS_DA_MARCA}
