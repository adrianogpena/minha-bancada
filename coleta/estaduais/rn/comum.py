"""Constantes, registros auxiliares e funções que a parte legislativa e a de gastos da Assembleia do RN (ALRN) usam.

Sem rede aqui: quem baixa é o `Coletor` (`self.get/json/baixar`). Para a parte de gastos:

- `CHAVE`, `UF`, `CASA`, os `F_*` (fonte_id de cada fonte de `fontes/estaduais-rn.yaml`) e `FONTE_ID`/`CNPJ_ORGAO` (a string de fonte do coletor
  antigo, que entra nos ids `ctr_`, e o CNPJ da Assembleia no PNCP).
- `deputados(coletor) -> list[dict]`: deputados gravados pela etapa `deputados`, no formato do `deputados.json` antigo mais `iniciativas`
  (ids de iniciativa PARLAMENTAR da API); é o que `coletor.ligar(nomes, deputados)` espera.
- `ColetaArquivo`, `Visto`, `Falha`: registros auxiliares que guardam o que os arquivos antigos tinham fora dos dados (`coletadoEm`, `completaEm`,
  vistas, falhas). `coleta_arquivo(...)` monta o primeiro.
- `ler`/`escrever` (arquivo antigo em JSON compacto, chaves ordenadas), `titulo`, `compactar`, `dia_local`, `curta`, `sigla_partido`.
"""

import json
from datetime import date, datetime
from html import unescape
from pathlib import Path
from zoneinfo import ZoneInfo

from nucleo import normalizar
from nucleo.esquemas.base import Registro

CHAVE = "estaduais-rn"
UF = "RN"
CASA = "alrn"

API = "https://api-transparencialegislativa.al.rn.leg.br/elegis-api-transp-legislativa"
SITE = "https://transparencialegislativa.al.rn.leg.br"
ATAS_SITE = "https://api-legisvideos.al.rn.leg.br"
LEGISLATURA = "63ª (2023-2027)"
ANO_INICIAL = 2023
DESDE = f"{ANO_INICIAL}-01-01"
TIMEOUT = 60
TAMANHO = 200
EM_PARALELO = 2
RENOVAR_FALHA_DIAS = 7   # sessão cuja presença deu erro só é consultada de novo depois disso
RELER_PAUTAS_DIAS = 7   # pauta e ata de sessão mais nova que isso é lida de novo todo dia (a Mesa publica depois)
RELER_NORMA_DIAS = 7   # projeto de deputado ainda sem norma é relido a cada 7 a 13 dias (escalonado por id)
MINUSCULAS = {"de", "da", "do", "dos", "das", "e"}
VOTOS = {1: "Sim", 0: "Não", 2: "Abstenção"}
TIPO_PLENARIO = {1, 2, 12}
FUSO = ZoneInfo("America/Fortaleza")
TIPOS_NORMA = (1, 2, 6, 8, 22)
SITUACOES_NORMA = {27: "sancionado", 26: "promulgado", 127: "promulgado", 128: "promulgado"}
LIMITE_EMENTA = 300

FONTE_ID = "alrn_pncp"   # string de fonte do coletor antigo: entra nos ids `ctr_`, não pode mudar
CNPJ_ORGAO = "08493371000164"

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-rn.yaml)
F_API = f"{CHAVE}.rn_api_transparencia"
F_VERBAS = f"{CHAVE}.rn_transparencia_verbas"
F_SITE = f"{CHAVE}.rn_transparencia_legislativa"
F_PNCP = f"{CHAVE}.rn_pncp"
F_VIDEOS = f"{CHAVE}.rn_legisvideos"


class ColetaArquivo(Registro):
    """`coletadoEm` (e `completaEm`) de um arquivo antigo (`materias_<ano>.json`, `pautas_<ano>.json`, `orgao_<ano>.json`...)."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str
    completa_em: str | None = None


class Visto(Registro):
    """Dia em que `item` foi lido (`arquivo`: tramitacao, normas ou pautas); `detalhes` guarda o que o arquivo antigo anotava (arquivado, norma)."""

    ENTIDADE = "visto"
    arquivo: str
    item: str
    dia: str


class Falha(Registro):
    """Dia em que a leitura de `item` deu erro (`arquivo`: presenca ou pautas); só é tentada de novo depois de RENOVAR_FALHA_DIAS."""

    ENTIDADE = "falha"
    arquivo: str
    item: str
    dia: str


def coleta_arquivo(arquivo: str, ano: int | None, dia: date | str, completa_em: date | str | None = None) -> ColetaArquivo:
    texto = dia if isinstance(dia, str) else dia.isoformat()
    completa = completa_em if completa_em is None or isinstance(completa_em, str) else completa_em.isoformat()
    return ColetaArquivo(fonte_id=F_API, id_fonte=f"{arquivo}-{'sem-ano' if ano is None else ano}", ano=ano, arquivo=arquivo, coletado_em=texto,
                         completa_em=completa)


def visto(arquivo: str, item, dia: str, ano: int | None = None, **detalhes) -> Visto:
    return Visto(fonte_id=F_API, id_fonte=f"{arquivo}|{item}", ano=ano, arquivo=arquivo, item=str(item), dia=dia, detalhes=detalhes)


def falha(arquivo: str, item, dia: str, ano: int | None = None) -> Falha:
    return Falha(fonte_id=F_API, id_fonte=f"{arquivo}|{item}", ano=ano, arquivo=arquivo, item=str(item), dia=dia)


def titulo(nome: str | None) -> str:
    palavras = []
    for p in (nome or "").split():
        b = p.lower()
        palavras.append(b if b in MINUSCULAS else p.upper() if b == "pt" else b.capitalize())
    return " ".join(palavras)


def compactar(texto) -> str | None:
    """Espaços compactados; vazio vira None."""
    return " ".join((texto or "").split()) or None


def curta(texto, limite: int = LIMITE_EMENTA) -> str:
    t = " ".join((texto or "").split())
    return t if len(t) <= limite else t[:limite].rsplit(" ", 1)[0] + "..."


def sigla_partido(texto) -> str | None:
    """Sigla ou nome do partido como a fonte trouxe, com entidades resolvidas e espaços compactados; vazio vira None."""
    return compactar(unescape(str(texto or "")).strip(" .-"))


def dia_local(texto) -> str | None:
    """Instante UTC ('2026-10-29T02:30:00.000Z') -> dia 'AAAA-MM-DD' no fuso do RN."""
    if not texto:
        return None
    try:
        return datetime.fromisoformat(str(texto).replace("Z", "+00:00")).astimezone(FUSO).date().isoformat()
    except ValueError:
        return normalizar.data_iso(texto)


def ler(caminho: Path, padrao=None):
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else padrao


def escrever(caminho: Path, obj) -> None:
    """Arquivo no formato antigo de `dados/`: JSON compacto com as chaves ordenadas."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def deputados(coletor) -> list[dict]:
    """Deputados gravados pela etapa `deputados`, na ordem da API, no formato do `deputados.json` antigo mais `iniciativas`."""
    registros = sorted(coletor.armazem.ler(coletor.CHAVE, "parlamentar"), key=lambda r: (r.get("detalhes") or {}).get("ordem", 0))
    return [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
             "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url"),
             "iniciativas": (r.get("detalhes") or {}).get("iniciativas") or []} for r in registros]
