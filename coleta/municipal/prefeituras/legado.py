"""Ponte com o formato antigo de `dados/municipais/<UF>/prefeitura_<ano>.json` (SAPL de AC, RR, RN e PB; SP, BA e GO).

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `comum.py`):
- `proposicao` <- `materias` (a chave do item é o `id_fonte`; `casa` = `prefeitura_<UF>`; o `ano` é o do arquivo, que em GO pode diferir do ano do
  projeto: este vai em `detalhes.anoProjeto`); em SP, `enviados` não tem registro próprio: são os projetos que não são vetos.
- `visto` <- `vistos` de SP (tipo, número e ano dos projetos já consultados).
- `coleta_arquivo` <- `coletadoEm` e `host` de cada arquivo.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.municipal.prefeituras import comum
from coleta.municipal.prefeituras.comum import CHAVE, TODAS, ColetaArquivo, Visto, casa, escrever, ler, materia
from nucleo.armazem import Armazem

ARQUIVOS = ["municipais/*/prefeitura_[0-9]*.json"]

PAGINA = {"SP": "https://splegisconsulta.saopaulo.sp.leg.br", "BA": "https://cmsalvador.sys.inf.br/cl/prop_interna/",
          "GO": "https://suap.camaragyn.go.gov.br/camara/consulta_publica/"}


def _url_padrao(uf: str, host: str, chave: str) -> str:
    return PAGINA.get(uf) or f"https://{host}/materia/{chave}"


def _arquivos(dados: Path) -> list[tuple[str, int, Path]]:
    achados = []
    for arq in sorted((Path(dados) / "municipais").glob("*/prefeitura_*.json")):
        sufixo = arq.stem.rsplit("_", 1)[-1]
        if arq.parent.name in TODAS and sufixo.isdigit():
            achados.append((arq.parent.name, int(sufixo), arq))
    return achados


def migrar(dados: Path) -> Iterator:
    for uf, ano, arq in _arquivos(dados):
        conteudo = ler(arq, {}) or {}
        host = conteudo.get("host") or TODAS[uf][1]
        for chave, m in (conteudo.get("materias") or {}).items():
            yield materia(uf, chave, m, ano, _url_padrao(uf, host, chave))
        for tipo, numero, ano_p in conteudo.get("vistos") or []:
            yield Visto(fonte_id=comum.F_SP_PROJETOS, id_fonte=f"{ano}|{tipo}|{numero}|{ano_p}", ano=ano, uf=uf, item=f"{tipo}|{numero}|{ano_p}",
                        dia=conteudo.get("coletadoEm") or "")
        if conteudo.get("coletadoEm"):
            yield ColetaArquivo(fonte_id=comum.FONTES[uf], id_fonte=f"{uf}-{ano}", ano=ano, uf=uf, coletado_em=conteudo["coletadoEm"], host=host)


def _item(p: dict) -> dict:
    d = p.get("detalhes") or {}
    item = {"tipo": p.get("tipo"), "tipoDescricao": d.get("tipoDescricao"), "numero": int(p["numero"]) if p.get("numero") is not None else None,
            "ano": d.get("anoProjeto", p.get("ano")), "dataApresentacao": p.get("data"), "ementa": p.get("ementa"), "situacao": p.get("situacao"),
            "emTramitacao": d.get("emTramitacao"), "linkTexto": d.get("linkTexto")}
    if "idsAutores" in d:
        item["idsAutores"] = d["idsAutores"]
    return item


def exportar(base: Path, destino: Path) -> None:
    """Refaz os `prefeitura_<ano>.json` antigos em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    for leitura in sorted(armazem.ler(CHAVE, "coleta_arquivo"), key=lambda r: (r["uf"], r["ano"])):
        uf, ano = leitura["uf"], leitura["ano"]
        projetos = [p for p in armazem.ler(CHAVE, "proposicao", ano) if p["casa"] == casa(uf)]
        saida = {"coletadoEm": leitura["coletado_em"], "host": leitura["host"], "materias": {p["id_fonte"]: _item(p) for p in projetos}}
        if uf == "SP":
            vistos = sorted((v["item"].split("|")[0], *map(int, v["item"].split("|")[1:])) for v in armazem.ler(CHAVE, "visto", ano) if v["uf"] == uf)
            saida["vistos"] = [list(v) for v in vistos]
            saida["enviados"] = {p["id_fonte"]: {k: _item(p)[k] for k in ("tipo", "numero", "ano", "dataApresentacao", "ementa")}
                                 for p in projetos if p["tipo"] != "VET"}
        escrever(Path(destino) / "municipais" / uf / f"prefeitura_{ano}.json", saida)
