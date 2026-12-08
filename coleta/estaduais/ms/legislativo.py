"""Parte legislativa da Assembleia de MS (ALEMS): deputados, pautas e ordem do dia (HTML do dia) e atas das sessões.

Porte de `scripts/coletar_estadual_ms.py`. Não coletado: proposições e votações (sistema sgpl atrás de desafio proof-of-work, não contornado), presença, normas com
autoria e emendas (não publicadas).

Etapas: `deputados` (eleitos de 2022 do TSE; al.ms.gov.br não publica a lista em formato aberto), `pautas` (instantâneo do dia: https://al.ms.gov.br/Pauta e
https://al.ms.gov.br/Ordemdodia; o histórico é o que as coletas diárias guardam) e `atas` (PDFs do portal antigo gerdocumento/2128, ano > mês > PDF, só link).
As duas últimas gravam `pautas_<ano>.json`, tipo "pauta", "ordem-do-dia" e "atas".
"""

import re
from collections import defaultdict
from html import unescape

from coleta.base import meses_recentes
from coleta.estaduais.ms import comum
from coleta.estaduais.ms.comum import (
    ANO_INICIAL, ATAS_SESSAO, ORDEM_PAGINA, PAUTA_PAGINA, PORTAL, UF, baixar_html, compactar, id_do_pdf, pasta_do_ano, pasta_do_portal)
from nucleo import normalizar

MESES_RECENTES = 2


# ---------------------------------------------------------------- deputados

def deputados(c) -> None:
    lista = c.deputados_do_tse(UF)
    if not lista:
        c.avisar("MS: sem eleitos de 2022 do TSE para deputado estadual; mantém a lista anterior")
        return
    c.substituir("parlamentar", None, [comum.parlamentar(d, n) for n, d in enumerate(lista)])
    print(f"MS: {len(lista)} deputados")


def com_deputados(c, rotulo: str) -> list[dict] | None:
    lista = comum.deputados(c)
    if not lista:
        c.avisar(f"MS: {rotulo}: sem deputados gravados (etapa deputados)")
        return None
    return lista


# ---------------------------------------------------------------- pautas (HTML do dia)

def linhas_da_pagina(html: str) -> list[str]:
    """Linhas de texto do miolo da Pauta/Ordem do dia (depois do último <hr />); o link do projeto vai no fim como `[[url]]`."""
    miolo = html.rsplit("<hr />", 1)[-1].split("</section>")[0]
    miolo = re.sub(r'<a [^>]*href="([^"]*)"[^>]*>(.*?)</a>', r"\2 [[\1]]", miolo, flags=re.S)
    miolo = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", miolo)
    texto = unescape(re.sub(r"<[^>]+>", "", miolo)).replace("\xa0", " ")
    return [linha for linha in (compactar(x) for x in texto.split("\n")) if linha]


ITEM = re.compile(r"^(\d+)\s*-\s*(.+?)\s+n[ºo°]\s*([\d.]+)/(\d{4})(?:\s*\[\[(.*?)\]\])?\s*$", re.I)
PROCESSO = re.compile(r"^Processo\s+n[ºo°]\s*([\d.]+/\d{4})\s*$", re.I)
SESSAO = re.compile(r"SESS[ÃA]O\s+(.+?)\s+DO DIA\s+(\d\d/\d\d/\d{4})", re.I)
PRAZO = re.compile(r"AT[ÉE]\s+(\d\d/\d\d/\d{4})\s*$", re.I)
CORTE_AUTOR = re.compile(r"\s[-–—](?:\s|$)")


def autor_e_ementa(linha: str) -> tuple[str, str | None]:
    partes = CORTE_AUTOR.split(linha, maxsplit=1)
    return compactar(partes[0]) or "", compactar(partes[1]) if len(partes) > 1 else None


def nomes_do_autor(autor: str) -> list[str]:
    """Nomes de deputado do campo de autoria ("Deputado X", "Deputadas A e B"); outro autor (Poder Executivo, comissão, Mesa) não tem nome."""
    m = re.match(r"^Deputad[oa]s?\s+(.+)$", autor, re.I)
    if not m:
        return []
    return [n for n in (compactar(x) for x in re.split(r"\s*,\s*|\s+e\s+", m.group(1))) if n]


def ler_pagina(html: str) -> list[dict]:
    """Blocos da página: {titulo, sessao (data ISO, só na Ordem do dia), prazoEmendas (ISO, só na Pauta), processos: [..]}. Projeto sem
    "Processo nº" ou sem linha de autoria não entra: a leitura não adivinha."""
    blocos, bloco, fase, atual = [], None, None, None

    def novo(titulo, **extra):
        nonlocal bloco, atual
        bloco = {"titulo": titulo, "processos": [], **extra}
        blocos.append(bloco)
        atual = None

    for linha in linhas_da_pagina(html):
        m_sessao = SESSAO.search(linha)
        if m_sessao and not ITEM.match(linha):
            novo(f"Sessão {m_sessao.group(1).lower()}", sessao=normalizar.data_br_iso(m_sessao.group(2)))
            fase = None
            continue
        if linha.upper().startswith("PER") and "PAUTA" in linha.upper() and "[[" not in linha:
            novo(linha[:1].upper() + linha[1:].lower(), prazoEmendas=None)
            fase = None
            continue
        pauta_aberta = bloco is not None and "prazoEmendas" in bloco and bloco["prazoEmendas"] is None
        if pauta_aberta and "PRAZO" in linha.upper() and PRAZO.search(linha):
            bloco["prazoEmendas"] = normalizar.data_br_iso(PRAZO.search(linha).group(1))
            continue
        if pauta_aberta and linha.startswith("("):
            bloco["titulo"] = f"{bloco['titulo']} {linha}"
            continue
        if bloco is not None and bloco.get("sessao") and linha.upper() == linha and re.search(r"DISCUSS|VOTA", linha) and not ITEM.match(linha):
            if not linha.startswith("PARECER"):
                fase = compactar(linha.title())
                atual = None
            continue
        m_item = ITEM.match(linha)
        if m_item and bloco is not None:
            atual = {"tipo": compactar(m_item.group(2)), "numero": m_item.group(3), "ano": int(m_item.group(4)), "processo": None, "fase": fase,
                     "autor": None, "ementa": None, "fonte": m_item.group(5) or None}
            bloco["processos"].append(atual)
            continue
        if atual is None:
            continue
        m_proc = PROCESSO.match(linha)
        if m_proc and atual["processo"] is None:
            atual["processo"] = m_proc.group(1)
        elif atual["processo"] and atual["autor"] is None and not linha.upper().startswith("PARECER"):
            atual["autor"], atual["ementa"] = autor_e_ementa(linha)
    return [{**b, "processos": [p for p in b["processos"] if p["processo"] and p["autor"]]} for b in blocos
            if any(p["processo"] and p["autor"] for p in b["processos"])]


def itens_da_pagina(c, blocos: list[dict], pagina: str, deputados_: list[dict]) -> dict:
    """{chave: item} de `pautas_<ano>.json`, tipo "ordem-do-dia" (um por sessão, id = a data) ou "pauta" (um por período de pauta, id = título
    e prazo das emendas). Deputado autor liga só por `Coletor.ligar`; nome sem par fica só como texto."""
    nomes = sorted({n for b in blocos for p in b["processos"] for n in nomes_do_autor(p["autor"])})
    ligacao = c.ligar(nomes, deputados_, uf=UF) if nomes else {}
    itens = {}
    for b in blocos:
        sessao = b.get("sessao")
        data = sessao or b.get("prazoEmendas")
        if not data:
            continue
        processos = []
        for p in b["processos"]:
            processos.append({**p, "fonte": p["fonte"] or pagina, "idsDeputados": [ligacao[n] for n in nomes_do_autor(p["autor"]) if n in ligacao]})
        ids_dep = sorted({i for p in processos for i in p["idsDeputados"]})
        tipo = "ordem-do-dia" if sessao else "pauta"
        iid = sessao if sessao else f"{b['titulo']}|{data}"
        itens[f"{tipo}|{iid}"] = {"id": iid, "tipo": tipo, "titulo": b["titulo"], "data": sessao, "prazoEmendas": b.get("prazoEmendas"),
                                  "arquivos": [], "processos": processos, "idsDeputados": ids_dep, "fonte": pagina}
    return itens


def pautas(c) -> None:
    deputados_ = com_deputados(c, "pautas")
    if deputados_ is None:
        return
    novos = {}
    for pagina in (PAUTA_PAGINA, ORDEM_PAGINA):
        itens = itens_da_pagina(c, ler_pagina(baixar_html(c, pagina)), pagina, deputados_)
        if not itens:
            raise RuntimeError(f"{pagina} sem nenhum projeto lido; mantém os arquivos anteriores")
        novos |= itens
    por_ano = defaultdict(dict)
    for chave, i in novos.items():
        por_ano[int((i["data"] or i["prazoEmendas"])[:4])][chave] = i
    for ano, itens in por_ano.items():
        anterior = comum.conteudo(c.armazem, "pautas", ano) or {}
        guardados = dict(anterior.get("itens") or {})
        guardados.update(itens)
        comum.guardar(c, "pautas", ano, {**anterior, "coletadoEm": c.hoje.isoformat(), "fonte": ORDEM_PAGINA, "itens": guardados})
        print(f"MS: pautas {ano}: {len(itens)} lidas agora, {len(guardados)} no arquivo")


# ---------------------------------------------------------------- atas das sessões

DATA_NO_TITULO = re.compile(r"(\d\d)-(\d\d)-(\d{4})")


def item_ata(titulo: str, url: str, ano_pasta: int) -> tuple[str, dict]:
    m = DATA_NO_TITULO.search(titulo)
    data = normalizar.data_br_iso(f"{m.group(1)}/{m.group(2)}/{m.group(3)}") if m else None
    if data and int(data[:4]) != ano_pasta:
        data = None
    iid = id_do_pdf(url)
    return f"atas|{iid}", {"id": iid, "tipo": "atas", "titulo": titulo, "data": data, "arquivos": [{"nome": titulo, "url": url}],
                           "fonte": PORTAL.format(ATAS_SESSAO)}


def atas(c) -> None:
    hoje = c.hoje
    for ano in range(ANO_INICIAL, hoje.year + 1):
        anterior = comum.conteudo(c.armazem, "pautas", ano) or {}
        if comum.encerrado(c, "pautas", ano) and anterior.get("atasEm"):
            continue
        pasta = pasta_do_ano(c, ATAS_SESSAO, ano)
        if not pasta:
            c.avisar(f"MS: pasta de atas {ano} não achada em gerdocumento/{ATAS_SESSAO}")
            continue
        meses = dict(anterior.get("atasMeses") or {})
        itens = dict(anterior.get("itens") or {})
        recentes = {f"{a}-{m:02d}" for a, m in meses_recentes(hoje, MESES_RECENTES)}
        lidas = 0
        try:
            for pid, titulo in pasta_do_portal(c, pasta)[0]:
                mes = normalizar.mes_numero(titulo)
                if not mes:
                    continue
                chave = f"{ano}-{mes:02d}"
                if chave in meses and chave not in recentes:
                    continue
                for t, url in pasta_do_portal(c, pid)[1]:
                    k, item = item_ata(t, url, ano)
                    itens[k] = item
                meses[chave] = hoje.isoformat()
                lidas += 1
        finally:
            comum.guardar(c, "pautas", ano, {**anterior, "coletadoEm": hoje.isoformat(), "fonte": anterior.get("fonte") or ORDEM_PAGINA,
                                             "atasEm": hoje.isoformat(), "atasMeses": meses, "itens": itens})
        print(f"MS: atas {ano}: {lidas} pastas de mês lidas, {sum(i['tipo'] == 'atas' for i in itens.values())} atas no arquivo")


def etapas(c) -> list:
    return [("deputados", lambda: deputados(c)), ("pautas", lambda: pautas(c)), ("atas", lambda: atas(c))]


# ---------------------------------------------------------------- contratos de API (tests/fixtures/contratos)

def _coletor():
    from coleta.estaduais.ms import Coletor

    return Coletor()


def _recorte_pagina(html: str) -> str:
    return html.rsplit("<hr />", 1)[-1][:7000]


def _contrato_pauta(ctx):
    return {"html": _recorte_pagina(baixar_html(_coletor(), PAUTA_PAGINA))}


def _contrato_ordem(ctx):
    return {"html": _recorte_pagina(baixar_html(_coletor(), ORDEM_PAGINA))}


def _conferir_pagina(registro):
    blocos = ler_pagina(registro.get("html", ""))
    if not blocos:
        return ["nenhum projeto lido da página"], []
    falhas = []
    for p in blocos[0]["processos"]:
        falhas += comum.campos_vazios(p, ("tipo", "numero", "ano", "processo", "autor", "ementa"), p["tipo"])
    return falhas, []


CONTRATOS_LEGISLATIVO = [
    {"nome": "estadual_ms_pauta", "fonte": PAUTA_PAGINA, "buscar": _contrato_pauta, "html": _conferir_pagina},
    {"nome": "estadual_ms_ordem_do_dia", "fonte": ORDEM_PAGINA, "buscar": _contrato_ordem, "html": _conferir_pagina},
]
