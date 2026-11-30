"""
Contratos e atas de registro de preços de um órgão no PNCP (https://pncp.gov.br/api/consulta/v1, aberta, sem login), usado pelos
coletores das Assembleias do RN, de SE e de RR. Janela máxima de 365 dias por consulta (lida ano a ano) e 429 depois de poucas
requisições seguidas. O CPF de contratado pessoa física não é gravado, nem o que vem dentro do nome do MEI.
"""

import re
import time
from datetime import date
from functools import partial

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

import estaduais_comum as comum

API = "https://pncp.gov.br/api/consulta/v1"
SITE = "https://pncp.gov.br/app"
TAMANHO = 500
PAUSA = 2   # segundos entre requisições
ESPERA_429 = 20
TENTATIVAS = 4
TIMEOUT = 60
PRIMEIRO_ANO = 2023


def sessao() -> requests.Session:
    """Sessão que não repete 429 por conta própria: `pagina` espera mais tempo entre as tentativas."""
    s = comum.sessao()
    retry = Retry(total=2, backoff_factor=1, status_forcelist=(502, 503, 504), allowed_methods=("GET",))
    s.mount("https://", HTTPAdapter(max_retries=retry, pool_connections=comum.CONEXOES_POR_HOST, pool_maxsize=comum.CONEXOES_POR_HOST, pool_block=True))
    return s


def pagina(s, recurso: str, **params) -> dict:
    """Uma página de /contratos ou /atas. 204 (sem registro na janela) vale como lista vazia; 429 espera e tenta de novo."""
    for tentativa in range(TENTATIVAS):
        r = s.get(f"{API}/{recurso}", params=params, timeout=TIMEOUT)
        if r.status_code == 204:
            return {"data": [], "totalPaginas": 0}
        if r.status_code == 429:
            time.sleep(ESPERA_429 * (tentativa + 1))
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError(f"PNCP {recurso}: limite de requisições excedido (HTTP 429)")


def registros(s, recurso: str, cnpj: str, ano: int) -> list[dict]:
    """Registros do órgão publicados no PNCP na janela do ano."""
    filtro = {"cnpjOrgao": cnpj} if recurso == "contratos" else {"cnpj": cnpj}
    n, tudo = 1, []
    while True:
        d = pagina(s, recurso, dataInicial=f"{ano}0101", dataFinal=f"{ano}1231", pagina=n, tamanhoPagina=TAMANHO, **filtro)
        tudo += d.get("data") or []
        if n >= (d.get("totalPaginas") or 0):
            return tudo
        n += 1
        time.sleep(PAUSA)


def link_contrato(r: dict) -> str | None:
    """Página do contrato no PNCP, a partir do número de controle "<cnpj>-2-<sequencial>/<ano>"."""
    m = re.fullmatch(r"(\d{14})-\d-(\d+)/(\d{4})", r.get("numeroControlePNCP") or "")
    return f"{SITE}/contratos/{m[1]}/{m[3]}/{int(m[2])}" if m else None


def link_ata(r: dict) -> str | None:
    """Página da ata no PNCP, a partir do número de controle "<cnpj>-1-<sequencial da compra>/<ano>-<sequencial da ata>"."""
    m = re.fullmatch(r"(\d{14})-\d-(\d+)/(\d{4})-(\d+)", r.get("numeroControlePNCPAta") or "")
    return f"{SITE}/atas/{m[1]}/{m[3]}/{int(m[2])}/{int(m[4])}" if m else None


def nome_sem_cpf(nome: str | None) -> str | None:
    return re.sub(r"\s*\b\d{11}\b", "", nome) if nome else nome


def objeto_limpo(texto: str | None) -> str | None:
    """Tira o prefixo "[LICITANET] - " (o sistema de licitação que enviou o registro)."""
    return re.sub(r"^(?:\s*\[LICITANET\]\s*-\s*)+", "", texto) if texto else texto


def numero_do_contrato(r: dict) -> str | None:
    """"36/2025". Em SE o número muitas vezes já vem com o ano ("31/2023"): vale como veio, sem repetir o ano."""
    numero, ano = str(r.get("numeroContratoEmpenho") or "").strip(), r.get("anoContrato")
    if re.fullmatch(r"\d+/20\d\d", numero):
        return numero
    return f"{numero}/{ano}" if numero and ano else None


def itens_do_orgao(fonte_id: str, contratos: list[dict], atas: list[dict] = ()) -> dict:
    """{id: item} no formato de `comum.item_orgao`. Id de (fonte, tipo, número de controle do PNCP). A ata do PNCP não traz fornecedor
    nem valor."""
    itens = {}
    for r in sorted(contratos, key=lambda x: x.get("numeroControlePNCP") or ""):
        if not r.get("numeroControlePNCP"):
            continue
        link = link_contrato(r)
        numero = numero_do_contrato(r)
        arquivos = [{"url": link, "nome": "Contrato no PNCP", "data": comum.data_iso(r.get("dataPublicacaoPncp"))}] if link else ()
        iid, item = comum.item_orgao(fonte_id, "contrato", r["numeroControlePNCP"], fornecedor_nome=nome_sem_cpf(r.get("nomeRazaoSocialFornecedor")),
                                     documento=r.get("niFornecedor"), valor=r.get("valorGlobal"), inicio=comum.data_iso(r.get("dataVigenciaInicio")),
                                     fim=comum.data_iso(r.get("dataVigenciaFim")), objeto=objeto_limpo(r.get("objetoContrato")), numero=numero,
                                     arquivos=arquivos, fonte=link or SITE, tipoContrato=comum.compactar((r.get("tipoContrato") or {}).get("nome")),
                                     categoria=comum.compactar((r.get("categoriaProcesso") or {}).get("nome")), processo=comum.compactar(r.get("processo")),
                                     assinatura=comum.data_iso(r.get("dataAssinatura")))
        itens[iid] = item
    for r in sorted(atas, key=lambda x: x.get("numeroControlePNCPAta") or ""):
        if not r.get("numeroControlePNCPAta"):
            continue
        link = link_ata(r)
        arquivos = [{"url": link, "nome": "Ata de registro de preços no PNCP", "data": comum.data_iso(r.get("dataPublicacaoPncp"))}] if link else ()
        iid, item = comum.item_orgao(fonte_id, "ata_registro", r["numeroControlePNCPAta"], fornecedor_nome=None, valor=None,
                                     inicio=comum.data_iso(r.get("vigenciaInicio")), fim=comum.data_iso(r.get("vigenciaFim")),
                                     objeto=r.get("objetoContratacao"), numero=comum.compactar(r.get("numeroAtaRegistroPreco")), arquivos=arquivos,
                                     fonte=link or SITE, situacao="Cancelada" if r.get("cancelado") else None,
                                     assinatura=comum.data_iso(r.get("dataAssinatura")))
        itens[iid] = item
    return itens


# ---------------------------------------------------------------- complemento do portal (SE e RR): pncp_<ano>.json

def contratos_do_ano(uf: str, s, pasta, cnpj: str, fonte_id: str, ano: int, hoje: date) -> None:
    """Grava `pncp_<ano>.json` (só contratos e empenhos; as atas do PNCP não têm fornecedor nem valor). `gerar_estaduais` junta com
    os itens do portal em `orgao_<ano>.json`."""
    arq = pasta / f"pncp_{ano}.json"
    if comum.ano_encerrado(ano, hoje, arq):
        return
    itens = itens_do_orgao(fonte_id, registros(s, "contratos", cnpj, ano))
    if not itens and comum.ler(arq, {}).get("itens"):
        raise RuntimeError(f"PNCP devolveu lista vazia para {ano}; mantém o arquivo anterior")
    comum.salvar(arq, {"coletadoEm": hoje.isoformat(), "fonte": f"{SITE}/contratos", "itens": itens})
    print(f"{uf}: {ano} contratos do órgão no PNCP {len(itens)}")


def coletar_contratos(uf: str, s, pasta, cnpj: str, fonte_id: str, hoje: date) -> None:
    for ano in range(PRIMEIRO_ANO, hoje.year + 1):
        comum.tentar(uf, f"contratos no PNCP {ano}", partial(contratos_do_ano, uf, s, pasta, cnpj, fonte_id, ano, hoje))
        time.sleep(PAUSA)


def amostra(s, cnpj: str) -> dict:
    """Amostra real para o teste de contrato: até 2 contratos de pessoa jurídica do ano."""
    ano = date.today().year
    d = pagina(s, "contratos", cnpjOrgao=cnpj, dataInicial=f"{ano}0101", dataFinal=f"{ano}1231", pagina=1, tamanhoPagina=50)["data"]
    return {"contratos": [c for c in d if c.get("tipoPessoa") == "PJ"][:2]}


def conferir_amostra(fonte_id: str, registro: dict) -> tuple[list, list]:
    falhas = []
    if not itens_do_orgao(fonte_id, registro["contratos"]):
        falhas.append("PNCP /contratos sem contrato do órgão no ano")
    for r in registro["contratos"]:
        falhas += comum.campos_vazios(r, ("numeroControlePNCP", "numeroContratoEmpenho", "anoContrato", "objetoContrato", "valorGlobal",
                                          "niFornecedor", "nomeRazaoSocialFornecedor"), "contrato", vazios=(None, ""))
    return falhas, []
