"""Registros do coletor camara-deputados que não têm classe em `nucleo.esquemas`, e as constantes e funções pequenas que o coletor
e o módulo `legado` dividem.

Os campos de texto que vêm de arquivo da Câmara ficam como a fonte publicou (sem normalizar data nem nome), porque o `legado` precisa
devolver o arquivo antigo igual.
"""

import re
from typing import Any

from nucleo import normalizar
from nucleo.esquemas.base import Registro
from nucleo.ids import gerar_id

CHAVE = "camara-deputados"
API = "https://dadosabertos.camara.leg.br/api/v2"
ARQUIVOS_CAMARA = "https://dadosabertos.camara.leg.br/arquivos"
PORTAL = "https://www.camara.leg.br/deputados"
COTA_CSV = "https://www.camara.leg.br/cotas/Ano-{ano}.csv.zip"
INICIO_LEGISLATURA = "2023-02-01"   # 57ª legislatura
LEGISLATURA = 57

F_DEPUTADO = f"{CHAVE}.camara_deputado"
F_COTA = f"{CHAVE}.camara_cota_csv"
F_ORGAOS = f"{CHAVE}.camara_arquivo_orgaos"
F_BLOCOS = f"{CHAVE}.camara_blocos"
F_PRESENCA = f"{CHAVE}.camara_arquivo_presenca"
F_RECURSOS = f"{CHAVE}.camara_portal_recursos"

# chaves de `detalhes` do Parlamentar que não vão para o arquivo antigo
INTERNOS = ("naLista", "despesasAno")


class OrgaoDeputado(Registro):
    """Participação de um deputado em um órgão (comissão, frente...) na legislatura: uma linha de orgaosDeputados-L57.json."""

    ENTIDADE = "orgao_deputado"
    parlamentar: str
    sigla: str
    nome: str | None = None
    cargo: str | None = None
    inicio: str | None = None
    fim: str | None = None


class Bloco(Registro):
    """Bloco partidário ou federação da legislatura, com a sigla de cada partido."""

    ENTIDADE = "bloco"
    nome: str
    federacao: bool = False
    partidos: list[str] = []


class BlocosHistorico(Registro):
    """Composição dos blocos a partir de `desde` (a Câmara só publica a de agora; cada mudança vira um registro)."""

    ENTIDADE = "blocos_historico"
    desde: str
    legislatura: int
    blocos: list[dict[str, Any]] = []


class RecursosDeputado(Registro):
    """O que o portal da Câmara mostra do deputado: benefícios, pessoal e verba de gabinete e frequência (um item de camara_recursos.json)."""

    ENTIDADE = "recursos_deputado"
    parlamentar: str
    recursos: dict[str, Any]


def compactar(texto) -> str | None:
    return " ".join((texto or "").split()) or None


def email(texto) -> str | None:
    """E-mail em minúsculas, sem "mailto:", parâmetros nem espaços; None se vazio ou sem forma de e-mail."""
    import html

    t = html.unescape(str(texto or "")).strip().lower()
    t = re.sub(r"^mailto:", "", t).split("?")[0].strip()
    return t if re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", t) else None


def fornecedor(nome, doc=None) -> dict:
    """{fornecedor, cnpj}: nome com espaços compactados; documento só com dígitos, None se vazio, mascarado ou inválido."""
    achado = normalizar.documento(doc)
    return {"fornecedor": compactar(nome), "cnpj": achado[1] if achado else None}


def id_despesa(did, ano, item: dict, repeticao: int) -> str:
    """Id da despesa da cota: a Câmara não dá id ao item no CSV nem na API; vale o conteúdo e, para linhas idênticas, a ordem delas."""
    valor = item.get("valor")
    texto = "|".join("" if x is None else str(x) for x in (
        did, ano, item.get("mes"), item.get("tipo"), "" if valor is None else f"{float(valor):.2f}", item.get("cnpj"),
        item.get("fornecedor"), item.get("data"), item.get("documento"), repeticao))
    return gerar_id("cot", "camara-cota", texto)
