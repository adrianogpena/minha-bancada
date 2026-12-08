"""Constantes e utilitários da Assembleia de São Paulo (Alesp) que a parte legislativa e a de gastos usam.

Porte do topo de `scripts/coletar_estadual_sp.py`. Sem rede aqui: quem baixa é o `Coletor` (`self.get/post/baixar`). Para a parte de gastos:

- `deputados(coletor) -> list[dict]`: deputados gravados pela etapa `deputados`, no formato do `deputados.json` antigo (`id` = matrícula, `nome`,
  `nomeCivil`, `foto`, `email`, `titular`, `partido`, `fonte`) mais `idAutor`; é o que `coletor.ligar(nomes, deputados)` espera.
- `atribuir_nome_civil(coletor, ligados)`: `ligados` = {nome civil da folha: id do deputado}; grava o `nome_civil` de cada `Parlamentar`
  (quem não está em `ligados` fica sem nome civil, como no coletor antigo). A etapa de remuneração chama depois de ligar os nomes da folha.
- `ColetaArquivo`/`coleta_arquivo`: dia em que um arquivo antigo (`verbas_<ano>.json`...) foi gravado (`coletadoEm`).
- `ler`/`escrever` (arquivo antigo em JSON compacto, chaves ordenadas), `limpar`, `compactar`, `email`, `sigla_partido`, `campos_vazios`, `ano_de`.
- Constantes de fonte de gastos já definidas aqui (verba, folha, contratos) e `F_*`, os `fonte_id` do registro de fontes.
"""

import json
import re
from datetime import date
from html import unescape
from pathlib import Path

from nucleo.esquemas import Parlamentar
from nucleo.esquemas.base import Registro

CHAVE = "estaduais-sp"
UF = "SP"
CASA = "alesp"
LEGISLATURA = "2023-2027"
LEGISLATURA_NUMERO = 20

SITE = "https://www.al.sp.gov.br"
REPOSITORIO = f"{SITE}/repositorioDados"
API = "https://legis-api-portal-prd.al.sp.gov.br"
DADOS_ABERTOS = f"{SITE}/dados-abertos/"
DEPUTADOS_XML = f"{REPOSITORIO}/deputados/deputados.xml"
DEPUTADOS_PAGINA = f"{SITE}/deputado/lista/"
PARLAMENTARES_API = f"{API}/parlamentar-portal"
PRESENCA_PAGINA = f"{SITE}/deputado/presenca-plenario"
PRESENCA_API = f"{API}/lista-presenca-parlamentar/{{matricula}}/{{mes}}/{{ano}}"
PROPOSITURAS_ZIP = f"{REPOSITORIO}/processo_legislativo/proposituras.zip"
AUTORES_ZIP = f"{REPOSITORIO}/processo_legislativo/documento_autor.zip"
PROPOSITURA_PAGINA = f"{SITE}/propositura/?id={{id}}"
NORMAS_PAGINA = f"{SITE}/norma/pesquisa"
PAUTAS_PAGINA = f"{SITE}/sessao-plenaria/"

# gastos (a cargo do outro grupo): endereços que só essa parte usa
DESPESAS_PAGINA = f"{SITE}/deputado/contas/"
FOLHA_INDICE = f"{SITE}/alesp/folha-de-pagamento-deputados/"
FOLHA = f"{SITE}/repositorio/folha-de-pagamento/folha-deputados-{{ano}}-{{mes:02d}}.html"
CONTRATOS_PAGINA = f"{SITE}/alesp/contratos/"
DETALHE_CONTRATO = f"{SITE}/alesp/contratos/detalhe/?detContrato={{hash}}"
FONTE_ID = "alesp_contratos"   # string de fonte do coletor antigo: entra no id `ctr_`; não pode mudar
RELER_CONTRATO_DIAS = 14       # contrato do ano corrente e do anterior é relido a cada 14 a 27 dias (escalonado)

PRIMEIRO_ANO = 2023
LIMITE_EMENTA = 400
TAMANHO_PAGINA = 300
TIPOS_NORMA = (1, 2, 3, 4, 5)   # PL, PLC, PR, PDL, PEC: listaIdTipoProcesso da API do portal
DOCUMENTOS_COMISSAO = {"Pauta de colegiado": "ordem-do-dia", "Ata de Reunião de Comissão": "atas"}
RELER_SESSOES_DIAS = 30   # pauta e ata de sessão mais nova que isso (ou futura) é lida de novo: a Mesa publica a íntegra depois
RELER_FALHA_DIAS = 7      # sessão cuja leitura deu erro só é tentada de novo depois disso
LER_PROCESSOS_DIAS = 30   # só as pautas desta idade (e as futuras) têm o documento lido: o site mostra a pauta da semana
NATUREZAS = {"1": ("PL", "Projeto de lei"), "2": ("PLC", "Projeto de lei complementar"), "3": ("PR", "Projeto de resolução"),
             "4": ("PDL", "Projeto de decreto legislativo"), "5": ("PEC", "Proposta de emenda à Constituição"),
             "10": ("PCONST", "Projeto de Constituição")}
SITUACAO_PRESENCA = {"presente": 0, "nao justificada": 2, "ausencia em sessao extraordinaria": 2}

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-sp.yaml)
F_DADOS_ABERTOS = f"{CHAVE}.sp_dados_abertos"
F_PROPOSITURAS = f"{CHAVE}.sp_proposituras"
F_API = f"{CHAVE}.sp_legis_api"
F_NORMAS = f"{CHAVE}.sp_legis_normas"
F_PROCESSO = f"{CHAVE}.sp_legis_processo"
F_SESSOES = f"{CHAVE}.sp_legis_sessoes"
F_INTEGRA = f"{CHAVE}.sp_legis_integra"
F_REUNIOES = f"{CHAVE}.sp_legis_reunioes"
F_PAUTA_DOCUMENTO = f"{CHAVE}.sp_pauta_documento"


class ColetaArquivo(Registro):
    """Dia em que o arquivo antigo (`presenca.json`, `normas_<ano>.json`...) foi gravado pela última vez (`coletadoEm`)."""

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
    """Deputados gravados pela etapa `deputados`, na ordem do `deputados.xml`, no formato do `deputados.json` antigo (mais `idAutor`)."""
    registros = sorted(coletor.armazem.ler(coletor.CHAVE, "parlamentar"), key=lambda r: (r.get("detalhes") or {}).get("ordem", 0))
    return [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
             "titular": True, "partido": r.get("partido"), "fonte": r.get("url"), "idAutor": (r.get("detalhes") or {}).get("idAutor")}
            for r in registros]


def atribuir_nome_civil(coletor, ligados: dict) -> int:
    """Grava `nome_civil` em cada `Parlamentar` a partir de `ligados` ({nome civil: id do deputado}); devolve quantos ficaram com nome civil."""
    por_id = {i: nome for nome, i in ligados.items()}
    atuais = list(coletor.armazem.ler_modelos(coletor.CHAVE, Parlamentar))
    if not atuais:
        return 0
    novos = [p.model_copy(update={"nome_civil": por_id.get(p.id_fonte)}) for p in atuais]
    coletor.substituir("parlamentar", None, novos)
    return sum(1 for p in novos if p.nome_civil)
