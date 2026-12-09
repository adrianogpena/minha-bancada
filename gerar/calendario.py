"""
Calendário legislativo do site: o que está na pauta de cada dia e o que foi votado.

  site/dados/calendario/<AAAA-MM>.json   {m: mês, eventos: [...], votacoes: [...]} (um arquivo por mês com algo)
  site/dados/calendario/indice.json      {meses: [AAAA-MM, ...]}

Evento (sessão ou reunião de comissão): id, c (casa: c Câmara, s Senado), d (data), h (hora), t (tipo), o (sigla do órgão), on (nome do órgão),
s (situação), ti (título), lo (local), u (página do evento na Casa) e i (itens da pauta). Item: r (rótulo, "PL 123/2025"), o (ordem), k (chave
da proposição no índice, quando existe: leva à página dela), e (ementa curta do índice), rg (regime), rl (relator), sit (situação do item),
res (resultado, no Senado), au (ids dos autores: deputados quando k é "c-…", senadores quando é "s-…"; no máximo MAX_AUTORES, os principais
primeiro). Nome, partido e UF dos autores saem de deputados.json e senadores.json no navegador; a ementa e os autores de cada proposição
ficam só no índice e nas fichas; aqui só o que a pauta precisa para ser lida sem abrir nada.

Votação: id, c, d, h, p (proposição), ds (descrição), ok (1 aprovada, 0 rejeitada), pl (placar sim/não/abstenção); o voto de cada político fica
em votacao[_senado]. As nominais da Câmara vêm de votacoes.json; as do Senado, da base (placar de votacao_senado/<id>.json). Não acessa a internet.

Lê `site/dados/proposicoes.json`, `proposicao/`, `votacoes.json` e `votacao_senado/` já gerados (rode depois de `principal` e antes de `fatias`).
"""

import re
from collections import defaultdict
from pathlib import Path

from gerar import apoio as comum
from nucleo.armazem import Armazem

MAX_AUTORES = 8
MAX_DESCRICAO = 220
ROTULO = re.compile(r"^([A-Za-zÀ-ú]+)\s+(\d+)/(\d{4})$")


def mes(data: str | None) -> str | None:
    return data[:7] if data and re.match(r"\d{4}-\d{2}", data) else None


class Proposicoes:
    """Índice de proposições do site: chave, ementa curta e autores, para ligar o item da pauta à proposição."""

    def __init__(self, saida: Path):
        self.saida = saida
        self.indice = {x["k"]: x for x in (comum.ler(saida / "proposicoes.json", []) or [])}
        self.por_rotulo = {(x["c"], x["t"], str(x["n"]).lstrip("0"), x["a"]): x["k"] for x in self.indice.values()}
        self._fichas: dict[tuple[str, int], dict] = {}

    def chave(self, casa: str, item: dict) -> str | None:
        if item.get("prop") and f"c-{item['prop']}" in self.indice:
            return f"c-{item['prop']}"
        m = ROTULO.match(item.get("rotulo") or "")
        if not m:
            return None
        return self.por_rotulo.get(("s" if casa == "senado" else "c", m[1].upper(), m[2].lstrip("0"), int(m[3])))

    def autores(self, chave: str) -> list[str]:
        casa, _, ident = chave.partition("-")
        ano = self.indice[chave]["a"]
        if (casa, ano) not in self._fichas:
            self._fichas[(casa, ano)] = comum.ler(self.saida / "proposicao" / f"{casa}-{ano}.json", {}) or {}
        ficha = self._fichas[(casa, ano)].get(ident) or {}
        ids = [a["id"] for a in sorted(ficha.get("au") or [], key=lambda a: not a.get("p")) if a.get("id")]
        return ids[:MAX_AUTORES]


def item(casa: str, i: dict, props: Proposicoes) -> dict:
    k = props.chave(casa, i)
    saida = {"r": i.get("rotulo"), "o": i.get("ordem"), "rg": i.get("regime"), "rl": i.get("relator"), "sit": i.get("situacao"), "res": i.get("resultado")}
    if k:
        saida.update({"k": k, "e": props.indice[k].get("e") or None, "au": props.autores(k)})
    return {a: b for a, b in saida.items() if b not in (None, "", [])}


def evento(r: dict, props: Proposicoes) -> dict:
    saida = {"id": r["id_fonte"], "c": r["casa"][0], "d": r["data"], "h": r.get("hora"), "t": r.get("tipo"), "o": r.get("orgao"), "on": r.get("orgao_nome"),
             "s": r.get("situacao"), "ti": r.get("titulo"), "lo": r.get("local"), "u": r.get("url"),
             "i": [item(r["casa"], i, props) for i in sorted(r.get("itens") or [], key=lambda i: i.get("ordem") or 0)]}
    return {a: b for a, b in saida.items() if b not in (None, "", [])}


def votacoes_da_camara(saida: Path) -> list[dict]:
    lista = comum.ler(saida / "votacoes.json", []) or []
    return [{"id": v["id"], "c": "c", "d": v["data"], "h": v.get("hora"), "p": v.get("proposicao"), "ds": (v.get("descricao") or "")[:MAX_DESCRICAO],
             "ok": v.get("aprovada"), "pl": {k: (v.get("placar") or {}).get(k, 0) for k in ("sim", "nao", "abstencao")}} for v in lista if v.get("data")]


def votacoes_do_senado(armazem: Armazem, saida: Path) -> list[dict]:
    """O placar vem de votacao_senado/<id>.json (contado dos votos quando a API não dá os totais); sem o arquivo, dos totais da base."""
    lista = []
    for v in armazem.ler("senado", "votacao"):
        if not v.get("data"):
            continue
        det = v.get("detalhes") or {}
        ficha = comum.ler(saida / "votacao_senado" / f"{v['id_fonte']}.json", {}) or {}
        placar = ficha.get("placar") or det.get("totais") or {}
        aprovada = det.get("aprovada") if det.get("aprovada") in (0, 1) else {"A": 1, "R": 0}.get(v.get("resultado") or "")
        lista.append({"id": v["id_fonte"], "c": "s", "d": v["data"], "h": det.get("hora"), "p": v.get("proposicao"), "ds": (v.get("descricao") or "")[:MAX_DESCRICAO],
                      "ok": aprovada, "pl": {k: placar.get(k, 0) for k in ("sim", "nao", "abstencao")}})
    return lista


def construir(base: Path, saida: Path) -> dict[str, dict]:
    """{AAAA-MM: arquivo do mês}; sem pautas na base e sem votações, vazio."""
    armazem = Armazem(Path(base))
    props = Proposicoes(Path(saida))
    meses: dict[str, dict] = defaultdict(lambda: {"eventos": [], "votacoes": []})
    for r in armazem.ler("calendario", "pauta"):
        if m := mes(r.get("data")):
            meses[m]["eventos"].append(evento(r, props))
    for v in [*votacoes_da_camara(Path(saida)), *votacoes_do_senado(armazem, Path(saida))]:
        if m := mes(v["d"]):
            meses[m]["votacoes"].append(v)
    for m, dados in meses.items():
        dados["eventos"].sort(key=lambda e: (e["d"], e.get("h") or "", e["c"], e["id"]))
        dados["votacoes"].sort(key=lambda v: (v["d"], v.get("h") or "", v["c"], str(v["id"])))
        dados["m"] = m
    return dict(sorted(meses.items()))


def salvar(base: Path, saida: Path) -> int:
    """Grava os arquivos dos meses e o índice; devolve quantos meses."""
    meses = construir(base, saida)
    if not meses:
        return 0
    for m, dados in meses.items():
        comum.salvar(Path(saida) / "calendario" / f"{m}.json", dados)
    comum.salvar(Path(saida) / "calendario" / "indice.json", {"meses": list(meses)})
    return len(meses)
