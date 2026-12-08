"""Contratos e atas de registro de preços de um órgão no PNCP (https://pncp.gov.br/api/consulta/v1, aberta, sem login).

Janela máxima de 365 dias por consulta (lida ano a ano) e 429 depois de poucas requisições seguidas. A busca derrubou a conexão
com User-Agent próprio: a sessão do coletor usa o cabeçalho de navegador. O CPF de contratado pessoa física não é gravado, nem o
que vem dentro do nome do MEI (`nucleo.esquemas.Contrato.documento` descarta o que não é CNPJ ao gravar quem usa o resultado).
"""

import re
import time

from nucleo.esquemas import Contrato
from nucleo.normalizar import documento

API = "https://pncp.gov.br/api/consulta/v1"
SITE = "https://pncp.gov.br/app"
TAMANHO = 500
PAUSA = 2   # segundos entre páginas
ESPERA_429 = 20
TENTATIVAS = 4
TIMEOUT = 60
PRIMEIRO_ANO = 2023


def pagina(coletor, recurso: str, **params) -> dict:
    """Uma página de /contratos ou /atas. 204 (sem registro na janela) vale como lista vazia."""
    for tentativa in range(TENTATIVAS):
        try:
            r = coletor.get(f"{API}/{recurso}", params=params, timeout=TIMEOUT)
        except Exception as e:
            if getattr(getattr(e, "response", None), "status_code", None) == 429 and tentativa < TENTATIVAS - 1:
                time.sleep(ESPERA_429 * (tentativa + 1))
                continue
            raise
        if r.status_code == 204:
            return {"data": [], "totalPaginas": 0}
        return r.json()
    raise RuntimeError(f"PNCP {recurso}: limite de requisições excedido (HTTP 429)")


def registros(coletor, recurso: str, cnpj: str, ano: int) -> list[dict]:
    """Registros do órgão publicados no PNCP na janela do ano (dicts crus)."""
    filtro = {"cnpjOrgao": cnpj} if recurso == "contratos" else {"cnpj": cnpj}
    n, tudo = 1, []
    while True:
        d = pagina(coletor, recurso, dataInicial=f"{ano}0101", dataFinal=f"{ano}1231", pagina=n, tamanhoPagina=TAMANHO, **filtro)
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


def compactar(texto: str | None) -> str | None:
    """Espaços compactados; vazio vira None."""
    return " ".join((texto or "").split()) or None


def nome_sem_cpf(nome: str | None) -> str | None:
    return compactar(re.sub(r"\s*\b\d{11}\b", "", nome)) if nome else nome


def objeto_limpo(texto: str | None) -> str | None:
    """Tira o prefixo "[LICITANET] - " (o sistema de licitação que enviou o registro) e compacta os espaços."""
    return compactar(re.sub(r"^(?:\s*\[LICITANET\]\s*-\s*)+", "", texto)) if texto else texto


def numero_do_contrato(r: dict) -> str | None:
    """"36/2025". Em SE o número muitas vezes já vem com o ano ("31/2023"): vale como veio."""
    numero, ano = str(r.get("numeroContratoEmpenho") or "").strip(), r.get("anoContrato")
    if re.fullmatch(r"\d+/20\d\d", numero):
        return numero
    return f"{numero}/{ano}" if numero and ano else None


def _data(texto) -> str | None:
    return str(texto)[:10] if texto else None


def itens_do_orgao(fonte_id: str, contratos: list[dict], atas: list[dict] = (), ano: int | None = None) -> list[Contrato]:
    """Contratos e atas do órgão como `Contrato`. `id_fonte` é o número de controle do PNCP. A ata do PNCP não traz fornecedor nem
    valor. `ano` (o da janela lida) vale para todos; sem ele, o ano do contrato ou o da publicação."""
    itens = []
    for r in sorted(contratos, key=lambda x: x.get("numeroControlePNCP") or ""):
        if not r.get("numeroControlePNCP"):
            continue
        doc = documento(r.get("niFornecedor"))
        itens.append(Contrato(
            fonte_id=fonte_id, id_fonte=r["numeroControlePNCP"], url=link_contrato(r) or SITE, tipo="contrato",
            numero=numero_do_contrato(r), objeto=objeto_limpo(r.get("objetoContrato")),
            fornecedor=nome_sem_cpf(r.get("nomeRazaoSocialFornecedor")), documento=doc[1] if doc and doc[0] == "cnpj" else None,
            valor=r.get("valorGlobal"), inicio=_data(r.get("dataVigenciaInicio")), fim=_data(r.get("dataVigenciaFim")),
            ano=ano or r.get("anoContrato"),
            detalhes={k: v for k, v in {
                "tipoContrato": (r.get("tipoContrato") or {}).get("nome"), "categoria": (r.get("categoriaProcesso") or {}).get("nome"),
                "processo": r.get("processo"), "assinatura": _data(r.get("dataAssinatura")),
                "publicacao": _data(r.get("dataPublicacaoPncp"))}.items() if v}))
    for r in sorted(atas, key=lambda x: x.get("numeroControlePNCPAta") or ""):
        if not r.get("numeroControlePNCPAta"):
            continue
        itens.append(Contrato(
            fonte_id=fonte_id, id_fonte=r["numeroControlePNCPAta"], url=link_ata(r) or SITE, tipo="ata",
            numero=str(r["numeroAtaRegistroPreco"]) if r.get("numeroAtaRegistroPreco") else None, objeto=compactar(r.get("objetoContratacao")),
            inicio=_data(r.get("vigenciaInicio")), fim=_data(r.get("vigenciaFim")), ano=ano or r.get("anoAta"),
            detalhes={k: v for k, v in {"situacao": "Cancelada" if r.get("cancelado") else None,
                                        "assinatura": _data(r.get("dataAssinatura")),
                                        "publicacao": _data(r.get("dataPublicacaoPncp"))}.items() if v}))
    return itens


def contratos_do_ano(coletor, cnpj: str, fonte_id: str, ano: int) -> int:
    """Lê os contratos do ano (as atas do PNCP não têm fornecedor nem valor) e troca o ano no armazém. Lista vazia com ano já
    gravado é falha da fonte: mantém o anterior."""
    if coletor.ano_encerrado("contrato", ano):
        return 0
    itens = itens_do_orgao(fonte_id, registros(coletor, "contratos", cnpj, ano), ano=ano)
    if not itens and any(True for _ in coletor.armazem.ler(coletor.CHAVE, "contrato", ano)):
        raise RuntimeError(f"PNCP devolveu lista vazia para {ano}; mantém o arquivo anterior")
    return coletor.substituir("contrato", ano, itens)


def coletar_contratos(coletor, cnpj: str, fonte_id: str) -> None:
    """Todos os anos desde `PRIMEIRO_ANO`; falha de um ano vira aviso e não derruba os outros."""
    for ano in range(PRIMEIRO_ANO, coletor.hoje.year + 1):
        try:
            contratos_do_ano(coletor, cnpj, fonte_id, ano)
        except Exception as e:
            coletor.avisar(f"contratos no PNCP {ano}: {e}")
        time.sleep(PAUSA)
