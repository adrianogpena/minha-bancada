"""Constantes, registros e conversões que a coleta e a ponte com o formato antigo da Assembleia do Espírito Santo (ALES) usam.

Sem rede aqui: quem baixa é o `Coletor` (`self.get/json`). O que tem campo no esquema vai para `Despesa`; o resto, com o mesmo nome de chave que o
coletor antigo gravava, vai em `detalhes`:
- `Despesa` `tipo` "cota" (`verbas_<ano>.json`): `detalhes` `documento` (número da ordem bancária, ex. 2026OB000123) e `referencia` ("AAAA-MM", mês citado
  no histórico); `categoria` "Cota parlamentar (reembolso)"; `fornecedor` e `documento` (CNPJ) ficam vazios na fonte.
- `Despesa` `tipo` "diaria" (`diarias_<ano>.json`): `data` é o início da viagem (ou o pagamento, se o histórico não diz); `detalhes` `documento`,
  `dataFim`, `pagoEm`, `destino` e `motivo` (o histórico inteiro, a fonte não separa destino).
- `ColetaArquivo`: o topo de cada arquivo antigo (`coletadoEm`, `completaEm`, `tamanho`, `recursoModificadoEm`); existe sempre, mesmo com a lista vazia,
  e é ele que diz que o ano foi lido.
"""

import json
from pathlib import Path

from nucleo.esquemas import Despesa, Parlamentar
from nucleo.esquemas.base import Registro

CHAVE = "estaduais-es"
UF = "ES"
CASA = "ales"
LEGISLATURA = "2023-2027"
PACOTE = "portal-da-transparencia-despesas-execucao-orcamentaria-e-financeira"
CKAN_BASE = "https://dados.es.gov.br"
CKAN = f"{CKAN_BASE}/api/3/action/package_show?id={PACOTE}"
PAGINA = f"{CKAN_BASE}/dataset/{PACOTE}"
FICHA_TSE = "https://divulgacandcontas.tse.jus.br/divulga/#/home"
CATEGORIA_COTA = "Cota parlamentar (reembolso)"

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-es.yaml)
F_DEPUTADOS = f"{CHAVE}.es_deputados"
F_DESPESAS = f"{CHAVE}.es_dados_despesas"


class ColetaArquivo(Registro):
    """Topo de `verbas_<ano>.json` ou `diarias_<ano>.json` (`arquivo` "verbas" ou "diarias"): quando foi lido, até onde e a versão da fonte."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str | None = None
    completa_em: str | None = None
    tamanho: int | None = None
    recurso_modificado_em: str | None = None


def coleta_arquivo(arquivo: str, ano: int, topo: dict) -> ColetaArquivo:
    return ColetaArquivo(fonte_id=F_DESPESAS, id_fonte=f"{arquivo}-{ano}", url=PAGINA, ano=ano, arquivo=arquivo, coletado_em=topo.get("coletadoEm"),
                         completa_em=topo.get("completaEm"), tamanho=topo.get("tamanho"), recurso_modificado_em=topo.get("recursoModificadoEm"))


def topo(r: dict) -> dict:
    """Chaves do topo do arquivo antigo a partir de um `ColetaArquivo` gravado."""
    return {"coletadoEm": r.get("coletado_em"), "fonte": PAGINA, "recursoModificadoEm": r.get("recurso_modificado_em"), "tamanho": r.get("tamanho"),
            "completaEm": r.get("completa_em")}


def metadados(coletor, ano: int) -> dict:
    """Topo do `verbas_<ano>.json` anterior ({} se o ano nunca foi lido)."""
    achado = next((r for r in coletor.armazem.ler(CHAVE, "coleta_arquivo", ano) if r["arquivo"] == "verbas"), None)
    return topo(achado) if achado else {}


def deputados(coletor) -> list[dict]:
    """Eleitos de 2022 do TSE no formato do `deputados.json`; lidos uma vez por coletor."""
    if not hasattr(coletor, "_deputados_es"):
        coletor._deputados_es = coletor.deputados_do_tse(UF)
    return coletor._deputados_es


def parlamentar(d: dict, ordem: int) -> Parlamentar:
    """Um item do `deputados.json` antigo (eleitos de 2022 do TSE) como `Parlamentar`."""
    return Parlamentar(fonte_id=F_DEPUTADOS, id_fonte=str(d["id"]), url=d.get("fonte"), casa=CASA, uf=UF, nome=d["nome"], nome_civil=d.get("nomeCivil"),
                       partido=d.get("partido"), foto=d.get("foto"), legislatura=LEGISLATURA, email=d.get("email"),
                       detalhes={"titular": d.get("titular", True), "ordem": ordem})


def ids_unicos(chaves: list[str], usados=()) -> list[str]:
    """Um id por chave: a chave se é nova; "chave#2", "chave#3"... se já saiu (a fonte repete linhas idênticas e as duas valem)."""
    vistos = set(usados)
    ids = []
    for chave in chaves:
        id_fonte, n = chave, 1
        while id_fonte in vistos:
            n += 1
            id_fonte = f"{chave}#{n}"
        vistos.add(id_fonte)
        ids.append(id_fonte)
    return ids


def _chave(tipo: str, item: dict) -> str:
    return "|".join(str(x) for x in (tipo, item.get("documento"), item.get("idDeputado"), item.get("data"), item.get("valor")))


def registros(itens: list[dict], tipo: str, ano: int, usados=()) -> list[Despesa]:
    """Itens no formato do arquivo antigo (`cota` ou `diaria`) como `Despesa`; `usados` são os `id_fonte` que o ano já tem."""
    ids = ids_unicos([_chave(tipo, i) for i in itens], usados)
    saida = []
    for i, id_fonte in zip(itens, ids, strict=True):
        if tipo == "cota":
            detalhes = {"documento": i.get("documento"), "referencia": i.get("referencia")}
        else:
            detalhes = {k: i.get(k) for k in ("documento", "dataFim", "pagoEm", "destino", "motivo")}
        saida.append(Despesa(fonte_id=F_DESPESAS, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo=tipo, parlamentar=i["idDeputado"], ano=ano,
                             mes=i.get("mes"), data=i.get("data"), valor=i.get("valor"), categoria=i.get("categoria") if tipo == "cota" else None,
                             fornecedor=i.get("fornecedor"), documento=i.get("cnpj"), detalhes={k: v for k, v in detalhes.items() if v is not None}))
    return saida


def item_antigo(r: dict) -> dict:
    """`Despesa` gravada (dict do armazém) como item do `verbas_<ano>.json` ou `diarias_<ano>.json`."""
    d = r.get("detalhes") or {}
    if r["tipo"] == "cota":
        return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "data": r.get("data"), "referencia": d.get("referencia"), "categoria": r.get("categoria"),
                "fornecedor": r.get("fornecedor"), "cnpj": r.get("documento"), "documento": d.get("documento"), "valor": r.get("valor"), "fonte": r.get("url")}
    return {"idDeputado": r["parlamentar"], "data": r.get("data"), "dataFim": d.get("dataFim"), "pagoEm": d.get("pagoEm"), "mes": r.get("mes"),
            "destino": d.get("destino"), "motivo": d.get("motivo"), "documento": d.get("documento"), "valor": r.get("valor"), "fonte": r.get("url")}


def ordem_antiga(r: dict) -> tuple:
    d = r.get("detalhes") or {}
    return (r.get("data") or "", r["parlamentar"], d.get("documento") or "", r["id_fonte"])



def ler(caminho: Path, padrao=None):
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else padrao


def escrever(caminho: Path, obj) -> None:
    """Arquivo no formato antigo de `dados/`: JSON compacto com as chaves ordenadas."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
