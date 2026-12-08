"""Constantes, rede, registros e conversões que a coleta e a ponte com o formato antigo da Assembleia de Goiás (Alego) usam.

Tudo o que não tem campo no esquema vai em `detalhes`, com o nome de chave que o coletor antigo gravava:

- `deputados.json` -> `Parlamentar` (`detalhes`: `titular`, `ordem`). `id_fonte` = id do portal (o mesmo da API de verbas).
- `verbas_<ano>.json` -> `Despesa` `tipo` "verba" (`categoria` "Verba indenizatória"; `detalhes`: `apresentado`, `ordem`).
- `remuneracao_<ano>.json` -> `Despesa` `tipo` "remuneracao" (`valor` = bruto; `detalhes`: `liquido`, `componentes`, `descontos`, `status`, `ordem`).
- `diarias_<ano>.json` -> `Despesa` `tipo` "diaria" (`detalhes`: `dataFim`, `destino`, `motivo`, `ordem`).
- `votacoes.json` -> `Votacao` (`id_fonte` = pauta; `proposicao` = a `Proposicao` "votada|<pauta>"; `detalhes`: `aprovada`, `sim`, `nao`, `abstencoes`) e
  `Voto` (`id_fonte` = "<pauta>|<deputado>", repetido ganha "#2"...; `detalhes`: `ordem`). O ano do voto é o da votação.
- `materias_votadas.json` -> `Proposicao` "votada|<pauta>" (`detalhes`: `tipoDescricao`).
- `materias_<ano>.json` (requerimentos) -> `Proposicao` "requerimento|<id>" (`detalhes`: `tipoDescricao`, `linkTexto`, `idsAutores`, `idsDeputados`,
  `emTramitacao`, `numeroTexto` se o número não era inteiro).
- `orgao_<ano>.json` -> `Contrato` (`id_fonte` = "<tipo antigo>|<id>"; `tipo` "ata_registro" vira "ata"; `detalhes`: `valorPago`, `processo`, `especie`,
  `licitacao`, `carona`, `arquivos`, e `idFonteTexto` se o id não era inteiro).
- `regras_ressarcimento.json` -> `RegraRessarcimento`.
- `ColetaArquivo`: `coletadoEm` de `verbas`, `remuneracao`, `diarias`, `materias` e `orgao`; também diz que o ano foi lido (o arquivo antigo só existia com itens,
  salvo diárias, requerimentos e órgão).
"""

import json
import re
import time
from datetime import date
from html import unescape
from pathlib import Path

from coleta.base import meses_recentes
from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.esquemas import Contrato, Despesa, Parlamentar, Proposicao, Votacao, Voto
from nucleo.esquemas.base import Registro

CHAVE = "estaduais-go"
UF = "GO"
CASA = "alego"
LEGISLATURA = "2023-2027"
FONTE_ID = "alego_go"   # string de fonte do coletor antigo: entra nos ids `ctr_`, não pode mudar
PORTAL = "https://portal.al.go.leg.br"
LISTA_URL = f"{PORTAL}/deputados/em-exercicio"
PERFIL_URL = f"{PORTAL}/deputados/perfil/{{id}}"
TRANSP = "https://transparencia.al.go.leg.br"
API = f"{TRANSP}/api/transparencia"
VERBA_PAGINA = f"{TRANSP}/gestao-parlamentar/verba-indenizatoria"
VERBA_FONTE = f"{VERBA_PAGINA}/exibir/{{id}}/{{ano}}/{{mes}}"
REMUNERACAO_PAGINA = f"{TRANSP}/prestacao-de-contas/gestao-de-pessoas/quadro-de-remuneracao"
REMUNERACAO_FONTE = f"{REMUNERACAO_PAGINA}?ano={{ano}}&mes={{mes}}&matricula={{matricula}}"
DIARIAS_PAGINA = f"{TRANSP}/prestacao-de-contas/diarias-e-ajudas-de-custo"
DIARIA_FONTE = f"{DIARIAS_PAGINA}/{{id}}"
REQUERIMENTOS_PAGINA = f"{TRANSP}/gestao-parlamentar/assuntos-legislativos/requerimentos"
VOTACOES_PAGINA = f"{TRANSP}/gestao-parlamentar/painel-votacao-parlamentar/votacoes"
ORGAO_PAGINA = f"{API}/contratos-e-convenios/contratos"   # a tela do portal é SPA; a API pública é a fonte conferível
ATAS_PAGINA = f"{API}/contratos-e-convenios/atas-de-registro-de-preco"
LEGISLACOES_API = f"{API}/legislacoes"
PRIMEIRO_ANO = 2023
ANO_REQUERIMENTOS_FINAL = 2023
ANO_INICIAL_REMUNERACAO = 2026   # a API devolve vazio para 2023 a 2025 (conferido em 2026-10-22)
MESES_RECENTES = 2   # meses relidos todo dia; os anteriores já gravados vêm do armazém
MAX_PAGINAS = 400
TIMEOUT = 90
PAUSA_403 = 20
CATEGORIA_VERBA = "Verba indenizatória"

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-go.yaml)
F_PORTAL = f"{CHAVE}.go_portal"
F_TRANSP = f"{CHAVE}.go_transparencia"

VOTOS = {"SIM": "Sim", "NAO": "Não", "ABSTENCAO": "Abstenção", "OBSTRUCAO": "Obstrução"}


class ColetaArquivo(Registro):
    """`coletadoEm` de um arquivo antigo com ano."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str | None = None


class RegraRessarcimento(Registro):
    """`regras_ressarcimento.json`: resolução da CEAP e decretos de diárias (links). O ano do documento vai em `ano_documento`."""

    ENTIDADE = "regra_ressarcimento"
    titulo: str | None = None
    ano_documento: int | None = None
    url_documento: str | None = None
    documentos: list[dict] = []


PAGINAS = {"verbas": VERBA_PAGINA, "remuneracao": REMUNERACAO_PAGINA, "diarias": DIARIAS_PAGINA, "materias": REQUERIMENTOS_PAGINA, "orgao": ORGAO_PAGINA}


def coleta_arquivo(arquivo: str, ano: int, dia) -> ColetaArquivo:
    texto = dia.isoformat() if isinstance(dia, date) else dia
    return ColetaArquivo(fonte_id=F_TRANSP, id_fonte=f"{arquivo}-{ano}", url=PAGINAS[arquivo], ano=ano, arquivo=arquivo, coletado_em=texto)


def coleta_lida(coletor, arquivo: str, ano: int) -> dict | None:
    """Registro `coleta_arquivo` de `arquivo` no ano (o ano foi lido) ou None."""
    return next((r for r in coletor.armazem.ler(coletor.CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def encerrado(coletor, arquivo: str, ano: int) -> bool:
    """Ano anterior ao passado já lido: não muda mais e não é baixado de novo."""
    return ano < coletor.hoje.year - 1 and coleta_lida(coletor, arquivo, ano) is not None


def pular_ano(coletor, arquivo: str, ano: int) -> bool:
    """Ano já lido que não precisa de nova volta: o encerrado sempre; o anterior ao corrente, fora da releitura completa."""
    return coleta_lida(coletor, arquivo, ano) is not None and (ano < coletor.hoje.year - 1 or (ano < coletor.hoje.year and not coletor.completa))


# ---------------------------------------------------------------- rede

def pegar(c, url: str, **params):
    """GET (ritmo, proxy e prazo são da base); a API responde 403 a rajadas: espera e tenta de novo."""
    for tentativa in range(4):
        try:
            return c.get(url, params=params, timeout=TIMEOUT)
        except Exception as e:  # noqa: BLE001
            status = getattr(getattr(e, "response", None), "status_code", None)
            if status != 403 or tentativa == 3:
                raise
            time.sleep(PAUSA_403 * (tentativa + 1))


def pegar_json(c, caminho: str, **params):
    return pegar(c, f"{API}/{caminho}", **params).json()


def pegar_html(c, url: str) -> str:
    return pegar(c, url).text


def paginar(c, caminho: str, **params) -> list:
    """Junta as páginas (`pagina=1, 2, ...`, 10 itens cada) até somar `TotalLinhas` ou vir uma vazia ou repetida."""
    itens, vistos = [], set()
    for pagina in range(1, MAX_PAGINAS + 1):
        r = pegar(c, f"{API}/{caminho}", pagina=pagina, **params)
        dados = r.json()
        if not dados:
            break
        chave = dados[0].get("id")
        if chave is not None and chave in vistos:
            break
        vistos.add(chave)
        itens.extend(dados)
        total = r.headers.get("TotalLinhas")
        if total and total.isdigit() and len(itens) >= int(total):
            break
    return itens


# ---------------------------------------------------------------- textos

def texto_html(trecho: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", trecho or "")).split())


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


def campos_vazios(obj: dict, campos, rotulo: str) -> list[str]:
    return [f"{rotulo} sem {c}" for c in campos if not obj.get(c)]


def float_ou_zero(v) -> float:
    return normalizar.valor_br(v) or 0.0


def ids_unicos(chaves: list[str]) -> list[str]:
    """Um id por chave: a chave se é nova; "chave#2", "chave#3"... se já saiu."""
    vistos = set()
    saida = []
    for chave in chaves:
        id_fonte, n = chave, 1
        while id_fonte in vistos:
            n += 1
            id_fonte = f"{chave}#{n}"
        vistos.add(id_fonte)
        saida.append(id_fonte)
    return saida


def sem_none(**campos) -> dict:
    return {k: v for k, v in campos.items() if v is not None}


def meses_do_ano(hoje: date, ano: int) -> list[int]:
    return list(range(1, (hoje.month if ano == hoje.year else 12) + 1))


def meses_a_ler(c, tipo: str, ano: int) -> list[int]:
    """Meses do ano que faltam no armazém (despesas do `tipo`) ou estão entre os `MESES_RECENTES`; na releitura completa, todos até o mês corrente."""
    todos = meses_do_ano(c.hoje, ano)
    if c.completa:
        return todos
    novos = meses_recentes(c.hoje, MESES_RECENTES)
    feitos = {d["mes"] for d in c.armazem.ler(c.CHAVE, "despesa", ano) if d["tipo"] == tipo and d.get("mes") is not None and (ano, d["mes"]) not in novos}
    return [m for m in todos if m not in feitos]


# ---------------------------------------------------------------- arquivo antigo

def ler(caminho: Path, padrao=None):
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else padrao


def escrever(caminho: Path, obj) -> None:
    """Arquivo no formato antigo de `dados/`: JSON compacto com as chaves ordenadas."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def por_ordem(registros):
    return sorted(registros, key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))


def trocar(c, modelo, entidade: str, ano: int | None, novos: list, manter) -> None:
    """Troca o ano da entidade e mantém o que `manter(dict)` aceita, de outras origens que dividem o arquivo."""
    mantidos = [modelo.model_validate(d) for d in c.armazem.ler(c.CHAVE, entidade, ano) if manter(d)]
    c.substituir(entidade, ano, mantidos + list(novos))
    c.contagem[entidade] -= len(mantidos)


def trocar_despesas(c, ano: int, tipo: str, novas: list[Despesa]) -> None:
    trocar(c, Despesa, "despesa", ano, novas, lambda d: d["tipo"] != tipo)


# ---------------------------------------------------------------- deputados

def parlamentar(d: dict, ordem: int) -> Parlamentar:
    """Um item do `deputados.json` antigo como `Parlamentar`."""
    return Parlamentar(fonte_id=F_PORTAL, id_fonte=str(d["id"]), url=d.get("fonte"), casa=CASA, uf=UF, nome=d["nome"], nome_civil=d.get("nomeCivil"),
                       partido=d.get("partido"), foto=d.get("foto"), legislatura=LEGISLATURA, email=d.get("email"),
                       detalhes={"titular": d.get("titular", True), "ordem": ordem})


def item_deputado(r: dict) -> dict:
    return {"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
            "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}


def deputados(coletor) -> list[dict]:
    """Deputados gravados pela etapa `deputados`, no formato do `deputados.json` antigo."""
    return [item_deputado(r) for r in por_ordem(coletor.armazem.ler(coletor.CHAVE, "parlamentar"))]


# ---------------------------------------------------------------- despesas

def verbas(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens do `verbas_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = [f"verba|{i['idDeputado']}|{i.get('mes')}" for i in itens]
    saida = []
    for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True)):
        detalhes = {"ordem": ordem, **sem_none(apresentado=i.get("apresentado"))}
        saida.append(Despesa(fonte_id=F_TRANSP, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="verba", parlamentar=i["idDeputado"], ano=ano,
                             mes=i.get("mes"), valor=i.get("valor"), categoria=i.get("categoria"), detalhes=detalhes))
    return saida


def item_verba(r: dict) -> dict:
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "categoria": r.get("categoria"), "fornecedor": None, "cnpj": None, "valor": r.get("valor"),
            "apresentado": (r.get("detalhes") or {}).get("apresentado"), "fonte": r.get("url")}


def _matricula(fonte) -> str:
    m = re.search(r"matricula=([^&]*)", fonte or "")
    return m.group(1) if m else ""


def remuneracoes(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens do `remuneracao_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = [f"remuneracao|{i['idDeputado']}|{i.get('mes')}|{_matricula(i.get('fonte'))}" for i in itens]
    saida = []
    for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True)):
        detalhes = {"ordem": ordem, "componentes": i.get("componentes") or {}, "descontos": i.get("descontos") or {}, **sem_none(liquido=i.get("liquido"), status=i.get("status"))}
        saida.append(Despesa(fonte_id=F_TRANSP, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="remuneracao", parlamentar=i["idDeputado"], ano=ano,
                             mes=i.get("mes"), valor=i.get("bruto"), detalhes=detalhes))
    return saida


def item_remuneracao_gravado(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "bruto": r.get("valor"), "liquido": d.get("liquido"), "componentes": d.get("componentes") or {},
            "descontos": d.get("descontos") or {}, "status": d.get("status"), "fonte": r.get("url")}


def _fim_da_url(fonte) -> str:
    return (fonte or "").rstrip("/").rsplit("/", 1)[-1]


def diarias(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens do `diarias_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = [f"diaria|{_fim_da_url(i.get('fonte'))}|{i['idDeputado']}" for i in itens]
    saida = []
    for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True)):
        detalhes = {"ordem": ordem, **sem_none(dataFim=i.get("dataFim"), destino=i.get("destino"), motivo=i.get("motivo"))}
        saida.append(Despesa(fonte_id=F_TRANSP, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="diaria", parlamentar=i["idDeputado"], ano=ano,
                             data=i.get("data"), valor=i.get("valor"), detalhes=detalhes))
    return saida


def item_diaria(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "data": r.get("data"), "dataFim": d.get("dataFim"), "destino": d.get("destino"), "motivo": d.get("motivo"),
            "valor": r.get("valor"), "fonte": r.get("url")}


# ---------------------------------------------------------------- votações e requerimentos

def ano_da_votacao(v: dict) -> int:
    a = str(v.get("data") or "")[:4]
    return int(a) if a.isdigit() else 0


def votacao(pauta: str, v: dict) -> Votacao:
    detalhes = {"aprovada": bool(v.get("aprovada")), "sim": v.get("sim", 0), "nao": v.get("nao", 0), "abstencoes": v.get("abstencoes", 0)}
    return Votacao(fonte_id=F_TRANSP, id_fonte=str(pauta), url=v.get("fonte"), casa=CASA, data=v.get("data"), proposicao=f"votada|{pauta}", resultado=v.get("resultado"),
                   detalhes=detalhes)


def votos(pauta: str, v: dict) -> list[Voto]:
    ano = ano_da_votacao(v) or None
    lista = v.get("votos") or []
    saida = []
    for ordem, (par, id_fonte) in enumerate(zip(lista, ids_unicos([f"{pauta}|{dep}" for dep, _ in lista]), strict=True)):
        saida.append(Voto(fonte_id=F_TRANSP, id_fonte=id_fonte, votacao=str(pauta), parlamentar=par[0], voto=par[1], ano=ano, detalhes={"ordem": ordem}))
    return saida


def item_votacao(r: dict, registros_voto: list[dict]) -> dict:
    d = r.get("detalhes") or {}
    return {"data": r.get("data"), "idMateria": r["id_fonte"], "aprovada": d.get("aprovada", False), "resultado": r.get("resultado"), "sim": d.get("sim", 0),
            "nao": d.get("nao", 0), "abstencoes": d.get("abstencoes", 0), "votos": [[v["parlamentar"], v["voto"]] for v in por_ordem(registros_voto)], "fonte": r.get("url")}


def _numero(n) -> tuple[str | None, dict]:
    """(texto, detalhes): o número inteiro da fonte volta como inteiro; texto de outro tipo leva a marca `numeroTexto`."""
    if n is None:
        return None, {}
    return str(n), ({} if isinstance(n, int) and not isinstance(n, bool) else {"numeroTexto": True})


def _numero_antigo(r: dict):
    n = r.get("numero")
    if n is None or (r.get("detalhes") or {}).get("numeroTexto") or not n.isdigit():
        return n
    return int(n)


def materia_votada(pauta: str, m: dict) -> Proposicao:
    numero, extra = _numero(m.get("numero"))
    return Proposicao(fonte_id=F_TRANSP, id_fonte=f"votada|{pauta}", url=f"{VOTACOES_PAGINA}?tipo=detalhes", casa=CASA, tipo=m.get("tipo"), numero=numero, ano=m.get("ano"),
                      ementa=m.get("ementa"), detalhes={**extra, **sem_none(tipoDescricao=m.get("tipoDescricao"))})


def item_materia_votada(r: dict) -> dict:
    return {"tipo": r.get("tipo"), "tipoDescricao": (r.get("detalhes") or {}).get("tipoDescricao"), "numero": _numero_antigo(r), "ano": r.get("ano"), "ementa": r.get("ementa")}


def requerimento(id_req: str, m: dict) -> Proposicao:
    numero, extra = _numero(m.get("numero"))
    detalhes = {**extra, "idsAutores": m.get("idsAutores") or [], "idsDeputados": m.get("idsDeputados") or [],
                **sem_none(tipoDescricao=m.get("tipoDescricao"), linkTexto=m.get("linkTexto"), emTramitacao=m.get("emTramitacao"))}
    return Proposicao(fonte_id=F_TRANSP, id_fonte=f"requerimento|{id_req}", url=m.get("fonte"), casa=CASA, tipo=m.get("tipo"), numero=numero, ano=m.get("ano"),
                      data=m.get("dataApresentacao"), ementa=m.get("ementa"), situacao=m.get("situacao"), detalhes=detalhes)


def item_requerimento(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"tipo": r.get("tipo"), "tipoDescricao": d.get("tipoDescricao"), "numero": _numero_antigo(r), "ano": r.get("ano"), "dataApresentacao": r.get("data"),
            "ementa": r.get("ementa"), "situacao": r.get("situacao"), "emTramitacao": d.get("emTramitacao"), "linkTexto": d.get("linkTexto"),
            "idsAutores": d.get("idsAutores") or [], "idsDeputados": d.get("idsDeputados") or [], "fonte": r.get("url")}


# ---------------------------------------------------------------- contratos e atas do órgão

TIPO_NOVO = {"contrato": "contrato", "ata_registro": "ata"}
TIPO_ANTIGO = {v: k for k, v in TIPO_NOVO.items()}
DETALHES_ORGAO = {"contrato": ("valorPago", "processo", "especie", "licitacao"), "ata_registro": ("carona", "licitacao")}


def item_orgao(tipo: str, id_fonte, *, fornecedor_nome, documento=None, valor=None, inicio=None, fim=None, objeto=None, numero=None, arquivos=(), fonte=None,
               **extra) -> tuple[str, dict]:
    """(id `ctr_`, item) de contrato ou ata do órgão, no formato do `orgao_<ano>.json` antigo. Só CNPJ fica: CPF de contratado pessoa física não é gravado."""
    nome = compactar(fornecedor_nome)
    doc = normalizar.documento(documento) if documento else None
    item = {"tipo": tipo, "idFonte": id_fonte, "numero": numero, "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome), "cnpj": doc[1] if doc and doc[0] == "cnpj" else None,
            "objeto": compactar(objeto), "inicio": inicio, "fim": fim, "valor": valor if isinstance(valor, (int, float)) or valor is None else normalizar.valor_br(valor),
            "arquivos": [a for a in arquivos if a.get("url")], "fonte": fonte, **extra}
    return ids_.gerar_id("ctr", f"{FONTE_ID}_{tipo}", id_fonte), item


def contrato(item: dict, ano: int) -> Contrato:
    """Item do `orgao_<ano>.json` antigo como `Contrato`."""
    detalhes = sem_none(**{k: item.get(k) for k in DETALHES_ORGAO[item["tipo"]]})
    if item.get("arquivos"):
        detalhes["arquivos"] = item["arquivos"]
    if isinstance(item["idFonte"], str):
        detalhes["idFonteTexto"] = True
    return Contrato(fonte_id=F_TRANSP, id_fonte=f"{item['tipo']}|{item['idFonte']}", url=item.get("fonte"), tipo=TIPO_NOVO[item["tipo"]], numero=item.get("numero"),
                    objeto=item.get("objeto"), fornecedor=item.get("fornecedor"), documento=item.get("cnpj"), valor=item.get("valor"), inicio=item.get("inicio"),
                    fim=item.get("fim"), ano=ano, detalhes=detalhes)


def item_contrato(r: dict) -> tuple[str, dict]:
    """`Contrato` gravado (dict do armazém) como (id `ctr_`, item) do `orgao_<ano>.json`."""
    d = r.get("detalhes") or {}
    tipo = TIPO_ANTIGO[r["tipo"]]
    texto = r["id_fonte"].partition("|")[2]
    id_fonte = texto if d.get("idFonteTexto") or not texto.isdigit() else int(texto)
    nome = r.get("fornecedor")
    item = {"tipo": tipo, "idFonte": id_fonte, "numero": r.get("numero"), "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome), "cnpj": r.get("documento"),
            "objeto": r.get("objeto"), "inicio": r.get("inicio"), "fim": r.get("fim"), "valor": r.get("valor"),
            "arquivos": [{"nome": a.get("nome"), "url": a.get("url")} for a in d.get("arquivos") or []], "fonte": r.get("url"),
            **{k: d.get(k) for k in DETALHES_ORGAO[tipo]}}
    if tipo == "ata_registro":
        item["carona"] = bool(d.get("carona"))
    return ids_.gerar_id("ctr", f"{FONTE_ID}_{tipo}", texto), item


# ---------------------------------------------------------------- regras da CEAP

def regra(r: dict) -> RegraRessarcimento:
    """`regras_ressarcimento.json` antigo como `RegraRessarcimento`."""
    return RegraRessarcimento(fonte_id=F_TRANSP, id_fonte="ceap", url=r.get("fonte") or LEGISLACOES_API, titulo=r.get("titulo"), ano_documento=r.get("ano"),
                              url_documento=r.get("url"), documentos=r.get("documentos") or [])


def item_regra(r: dict) -> dict:
    return {"url": r.get("url_documento"), "ano": r.get("ano_documento"), "titulo": r.get("titulo"), "fonte": r.get("url"), "documentos": r.get("documentos") or []}
