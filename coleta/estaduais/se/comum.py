"""Constantes, registros e conversões que a coleta e a ponte com o formato antigo da Assembleia de Sergipe (Alese) usam.

Sem rede aqui: quem baixa é o `Coletor` (`self.get/json/baixar`). Tudo o que não tem campo no esquema vai em `detalhes`, com o nome de chave que o
coletor antigo gravava:

- `deputados.json` -> `Parlamentar` (`detalhes`: `titular`, `ordem`). `id_fonte` = id do Alese Legis; `url` = ficha.
- `verbas_<ano>.json` -> `Despesa` `tipo` "verba" (`categoria` = inciso do art. 4º como a fonte escreve; `detalhes`: `competencia`, `pdf`, `ordem`).
- `remuneracao_<ano>.json` -> `Despesa` `tipo` "remuneracao" (`valor` = bruto; `detalhes`: `liquido`, `componentes` {descontos}, `matricula`, `pdf`, `ordem`).
- `gabinete.json` -> `Servidor` (`gabinete_de` = id do deputado; `url` = PDF da folha; `detalhes`: `simbolo`, `admissao`).
- `orgao_<ano>.json` -> `Contrato` do portal (`fonte_id` F_CONTRATOS; `tipo` "ata_registro" vira "ata"; `id_fonte` = "<tipo antigo>|<slug do download>";
  `detalhes`: `arquivos` [{url, nome, data}], `titulo`).
- `pncp_<ano>.json` -> `Contrato` do PNCP (`fonte_id` F_PNCP; ver `coleta.adaptadores.pncp.itens_do_orgao`).
- `ColetaArquivo`: `coletadoEm` (e `completaEm`, `modificadoEm` em `atualizacao`) de `verbas`, `remuneracao`, `orgao`, `pncp` (por ano) e `gabinete` (sem ano). É
  também o que diz que o ano foi lido. `detalhes`: `pdfs` {id do PDF: mês} em `verbas` e `remuneracao`; `pdf`, `referencia` e `fonte` em `gabinete`.
"""

import json
import re
from datetime import date
from html import unescape
from io import BytesIO
from pathlib import Path

from coleta.adaptadores import pncp
from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.esquemas import Contrato, Despesa, Parlamentar, Servidor
from nucleo.esquemas.base import Registro

CHAVE = "estaduais-se"
UF = "SE"
CASA = "alese"
LEGISLATURA = "2023-2027"
HOME = "https://al.se.leg.br/"
FICHA = "https://aleselegis.al.se.leg.br/spl/parlamentar.aspx?id={}"
API_PAGINAS = HOME + "wp-json/wp/v2/pages?slug={}"
PAGINA = HOME + "portal-da-transparencia/"
PAGINAS = {"ressarcimento": ("ressarcimento-dos-deputados", PAGINA + "despesas/ressarcimento-dos-deputados/"),
           "folha": ("subsidio-e-remuneracoes", PAGINA + "recursos-humanos/subsidio-e-remuneracoes/"),
           "contratos": ("contratos", PAGINA + "contratos/")}
PDF = HOME + "download/{}/?wpdmdl={}"
FONTE_ID = "alese_se"   # string de fonte do coletor antigo: entra nos ids `ctr_`/`srv_`, não pode mudar
FONTE_PNCP = "alese_pncp"   # idem, contratos no PNCP
CNPJ_ORGAO = "13170840000144"
PRIMEIRO_ANO = 2023
PRIMEIRO_ANO_FOLHA = 2025   # a folha de 2023 e 2024 usa outro layout de PDF (matrícula de 5 dígitos, sem lotação em uma linha)
MESES_RECENTES = 2
MINUSCULAS = {"de", "da", "do", "das", "dos", "e"}

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-se.yaml)
F_SITE = f"{CHAVE}.se_deputados"
F_RESSARCIMENTO = f"{CHAVE}.se_ressarcimento"
F_FOLHA = f"{CHAVE}.se_folha"
F_CONTRATOS = f"{CHAVE}.se_contratos"
F_PNCP = f"{CHAVE}.se_pncp"

ARQUIVOS_COLETA = {"verbas": (F_RESSARCIMENTO, PAGINAS["ressarcimento"][1]), "remuneracao": (F_FOLHA, PAGINAS["folha"][1]),
                   "gabinete": (F_FOLHA, PAGINAS["folha"][1]), "orgao": (F_CONTRATOS, PAGINAS["contratos"][1]), "pncp": (F_PNCP, f"{pncp.SITE}/contratos")}


class ColetaArquivo(Registro):
    """`coletadoEm` (e `completaEm`, `modificadoEm`) de um arquivo antigo; `ano` None é o arquivo sem ano (`gabinete.json`)."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str | None = None
    completa_em: str | None = None
    atualizacao: str | None = None


def coleta_arquivo(arquivo: str, ano: int | None, dia, completa_em=None, atualizacao: str | None = None, **detalhes) -> ColetaArquivo:
    fonte, pagina = ARQUIVOS_COLETA[arquivo]
    texto = dia.isoformat() if isinstance(dia, date) else dia
    completa = completa_em.isoformat() if isinstance(completa_em, date) else completa_em
    return ColetaArquivo(fonte_id=fonte, id_fonte=f"{arquivo}-{'sem-ano' if ano is None else ano}", url=pagina, ano=ano, arquivo=arquivo, coletado_em=texto,
                         completa_em=completa, atualizacao=atualizacao, detalhes=detalhes)


def coleta_lida(coletor, arquivo: str, ano: int | None) -> dict | None:
    """Registro `coleta_arquivo` de `arquivo` no ano (o ano foi lido, mesmo com lista vazia) ou None."""
    return next((r for r in coletor.armazem.ler(coletor.CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def encerrado(coletor, arquivo: str, ano: int) -> bool:
    """Ano anterior ao passado em que o `arquivo` já foi lido: não muda mais e não é baixado de novo."""
    return ano < coletor.hoje.year - 1 and coleta_lida(coletor, arquivo, ano) is not None


# ---------------------------------------------------------------- textos

def titulo(nome: str | None) -> str:
    """'MARIA DA SILVA' -> 'Maria da Silva'."""
    palavras = (nome or "").lower().split()
    return " ".join(p if (i and p in MINUSCULAS) else p.capitalize() for i, p in enumerate(palavras))


def compactar(texto) -> str | None:
    """Espaços compactados; vazio vira None."""
    return " ".join((texto or "").split()) or None


def limpar(html: str | None) -> str:
    """Texto de um trecho de HTML: sem tags, entidades resolvidas e espaços compactados."""
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html or "")).split())


def sigla_partido(texto) -> str | None:
    return compactar(unescape(str(texto or "")).strip(" .-"))


def campos_vazios(obj: dict, campos, rotulo: str, vazios=None) -> list[str]:
    """Falhas de contrato "<rotulo> sem <campo>" para cada campo vazio de `obj`."""
    return [f"{rotulo} sem {c}" for c in campos if (not obj.get(c) if vazios is None else obj.get(c) in vazios)]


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


def url_pdf(arquivo: dict) -> str:
    return PDF.format(arquivo["slug"], arquivo["id"])


def texto_do_pdf(conteudo: bytes) -> list[str]:
    """Linhas de texto do PDF (todas as páginas), com `pypdf`."""
    from pypdf import PdfReader
    linhas = []
    for pagina in PdfReader(BytesIO(conteudo)).pages:
        linhas += (pagina.extract_text() or "").split("\n")
    return linhas


# ---------------------------------------------------------------- arquivo antigo

def ler(caminho: Path, padrao=None):
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else padrao


def escrever(caminho: Path, obj) -> None:
    """Arquivo no formato antigo de `dados/`: JSON compacto com as chaves ordenadas."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def por_ordem(registros) -> list[dict]:
    return sorted(registros, key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))


# ---------------------------------------------------------------- deputados

def parlamentar(d: dict, ordem: int) -> Parlamentar:
    """Um item do `deputados.json` antigo como `Parlamentar`."""
    return Parlamentar(fonte_id=F_SITE, id_fonte=str(d["id"]), url=d.get("fonte"), casa=CASA, uf=UF, nome=d["nome"], nome_civil=d.get("nomeCivil"),
                       partido=d.get("partido"), foto=d.get("foto"), legislatura=LEGISLATURA, email=d.get("email"),
                       detalhes={"titular": d.get("titular", True), "ordem": ordem})


def item_deputado(r: dict) -> dict:
    return {"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
            "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}


def deputados(coletor) -> list[dict]:
    """Deputados gravados pela etapa `deputados`, no formato do `deputados.json` antigo."""
    return [item_deputado(r) for r in por_ordem(coletor.armazem.ler(coletor.CHAVE, "parlamentar"))]


# ---------------------------------------------------------------- verbas (ressarcimento) e remuneração

def verbas(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens no formato do `verbas_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = [f"{i['pdf']}|{i['idDeputado']}|{i.get('categoria')}" for i in itens]
    return [Despesa(fonte_id=F_RESSARCIMENTO, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="verba", parlamentar=i["idDeputado"], ano=ano,
                    mes=i.get("mes"), valor=i.get("valor"), categoria=i.get("categoria"), fornecedor=i.get("fornecedor"), documento=i.get("cnpj"),
                    detalhes={"ordem": ordem, "competencia": i.get("competencia"), "pdf": i.get("pdf")})
            for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True))]


def item_verba(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "competencia": d.get("competencia"), "categoria": r.get("categoria"), "valor": r.get("valor"),
            "fornecedor": r.get("fornecedor"), "cnpj": r.get("documento"), "pdf": d.get("pdf"), "fonte": r.get("url")}


def remuneracoes(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens no formato do `remuneracao_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = [f"{i['pdf']}|{i.get('matricula')}|{i['idDeputado']}" for i in itens]
    return [Despesa(fonte_id=F_FOLHA, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="remuneracao", parlamentar=i["idDeputado"], ano=ano,
                    mes=i.get("mes"), valor=i.get("bruto"),
                    detalhes={"ordem": ordem, "liquido": i.get("liquido"), "componentes": i.get("componentes") or {}, "matricula": i.get("matricula"),
                              "pdf": i.get("pdf")})
            for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True))]


def item_remuneracao(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "bruto": r.get("valor"), "liquido": d.get("liquido"), "componentes": d.get("componentes") or {},
            "matricula": d.get("matricula"), "pdf": d.get("pdf"), "fonte": r.get("url")}


ITENS = {"verba": (verbas, item_verba), "remuneracao": (remuneracoes, item_remuneracao)}


def itens_gravados_de(registros, tipo: str) -> list[dict]:
    """Despesas `tipo` de `registros` (dicts do armazém) como itens do arquivo antigo, na ordem gravada."""
    _, item = ITENS[tipo]
    return [item(r) for r in por_ordem(d for d in registros if d["tipo"] == tipo)]


def itens_gravados(coletor, tipo: str, ano: int) -> list[dict]:
    """Despesas `tipo` do ano como itens do arquivo antigo, na ordem gravada."""
    return itens_gravados_de(coletor.armazem.ler(coletor.CHAVE, "despesa", ano), tipo)


def trocar_despesas(coletor, ano: int, tipo: str, itens: list[dict]) -> None:
    """Troca as despesas `tipo` do ano e mantém as dos outros tipos, que dividem o arquivo."""
    novas, _ = ITENS[tipo]
    mantidas = [Despesa.model_validate(d) for d in coletor.armazem.ler(coletor.CHAVE, "despesa", ano) if d["tipo"] != tipo]
    coletor.substituir("despesa", ano, mantidas + novas(itens, ano))
    coletor.contagem["despesa"] -= len(mantidas)


# ---------------------------------------------------------------- gabinete

def servidor(item: dict, url: str | None) -> Servidor:
    """Item do `gabinete.json` antigo como `Servidor`; `url` é o PDF da folha."""
    detalhes = {"simbolo": item.get("simbolo"), "admissao": item.get("admissao")}
    return Servidor(fonte_id=F_FOLHA, id_fonte=str(item["matricula"]), url=url, matricula=str(item["matricula"]), nome=item["nome"], cargo=item.get("cargo"),
                    gabinete_de=item["idDeputado"], detalhes={k: v for k, v in detalhes.items() if v is not None})


def item_servidor(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"id": ids_.gerar_id("srv", FONTE_ID, r["id_fonte"]), "idDeputado": r["gabinete_de"], "matricula": r["id_fonte"], "nome": r["nome"], "cargo": r.get("cargo"),
            "simbolo": d.get("simbolo"), "admissao": d.get("admissao")}


def ordem_gabinete(i: dict) -> tuple:
    return (i["idDeputado"], i["simbolo"] or "", i["nome"], i["matricula"])


# ---------------------------------------------------------------- contratos e atas do órgão (portal) e contratos do PNCP

TIPO_NOVO = {"contrato": "contrato", "ata_registro": "ata"}
TIPO_ANTIGO = {v: k for k, v in TIPO_NOVO.items()}


def item_portal(tipo: str, slug: str, nome: str, arquivos: list[dict]) -> tuple[str, dict]:
    """(id `ctr_`, item) de contrato ou ata do portal: só título e link (fornecedor e valor ficam dentro do PDF)."""
    item = {"tipo": tipo, "idFonte": slug, "numero": None, "fornecedor": None, "nomeChave": normalizar.nome_chave(None), "cnpj": None, "objeto": nome,
            "inicio": None, "fim": None, "valor": None, "arquivos": arquivos, "fonte": PAGINAS["contratos"][1], "titulo": nome}
    return ids_.gerar_id("ctr", f"{FONTE_ID}_{tipo}", slug), item


def contrato(item: dict, ano: int) -> Contrato:
    """Item do `orgao_<ano>.json` antigo como `Contrato`."""
    detalhes = {"arquivos": item["arquivos"]} if item.get("arquivos") else {}
    if item.get("titulo") is not None:
        detalhes["titulo"] = item["titulo"]
    return Contrato(fonte_id=F_CONTRATOS, id_fonte=f"{item['tipo']}|{item['idFonte']}", url=item.get("fonte"), tipo=TIPO_NOVO[item["tipo"]],
                    numero=item.get("numero"), objeto=item.get("objeto"), fornecedor=item.get("fornecedor"), documento=item.get("cnpj"), valor=item.get("valor"),
                    inicio=item.get("inicio"), fim=item.get("fim"), ano=ano, detalhes=detalhes)


def item_contrato(r: dict) -> tuple[str, dict]:
    """`Contrato` do portal gravado (dict do armazém) como (id `ctr_`, item) do `orgao_<ano>.json`."""
    d = r.get("detalhes") or {}
    tipo = TIPO_ANTIGO[r["tipo"]]
    id_fonte = r["id_fonte"].partition("|")[2]
    nome = r.get("fornecedor")
    item = {"tipo": tipo, "idFonte": id_fonte, "numero": r.get("numero"), "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome), "cnpj": r.get("documento"),
            "objeto": r.get("objeto"), "inicio": r.get("inicio"), "fim": r.get("fim"), "valor": r.get("valor"),
            "arquivos": [{"url": a.get("url"), "nome": a.get("nome"), "data": a.get("data")} for a in d.get("arquivos") or []], "fonte": r.get("url"),
            **({"titulo": d["titulo"]} if "titulo" in d else {})}
    return ids_.gerar_id("ctr", f"{FONTE_ID}_{tipo}", id_fonte), item


EXTRAS_PNCP = ("tipoContrato", "categoria", "processo", "assinatura")
ROTULO_PNCP = "Contrato no PNCP"


def contrato_pncp(item: dict, ano: int) -> Contrato:
    """Item do `pncp_<ano>.json` antigo como `Contrato` (mesmo resultado de `pncp.itens_do_orgao`)."""
    detalhes = {k: item[k] for k in EXTRAS_PNCP if item.get(k)}
    arquivos = item.get("arquivos") or []
    if arquivos and arquivos[0].get("data"):
        detalhes["publicacao"] = arquivos[0]["data"]
    return Contrato(fonte_id=F_PNCP, id_fonte=item["idFonte"], url=item.get("fonte"), tipo="contrato", numero=item.get("numero"), objeto=item.get("objeto"),
                    fornecedor=item.get("fornecedor"), documento=item.get("cnpj"), valor=item.get("valor"), inicio=item.get("inicio"), fim=item.get("fim"),
                    ano=ano, detalhes=detalhes)


def item_contrato_pncp(r: dict) -> tuple[str, dict]:
    """`Contrato` do PNCP gravado (dict do armazém) como (id `ctr_`, item) do `pncp_<ano>.json`."""
    d = r.get("detalhes") or {}
    link = r.get("url")
    arquivos = [{"url": link, "nome": ROTULO_PNCP, "data": d.get("publicacao")}] if link and link != pncp.SITE else []
    nome = r.get("fornecedor")
    item = {"tipo": "contrato", "idFonte": r["id_fonte"], "numero": r.get("numero"), "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome),
            "cnpj": r.get("documento"), "objeto": r.get("objeto"), "inicio": r.get("inicio"), "fim": r.get("fim"), "valor": r.get("valor"), "arquivos": arquivos,
            "fonte": link, **{k: d.get(k) for k in EXTRAS_PNCP}}
    return ids_.gerar_id("ctr", f"{FONTE_PNCP}_contrato", r["id_fonte"]), item


def trocar_contratos(coletor, ano: int, fonte_id: str, novos: list[Contrato]) -> None:
    """Troca os contratos do ano que vêm de `fonte_id` e mantém os da outra fonte (portal e PNCP dividem o arquivo)."""
    mantidos = [Contrato.model_validate(c) for c in coletor.armazem.ler(coletor.CHAVE, "contrato", ano) if c["fonte_id"] != fonte_id]
    coletor.substituir("contrato", ano, mantidos + list(novos))
    coletor.contagem["contrato"] -= len(mantidos)
