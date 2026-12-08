"""Constantes, registros e conversões que a coleta e a ponte com o formato antigo da Assembleia de Mato Grosso (ALMT) usam.

Sem rede aqui: quem baixa é o `Coletor` (`self.json/get`), pelo adaptador `coleta.adaptadores.eloweb`. Tudo o que não tem campo no esquema vai em
`detalhes`, com o nome de chave que o coletor antigo gravava:

- `deputados.json` -> `Parlamentar` (`detalhes`: `titular`, `ordem`). `id_fonte` = matrícula.
- `remuneracao_<ano>.json` -> `Despesa` `tipo` "remuneracao" (`valor` = bruto; `detalhes`: `liquido`, `componentes` {salarioBase, outrosProventos, descontos},
  `folha`, `ordem`).
- `diarias_<ano>.json` -> `Despesa` `tipo` "diaria" (`detalhes`: `dataFim`, `destino`, `motivo`, `passagem`, `quantidade`, `anulado`, `situacao`, `empenho`, `ordem`).
- `gabinete.json` -> `Servidor` (`gabinete_de` = id do deputado; `detalhes`: `simbolo`, e `matriculaTexto` se a matrícula não era número).
- `orgao_<ano>.json` -> `Contrato` (`tipo` "ata_registro" vira "ata"; `id_fonte` = "<tipo antigo>|<ano>|<contrato>", pois contrato e ata podem ter o mesmo número;
  `detalhes`: `modalidade`, `numeroModalidade`, `situacao`, `valorAditivo`, `arquivos` [{url, nome, data}]).
- `regras_ressarcimento.json` -> `RegraRessarcimento`.
- `ColetaArquivo`: `coletadoEm` (e `completaEm`, `atualizacao`) de `remuneracao`, `diarias`, `gabinete` e `orgao`; é também o que diz que o ano foi lido
  (a lista pode ficar vazia e o arquivo não existir no armazém).
"""

import json
import re
from datetime import date
from html import unescape
from pathlib import Path

from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.esquemas import Contrato, Despesa, Parlamentar, Servidor
from nucleo.esquemas.base import Registro

CHAVE = "estaduais-mt"
UF = "MT"
CASA = "almt"
LEGISLATURA = "2023-2027"
PRIMEIRO_ANO = 2023
FONTE_ID = "almt_mt"   # string de fonte do coletor antigo: entra nos ids `ctr_`/`srv_`, não pode mudar
PORTAL = "https://almt.eloweb.net/portaltransparencia/1/"
CONTRATOS_PAGINA = f"{PORTAL}contratos"
PUBLICACOES_PAGINA = f"{PORTAL}publicacoes"
SERVIDORES_PAGINA = f"{PORTAL}servidores"
DIARIAS_PAGINA = f"{PORTAL}diarias"
MINUSCULAS = {"de", "da", "do", "das", "dos", "e"}

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-mt.yaml)
F_ELOWEB = f"{CHAVE}.mt_eloweb"
F_CONTRATOS = f"{CHAVE}.mt_eloweb_contratos"


class ColetaArquivo(Registro):
    """`coletadoEm` (e `completaEm`, `atualizacao`) de um arquivo antigo; `ano` None é o arquivo sem ano (`gabinete.json`)."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str | None = None
    completa_em: str | None = None
    atualizacao: str | None = None


class RegraRessarcimento(Registro):
    """`regras_ressarcimento.json`: resolução e tabela das diárias (links). `ano` do registro fica vazio; o do arquivo vai em `ano_documento`."""

    ENTIDADE = "regra_ressarcimento"
    titulo: str | None = None
    ano_documento: int | None = None
    url_documento: str | None = None
    documentos: list[dict] = []


def coleta_arquivo(arquivo: str, ano: int | None, dia, completa_em=None, atualizacao: str | None = None) -> ColetaArquivo:
    fonte = F_CONTRATOS if arquivo == "orgao" else F_ELOWEB
    pagina = {"remuneracao": SERVIDORES_PAGINA, "diarias": DIARIAS_PAGINA, "gabinete": SERVIDORES_PAGINA, "orgao": CONTRATOS_PAGINA}[arquivo]
    texto = dia.isoformat() if isinstance(dia, date) else dia
    completa = completa_em.isoformat() if isinstance(completa_em, date) else completa_em
    return ColetaArquivo(fonte_id=fonte, id_fonte=f"{arquivo}-{'sem-ano' if ano is None else ano}", url=pagina, ano=ano, arquivo=arquivo, coletado_em=texto,
                         completa_em=completa, atualizacao=atualizacao)


def coleta_lida(coletor, arquivo: str, ano: int | None) -> dict | None:
    """Registro `coleta_arquivo` de `arquivo` no ano (o ano foi lido, mesmo com lista vazia) ou None."""
    return next((r for r in coletor.armazem.ler(coletor.CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def encerrado(coletor, arquivos, ano: int) -> bool:
    """Ano anterior ao passado em que todos os `arquivos` já foram lidos: não muda mais e não é baixado de novo."""
    return ano < coletor.hoje.year - 1 and all(coleta_lida(coletor, a, ano) for a in arquivos)


# ---------------------------------------------------------------- textos

def titulo(nome: str | None) -> str:
    """'MARIA DA SILVA' -> 'Maria da Silva'."""
    palavras = (nome or "").lower().split()
    return " ".join(p if (i and p in MINUSCULAS) else p.capitalize() for i, p in enumerate(palavras))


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


def campos_vazios(obj: dict, campos, rotulo: str, vazios=None) -> list[str]:
    """Falhas de contrato "<rotulo> sem <campo>" para cada campo vazio de `obj`; `vazios` lista os valores que contam como vazio (padrão: qualquer valor falso)."""
    return [f"{rotulo} sem {c}" for c in campos if (not obj.get(c) if vazios is None else obj.get(c) in vazios)]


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
    return Parlamentar(fonte_id=F_ELOWEB, id_fonte=str(d["id"]), url=d.get("fonte"), casa=CASA, uf=UF, nome=d["nome"], nome_civil=d.get("nomeCivil"),
                       partido=d.get("partido"), foto=d.get("foto"), legislatura=LEGISLATURA, email=d.get("email"),
                       detalhes={"titular": d.get("titular", True), "ordem": ordem})


def deputados(coletor) -> list[dict]:
    """Deputados gravados pela etapa `deputados`, no formato do `deputados.json` antigo."""
    registros = sorted(coletor.armazem.ler(coletor.CHAVE, "parlamentar"), key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))
    return [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
             "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")} for r in registros]


# ---------------------------------------------------------------- remuneração e diárias

def remuneracoes(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens no formato do `remuneracao_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = [f"{i['idDeputado']}|{i.get('mes')}|{i.get('folha') or ''}" for i in itens]
    saida = []
    for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True)):
        detalhes = {"ordem": ordem, "liquido": i.get("liquido"), "componentes": i.get("componentes") or {}, **({"folha": i["folha"]} if i.get("folha") else {})}
        saida.append(Despesa(fonte_id=F_ELOWEB, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="remuneracao", parlamentar=i["idDeputado"], ano=ano,
                             mes=i.get("mes"), valor=i.get("bruto"), detalhes=detalhes))
    return saida


def item_remuneracao(r: dict) -> dict:
    """`Despesa` gravada (dict do armazém) como item do `remuneracao_<ano>.json`."""
    d = r.get("detalhes") or {}
    c = d.get("componentes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "bruto": r.get("valor"), "liquido": d.get("liquido"),
            "componentes": {"salarioBase": c.get("salarioBase"), "outrosProventos": c.get("outrosProventos"), "descontos": c.get("descontos")},
            "folha": d.get("folha"), "fonte": r.get("url")}


DETALHES_DIARIA = ("dataFim", "destino", "motivo", "passagem", "quantidade", "anulado", "situacao", "empenho")


def diarias(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens no formato do `diarias_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = ["|".join(str(i.get(k)) for k in ("empenho", "idDeputado", "data", "dataFim", "valor")) for i in itens]
    saida = []
    for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True)):
        detalhes = {"ordem": ordem, **{k: i.get(k) for k in DETALHES_DIARIA if i.get(k) is not None}}
        saida.append(Despesa(fonte_id=F_ELOWEB, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="diaria", parlamentar=i["idDeputado"], ano=ano,
                             data=i.get("data"), valor=i.get("valor"), detalhes=detalhes))
    return saida


def item_diaria(r: dict) -> dict:
    """`Despesa` gravada (dict do armazém) como item do `diarias_<ano>.json`."""
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "data": r.get("data"), "dataFim": d.get("dataFim"), "destino": d.get("destino"), "motivo": d.get("motivo"),
            "valor": r.get("valor"), "passagem": d.get("passagem"), "quantidade": d.get("quantidade"), "anulado": d.get("anulado"),
            "situacao": d.get("situacao"), "empenho": d.get("empenho"), "fonte": r.get("url")}


# ---------------------------------------------------------------- gabinete

def servidor(item: dict) -> Servidor:
    """Item do `gabinete.json` antigo como `Servidor`."""
    matricula = item["matricula"]
    detalhes = {"simbolo": item.get("simbolo"), **({} if isinstance(matricula, int) else {"matriculaTexto": True})}
    return Servidor(fonte_id=F_ELOWEB, id_fonte=str(matricula), url=SERVIDORES_PAGINA, matricula=str(matricula), nome=item["nome"], cargo=item.get("cargo"),
                    gabinete_de=item["idDeputado"], detalhes={k: v for k, v in detalhes.items() if v is not None})


def item_servidor(r: dict) -> dict:
    """`Servidor` gravado (dict do armazém) como item do `gabinete.json`."""
    d = r.get("detalhes") or {}
    matricula = r["id_fonte"] if d.get("matriculaTexto") else int(r["id_fonte"]) if r["id_fonte"].isdigit() else r["id_fonte"]
    return {"id": ids_.gerar_id("srv", FONTE_ID, r["id_fonte"]), "idDeputado": r["gabinete_de"], "matricula": matricula, "nome": r["nome"],
            "cargo": r.get("cargo"), "simbolo": d.get("simbolo")}


def ordem_gabinete(i: dict) -> tuple:
    return (i["idDeputado"], i["simbolo"] or "", i["nome"], str(i["matricula"]))


# ---------------------------------------------------------------- contratos e atas do órgão

TIPO_NOVO = {"contrato": "contrato", "ata_registro": "ata"}
TIPO_ANTIGO = {v: k for k, v in TIPO_NOVO.items()}
DETALHES_CONTRATO = ("modalidade", "numeroModalidade", "situacao", "valorAditivo")


def contrato(item: dict, ano: int) -> Contrato:
    """Item do `orgao_<ano>.json` antigo como `Contrato`; o CPF de contratado pessoa física não é gravado (só o CNPJ)."""
    detalhes = {k: item[k] for k in DETALHES_CONTRATO if item.get(k) is not None}
    if item.get("arquivos"):
        detalhes["arquivos"] = item["arquivos"]
    return Contrato(fonte_id=F_CONTRATOS, id_fonte=f"{item['tipo']}|{item['idFonte']}", url=item.get("fonte"), tipo=TIPO_NOVO[item["tipo"]],
                    numero=item.get("numero"), objeto=item.get("objeto"), fornecedor=item.get("fornecedor"), documento=item.get("cnpj"), valor=item.get("valor"),
                    inicio=item.get("inicio"), fim=item.get("fim"), ano=ano, detalhes=detalhes)


def item_contrato(r: dict) -> tuple[str, dict]:
    """`Contrato` gravado (dict do armazém) como (id `ctr_`, item) do `orgao_<ano>.json`."""
    d = r.get("detalhes") or {}
    tipo = TIPO_ANTIGO[r["tipo"]]
    id_fonte = r["id_fonte"].partition("|")[2]
    nome = r.get("fornecedor")
    item = {"tipo": tipo, "idFonte": id_fonte, "numero": r.get("numero"), "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome), "cnpj": r.get("documento"),
            "objeto": r.get("objeto"), "inicio": r.get("inicio"), "fim": r.get("fim"), "valor": r.get("valor"), "arquivos": [{"url": a.get("url"), "nome": a.get("nome"), "data": a.get("data")} for a in d.get("arquivos") or []],
            "fonte": r.get("url"), **{k: d.get(k) for k in DETALHES_CONTRATO}, "protocolo": None, "diretoria": None}
    return ids_.gerar_id("ctr", f"{FONTE_ID}_{tipo}", id_fonte), item


# ---------------------------------------------------------------- regras das diárias

def regra(r: dict) -> RegraRessarcimento:
    """`regras_ressarcimento.json` antigo como `RegraRessarcimento`."""
    return RegraRessarcimento(fonte_id=F_ELOWEB, id_fonte="diarias", url=r.get("fonte") or PUBLICACOES_PAGINA, titulo=r.get("titulo"),
                              ano_documento=r.get("ano"), url_documento=r.get("url"), documentos=r.get("documentos") or [])


def item_regra(r: dict) -> dict:
    return {"url": r.get("url_documento"), "ano": r.get("ano_documento"), "titulo": r.get("titulo"), "fonte": r.get("url"),
            "documentos": [{"titulo": x.get("titulo"), "url": x.get("url"), "ano": x.get("ano"), "atualizadoEm": x.get("atualizadoEm")} for x in r.get("documentos") or []]}
