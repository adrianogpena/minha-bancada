"""Constantes e funções que a parte legislativa e a de gastos da Assembleia do Ceará (Alece) usam.

Porte do topo de `scripts/coletar_estadual_ce.py`. Sem rede aqui: quem baixa é o `Coletor` (`self.get/baixar/json`). Para a parte de gastos:

- `CHAVE`, `UF`, `CASA`, os endereços (`TRANSP`, `VDP_PAGINA`, `PESSOAL_PAGINA`, `DIARIAS_PAGINA`, `CONTRATOS_API`, `CONTRATOS_PAGINA`), os anos iniciais
  (`ANO_VDP`, `ANO_REMUNERACAO`, `ANO_ORGAO`), `FONTE_ID` (string de fonte do coletor antigo, que entra nos ids `ctr_`), `GABINETE_LOTACAO`,
  `GABINETE_DIAS`, `TIMEOUT`, `TIMEOUT_CSV` e `EM_PARALELO`.
- `F_DEPUTADOS`, `F_PROPOSICOES`, `F_TRANSP`: `fonte_id` das fontes de `fontes/estaduais-ce.yaml` que a parte legislativa usa. A de gastos pode
  usar `F_TRANSP` (portal de transparência) ou acrescentar os dela aqui, no mesmo formato `<CHAVE>.<nome>`.
- `deputados(coletor) -> list[dict]`: deputados gravados pela etapa `deputados`, no formato do `deputados.json` antigo (`id`, `nome`, `nomeCivil`,
  `foto`, `email`, `titular`, `partido`, `fonte`); é o que `coletor.ligar(nomes, deputados)` espera.
- `ColetaArquivo`/`coleta_arquivo`: dia em que um arquivo antigo (`materias_<ano>.json`, `verbas_<ano>.json`...) foi gravado (`coletadoEm`).
- `decodificar`, `iso_data`, `limpar`, `compactar`, `email`, `sigla_partido`, `campos_vazios`, `ano_de`, `xlsx_linhas`, `ler`/`escrever` (arquivo antigo
  em JSON compacto, chaves ordenadas).
"""

import io
import json
import re
import zipfile
from datetime import date, datetime
from html import unescape
from pathlib import Path
from xml.etree import ElementTree

from nucleo.esquemas.base import Registro

CHAVE = "estaduais-ce"
UF = "CE"
CASA = "alece"

SITE = "https://www.al.ce.gov.br"
TRANSP = "https://transparencia.al.ce.gov.br"
PROPOSICOES = "https://www2.al.ce.gov.br/legislativo/proposicoes/numero.php"
LISTA_URL = f"{SITE}/deputados"
VOTACOES_URL = f"{TRANSP}/consultas-gerais/votacao-nominal"
VDP_PAGINA = f"{TRANSP}/despesas/verba-desempenho-parlamentar"
PESSOAL_PAGINA = f"{TRANSP}/gestao-de-pessoas/pessoal"
DIARIAS_PAGINA = f"{TRANSP}/despesas/despesas-diarias"
CONTRATOS_API = f"{TRANSP}/api/contratos"
CONTRATOS_PAGINA = f"{TRANSP}/licitacoes-e-contratos/contratos"
LEGISLATURA = "31ª (2023-2027)"
ANO_VDP = 2021
ANO_REMUNERACAO = 2023
ANO_PROPOSICOES = 2023
ANO_ORGAO = 2023
FONTE_ID = "alece_ce"   # string de fonte do coletor antigo: entra nos ids `ctr_`; não pode mudar
GABINETE_LOTACAO = re.compile(r"^\s*GABINETE\s+(?:DO\s+|DA\s+)?DEPUTAD[OA]\s+(.+)$", re.I)
GABINETE_DIAS = 30   # o gabinete (≈170 páginas) só é relido quando sai mês novo ou a foto passa desta idade
TIMEOUT = 20
TIMEOUT_CSV = 90
EM_PARALELO = 2

TABELAS = {  # tabela em numero.php -> (sigla, descrição)
    "projeto_lei": ("PL", "Projeto de Lei"),
    "projeto_compl": ("PLC", "Projeto de Lei Complementar"),
    "projeto_emen": ("PEC", "Proposta de Emenda à Constituição"),
    "projeto_decre": ("PDL", "Projeto de Decreto Legislativo"),
    "projeto_reso": ("PR", "Projeto de Resolução"),
    "projeto_indi": ("IND", "Projeto de Indicação"),
}
TABELAS_GOVERNO = {"projeto_mens": ("MSG", "Mensagem do Poder Executivo")}   # autor "PODER EXECUTIVO": vai para governo_<ano>.json
SIGLAS_GOVERNO = {sigla for sigla, _ in TABELAS_GOVERNO.values()}

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-ce.yaml)
F_DEPUTADOS = f"{CHAVE}.ce_deputados"
F_PROPOSICOES = f"{CHAVE}.ce_proposicoes"
F_TRANSP = f"{CHAVE}.ce_transparencia"

NS_XLSX = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


class ColetaArquivo(Registro):
    """Dia em que o arquivo antigo (`materias_<ano>.json`, `governo_<ano>.json`...) foi gravado pela última vez (`coletadoEm`)."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str


def coleta_arquivo(fonte_id: str, arquivo: str, ano: int | None, dia: date | str) -> ColetaArquivo:
    return ColetaArquivo(fonte_id=fonte_id, id_fonte=f"{arquivo}-{'sem-ano' if ano is None else ano}", ano=ano, arquivo=arquivo,
                         coletado_em=dia if isinstance(dia, str) else dia.isoformat())


def decodificar(conteudo: bytes, codificacao: str | None = None) -> str:
    if codificacao:
        return conteudo.decode(codificacao, errors="replace")
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252", errors="replace")


def iso_data(texto: str) -> str | None:
    texto = (texto or "").strip()
    for formato in ("%d/%m/%Y", "%d.%m.%y", "%d.%m.%Y"):
        try:
            return datetime.strptime(texto, formato).date().isoformat()
        except ValueError:
            continue
    return None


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
    """Deputados gravados pela etapa `deputados`, na ordem da página da Alece, no formato do `deputados.json` antigo."""
    registros = sorted(coletor.armazem.ler(coletor.CHAVE, "parlamentar"), key=lambda r: (r.get("detalhes") or {}).get("ordem", 0))
    return [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
             "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")} for r in registros]


# ---------------------------------------------------------------- planilhas .xlsx

def _textos_xlsx(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    raiz = ElementTree.fromstring(z.read("xl/sharedStrings.xml"))
    return ["".join(t.text or "" for t in si.iter(f"{{{NS_XLSX['m']}}}t")) for si in raiz.findall("m:si", NS_XLSX)]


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


def xlsx_linhas(conteudo: bytes) -> list[dict]:
    """Primeira planilha como lista de linhas {coluna (A, B...): texto}, sem espaços nas pontas e sem células vazias."""
    z = zipfile.ZipFile(io.BytesIO(conteudo))
    linhas = _celulas_xlsx(z, "xl/worksheets/sheet1.xml", _textos_xlsx(z))
    aparadas = ({c: v.strip() for c, v in linha.items() if v.strip()} for linha in linhas)
    return [linha for linha in aparadas if linha]
