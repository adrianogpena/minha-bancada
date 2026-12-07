"""Ministros dos tribunais superiores (STF, STJ, TST, TSE, STM e TCU): quem compõe cada Corte hoje.

STJ e STM: a composição vem do site oficial (lista de ministros do STJ; composição da Corte do STM), e a tabela "Composição atual" da
Wikipédia só completa posse, quem nomeou, vaga etc. (casamento por nome em `nucleo.identidades.casar_ministros_oficiais`; o id `mtr_` não
muda). Os outros quatro sites bloqueiam coleta automática (403 / "Request Rejected"): a lista vem da tabela da Wikipédia em português (API do
MediaWiki, HTML renderizado) e a página oficial vai como fonte para conferência. No STM, `nomeacao` é a data de nomeação do site oficial.

Cada ministro é um `MinistroTribunal` (pasta `tribunais`), um fonte por tribunal (`tribunais.<sigla>_composicao`):
  id_fonte  `mtr_...` (`nucleo.identidades.id_ministro_tribunal`: página da Wikipédia, `tribunal|nome`, ou matrícula do STJ); quem saiu da
            composição ganha o sufixo `|<ordem>` (a mesma pessoa pode sair mais de uma vez).
  nome, orgao (sigla), cargo (= `categoria` da tabela, ex.: "Ministros substitutos"), inicio (= `posse` em ISO).
  detalhes  wiki, posseTexto, nomeadoPor, vaga, estado, nascimento, limite, observacao, matricula, nomeacao, nomeWiki, vistoDesde, vistoAte,
            coletadoEm; `ordem` (posição na lista de atuais ou de anteriores) e `nulos` (chaves que o formato antigo gravava como null).
Quem tem `vistoAte` saiu da tabela; `vistoDesde` e `vistoAte` são os dias da coleta em que o ministro apareceu e sumiu.

Incremental: cada coleta lê a composição inteira (poucas dezenas de registros) e compara com a gravada; não há ano encerrado nem completa.
"""

import datetime as dt
import html as htmllib
import re
from urllib.parse import quote, unquote

from coleta.base import Coletor as Base
from nucleo.esquemas import MinistroTribunal
from nucleo.normalizar import data_br_iso, sem_acento

WIKI = "https://pt.wikipedia.org/w/api.php?action=parse&prop=text&format=json&formatversion=2&redirects=1&page="
WIKI_PAGINA = "https://pt.wikipedia.org/wiki/"
MESES = {m: i for i, m in enumerate("janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split(), 1)}

# sigla: (nome, página da Wikipédia, página oficial da composição, mínimo de ministros esperado)
TRIBUNAIS = {
    "STF": ("Supremo Tribunal Federal", "Supremo_Tribunal_Federal", "https://portal.stf.jus.br/ostf/ministros/", 9),
    "STJ": ("Superior Tribunal de Justiça", "Superior_Tribunal_de_Justiça", "https://www.stj.jus.br/web/verMinistrosSTJ?parametro=1", 25),
    "TST": ("Tribunal Superior do Trabalho", "Tribunal_Superior_do_Trabalho", "https://www.tst.jus.br/ministros", 20),
    "TSE": ("Tribunal Superior Eleitoral", "Tribunal_Superior_Eleitoral", "https://www.tse.jus.br/institucional/composicao-do-tse", 5),
    "STM": ("Superior Tribunal Militar", "Superior_Tribunal_Militar",
            "https://www.stm.jus.br/institucional/conheca-o-superior-tribunal-militar/composicao-da-corte", 12),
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
CAMPOS_WIKI = ("wiki", "posse", "posseTexto", "nomeadoPor", "vaga", "estado", "nascimento", "limite", "observacao", "categoria")
SEM_CAMPO = ("nome", "posse", "categoria", "wiki")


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
        return data_br_iso(m.group(0))
    if m := re.search(r"(\d{1,2})\s*[ºo°]?\s+de\s+([a-zç]+)\s+(?:de\s+)?(\d{4})", sem_acento(t).lower()):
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
            if i not in usados and re.search(padrao, sem_acento(h).lower()):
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
    Cabeçalho é a primeira linha só de <th>; a linha de dados tem o mesmo número de células que o cabeçalho."""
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


def html_oficial(conteudo: bytes) -> str:
    """HTML da resposta: o STJ publica em ISO-8859-1 e o STM em UTF-8."""
    try:
        return conteudo.decode("utf-8")
    except UnicodeDecodeError:
        return conteudo.decode("iso-8859-1")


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


def id_ministro(sigla: str, m: dict) -> str:
    from nucleo import identidades   # aqui dentro: módulo grande, carregado só quando há ministro a identificar
    return identidades.id_ministro_tribunal(sigla, m)


def unir_oficial(sigla: str, oficiais: list[dict], wikipedia: list[dict], anterior: dict | None) -> list[dict]:
    """Composição do site oficial; da Wikipédia (ou, se ela falhar ou não trouxer o ministro, da coleta anterior com o mesmo id) vêm só
    os campos que o site não tem. O nome é o mais completo dos dois; o id continua o de antes (`nomeWiki` guarda o nome que o gerou)."""
    from nucleo import identidades
    ligados = identidades.casar_ministros_oficiais(sigla, oficiais, wikipedia)
    velhos = (anterior or {}).get("atuais", [])
    ligados_antes = identidades.casar_ministros_oficiais(sigla, oficiais, velhos)
    antes = {id_ministro(sigla, x): x for x in velhos}
    antes_mat = {x["matricula"]: x for x in velhos if x.get("matricula")}
    saida = []
    for i, o in enumerate(oficiais):
        m = dict(o)
        if i in ligados:
            w = wikipedia[ligados[i]]
            m.update({k: w[k] for k in CAMPOS_WIKI if w.get(k)})
            if not w.get("wiki"):
                m["nomeWiki"] = w["nome"]
            if len(sem_acento(w["nome"]).split()) > len(sem_acento(o["nome"]).split()):
                m["nome"] = w["nome"]
        else:
            a = antes_mat.get(o.get("matricula")) or antes.get(id_ministro(sigla, m)) or (velhos[ligados_antes[i]] if i in ligados_antes else None)
            if a:
                m.update({k: a[k] for k in CAMPOS_WIKI + ("nomeWiki",) if a.get(k)})
        saida.append(m)
    return saida


def atualizar(anterior: dict | None, lidos: list[dict], hoje: str, sigla: str = "") -> dict:
    """Mantém `vistoDesde` de quem continua, abre quem entrou e fecha (`vistoAte`) quem saiu. Quem continua se reconhece pelo id
    ou pelo nome: ao trocar de fonte o nome muda, o id não."""
    velhos = (anterior or {}).get("atuais", [])
    ids_velhos = [id_ministro(sigla, x) for x in velhos]
    nomes_velhos = [sem_acento(x["nome"]) for x in velhos]
    usados: set[int] = set()
    atuais = []
    for x in lidos:
        mid, nome = id_ministro(sigla, x), sem_acento(x["nome"])
        k = next((k for k in range(len(velhos)) if k not in usados and (ids_velhos[k] == mid or nomes_velhos[k] == nome)), None)
        if k is not None:
            usados.add(k)
        atuais.append({**x, "vistoDesde": (velhos[k].get("vistoDesde") if k is not None else None) or hoje})
    saidas = [{**x, "vistoAte": hoje} for k, x in enumerate(velhos) if k not in usados]
    return {"atuais": atuais, "anteriores": (anterior or {}).get("anteriores", []) + saidas}


# ---------------------------------------------------------------------- registro <-> item do formato antigo

def fonte_id(sigla: str) -> str:
    return f"tribunais.{sigla.lower()}_composicao"


def para_registros(sigla: str, composicao: dict, coletado_em: str | None) -> list[MinistroTribunal]:
    """{atuais, anteriores} do formato antigo -> registros; `ordem` guarda a posição em cada lista."""
    saida, vistos = [], set()
    for lista in ("atuais", "anteriores"):
        for ordem, m in enumerate(composicao.get(lista, [])):
            mid = id_ministro(sigla, m)
            id_fonte = mid if lista == "atuais" and mid not in vistos else f"{mid}|{lista[0]}{ordem}"
            vistos.add(mid)
            nulos = sorted(k for k, v in m.items() if v is None and k != "nome")
            detalhes = {k: v for k, v in m.items() if k not in SEM_CAMPO and v is not None}
            detalhes["ordem"] = ordem
            if nulos:
                detalhes["nulos"] = nulos
            if coletado_em:
                detalhes["coletadoEm"] = coletado_em
            if m.get("wiki"):
                detalhes["wiki"] = m["wiki"]
            saida.append(MinistroTribunal(
                fonte_id=fonte_id(sigla), id_fonte=id_fonte, url=WIKI_PAGINA + quote(m["wiki"], safe="_()'!,.-") if m.get("wiki") else TRIBUNAIS[sigla][2],
                nome=m["nome"], cargo=m.get("categoria"), orgao=sigla, inicio=m.get("posse"), detalhes=detalhes))
    return saida


def para_item(r: MinistroTribunal) -> dict:
    """Registro -> item do formato antigo (sem os campos de controle)."""
    d = dict(r.detalhes)
    nulos = d.pop("nulos", [])
    d.pop("ordem", None)
    d.pop("coletadoEm", None)
    item = {"nome": r.nome}
    if r.inicio:
        item["posse"] = r.inicio
    if r.cargo:
        item["categoria"] = r.cargo
    item.update(d)
    for k in nulos:
        item[k] = None
    return item


def composicao(registros: list[MinistroTribunal]) -> dict:
    """Registros de um tribunal -> {atuais, anteriores} na ordem em que foram gravados."""
    por_ordem = sorted(registros, key=lambda r: r.detalhes.get("ordem", 0))
    saiu = [r for r in por_ordem if "vistoAte" in r.detalhes]
    return {"atuais": [para_item(r) for r in por_ordem if "vistoAte" not in r.detalhes], "anteriores": [para_item(r) for r in saiu]}


class Coletor(Base):
    CHAVE = "tribunais"
    CONTRATOS: list[dict] = []

    def etapas(self):
        return [(sigla, lambda s=sigla: self.tribunal(s)) for sigla in TRIBUNAIS]

    def gravados(self, sigla: str) -> list[MinistroTribunal]:
        return [r for r in self.armazem.ler_modelos(self.CHAVE, MinistroTribunal) if r.fonte_id == fonte_id(sigla)]

    def montar(self, sigla: str, anterior: dict | None) -> dict:
        """Composição nova ({atuais, anteriores}) a partir da Wikipédia e, STJ e STM, do site oficial."""
        _, pagina, _, minimo = TRIBUNAIS[sigla]
        try:
            lidos = ler_tabelas(self.json(WIKI + pagina, timeout=60)["parse"]["text"])
        except Exception as e:
            if sigla not in OFICIAIS:
                raise
            self.avisar(f"{sigla}: Wikipédia falhou ({e}); mantendo os campos da coleta anterior")
            lidos = []
        if sigla in OFICIAIS:
            url, ler_oficial = OFICIAIS[sigla]
            oficiais = ler_oficial(html_oficial(self.baixar(url, timeout=60)))
            if len(oficiais) < minimo:
                raise RuntimeError(f"{sigla}: só {len(oficiais)} ministros reconhecidos no site oficial; mantendo a lista anterior")
            lidos = unir_oficial(sigla, oficiais, lidos, anterior)
        elif len(lidos) < minimo:
            raise RuntimeError(f"{sigla}: só {len(lidos)} ministros reconhecidos na tabela; mantendo a lista anterior")
        return atualizar(anterior, lidos, self.hoje.isoformat(), sigla)

    def tribunal(self, sigla: str) -> None:
        antigos = self.gravados(sigla)
        novo = self.montar(sigla, composicao(antigos) if antigos else None)
        registros = para_registros(sigla, novo, self.hoje.isoformat())
        outros = [r for r in self.armazem.ler_modelos(self.CHAVE, MinistroTribunal) if r.fonte_id != fonte_id(sigla)]
        self.substituir("ministro_tribunal", None, outros + registros)
