"""Resumo oficial das leis citadas nas proposições: a ementa de cada lei, lida no LexML (https://www.lexml.gov.br/urn/urn:lex:br:federal:...),
que também aponta o texto no Senado e na Câmara.

Quais leis: as citadas (com data completa) na ementa e na ementa detalhada das proposições da Câmara e nas matérias do Senado
(`nucleo.regras_leis` extrai a citação e monta a URN). Os textos vêm das proposições da Câmara e do Senado guardadas na base.

Grava `Lei` (um por lei citada, sem ano): `id_fonte` = id da lei (`nucleo.ids.gerar_id("lei", "lexml", urn)`, o mesmo do coletor antigo), `nome` =
rótulo ("Lei nº 9.250/1995"), `url` = página no LexML e, em `detalhes`, urn, ementa, senado, camara (páginas da norma no Senado e na Câmara que o
LexML aponta; o link do Planalto que ele traz, um `legislacao.planalto.gov.br/...websearch`, está fora do ar e não é guardado), links (True:
os links já foram lidos) e consultadoEm.

Lei já com ementa e links não é consultada de novo (a ementa de uma lei não muda); a lida antes de guardarmos os links (sem `links` no registro)
é lida uma vez mais. Lei sem ementa na resposta é tentada outra vez depois de RENOVAR_VAZIAS_DIAS. Cada execução consulta no máximo
ORCAMENTO_LEIS, com a pausa do registro de fontes; FALHAS_SEGUIDAS falhas seguidas encerram a coleta do dia. O que foi lido é gravado a cada
GRAVAR_A_CADA leis e ao fim (também quando o prazo acaba).
"""

import html
import re
from datetime import timedelta
from pathlib import Path

from coleta.base import PrazoEsgotado
from coleta.base import Coletor as Base
from nucleo import regras_leis
from nucleo.armazem import Armazem
from nucleo.esquemas import Lei

FONTE_ID = "leis.lexml_norma"
PASTAS_PROPOSICOES = ("camara-proposicoes", "senado")
ORCAMENTO_LEIS = 400
RENOVAR_VAZIAS_DIAS = 14
FALHAS_SEGUIDAS = 3   # falhas seguidas que encerram a coleta do dia: o LexML fora do ar gasta cerca de 2 min por lei; o resto fica para amanhã
GRAVAR_A_CADA = 50


def textos_citantes(base: Path) -> list[str]:
    """Ementas e ementas detalhadas onde uma lei pode estar citada."""
    armazem = Armazem(base)
    saida = []
    for pasta in PASTAS_PROPOSICOES:
        for p in armazem.ler(pasta, "proposicao"):
            saida += [x for x in (p.get("ementa"), (p.get("detalhes") or {}).get("ementaDetalhada")) if x]
    return saida


def citadas(textos) -> dict[str, dict]:
    achadas = {}
    for t in textos:
        for lei in regras_leis.citacoes(t):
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


def registro(ident: str, rotulo: str, urn: str, extras: dict) -> Lei:
    """`extras`: ementa, senado, camara, links, consultadoEm (os que existirem)."""
    detalhes = {"urn": urn, **{k: v for k, v in extras.items() if v not in (None, "")}}
    return Lei(fonte_id=FONTE_ID, id_fonte=ident, url=regras_leis.url_lexml(urn), nome=rotulo, detalhes=detalhes)


class Coletor(Base):
    CHAVE = "leis"
    CONTRATOS = []
    orcamento = ORCAMENTO_LEIS

    def etapas(self):
        return [("leis", self.leis)]

    def fila(self, achadas: dict[str, dict], cache: dict[str, Lei]) -> list[str]:
        limite = (self.hoje - timedelta(days=RENOVAR_VAZIAS_DIAS)).isoformat()
        fila = [i for i in achadas if i not in cache or "links" not in cache[i].detalhes
                or (not cache[i].detalhes.get("ementa") and cache[i].detalhes.get("consultadoEm", "") < limite)]
        return fila[:self.orcamento]

    def leis(self) -> dict[str, Lei]:
        cache = {r.id_fonte: r for r in self.armazem.ler_modelos(self.CHAVE, Lei)}
        achadas = citadas(textos_citantes(self.base))
        fila = self.fila(achadas, cache)
        print(f"Leis citadas: {len(achadas)}, no cache: {len(achadas.keys() & cache.keys())}; consultando {len(fila)}")
        novas: list[Lei] = []
        seguidas = 0
        try:
            for i in fila:
                lei = achadas[i]
                try:
                    pagina = self.get(regras_leis.url_lexml(lei["urn"]), timeout=40).text
                except PrazoEsgotado:
                    raise
                except Exception as e:  # noqa: BLE001
                    self.avisar(f"lei {lei['rotulo']}: {e}")
                    seguidas += 1
                    if seguidas >= FALHAS_SEGUIDAS:
                        self.avisar(f"LexML: {seguidas} falhas seguidas; o resto das leis fica para a próxima coleta")
                        break
                    continue
                seguidas = 0
                cache[i] = registro(i, lei["rotulo"], lei["urn"], {**ler_pagina(pagina), "links": True, "consultadoEm": self.hoje.isoformat()})
                novas.append(cache[i])
                if len(novas) % GRAVAR_A_CADA == 0:
                    self.gravar(novas[-GRAVAR_A_CADA:])
        finally:
            resto = len(novas) % GRAVAR_A_CADA
            if resto:
                self.gravar(novas[-resto:])
        print(f"Leis salvas: {len(novas)} novas, {len(cache)} no cache")
        return cache
