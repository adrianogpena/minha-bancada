"""Constantes e utilitários da Assembleia da Bahia (ALBA) que a parte legislativa e a de gastos usam.

Sem rede aqui: quem baixa é o `Coletor` (`self.get/json/baixar`). Para a parte de gastos:

- `deputados(coletor) -> list[dict]`: deputados gravados pela etapa `deputados`, no formato do `deputados.json` antigo
  (`id`, `nome`, `nomeCivil`, `foto`, `email`, `titular`, `partido`, `fonte`); é o que `coletor.ligar(nomes, deputados)` espera.
- `ColetaArquivo` e `escrever`/`ler` (arquivo antigo em JSON compacto, chaves ordenadas), `decodificar`, `sem_espacos`, `data_serial`, `iso_data`.
- `cadeia_ckan()`: arquivo com as raízes do certifi mais o intermediário do CKAN (host `CKAN_HOST`, ver `Coletor.__init__`).
"""

import json
import re
import tempfile
from datetime import date, timedelta
from html import unescape
from pathlib import Path

import certifi

from nucleo import normalizar
from nucleo.esquemas.base import Registro

CHAVE = "estaduais-ba"
UF = "BA"
CASA = "alba"
RAIZ = Path(__file__).resolve().parents[3]

SITE = "https://www.al.ba.gov.br"
LISTA_URL = f"{SITE}/deputados/deputados-estaduais"
FICHA_URL = f"{SITE}/deputados/deputado-estadual"
VERBA_PAGINA = f"{SITE}/transparencia/verbas-idenizatorias"
VERBA_EXCEL = f"{SITE}/transparencia/verbas-idenizatorias-excel"
PROPOSICOES = f"{SITE}/atividade-legislativa-nova/proposicoes"
PROPOSICAO = f"{SITE}/atividade-legislativa-nova/proposicao"
CKAN = "https://dados.ba.gov.br"
CKAN_HOST = "dados.ba.gov.br"
EMENDAS_PAGINA = f"{CKAN}/dataset/emendas-parlamentares"
EMENDAS_API = f"{CKAN}/api/3/action/package_show?id=emendas-parlamentares"
EMENDAS_CSV = "VW_PAINEL_EMENDAS_PARLAMENTARES_DESPESAS.csv"
PAGAMENTOS_CSV = "VW_PAINEL_EMENDAS_PARLAMENTARES_PAGAMENTOS.csv"
ANO_PAGAMENTOS = 2026
SESSOES = f"{SITE}/atividade-legislativa/sessoes-plenarias"
FREQUENCIA = f"{SITE}/atividade-legislativa/frequencia-sessao"
CONTRATOS_PAGINA = f"{SITE}/transparencia/contratos-convenios"
REGRAS_PAGINA = f"{SITE}/transparencia/verbas-regula"
ANO_PRESENCA = 2021
ANO_CONTRATOS = 2023
LEGISLATURA = "20ª (2023-2027)"
ANO_VERBA = 2023
ANO_PROPOSICOES = 2023
TIMEOUT = 30
TIMEOUT_ARQUIVO = 120
EM_PARALELO = 2
RENOVAR_DETALHE_DIAS = 7   # o detalhe de proposição do ano corrente é relido a cada 7 a 20 dias (escalonado por proposição); anos encerrados só uma vez

# fonte_id de cada fonte (fontes/estaduais-ba.yaml)
F_DEPUTADOS = f"{CHAVE}.ba_deputados"
F_PROPOSICOES = f"{CHAVE}.ba_proposicoes"
F_SESSOES = f"{CHAVE}.ba_sessoes"
F_FREQUENCIA = f"{CHAVE}.ba_frequencia"
F_EMENDAS = f"{CHAVE}.ba_dados_emendas"

INTERMEDIARIO_CKAN = RAIZ / "scripts" / "sectigo_ov_r36.pem"
_cadeia_ckan: list[str] = []


class ColetaArquivo(Registro):
    """Dia em que o arquivo antigo (`materias_<ano>.json`, `presenca.json`...) foi gravado pela última vez (`coletadoEm`)."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str


def coleta_arquivo(fonte_id: str, arquivo: str, ano: int | None, dia: date | str) -> ColetaArquivo:
    return ColetaArquivo(fonte_id=fonte_id, id_fonte=f"{arquivo}-{'sem-ano' if ano is None else ano}", ano=ano, arquivo=arquivo,
                         coletado_em=dia if isinstance(dia, str) else dia.isoformat())


def cadeia_ckan() -> str:
    """Raízes do certifi + o intermediário que o servidor não envia (Sectigo OV R36, de http://crt.sectigo.com/SectigoPublicServerAuthenticationCAOVR36.crt)."""
    if not _cadeia_ckan or not Path(_cadeia_ckan[0]).exists():
        _cadeia_ckan[:] = [tempfile.mkstemp(suffix=".pem")[1]]
        Path(_cadeia_ckan[0]).write_text(Path(certifi.where()).read_text() + "\n" + INTERMEDIARIO_CKAN.read_text(), encoding="ascii")
    return _cadeia_ckan[0]


def decodificar(conteudo: bytes) -> str:
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252", errors="replace")


def iso_data(texto: str) -> str | None:
    return normalizar.data_br_iso(texto)


def limpar(html: str | None) -> str:
    """Texto de um trecho de HTML: sem tags, entidades resolvidas e espaços compactados."""
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html or "")).split())


def email(texto) -> str | None:
    """E-mail em minúsculas, sem "mailto:", parâmetros nem espaços; None se vazio ou sem forma de e-mail."""
    t = unescape(str(texto or "")).strip().lower()
    t = re.sub(r"^mailto:", "", t).split("?")[0].strip()
    return t if re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", t) else None


def sigla_partido(texto) -> str | None:
    """Sigla ou nome do partido como a fonte trouxe, com entidades resolvidas e espaços compactados; vazio vira None."""
    return " ".join(unescape(str(texto or "")).strip(" .-").split()) or None


def campos_vazios(obj: dict, campos, rotulo: str) -> list[str]:
    """Falhas de contrato "<rotulo> sem <campo>" para cada campo de `obj` vazio."""
    return [f"{rotulo} sem {c}" for c in campos if not obj.get(c)]


def data_serial(valor) -> date | None:
    try:
        return date(1899, 12, 30) + timedelta(days=int(float(valor)))
    except (TypeError, ValueError, OverflowError):
        return None


def sem_espacos(nome: str) -> str:
    return " ".join((nome or "").split())


def ler(caminho: Path, padrao=None):
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else padrao


def escrever(caminho: Path, obj) -> None:
    """Arquivo no formato antigo de `dados/`: JSON compacto com as chaves ordenadas."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def deputados(coletor) -> list[dict]:
    """Deputados gravados pela etapa `deputados`, na ordem da página da ALBA, no formato do `deputados.json` antigo."""
    registros = sorted(coletor.armazem.ler(coletor.CHAVE, "parlamentar"), key=lambda r: (r.get("detalhes") or {}).get("ordem", 0))
    return [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
             "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")} for r in registros]
