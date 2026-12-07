"""Constantes e funções que as duas partes do coletor de Roraima (legislativo e gastos) usam.

Porte do topo de `scripts/coletar_estadual_rr.py`: endereços, ids de fonte, texto de HTML e leitura das listas de arquivos do
portal da transparência (plugin WP Display Files). O que depende de rede fica nas partes, via `coletor.get/json/baixar`.

Atenção para a parte de gastos: a lista de arquivos pede cada pasta por POST em `AJAX` (`wpdf_load_folder_data`) e a base
(`coleta.base.Coletor`) só tem GET.
"""

import re
from html import unescape

from nucleo import normalizar

CHAVE = "estaduais-rr"
UF = "RR"
SITE = "https://al.rr.leg.br"
LISTA_DEPUTADOS = f"{SITE}/deputados-estaduais-2023/"
TRANSP = "https://transparencia.al.rr.leg.br"
VERBAS_PAGINA = f"{TRANSP}/execucao-orcamentaria-e-financeira/verbas-indenizatorias-a-partir-de-set25/"
DIARIAS_PAGINA = f"{TRANSP}/execucao-orcamentaria-e-financeira/diarias-e-passagens-a-partir-de-out25/"
GESTAO_PAGINA = f"{TRANSP}/execucao-orcamentaria-e-financeira/gestao-de-pessoal-a-partir-de-set25/"
CONTRATOS_PAGINA = f"{TRANSP}/execucao-orcamentaria-e-financeira/contratos-a-partir-de-out25/"
LICITACOES_PAGINA = f"{TRANSP}/execucao-orcamentaria-e-financeira/licitacoes-a-partir-de-out25/"
AJAX = f"{TRANSP}/wp-admin/admin-ajax.php"
FONTE_ID = "alerr_rr"   # string de fonte do coletor antigo: entra nos ids `ctr_`/`srv_`/`lic_`/`dsp_`, não pode mudar
CNPJ_ORGAO = "34808220000168"
FONTE_PNCP = "alrr_pncp"   # idem, contratos no PNCP
MESES_REVISTOS = 2

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-rr.yaml)
F_DEPUTADOS = f"{CHAVE}.rr_deputados"
F_TRANSPARENCIA = f"{CHAVE}.rr_transparencia"
F_GESTAO = f"{CHAVE}.rr_gestao_pessoal"
F_CONTRATOS = f"{CHAVE}.rr_contratos"
F_LICITACOES = f"{CHAVE}.rr_licitacoes"
F_PNCP = f"{CHAVE}.rr_pncp"


def limpar(html: str | None) -> str:
    """Texto de um trecho de HTML: sem tags, entidades resolvidas e espaços compactados."""
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html or "")).split())


def compactar(texto) -> str | None:
    """Espaços compactados; vazio vira None."""
    return " ".join((texto or "").split()) or None


def email(texto) -> str | None:
    """E-mail em minúsculas, sem "mailto:", parâmetros nem espaços; None se vazio ou sem forma de e-mail."""
    t = unescape(str(texto or "")).strip().lower()
    t = re.sub(r"^mailto:", "", t).split("?")[0].strip()
    return t if re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", t) else None


def sigla_partido(texto) -> str | None:
    """Sigla ou nome do partido como a fonte trouxe, com entidades resolvidas e espaços compactados; vazio vira None."""
    return compactar(unescape(str(texto or "")).strip(" .-"))


def campos_vazios(obj: dict, campos, rotulo: str) -> list[str]:
    """Falhas de contrato "<rotulo> sem <campo>" para cada campo vazio de `obj`."""
    return [f"{rotulo} sem {c}" for c in campos if not obj.get(c)]


# ---------------------------------------------------------------- listas de arquivos (WP Display Files)

def credenciais(html: str) -> tuple[str, str]:
    nonce = re.search(r'"wpdf_nonce":"(\w+)"', html)
    sid = re.search(r'data-sid="(\d+)"', html)
    if not nonce or not sid:
        raise RuntimeError("página sem lista de arquivos (wpdf_nonce/data-sid)")
    return nonce.group(1), sid.group(1)


def entradas(html: str) -> tuple[list[tuple[str, str]], list[dict]]:
    """([(nome, caminho)] das pastas, [{nome, tipo, url}] dos arquivos) de um trecho de lista."""
    pastas = [(unescape(n), unescape(c)) for n, c in re.findall(r'<li data-type="folder" data-name="([^"]+)" data-path="([^"]+)"', html)]
    arquivos = []
    for nome, tipo, corpo in re.findall(r'<li class="file_record" data-name="([^"]+)" data-file-type="(\w+)">(.*?)</li>', html, re.S):
        href = re.search(r'href="([^"]*wpdf_download[^"]*)"', corpo)
        if href:
            arquivos.append({"nome": unescape(nome), "tipo": tipo.lower(), "url": unescape(href.group(1))})
    return pastas, arquivos


def link_temporario(url) -> bool:
    """Link de download da lista de arquivos: muda a cada listagem e o antigo responde 500."""
    return "wpdf_download" in str(url or "")


def numero_do_mes(nome_pasta: str) -> int | None:
    m = re.match(r"\s*(\d{1,2})\s*-", nome_pasta)
    if m:
        return int(m.group(1)) if 1 <= int(m.group(1)) <= 12 else None
    palavras = re.findall(r"[^\W\d_]+", nome_pasta)
    return normalizar.mes_numero(palavras[0]) if palavras else None


def ano_da_pasta(nome_pasta: str) -> int | None:
    m = re.search(r"(20\d\d)", nome_pasta)
    return int(m.group(1)) if m else None
