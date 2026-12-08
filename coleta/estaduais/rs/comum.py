"""Constantes, registros e conversões que a coleta e a ponte com o formato antigo da Assembleia do Rio Grande do Sul (ALRS) usam.

Sem rede aqui: quem baixa é o `Coletor` (`self.json/baixar`). Diárias (`diarias_<ano>.json`) são `Despesa` `tipo` "diaria"; o que não tem campo no
esquema vai em `detalhes` com o nome de chave do coletor antigo: `dataFim`, `destino`, `motivo`, `tipo`, `origem`, `empenho` e `ordem` (posição do item
na lista do arquivo: o antigo ordenava por data e deputado, com empate na ordem do CSV). `ano` é o do arquivo da fonte (`Exercicio`), não o da data.
`ColetaArquivo` guarda o `coletadoEm` do arquivo, que existe também com a lista vazia e é o que diz que o ano foi lido.
"""

import json
from pathlib import Path

from nucleo.esquemas import Despesa, Parlamentar
from nucleo.esquemas.base import Registro

CHAVE = "estaduais-rs"
UF = "RS"
CASA = "alrs"
LEGISLATURA = "2023-2027"
CKAN_BASE = "https://dados.rs.gov.br"
DATASET = "diarias-do-estado"
CKAN = f"{CKAN_BASE}/api/3/action/package_show?id={DATASET}"
PAGINA_DIARIAS = f"{CKAN_BASE}/dataset/{DATASET}"
FICHA_TSE = "https://divulgacandcontas.tse.jus.br/divulga/#/home"
PRIMEIRO_ANO = 2023

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-rs.yaml)
F_DEPUTADOS = f"{CHAVE}.rs_deputados"
F_DIARIAS = f"{CHAVE}.rs_dados_diarias"


class ColetaArquivo(Registro):
    """Topo de `diarias_<ano>.json`: o dia em que o ano foi lido."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str | None = None


def coleta_arquivo(ano: int, topo: dict) -> ColetaArquivo:
    return ColetaArquivo(fonte_id=F_DIARIAS, id_fonte=f"diarias-{ano}", url=PAGINA_DIARIAS, ano=ano, arquivo="diarias", coletado_em=topo.get("coletadoEm"))


def deputados(coletor) -> list[dict]:
    """Eleitos de 2022 do TSE no formato do `deputados.json`; lidos uma vez por coletor."""
    if not hasattr(coletor, "_deputados_rs"):
        coletor._deputados_rs = coletor.deputados_do_tse(UF)
    return coletor._deputados_rs


def parlamentar(d: dict, ordem: int) -> Parlamentar:
    """Um item do `deputados.json` antigo (eleitos de 2022 do TSE) como `Parlamentar`."""
    return Parlamentar(fonte_id=F_DEPUTADOS, id_fonte=str(d["id"]), url=d.get("fonte"), casa=CASA, uf=UF, nome=d["nome"], nome_civil=d.get("nomeCivil"),
                       partido=d.get("partido"), foto=d.get("foto"), legislatura=LEGISLATURA, email=d.get("email"),
                       detalhes={"titular": d.get("titular", True), "ordem": ordem})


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


def registros(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens no formato do `diarias_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = ["|".join(str(i.get(k)) for k in ("empenho", "idDeputado", "data", "dataFim", "valor")) for i in itens]
    saida = []
    for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True)):
        detalhes = {"ordem": ordem, **{k: i.get(k) for k in ("dataFim", "destino", "motivo", "tipo", "origem", "empenho") if i.get(k) is not None}}
        saida.append(Despesa(fonte_id=F_DIARIAS, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="diaria", parlamentar=i["idDeputado"], ano=ano,
                             data=i.get("data"), valor=i.get("valor"), detalhes=detalhes))
    return saida


def item_antigo(r: dict) -> dict:
    """`Despesa` gravada (dict do armazém) como item do `diarias_<ano>.json`."""
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "data": r.get("data"), "dataFim": d.get("dataFim"), "destino": d.get("destino"), "motivo": d.get("motivo"),
            "tipo": d.get("tipo"), "origem": d.get("origem"), "empenho": d.get("empenho"), "valor": r.get("valor"), "fonte": r.get("url")}


def ler(caminho: Path, padrao=None):
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else padrao


def escrever(caminho: Path, obj) -> None:
    """Arquivo no formato antigo de `dados/`: JSON compacto com as chaves ordenadas."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
