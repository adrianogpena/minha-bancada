"""Gastos da Assembleia de Santa Catarina (Alesc): remuneração, cota dos gabinetes, diárias, gabinete, contratos e atas do órgão e regras da cota.

Porte de `scripts/coletar_estadual_sc.py`. Fonte: portal da transparência (`transparencia.alesc.sc.gov.br`; HTML, CSV por ano e contracheque em resposta HTMX) e a página
de regulamentação interna (`leis.alesc.sc.gov.br`). Leem os deputados gravados pela etapa `deputados`.

Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma):
- `gabinetes e diárias`: CSV do ano inteiro (gabinetes parlamentares e diárias, só vínculo "Deputado"); ano encerrado (anterior ao passado, já lido) não é baixado de novo.
- `remuneração`: contracheque de cada deputado, por mês, nos dois últimos anos; só os meses que faltam e os dois mais recentes são lidos.
- `gabinete`: servidores por setor "GAB DEP <nome>" (sem valores), relido uma vez por semana.
- `contratos do órgão`: cards de contratos e atas de registro de preço por ano de vigência; ano encerrado não é relido; lista vazia mantém o que havia.
- `regras da cota`: o ato mais novo sobre as cotas de custeio do gabinete.
"""

import csv
import io
import re
from datetime import date
from html import unescape

from coleta.base import meses_recentes
from coleta.estaduais.sc import comum
from coleta.estaduais.sc.legislativo import parse_deputados
from coleta.estaduais.sc.comum import (
    CABECALHO_AJAX, CONTRATOS_URL, DEPUTADOS_URL, DIARIAS_PAGINA, GABINETES_PAGINA, LEIS, MESES_RECENTES, PRIMEIRO_ANO, REGRAS_URL, SERVIDORES_URL, TIMEOUT,
    TRANSPARENCIA, compactar, limpar)
from nucleo import normalizar

SETOR_GABINETE = re.compile(r"^\s*GAB\.?\s*DEP\.?\s+(.+)$", re.I)
GABINETE_DIAS = 7   # ~130 páginas (um setor por deputado): relido uma vez por semana


def mes_anterior(ano: int, mes: int) -> tuple[int, int]:
    return (ano - 1, 12) if mes == 1 else (ano, mes - 1)


def com_deputados(c, rotulo: str) -> list[dict] | None:
    lista = comum.deputados(c)
    if not lista:
        c.avisar(f"SC: {rotulo}: sem deputados gravados (etapa deputados)")
        return None
    return lista


# ---------------------------------------------------------------- remuneração (contracheque)

def parse_contracheque(html: str) -> dict:
    """{bruto, liquido, componentes:{nome: valor}}; descontos saem negativos."""
    componentes = {}
    for nome, valor in re.findall(r'<tr><td>([^<]+)</td><td class="text-end[^"]*">([^<]+)</td>', html):
        v = normalizar.valor_br(valor)
        if v is not None:
            componentes[unescape(nome).strip()] = v
    bruto = re.search(r"BRUTO</td>\s*<td[^>]*>\s*(R\$[^<]+)<", html)
    liquido = re.search(r"L.QUIDO</td>\s*<td[^>]*>\s*(R\$[^<]+)<", html)
    return {"bruto": normalizar.valor_br(bruto.group(1)) if bruto else None, "liquido": normalizar.valor_br(liquido.group(1)) if liquido else None,
            "componentes": componentes}


def itens_remuneracao(contracheques: dict, mes: int, ano: int) -> list[dict]:
    pagina = f"{DEPUTADOS_URL}?ano={ano}&mes={mes}"
    return [{"idDeputado": ident, "mes": mes, **cc, "fonte": pagina} for ident, cc in contracheques.items()]


def remuneracao(c) -> None:
    hoje = c.hoje
    for ano in range(hoje.year - comum.ANOS_REMUNERACAO + 1, hoje.year + 1):
        itens = comum.itens_gravados_de(c.armazem.ler(c.CHAVE, "despesa", ano), "remuneracao")
        feitos = {i["mes"] for i in itens}
        for mes in range(1, 13):
            if (ano, mes) > (hoje.year, hoje.month):
                break
            if mes in feitos and (ano, mes) not in meses_recentes(hoje, MESES_RECENTES):
                continue
            itens = [i for i in itens if i["mes"] != mes]
            lista = parse_deputados(c.get(DEPUTADOS_URL, params={"ano": ano, "mes": mes}, timeout=TIMEOUT).text)
            contracheques = {}
            for d in lista:
                r = c.get(f"{DEPUTADOS_URL}/contracheque/{d['idContracheque']}", params={"ano": ano, "mes": mes}, headers=CABECALHO_AJAX, timeout=TIMEOUT)
                cc = parse_contracheque(r.text)
                if cc["bruto"] is not None:
                    contracheques[d["idContracheque"]] = cc
            itens += itens_remuneracao(contracheques, mes, ano)
        itens.sort(key=lambda i: (i["mes"], str(i["idDeputado"])))
        comum.trocar_despesas(c, ano, "remuneracao", itens)
        c.gravar([comum.coleta_arquivo("remuneracao", ano, hoje)])
        print(f"SC: remuneração {ano} {len(itens)} registros")


# ---------------------------------------------------------------- CSV (gabinetes e diárias)

def ler_csv(texto: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(texto.lstrip("﻿")), delimiter=";"))


def itens_gabinetes(linhas: list[dict], deputados: list[dict], ligar) -> list[dict]:
    """`ligar` = `Coletor.ligar`."""
    ligados = ligar(sorted({linha["Conta"] for linha in linhas if linha.get("Conta")}), deputados)
    itens = []
    for linha in linhas:
        did, data = ligados.get(linha.get("Conta")), normalizar.data_br_iso(linha.get("Data de Referência"))
        if did is None or data is None:
            continue
        categoria = " / ".join(x for x in (linha.get("Verba"), linha.get("Descrição")) if x)
        itens.append({"idDeputado": did, "mes": int(data[5:7]), "categoria": categoria, "fornecedor": compactar(linha.get("Favorecido")), "cnpj": None,
                      "valor": normalizar.valor_br(linha.get("Valor")), "data": data, "trecho": linha.get("Trecho") or None, "fonte": GABINETES_PAGINA})
    return itens


def itens_diarias(linhas: list[dict], deputados: list[dict], ligar) -> list[dict]:
    so_deputados = [linha for linha in linhas if linha.get("Vínculo") == "Deputado"]
    ligados = ligar(sorted({linha["Nome"] for linha in so_deputados}), deputados)
    itens = []
    for linha in so_deputados:
        did, data = ligados.get(linha["Nome"]), normalizar.data_br_iso(linha.get("Data"))
        if did is None or data is None:
            continue
        itens.append({"idDeputado": did, "data": data, "destino": None, "motivo": None, "valor": normalizar.valor_br(linha.get("Valor")),
                      "quantidade": normalizar.valor_br(linha.get("Quantidade")), "fonte": linha.get("Relatório") or DIARIAS_PAGINA})
    return itens


def gabinetes_e_diarias(c) -> None:
    lista = com_deputados(c, "gabinetes e diárias")
    if lista is None:
        return
    hoje = c.hoje
    for ano in range(PRIMEIRO_ANO, hoje.year + 1):
        if comum.encerrado(c, "verbas", ano) and comum.encerrado(c, "diarias", ano):
            continue
        gab = itens_gabinetes(ler_csv(c.get(f"{GABINETES_PAGINA}/csv/{ano}", timeout=TIMEOUT).content.decode("utf-8-sig")), lista, c.ligar)
        dia = itens_diarias(ler_csv(c.get(f"{DIARIAS_PAGINA}/csv/{ano}", timeout=TIMEOUT).content.decode("utf-8-sig")), lista, c.ligar)
        comum.trocar_despesas(c, ano, "verba", gab)
        comum.trocar_despesas(c, ano, "diaria", dia)
        c.gravar([comum.coleta_arquivo("verbas", ano, hoje), comum.coleta_arquivo("diarias", ano, hoje)])
        print(f"SC: {ano} gabinetes {len(gab)}, diárias {len(dia)}")


# ---------------------------------------------------------------- gabinete

def setores_de_gabinete(html: str) -> dict[str, str]:
    """{setor_id: nome do deputado} das opções "GAB DEP <nome>" do filtro de lotação."""
    return {i: m.group(1).strip() for i, rotulo in re.findall(r'<option value="(\d+)"[^>]*>\s*([^<]+)', html)
            if (m := SETOR_GABINETE.match(limpar(rotulo)))}


def servidores_da_pagina(html: str) -> list[dict]:
    return [{"nome": limpar(n), "vinculo": limpar(v), "lotacao": limpar(lot), "matricula": i}
            for n, v, lot, i in re.findall(r'<td class="fw-semibold">(.*?)</td>\s*<td>(.*?)</td>\s*<td class="small">(.*?)</td>.*?/servidores/contracheque/(\d+)', html, re.S)]


def gabinete(c) -> None:
    lista = com_deputados(c, "gabinete")
    if lista is None:
        return
    anterior = comum.coleta_lida(c, "gabinete", None)
    if anterior and anterior.get("coletado_em") and (c.hoje - date.fromisoformat(anterior["coletado_em"])).days < GABINETE_DIAS:
        return
    setores = setores_de_gabinete(c.get(SERVIDORES_URL, timeout=TIMEOUT).text)
    ligados = c.ligar(sorted(set(setores.values())), lista)
    itens = []
    for setor, nome in sorted(setores.items()):
        id_dep = ligados.get(nome)
        if not id_dep:
            continue
        vistos, pagina = set(), 1
        while True:
            linhas = [x for x in servidores_da_pagina(c.get(SERVIDORES_URL, params={"setor_id": setor, "page": pagina}, timeout=TIMEOUT).text)
                      if x["matricula"] not in vistos]
            if not linhas:
                break
            vistos |= {x["matricula"] for x in linhas}
            itens += [{"idDeputado": id_dep, "matricula": x["matricula"], "nome": x["nome"], "simbolo": x["vinculo"] or None}
                      for x in linhas if (x["vinculo"] or "").lower() != "deputado"]
            pagina += 1
    if not itens:
        raise RuntimeError("nenhum servidor ligado a gabinete de deputado; mantém o arquivo anterior")
    itens.sort(key=comum.ordem_gabinete)
    c.substituir("servidor", None, [comum.servidor(i) for i in itens])
    c.gravar([comum.coleta_arquivo("gabinete", None, c.hoje)])
    print(f"SC: gabinetes {len(itens)} servidores de {len({i['idDeputado'] for i in itens})} deputados")


# ---------------------------------------------------------------- contratos e atas do órgão, regras da cota

def contratos_da_pagina(html: str) -> dict:
    itens = {}
    for card in html.split('<article class="card card-alesc')[1:]:
        m = re.search(r'href="/contratos/(\d+)"[^>]*>\s*N\S*\s*([^<]+)</a>', card)
        if not m:
            continue
        especie = re.search(r'text-uppercase small fw-semibold">([^<]*)', card)
        especie = limpar(especie.group(1)) if especie else ""
        nome = re.search(r'<div class="fw-bold">(.*?)</div>\s*<div class="text-muted small">\s*(?:CNPJ|CPF)?:?\s*([^<]*)</div>', card, re.S)
        objeto = re.search(r'Objeto</span>\s*</div>\s*<p[^>]*>(.*?)</p>', card, re.S)
        valor = re.search(r'Valor Original</div>\s*<div[^>]*>(.*?)</div>', card, re.S)
        modalidade = re.search(r'Modalidade</div>\s*<div>(.*?)</div>', card, re.S)
        vigencia = re.search(r'Vig\S+ncia\s*</div>\s*<div>\s*(\d\d/\d\d/\d{4})\s*-\s*(\d\d/\d\d/\d{4})?', card)
        situacao = re.search(r'<span class="badge[^"]*">([^<]*)</span>', card)
        download = re.search(r'href="(/contratos/download/\d+)"', card)
        iid, item = comum.item_orgao(
            "ata_registro" if re.search(r"registro\s+de\s+pre", especie, re.I) else "contrato", m.group(1),
            fornecedor_nome=limpar(nome.group(1)) if nome else None, documento=nome.group(2) if nome else None,
            valor=normalizar.valor_br(limpar(valor.group(1))) if valor else None, objeto=limpar(objeto.group(1)) if objeto else None,
            inicio=normalizar.data_br_iso(vigencia.group(1)) if vigencia else None, fim=normalizar.data_br_iso(vigencia.group(2)) if vigencia and vigencia.group(2) else None,
            numero=limpar(m.group(2)), fonte=f"{CONTRATOS_URL}/{m.group(1)}", especie=especie or None,
            modalidade=(limpar(modalidade.group(1)).strip("- ") or None) if modalidade else None,
            situacao=limpar(situacao.group(1)) if situacao else None,
            arquivos=[{"nome": "Contrato (PDF)", "url": TRANSPARENCIA + download.group(1)}] if download else [])
        itens[iid] = item
    return itens


def orgao(c) -> None:
    hoje = c.hoje
    for ano in range(PRIMEIRO_ANO, hoje.year + 1):
        if comum.encerrado(c, "orgao", ano):
            continue
        itens, pagina = {}, 1
        while True:
            novos = contratos_da_pagina(c.get(CONTRATOS_URL, params={"ano_vigencia": ano, "page": pagina}, timeout=TIMEOUT).text)
            if not novos or novos.keys() <= itens.keys():
                break
            itens |= novos
            pagina += 1
        if not itens and next(iter(c.armazem.ler(c.CHAVE, "contrato", ano)), None):
            c.avisar(f"SC: contratos {ano}: lista vazia; mantém o arquivo anterior")
            continue
        c.substituir("contrato", ano, [comum.contrato(i, ano) for i in itens.values()])
        c.gravar([comum.coleta_arquivo("orgao", ano, hoje)])
        print(f"SC: {ano} contratos e atas do órgão {len(itens)}")


def regras_da_cota(html: str) -> dict | None:
    """Atos da seção "Gabinetes Parlamentares"; url e ano = o mais novo que trata das cotas de custeio do gabinete."""
    partes = html.split('id="gabinetes-parlamentares"')
    if len(partes) < 2:
        return None
    secao = partes[1].split('class="card-title h5" id="')[0]
    docs = []
    for url, titulo, ementa in re.findall(r'<a href="(/ato-normativo/legislativo/\d+)">([^<]*)</a>.*?fst-italic mb-2">([^<]*)', secao, re.S):
        anos = re.findall(r"(?:19|20)\d\d", titulo)
        docs.append({"titulo": limpar(titulo), "ementa": compactar(ementa), "url": LEIS + url, "ano": int(anos[-1]) if anos else None})
    return comum.regra_da_cota(docs)


def regras(c) -> None:
    regra = regras_da_cota(c.get(REGRAS_URL, timeout=TIMEOUT).text)
    if not regra:
        raise RuntimeError("seção de gabinetes parlamentares sem ato sobre as cotas; mantém o arquivo anterior")
    c.substituir("norma", None, [comum.norma(d, n) for n, d in enumerate(regra["documentos"])])


def etapas(c) -> list:
    return [("gabinetes e diárias", lambda: gabinetes_e_diarias(c)), ("remuneração", lambda: remuneracao(c)), ("gabinete", lambda: gabinete(c)),
            ("contratos do órgão", lambda: orgao(c)), ("regras da cota", lambda: regras(c))]


# ---------------------------------------------------------------- contratos da fonte

def _coletor():
    from coleta.estaduais.sc import Coletor

    return Coletor()


def _contrato_contracheque(ctx):
    c = _coletor()
    hoje = date.today()
    ano, mes = mes_anterior(hoje.year, hoje.month)
    lista = parse_deputados(c.get(DEPUTADOS_URL, params={"ano": ano, "mes": mes}, timeout=TIMEOUT).text)
    html = c.get(f"{DEPUTADOS_URL}/contracheque/{lista[0]['idContracheque']}", params={"ano": ano, "mes": mes}, headers=CABECALHO_AJAX, timeout=TIMEOUT).text
    i = html.index("<table")
    return {"html": html[i: html.index("</table>", i) + 8]}


def _conferir_contracheque(registro):
    cc = parse_contracheque(registro["html"])
    falhas = [f"contracheque sem {k}" for k in ("bruto", "liquido") if cc[k] is None]
    if not cc["componentes"]:
        falhas.append("contracheque sem componentes")
    return falhas, []


def _contrato_csv(caminho, vinculo=None):
    def buscar(ctx):
        texto = _coletor().get(f"{TRANSPARENCIA}/{caminho}/csv/{date.today().year}", timeout=TIMEOUT).content.decode("utf-8-sig")
        linhas = texto.splitlines()
        if vinculo:
            return {"csv": "\n".join(linhas[:1] + [linha for linha in linhas[1:] if f";{vinculo};" in linha][:2])}
        return {"csv": "\n".join(linhas[:4])}
    return buscar


def _conferir_gabinetes(registro):
    linhas = ler_csv(registro["csv"])
    esperadas = {"Verba", "Descrição", "Conta", "Favorecido", "Trecho", "Data de Referência", "Valor"}
    falhas = [f"CSV sem a coluna {c}" for c in sorted(esperadas - set(linhas[0] if linhas else []))]
    return falhas + ([] if linhas else ["CSV de gabinetes sem linhas"]), []


def _conferir_diarias(registro):
    linhas = ler_csv(registro["csv"])
    esperadas = {"Nome", "Conta", "Vínculo", "Data", "Quantidade", "Valor", "Relatório"}
    falhas = [f"CSV sem a coluna {c}" for c in sorted(esperadas - set(linhas[0] if linhas else []))]
    return falhas + ([] if linhas else ["CSV de diárias sem linhas"]), []


CONTRATOS_GASTOS = [
    {"nome": "estadual_sc_contracheque", "fonte": DEPUTADOS_URL, "buscar": _contrato_contracheque, "html": _conferir_contracheque},
    {"nome": "estadual_sc_gabinetes", "fonte": f"{GABINETES_PAGINA}/dados-abertos", "buscar": _contrato_csv("gabinetes-parlamentares"), "html": _conferir_gabinetes},
    {"nome": "estadual_sc_diarias", "fonte": f"{DIARIAS_PAGINA}/dados-abertos", "buscar": _contrato_csv("diarias", "Deputado"), "html": _conferir_diarias},
]
