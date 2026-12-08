"""Constantes, registros e conversões que a coleta e a ponte com o formato antigo da Assembleia de Mato Grosso do Sul (ALEMS) usam.

Sem rede aqui além do portal (`pasta_do_portal` recebe o coletor). Tudo o que não tem campo no esquema vai em `detalhes`, com o nome de chave que o coletor antigo
gravava. Cada arquivo antigo de `dados/estaduais/MS/` vira registros (`registros`) e volta (`conteudo`); a coleta trabalha sempre no formato antigo do arquivo
(um dict) e o `guardar` o converte, então a coleta e a ponte dividem a mesma conversão:

- `deputados.json` -> `Parlamentar` (eleitos de 2022 do TSE; `id_fonte` = sequencial; `detalhes`: `titular`, `ordem`).
- `verbas_<ano>.json` (CEAP) -> `Despesa` `tipo` "verba" (`documento` = CNPJ ou CPF do fornecedor; `detalhes`: `documento` = número do comprovante, `ordem`).
- `remuneracao_<ano>.json` -> `Despesa` `tipo` "remuneracao" (`valor` = bruto; `id_fonte` = "<pdf>|<deputado>"; `detalhes`: `liquido`, `componentes`, `matricula`,
  `pdf`, `ordem`).
- `pautas_<ano>.json` -> `Sessao` (`id_fonte` = chave do item; "pauta" -> `tipo` "pauta", "atas" -> "ata", "ordem-do-dia" -> "sessao"; `detalhes`: os demais campos do
  item, entre eles `tipo` antigo, `prazoEmendas`, `arquivos`, `processos`, `idsDeputados`).
- `orgao_<ano>.json` -> `Contrato` (`tipo` "ata_adesao" vira "ata"; `id_fonte` = pasta do processo ou id do PDF; `detalhes`: `modalidade`, `titulo`, `arquivos`).
- `regras_ressarcimento.json` -> `RegraRessarcimento`.
- `ColetaArquivo`: `coletadoEm` e o resto do cabeçalho do arquivo (`fonte`, `completaEm`, `pdfs`, `vistos`, `atasEm`, `atasMeses`) em `detalhes`. É também o que diz que o
  ano foi lido (a lista pode ficar vazia e o arquivo não existir no armazém).
"""

import csv
import io
import json
import re
from datetime import date
from html import unescape
from pathlib import Path

from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.esquemas import Contrato, Despesa, Parlamentar, Sessao
from nucleo.esquemas.base import Registro

CHAVE = "estaduais-ms"
UF = "MS"
CASA = "alems"
LEGISLATURA = "2023-2027"
FONTE_ID = "alems_ms"   # string de fonte do coletor antigo: entra nos ids `ctr_`, não pode mudar
ANO_INICIAL = 2023
TIMEOUT = 90
TRANSP = "https://transparencia2.al.ms.gov.br"
CEAP_PAGINA = f"{TRANSP}/ceap"
CEAP_CSV = f"{TRANSP}/ceap/notas/exportar-csv?ano={{ano}}"
DIARIAS_PAGINA = f"{TRANSP}/consulta-diarias"
DIARIAS_CSV = f"{TRANSP}/consulta-diarias/exportar-csv?ano={{ano}}"
SITE = "https://al.ms.gov.br"
PAUTA_PAGINA = f"{SITE}/Pauta"
ORDEM_PAGINA = f"{SITE}/Ordemdodia"
PORTAL = "https://www.transparencia.al.ms.gov.br/pages/index.php/gerdocumento/{}"
TSE_PAGINA = "https://divulgacandcontas.tse.jus.br/divulga/#/home"
REMUNERACAO = 1201
ATAS_SESSAO = 2128
ATAS_ADESAO = 1887
REGRAS_PASTA = 5477
ORGAO_PASTA = 52
MODALIDADES = {"Inexigibilidade": 1230, "Dispensa": 1231, "Pregão": 1232, "Convite": 1234, "Tomada de Preço": 1235, "Concorrência": 1236}

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-ms.yaml)
F_DEPUTADOS = f"{CHAVE}.ms_tse"
F_TRANSP = f"{CHAVE}.ms_transparencia"
F_PAUTA = f"{CHAVE}.ms_pauta"
F_ANTIGO = f"{CHAVE}.ms_transparencia_antigo"

ARQUIVOS_COLETA = {"verbas": (F_TRANSP, CEAP_PAGINA), "pautas": (F_PAUTA, ORDEM_PAGINA), "remuneracao": (F_ANTIGO, PORTAL.format(REMUNERACAO)),
                   "orgao": (F_ANTIGO, PORTAL.format(ORGAO_PASTA))}
CAMPO_ITENS = {"verbas": "itens", "remuneracao": "itens", "pautas": "itens", "orgao": "itens"}


class ColetaArquivo(Registro):
    """`coletadoEm` de um arquivo antigo com ano; o resto do cabeçalho do arquivo vai em `detalhes`."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str | None = None


class RegraRessarcimento(Registro):
    """`regras_ressarcimento.json`: página da CEAP e ato da Mesa (links). O ano do documento vai em `ano_documento`."""

    ENTIDADE = "regra_ressarcimento"
    titulo: str | None = None
    ano_documento: int | None = None
    url_documento: str | None = None
    documentos: list[dict] = []


def coleta_arquivo(arquivo: str, ano: int, dia, extras: dict) -> ColetaArquivo:
    fonte, pagina = ARQUIVOS_COLETA[arquivo]
    texto = dia.isoformat() if isinstance(dia, date) else dia
    return ColetaArquivo(fonte_id=fonte, id_fonte=f"{arquivo}-{ano}", url=pagina, ano=ano, arquivo=arquivo, coletado_em=texto, detalhes=extras)


def coleta_lida(armazem, arquivo: str, ano: int) -> dict | None:
    """Registro `coleta_arquivo` de `arquivo` no ano (o ano foi lido, mesmo com lista vazia) ou None."""
    return next((r for r in armazem.ler(CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def encerrado(c, arquivo: str, ano: int) -> bool:
    """Ano anterior ao passado já lido: não muda mais e não é baixado de novo."""
    return ano < c.hoje.year - 1 and coleta_lida(c.armazem, arquivo, ano) is not None


# ---------------------------------------------------------------- textos

def compactar(texto) -> str | None:
    """Espaços compactados; vazio vira None."""
    return " ".join((texto or "").split()) or None


def faltando(presentes, esperadas, rotulo: str) -> list[str]:
    return [f"{rotulo} sem a coluna {c}" for c in esperadas if c not in presentes]


def campos_vazios(obj: dict, campos, rotulo: str) -> list[str]:
    return [f"{rotulo} sem {c}" for c in campos if obj.get(c) in (None, "")]


def ids_unicos(chaves: list[str]) -> list[str]:
    """Um id por chave: a chave se é nova; "chave#2", "chave#3"... se já saiu (a fonte repete linhas idênticas e as duas valem)."""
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


def decodificar(conteudo: bytes) -> str:
    """UTF-8 ou, se não for, cp1252."""
    try:
        return conteudo.decode("utf-8")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252", errors="replace")


def fornecedor(nome, doc=None) -> dict:
    """{fornecedor, cnpj}: nome com espaços compactados; documento só com dígitos válidos (CNPJ ou CPF, como o coletor antigo gravava)."""
    achado = normalizar.documento(doc)
    return {"fornecedor": compactar(nome), "cnpj": achado[1] if achado else None}


def linhas_csv(texto: str, cabecalho_em: str) -> list[dict]:
    """Linhas do CSV com ';' como dicts de cabeçalho sem acento; ignora o que vem antes da linha com `cabecalho_em`."""
    todas = list(csv.reader(io.StringIO(texto.lstrip("﻿")), delimiter=";"))
    inicio = next((i for i, linha in enumerate(todas) if cabecalho_em in [normalizar.sem_acento(x).upper() for x in linha]), None)
    if inicio is None:
        return []
    cab = [normalizar.sem_acento(x).upper() for x in todas[inicio]]
    return [dict(zip(cab, linha, strict=False)) for linha in todas[inicio + 1:] if any(x.strip() for x in linha)]


# ---------------------------------------------------------------- portal antigo (gerdocumento): pastas e PDFs

def baixar_html(c, url: str) -> str:
    return decodificar(c.baixar(url, timeout=TIMEOUT))


def ler_pasta(html: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """([(id da subpasta, título)], [(título, url do PDF)]) do HTML de uma pasta do portal antigo (texto em UTF-8; título com caractere
    inválido na própria fonte fica como veio)."""
    pastas, arquivos = [], []
    for linha in re.findall(r"<tr>(.*?)</tr>", html[html.find("<tbody>"):], re.S):
        sub = re.search(r'<a href="(\d+)"(?:[^>"]|"[^"]*")*>(.*?)</a>', linha, re.S)
        pdf = re.search(r'href="(https?://[^"]*/uploads/[^"]+)"', linha)
        celulas = re.findall(r"<td[^>]*>(.*?)</td>", linha, re.S)
        if sub:
            pastas.append((sub.group(1), compactar(unescape(re.sub(r"<[^>]+>", " ", sub.group(2))).replace("\xa0", " ").replace("+", " ")) or ""))
        elif pdf and len(celulas) > 1:
            arquivos.append((compactar(unescape(re.sub(r"<[^>]+>", "", celulas[1]))) or "", pdf.group(1)))
    return pastas, arquivos


def pasta_do_portal(c, pasta: int | str) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    return ler_pasta(baixar_html(c, PORTAL.format(pasta)))


def pasta_do_ano(c, raiz: int | str, ano: int) -> str | None:
    return next((pid for pid, titulo in pasta_do_portal(c, raiz)[0] if titulo.strip() == str(ano)), None)


def id_do_pdf(url: str) -> str:
    return url.rsplit("/", 1)[-1].rsplit(".", 1)[0]


def pdf_arquivo(titulo: str, url: str) -> dict:
    return {"nome": titulo, "url": url, "data": None}


def pdfs_sob(c, pasta: str, profundidade: int = 1) -> list[tuple[str, str]]:
    pastas, arquivos = pasta_do_portal(c, pasta)
    if profundidade:
        for pid, _ in pastas:
            arquivos += pdfs_sob(c, pid, profundidade - 1)
    return arquivos


# ---------------------------------------------------------------- arquivo antigo

def ler(caminho: Path, padrao=None):
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else padrao


def escrever(caminho: Path, obj) -> None:
    """Arquivo no formato antigo de `dados/`: JSON compacto com as chaves ordenadas."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")


# ---------------------------------------------------------------- deputados

def parlamentar(d: dict, ordem: int) -> Parlamentar:
    """Um item do `deputados.json` antigo como `Parlamentar`."""
    return Parlamentar(fonte_id=F_DEPUTADOS, id_fonte=str(d["id"]), url=d.get("fonte"), casa=CASA, uf=UF, nome=d["nome"], nome_civil=d.get("nomeCivil"),
                       partido=d.get("partido"), foto=d.get("foto"), legislatura=LEGISLATURA, email=d.get("email"),
                       detalhes={"titular": d.get("titular", True), "ordem": ordem})


def item_deputado(r: dict) -> dict:
    return {"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
            "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}


def deputados(c) -> list[dict]:
    """Deputados gravados pela etapa `deputados`, no formato do `deputados.json` antigo."""
    registros_ = sorted(c.armazem.ler(CHAVE, "parlamentar"), key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))
    return [item_deputado(r) for r in registros_]


# ---------------------------------------------------------------- itens de cada arquivo -> registros

def _despesas_verba(itens: list[dict], ano: int) -> list[Despesa]:
    chaves = ["|".join(str(i.get(k)) for k in ("idDeputado", "mes", "emissao", "documento", "cnpj", "valor", "categoria")) for i in itens]
    saida = []
    for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True)):
        saida.append(Despesa(fonte_id=F_TRANSP, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="verba", parlamentar=i["idDeputado"], ano=ano, mes=i.get("mes"),
                             data=i.get("emissao"), valor=i.get("valor"), categoria=i.get("categoria"), fornecedor=i.get("fornecedor"), documento=i.get("cnpj"),
                             detalhes={"documento": i.get("documento"), "ordem": ordem}))
    return saida


def _item_verba(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "categoria": r.get("categoria"), "fornecedor": r.get("fornecedor"), "cnpj": r.get("documento"),
            "valor": r.get("valor"), "documento": d.get("documento"), "emissao": r.get("data"), "fonte": r.get("url")}


def _despesas_remuneracao(itens: list[dict], ano: int) -> list[Despesa]:
    saida = []
    for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos([f"{i.get('pdf')}|{i['idDeputado']}" for i in itens]), strict=True)):
        saida.append(Despesa(fonte_id=F_ANTIGO, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="remuneracao", parlamentar=i["idDeputado"], ano=ano,
                             mes=i.get("mes"), valor=i.get("bruto"),
                             detalhes={"liquido": i.get("liquido"), "componentes": i.get("componentes"), "matricula": i.get("matricula"), "pdf": i.get("pdf"),
                                       "ordem": ordem}))
    return saida


def _item_remuneracao(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "bruto": r.get("valor"), "liquido": d.get("liquido"), "componentes": d.get("componentes"),
            "matricula": d.get("matricula"), "pdf": d.get("pdf"), "fonte": r.get("url")}


TIPO_SESSAO = {"pauta": "pauta", "atas": "ata", "ordem-do-dia": "sessao"}
TIPO_ANTIGO_SESSAO = {"pauta": "pauta", "ata": "atas", "sessao": "ordem-do-dia"}


def _sessoes(itens: dict, ano: int) -> list[Sessao]:
    saida = []
    for chave, i in itens.items():
        fonte_id = F_ANTIGO if i["tipo"] == "atas" else F_PAUTA
        detalhes = {k: v for k, v in i.items() if k not in ("titulo", "data", "fonte")}
        saida.append(Sessao(fonte_id=fonte_id, id_fonte=chave, url=i.get("fonte"), ano=ano, casa=CASA, data=i.get("data"), tipo=TIPO_SESSAO[i["tipo"]],
                            titulo=i.get("titulo"), detalhes=detalhes))
    return saida


def _item_sessao(r: dict) -> tuple[str, dict]:
    return r["id_fonte"], {"titulo": r.get("titulo"), "data": r.get("data"), "fonte": r.get("url"), **(r.get("detalhes") or {})}


TIPO_CONTRATO = {"contrato": "contrato", "ata_adesao": "ata"}
TIPO_ANTIGO = {v: k for k, v in TIPO_CONTRATO.items()}


def _contratos(itens: dict, ano: int) -> list[Contrato]:
    saida = []
    for i in itens.values():
        detalhes = {k: i[k] for k in ("modalidade", "titulo") if k in i}
        detalhes["arquivos"] = i.get("arquivos") or []
        saida.append(Contrato(fonte_id=F_ANTIGO, id_fonte=str(i["idFonte"]), url=i.get("fonte"), orgao=CASA, tipo=TIPO_CONTRATO[i["tipo"]], numero=i.get("numero"),
                              objeto=i.get("objeto"), fornecedor=i.get("fornecedor"), documento=i.get("cnpj"), valor=i.get("valor"), inicio=i.get("inicio"),
                              fim=i.get("fim"), ano=ano, detalhes=detalhes))
    return saida


def _item_contrato(r: dict) -> tuple[str, dict]:
    d = r.get("detalhes") or {}
    tipo = TIPO_ANTIGO[r["tipo"]]
    nome = r.get("fornecedor")
    item = {"tipo": tipo, "idFonte": r["id_fonte"], "numero": r.get("numero"), "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome), "cnpj": r.get("documento"),
            "objeto": r.get("objeto"), "inicio": r.get("inicio"), "fim": r.get("fim"), "valor": r.get("valor"), "arquivos": d.get("arquivos") or [],
            "fonte": r.get("url"), "ano": r.get("ano"), **{k: d[k] for k in ("modalidade", "titulo") if k in d}}
    return ids_.gerar_id("ctr", f"{FONTE_ID}_{tipo}", r["id_fonte"]), item


def item_orgao(tipo: str, id_fonte, *, objeto, arquivos, fonte, numero=None, **extra) -> tuple[str, dict]:
    """(id `ctr_`, item) de contrato ou ata de adesão do órgão (o portal não traz fornecedor nem valor): título e links dos PDFs."""
    if tipo not in TIPO_CONTRATO:
        raise ValueError(f"tipo de item do órgão desconhecido: {tipo}")
    item = {"tipo": tipo, "idFonte": id_fonte, "numero": numero, "fornecedor": None, "nomeChave": normalizar.nome_chave(None), "cnpj": None, "objeto": compactar(objeto),
            "inicio": None, "fim": None, "valor": None, "arquivos": [a for a in arquivos if a.get("url")], "fonte": fonte, **extra}
    return ids_.gerar_id("ctr", f"{FONTE_ID}_{tipo}", id_fonte), item


# ---------------------------------------------------------------- arquivo antigo <-> registros

def registros(arquivo: str, ano: int, dados: dict) -> list[Registro]:
    """Conteúdo de `<arquivo>_<ano>.json` antigo como registros (os itens e o `ColetaArquivo` do cabeçalho)."""
    itens = dados.get(CAMPO_ITENS[arquivo])
    feitos = {"verbas": lambda: _despesas_verba(itens or [], ano), "remuneracao": lambda: _despesas_remuneracao(itens or [], ano),
              "pautas": lambda: _sessoes(itens or {}, ano), "orgao": lambda: _contratos(itens or {}, ano)}[arquivo]()
    extras = {k: v for k, v in dados.items() if k not in (CAMPO_ITENS[arquivo], "coletadoEm")}
    return [*feitos, coleta_arquivo(arquivo, ano, dados.get("coletadoEm"), extras)]


def _itens(armazem, arquivo: str, ano: int):
    if arquivo in ("verbas", "remuneracao"):
        tipo = "verba" if arquivo == "verbas" else "remuneracao"
        lidos = sorted((r for r in armazem.ler(CHAVE, "despesa", ano) if r["tipo"] == tipo), key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))
        return [(_item_verba if arquivo == "verbas" else _item_remuneracao)(r) for r in lidos]
    if arquivo == "pautas":
        return dict(_item_sessao(r) for r in sorted(armazem.ler(CHAVE, "sessao", ano), key=lambda r: r["id_fonte"]))
    return dict(_item_contrato(r) for r in sorted(armazem.ler(CHAVE, "contrato", ano), key=lambda r: r["id_fonte"]))


def conteudo(armazem, arquivo: str, ano: int) -> dict | None:
    """`<arquivo>_<ano>.json` no formato antigo, refeito do armazém; None se o ano nunca foi lido."""
    coleta = coleta_lida(armazem, arquivo, ano)
    if coleta is None:
        return None
    return {"coletadoEm": coleta.get("coletado_em"), **(coleta.get("detalhes") or {}), CAMPO_ITENS[arquivo]: _itens(armazem, arquivo, ano)}


def guardar(c, arquivo: str, ano: int, dados: dict) -> None:
    """Troca o ano inteiro de `arquivo` no armazém pelo `dados` (formato antigo) e marca o ano como lido."""
    todos = registros(arquivo, ano, dados)
    itens, coleta = todos[:-1], todos[-1]
    if arquivo in ("verbas", "remuneracao"):
        tipo = "verba" if arquivo == "verbas" else "remuneracao"
        outros = [Despesa.model_validate(d) for d in c.armazem.ler(CHAVE, "despesa", ano) if d["tipo"] != tipo]
        c.substituir("despesa", ano, outros + itens)
    else:
        c.substituir("sessao" if arquivo == "pautas" else "contrato", ano, itens)
    c.gravar([coleta])


# ---------------------------------------------------------------- regras da verba

def regra(r: dict) -> RegraRessarcimento:
    """`regras_ressarcimento.json` antigo como `RegraRessarcimento`."""
    return RegraRessarcimento(fonte_id=F_ANTIGO, id_fonte="ceap", url=r.get("fonte"), titulo=r.get("titulo"), ano_documento=r.get("ano"), url_documento=r.get("url"),
                              documentos=r.get("documentos") or [])


def item_regra(r: dict) -> dict:
    return {"url": r.get("url_documento"), "ano": r.get("ano_documento"), "titulo": r.get("titulo"), "fonte": r.get("url"), "documentos": r.get("documentos") or []}
