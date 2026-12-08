"""
Feeds RSS do "Fique informado": um arquivo por local (Brasil, estado, capital) e por político acompanhável,
em site/feeds/<código>.xml. Cada dia com novidade no escopo vira um item. Não guarda nenhum dado de leitor:
quem assina é o leitor de RSS dele, que busca o arquivo estático.

Os códigos são os mesmos do campo "a" de site/dados/indice/<UF>.json:
    BR (tudo)  FEDERAL  UF:<sigla>  MUN:<sigla> (capital)  pres  min:<pasta do ministro>  dep:<id da Câmara>  gov:<UF>  est:<UF>:<id no SAPL>  pref:<UF>
O nome do arquivo troca ":" por "-" (UF:AC -> UF-AC.xml).

Lê o registro de eventos (`base/eventos/`, ver acompanhar.eventos): cada evento diz a que códigos pertence (`codigos`). Os nomes dos
feeds vêm de site/dados (cobertura.json e indice/), já gerado.

Uso:
    python -m acompanhar.feeds [--base base] [--saida site/feeds] [--dias 14] [--site site/dados]
"""

import argparse
import html
import json
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

from acompanhar import SITE_URL, email as r, eventos
from nucleo.esquemas import Evento

UFS = {"AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas", "BA": "Bahia", "CE": "Ceará", "DF": "Distrito Federal",
       "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão", "MT": "Mato Grosso", "MS": "Mato Grosso do Sul", "MG": "Minas Gerais",
       "PA": "Pará", "PB": "Paraíba", "PR": "Paraná", "PE": "Pernambuco", "PI": "Piauí", "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte",
       "RS": "Rio Grande do Sul", "RO": "Rondônia", "RR": "Roraima", "SC": "Santa Catarina", "SP": "São Paulo", "SE": "Sergipe", "TO": "Tocantins"}


def codigos(e: Evento) -> set[str]:
    """Códigos de feed (e de assinatura) a que o evento pertence. BR leva tudo; FEDERAL o que é do Congresso, da Presidência e dos Ministérios;
    UF:<sigla> o do estado (Assembleia, governo, votações) e, no federal, o de cada estado com deputado entre os autores; MUN:<sigla> o da capital; e cada político
    do evento leva o seu código (dep:, est:, gov:, pref:, pres, min:). Eleitos do TSE ficam fora dos feeds e dos avisos."""
    if e.tipo == "eleicao":
        return set()
    c = {"BR"} | {p["codigo"] for p in e.politicos if p.get("codigo")}
    if e.local == "BR":
        c.add("FEDERAL")
        deps = [p for p in e.politicos if str(p.get("codigo") or "").startswith("dep:")]
        c |= {f"UF:{p.get('uf') or e.uf}" for p in deps if p.get("uf") or e.uf}
    else:
        c.add(e.local)
    return c


def selecionar(lista: Iterable[Evento], regras: set[str]) -> list[Evento]:
    """Os eventos que cabem nas regras (códigos) de um assinante."""
    return [e for e in lista if codigos(e) & regras]


def vazio(lista: list[Evento]) -> bool:
    return not lista


def arquivo(codigo: str) -> str:
    return codigo.replace(":", "-") + ".xml"


def rotulos(site_dados: Path) -> dict[str, str]:
    """código -> nome do feed, a partir do que o site já gerou (cobertura.json e índice dos políticos)."""
    indice = site_dados / "indice"
    cob = json.loads((site_dados / "cobertura.json").read_text(encoding="utf-8"))
    mapa = {"BR": "Tudo: Brasil, estados e capitais", "FEDERAL": "Federal: Câmara, Senado, Presidência e Ministérios"}
    mapa |= {f"UF:{u}": f"Estado: {UFS.get(u, u)}" for u in cob["estados"]}
    mapa |= {f"MUN:{u}": f"Capital: {m} ({u})" for u, m in cob["capitais"].items()}
    for arq in sorted(indice.glob("[A-Z][A-Z].json")):
        for x in json.loads(arq.read_text(encoding="utf-8")):
            if x.get("codigoFeed"):
                mapa.setdefault(x["codigoFeed"], f"{x['cargo']}: {x['nome']}")
    for x in json.loads((indice / "MIN.json").read_text(encoding="utf-8")) if (indice / "MIN.json").is_file() else []:
        mapa.setdefault(x["codigoFeed"], f"{x['cargo']}: {x['nome']}")
    return mapa


def dias(base, n: int) -> list[str]:
    """Os últimos n dias de coleta do registro (AAAA-MM-DD), do mais novo ao mais antigo."""
    datas = {d.data for d in eventos.ler_dias(base)} or {e.data for e in eventos.ler_eventos(base)}
    return sorted(datas, reverse=True)[:n]


def item(titulo: str, data: str, codigo: str, corpo: str) -> str:
    """Um dia do feed (`data`: dia dos fatos); o link leva à página do histórico daquele dia, já filtrada pelo local ou político do feed."""
    quando = datetime.fromisoformat(data).replace(hour=12, tzinfo=UTC) + timedelta(days=1)   # publicado na coleta do dia seguinte
    return (f"<item><title>{html.escape(titulo)}</title><link>{html.escape(r.link_historico(data, [codigo]))}</link>"
            f"<guid isPermaLink=\"false\">minha-bancada-{html.escape(codigo)}-{data}</guid>"
            f"<pubDate>{format_datetime(quando)}</pubDate><description>{html.escape(corpo)}</description></item>")


def feed(codigo: str, nome: str, itens: list[str]) -> str:
    return ("<?xml version=\"1.0\" encoding=\"UTF-8\"?><rss version=\"2.0\"><channel>"
            f"<title>Minha Bancada — {html.escape(nome)}</title><link>{SITE_URL}/informado.html</link>"
            f"<description>O que mudou, por dia, em: {html.escape(nome)}</description><language>pt-BR</language>"
            + "".join(itens) + "</channel></rss>")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--base", default="base", help="base com eventos/ (padrão: base)")
    p.add_argument("--saida", default="site/feeds")
    p.add_argument("--dias", type=int, default=14)
    p.add_argument("--site", default=str(eventos.SITE_DADOS), help="site/dados já gerado, para os nomes dos feeds")
    a = p.parse_args()
    nomes = rotulos(Path(a.site))
    lista = dias(a.base, a.dias)
    por_dia = defaultdict(list)
    for e in eventos.ler_eventos(a.base, min(lista), max(lista)) if lista else []:
        por_dia[e.data].append(e)
    itens = defaultdict(list)
    for coleta in lista:
        data = r.dia_dos_fatos(coleta)
        por_codigo = defaultdict(list)
        for e in sorted(por_dia[coleta], key=lambda x: x.ordem):
            for codigo in codigos(e) & nomes.keys():
                por_codigo[codigo].append(e)
        for codigo, parte in por_codigo.items():
            h, _ = r.montar(parte, r.resumo_longo(parte), detalhes=r.link_historico(data, [codigo]), sumario=False)
            itens[codigo].append(item(f"{data[8:]}/{data[5:7]}: {r.resumo_curto(parte)}", data, codigo, h))
    saida = Path(a.saida)
    saida.mkdir(parents=True, exist_ok=True)
    for antigo in saida.glob("*.xml"):
        antigo.unlink()
    for codigo, nome in nomes.items():
        (saida / arquivo(codigo)).write_text(feed(codigo, nome, itens[codigo]), encoding="utf-8")
    print(f"Feeds: {len(nomes)} arquivos, {sum(1 for v in itens.values() if v)} com itens, {len(lista)} dias lidos")


if __name__ == "__main__":
    main()
