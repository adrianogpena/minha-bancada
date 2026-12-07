"""Constantes, funções pequenas, duas classes de registro e os construtores de registro que o coletor camara-proposicoes e o módulo
`legado` dividem (os dois montam os registros pelas mesmas funções, para a coleta e a migração gravarem igual).

Onde mora cada arquivo antigo de `dados/` (pasta `base/camara-proposicoes/`):

- `proposicao`: uma por proposição (id da Câmara). Campos do esquema: `tipo` (= siglaTipo), `numero`, `ano`, `ementa`, `data` (= dataApresentacao),
  `situacao`, `autores`. O resto fica em `detalhes`, cada bloco só existe se o arquivo antigo tinha a proposição:
  `noCadastro` (`proposicoes_cadastro/<ano>.json`), `deputadosLista` (ids dos deputados cuja lista `proposicoes/<id>.json` traz a proposição),
  `detalheLido` + as chaves de `CAMPOS_DETALHE` (`proposicoes_detalhe.json`; `detalheIdentifica`: a entrada traz tipo, número, ano e ementa),
  `autoresLidos` (`proposicoes_autores.json`: `idPrincipal` e `tipos`, o tipo de cada autor que não é deputado), `tramitacoes`
  (`consultadoEm`, `relator` e `relacionadas` de `proposicoes_tramitacoes.json`), `temas` (`proposicoes_temas.json`) e `votacoes`
  (`proposicoes_votacoes.json`).
- `tramitacao`: um evento da linha do tempo (`eventos` de `proposicoes_tramitacoes.json`); o id é `<proposição>|<posição com 4 dígitos>`.
- `votacao` / `voto`: `votacoes/<ano>.json` (votos nominais do Plenário); `detalhes.orientacoes` = `orientacoes.json`.
- `consulta_deputado`: `ate` de `proposicoes/<idDeputado>.json`. `partido_ex_deputado`: `partidos_ex_deputados.json`.
"""

import re
from collections import Counter

from nucleo.esquemas import Autor, Proposicao, Tramitacao, Votacao, Voto
from nucleo.esquemas.base import Registro

CHAVE = "camara-proposicoes"
API = "https://dadosabertos.camara.leg.br/api/v2"
ARQUIVOS_CAMARA = "https://dadosabertos.camara.leg.br/arquivos"
PAGINA = "https://www.camara.leg.br/propostas-legislativas"
PORTAL_DEPUTADOS = "https://www.camara.leg.br/deputados"
INICIO_LEGISLATURA = "2023-02-01"   # 57ª legislatura
CASA = "camara"

F_PROPOSICAO = f"{CHAVE}.camara_proposicao"
F_LISTA = f"{CHAVE}.camara_proposicoes"
F_AUTORES = f"{CHAVE}.camara_autores"
F_TRAMITACAO = f"{CHAVE}.camara_tramitacoes"
F_VOTACAO = f"{CHAVE}.camara_votacao"
F_VOTOS = f"{CHAVE}.camara_votos"
F_EX_DEPUTADO = f"{CHAVE}.camara_ex_deputado"

# chaves de `detalhes` da proposição
CADASTRO = "noCadastro"
DEPUTADOS_LISTA = "deputadosLista"
DETALHE = "detalheLido"
DETALHE_IDENTIFICA = "detalheIdentifica"
AUTORES = "autoresLidos"
TRAMITACAO = "tramitacoes"
TEMAS = "temas"
VOTACOES = "votacoes"

# campos de proposicoes_detalhe.json que vão para `detalhes` com o mesmo nome (dataApresentacao e situacao têm campo no esquema)
CAMPOS_DETALHE = ("codSituacao", "tramitacao", "codTipoTramitacao", "despacho", "orgao", "dataSituacao", "regime", "relator", "inteiroTeor",
                  "ementaDetalhada", "palavrasChave", "apensadoA", "anterior", "posterior", "consultadoEm", "finalizada")

# tipos que são projetos de verdade; requerimentos, emendas e pareceres ficam só na lista
TIPOS_PRINCIPAIS = {"PL", "PLP", "PEC", "PDL", "PRC", "PLN", "PFC", "PLV", "MPV", "PLS", "PDC", "PDS"}
# mesmos tipos que o site trata como projeto (TIPOS_PROJETO em site/assets/js)
TIPOS_PROJETO = {"PL", "PLP", "PEC", "PDL", "PRC", "PLC", "PLS", "PRS", "PDS", "PLN", "PFC", "PLV", "MPV"}


def url_proposicao(pid) -> str:
    return f"{PAGINA}/{pid}"


def id_da_uri(uri: str | None) -> str | None:
    """Id da proposição no fim de uma URI da API (.../proposicoes/2270800), ou None."""
    m = re.search(r"/proposicoes/(\d+)/?$", uri or "")
    return m.group(1) if m else None


def id_deputado_da_uri(uri: str | None) -> str | None:
    """Id do deputado no fim de uma URI da API (.../deputados/220645), ou None."""
    m = re.search(r"/deputados/(\d+)/?$", uri or "")
    return m.group(1) if m else None


def numero_texto(numero) -> str | None:
    return None if numero is None else str(numero)


def numero_original(numero):
    """Número como o arquivo antigo guardava: inteiro quando só tem dígitos."""
    return int(numero) if isinstance(numero, str) and numero.isdigit() else numero


def situacao_final(situacao: str) -> bool:
    """True quando a proposição não vai mais tramitar (não precisa ser reconsultada)."""
    s = (situacao or "").lower()
    return any(k in s for k in ("arquivad", "transformad", "retirad", "perdeu a eficácia", "vetad", "sancionad", "devolvid"))


class ConsultaDeputado(Registro):
    """Até que dia a lista de proposições do deputado já foi lida (`ate` de proposicoes/<idDeputado>.json); `id_fonte` é o id do deputado."""

    ENTIDADE = "consulta_deputado"
    ate: str | None = None


class PartidoExDeputado(Registro):
    """Partido final e histórico de partido de quem assina projetos como deputado sem estar em exercício."""

    ENTIDADE = "partido_ex_deputado"
    parlamentar: str
    partido: str | None = None
    historico: list[dict] = []


# ---------------------------------------------------------------- construtores

def nova_proposicao(pid) -> Proposicao:
    pid = str(pid)
    return Proposicao(fonte_id=F_PROPOSICAO, id_fonte=pid, url=url_proposicao(pid), casa=CASA)


def aplicar_cadastro(rec: Proposicao, tipo, numero, ano, ementa) -> None:
    rec.tipo, rec.numero, rec.ano, rec.ementa = tipo, numero_texto(numero), ano, (ementa or "").strip()
    rec.detalhes[CADASTRO] = True


def aplicar_deputado(rec: Proposicao, did) -> bool:
    """Acrescenta o deputado a `deputadosLista`; True se mudou."""
    lista = rec.detalhes.setdefault(DEPUTADOS_LISTA, [])
    if int(did) in lista:
        return False
    lista.append(int(did))
    lista.sort()
    return True


def aplicar_detalhe(rec: Proposicao, info: dict) -> None:
    """`info` = uma entrada de proposicoes_detalhe.json."""
    for k in CAMPOS_DETALHE:
        rec.detalhes.pop(k, None)
    rec.detalhes.pop(DETALHE_IDENTIFICA, None)
    rec.detalhes[DETALHE] = True
    rec.data, rec.situacao = info.get("dataApresentacao"), info.get("situacao")
    if "tipo" in info:
        rec.tipo, rec.numero, rec.ano, rec.ementa = info.get("tipo"), numero_texto(info.get("numero")), info.get("ano"), info.get("ementa")
        rec.detalhes[DETALHE_IDENTIFICA] = True
    rec.detalhes.update({k: info[k] for k in CAMPOS_DETALHE if k in info})


def aplicar_autores(rec: Proposicao, info: dict) -> None:
    """`info` = uma entrada de proposicoes_autores.json."""
    autores = info.get("autores") or []
    rec.autores = [Autor(nome=a[1], id_fonte=str(a[0]) if a[0] else None) for a in autores]
    rec.detalhes[AUTORES] = {"idPrincipal": info.get("idPrincipal"), "tipos": [a[2] if len(a) > 2 else None for a in autores]}


def tramitacoes_de(pid, eventos: list) -> list[Tramitacao]:
    """Eventos `[data, órgão, tramitação, situação, despacho]` de proposicoes_tramitacoes.json."""
    return [Tramitacao(fonte_id=F_TRAMITACAO, id_fonte=f"{pid}|{ordem:04d}", url=url_proposicao(pid), proposicao=str(pid), casa=CASA, data=e[0],
                       orgao=e[1], descricao=e[2], situacao=e[3], detalhes={"despacho": e[4]}) for ordem, e in enumerate(eventos)]


def aplicar_tramitacao(rec: Proposicao, info: dict) -> list[Tramitacao]:
    """`info` = uma entrada de proposicoes_tramitacoes.json; devolve os eventos como registros."""
    rec.detalhes[TRAMITACAO] = {"consultadoEm": info.get("consultadoEm"), "relator": info.get("relator"), "relacionadas": info.get("relacionadas") or []}
    return tramitacoes_de(rec.id_fonte, info.get("eventos") or [])


def votacao_e_votos(v: dict) -> tuple[Votacao, list[Voto]]:
    """Uma votação de `votacoes/<ano>.json` e os votos nominais dela."""
    vid = str(v["id"])
    detalhes = {"hora": v.get("hora"), "orgao": v.get("orgao"), "proposicao": v.get("proposicao"), "aprovada": v.get("aprovada")}
    for k in ("propId", "ementa"):
        if k in v:
            detalhes[k] = v[k]
    if v.get("votos"):
        detalhes["nominal"] = True
    resultado = {1: "Aprovada", 0: "Rejeitada"}.get(v.get("aprovada"))
    votacao = Votacao(fonte_id=F_VOTACAO, id_fonte=vid, url=f"{API}/votacoes/{vid}", casa=CASA, data=v.get("data"), descricao=v.get("descricao"),
                      proposicao=str(v["propId"]) if v.get("propId") else None, resultado=resultado, detalhes=detalhes)
    repetidos: Counter = Counter()
    votos = []
    for ordem, (did, tipo) in enumerate(v.get("votos") or []):
        base = f"{vid}|{did}"
        id_fonte = base if not repetidos[base] else f"{base}|{repetidos[base]}"
        repetidos[base] += 1
        votos.append(Voto(fonte_id=F_VOTOS, id_fonte=id_fonte, url=f"{API}/votacoes/{vid}/votos", ano=votacao.ano, votacao=vid, parlamentar=str(did),
                          voto=tipo, detalhes={"ordem": ordem}))
    return votacao, votos
