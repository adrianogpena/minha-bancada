"""Consulta pública de processos eletrônicos do SUAP da Câmara Municipal de Goiânia (suap.camaragyn.go.gov.br).

O servidor não envia o certificado intermediário da Let's Encrypt (YR2): o coletor declara a cadeia (`scripts/certs/letsencrypt_yr.pem`
mais as raízes do certifi) em `CADEIAS[HOST]` e a base a usa como `verify=`.
"""

import html
import re

HOST = "suap.camaragyn.go.gov.br"
CONSULTA = f"https://{HOST}/camara/consulta_publica/"
PROCESSO = f"https://{HOST}/processo_eletronico/visualizar_processo/"


def _texto(trecho: str, padrao: str) -> str:
    x = re.search(padrao, trecho, re.S)
    return html.unescape(re.sub(r"<[^>]+>", "", x.group(1))).strip() if x else ""


def processos(html_pagina: str) -> tuple[int, list[dict]]:
    """(total de itens da consulta, processos da página): {uuid, assunto, interessados, criado, situacao}, textos crus."""
    m = re.search(r"Total de (\d+) ite", html_pagina)
    total = int(m.group(1)) if m else 0
    itens = []
    for b in re.split(r'<div class="general-box">', html_pagina)[1:]:
        uuid = re.search(r"visualizar_processo/([0-9a-f-]+)/", b)
        itens.append({"uuid": uuid.group(1) if uuid else None,
                      "assunto": re.sub(r"\s+", " ", _texto(b, r"<dt>Assunto:</dt><dd>(.*?)</dd>")),
                      "interessados": _texto(b, r"Interessados:</dt><dd>(.*?)</dd>"),
                      "criado": _texto(b, r"cria..o:</dt><dd>(.*?)</dd>"),
                      "situacao": _texto(b, r'<span class="status status-(?!publico)[^"]*">([^<]*)')})
    return total, itens


def pagina(coletor, ano: int, n: int, classificacao: str = "PL", interessado: str = "Prefeito") -> tuple[int, list[dict]]:
    """Página `n` da consulta de processos do `interessado` no ano."""
    r = coletor.get(CONSULTA, params={"classificacao": classificacao, "interessado": interessado, "ano": ano, "page": n},
                    timeout=120, headers={"Accept": "text/html"})
    return processos(r.text)


def todos(coletor, ano: int, **filtro) -> list[dict]:
    """Todos os processos do ano; falha se o total lido não bate com o que a consulta anuncia."""
    lidos, n, tudo = 0, 1, []
    while True:
        total, pg = pagina(coletor, ano, n, **filtro)
        lidos += len(pg)
        tudo += pg
        if not pg or lidos >= total:
            break
        n += 1
    if lidos != total:
        raise RuntimeError(f"{ano}: lidos {lidos} de {total} processos")
    return tudo


def link_processo(uuid: str) -> str:
    return f"{PROCESSO}{uuid}/"
