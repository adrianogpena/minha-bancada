"""Constantes, registros e conversões que a coleta e a ponte com o formato antigo da Câmara Legislativa do DF (CLDF) usam.

Sem rede aqui: quem baixa é o `Coletor` (`self.get/json/post/baixar`). Tudo o que não tem campo no esquema vai em `detalhes`, com o nome de chave que o
coletor antigo gravava:

- `deputados.json` -> `Parlamentar` (eleitos de 2022 do TSE; `id_fonte` = sequencial; `detalhes`: `titular`, `ordem`).
- `verbas_<ano>.json` -> `Despesa` `tipo` "verba" (`documento` = CNPJ do prestador; `detalhes`: `documento` = número do comprovante, `observacao`, `ordem`).
- `gabinete.json` -> `Servidor` (`gabinete_de` = id do deputado; `detalhes`: `simbolo`, `vinculo`, `admissao`).
- `orgao_<ano>.json` -> `Contrato` (`tipo` "ata_registro" vira "ata"; `id_fonte` = idFonte antigo = "<número>|<processo SEI>"; `detalhes`: `modalidade`, `processo`,
  `arquivos` [{url, nome, data}]).
- `licitacoes_<ano>.json` -> `Contrato` `tipo` "licitacao" (`id_fonte` = processo; `numero` = edital, `valor` = valorHomologado, `inicio` = data da sessão pública;
  `detalhes`: `processo`, `procedimento`, `modalidade`, `demandante`, `valorEstimado`, `referenciaDiario`, `situacao`, `arquivo`).
- `materias_<ano>.json` -> `Proposicao` (PLE; `id_fonte` = id da proposição no PLE; `detalhes`: `tipoDescricao`, `linkTexto`, `idsAutores`, `idsDeputados`, `emTramitacao`).
- `ColetaArquivo`: `coletadoEm` e `recursoModificadoEm` de `verbas`, `orgao`, `licitacoes` e `materias` por ano, e de `gabinete` (com a `referencia` AAAA-MM). É também
  o que diz que o ano foi lido (a lista pode ficar vazia e o arquivo não existir no armazém).
"""

import io
import json
import re
import zipfile
from datetime import date
from pathlib import Path
from xml.etree import ElementTree

from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.esquemas import Contrato, Despesa, Parlamentar, Proposicao, Servidor
from nucleo.esquemas.base import Registro
from nucleo.esquemas.legislativo import Autor

CHAVE = "estaduais-df"
UF = "DF"
CASA = "cldf"
LEGISLATURA = "2023-2026"
FONTE_ID = "df_cldf"   # string de fonte do coletor antigo: entra nos ids `ctr_`/`srv_`/`lic_`, não pode mudar
PRIMEIRO_ANO = 2023
SITE = "https://dados.cl.df.gov.br"
SLUG_VERBAS = "verbas-indenizatorias"
SLUG_SERVIDORES = "relacao-nominal-de-deputados-e-servidores"
SLUG_CONTRATOS = "contratos-atas-de-registro-de-preco-acordos-e-convenios"
SLUG_LICITACOES = "licitacoes"
CKAN_VERBAS, CKAN_SERVIDORES, CKAN_CONTRATOS, CKAN_LICITACOES = (f"{SITE}/api/3/action/package_show?id={s}" for s in
                                                                  (SLUG_VERBAS, SLUG_SERVIDORES, SLUG_CONTRATOS, SLUG_LICITACOES))
PAGINA_VERBAS, PAGINA_SERVIDORES, PAGINA_CONTRATOS, PAGINA_LICITACOES = (f"{SITE}/dataset/{s}" for s in
                                                                         (SLUG_VERBAS, SLUG_SERVIDORES, SLUG_CONTRATOS, SLUG_LICITACOES))
TSE_PAGINA = "https://divulgacandcontas.tse.jus.br/divulga/#/home"
PLE = "https://ple.cl.df.gov.br"
API_PLE = f"{PLE}/pleservico/api"
FILTRO_PLE = f"{API_PLE}/public/proposicao/filter"
DOCUMENTOS_PLE = f"{API_PLE}/public/proposicao/documento"
TIPOS_PLE_URL = f"{API_PLE}/public/tipo-proposicao/ativas"
PAGINA_DOCUMENTO_PLE = f"{PLE}/#/visualizar-documento/"
NS_XLSX = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
MINUSCULAS = {"de", "da", "do", "das", "dos", "e"}

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-df.yaml)
F_DEPUTADOS = f"{CHAVE}.df_tse"
F_VERBAS = f"{CHAVE}.df_ckan_verbas"
F_SERVIDORES = f"{CHAVE}.df_ckan_servidores"
F_CONTRATOS = f"{CHAVE}.df_ckan_contratos"
F_LICITACOES = f"{CHAVE}.df_ckan_licitacoes"
F_PROPOSICOES = f"{CHAVE}.df_ple_proposicoes"

ARQUIVOS_COLETA = {
    "verbas": (F_VERBAS, PAGINA_VERBAS), "gabinete": (F_SERVIDORES, PAGINA_SERVIDORES), "orgao": (F_CONTRATOS, PAGINA_CONTRATOS),
    "licitacoes": (F_LICITACOES, PAGINA_LICITACOES), "materias": (F_PROPOSICOES, PLE)}


class ColetaArquivo(Registro):
    """`coletadoEm` (e `recursoModificadoEm`, `referencia`) de um arquivo antigo; `ano` None é o arquivo sem ano (`gabinete.json`)."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str | None = None
    recurso_modificado_em: str | None = None
    referencia: str | None = None


def coleta_arquivo(arquivo: str, ano: int | None, dia, recurso_modificado_em: str | None = None, referencia: str | None = None) -> ColetaArquivo:
    fonte, pagina = ARQUIVOS_COLETA[arquivo]
    texto = dia.isoformat() if isinstance(dia, date) else dia
    return ColetaArquivo(fonte_id=fonte, id_fonte=f"{arquivo}-{'sem-ano' if ano is None else ano}", url=pagina, ano=ano, arquivo=arquivo, coletado_em=texto,
                         recurso_modificado_em=recurso_modificado_em, referencia=referencia)


def coleta_lida(coletor, arquivo: str, ano: int | None) -> dict | None:
    """Registro `coleta_arquivo` de `arquivo` no ano (o ano foi lido, mesmo com lista vazia) ou None."""
    return next((r for r in coletor.armazem.ler(coletor.CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def encerrado(coletor, arquivo: str, ano: int) -> bool:
    """Ano anterior ao passado já lido: não muda mais e não é baixado de novo."""
    return ano < coletor.hoje.year - 1 and coleta_lida(coletor, arquivo, ano) is not None


# ---------------------------------------------------------------- textos

def titulo(nome: str | None) -> str:
    """'MARIA DA SILVA' -> 'Maria da Silva'."""
    palavras = (nome or "").lower().split()
    return " ".join(p if (i and p in MINUSCULAS) else p.capitalize() for i, p in enumerate(palavras))


def compactar(texto) -> str | None:
    """Espaços compactados; vazio vira None."""
    return " ".join((texto or "").split()) or None


def campos_vazios(obj: dict, campos, rotulo: str) -> list[str]:
    return [f"{rotulo} sem {c}" for c in campos if not obj.get(c)]


def faltando(presentes, esperadas, rotulo: str) -> list[str]:
    return [f"{rotulo} sem a coluna {c}" for c in esperadas if c not in presentes]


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
    """UTF-8 (com ou sem BOM) ou, se não for, cp1252 (as licitações)."""
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252")


def sem_acento(texto) -> str:
    return normalizar.sem_acento(texto or "")


def fornecedor(nome, doc=None) -> dict:
    """{fornecedor, cnpj}: nome com espaços compactados; documento só com dígitos válidos (CPF não é gravado)."""
    achado = normalizar.documento(doc)
    return {"fornecedor": compactar(nome), "cnpj": achado[1] if achado and achado[0] == "cnpj" else None}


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


def xlsx_abas(conteudo: bytes) -> dict[str, list[dict]]:
    """{nome da aba: linhas {coluna: texto}}."""
    z = zipfile.ZipFile(io.BytesIO(conteudo))
    textos = _textos_xlsx(z)
    rels = {r.get("Id"): r.get("Target") for r in ElementTree.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    abas = {}
    for aba in ElementTree.fromstring(z.read("xl/workbook.xml")).find("m:sheets", NS_XLSX):
        alvo = rels[aba.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")].lstrip("/")
        abas[aba.get("name")] = _celulas_xlsx(z, alvo if alvo.startswith("xl/") else f"xl/{alvo}", textos)
    return abas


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


def deputados(coletor) -> list[dict]:
    """Deputados gravados pela etapa `deputados`, no formato do `deputados.json` antigo."""
    registros = sorted(coletor.armazem.ler(coletor.CHAVE, "parlamentar"), key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))
    return [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
             "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")} for r in registros]


# ---------------------------------------------------------------- verbas

def despesas_verba(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens no formato do `verbas_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = ["|".join(str(i.get(k)) for k in ("idDeputado", "data", "documento", "cnpj", "valor")) for i in itens]
    saida = []
    for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True)):
        detalhes = {"ordem": ordem, **{k: i[k] for k in ("documento", "observacao") if i.get(k) is not None}}
        saida.append(Despesa(fonte_id=F_VERBAS, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="verba", parlamentar=i["idDeputado"], ano=ano,
                             mes=i.get("mes"), data=i.get("data"), valor=i.get("valor"), categoria=i.get("categoria"), fornecedor=i.get("fornecedor"),
                             documento=i.get("cnpj"), detalhes=detalhes))
    return saida


def item_verba(r: dict) -> dict:
    """`Despesa` gravada (dict do armazém) como item do `verbas_<ano>.json`."""
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "data": r.get("data"), "categoria": r.get("categoria"), "fornecedor": r.get("fornecedor"),
            "cnpj": r.get("documento"), "documento": d.get("documento"), "observacao": d.get("observacao"), "valor": r.get("valor"), "fonte": r.get("url")}


# ---------------------------------------------------------------- gabinete

def servidor(item: dict) -> Servidor:
    """Item do `gabinete.json` antigo como `Servidor`."""
    detalhes = {k: item[k] for k in ("simbolo", "vinculo", "admissao") if item.get(k) is not None}
    return Servidor(fonte_id=F_SERVIDORES, id_fonte=str(item["matricula"]), url=PAGINA_SERVIDORES, orgao=CASA, matricula=str(item["matricula"]),
                    nome=item["nome"], cargo=item.get("cargo"), gabinete_de=item["idDeputado"], detalhes=detalhes)


def item_servidor(r: dict) -> dict:
    """`Servidor` gravado (dict do armazém) como item do `gabinete.json`."""
    d = r.get("detalhes") or {}
    return {"id": ids_.gerar_id("srv", FONTE_ID, r["id_fonte"]), "idDeputado": r["gabinete_de"], "matricula": r["id_fonte"], "nome": r["nome"],
            "cargo": r.get("cargo"), "simbolo": d.get("simbolo"), "vinculo": d.get("vinculo"), "admissao": d.get("admissao")}


def ordem_gabinete(i: dict) -> tuple:
    return (i["idDeputado"], i["cargo"] or "", i["nome"], i["matricula"])


# ---------------------------------------------------------------- contratos e atas do órgão

TIPO_NOVO = {"contrato": "contrato", "ata_registro": "ata"}
TIPO_ANTIGO = {v: k for k, v in TIPO_NOVO.items()}


def contrato(item: dict, ano: int) -> Contrato:
    """Item do `orgao_<ano>.json` antigo como `Contrato`; o CPF de contratado pessoa física não é gravado (só o CNPJ)."""
    detalhes = {k: item[k] for k in ("modalidade", "processo") if item.get(k) is not None}
    if item.get("arquivos"):
        detalhes["arquivos"] = item["arquivos"]
    return Contrato(fonte_id=F_CONTRATOS, id_fonte=str(item["idFonte"]), url=item.get("fonte"), orgao=CASA, tipo=TIPO_NOVO[item["tipo"]], numero=item.get("numero"),
                    objeto=item.get("objeto"), fornecedor=item.get("fornecedor"), documento=item.get("cnpj"), valor=item.get("valor"), inicio=item.get("inicio"),
                    fim=item.get("fim"), ano=ano, detalhes=detalhes)


def item_contrato(r: dict) -> tuple[str, dict]:
    """`Contrato` gravado (dict do armazém) como (id `ctr_`, item) do `orgao_<ano>.json`."""
    d = r.get("detalhes") or {}
    tipo = TIPO_ANTIGO[r["tipo"]]
    nome = r.get("fornecedor")
    item = {"tipo": tipo, "idFonte": r["id_fonte"], "numero": r.get("numero"), "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome), "cnpj": r.get("documento"),
            "objeto": r.get("objeto"), "inicio": r.get("inicio"), "fim": r.get("fim"), "valor": r.get("valor"),
            "arquivos": [{"url": a.get("url"), "nome": a.get("nome"), "data": a.get("data")} for a in d.get("arquivos") or []], "fonte": r.get("url"),
            "modalidade": d.get("modalidade"), "processo": d.get("processo")}
    return ids_.gerar_id("ctr", f"{FONTE_ID}_{tipo}", r["id_fonte"]), item


# ---------------------------------------------------------------- licitações

DETALHES_LICITACAO = ("processo", "procedimento", "modalidade", "demandante", "valorEstimado", "referenciaDiario", "situacao", "arquivo")


def licitacao(item: dict, ano: int) -> Contrato:
    """Item do `licitacoes_<ano>.json` antigo como `Contrato` `tipo` "licitacao"."""
    detalhes = {k: item[k] for k in DETALHES_LICITACAO if item.get(k) is not None}
    return Contrato(fonte_id=F_LICITACOES, id_fonte=str(item["idFonte"]), url=item.get("fonte"), orgao=CASA, tipo="licitacao", numero=item.get("edital"),
                    objeto=item.get("objeto"), fornecedor=item.get("vencedor"), documento=item.get("cnpj"), valor=item.get("valorHomologado"),
                    inicio=item.get("data"), ano=ano, detalhes=detalhes)


def item_licitacao(r: dict) -> tuple[str, dict]:
    """`Contrato` "licitacao" gravado (dict do armazém) como (id `lic_`, item) do `licitacoes_<ano>.json`."""
    d = r.get("detalhes") or {}
    data = r.get("inicio")
    item = {"tipo": "licitacao", "idFonte": r["id_fonte"], "processo": d.get("processo"), "procedimento": d.get("procedimento"), "edital": r.get("numero"),
            "modalidade": d.get("modalidade"), "objeto": r.get("objeto"), "demandante": d.get("demandante"), "valorEstimado": d.get("valorEstimado"),
            "vencedor": r.get("fornecedor"), "cnpj": r.get("documento"), "referenciaDiario": d.get("referenciaDiario"), "data": data,
            "valorHomologado": r.get("valor"), "situacao": d.get("situacao"), "mes": int(data[5:7]) if data else None, "fonte": r.get("url"),
            "arquivo": d.get("arquivo")}
    return ids_.gerar_id("lic", f"{FONTE_ID}_licitacao", r["id_fonte"]), item


# ---------------------------------------------------------------- proposições

def proposicao(chave: str, m: dict, nomes: dict | None = None) -> Proposicao:
    """Matéria do `materias_<ano>.json` antigo como `Proposicao`. `nomes`: {nome do autor na fonte: id do deputado} (o que `ligar` achou)."""
    nomes = nomes or {}
    return Proposicao(fonte_id=F_PROPOSICOES, id_fonte=str(chave), url=m.get("fonte"), casa=CASA, tipo=m.get("tipo"),
                      numero=None if m.get("numero") is None else str(m["numero"]), ano=m.get("ano"), ementa=m.get("ementa"), data=m.get("dataApresentacao"),
                      situacao=m.get("situacao"), autores=[Autor(nome=n, id_fonte=nomes.get(n)) for n in m.get("idsAutores") or []],
                      detalhes={"tipoDescricao": m.get("tipoDescricao"), "linkTexto": m.get("linkTexto"), "idsAutores": m.get("idsAutores") or [],
                                "idsDeputados": m.get("idsDeputados") or [], "emTramitacao": m.get("emTramitacao")})


def item_proposicao(r: dict) -> dict:
    """`Proposicao` gravada (dict do armazém) como matéria do `materias_<ano>.json`."""
    d = r.get("detalhes") or {}
    return {"tipo": r.get("tipo"), "tipoDescricao": d.get("tipoDescricao"), "numero": int(r["numero"]) if r.get("numero") is not None else None, "ano": r.get("ano"),
            "dataApresentacao": r.get("data"), "ementa": r.get("ementa"), "situacao": r.get("situacao"), "emTramitacao": d.get("emTramitacao"),
            "linkTexto": d.get("linkTexto"), "idsAutores": d.get("idsAutores") or [], "idsDeputados": d.get("idsDeputados") or [], "fonte": r.get("url")}
