"""
Monta o e-mail com o que mudou nos dados num dia, lendo o registro de eventos (`base/eventos/`, ver acompanhar.eventos).
Gera resumo.html e resumo.txt; com --enviar, manda por SMTP usando as variáveis SMTP_HOST, SMTP_PORT, SMTP_USUARIO,
SMTP_SENHA e EMAIL_PARA (os mesmos segredos de antes).

O dia do registro é o da coleta (madrugada seguinte); o texto e os links falam do "dia dos fatos" (o dia anterior), como o feed e o
site sempre fizeram.

Uso:
    python -m acompanhar.email [--base base] [--data AAAA-MM-DD] [--saida PASTA] [--enviar]
    (padrão: o último dia do registro)
"""

import argparse
import html
import os
import smtplib
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import quote

from acompanhar import SITE_URL, eventos
from nucleo import regras_fuso
from nucleo.esquemas import Evento

LIMITE = 12  # itens listados por seção; o resto vira "e mais N"
TIPOS_DESTAQUE = ("PL", "PLP", "PEC", "PDL", "MPV")
NOVA = {0: ("proposição nova", "proposições novas"), 1: ("matéria nova", "matérias novas"), 3: ("novo", "novos")}   # por ordem da seção


def dia_dos_fatos(coleta: str) -> str:
    """Dia dos fatos (AAAA-MM-DD) de um dia de coleta: a coleta roda de madrugada e traz o dia anterior."""
    return (date.fromisoformat(coleta) - timedelta(days=1)).isoformat()


def dia_da_coleta(fatos: str) -> str:
    return (date.fromisoformat(fatos) + timedelta(days=1)).isoformat()


def hoje() -> str:
    """Dia de hoje em Brasília. Sem --data, só se envia o registro de hoje: se a coleta não registrou o dia, o de ontem não é mandado de novo."""
    return datetime.now(regras_fuso.BRASILIA).date().isoformat()


def ultimo_dia(base) -> str | None:
    """Dia de coleta mais recente do registro (dias.jsonl; sem ele, o do último evento); None se o registro está vazio."""
    dias = [d.data for d in eventos.ler_dias(base)] or [e.data for e in eventos.ler_eventos(base)]
    return max(dias) if dias else None


def eventos_dos_fatos(base, inicio: str, fim: str | None = None) -> list[Evento]:
    """Eventos dos dias dos fatos `inicio` a `fim` (inclusive), na ordem da página de cada dia."""
    lista = list(eventos.ler_eventos(base, dia_da_coleta(inicio), dia_da_coleta(fim or inicio)))
    return sorted(lista, key=lambda e: (e.data, e.ordem))


def link_historico(data: str, locais=None, periodo: str = "dia") -> str:
    """Página do histórico (detalhes e fontes) para um dia dos fatos AAAA-MM-DD, filtrada por códigos de local ou político quando houver.
    `periodo` "semana" ou "mes": a página abre a semana ou o mês que contém `data`."""
    return (f"{SITE_URL}/historico.html?dia={dia_da_coleta(data)}" + (f"&periodo={periodo}" if periodo != "dia" else "")
            + (f"&locais={quote(','.join(sorted({'BR' if c == 'FEDERAL' else c for c in locais})), safe=',:')}" if locais and "BR" not in locais else ""))


def cont(n: int, um: str, varios: str) -> str:
    """"1 novo", "3 novos"; vazio quando n é 0, para não listar zeros nos títulos."""
    return f"{n} {um if n == 1 else varios}" if n else ""


def juntar(*partes: str) -> str:
    return ", ".join(p for p in partes if p)


def cortar(texto: str, n: int = 160) -> str:
    texto = " ".join((texto or "").split())
    return texto if len(texto) <= n else texto[: n - 1] + "…"


def peso(e: Evento) -> int:
    return e.quantidade or 1   # o evento "lote" resume vários registros


def grupo(e: Evento) -> tuple[int, str, str, str | None]:
    """(ordem, título da seção, nome curto, UF) do evento: a casa ou o local de onde vem."""
    uf = e.local.split(":", 1)[1] if ":" in e.local else None
    if e.fonte_id == "camara-proposicoes":
        return 0, "Câmara dos Deputados", "Câmara", None
    if e.fonte_id == "senado-materias":
        return 1, "Senado", "Senado", None
    if e.fonte_id in ("camara-votacoes", "senado-votacoes"):
        return 2, "Votações no Plenário", "Plenário", None
    if e.fonte_id == "executivo":
        return 3, "Executivo", "Executivo", None
    if e.fonte_id == "ministros":
        return 4, "Ministros", "Ministros", None
    if e.fonte_id == "tse" or e.tipo == "eleicao":
        return 9, "TSE", "TSE", uf
    if e.local.startswith("MUN:"):
        return 8, f"Câmara da capital {uf}", "Capital", uf
    if e.tipo == "votacao":
        return 7, f"Votações da Assembleia {uf}", "Votações", uf
    if any(p.get("codigo") == f"gov:{uf}" for p in e.politicos):
        return 6, f"Governo do estado {uf}, projetos enviados à Assembleia", "Governo", uf
    return 5, f"Assembleia {uf}" if uf else "Assembleia", "Assembleia", uf


def linha(e: Evento) -> str:
    """Uma linha de texto simples do evento."""
    antes_depois = f"{e.mudanca[0] or '—'} → {e.mudanca[1] or '—'}" if e.mudanca and len(e.mudanca) == 2 else ""
    if e.tipo == "ministro":
        ministro = next((p for p in e.politicos if str(p.get("codigo") or "").startswith("min:")), None)
        quem = f"{ministro['nome']}, {ministro['cargo']} — " if ministro and ministro.get("cargo") else ""
        return f"{quem}{e.titulo}: {e.resumo or ''}" + (f" ({antes_depois})" if antes_depois else "") + (f" — {cortar(e.texto)}" if e.texto else "")
    if e.tipo == "situacao":
        return f"{e.titulo}: {antes_depois or e.resumo or '—'}"
    if e.tipo == "votacao" or e.tipo == "eleicao":
        return f"{e.titulo}: {antes_depois or e.resumo or '—'}"
    if e.tipo == "lote":
        return e.titulo
    return f"{e.titulo} — {cortar(e.texto)}" if e.texto else e.titulo


def itens_do_grupo(ordem: int, lista: list[Evento]) -> list[str]:
    if ordem == 0:   # Câmara: projetos de destaque listados, o resto só contado por tipo
        novas = [e for e in lista if e.tipo == "nova"]
        dest = [e for e in novas if e.titulo.split(" ", 1)[0] in TIPOS_DESTAQUE]
        saida = [linha(e) for e in dest[:LIMITE]]
        if len(dest) > LIMITE:
            saida.append(f"…e mais {len(dest) - LIMITE} projetos")
        resto = ", ".join(f"{n} {t}" for t, n in Counter(e.titulo.split(" ", 1)[0] for e in novas).most_common() if t not in TIPOS_DESTAQUE)
        if resto:
            saida.append(f"Outros: {resto}")
        mudancas = [e for e in lista if e.tipo != "nova"]
        saida += [linha(e) for e in mudancas[:LIMITE]]
        if len(mudancas) > LIMITE:
            saida.append(f"…e mais {len(mudancas) - LIMITE}")
        return saida
    saida = [linha(e) for e in lista[:LIMITE]]
    if len(lista) > LIMITE:
        saida.append(f"…e mais {len(lista) - LIMITE}")
    return saida


def agrupados(lista: Iterable[Evento]) -> list[tuple[tuple, list[Evento]]]:
    por_grupo = defaultdict(list)
    for e in lista:
        por_grupo[grupo(e)].append(e)
    return sorted(por_grupo.items(), key=lambda kv: (kv[0][0], kv[0][3] or ""))


def titulo_do_grupo(ordem: int, rotulo: str, lista: list[Evento]) -> str:
    conta = Counter()
    for e in lista:
        conta[e.tipo if e.tipo in ("situacao", "votacao", "ministro", "eleicao") else "nova"] += peso(e)
    nova = NOVA.get(ordem, ("nova", "novas"))
    partes = juntar(cont(conta["nova"], *nova), cont(conta["situacao"], "com nova situação", "com nova situação"),
                    cont(conta["votacao"], "votação", "votações"), cont(conta["ministro"], "novidade", "novidades"),
                    cont(conta["eleicao"], "registro de eleitos", "registros de eleitos"))
    return f"{rotulo} — {partes}"


def linhas(lista: Iterable[Evento]) -> list[tuple[str, list[str]]]:
    """Seções (título, itens de texto simples)."""
    return [(titulo_do_grupo(g[0], g[1], evs), itens_do_grupo(g[0], evs)) for g, evs in agrupados(lista)]


def resumo_curto(lista: Iterable[Evento], limite: int = 3) -> str:
    """O que mudou em poucas palavras, para título de item de feed e assunto de e-mail (leitores cortam em ~40 caracteres): "Câmara 4 · Senado 1"."""
    contas, ufs = Counter(), defaultdict(set)
    for g, evs in agrupados(lista):
        contas[(g[0], g[2])] += sum(peso(e) for e in evs)
        if g[3]:
            ufs[(g[0], g[2])].add(g[3])
    textos = []
    for (ordem, nome), n in sorted(contas.items()):
        uf = ufs[(ordem, nome)]
        textos.append(f"{nome} {next(iter(uf))} {n}" if len(uf) == 1 else f"{nome} {n}")
    if len(textos) > limite:
        textos = textos[:limite] + [f"+{len(textos) - limite}"]
    return " · ".join(textos)


def resumo_longo(lista: Iterable[Evento]) -> str:
    """Os títulos das seções em uma linha, para abrir o corpo do item de feed (a prévia que o leitor mostra)."""
    return " · ".join(a.replace(" — ", ": ") for a, _ in linhas(lista))


def montar(lista: Iterable[Evento], titulo: str, rodape: tuple[str, str] = ("", ""), detalhes: str | None = None, sumario: bool = True, periodo: str = "dia") -> tuple[str, str]:
    """`detalhes`: link da página do histórico, com todos os itens e as fontes. `periodo` ("dia", "semana" ou "mes") diz o que o link abre."""
    secoes = linhas(lista)
    if not secoes:
        txt = "Nenhum dado novo nesta execução."
        return f"<p>{txt}</p>", txt
    h = [f"<h1 style='font:600 20px Arial'>{html.escape(titulo)}</h1>"]
    t = [titulo, "=" * len(titulo)]
    if sumario:
        h.append("<ul style='font:14px Arial;padding-left:18px'>" + "".join(f"<li>{html.escape(a)}</li>" for a, _ in secoes) + "</ul>")
    for a, itens in secoes:
        h.append(f"<h2 style='font:600 16px Arial;margin:22px 0 6px;border-bottom:1px solid #ddd'>{html.escape(a)}</h2>")
        if itens:
            h.append("<ul style='font:13px Arial;color:#333;padding-left:18px'>" + "".join(f"<li style='margin:3px 0'>{html.escape(i)}</li>" for i in itens) + "</ul>")
        t += ["", a] + [f"  - {i}" for i in itens]
    if detalhes:
        pedido = {"semana": "Veja cada item da semana, com a fonte oficial", "mes": "Veja cada item do mês, com a fonte oficial"}.get(periodo, "Veja cada item, com a fonte oficial")
        nome = {"semana": "Abrir o histórico da semana", "mes": "Abrir o histórico do mês"}.get(periodo, "Abrir o histórico do dia")
        h.append(f"<p style='font:14px Arial'><b>Quer mais detalhes?</b> {pedido}: <a href='{html.escape(detalhes)}'>{nome}</a></p>")
        t += ["", f"Quer mais detalhes? {pedido}: {detalhes}"]
    h.append(f"<p style='font:12px Arial;color:#666'>Ver no site: <a href='{SITE_URL}/'>{SITE_URL}/</a></p>{rodape[0]}")
    t += ["", f"Ver no site: {SITE_URL}/"] + ([rodape[1]] if rodape[1] else [])
    return "<div style='max-width:680px;margin:auto'>" + "".join(h) + "</div>", "\n".join(t)


def mensagem(assunto: str, destino: str, corpo_html: str, corpo_txt: str, extra: dict | None = None) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = assunto, os.environ["SMTP_USUARIO"], destino
    for k, v in (extra or {}).items():
        msg[k] = v
    msg.set_content(corpo_txt)
    msg.add_alternative(corpo_html, subtype="html")
    return msg


def smtp():
    s = smtplib.SMTP_SSL(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", "465")))
    s.login(os.environ["SMTP_USUARIO"], os.environ["SMTP_SENHA"])
    return s


def enviar(assunto: str, corpo_html: str, corpo_txt: str) -> None:
    with smtp() as s:
        s.send_message(mensagem(assunto, os.environ["EMAIL_PARA"], corpo_html, corpo_txt))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--base", default="base", help="base com eventos/ (padrão: base)")
    p.add_argument("--data", help="dia da coleta (AAAA-MM-DD); padrão: o último do registro")
    p.add_argument("--saida", default=".")
    p.add_argument("--enviar", action="store_true")
    a = p.parse_args()
    coleta = a.data or ultimo_dia(a.base)
    if not coleta:
        raise SystemExit(f"Nenhum evento em {a.base}/eventos/.")
    data = dia_dos_fatos(coleta)
    titulo = f"Minha Bancada — o que mudou em {data[8:]}/{data[5:7]}/{data[:4]}"
    h, t = montar(eventos.eventos_do_dia(a.base, coleta), titulo, detalhes=link_historico(data))
    saida = Path(a.saida)
    saida.mkdir(parents=True, exist_ok=True)
    (saida / "resumo.html").write_text(f"<!doctype html><meta charset=utf-8><title>{titulo}</title>{h}", encoding="utf-8")
    (saida / "resumo.txt").write_text(t, encoding="utf-8")
    print(t)
    if not a.enviar:
        return
    if not a.data and coleta != hoje():
        print(f"O último dia do registro é {coleta}, não o de hoje; nada enviado.")
        return
    enviar(titulo, h, t)


if __name__ == "__main__":
    main()
