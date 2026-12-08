"""Constantes, registros e conversões que a coleta e a ponte com o formato antigo da Assembleia de Minas Gerais (ALMG) usam.

Sem rede aqui: quem baixa é o `Coletor` (`self.json`). O que tem campo no esquema vai para o registro; o resto, com o mesmo nome de chave que o
coletor antigo gravava, vai em `detalhes`:
- `Parlamentar` (`deputados.json`): `detalhes` `titular` e `ordem` (posição no arquivo).
- `Proposicao` (`materias_<ano>.json`): `ano` do registro é o do ARQUIVO (ano da publicação, ou o do número se a publicação falta), e é ele que
  particiona o armazém; `detalhes` `ano` (o ano do número da matéria), `tipoDescricao`, `emTramitacao` e `linkTexto`. `autores` guarda os ids dos
  deputados (`idsAutores` e `idsDeputados` eram iguais).
- `Tramitacao` (`movimentos` de cada matéria): `id_fonte` "<chave da matéria>#<posição>", `descricao` = `texto`, `orgao` = `orgao`.
- `Despesa` `tipo` "verba" (`verbas_<ano>.json`): `categoria` como a fonte publica; `fornecedor` e `documento` (CNPJ ou CPF válido); `detalhes`
  `documento` (o `descDocumento` da nota, ex. "9706"). `ano` é o do arquivo (o do mês de referência).
- `ColetaArquivo`: `coletadoEm` e `completaEm` de `materias_<ano>.json` (`arquivo` "materias") e `coletadoEm` de `verbas_<ano>.json` (`arquivo` "verbas");
  existe mesmo com a lista vazia e é ele que diz que o ano foi lido.
"""

import json
import re
from html import unescape
from pathlib import Path

from nucleo import normalizar
from nucleo.armazem import Armazem
from nucleo.esquemas import Autor, Despesa, Parlamentar, Proposicao, Tramitacao
from nucleo.esquemas.base import Registro

CHAVE = "estaduais-mg"
UF = "MG"
CASA = "almg"
LEGISLATURA = "2023-2027"

API = "https://dadosabertos.almg.gov.br/api/v2"
EM_EXERCICIO_URL = f"{API}/deputados/em_exercicio?formato=json"
VERBA_PAGINA = "https://www.almg.gov.br/transparencia/prestacao-de-contas/deputados/verba-indenizatoria/"
PROPOSICOES_PAGINA = "https://www.almg.gov.br/atividade-parlamentar/projetos-de-lei/texto/"
TIMEOUT = 60

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-mg.yaml)
F_API = f"{CHAVE}.mg_dadosabertos"


class ColetaArquivo(Registro):
    """Topo de `materias_<ano>.json` (`arquivo` "materias") ou `verbas_<ano>.json` ("verbas"): quando foi lido e quando foi a última leitura completa."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str | None = None
    completa_em: str | None = None


def coleta_arquivo(arquivo: str, ano: int, coletado_em: str | None, completa_em: str | None = None) -> ColetaArquivo:
    pagina = PROPOSICOES_PAGINA if arquivo == "materias" else VERBA_PAGINA
    return ColetaArquivo(fonte_id=F_API, id_fonte=f"{arquivo}-{ano}", url=pagina, ano=ano, arquivo=arquivo, coletado_em=coletado_em, completa_em=completa_em)


def metadados(armazem: Armazem, arquivo: str, ano: int) -> dict:
    """{coletadoEm, completaEm} do arquivo anterior ({} se o ano nunca foi lido)."""
    achado = next((r for r in armazem.ler(CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)
    return {"coletadoEm": achado.get("coletado_em"), "completaEm": achado.get("completa_em")} if achado else {}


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


def fornecedor(nome, doc=None) -> dict:
    """{fornecedor, cnpj}: nome com espaços compactados; documento só com dígitos (zeros restaurados, dígito verificador conferido), None se
    vazio, mascarado ou inválido."""
    achado = normalizar.documento(doc)
    return {"fornecedor": compactar(nome), "cnpj": achado[1] if achado else None}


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
    return Parlamentar(fonte_id=F_API, id_fonte=str(d["id"]), url=d.get("fonte"), casa=CASA, uf=UF, nome=d["nome"], nome_civil=d.get("nomeCivil"),
                       partido=d.get("partido"), foto=d.get("foto"), legislatura=LEGISLATURA, email=d.get("email"),
                       detalhes={"titular": d.get("titular", True), "ordem": ordem})


def deputado_antigo(r: dict) -> dict:
    return {"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
            "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}


def deputados(armazem: Armazem) -> list[dict]:
    """Deputados gravados pela etapa `deputados`, na ordem do arquivo antigo, no formato do `deputados.json`."""
    registros = sorted(armazem.ler(CHAVE, "parlamentar"), key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))
    return [deputado_antigo(r) for r in registros]


# ---------------------------------------------------------------- proposições

def ano_do_arquivo(chave: str, m: dict) -> int:
    """Ano do `materias_<ano>.json` em que a matéria fica: o da data de apresentação, ou o do número."""
    return int((m.get("dataApresentacao") or "")[:4] or m.get("ano") or 0)


def proposicao(chave: str, m: dict, nomes: dict, ano: int) -> Proposicao:
    ids = [str(i) for i in m.get("idsAutores") or []]
    detalhes = {"ano": m.get("ano"), "tipoDescricao": m.get("tipoDescricao"), "emTramitacao": m.get("emTramitacao"), "linkTexto": m.get("linkTexto")}
    return Proposicao(
        fonte_id=F_API, id_fonte=chave, url=m.get("fonte"), casa=CASA, tipo=m.get("tipo"), numero=None if m.get("numero") is None else str(m["numero"]),
        ano=ano, ementa=m.get("ementa"), data=m.get("dataApresentacao"), situacao=m.get("situacao"),
        autores=[Autor(nome=nomes.get(i, i), id_fonte=i) for i in ids], detalhes={k: v for k, v in detalhes.items() if v is not None})


def tramitacoes(chave: str, ano: int, url: str | None, movimentos: list[dict]) -> list[Tramitacao]:
    return [Tramitacao(fonte_id=F_API, id_fonte=f"{chave}#{i:04d}", url=url, proposicao=chave, casa=CASA, ano=ano, data=mov.get("data"),
                       descricao=mov.get("texto"), orgao=mov.get("orgao")) for i, mov in enumerate(movimentos)]


def registros_do_ano(materias: dict, nomes: dict, ano: int) -> tuple[list[Proposicao], list[Tramitacao]]:
    """Proposições e tramitações de `materias_<ano>.json` (`materias` no formato antigo)."""
    proposicoes, andamentos = [], []
    for chave, m in materias.items():
        proposicoes.append(proposicao(chave, m, nomes, ano))
        andamentos += tramitacoes(chave, ano, m.get("fonte"), m.get("movimentos") or [])
    return proposicoes, andamentos


def materias_do_ano(armazem: Armazem, ano: int) -> dict:
    """`materias` de `materias_<ano>.json` no formato antigo, refeito do armazém."""
    movimentos: dict[str, list] = {}
    for t in sorted(armazem.ler(CHAVE, "tramitacao", ano), key=lambda r: r["id_fonte"]):
        movimentos.setdefault(t["proposicao"], []).append({"data": t.get("data"), "texto": t.get("descricao"), **({"orgao": t["orgao"]} if t.get("orgao") else {})})
    materias = {}
    for p in armazem.ler(CHAVE, "proposicao", ano):
        d = p.get("detalhes") or {}
        ids = [a["id_fonte"] for a in p.get("autores") or []]
        materias[p["id_fonte"]] = {
            "tipo": p.get("tipo"), "tipoDescricao": d.get("tipoDescricao"), "numero": int(p["numero"]) if p.get("numero") is not None else None,
            "ano": d.get("ano"), "dataApresentacao": p.get("data"), "ementa": p.get("ementa"), "situacao": p.get("situacao"),
            "emTramitacao": d.get("emTramitacao"), "linkTexto": d.get("linkTexto"),
            **({"movimentos": movimentos[p["id_fonte"]]} if movimentos.get(p["id_fonte"]) else {}),
            "idsAutores": ids, "idsDeputados": ids, "fonte": p.get("url")}
    return materias


# ---------------------------------------------------------------- verba indenizatória

def ids_unicos(chaves: list[str]) -> list[str]:
    """Um id por chave: a chave se é nova; "chave#2", "chave#3"... se já saiu (a fonte repete linhas idênticas e as duas valem)."""
    vistos = set()
    ids = []
    for chave in chaves:
        id_fonte, n = chave, 1
        while id_fonte in vistos:
            n += 1
            id_fonte = f"{chave}#{n}"
        vistos.add(id_fonte)
        ids.append(id_fonte)
    return ids


def _chave(ano: int, item: dict) -> str:
    return "|".join(str(x) for x in (ano, item.get("idDeputado"), item.get("mes"), item.get("categoria"), item.get("data"), item.get("documento"),
                                      item.get("cnpj"), item.get("fornecedor"), item.get("valor")))


def despesas(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens no formato de `verbas_<ano>.json` como `Despesa` (`tipo` "verba")."""
    ids = ids_unicos([_chave(ano, i) for i in itens])
    return [Despesa(fonte_id=F_API, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="verba", parlamentar=i["idDeputado"], ano=ano, mes=i.get("mes"),
                    data=i.get("data"), valor=i.get("valor"), categoria=i.get("categoria"), fornecedor=i.get("fornecedor"), documento=i.get("cnpj"),
                    detalhes={"documento": i["documento"]} if i.get("documento") is not None else {})
            for i, id_fonte in zip(itens, ids, strict=True)]


def item_antigo(r: dict) -> dict:
    """`Despesa` gravada (dict do armazém) como item de `verbas_<ano>.json`."""
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "categoria": r.get("categoria"), "fornecedor": r.get("fornecedor"), "cnpj": r.get("documento"),
            "valor": r.get("valor"), "data": r.get("data"), "documento": (r.get("detalhes") or {}).get("documento"), "fonte": r.get("url")}


def ordem_antiga(r: dict) -> tuple:
    """Ordem do arquivo antigo: mês, deputado, data, categoria."""
    return (r.get("mes") or 0, r["parlamentar"], r.get("data") or "", r.get("categoria") or "", r["id_fonte"])


def verbas_do_ano(armazem: Armazem, ano: int) -> list[dict]:
    """`itens` de `verbas_<ano>.json` no formato antigo, na ordem do arquivo."""
    return [item_antigo(r) for r in sorted(armazem.ler(CHAVE, "despesa", ano), key=ordem_antiga) if r["tipo"] == "verba"]
