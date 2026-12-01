"""
Resumo oficial das leis citadas nas proposições: a ementa de cada lei, lida no LexML (https://www.lexml.gov.br/urn/urn:lex:br:federal:...),
que também aponta o texto no Planalto, no Senado e na Câmara.

Quais leis: as citadas (com data completa) na ementa e na ementa detalhada das proposições da Câmara e nas matérias do Senado
(regras_leis_citadas.py extrai a citação e monta a URN). Grava dados/leis.json: {id da lei: {rotulo, urn, ementa, senado, camara, consultadoEm}}:
`senado` e `camara` são as páginas da norma no Senado e na Câmara que o LexML aponta (o link do Planalto que ele traz, um
`legislacao.planalto.gov.br/...websearch`, está fora do ar e não é guardado).
O id vem de regras_leis_citadas.py (`ids.gerar_id("lei", "lexml", urn)`).

Lei já com ementa e links não é consultada de novo (a ementa de uma lei não muda); a lida antes de guardarmos os links
(sem `links` no registro) é lida uma vez mais. Lei sem ementa na resposta é tentada outra vez depois de
RENOVAR_VAZIAS_DIAS. Cada execução consulta no máximo ORCAMENTO_LEIS, com pausa entre consultas.

Uso:
    python scripts/coletar_leis.py
"""

import datetime as dt
import html
import re
import time
from pathlib import Path

import coleta_comum as comum
import regras_leis_citadas

DADOS = Path(__file__).resolve().parent.parent / "dados"
ORCAMENTO_LEIS = 400
RENOVAR_VAZIAS_DIAS = 14
PAUSA = 0.5
FALHAS_SEGUIDAS = 3   # falhas seguidas que encerram a coleta do dia: o LexML fora do ar gasta cerca de 2 min por lei; o resto fica para amanhã


def textos_citantes(dados: Path = DADOS) -> list[str]:
    """Ementas e ementas detalhadas onde uma lei pode estar citada."""
    saida = []
    for arq in sorted((dados / "proposicoes_cadastro").glob("*.json")):
        saida += [l[2] for l in (comum.ler(arq, {}) or {}).values() if len(l) > 2 and l[2]]
    for det in (comum.ler(dados / "proposicoes_detalhe.json", {}) or {}).values():
        saida += [det.get(c) for c in ("ementa", "ementaDetalhada") if det.get(c)]
    for itens in (comum.ler(dados / "senado_autorias.json", {}) or {}).values():
        saida += [i.get("ementa") for i in itens if i.get("ementa")]
    return saida


def citadas(textos) -> dict[str, dict]:
    achadas = {}
    for t in textos:
        for lei in regras_leis_citadas.citacoes(t):
            achadas.setdefault(lei["id"], lei)
    return achadas


def ler_pagina(pagina: str) -> dict:
    """Ementa e as páginas da norma no Senado e na Câmara, da página de uma norma no LexML (a ementa fica na linha 'Ementa' da
    tabela de metadados; os links, nas linhas 'Mais detalhes'). Os links saem em https e no domínio atual da Câmara (camara.leg.br)."""
    m = re.search(r"<strong>Ementa</strong></div>\s*<div[^>]*>(.*?)</div>", pagina, re.S)
    ementa = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split()) if m else None
    s = re.search(r'href="https?://legis\.senado\.leg\.br/norma/(\d+)"', pagina)
    c = re.search(r'href="https?://www2\.camara\.(?:gov|leg)\.br(/legin/[^"]*-norma-pl\.html)"', pagina)
    return {"ementa": ementa or None, "senado": f"https://legis.senado.leg.br/norma/{s.group(1)}" if s else None,
            "camara": f"https://www2.camara.leg.br{html.unescape(c.group(1))}" if c else None}


def coletar(dados: Path = DADOS, sessao=None, hoje: dt.date | None = None) -> dict:
    hoje = hoje or dt.date.today()
    arquivo = dados / "leis.json"
    cache = comum.ler(arquivo, {}) or {}
    achadas = citadas(textos_citantes(dados))
    limite = (hoje - dt.timedelta(days=RENOVAR_VAZIAS_DIAS)).isoformat()
    fila = [i for i in achadas if i not in cache or "links" not in cache[i]
            or (not cache[i].get("ementa") and cache[i].get("consultadoEm", "") < limite)][:ORCAMENTO_LEIS]
    print(f"Leis citadas: {len(achadas)}, no cache: {len(achadas.keys() & cache.keys())}; consultando {len(fila)}")
    s = sessao or comum.sessao(1)
    feitas = seguidas = 0
    for i in fila:
        lei = achadas[i]
        try:
            pagina = comum.get(s, regras_leis_citadas.url_lexml(lei["urn"]), timeout=40).text
            cache[i] = {"rotulo": lei["rotulo"], "urn": lei["urn"], **{k: v for k, v in ler_pagina(pagina).items() if v},
                        "links": True, "consultadoEm": hoje.isoformat()}
            feitas += 1
            seguidas = 0
        except Exception as e:
            comum.avisar(f"lei {lei['rotulo']}: {e}")
            seguidas += 1
            if seguidas >= FALHAS_SEGUIDAS:
                comum.avisar(f"LexML: {seguidas} falhas seguidas; o resto das leis fica para a próxima coleta")
                break
        if feitas % 50 == 0:
            comum.salvar(arquivo, cache)
        time.sleep(PAUSA)
    comum.salvar(arquivo, cache)
    print(f"Leis salvas: {feitas} novas, {len(cache)} no cache")
    return cache


if __name__ == "__main__":
    coletar()
