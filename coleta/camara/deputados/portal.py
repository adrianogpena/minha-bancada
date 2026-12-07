"""Leitura das páginas HTML do portal da Câmara (www.camara.leg.br/deputados/<id>...): recursos, pessoal e verba de gabinete e frequência.

Funções puras sobre o texto da página; a rede é do coletor. Cada `ler_*` devolve None quando o layout mudou (o coletor avisa e mantém o
que já tinha). As `conferir_*` são as verificações de contrato das amostras `camara_portal_*`.
"""

import html
import re
from datetime import date

from nucleo import normalizar

MESES_PORTAL = ("JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ")

_ROTULOS_PRESENCA = (
    ("Total de sessões deliberativas com Ordem do Dia iniciada", "sessoesOD"),
    ("Total de ausências não justificadas em sessões deliberativas com Ordem do Dia", "ausenciasOD"),
    ("Total de dias com sessões deliberativas realizadas", "dias"),
    ("Total de dias com presença nas sessões deliberativas", "presentes"),
    ("Total de dias com ausências justificadas", "justificadas"),
    ("Total de dias com ausências não justificadas", "naoJustificadas"),
)


def _texto_html(trecho: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", trecho)).split())


def _linhas_tabela(pagina: str, id_tabela: str) -> list[list[str]]:
    m = re.search(rf'<table[^>]*id="{id_tabela}".*?<tbody>(.*?)</tbody>', pagina, re.S)
    if not m:
        return []
    return [[_texto_html(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)] for tr in re.findall(r"<tr>(.*?)</tr>", m.group(1), re.S)]


def ler_recursos_camara(pagina: str, hoje: date | None = None) -> dict | None:
    """Bloco 'Recursos' (benefícios e pessoal de gabinete) e verba de gabinete da página do deputado no portal da Câmara.
    None se a página não tem o bloco (layout mudou ou deputado sem ficha)."""
    secao = re.search(r'id="recursos-section">(.*?)</section>', pagina, re.S)
    if not secao:
        return None
    beneficios = []
    for bloco in re.split(r'<div class="beneficio\b', secao.group(1))[1:]:
        titulo = re.search(r'class="beneficio__titulo">(.*?)<a\b', bloco, re.S) or re.search(r'class="beneficio__titulo">(.*?)</h3>', bloco, re.S)
        info = re.search(r'<(a|span)\b[^>]*class="[^"]*beneficio__info\b[^"]*"[^>]*>(.*?)</\1>', bloco, re.S)
        if titulo and info and _texto_html(titulo.group(1)).lower() != "salário mensal bruto":
            beneficios.append([_texto_html(titulo.group(1)), _texto_html(info.group(2))])
    if not beneficios:
        return None
    atual = re.search(r"recursos atualizadas em (\d\d)/(\d\d)/(\d{4}) (\d\d:\d\d)", pagina)
    ano = re.search(r"verba-gabinete\?ano=(\d{4})", pagina)
    resultado: dict = {"ano": int(ano.group(1)) if ano else (hoje or date.today()).year, "beneficios": beneficios}
    if atual:
        resultado["atualizadoEm"] = f"{atual.group(3)}-{atual.group(2)}-{atual.group(1)}T{atual.group(4)}"
    pizza = {c[0].lower(): normalizar.valor_br(c[1]) for c in _linhas_tabela(pagina, "percentualgastoverbagabinete") if len(c) >= 2}
    meses = [[MESES_PORTAL.index(c[0].upper()) + 1, normalizar.valor_br(c[1])] for c in _linhas_tabela(pagina, "gastomensalverbagabinete")
             if len(c) >= 2 and c[0].upper() in MESES_PORTAL and normalizar.valor_br(c[1]) is not None]
    if pizza.get("gasto") is not None:
        limite = re.search(r"limite mensal de R\$ ([\d.,]+) para pagar", pagina)
        resultado["verba"] = {"gasto": pizza["gasto"], "naoUtilizado": pizza.get("não utilizado") or 0, "porMes": meses,
                              **({"limiteMensal": normalizar.valor_br(limite.group(1))} if limite else {})}
    return resultado


def ler_pessoal_gabinete(pagina: str, hoje: date | None = None) -> dict | None:
    """Contagem por grupo funcional dos secretários em exercício, da página 'Pessoal de gabinete'. Nomes e salários ficam de fora.
    None se a página não tem a seção 'Em exercício' (layout mudou)."""
    m = re.search(r'titulo-secao__texto">Em exercício<(.*?)(?:titulo-secao__texto">Histórico|</main>|$)', pagina, re.S)
    if not m:
        return None
    ano = re.search(r"Pessoal de gabinete - (\d{4})", pagina)
    contagem: dict[str, int] = {}
    for tr in re.findall(r"<tr class=\"d-md-flex\">(.*?)</tr>", m.group(1), re.S):
        celulas = [_texto_html(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(celulas) >= 2 and celulas[1]:
            contagem[celulas[1].capitalize()] = contagem.get(celulas[1].capitalize(), 0) + 1
    return {"ano": int(ano.group(1)) if ano else (hoje or date.today()).year, "total": sum(contagem.values()),
            "porGrupo": sorted(contagem.items(), key=lambda x: (-x[1], x[0]))}


def ler_verba_ano(pagina: str) -> list[list] | None:
    """Verba de gabinete mês a mês de um ano ([mês, disponível, gasto]) da página 'verba-gabinete?ano='. None sem tabela."""
    m = re.search(r"<table.*?<tbody>(.*?)</tbody>", pagina, re.S)
    if not m:
        return None
    meses = []
    for tr in re.findall(r"<tr>(.*?)</tr>", m.group(1), re.S):
        c = [_texto_html(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(c) >= 3 and c[0].isdigit() and normalizar.valor_br(c[2]) is not None:
            meses.append([int(c[0]), normalizar.valor_br(c[1]), normalizar.valor_br(c[2])])
    return meses or None


def ler_presenca_plenario(pagina: str) -> dict | None:
    """Totais do ano na página 'presenca-plenario/<ano>': sessões com Ordem do Dia, ausências e dias de presença,
    ausência justificada e não justificada. None se a página não traz os totais."""
    resultado: dict = {}
    for tr in re.findall(r"<tr>(.*?)</tr>", pagina, re.S):
        c = [_texto_html(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(c) >= 2 and c[1].isdigit():
            for rotulo, chave in _ROTULOS_PRESENCA:
                if c[0].startswith(rotulo):
                    resultado[chave] = int(c[1])
    return resultado if len(resultado) == len(_ROTULOS_PRESENCA) else None


def ler_presenca_comissoes(pagina: str) -> dict | None:
    """Totais do ano na página 'presenca-comissoes/<ano>', que traz uma linha por dia com um <div> por reunião: o vínculo do
    deputado com a comissão e a frequência. `titular` são as reuniões como membro titular (presentes + justificadas +
    naoJustificadas + escusas); `outras`, as presenças como suplente ou não membro. {} sem reuniões; None se o layout mudou."""
    tabela = re.search(r"<table[^>]*>(.*?)</table>", pagina, re.S)
    if not tabela or "Tipo de Reuni" not in tabela.group(1):
        return None
    chaves = {"Presença": "presentes", "Ausência justificada": "justificadas", "Ausência não justificada": "naoJustificadas", "Escusa": "escusas"}
    total = dict.fromkeys(("titular", *chaves.values(), "outras"), 0)
    linhas = reunioes = 0
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tabela.group(1), re.S):
        c = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if not c:
            continue
        linhas += 1
        if len(c) != 4:
            return None
        vinculos, frequencias = ([_texto_html(x) for x in re.findall(r"<div[^>]*>(.*?)</div>", c[i], re.S)] for i in (1, 3))
        if not vinculos or len(vinculos) != len(frequencias):
            return None
        for vinculo, frequencia in zip(vinculos, frequencias, strict=True):
            if vinculo.startswith("Titular - ") and frequencia in chaves:
                total["titular"] += 1
                total[chaves[frequencia]] += 1
                reunioes += 1
            elif frequencia == "Presença":
                total["outras"] += 1
                reunioes += 1
    if linhas and not reunioes:
        return None
    return total if linhas else {}


# ---------------------------------------------------------------- contrato das amostras (html=)

def conferir_recursos(registro: dict):
    r = ler_recursos_camara(registro["html"])
    if not r:
        return ["página do deputado sem o bloco 'Recursos'"], []
    return [], [f"página sem {n}" for n, ok in (("verba de gabinete", r.get("verba")), ("data de atualização", r.get("atualizadoEm"))) if not ok]


def conferir_pessoal(registro: dict):
    r = ler_pessoal_gabinete(registro["html"])
    return ([], []) if r and r["total"] else (["página de pessoal de gabinete sem a seção 'Em exercício' ou sem secretários"], [])


def conferir_verba(registro: dict):
    return ([], []) if ler_verba_ano(registro["html"]) else (["página de verba de gabinete sem a tabela mensal"], [])


def conferir_presenca(registro: dict):
    return ([], []) if ler_presenca_plenario(registro["html"]) else (["página de presença em plenário sem os totais"], [])


def conferir_comissoes(registro: dict):
    r = ler_presenca_comissoes(registro["html"])
    return ([], []) if r and r["titular"] else (["página de presença em comissões sem a tabela de frequência"], [])
