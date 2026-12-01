"""
Coleta dos ministros dos tribunais superiores (STF, STJ, TST, TSE, STM e TCU), primeira etapa: quem compõe cada Corte hoje.
STJ e STM: a composição vem do site oficial (lista de ministros do STJ; composição da Corte do STM), e a tabela "Composição atual"
da Wikipédia só completa posse, quem nomeou, vaga etc. (casamento por nome em `nucleo_identidades.casar_ministros_oficiais`; o id
`mtr_` não muda). Os outros quatro sites bloqueiam coleta automática (403 / "Request Rejected"): a lista vem da tabela da
Wikipédia em português (API do MediaWiki, HTML renderizado) e a página oficial vai como fonte para conferência.
No STM, `nomeacao` é a data de nomeação do site oficial (não é a posse).
Grava dados/tribunais/tribunais.json (vai para o git; `vistoDesde`/`vistoAte` são os dias da coleta em que o ministro
apareceu e sumiu da tabela):

  {coletadoEm, tribunais: {sigla: {nome, fonte, wikipedia, atualizadoEm,
      atuais: [{nome, wiki, categoria, posse, nomeadoPor, vaga, estado, nascimento, limite, observacao, vistoDesde}],
      anteriores: [{... , vistoAte}]}}}

`posse` em ISO quando a tabela traz a data completa; `nomeadoPor` é o presidente que nomeou (STF, STJ, TST, TCU, STM).

Uso:
    python scripts/coletar_tribunais.py
"""

import datetime as dt
import html as htmllib
import re
from pathlib import Path
from urllib.parse import unquote

import coleta_comum as comum
import nucleo_identidades

RAIZ = Path(__file__).resolve().parent.parent
ARQUIVO = RAIZ / "dados" / "tribunais" / "tribunais.json"
WIKI = "https://pt.wikipedia.org/w/api.php?action=parse&prop=text&format=json&formatversion=2&redirects=1&page="
WIKI_PAGINA = "https://pt.wikipedia.org/wiki/"
MESES = {m: i for i, m in enumerate("janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split(), 1)}

# sigla: (nome, página da Wikipédia, página oficial da composição, mínimo de ministros esperado)
TRIBUNAIS = {
    "STF": ("Supremo Tribunal Federal", "Supremo_Tribunal_Federal", "https://portal.stf.jus.br/ostf/ministros/", 9),
    "STJ": ("Superior Tribunal de Justiça", "Superior_Tribunal_de_Justiça", "https://www.stj.jus.br/web/verMinistrosSTJ?parametro=1", 25),
    "TST": ("Tribunal Superior do Trabalho", "Tribunal_Superior_do_Trabalho", "https://www.tst.jus.br/ministros", 20),
    "TSE": ("Tribunal Superior Eleitoral", "Tribunal_Superior_Eleitoral", "https://www.tse.jus.br/institucional/composicao-do-tse", 5),
    "STM": ("Superior Tribunal Militar", "Superior_Tribunal_Militar", "https://www.stm.jus.br/institucional/conheca-o-superior-tribunal-militar/composicao-da-corte", 12),
    "TCU": ("Tribunal de Contas da União", "Tribunal_de_Contas_da_União", "https://portal.tcu.gov.br/ministros-e-ministros-substitutos", 7),
}

# o que cada coluna da tabela da Wikipédia vira; o primeiro cabeçalho que casar vale
COLUNAS = [
    ("nome", r"^(nome|ministro)"),
    ("posse", r"posse|inicio"),
    ("nomeadoPor", r"nomeacao|indicacao"),
    ("vaga", r"^vaga|origem da vaga|^origem$"),
    ("estado", r"estado|origem$"),
    ("nascimento", r"nascimento"),
    ("limite", r"limite|aposent"),
    ("observacao", r"observ|funcoes|^cargo"),
]
LINKS_OFICIAIS = {"nomeadoPor"}


def texto(celula: str) -> str:
    """Texto visível da célula: sem chave de ordenação oculta, notas de rodapé nem espaços especiais."""
    c = re.sub(r'<span[^>]*display:\s*none[^>]*>.*?</span>', "", celula, flags=re.S)
    c = re.sub(r"<sup[^>]*>.*?</sup>|<style.*?</style>", "", c, flags=re.S)
    c = re.sub(r"<br\s*/?>", " ", c)
    c = re.sub(r"<[^>]+>", "", c)
    return re.sub(r"\s+", " ", htmllib.unescape(c).replace("\xa0", " ")).strip()


def data_extenso(t: str | None) -> str | None:
    """'3 de agosto de 2023' ou '22/12/2014' em ISO; ausente ou incompleta (só o ano) vale None."""
    if not t:
        return None
    if m := re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", t):
        return comum.data_br_iso(m.group(0))
    if m := re.search(r"(\d{1,2})\s*[ºo°]?\s+de\s+([a-zç]+)\s+(?:de\s+)?(\d{4})", comum.sem_acento(t).lower()):
        mes = MESES.get(m.group(2))
        if mes:
            return f"{m.group(3)}-{mes:02d}-{int(m.group(1)):02d}"
    return None


def colunas(cabecalho: list[str]) -> dict[str, int]:
    """{campo: índice} pelos cabeçalhos; coluna sem cabeçalho reconhecido fica de fora."""
    saida: dict[str, int] = {}
    usados: set[int] = set()
    for campo, padrao in COLUNAS:
        for i, h in enumerate(cabecalho):
            if i not in usados and re.search(padrao, comum.sem_acento(h).lower()):
                saida[campo] = i
                usados.add(i)
                break
    return saida


def celulas(linha: str) -> list[tuple[str, str]]:
    """[(tag, html)] das células da linha, com colspan/rowspan ignorados (a tabela é lida por posição)."""
    return [(m.group(1), m.group(2)) for m in re.finditer(r"<(t[hd])\b[^>]*>(.*?)</t[hd]>", linha, re.S)]


def ler_tabelas(pagina: str) -> list[dict]:
    """Ministros da primeira tabela da página com colunas de nome e de posse.

    Linha de uma célula só (`colspan`) é título de grupo (ex.: "Ministros substitutos") e vira `categoria` das seguintes.
    Cabeçalho é a primeira linha só de <th>; linhas que começam com <th> de número (antiguidade) deslocam o nome uma coluna,
    por isso o índice se mede pelo cabeçalho de cada linha: a linha de dados tem o mesmo número de células que o cabeçalho."""
    for tabela in re.findall(r"<table\b[^>]*wikitable.*?</table>", pagina, re.S):
        linhas = re.findall(r"<tr\b.*?</tr>", tabela, re.S)
        cab = next((c for c in map(celulas, linhas) if len(c) > 2 and all(t == "th" for t, _ in c)), None)
        if not cab:
            continue
        cabecalho = [texto(h) for _, h in cab]
        col = colunas(cabecalho)
        if "nome" not in col or "posse" not in col:
            continue
        saida, categoria = [], None
        for linha in linhas:
            cel = celulas(linha)
            if len(cel) == 1:
                categoria = texto(cel[0][1]) or categoria
                continue
            if len(cel) != len(cabecalho) or all(t == "th" for t, _ in cel) and cel[0][1] == cab[0][1]:
                continue
            ministro = linha_ministro(cel, col, categoria)
            if ministro:
                saida.append(ministro)
        if saida:
            return saida
    return []


def linha_ministro(cel: list[tuple[str, str]], col: dict[str, int], categoria: str | None) -> dict | None:
    bruto = {campo: cel[i][1] for campo, i in col.items()}
    nome = texto(bruto["nome"])
    nome = re.sub(r"\s*\((presidente|vice-presidente|corregedor[^)]*|[^)]*)\)\s*$", "", nome, flags=re.I) if nome.endswith(")") else nome
    nome = re.sub(r"\s*\(\d{4}\s*[–-]\s*\)\s*$", "", nome).strip()   # "(1972–)" da lista do STF
    if not nome or len(nome) < 5:
        return None
    link = re.search(r'<a\b[^>]*href="/wiki/([^"#?]+)"', bruto["nome"])
    posse = texto(bruto["posse"])
    saida = {"nome": nome, "wiki": unquote(htmllib.unescape(link.group(1))) if link else None, "posse": data_extenso(posse), "posseTexto": posse}
    if categoria:
        saida["categoria"] = categoria
    for campo in ("nomeadoPor", "vaga", "estado", "nascimento", "limite", "observacao"):
        if campo in bruto and (v := texto(bruto[campo])):
            saida[campo] = v
    if "nascimento" in saida:
        saida["nascimento"] = data_extenso(saida["nascimento"]) or saida["nascimento"]
    return saida


def _html_oficial(resposta) -> str:
    """HTML da resposta: o STJ publica em ISO-8859-1 e o STM em UTF-8."""
    try:
        return resposta.content.decode("utf-8")
    except UnicodeDecodeError:
        return resposta.content.decode("iso-8859-1")


def ler_stj(pagina: str) -> list[dict]:
    """Ministros ativos da lista alfabética do STJ: [{nome, matricula}]; o nome perde as marcações `<b>` e o cargo depois de " - "."""
    saida = []
    for m in re.finditer(r'<span class="clsMinistrosNome"><a href="verCurriculoMinistro\?parametro=1&(?:amp;)?cod_matriculamin=(\d+)"[^>]*>(.*?)</a>',
                         pagina, re.S):
        nome = re.split(r"\s+[-–]\s+", texto(m.group(2)))[0].strip()
        if nome:
            saida.append({"nome": nome, "matricula": m.group(1)})
    return saida


def data_curta(t: str | None) -> str | None:
    """'07.03.07' (dd.mm.aa) em ISO; o ano de dois dígitos até o atual vale 20aa, depois 19aa."""
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})", t or "")
    if not m:
        return None
    ano = int(m.group(3))
    if ano < 100:
        ano += 2000 if ano <= dt.date.today().year % 100 else 1900
    return f"{ano}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"


def ler_stm(pagina: str) -> list[dict]:
    """Ministros da composição da Corte do STM: [{nome, nomeacao}]; o nome limpo vem do `alt` da foto (o texto traz posto e título)."""
    saida = []
    for m in re.finditer(r'<a\b[^>]*class="[^"]*box-composicao[^"]*"[^>]*>(.*?)</a>', pagina, re.S):
        bloco = m.group(1)
        alt = re.search(r'<img\b[^>]*\balt="([^"]*)"', bloco)
        nome_p = re.search(r'<p class="nome-autoridade">(.*?)</p>', bloco, re.S)
        nome = texto(alt.group(1)) if alt and texto(alt.group(1)) else re.sub(
            r"^(ministr[oa]\s+|dr[a]?\.\s+|general de ex[eé]rcito\s+|almirante de esquadra\s+|tenente[- ]brigadeiro do ar\s+|ten brig ar\s+)+", "",
            texto(nome_p.group(1)) if nome_p else "", flags=re.I)
        if len(nome) < 5:
            continue
        data = re.search(r'<p class="data">(.*?)</p>', bloco, re.S)
        saida.append({"nome": nome, "nomeacao": data_curta(texto(data.group(1)) if data else None)})
    return saida


OFICIAIS = {"STJ": ("https://www.stj.jus.br/web/verMinistrosSTJ?parametro=1", ler_stj),
            "STM": ("https://www.stm.jus.br/institucional/conheca-o-superior-tribunal-militar/composicao-da-corte", ler_stm)}
CAMPOS_WIKI = ("wiki", "posse", "posseTexto", "nomeadoPor", "vaga", "estado", "nascimento", "limite", "observacao", "categoria")


def unir_oficial(sigla: str, oficiais: list[dict], wikipedia: list[dict], anterior: dict | None) -> list[dict]:
    """Composição do site oficial; da Wikipédia (ou, se ela falhar ou não trouxer o ministro, da coleta anterior com o mesmo id) vêm só
    os campos que o site não tem. O nome é o mais completo dos dois; o id continua o de antes (`nomeWiki` guarda o nome que o gerou)."""
    ligados = nucleo_identidades.casar_ministros_oficiais(sigla, oficiais, wikipedia)
    velhos = (anterior or {}).get("atuais", [])
    ligados_antes = nucleo_identidades.casar_ministros_oficiais(sigla, oficiais, velhos)
    antes = {nucleo_identidades.id_ministro_tribunal(sigla, x): x for x in velhos}
    antes_mat = {x["matricula"]: x for x in (anterior or {}).get("atuais", []) if x.get("matricula")}
    saida = []
    for i, o in enumerate(oficiais):
        m = dict(o)
        if i in ligados:
            w = wikipedia[ligados[i]]
            m.update({k: w[k] for k in CAMPOS_WIKI if w.get(k)})
            if not w.get("wiki"):
                m["nomeWiki"] = w["nome"]
            if len(comum.sem_acento(w["nome"]).split()) > len(comum.sem_acento(o["nome"]).split()):
                m["nome"] = w["nome"]
        else:
            a = antes_mat.get(o.get("matricula")) or antes.get(nucleo_identidades.id_ministro_tribunal(sigla, m)) \
                or (velhos[ligados_antes[i]] if i in ligados_antes else None)
            if a:
                m.update({k: a[k] for k in CAMPOS_WIKI + ("nomeWiki",) if a.get(k)})
        saida.append(m)
    return saida


def atualizar(anterior: dict | None, lidos: list[dict], hoje: str, sigla: str = "") -> dict:
    """Mantém `vistoDesde` de quem continua, abre quem entrou e fecha (`vistoAte`) quem saiu. Quem continua se reconhece pelo id
    ou pelo nome: ao trocar de fonte o nome muda, o id não."""
    velhos = (anterior or {}).get("atuais", [])
    ids_velhos = [nucleo_identidades.id_ministro_tribunal(sigla, x) for x in velhos]
    nomes_velhos = [comum.sem_acento(x["nome"]) for x in velhos]
    usados: set[int] = set()
    atuais = []
    for x in lidos:
        mid, nome = nucleo_identidades.id_ministro_tribunal(sigla, x), comum.sem_acento(x["nome"])
        k = next((k for k in range(len(velhos)) if k not in usados and (ids_velhos[k] == mid or nomes_velhos[k] == nome)), None)
        if k is not None:
            usados.add(k)
        atuais.append({**x, "vistoDesde": (velhos[k].get("vistoDesde") if k is not None else None) or hoje})
    saidas = [{**x, "vistoAte": hoje} for k, x in enumerate(velhos) if k not in usados]
    return {"atuais": atuais, "anteriores": (anterior or {}).get("anteriores", []) + saidas}


def coletar_tribunal(sigla: str, anterior: dict | None, hoje: str) -> dict:
    nome, pagina, oficial, minimo = TRIBUNAIS[sigla]
    s = comum.sessao()
    try:
        r = comum.get(s, WIKI + pagina, timeout=60).json()
        lidos = ler_tabelas(r["parse"]["text"])
    except Exception as e:
        if sigla not in OFICIAIS:
            raise
        comum.avisar(f"{sigla}: Wikipédia falhou ({e}); mantendo os campos da coleta anterior")
        lidos = []
    if sigla in OFICIAIS:
        url, ler_oficial = OFICIAIS[sigla]
        oficiais = ler_oficial(_html_oficial(comum.get(s, url, timeout=60)))
        if len(oficiais) < minimo:
            raise RuntimeError(f"{sigla}: só {len(oficiais)} ministros reconhecidos no site oficial; mantendo a lista anterior")
        lidos = unir_oficial(sigla, oficiais, lidos, anterior)
    elif len(lidos) < minimo:
        raise RuntimeError(f"{sigla}: só {len(lidos)} ministros reconhecidos na tabela; mantendo a lista anterior")
    novo = atualizar(anterior, lidos, hoje, sigla)
    print(f"{sigla}: {len(novo['atuais'])} ministros")
    extra = {"composicaoOficial": True} if sigla in OFICIAIS else {}
    return {"nome": nome, "fonte": OFICIAIS[sigla][0] if sigla in OFICIAIS else oficial, "wikipedia": WIKI_PAGINA + pagina, **extra, **novo}


def main() -> None:
    hoje = dt.date.today().isoformat()
    antigo = comum.ler(ARQUIVO) or {}
    tribunais = dict(antigo.get("tribunais", {}))

    def etapa(sigla):
        def f():
            tribunais[sigla] = coletar_tribunal(sigla, tribunais.get(sigla), hoje)
        return f

    comum.rodar_etapas("tribunais", [(s, etapa(s)) for s in TRIBUNAIS])
    comum.salvar(ARQUIVO, {"coletadoEm": hoje, "tribunais": tribunais})


if __name__ == "__main__":
    main()
