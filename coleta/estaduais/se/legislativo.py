"""Parte legislativa da Assembleia de Sergipe (Alese): deputados.

Porte de `scripts/coletar_estadual_se.py`. A Alese não usa SAPL.

- `deputados`: carrossel da página inicial `https://al.se.leg.br/` (nome, partido, foto e link da ficha no Alese Legis). A Alese não publica nome civil nem e-mail
  nessa página: o nome civil vem dos eleitos de 2022 do TSE (`coletor.deputados_do_tse`) quando um só nome casa. Troca a lista toda; sem cartões, só avisa e mantém a
  lista anterior.

Não coletado: o Alese Legis (`https://aleselegis.al.se.leg.br`: fichas, proposições, normas, votações, presença, pautas, atas) não respondeu em duas tentativas
(conexão recusada ou tempo esgotado) e não tem outro endereço; a página "Atas das sessões" do portal é um iframe do webmail.
"""

import re
from html import unescape

from coleta.estaduais.se import comum
from coleta.estaduais.se.comum import FICHA, HOME, UF
from nucleo import identidades, normalizar


def deputados_da_pagina(html: str) -> list[dict]:
    """Deputados do carrossel da página inicial (o carrossel repete cartões; vale um por id do Alese Legis)."""
    achados = {}
    for cartao in re.findall(r'<article class="qodef-portfolio-item.*?</article>', html, re.S):
        ident = re.search(r"parlamentar\.aspx\?id=(\d+)", cartao)
        titulo = re.search(r'<h4 class="qodef-item-title">(.*?)</h4>', cartao, re.S)
        if not ident or not titulo or not comum.limpar(titulo.group(1)):
            continue
        partido = re.search(r'qodef-ptf-category-holder"><span>(.*?)</span>', cartao, re.S)
        foto = re.search(r'<img[^>]*?\bsrc="([^"]+)"', cartao)
        nome = comum.limpar(titulo.group(1))
        achados.setdefault(ident.group(1), {
            "id": ident.group(1), "nome": nome, "nomeCivil": nome, "foto": unescape(foto.group(1)) if foto else None, "email": None, "titular": True,
            "partido": comum.sigla_partido(comum.limpar(partido.group(1))) if partido else None, "fonte": FICHA.format(ident.group(1))})
    return sorted(achados.values(), key=lambda d: normalizar.sem_acento(d["nome"]))


def completar_com_tse(deputados: list[dict], eleitos: list[dict]) -> None:
    """Preenche `nomeCivil` com o nome do TSE quando um só eleito de 2022 casa com o nome da Alese (a Alese não publica o nome civil). `eleitos`: {urna, nome}."""
    for d in deputados:
        achado = identidades.eleito_do_tse(UF, d["nome"], eleitos)
        if achado:
            d["nomeCivil"] = achado["nome"]


def eleitos_do_tse(c) -> list[dict]:
    """Eleitos de 2022 como {urna, nome}, o que `identidades.eleito_do_tse` compara."""
    return [{"urna": e["nome"], "nome": e["nomeCivil"]} for e in c.deputados_do_tse(UF) if e.get("nomeCivil")]


def deputados(c) -> None:
    html = c.get(HOME, timeout=30).text
    lista = deputados_da_pagina(html)
    if not lista:
        c.avisar("SE: nenhum deputado na página inicial da Alese; mantém a lista anterior")
        return
    completar_com_tse(lista, eleitos_do_tse(c))
    c.substituir("parlamentar", None, [comum.parlamentar(d, n) for n, d in enumerate(lista)])
    print(f"SE: {len(lista)} deputados")


def etapas(c) -> list:
    return [("deputados", lambda: deputados(c))]


# ---------------------------------------------------------------- contrato da API

def _buscar_deputados(ctx):
    from coleta.estaduais.se import Coletor

    html = Coletor().get(HOME, timeout=30).text
    return {"trecho": "\n".join(re.findall(r'<article class="qodef-portfolio-item.*?</article>', html, re.S)[:3])}


def _conferir_deputados(registro):
    falhas = []
    lista = deputados_da_pagina(registro["trecho"])
    if not lista:
        falhas.append("página inicial sem cartões de deputado (link do Alese Legis + nome)")
    for d in lista:
        if not d["partido"]:
            falhas.append(f"cartão sem partido: {d['nome']}")
        if not d["foto"]:
            falhas.append(f"cartão sem foto: {d['nome']}")
    return falhas, []


CONTRATOS_LEGISLATIVO = [
    {"nome": "estadual_se_deputados", "fonte": HOME, "buscar": _buscar_deputados, "html": _conferir_deputados},
]
