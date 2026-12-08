"""Constantes, conversões e registros da Assembleia de Pernambuco (Alepe), usados pela coleta e pela ponte com o formato antigo.

Sem rede aqui além de `baixar_json` (que usa `coletor.get`). O que não tem campo no esquema vai em `detalhes`, com o nome de chave que o coletor antigo gravava:

- `deputados.json` -> `Parlamentar` (`detalhes`: `titular`, `ordem`; `url` = a `fonte` do deputado). `id_fonte` = id da lista da legislatura, ou "sem-<nome>" quando
  o deputado em exercício não está nela.
- `verbas_<ano>.json` -> `Despesa` `tipo` "verba" (`parlamentar` = idDeputado; `documento` = cnpj; `detalhes`: `tipo` (Pedido/Complemento), `numero`, `docid`,
  `ordem`). `id_fonte` = "<deputado>|<mes>|<docid>|<n>".
- `materias_<ano>.json` -> `Proposicao` (`id_fonte` = "<tipo>-<docid>"; `autores` = idsAutores = idsDeputados; `detalhes`: `tipoDescricao`, `emTramitacao`, `linkTexto`).
- `gabinete.json` -> `Servidor` (`gabinete_de` = idDeputado, `cargo` = simbolo; `detalhes`: `vinculo`). `id_fonte` = "<deputado>|<simbolo>|<nome>|<vinculo>", "#2"... se repetir.
- `orgao_<ano>.json` -> `Contrato` (`id_fonte` = idFonte antigo; `ano` = o do arquivo; `detalhes`: `modalidade`, `licitacao`). O id `ctr_` se refaz com
  `ids.gerar_id("ctr", "alepe_pe_contrato", id_fonte)`.
- `ColetaArquivo`: `coletadoEm` de `verbas`, `materias`, `gabinete` e `orgao` (e diz que o ano foi lido, mesmo sem itens).
"""

import html as html_lib
import json
import re
from datetime import date
from html import unescape

from defusedxml import ElementTree as ET

from nucleo import normalizar
from nucleo.esquemas import Contrato, Despesa, Parlamentar, Proposicao, Servidor
from nucleo.esquemas.base import Registro
from nucleo.esquemas.legislativo import Autor

CHAVE = "estaduais-pe"
UF = "PE"
CASA = "alepe"
ORGAO = "ALEPE"
LEGISLATURA = "2023-2027"
FONTE_ID = "alepe_pe"   # string de fonte do coletor antigo: entra nos ids `ctr_`, não pode mudar
PORTAL = "https://www.alepe.pe.gov.br/servicos/transparencia"
API = "https://dadosabertos.alepe.pe.gov.br/api/v1"
SITE = "https://www.alepe.pe.gov.br"
DEPUTADOS_URL = f"{PORTAL}/dep/deputados.php?leg=-16"
PARLAMENTARES_URL = f"{API}/parlamentares/?formato=json"
RUBRICAS_URL = f"{PORTAL}/adm/verbaindenizatoria-rubricas.php"
MESES_URL = f"{PORTAL}/adm/verbaindenizatoria-dep-meses.php"
LANCAMENTOS_URL = f"{PORTAL}/adm/verbaindenizatoria.php"
NOTAS_URL = f"{PORTAL}/adm/verbaindenizatorianotas.php"
VERBA_PAGINA = "https://transparencia.alepe.pe.gov.br/financas/verbas-indenizatorias"
PROPOSICOES_PAGINA = "https://transparencia.alepe.pe.gov.br/proposicoes"
TIPOS_PROPOSICAO = ("projetos", "indicacoes", "requerimentos")
SERVIDORES_URL = f"{API}/servidores/?formato=json"
CONTRATOS_URL = f"{API}/contratos/?formato=json"
CONTRATOS_PAGINA = CONTRATOS_URL   # a tela do portal é SPA, sem endereço próprio
SERVIDORES_PAGINA = SERVIDORES_URL
LOTACAO_GABINETE = re.compile(r"^\s*GAB\.?\s*DEP\.?\s+(.+)$", re.I)
PRIMEIRO_ANO = 2023
MESES_RECENTES = 2
LIMITE_EMENTA = 400
EM_PARALELO = 2
TIPOS_LANCAMENTO = {"P": "Pedido", "C": "Complemento"}
SIGLA_TIPO = {"projetos": "PROJ", "indicacoes": "IND", "requerimentos": "REQ"}
NOME_TIPO = {"indicacoes": "Indicação", "requerimentos": "Requerimento"}
TAG_PROPOSICAO = {"projetos": "projeto", "indicacoes": "indicacao", "requerimentos": "requerimento"}

# `fonte_id` dos registros: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-pe.yaml)
F_DEPUTADOS = f"{CHAVE}.pe_deputados"
F_DADOS = f"{CHAVE}.pe_dadosabertos"
F_TRANSP = f"{CHAVE}.pe_transparencia"

PAGINAS = {"verbas": VERBA_PAGINA, "materias": PROPOSICOES_PAGINA, "gabinete": SERVIDORES_PAGINA, "orgao": CONTRATOS_PAGINA}


class ColetaArquivo(Registro):
    """Dia em que o arquivo antigo (`verbas_<ano>.json`, `gabinete.json`...) foi gravado (`coletadoEm`); também diz que o ano foi lido."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str | None = None


def coleta_arquivo(arquivo: str, ano: int | None, dia) -> ColetaArquivo:
    texto = dia.isoformat() if isinstance(dia, date) else dia
    fonte = F_TRANSP if arquivo == "verbas" else F_DADOS
    return ColetaArquivo(fonte_id=fonte, id_fonte=f"{arquivo}-{'sem-ano' if ano is None else ano}", url=PAGINAS[arquivo], ano=ano, arquivo=arquivo, coletado_em=texto)


def coleta_lida(coletor, arquivo: str, ano: int | None) -> dict | None:
    """Registro `coleta_arquivo` de `arquivo` no ano (o ano foi lido, mesmo sem itens) ou None."""
    return next((r for r in coletor.armazem.ler(coletor.CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def encerrado(coletor, arquivo: str, ano: int) -> bool:
    """Ano anterior ao passado já lido: não muda mais e não é baixado de novo."""
    return ano < coletor.hoje.year - 1 and coleta_lida(coletor, arquivo, ano) is not None


# ---------------------------------------------------------------- texto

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


def limpar_texto(texto: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html_lib.unescape(html_lib.unescape(texto or ""))).split())


def campos_vazios(obj, campos, rotulo: str, vazios=None) -> list[str]:
    """Falhas de contrato "<rotulo> sem <campo>" para cada campo vazio de `obj`; `vazios` lista os valores que contam como vazio (padrão: qualquer valor falso)."""
    return [f"{rotulo} sem {c}" for c in campos if (not obj.get(c) if vazios is None else obj.get(c) in vazios)]


def inteiro(texto) -> str | None:
    """"18.00" -> "18" (a API manda número como texto com casas decimais)."""
    try:
        return str(int(float(texto)))
    except (TypeError, ValueError):
        return None


def fornecedor(nome, doc=None) -> dict:
    """{fornecedor, cnpj} como a fonte trouxe, normalizados na entrada: nome com espaços compactados; documento só com dígitos, None se inválido."""
    achado = normalizar.documento(doc)
    return {"fornecedor": compactar(nome), "cnpj": achado[1] if achado else None}


# ---------------------------------------------------------------- rede

def baixar_json(c, url: str, **params):
    """JSON de `url`, decodificado como UTF-8 (a Alepe manda o charset errado)."""
    r = c.get(url, params=params or None, timeout=60)
    return json.loads(r.content.decode("utf-8"))


def baixar_proposicoes(c, ano: int, tipo: str) -> list[dict]:
    conteudo = c.baixar(f"{API}/proposicoes/{tipo}/", params={"formato": "json", "ano": ano}, timeout=120)
    return parse_proposicoes(conteudo, tipo)


# ---------------------------------------------------------------- deputados

def montar_deputados(lista: list[dict], parlamentares: list[dict], ligar) -> list[dict]:
    """Em exercício = os `parlamentares` da API; o id e os dados vêm da lista da legislatura quando o nome casa (`ligar(nomes, deputados)` é o da base)."""
    base = [{"id": d["id"], "nome": normalizar.nome_limpo(d["nome"]), "nomeCivil": None, "partido": d.get("partido")} for d in lista]
    ligados = ligar([p["nomeParlamentar"] for p in parlamentares], base) if parlamentares else {}
    por_id = {d["id"]: d for d in lista}
    deputados = []
    for p in parlamentares:
        nome = normalizar.nome_limpo(p["nomeParlamentar"])
        achado = por_id.get(ligados.get(p["nomeParlamentar"]))
        if achado:
            foto = achado.get("foto")
            deputados.append({"id": achado["id"], "nome": nome, "nomeCivil": None, "foto": SITE + foto if foto else None,
                              "email": email(achado.get("email")), "titular": True, "partido": sigla_partido(p.get("partido") or achado.get("partido")),
                              "fonte": DEPUTADOS_URL})
        else:
            deputados.append({"id": "sem-" + re.sub(r"\W+", "-", normalizar.sem_acento(nome)), "nome": nome, "nomeCivil": None, "foto": None,
                              "email": None, "titular": True, "partido": sigla_partido(p.get("partido")), "fonte": PARLAMENTARES_URL})
    return deputados


def parlamentar(d: dict, ordem: int) -> Parlamentar:
    fonte = F_DEPUTADOS if d.get("fonte") == DEPUTADOS_URL else F_DADOS
    return Parlamentar(fonte_id=fonte, id_fonte=str(d["id"]), url=d.get("fonte"), casa=CASA, uf=UF, nome=d["nome"], nome_civil=d.get("nomeCivil"),
                       partido=d.get("partido"), foto=d.get("foto"), legislatura=LEGISLATURA, email=d.get("email"),
                       detalhes={"titular": d.get("titular", True), "ordem": ordem})


def item_deputado(r: dict) -> dict:
    return {"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
            "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}


def deputados_de(armazem) -> list[dict]:
    """Deputados do armazém, na ordem da coleta, no formato do `deputados.json` antigo."""
    registros = sorted(armazem.ler(CHAVE, "parlamentar"), key=lambda r: (r.get("detalhes") or {}).get("ordem", 0))
    return [item_deputado(r) for r in registros]


def deputados(coletor) -> list[dict]:
    """Deputados gravados pela etapa `deputados`, no formato do `deputados.json` antigo."""
    return deputados_de(coletor.armazem)


# ---------------------------------------------------------------- verba indenizatória

def itens_verba(lancamento: dict, notas: list[dict], id_deputado: str, ano: int, mes: int, rubricas: dict) -> list[dict]:
    tipo = TIPOS_LANCAMENTO.get(lancamento.get("tipo"), lancamento.get("tipo"))
    itens = []
    for n in notas:
        itens.append({"idDeputado": id_deputado, "mes": mes, "categoria": rubricas.get(n.get("rubrica")) or f"Rubrica {n.get('rubrica')}",
                      **fornecedor(n.get("empresa"), n.get("cnpj")), "valor": normalizar.valor_br(n.get("valor")),
                      "data": normalizar.data_br_iso(n.get("data") or "", inteiro=True), "tipo": tipo, "numero": lancamento.get("numero"),
                      "docid": lancamento.get("docid"), "fonte": VERBA_PAGINA})
    if not notas and lancamento.get("total") is not None:
        itens.append({"idDeputado": id_deputado, "mes": mes, "categoria": "Sem detalhamento", "fornecedor": None, "cnpj": None,
                      "valor": normalizar.valor_br(lancamento.get("total")), "data": None, "tipo": tipo, "numero": lancamento.get("numero"),
                      "docid": lancamento.get("docid"), "fonte": VERBA_PAGINA})
    return itens


def ordenar_verbas(itens: list[dict]) -> list[dict]:
    return sorted(itens, key=lambda i: (i["mes"], str(i["idDeputado"]), str(i["docid"]), i["data"] or ""))


def despesas(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens de verba (já na ordem do arquivo antigo) como `Despesa`; `detalhes.ordem` guarda a posição."""
    vistos: dict[tuple, int] = {}
    registros = []
    for ordem, i in enumerate(itens):
        grupo = (i["idDeputado"], i["mes"], i["docid"])
        n = vistos[grupo] = vistos.get(grupo, 0) + 1
        registros.append(Despesa(
            fonte_id=F_TRANSP, id_fonte=f"{i['idDeputado']}|{i['mes']}|{i['docid']}|{n}", url=i.get("fonte"), casa=CASA, tipo="verba",
            parlamentar=str(i["idDeputado"]), ano=ano, mes=i["mes"], data=i.get("data"), valor=i.get("valor"), categoria=i.get("categoria"),
            fornecedor=i.get("fornecedor"), documento=i.get("cnpj"),
            detalhes={"tipo": i.get("tipo"), "numero": i.get("numero"), "docid": i.get("docid"), "ordem": ordem}))
    return registros


def item_verba(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "categoria": r.get("categoria"), "fornecedor": r.get("fornecedor"), "cnpj": r.get("documento"),
            "valor": r.get("valor"), "data": r.get("data"), "tipo": d.get("tipo"), "numero": d.get("numero"), "docid": d.get("docid"), "fonte": r.get("url")}


# ---------------------------------------------------------------- proposições

def parse_proposicoes(conteudo: bytes, tipo: str) -> list[dict]:
    raiz = ET.fromstring(conteudo)
    itens = []
    for p in raiz.iter(TAG_PROPOSICAO[tipo]):
        data = p.get("dataPublicacao") or ""
        itens.append({"docid": p.get("docid"), "numero": p.get("numero"), "ano": p.get("ano"), "tipo": p.get("tipo"), "subtipo": p.get("subtipo"),
                      "ementa": limpar_texto(p.get("ementa")), "data": normalizar.data_br_iso(data, inteiro=True),
                      "autores": [a.get("nome") for a in p.iter("autor") if a.get("tipo") == "DEPUTADO" and a.get("nome")]})
    return itens


def materias(proposicoes: list[dict], ids: dict, categoria: str) -> dict:
    achadas = {}
    for p in proposicoes:
        autores = sorted({ids[a] for a in p["autores"] if a in ids})
        if not autores:
            continue
        ementa = p["ementa"]
        if len(ementa) > LIMITE_EMENTA:
            ementa = ementa[:LIMITE_EMENTA].rsplit(" ", 1)[0] + "..."
        if categoria == "projetos":
            descricao = p["tipo"] or "Projeto"
        else:
            descricao = NOME_TIPO[categoria] + (f" ({p['subtipo']})" if p["subtipo"] else "")
        achadas[f"{categoria}-{p['docid']}"] = {
            "tipo": SIGLA_TIPO[categoria], "tipoDescricao": descricao,
            "numero": int(p["numero"]) if (p["numero"] or "").isdigit() else None, "ano": int(p["ano"]) if (p["ano"] or "").isdigit() else None,
            "dataApresentacao": p["data"], "ementa": ementa, "situacao": None, "emTramitacao": None, "linkTexto": None,
            "idsAutores": autores, "idsDeputados": autores, "fonte": PROPOSICOES_PAGINA}
    return achadas


def proposicao(chave: str, m: dict, nomes: dict, ano: int) -> Proposicao:
    """Uma matéria do `materias_<ano>.json` antigo; `nomes` = {id do deputado: nome} para o nome do autor."""
    autores = [Autor(nome=nomes.get(i, i), id_fonte=i) for i in m.get("idsAutores") or []]
    return Proposicao(fonte_id=F_DADOS, id_fonte=chave, url=m.get("fonte"), casa=CASA, tipo=m.get("tipo"),
                      numero=None if m.get("numero") is None else str(m["numero"]), ano=m.get("ano") or ano, ementa=m.get("ementa"),
                      data=m.get("dataApresentacao"), situacao=m.get("situacao"), autores=autores,
                      detalhes={"tipoDescricao": m.get("tipoDescricao"), "emTramitacao": m.get("emTramitacao"), "linkTexto": m.get("linkTexto")})


def item_materia(r: dict) -> dict:
    d = r.get("detalhes") or {}
    ids = [a["id_fonte"] for a in r.get("autores") or []]
    return {"tipo": r.get("tipo"), "tipoDescricao": d.get("tipoDescricao"), "numero": int(r["numero"]) if r.get("numero") is not None else None, "ano": r.get("ano"),
            "dataApresentacao": r.get("data"), "ementa": r.get("ementa"), "situacao": r.get("situacao"), "emTramitacao": d.get("emTramitacao"),
            "linkTexto": d.get("linkTexto"), "idsAutores": ids, "idsDeputados": ids, "fonte": r.get("url")}


# ---------------------------------------------------------------- gabinete

def servidores_do_gabinete(linhas: list[dict], deputados: list[dict], ligar) -> list[dict]:
    """Servidores lotados em "GAB.DEP. <nome>", só com lotação ligada a um único deputado; lideranças e diretorias ficam de fora.
    A fonte não publica matrícula nem salário por servidor. `ligar(nomes, deputados)` é o da base."""
    lotacoes = {l["NOME_LOTACAO"]: m.group(1).strip() for l in linhas if (m := LOTACAO_GABINETE.match(l.get("NOME_LOTACAO") or ""))}
    ligados = ligar(sorted(set(lotacoes.values())), deputados) if lotacoes else {}
    itens = []
    for l in linhas:
        id_dep = ligados.get(lotacoes.get(l.get("NOME_LOTACAO")))
        if id_dep and l.get("NOME"):
            itens.append({"idDeputado": id_dep, "nome": " ".join(l["NOME"].split()),
                          "simbolo": compactar(l.get("CARGO_NIVEL") or l.get("CARGO_EFETIVO")), "vinculo": compactar(l.get("VINCULO"))})
    return sorted(itens, key=lambda i: (i["idDeputado"], i["simbolo"] or "", i["nome"]))


def servidores(itens: list[dict]) -> list[Servidor]:
    vistos: dict[str, int] = {}
    registros = []
    for i in itens:
        base = f"{i['idDeputado']}|{i.get('simbolo') or ''}|{i['nome']}|{i.get('vinculo') or ''}"
        vistos[base] = vistos.get(base, 0) + 1
        registros.append(Servidor(fonte_id=F_DADOS, id_fonte=base if vistos[base] == 1 else f"{base}#{vistos[base]}", url=SERVIDORES_PAGINA, orgao=ORGAO,
                                  nome=i["nome"], cargo=i.get("simbolo"), gabinete_de=str(i["idDeputado"]), detalhes={"vinculo": i.get("vinculo")}))
    return registros


def item_servidor(r: dict) -> dict:
    return {"idDeputado": r["gabinete_de"], "nome": r["nome"], "simbolo": r.get("cargo"), "vinculo": (r.get("detalhes") or {}).get("vinculo")}


# ---------------------------------------------------------------- contratos do órgão

def contratos_por_ano(linhas: list[dict]) -> dict[int, dict]:
    """{ano: {idFonte: item}}. `numeroContrato` repete o CNPJ na maioria das linhas, então o id sai de CNPJ, licitação e início da vigência;
    o CNPJ perde o zero à esquerda (restaurado pela normalização do documento)."""
    por_ano: dict[int, dict] = {}
    for l in linhas:
        ano = inteiro(l.get("ano"))
        inicio = normalizar.data_iso((l.get("vigenciaInicio") or {}).get("date"))
        doc = inteiro(l.get("cpfCnpj")) or l.get("cpfCnpj")
        if not ano or int(ano) < PRIMEIRO_ANO:
            continue
        chave = "|".join(str(x or "") for x in (doc, inteiro(l.get("numeroLicitacao")), inteiro(l.get("anoLicitacao")), inicio))
        achado = normalizar.documento(doc) if doc else None
        nome = compactar(l.get("contratada"))
        item = {"tipo": "contrato", "idFonte": chave, "numero": None, "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome),
                "cnpj": achado[1] if achado and achado[0] == "cnpj" else None, "objeto": compactar(l.get("objeto")), "inicio": inicio,
                "fim": normalizar.data_iso((l.get("vigenciaFim") or {}).get("date")), "valor": normalizar.valor_br(l.get("valor")), "arquivos": [],
                "fonte": CONTRATOS_PAGINA, "modalidade": compactar(l.get("modalidade")),
                "licitacao": f"{inteiro(l['numeroLicitacao'])}/{inteiro(l.get('anoLicitacao'))}" if inteiro(l.get("numeroLicitacao")) else None}
        por_ano.setdefault(int(ano), {})[chave] = item
    return por_ano


def contrato(item: dict, ano: int) -> Contrato:
    return Contrato(fonte_id=F_DADOS, id_fonte=item["idFonte"], url=item.get("fonte"), orgao=ORGAO, tipo="contrato", numero=item.get("numero"),
                    objeto=item.get("objeto"), fornecedor=item.get("fornecedor"), documento=item.get("cnpj"), valor=item.get("valor"), inicio=item.get("inicio"),
                    fim=item.get("fim"), ano=ano, detalhes={"modalidade": item.get("modalidade"), "licitacao": item.get("licitacao")})


def item_contrato(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"tipo": "contrato", "idFonte": r["id_fonte"], "numero": r.get("numero"), "fornecedor": r.get("fornecedor"),
            "nomeChave": normalizar.nome_chave(r.get("fornecedor")), "cnpj": r.get("documento"), "objeto": r.get("objeto"), "inicio": r.get("inicio"),
            "fim": r.get("fim"), "valor": r.get("valor"), "arquivos": [], "fonte": r.get("url"), "modalidade": d.get("modalidade"), "licitacao": d.get("licitacao")}
