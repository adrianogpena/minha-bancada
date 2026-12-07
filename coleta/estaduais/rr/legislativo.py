"""Parte legislativa da Assembleia de Roraima (ALE-RR): os deputados estaduais.

Porte de `coletar_deputados` e dos leitores de HTML de `scripts/coletar_estadual_rr.py`. O coletor antigo só lia os deputados do site
(`https://al.rr.leg.br/deputados-estaduais-2023/` e a ficha de cada um); proposições, tramitação, votações, presença, pautas e normas
ficam no SAPL (`sapl.al.rr.leg.br`), que responde 403 e nunca foi coletado: não há o que portar nem arquivo antigo para devolver.

Etapa `deputados`: grava `Parlamentar` (`id_fonte` = slug da ficha; `url` = a ficha; `detalhes.titular` e `detalhes.ordem`, a posição na
lista do site). A lista é refeita inteira a cada coleta (quem saiu do site sai da base); lista vazia só avisa e mantém a anterior.
"""

import re
from html import unescape

from coleta.estaduais.rr import comum
from nucleo.esquemas import Parlamentar

LEGISLATURA = "2023-2027"
CASA = "al-rr"


def cartoes(html: str) -> list[dict]:
    """[{slug, url, foto}] dos cartões da lista de deputados (um por deputado)."""
    achados = {}
    for url, slug, foto in re.findall(r'<a href="(https://al\.rr\.leg\.br/deputados/([\w-]+)/)"[^>]*><img[^>]*?\bsrc="([^"]+)"', html):
        achados.setdefault(slug, {"slug": slug, "url": url, "foto": unescape(foto)})
    return list(achados.values())


def parse_ficha(html: str) -> dict:
    """{nome, nomeCivil, partido, email} da página de um deputado (título, <h1> e meta og:description)."""
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S)
    titulo = re.search(r"<title>(.*?)</title>", html, re.S)
    nome = comum.limpar(h1.group(1)) if h1 else (comum.limpar(titulo.group(1)).split("|")[0].strip() if titulo else None)
    og = re.search(r'<meta property="og:description" content="([^"]*)"', html)
    desc = comum.limpar(og.group(1)) if og else ""
    civil = re.search(r"Nome:\s*(.+?)\s+Data\b", desc)
    partido = re.search(r"Partido:\s*(.+?)\s+Gabinete", desc)
    email = re.search(r"mailto:([^\"'\s>]+)", html) or re.search(r"e-mail:\s*(\S+@\S+)", desc)
    return {"nome": nome or None, "nomeCivil": civil.group(1).strip() if civil else None,
            "partido": comum.sigla_partido(partido.group(1)) if partido else None, "email": comum.email(email.group(1)) if email else None}


def parlamentar(c: dict, f: dict, ordem: int) -> Parlamentar:
    return Parlamentar(fonte_id=comum.F_DEPUTADOS, id_fonte=c["slug"], url=c["url"], casa=CASA, uf=comum.UF, nome=f["nome"],
                       nome_civil=f["nomeCivil"] or f["nome"], partido=f["partido"], foto=c["foto"], email=f["email"], legislatura=LEGISLATURA,
                       detalhes={"titular": True, "ordem": ordem})


def amostra_deputados(lista_html: str, ficha_html: str) -> dict:
    """Trechos da lista e da ficha que `conferir_deputados` confere (formato de tests/fixtures/contratos/estadual_rr_deputados.json)."""
    ancoras = re.findall(r'<a href="https://al\.rr\.leg\.br/deputados/[\w-]+/"[^>]*><img[^>]*?\bsrc="[^"]+"', lista_html)[:3]
    titulo = re.search(r"<title>.*?</title>", ficha_html, re.S)
    h1 = re.search(r"<h1[^>]*>.*?</h1>", ficha_html, re.S)
    og = re.search(r'<meta property="og:description" content="[^"]*"', ficha_html)
    mail = re.search(r'<a href="mailto:[^"]+"', ficha_html)
    partes = [m.group(0) if m else "" for m in (titulo, h1, og, mail)]
    return {"lista": "\n".join(ancoras), "ficha": "\n".join(partes)}


def conferir_deputados(registro: dict):
    falhas = []
    if not cartoes(registro["lista"]):
        falhas.append("lista de deputados sem cartões (link da ficha + foto)")
    f = parse_ficha(registro["ficha"])
    falhas += comum.campos_vazios(f, ("nome", "nomeCivil", "partido"), "ficha de deputado")
    return falhas, [] if f["email"] else ["ficha sem e-mail"]


def deputados(coletor) -> None:
    lista = coletor.get(comum.LISTA_DEPUTADOS, timeout=20).text
    registros, amostra = [], None
    for c in cartoes(lista):
        ficha = coletor.get(c["url"], timeout=20).text
        f = parse_ficha(ficha)
        if not f["nome"]:
            continue
        if amostra is None:
            amostra = amostra_deputados(lista, ficha)
        registros.append(parlamentar(c, f, len(registros)))
    if not registros:
        coletor.avisar("RR: lista de deputados vazia")
        return
    coletor.substituir("parlamentar", None, registros)
    if amostra:
        coletor.gravar_amostra("estadual_rr_deputados", amostra)
    print(f"RR: {len(registros)} deputados")


def etapas(coletor) -> list:
    return [("deputados", lambda: deputados(coletor))]
