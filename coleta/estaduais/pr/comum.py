"""Constantes e funções que as duas partes do coletor do Paraná (legislativo e gastos) usam.

Porte do topo de `scripts/coletar_estadual_pr.py`. Sem rede aqui além de `pegar_json`, que usa `coletor.get`. Para a parte de gastos:

- endereços e constantes do portal: `PORTAL`, `SITE`, `API_PROPOSICOES`, `REMUNERACAO_PAGINA`, `DIARIAS_PAGINA`, `GABINETE_API`, `GABINETE_PAGINA`,
  `LOTACAO_GABINETE`, `CONTRATOS_URL`, `ORGAO_PAGINAS`, `ORGAO_APIS`, `RESSARCIMENTO_REGRAS_PAGINA`, `TIPO_REMUNERACAO`, `TOTAIS`,
  `PRIMEIRO_ANO`, `MESES_RECENTES`, `RELER_ULTIMO_MES_DIAS`, `FONTE_ID` (string de fonte do coletor antigo, entra nos ids `vot_`/`ctr_`/`srv_`...:
  não pode mudar), `CABECALHO_AJAX`;
- `fonte_id` dos registros: `F_*` (`<CHAVE>.<nome>` de fontes/estaduais-pr.yaml); a gastos acrescenta as dela aqui;
- `deputados(coletor) -> list[dict]`: deputados gravados pela etapa `deputados`, no formato do `deputados.json` antigo (`id`, `nome`, `nomeCivil`,
  `foto`, `email`, `titular`, `partido`, `fonte`); é o que `coletor.ligar(sorted(nomes), deputados, uf=UF)` espera;
- `pegar_json(coletor, url, **params) -> dict|list` (GET com `Accept: application/json` e `X-Requested-With`, `params` na query);
- `ColetaArquivo`/`coleta_arquivo(fonte_id, arquivo, ano, dia, detalhes=None)` e `arquivo(armazem, nome, ano)`: dia em que o arquivo antigo foi gravado
  (`coletadoEm`) e os campos extras do cabeçalho dele (`completaEm`, `semTotais`...) em `detalhes`; `arquivo_gravado(coletor, nome, ano)`;
- `ler`/`escrever` (arquivo antigo em JSON compacto, chaves ordenadas), `compactar`, `sigla_partido`, `campos_vazios`, `aprovada`, `dia_local`,
  `xlsx_linhas` (primeira planilha de um .xlsx), `sem_acento`.
"""

import io
import json
import re
import zipfile
from datetime import date, datetime
from html import unescape
from pathlib import Path
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from nucleo import normalizar
from nucleo.esquemas.base import Registro

CHAVE = "estaduais-pr"
UF = "PR"
CASA = "alep"
LEGISLATURA = "2023-2027"
FONTE_ID = "alep_pr"
PORTAL = "https://transparencia.assembleia.pr.leg.br"
SITE = "https://www.assembleia.pr.leg.br"
API_PROPOSICOES = "http://webservices.assembleia.pr.leg.br/api/public"
DEPUTADOS_URL = f"{SITE}/deputados/conheca"
REMUNERACAO_PAGINA = f"{PORTAL}/pessoal/parlamentares"
DIARIAS_PAGINA = f"{PORTAL}/receitas-e-despesas/diarias-de-viagem"
PRESENCA_PAGINA = f"{PORTAL}/plenario/presenca-em-plenario"
PROPOSICOES_PAGINA = "https://consultas.assembleia.pr.leg.br/#/pesquisa-legislativa"
NORMAS_PAGINA = PROPOSICOES_PAGINA
VOTACOES_API = f"{PORTAL}/api/votacoes"
VOTACOES_PAGINA = f"{PORTAL}/plenario/votacoes"
PAUTAS_PAGINA = f"{PORTAL}/plenario/pautas/ordem-do-dia"
TIPO_REMUNERACAO = "deputado estadual"
PRIMEIRO_ANO = 2026   # só 2026; o que já existe de 2023 a 2025 fica como está
ANO_COM_TOTAIS = 2023   # primeiro ano de presença guardado (ver `legislativo.presenca_atualizada`)
CONTRATOS_URL = f"{PORTAL}/compras-e-licitacoes/contratos/contratos"
RESSARCIMENTO_REGRAS_PAGINA = f"{PORTAL}/legislacao/atos-normativos-proprios/ressarcimento-atividade-parlamentar"
ORGAO_PAGINAS = {"contrato": CONTRATOS_URL, "ata_registro": f"{PORTAL}/compras-e-licitacoes/atas-de-registro-de-preco",
                 "ata_adesao": f"{PORTAL}/compras-e-licitacoes/atas-de-adesao"}
ORGAO_APIS = {"ata_registro": f"{PORTAL}/api/atas-registro-preco", "ata_adesao": f"{PORTAL}/api/atas-adesao"}
RELER_SEM_ZIP_DIAS = 45   # sessão sem ZIP é conferida de novo até esta idade (o ZIP sai com atraso)
RENOVAR_COMPLETA_DIAS = 14   # de tempos em tempos lista o ano todo, por segurança contra o que a leitura incremental não enxergue
RELER_PAUTAS_DIAS = 60   # pautas e atas: leitura diária só até esta idade; o resto vem do arquivo anterior
MESES_RECENTES = 2   # meses de diárias relidos todo dia; os anteriores vêm do arquivo
RELER_ULTIMO_MES_DIAS = 7   # o último mês da remuneração (um POST por deputado) é relido uma vez por semana, para pegar correções
GABINETE_API = f"{PORTAL}/api/remuneracao/recente"
GABINETE_PAGINA = f"{PORTAL}/pessoal/comissionados"
LOTACAO_GABINETE = re.compile(r"^\s*GAB\.?\s*DEP\.?\s+(.+)$", re.I)
LIMITE_EMENTA = 400
TOTAIS = {"Total Bruto": "bruto", "Valor Bruto (- Descontos Obrigatórios)": "liquido"}
CABECALHO_AJAX = {"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"}
FUSO = ZoneInfo("America/Sao_Paulo")
NS_XLSX = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-pr.yaml)
F_SITE = f"{CHAVE}.pr_site"
F_WEBSERVICES = f"{CHAVE}.pr_webservices"
F_PRESENCA = f"{CHAVE}.pr_t_presenca"
F_VOTACOES = f"{CHAVE}.pr_t_votacoes_zip"
F_PAUTAS = f"{CHAVE}.pr_t_pautas"


class ColetaArquivo(Registro):
    """Dia em que o arquivo antigo (`presenca.json`, `normas_<ano>.json`...) foi gravado pela última vez (`coletadoEm`) e, em `detalhes`,
    os campos extras do cabeçalho dele (`completaEm`, `semTotais`)."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str


def coleta_arquivo(fonte_id: str, arquivo: str, ano: int | None, dia: date | str, detalhes: dict | None = None) -> ColetaArquivo:
    return ColetaArquivo(fonte_id=fonte_id, id_fonte=f"{arquivo}-{'sem-ano' if ano is None else ano}", ano=ano, arquivo=arquivo,
                         coletado_em=dia if isinstance(dia, str) else dia.isoformat(), detalhes=detalhes or {})


def arquivo(armazem, nome: str, ano: int | None) -> dict | None:
    """O `ColetaArquivo` gravado do arquivo antigo `nome` (do ano), ou None."""
    return next((r for r in armazem.ler(CHAVE, "coleta_arquivo", ano) if r["arquivo"] == nome), None)


def arquivo_gravado(coletor, nome: str, ano: int | None) -> bool:
    return arquivo(coletor.armazem, nome, ano) is not None


def compactar(texto) -> str | None:
    """Espaços compactados; vazio vira None."""
    return " ".join((texto or "").split()) or None


def sigla_partido(texto) -> str | None:
    """Sigla ou nome do partido como a fonte trouxe, com entidades resolvidas e espaços compactados; vazio vira None."""
    return compactar(unescape(str(texto or "")).strip(" .-"))


def sem_acento(s: str) -> str:
    return normalizar.sem_acento(s)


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


def dia_local(texto) -> str | None:
    """Instante UTC ('2026-10-29T02:30:00.000Z') -> dia 'AAAA-MM-DD' em Brasília."""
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


def pegar_json(coletor, url: str, **params):
    """GET de API do portal: JSON, com os parâmetros na query."""
    return coletor.get(url, params=params, headers=CABECALHO_AJAX, timeout=60).json()


def deputados(coletor) -> list[dict]:
    """Deputados gravados pela etapa `deputados`, na ordem da página da Assembleia, no formato do `deputados.json` antigo."""
    registros = sorted(coletor.armazem.ler(CHAVE, "parlamentar"), key=lambda r: (r.get("detalhes") or {}).get("ordem", 0))
    return [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
             "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")} for r in registros]


# ---------------------------------------------------------------- planilhas .xlsx

def _celulas_xlsx(z: zipfile.ZipFile, caminho: str, textos: list[str]) -> list[dict]:
    linhas = []
    for row in ElementTree.fromstring(z.read(caminho)).iter(f"{{{NS_XLSX['m']}}}row"):
        celulas = {}
        for c in row.findall("m:c", NS_XLSX):
            v = c.find("m:v", NS_XLSX)
            if v is None or v.text is None:
                continue
            celulas[re.match(r"[A-Z]+", c.get("r")).group(0)] = textos[int(v.text)] if c.get("t") == "s" else v.text
        if celulas:
            linhas.append(celulas)
    return linhas


def _textos_xlsx(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    raiz = ElementTree.fromstring(z.read("xl/sharedStrings.xml"))
    return ["".join(t.text or "" for t in si.iter(f"{{{NS_XLSX['m']}}}t")) for si in raiz.findall("m:si", NS_XLSX)]


def xlsx_linhas(conteudo: bytes) -> list[dict]:
    """Primeira planilha como lista de linhas {coluna (A, B...): texto}, sem espaços nas pontas e sem células vazias."""
    z = zipfile.ZipFile(io.BytesIO(conteudo))
    linhas = _celulas_xlsx(z, "xl/worksheets/sheet1.xml", _textos_xlsx(z))
    aparadas = ({c: v.strip() for c, v in linha.items() if v.strip()} for linha in linhas)
    return [linha for linha in aparadas if linha]
