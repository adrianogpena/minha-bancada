"""Constantes e utilitários da Assembleia do Pará (ALEPA) que a parte legislativa e a de gastos usam.

Porte do topo de `scripts/coletar_estadual_pa.py`. Sem rede aqui: quem baixa é o `Coletor` (`self.get/post/baixar`). Para a parte de gastos:

- `deputados(coletor) -> list[dict]`: deputados gravados pela etapa `deputados`, no formato do `deputados.json` antigo (`id`, `nome`,
  `nomeCivil`, `foto`, `email`, `titular`, `partido`, `fonte`); é o que `coletor.ligar(nomes, deputados)` espera.
- `ColetaArquivo`/`coleta_arquivo`: dia em que um arquivo antigo (`verbas_<ano>.json`...) foi gravado (`coletadoEm`).
- `ler`/`escrever` (arquivo antigo em JSON compacto, chaves ordenadas), `limpar`, `compactar`, `email`, `sigla_partido`, `campos_vazios`,
  `meses_ate`, `mes_anterior`.
- Constantes de fonte de gastos já definidas aqui (SIGEP, dashboards, páginas de contratos e licitações).
"""

import json
import re
from datetime import date
from html import unescape
from pathlib import Path

from nucleo import normalizar
from nucleo.esquemas.base import Registro

CHAVE = "estaduais-pa"
UF = "PA"
CASA = "alepa"
LEGISLATURA = "2023-2027"

ALEPA = "https://alepa.pa.gov.br"
FREQUENCIA_URL = f"{ALEPA}/Transparencia/FrequenciaSessoes"
FICHA_URL = f"{ALEPA}/Institucional/Deputado/{{}}"
VOTACOES_PAGINA = f"{ALEPA}/Legislativo/VotacoesNominais"
VOTACOES_LISTA_URL = f"{ALEPA}/Legislativo/CallbackPanelVotacoesNominais"
VOTACAO_URL = f"{ALEPA}/Legislativo/DetalhesVotacaoNominal?IdProposicao={{}}&IdVotacao={{}}"
NORMAS_API = "https://bancodeleis.alepa.pa.gov.br/api/leis.php"
NORMAS_PAGINA = f"{ALEPA}/Home/Page/BancodeLeis"
PAUTAS_PAGINA = f"{ALEPA}/Legislativo/Pautas"
PAUTAS = {"ordem-do-dia": (f"{ALEPA}/Legislativo/Pautas", f"{ALEPA}/Legislativo/CallbackPanelPautas", "cbpPautas"),
          "atas": (f"{ALEPA}/Legislativo/Atas", f"{ALEPA}/Legislativo/CallbackPanelAtas", "cbpAtas")}

# gastos (a cargo do outro grupo): endereços e dados que só as duas partes dividem
VERBA_PAGINA = f"{ALEPA}/Transparencia/Page/VerbaIndenizatoria"
DIARIAS_PAGINA = f"{ALEPA}/Transparencia/Page/DiariasdosParlamentares"
GABINETE_PAGINA = f"{ALEPA}/Transparencia/Page/VerbadeGabinete"
CONTRATOS_PAGINA = f"{ALEPA}/Transparencia/Page/Contratos"
LICITACOES_PAGINA = f"{ALEPA}/Transparencia/Page/Licitacoes"
SIGEP = "https://sigep.alepa.pa.gov.br/transp"
DASHBOARD_URL = "https://alepa.quartertec.com.br/api/dashboard/data"

FONTE_ID = "alepa_pa"   # string de fonte do coletor antigo: entra no id `vot_`; não pode mudar
PRIMEIRO_ANO = 2023
PRIMEIRO_MES = (2023, 2)
MESES_RECENTES = 2
PRIMEIRO_ANO_LEGISLATIVO = 2025   # normas, pautas e atas: só do ano anterior ao atual em diante
NORMAS_TIPOS = (1, 2, 3, 4, 10, 11, 12)
NORMAS_LIMITE = 50
NORMAS_RELER_DIAS = 7
VOTOS_PA = {"SIM": "sim", "NAO": "não", "ABSTENCAO": "abstenção", "NAO VOTARAM": "não votou"}
SIGLAS = {"PROJETO DE LEI": "PL", "PROJETO DE LEI COMPLEMENTAR": "PLC", "PROJETO DE DECRETO LEGISLATIVO": "PDL", "PROJETO DE RESOLUCAO": "PRE",
          "PROPOSTA DE EMENDA A CONSTITUICAO": "PEC", "VETO": "VET"}

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-pa.yaml)
F_ALEPA = f"{CHAVE}.pa_alepa"
F_VOTACOES = f"{CHAVE}.pa_votacoes_nominais"
F_VOTACAO = f"{CHAVE}.pa_votacao_nominal_detalhe"
F_NORMAS = f"{CHAVE}.pa_normas"
F_PAUTAS = f"{CHAVE}.pa_pautas"
F_ATAS = f"{CHAVE}.pa_atas"


class ColetaArquivo(Registro):
    """Dia em que o arquivo antigo (`presenca.json`, `leis_<ano>.json`...) foi gravado pela última vez (`coletadoEm`)."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str


def coleta_arquivo(fonte_id: str, arquivo: str, ano: int | None, dia: date | str) -> ColetaArquivo:
    return ColetaArquivo(fonte_id=fonte_id, id_fonte=f"{arquivo}-{'sem-ano' if ano is None else ano}", ano=ano, arquivo=arquivo,
                         coletado_em=dia if isinstance(dia, str) else dia.isoformat())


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


def campos_vazios(obj, campos, rotulo: str, vazios=None) -> list[str]:
    """Falhas de contrato "<rotulo> sem <campo>" para cada campo vazio de `obj`; `vazios` lista os valores que contam como vazio
    (padrão: qualquer valor falso)."""
    return [f"{rotulo} sem {c}" for c in campos if (not obj.get(c) if vazios is None else obj.get(c) in vazios)]


def aprovada(resultado: str | None) -> bool | None:
    """Resultado de votação como a Casa escreve -> aprovada, rejeitada ou None quando não dá para saber."""
    r = normalizar.sem_acento(resultado or "").upper()
    if r.startswith(("NAO APROV", "REJEIT", "REPROV", "PREJUDIC", "DERROT")):
        return False
    if r.startswith("APROV"):
        return True
    return None


def mes_anterior(ano: int, mes: int) -> tuple[int, int]:
    return (ano - 1, 12) if mes == 1 else (ano, mes - 1)


def meses_ate(hoje: date):
    """(ano, mês) de PRIMEIRO_MES até o mês de `hoje`, inclusive."""
    ano, mes = PRIMEIRO_MES
    while (ano, mes) <= (hoje.year, hoje.month):
        yield ano, mes
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)


def ano_de(data: str | None) -> int | None:
    return int(data[:4]) if data and data[:4].isdigit() else None


def ler(caminho: Path, padrao=None):
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else padrao


def escrever(caminho: Path, obj) -> None:
    """Arquivo no formato antigo de `dados/`: JSON compacto com as chaves ordenadas."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def deputados(coletor) -> list[dict]:
    """Deputados gravados pela etapa `deputados`, na ordem da página da ALEPA, no formato do `deputados.json` antigo."""
    registros = sorted(coletor.armazem.ler(coletor.CHAVE, "parlamentar"), key=lambda r: (r.get("detalhes") or {}).get("ordem", 0))
    return [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
             "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")} for r in registros]
