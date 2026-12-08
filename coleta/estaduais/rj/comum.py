"""Constantes e funções que as duas partes do coletor do Rio de Janeiro (legislativo e gastos) usam.

Porte do topo de `scripts/coletar_estadual_rj.py`. Assinaturas para a parte de gastos:

- endereços e constantes: `TRANSPARENCIA`, `EMENDAS_URL`, `CONTRATOS_URL`, `ATAS_REGISTRO_URL`, `BASE`, `FONTE_ID` (string de fonte do coletor
  antigo, entra nos ids `ctr_`/`nor_`...: não pode mudar), `ANO_INICIAL`, `F_*` (`fonte_id` dos registros, `<CHAVE>.<nome>` de fontes/estaduais-rj.yaml);
- texto: `decodificar(bytes) -> str`, `texto(resposta) -> str` (a resposta de `coletor.get`), `limpar(html)`, `compactar(texto)`, `sem_acento(texto)`,
  `palavras(nome, ignorar=())`, `campos_vazios(obj, campos, rotulo)`;
- rede do alerjln1 (Lotus Domino, derruba a conexão em sequência rápida): `pegar(coletor, url) -> str` (repete depois de conexão derrubada, usa
  `coletor.TENTATIVAS`, `ESPERA_QUEDA` e `TIMEOUT`); a pausa entre requisições vem de `fontes/estaduais-rj.yaml` (`pausa`, aplicada por `coletor.get`);
- deputados: `deputados(coletor) -> list[dict]` (eleitos de 2022 do TSE no formato do `deputados.json`, lidos uma vez por coletor);
- arquivos antigos: `ColetaArquivo`/`coleta_arquivo(fonte_id, arquivo, ano, dia)` (guarda o `coletadoEm` do arquivo antigo; entidade
  `coleta_arquivo`), `arquivo_gravado(coletor, arquivo, ano) -> bool`, `coletado_em(armazem, arquivo, ano) -> str | None`, `ler(caminho, padrao)` e
  `escrever(caminho, obj)` (JSON compacto com chaves ordenadas, como o `salvar` antigo).
"""

import json
import re
import time
import unicodedata
from datetime import date
from html import unescape
from pathlib import Path
from urllib.parse import quote_plus

from nucleo import normalizar
from nucleo.esquemas.base import Registro

CHAVE = "estaduais-rj"
UF = "RJ"
CASA = "alerj"
TRANSPARENCIA = "https://transparencia.alerj.rj.gov.br"
EMENDAS_URL = f"{TRANSPARENCIA}/section/report/121"
PRESENCA_BASE = "http://alerjln1.alerj.rj.gov.br"
PRESENCA_URL = f"{PRESENCA_BASE}/ordemdia.nsf/presint?OpenForm"
BASE = PRESENCA_BASE
ANO_INICIAL = 2023
ESPERA_QUEDA = 20   # segundos de espera (vezes a tentativa) depois de uma conexão derrubada
TENTATIVAS = 3
TIMEOUT = 60
LIMITE_BUSCA = 1000   # teto de linhas de uma busca de texto do Domino
RENOVAR_COMPLETA_DIAS = 7   # releitura completa das proposições, mesmo sem novidade no topo das listas
DATAS_POR_EXECUCAO = 150   # normas sem data lidas (um documento cada) por execução, das mais novas para as mais antigas
FONTE_ID = "alerj_rj"   # string de fonte do coletor antigo: entra nos ids `nor_`, não pode mudar
CONTRATOS_URL = f"{TRANSPARENCIA}/section/report/118"
ATAS_REGISTRO_URL = f"{TRANSPARENCIA}/section/report/51"
INSTITUCIONAL = re.compile(r"^(comiss|mesa|poder|governador|tribunal|defensoria|ministerio|procurador|bancada|bloco|frente|executivo)")
PROPOSICOES_URL = f"{BASE}/scpro2327.nsf/Internet/PropInt?OpenForm"

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-rj.yaml)
LEGISLATURA = "2023-2027"
DEPUTADOS_FONTE = "https://divulgacandcontas.tse.jus.br/divulga/#/home"
F_DEPUTADOS = f"{CHAVE}.rj_deputados"
F_TRANSPARENCIA = f"{CHAVE}.rj_transparencia"
F_ORDEMDIA = f"{CHAVE}.rj_ordemdia"
F_CONTLEI = f"{CHAVE}.rj_contlei"
F_SCPRO = f"{CHAVE}.rj_scpro"
F_PAUTA = {"ordem-do-dia": f"{CHAVE}.rj_pauta_plenaria", "ata-comissao": f"{CHAVE}.rj_atas_comissoes",
           "ata-comissao-temporaria": f"{CHAVE}.rj_atas_temporarias"}
F_CONTRATOS = f"{CHAVE}.rj_contratos"
F_ATAS_REGISTRO = f"{CHAVE}.rj_atas_registro"

# tipo -> sigla, descrição, visão de busca, página da lista (só para a fonte) e disposição das colunas
NORMAS = {
    "lei": {"sigla": "LEI", "tipo": "Lei ordinária", "visao": "/contlei.nsf/c8aa0900025feef6032564ec0060dfff",
            "lista": "/contlei.nsf/LeiOrdInt?OpenForm", "colunas": "lei"},
    "lc": {"sigla": "LC", "tipo": "Lei complementar", "visao": "/contlei.nsf/a99e317a9cfec383032568620071f5d2",
           "lista": "/contlei.nsf/LeiCompInt?OpenForm", "colunas": "lei"},
    "dec": {"sigla": "DL", "tipo": "Decreto legislativo", "visao": "/contlei.nsf/1103082e25d77b2203256500004ddfd5",
            "lista": "/contlei.nsf/DecretoInt?OpenForm", "colunas": "autor"},
    "res": {"sigla": "RES", "tipo": "Resolução", "visao": "/contlei.nsf/803720d56d09c0e70325663200757b59",
            "lista": "/contlei.nsf/ResolucaoInt?OpenForm", "colunas": "autor"},
}
PROPOSICOES_VISAO = "/scpro2327.nsf/02ac6f279b568e24832566ec0018d839"
PROPOSICOES_LISTAS = ("LeiInt", "LeiCompInt", "EmendaInt", "DecretoInt", "ResolucaoInt", "IndLegInt")
TIPOS_PROPOSICAO = {"01": ("PEC", "Proposta de Emenda Constitucional"), "02": ("PLC", "Projeto de Lei Complementar"),
                    "03": ("PL", "Projeto de Lei"), "04": ("PDL", "Projeto de Decreto Legislativo"),
                    "05": ("PR", "Projeto de Resolução"), "06": ("INDLEG", "Indicação Legislativa")}
PAUTAS = {
    "ordem-do-dia": {"visao": "/ordemdia.nsf/c97e97dc1275d92503256bac007254ea", "lista": "/ordemdia.nsf/OrdemInt?OpenForm", "rotulo": "Pauta da sessão"},
    "ata-comissao": {"visao": "/compcom.nsf/e36c0566701326d503256810007413ca", "lista": "/compcom.nsf/AtasInt?OpenForm",
                     "rotulo": "Ata da comissão permanente"},
    "ata-comissao-temporaria": {"visao": "/comtemp.nsf/0d034cff75b288de03256bb1005be7f8", "lista": "/comtemp.nsf/AtasInt?OpenForm",
                                "rotulo": "Ata da comissão temporária"},
}


# ---------------------------------------------------------------- texto

def _byte(c: str) -> bytes:
    try:
        return c.encode("cp1252")
    except UnicodeEncodeError:
        if ord(c) < 256:
            return bytes([ord(c)])
        raise


def decodificar(conteudo: bytes) -> str:
    """UTF-8; se não for, cp1252; e UTF-8 codificado duas vezes ("NÂº", "ComissÃ£o") volta ao texto certo."""
    try:
        t = conteudo.decode("utf-8")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252", errors="replace")
    if "Ã" not in t and "Â" not in t and "â€" not in t:
        return t
    try:
        return b"".join(_byte(c) for c in t).decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return t


def texto(resposta) -> str:
    return decodificar(resposta.content)


def limpar(html: str | None) -> str:
    """Texto de um trecho de HTML: sem tags, entidades resolvidas e espaços compactados."""
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html or "")).split())


def compactar(valor) -> str | None:
    """Espaços compactados; vazio vira None."""
    return " ".join((valor or "").split()) or None


def sem_acento(s: str) -> str:
    return normalizar.sem_acento(s)


def palavras(nome: str, ignorar=()) -> list[str]:
    """Palavras do nome sem acento, só letras, na ordem e sem as de `ignorar`."""
    return [t for t in re.sub(r"[^a-z ]", " ", sem_acento(nome)).split() if t not in ignorar]


def campos_vazios(obj, campos, rotulo: str) -> list[str]:
    """Falhas de contrato "<rotulo> sem <campo>" para cada campo de `obj` vazio."""
    return [f"{rotulo} sem {c}" for c in campos if not obj.get(c)]


def url_busca(visao: str, consulta: str) -> str:
    """Busca de texto do Domino na visão: sem acento e com a caixa original (os operadores AND e OR ficam em maiúsculas)."""
    sem = "".join(c for c in unicodedata.normalize("NFKD", consulta) if not unicodedata.combining(c))
    return f"{BASE}{visao}?SearchView&SearchMax=0&SearchOrder=4&Query={quote_plus(sem)}"


def consulta_nome(nome: str) -> str:
    """Frase para achar o deputado numa busca: o nome sem título, até duas palavras ("Dr. Pedro Ricardo" -> "Pedro Ricardo")."""
    from nucleo import identidades   # aqui dentro: o módulo carrega scripts/ e só as buscas precisam dele

    return '"' + " ".join(palavras(nome, identidades.TITULOS_UF[UF])[:2]) + '"'


# ---------------------------------------------------------------- rede

def queda_de_conexao(erro: Exception) -> bool:
    """Conexão derrubada pelo servidor (vale repetir), não o timeout de conexão (o host está fora do ar)."""
    nomes = {c.__name__ for c in type(erro).__mro__}
    return "ConnectionError" in nomes and "ConnectTimeout" not in nomes


def pegar(coletor, url: str) -> str:
    """GET do alerjln1 com nova tentativa depois de conexão derrubada; devolve o texto da página. A pausa vem do registro de fontes."""
    ultimo = None
    for tentativa in range(1, coletor.TENTATIVAS + 1):
        try:
            return texto(coletor.get(url, timeout=coletor.TIMEOUT))
        except Exception as e:  # noqa: BLE001
            if not queda_de_conexao(e):
                raise
            ultimo = e
            time.sleep(coletor.ESPERA_QUEDA * tentativa)
    raise ultimo


def deputados(coletor) -> list[dict]:
    """Eleitos de 2022 do TSE no formato do `deputados.json`; lidos uma vez por coletor."""
    if not hasattr(coletor, "_deputados_rj"):
        coletor._deputados_rj = coletor.deputados_do_tse(UF)
    return coletor._deputados_rj


# ---------------------------------------------------------------- arquivos antigos

class ColetaArquivo(Registro):
    """Dia em que o arquivo antigo (`normas_<ano>.json`, `presenca.json`...) foi gravado pela última vez (`coletadoEm`)."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str


def coleta_arquivo(fonte_id: str, arquivo: str, ano: int | None, dia: date | str) -> ColetaArquivo:
    return ColetaArquivo(fonte_id=fonte_id, id_fonte=f"{arquivo}-{'sem-ano' if ano is None else ano}", ano=ano, arquivo=arquivo,
                         coletado_em=dia if isinstance(dia, str) else dia.isoformat())


def coletado_em(armazem, arquivo: str, ano: int | None) -> str | None:
    return next((r["coletado_em"] for r in armazem.ler(CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def arquivo_gravado(coletor, arquivo: str, ano: int | None) -> bool:
    return coletado_em(coletor.armazem, arquivo, ano) is not None


def ler(caminho: Path, padrao=None):
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else padrao


def escrever(caminho: Path, obj) -> None:
    """Arquivo no formato antigo de `dados/`: JSON compacto com as chaves ordenadas."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
