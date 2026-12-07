"""Constantes, registros sem classe em `nucleo.esquemas` e funções pequenas que o coletor `senado` e o módulo `legado` dividem.

Os campos que vêm de arquivo do Senado ficam como a fonte publicou, porque o `legado` precisa devolver o arquivo antigo igual.
"""

import html
import json
import re
from collections import Counter
from typing import Any

from nucleo import normalizar
from nucleo.esquemas import Despesa, Parlamentar, Proposicao, Votacao, Voto
from nucleo.esquemas.base import Registro
from nucleo.ids import gerar_id

CHAVE = "senado"
SENADO = "https://legis.senado.leg.br/dadosabertos"
SENADO_ADM = "https://adm.senado.gov.br/adm-dadosabertos/api/v1"
CAMARA_API = "https://dadosabertos.camara.leg.br/api/v2"
CAMARA_TODOS = "https://dadosabertos.camara.leg.br/arquivos/deputados/json/deputados.json"
PAGINA_SENADOR = "https://www25.senado.leg.br/web/senadores/senador/-/perfil"
PAGINA_MATERIA = "https://www25.senado.leg.br/web/atividade/materias/-/materia"
PAGINA_TRANSPARENCIA = "https://www6g.senado.leg.br/transparencia/sen"
INICIO_LEGISLATURA = "2023-02-01"   # 57ª legislatura
ANO_INICIAL = int(INICIO_LEGISLATURA[:4])
PRIMEIRA_LEGISLATURA = 55           # 2015-2019: fez as emendas dos primeiros anos coletados
ANO_PRIMEIRA_LEGISLATURA = 2015
ANO_MAIS_ANTIGO_AUTORIA = 2019      # o mandato mais antigo em exercício começou em 2019
CONEXOES = 2                        # o Senado responde 503 quando apertado (`conexoes` em fontes/senado.yaml)

TIPOS_PRINCIPAIS = {"PL", "PLP", "PEC", "PDL", "PRC", "PLN", "PFC", "PLV", "MPV", "PLS", "PDC", "PDS"}
TIPOS_PROJETO_SENADO = TIPOS_PRINCIPAIS | {"PLC", "PRS", "PDS", "PLS"}
TIPOS_PROJETO = {"PL", "PLP", "PEC", "PDL", "PRC", "PLC", "PLS", "PRS", "PDS", "PLN", "PFC", "PLV", "MPV"}   # tipos que a Câmara aceita na busca

F_LISTA = f"{CHAVE}.senado_lista"
F_VOTACOES = f"{CHAVE}.senado_votacoes"
F_ORIENTACOES = f"{CHAVE}.senado_orientacoes"
F_PROCESSOS = f"{CHAVE}.senado_processos"
F_PROCESSO = f"{CHAVE}.senado_processo_detalhe"
F_CEAPS = f"{CHAVE}.senado_ceaps"
F_RECURSOS = f"{CHAVE}.senado_recursos"
F_APOSENTADOS = f"{CHAVE}.senado_aposentados"
F_FICHA = f"{CHAVE}.senado_comissoes"
F_ATIVIDADE = f"{CHAVE}.senado_relatorias"
F_LEG_CAMARA = f"{CHAVE}.camara_deputados_legislatura"
F_LEG_SENADO = f"{CHAVE}.senado_legislaturas"
F_LEG_META = f"{CHAVE}.camara_deputados_todos"


class AutoriaSenador(Registro):
    """Um senador entre os autores de uma matéria (`proposicao` é o código da matéria): um item de senado_autorias.json."""

    ENTIDADE = "autoria"
    parlamentar: str
    proposicao: str
    principal: bool = False
    total_autores: int | None = None
    coautores: list[str] | None = None
    partidos_distintos: int | None = None
    parceiros: list[list[Any]] | None = None


class ProcessoSenado(Registro):
    """Detalhe de uma matéria (linha do tempo, relatoria, emendas, número na Câmara): um item de senado_processos/<ano>.json.
    `id_fonte` é o código da matéria; `detalhe` é o registro compacto de `parsers.processo_senado` mais o id na Câmara."""

    ENTIDADE = "processo"
    processo: int | None = None
    atualizado_em: str | None = None
    consultado_em: str | None = None
    camara: str | None = None
    camara_numero: str | None = None
    detalhe: dict[str, Any] = {}


class RecursosSenador(Registro):
    """Recursos fora da cota e escritórios de apoio de um senador (um item de senado_recursos.json; `ano` é o ano da consulta)."""

    ENTIDADE = "recursos_senador"
    parlamentar: str
    recursos: dict[str, Any] | None = None
    escritorios: list[dict[str, Any]] | None = None


class AposentadoSenado(Registro):
    """Ex-senador com aposentadoria parlamentar (IPC ou PSSC): um item de senado_aposentados.json."""

    ENTIDADE = "aposentado"
    nome: str
    tipo: str
    inicio: str | None = None
    valor: float | None = None
    coletado_em: str | None = None


class FichaSenador(Registro):
    """Comissões e mandatos de um senador em exercício (um item de senado_ficha.json)."""

    ENTIDADE = "ficha"
    parlamentar: str
    comissoes: list[dict[str, Any]] = []
    mandatos: list[dict[str, Any]] = []


class AtividadeSenador(Registro):
    """Relatorias, discursos, cargos, licenças e lideranças de um senador (um item de senado_atividade.json)."""

    ENTIDADE = "atividade"
    parlamentar: str
    atividade: dict[str, Any] = {}


class LegislaturaParlamentar(Registro):
    """Quem exerceu mandato numa legislatura coletada (um item de `camara` ou `senado` em legislaturas.json). `nascimento` vazio ("")
    marca o detalhe do senador já lido sem a data; sem o campo, a leitura falhou e é refeita."""

    ENTIDADE = "legislatura_parlamentar"
    casa: str
    nome_civil: str | None = None
    nascimento: str | None = None
    nomes: list[str] = []
    vinculos: list[list[Any]] = []


class LegislaturasMeta(Registro):
    """Data da última coleta e legislaturas encerradas já lidas por inteiro (o resto de legislaturas.json)."""

    ENTIDADE = "legislaturas_meta"
    coletado_em: str | None = None
    encerradas: list[int] = []


def compactar(texto) -> str | None:
    return " ".join((texto or "").split()) or None


def email(texto) -> str | None:
    """E-mail em minúsculas, sem "mailto:", parâmetros nem espaços; None se vazio ou sem forma de e-mail."""
    t = html.unescape(str(texto or "")).strip().lower()
    t = re.sub(r"^mailto:", "", t).split("?")[0].strip()
    return t if re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", t) else None


def fornecedor(nome, doc=None) -> dict:
    """{fornecedor, cnpj}: nome com espaços compactados; documento só com dígitos, None se vazio, mascarado ou inválido."""
    achado = normalizar.documento(doc)
    return {"fornecedor": compactar(nome), "cnpj": achado[1] if achado else None}


def id_despesa(codigo, ano, item: dict, repeticao: int) -> str:
    """Id da despesa da cota (CEAPS): a lista antiga não guardou o id da API, então vale o conteúdo e, para linhas idênticas, a ordem delas."""
    valor = item.get("valor")
    texto = "|".join("" if x is None else str(x) for x in (
        codigo, ano, item.get("mes"), item.get("tipo"), "" if valor is None else f"{float(valor):.2f}", item.get("cnpj"),
        item.get("fornecedor"), item.get("data"), repeticao))
    return gerar_id("cot", "senado-ceaps", texto)


def id_aposentado(item: dict, repeticao: int) -> str:
    return f"{item.get('nome')}|{item.get('tipo')}|{item.get('inicio') or ''}|{repeticao}"


def legislaturas(hoje) -> list[int]:
    return list(range(PRIMEIRA_LEGISLATURA, PRIMEIRA_LEGISLATURA + (hoje.year - ANO_PRIMEIRA_LEGISLATURA) // 4 + 1))


def legislatura_encerrada(legislatura: int, hoje) -> bool:
    """Um ano de folga depois do fim: quem entrou nos últimos dias ainda aparece."""
    return hoje.year > ANO_PRIMEIRA_LEGISLATURA + 4 * (legislatura - PRIMEIRA_LEGISLATURA + 1)


# ---------------------------------------------------------------- do formato antigo (e do coletor) para registros

CAMPOS_PARLAMENTAR = ("titular", "exercicioDesde", "genero", "participacao", "fimMandato")
CAMPOS_VOTACAO = ("hora", "propId", "ementa", "aprovada", "secreta", "totais", "sessao", "processo")


def parlamentar_do_senado(s: dict, ordem: int) -> Parlamentar:
    """Item de senado.json -> `Parlamentar` (casa `senado`); `detalhes.ordem` guarda a posição na lista."""
    sid = str(s["id"])
    return Parlamentar(
        fonte_id=F_LISTA, id_fonte=sid, url=s.get("pagina") or f"{PAGINA_SENADOR}/{sid}", casa="senado", uf=s.get("uf"), nome=s.get("nome") or "",
        nome_civil=s.get("nomeCivil"), partido=s.get("partido"), foto=s.get("foto"), email=s.get("email"),
        detalhes={**{k: s[k] for k in CAMPOS_PARLAMENTAR if k in s}, "ordem": ordem})


def votacao_e_votos(n: dict, orientacoes: dict | None = None) -> tuple[Votacao, list[Voto]]:
    """Votação de senado_votacoes/<ano>.json (formato de `parsers.normalizar_votacao_senado`) -> `Votacao` e um `Voto` por voto."""
    detalhes = {k: n[k] for k in CAMPOS_VOTACAO if k in n}
    if orientacoes is not None:
        detalhes["orientacoes"] = orientacoes
    url = f"{PAGINA_MATERIA}/{n['propId']}" if n.get("propId") else f"{SENADO}/votacao?dataInicio={n['data']}&dataFim={n['data']}"
    votacao = Votacao(fonte_id=F_VOTACOES, id_fonte=n["id"], url=url, casa="senado", data=n["data"], descricao=n.get("descricao"),
                      proposicao=n.get("proposicao"), resultado=n.get("resultadoTexto"), detalhes=detalhes)
    vistos: Counter = Counter()
    votos = []
    for ordem, x in enumerate(n["votos"]):
        cod = str(x[0])
        sufixo = f"|{vistos[cod]}" if vistos[cod] else ""
        vistos[cod] += 1
        votos.append(Voto(fonte_id=F_VOTACOES, id_fonte=f"{n['id']}|{cod}{sufixo}", url=url, ano=int(n["data"][:4]), votacao=n["id"], parlamentar=cod,
                          voto=x[1], detalhes={"rotulo": x[2] if len(x) > 2 else None, "ordem": ordem}))
    return votacao, votos


def proposicao_e_autoria(sid: str, a: dict, ordem: int) -> tuple[Proposicao, AutoriaSenador]:
    """Item de senado_autorias.json -> `Proposicao` (a matéria, igual para todos os autores) e `AutoriaSenador` (este senador nela)."""
    url = f"{PAGINA_MATERIA}/{a['id']}"
    proposicao = Proposicao(
        fonte_id=F_PROCESSOS, id_fonte=a["id"], url=url, casa="senado", tipo=a["tipo"], numero=a["numero"], ano=a["ano"], ementa=a.get("ementa"),
        data=a.get("dataApresentacao"), situacao=a.get("situacao"),
        detalhes={"processo": a["processo"], "dataSituacao": a.get("dataSituacao"), **({"atualizadoEm": a["atualizadoEm"]} if "atualizadoEm" in a else {})})
    autoria = AutoriaSenador(
        fonte_id=F_PROCESSOS, id_fonte=f"{sid}|{a['id']}", url=url, ano=a["ano"], parlamentar=sid, proposicao=a["id"], principal=a.get("principal", False),
        total_autores=a.get("totalAutores"), coautores=a.get("coautores"), partidos_distintos=a.get("partidosDistintos"), parceiros=a.get("parceiros"),
        detalhes={"ordem": ordem})
    return proposicao, autoria


def despesas_da_cota(cod: str, ano: int, itens: list[dict]) -> list[Despesa]:
    """Itens de um senador em senado_ceaps.json (na ordem do arquivo) -> `Despesa` (`tipo="cota"`)."""
    repetidas: Counter = Counter()
    saida = []
    for ordem, i in enumerate(itens):
        chave = json.dumps(i, sort_keys=True, default=str)
        saida.append(Despesa(
            fonte_id=F_CEAPS, id_fonte=id_despesa(cod, ano, i, repetidas[chave]), url=f"{PAGINA_TRANSPARENCIA}/{cod}", casa="senado", tipo="cota",
            parlamentar=cod, ano=ano, mes=i.get("mes"), data=i.get("data"), valor=i.get("valor"), categoria=i.get("tipo"), fornecedor=i.get("fornecedor"),
            documento=i.get("cnpj"), detalhes={"ordem": ordem}))
        repetidas[chave] += 1
    return saida


def aposentados_da_lista(itens: list[dict], coletado_em: str | None) -> list[AposentadoSenado]:
    """Itens de senado_aposentados.json -> `AposentadoSenado`."""
    repetidas: Counter = Counter()
    saida = []
    for ordem, i in enumerate(itens):
        base = id_aposentado(i, 0)
        saida.append(AposentadoSenado(
            fonte_id=F_APOSENTADOS, id_fonte=id_aposentado(i, repetidas[base]), url=f"{SENADO_ADM}/senadores/aposentados", nome=i["nome"], tipo=i["tipo"],
            inicio=i.get("inicio"), valor=i.get("valor"), coletado_em=coletado_em, detalhes={"ordem": ordem}))
        repetidas[base] += 1
    return saida


def ids_camara_do_senado(armazem) -> set:
    """Ids na Câmara dos projetos que vieram do Senado (campo `camara` do detalhe das matérias): entram na coleta de detalhe, autores,
    tramitação e votações da Câmara, para a ficha seguir o projeto na outra Casa."""
    return {str(r["camara"]) for r in armazem.ler(CHAVE, "processo") if r.get("camara")}
