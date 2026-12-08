"""Gastos da Assembleia de Roraima (ALE-RR): verba indenizatória, diárias, gabinete, contratos e licitações do órgão e PNCP.

Porte de `scripts/coletar_estadual_rr.py`. Fontes: portal da transparência (`https://transparencia.al.rr.leg.br`, listas de arquivos do plugin WP Display
Files: cada pasta vem por POST em `admin-ajax.php`, `wpdf_load_folder_data`) e PNCP. Os links de download das listas mudam a cada listagem e o antigo responde 500:
servem só para baixar na hora; a fonte guardada é a página da lista (estável) e `arquivo` guarda o caminho "pasta/.../nome" dentro dela. SAPL (`sapl.al.rr.leg.br`)
responde 403 e o coletor antigo nunca o leu: não há o que portar. Não coletado: verbas até agosto/2025 e diárias até setembro/2025 (só PDF), remuneração (a planilha de
pessoal não traz valores) e emendas (link vazio no portal).

Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma). As três primeiras leem os deputados gravados pela etapa `deputados`:

- `verbas`: um ODT por deputado e mês (resolução 036/2021), uma linha por item de despesa com valor. Ano encerrado (anterior ao passado, já lido) não é visto de
  novo; mês já lido só volta a ser lido nos três meses mais recentes e na leitura completa (a cada 14 dias). Mês antigo que ainda guarda link de download expirado só
  é listado (sem baixar) para trocar o link.
- `diárias`: planilha mensal (XLSX/ODS), só as linhas de cargo "DEPUTADO(A)", gravadas pelo ano da data; mesma regra de releitura (por pasta de mês).
- `gabinete`: "CONSULTA SERVIDORES.xlsx" do mês mais novo que a tem, só o setor "GAB. DEP. <nome>"; refeito inteiro a cada coleta.
- `contratos do órgão`: pastas por processo com os PDFs (só links; fornecedor e valor ficam só no PDF). Ano encerrado não é visto de novo.
- `licitações e contratações diretas`: XLSX mensal acumulado no ano; vale o mês mais novo de cada tipo, que só é baixado quando mudou, é recente ou na completa.
- `contratos no PNCP`: fornecedor, CNPJ e valor dos contratos do órgão, um ano por vez.
- `concluir`: a releitura completa só vale como feita se nenhuma etapa avisou falha.

Registros (as chaves de `detalhes` têm o nome que o coletor antigo gravava):
- `verbas_<ano>.json` -> `Despesa` `tipo` "verba" (`categoria` = rótulo da fonte; `detalhes`: `item`, `grupo`, `arquivo`, `ordem`).
- `diarias_<ano>.json` -> `Despesa` `tipo` "diaria" (`data` = início; `detalhes`: `dataFim`, `destino`, `motivo`, `arquivo`, `ordem`).
- `gabinete.json` -> `Servidor` (`gabinete_de` = id do deputado; `detalhes`: `simbolo`, `vinculo`, `admissao`).
- `orgao_<ano>.json` -> `Contrato` `tipo` "contrato" (`fonte_id` F_CONTRATOS; `detalhes`: `arquivos` [{url, arquivo, nome, data}], `processo`).
- `licitacoes_<ano>.json` -> `Contrato` `tipo` "licitacao" ou "dispensa" (`fonte_id` F_LICITACOES; `numero` = processo; `fornecedor` = vencedor; `valor` = homologado;
  `detalhes`: `procedimento`, `edital`, `modalidade`, `valorEstimado`, `referenciaDiario`, `data`, `situacao`, `mes`, `arquivo`).
- `pncp_<ano>.json` -> `Contrato` do PNCP (`fonte_id` F_PNCP; ver `coleta.adaptadores.pncp.itens_do_orgao`).
- `ColetaArquivo`: `coletadoEm` de cada arquivo antigo e o que diz que o ano foi lido; `detalhes`: `meses` (verbas), `pastas` (diárias), `referencia` (gabinete,
  licitações).
"""

import json
import re
import zipfile
from datetime import date
from functools import partial
from io import BytesIO
from pathlib import Path

from defusedxml import ElementTree

from coleta.adaptadores import pncp
from coleta.base import PrazoEsgotado, meses_recentes
from coleta.estaduais.rr import comum, legislativo
from coleta.estaduais.rr.comum import (
    CNPJ_ORGAO, CONTRATOS_PAGINA, DIARIAS_PAGINA, F_CONTRATOS, F_GESTAO, F_LICITACOES, F_PNCP, F_TRANSPARENCIA, FONTE_ID, GESTAO_PAGINA, LICITACOES_PAGINA,
    MESES_REVISTOS, UF, VERBAS_PAGINA, compactar)
from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.esquemas import Contrato, Despesa, Servidor
from nucleo.esquemas.base import Registro

CASA = legislativo.CASA
NS_ODF = {"t": "urn:oasis:names:tc:opendocument:xmlns:table:1.0"}
NS_XLSX = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
MINUSCULAS = {"de", "da", "do", "das", "dos", "e"}
PAGINA_PNCP = f"{pncp.SITE}/contratos"
TIPOS_LICITACAO = ("licitacao", "contratacao_direta")
TIPO_NOVO = {"licitacao": "licitacao", "contratacao_direta": "dispensa"}
TIPO_ANTIGO = {v: k for k, v in TIPO_NOVO.items()}
CNPJ_NO_TEXTO = re.compile(r"\d{2}\.?\d{3}\.?\d{3}/\d{4}-?\d{2}")
NUMERO_CONTRATO = re.compile(r"CONTRATO[\s\-]+0*(\d+)-(\d{4})", re.I)

GRUPOS = {"1": "Apoio à atividade parlamentar", "2": "Manutenção de escritório", "3": "Serviços postais", "4": "Apoio técnico",
          "5": "Assinatura de publicações", "6": "Divulgação de atividades parlamentares", "7": "Serviços de segurança",
          "8": "Pesquisas sócio-econômicas", "9": "Especialização de servidores de gabinete"}
CATEGORIAS = {
    "1.1": "Serviços gráficos", "1.2": "Locação ou aquisição de licença de software", "1.3": "Acesso à internet",
    "1.4": "Material de consumo e expediente", "1.5": "Suprimento de informática", "1.6": "Locação ou aquisição de equipamentos",
    "2.1": "Aluguel de imóveis", "2.2": "Taxas de condomínio", "2.3": "IPTU, taxa de coleta de lixo e seguro contra incêndio",
    "2.4": "Água, esgoto e demais taxas de serviços relacionados", "2.5": "Energia elétrica e demais taxas de serviços relacionados",
    "2.6": "Telefone fixo e/ou celular e taxa de instalação ou similares",
    "2.7": "Aquisição e instalação de equipamentos de segurança eletrônica", "2.8": "Serviços de manutenção preventiva e corretiva predial",
    "3.1": "Correspondências em geral", "3.2": "Sedex, carta registrada e similar",
    "4.1": "Consultoria e assessoria de imprensa", "4.2": "Serviços de contabilidade", "4.3": "Consultoria e assessoria jurídica",
    "4.4": "Consultoria técnica em outras áreas de conhecimento", "5.1": "Revistas, jornais e periódicos", "5.2": "Informativos técnicos e jurídicos",
    "6.1": "Divulgação de atividades parlamentares (meios de comunicação, blog, influenciadores digitais e similares)",
    "7.1": "Serviços de empresa especializada em segurança pessoal", "8.1": "Pesquisas sócio-econômicas",
    "9.1": "Inscrição em cursos, palestras, seminários, simpósios, congressos ou eventos",
}

ARQUIVOS_COLETA = {"verbas": (F_TRANSPARENCIA, VERBAS_PAGINA), "diarias": (F_TRANSPARENCIA, DIARIAS_PAGINA), "gabinete": (F_GESTAO, GESTAO_PAGINA),
                   "orgao": (F_CONTRATOS, CONTRATOS_PAGINA), "licitacoes": (F_LICITACOES, LICITACOES_PAGINA), "pncp": (F_PNCP, PAGINA_PNCP)}


# ---------------------------------------------------------------- registros de controle e arquivo antigo

class ColetaArquivo(Registro):
    """`coletadoEm` de um arquivo antigo; `ano` None é o arquivo sem ano (`gabinete.json`)."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str | None = None


def coleta_arquivo(arquivo: str, ano: int | None, dia, **detalhes) -> ColetaArquivo:
    fonte, pagina = ARQUIVOS_COLETA[arquivo]
    texto = dia.isoformat() if isinstance(dia, date) else dia
    return ColetaArquivo(fonte_id=fonte, id_fonte=f"{arquivo}-{'sem-ano' if ano is None else ano}", url=pagina, ano=ano, arquivo=arquivo, coletado_em=texto,
                         detalhes=detalhes)


def coleta_lida(c, arquivo: str, ano: int | None) -> dict | None:
    """Registro `coleta_arquivo` de `arquivo` no ano (o ano foi lido, mesmo com lista vazia) ou None."""
    return next((r for r in c.armazem.ler(c.CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def encerrado(c, arquivo: str, ano: int, entidade: str, aceita) -> bool:
    """Ano anterior ao passado já lido e sem link de download expirado nos registros que `aceita`: não muda mais e não é visto de novo."""
    if ano >= c.hoje.year - 1 or coleta_lida(c, arquivo, ano) is None:
        return False
    return not any(comum.link_temporario(json.dumps(d, ensure_ascii=False)) for d in c.armazem.ler(c.CHAVE, entidade, ano) if aceita(d))


def ler(caminho: Path, padrao=None):
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else padrao


def escrever(caminho: Path, obj) -> None:
    """Arquivo no formato antigo de `dados/`: JSON compacto com as chaves ordenadas."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def por_ordem(registros) -> list[dict]:
    return sorted(registros, key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))


def ids_unicos(chaves: list[str]) -> list[str]:
    """Um id por chave: a chave se é nova; "chave#2", "chave#3"... se já saiu."""
    vistos = set()
    saida = []
    for chave in chaves:
        id_fonte, n = chave, 1
        while id_fonte in vistos:
            n += 1
            id_fonte = f"{chave}#{n}"
        vistos.add(id_fonte)
        saida.append(id_fonte)
    return saida


def campos_vazios(obj: dict, campos, rotulo: str, vazios=None) -> list[str]:
    """Falhas de contrato "<rotulo> sem <campo>" para cada campo vazio de `obj`."""
    return [f"{rotulo} sem {c}" for c in campos if (not obj.get(c) if vazios is None else obj.get(c) in vazios)]


def titulo(nome: str | None) -> str:
    """'MARIA DA SILVA' -> 'Maria da Silva'."""
    palavras = (nome or "").lower().split()
    return " ".join(p if (i and p in MINUSCULAS) else p.capitalize() for i, p in enumerate(palavras))


# ---------------------------------------------------------------- deputados gravados e ligação de nomes

def deputados(c) -> list[dict]:
    """Deputados gravados pela etapa `deputados`, no formato que `ligar_nomes` lê."""
    return [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil")} for r in por_ordem(c.armazem.ler(c.CHAVE, "parlamentar"))]


def com_deputados(c, rotulo: str) -> list[dict] | None:
    lista = deputados(c)
    if not lista:
        c.avisar(f"RR: {rotulo}: sem deputados gravados (etapa deputados)")
        return None
    return lista


def ligador(c):
    """`ligar(nomes, deputados) -> {nome: id}` da coleta: grava a tabela de ligações da base."""
    return lambda nomes, lista: c.ligar(sorted(nomes), lista, uf=UF)


def ligador_de_amostra():
    """O mesmo sem gravar tabela (conferência de contrato)."""
    def ligar(nomes, lista):
        from nucleo import identidades

        return identidades.ligar_nomes(sorted(nomes), lista, UF)

    return ligar


# ---------------------------------------------------------------- listas de arquivos (WP Display Files)

class Lista:
    def __init__(self, c, pagina: str):
        self.c = c
        html = c.get(pagina, timeout=20).text
        self.nonce, self.sid = comum.credenciais(html)
        self.raiz = comum.entradas(html)

    def pasta(self, caminho: str) -> tuple[list, list]:
        r = self.c.post(comum.AJAX, data={"action": "wpdf_load_folder_data", "folder_name": caminho.rstrip("/").split("/")[-1], "folder_path": caminho,
                                          "sid": self.sid, "wpdf_nonce": self.nonce}, timeout=20)
        pastas, arquivos = comum.entradas(r.json().get("inner_content", ""))
        return pastas, [{**a, "caminho": f"{caminho.rstrip('/')}/{a['nome']}"} for a in arquivos]


def meses_da_lista(lista: Lista) -> list[tuple[int, int, str]]:
    """(ano, mês, caminho da pasta) de cada pasta mensal da lista, do mais antigo ao mais novo."""
    achados = []
    for nome_ano, caminho_ano in lista.raiz[0]:
        ano = comum.ano_da_pasta(nome_ano)
        for nome_mes, caminho_mes in lista.pasta(caminho_ano)[0]:
            mes = comum.numero_do_mes(nome_mes)
            if ano and mes:
                achados.append((ano, mes, caminho_mes))
    return sorted(achados)


def baixar(c, url: str) -> bytes:
    return c.baixar(url, timeout=60)


# ---------------------------------------------------------------- leitura de ODT/ODS/XLSX

def _texto_celula(c) -> str:
    return "".join(c.itertext()).strip()


def linhas_odf(conteudo: bytes) -> list[list[str]]:
    """Linhas de todas as tabelas de um ODT/ODS (células em ordem; colunas repetidas contam uma vez)."""
    raiz = ElementTree.fromstring(zipfile.ZipFile(BytesIO(conteudo)).read("content.xml"))
    linhas = []
    for linha in raiz.iter("{{{}}}table-row".format(NS_ODF["t"])):
        celulas = []
        for c in linha.findall("t:table-cell", NS_ODF):
            repete = int(c.get("{{{}}}number-columns-repeated".format(NS_ODF["t"]), 1))
            celulas += [_texto_celula(c)] * (repete if _texto_celula(c) and repete < 50 else 1)
        if any(celulas):
            linhas.append(celulas)
    return linhas


def _textos_xlsx(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    raiz = ElementTree.fromstring(z.read("xl/sharedStrings.xml"))
    return ["".join(t.text or "" for t in si.iter(f"{{{NS_XLSX['m']}}}t")) for si in raiz.findall("m:si", NS_XLSX)]


def linhas_xlsx(conteudo: bytes) -> list[list[str]]:
    """Linhas da primeira aba de um XLSX, com as colunas A, B, C... preenchidas em ordem (vazia = "")."""
    z = zipfile.ZipFile(BytesIO(conteudo))
    textos = _textos_xlsx(z)
    linhas = []
    for row in ElementTree.fromstring(z.read("xl/worksheets/sheet1.xml")).iter(f"{{{NS_XLSX['m']}}}row"):
        celulas = {}
        for c in row.findall("m:c", NS_XLSX):
            v = c.find("m:v", NS_XLSX)
            if v is None or v.text is None:
                continue
            idx = 0
            for ch in re.match(r"[A-Z]+", c.get("r")).group(0):
                idx = idx * 26 + ord(ch) - 64
            celulas[idx - 1] = textos[int(v.text)] if c.get("t") == "s" else v.text
        if celulas:
            linhas.append([celulas.get(i, "") for i in range(max(celulas) + 1)])
    return linhas


def linhas_planilha(conteudo: bytes, tipo: str) -> list[list[str]]:
    return linhas_xlsx(conteudo) if tipo == "xlsx" else linhas_odf(conteudo)


# ---------------------------------------------------------------- verba indenizatória

def parse_verba(linhas: list[list[str]]) -> list[dict]:
    """[{item, categoria, grupo, valor}] das linhas de despesa com valor de um demonstrativo mensal."""
    itens = []
    for lin in linhas:
        if len(lin) >= 3 and re.fullmatch(r"\d\.\d+", lin[0].strip()):
            valor = normalizar.valor_br(lin[2])
            if valor:
                cod = lin[0].strip()
                itens.append({"item": cod, "categoria": CATEGORIAS.get(cod, lin[1].strip()), "grupo": GRUPOS.get(cod.split(".")[0]), "valor": valor})
    return itens


def nome_do_arquivo(nome: str) -> str | None:
    """"Dep. Fulano de Tal - Janeiro 2026.odt" -> "Fulano de Tal"."""
    base = re.sub(r"\.\w+$", "", nome)
    m = re.match(r"\s*Dep\.?\s*(.*?)\s*-\s*[^\W\d_]+\s*\d{4}\s*$", base)
    return m.group(1).strip() if m else None


def verbas_por_deputado(c, arquivos: list[dict], lista: list[dict], ligar=None) -> list[tuple[str, dict]]:
    """[(idDeputado, {"odt": arquivo, "pdf": arquivo})] dos demonstrativos de uma pasta mensal, ligados pelo nome no arquivo."""
    por_nome: dict[str, dict] = {}
    for a in arquivos:
        nome = nome_do_arquivo(a["nome"])
        if nome and a["tipo"] in ("odt", "pdf"):
            por_nome.setdefault(nome, {})[a["tipo"]] = a
    ligados = (ligar or ligador(c))(list(por_nome), lista)
    for nome in por_nome:
        if nome not in ligados:
            c.avisar(f"RR: verba de {nome!r} não casou com nenhum deputado")
    return [(ligados[nome], por_tipo) for nome, por_tipo in por_nome.items() if nome in ligados]


def caminho_do_demonstrativo(por_tipo: dict) -> str:
    return (por_tipo.get("pdf") or por_tipo["odt"])["caminho"]


def itens_verba(c, arquivos: list[dict], lista: list[dict], mes: int) -> list[dict]:
    """Verbas de um mês: baixa o ODT de cada deputado; a fonte é a página da lista e `arquivo` aponta o PDF do mesmo deputado e mês (ou o próprio ODT)."""
    itens = []
    for id_dep, por_tipo in verbas_por_deputado(c, arquivos, lista):
        if "odt" not in por_tipo:
            continue
        itens.extend({"idDeputado": id_dep, "mes": mes, "categoria": i["categoria"], "fornecedor": None, "cnpj": None, "valor": i["valor"],
                      "item": i["item"], "grupo": i["grupo"], "fonte": VERBAS_PAGINA, "arquivo": caminho_do_demonstrativo(por_tipo)}
                     for i in parse_verba(linhas_odf(baixar(c, por_tipo["odt"]["url"]))))
    return itens


def despesas_verba(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens no formato do `verbas_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = [f"{i['mes']}|{i['idDeputado']}|{i.get('item')}" for i in itens]
    return [Despesa(fonte_id=F_TRANSPARENCIA, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="verba", parlamentar=i["idDeputado"], ano=ano,
                    mes=i.get("mes"), valor=i.get("valor"), categoria=i.get("categoria"), fornecedor=i.get("fornecedor"), documento=i.get("cnpj"),
                    detalhes={"ordem": ordem, "item": i.get("item"), "grupo": i.get("grupo"), "arquivo": i.get("arquivo")})
            for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True))]


def item_verba(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "categoria": r.get("categoria"), "fornecedor": r.get("fornecedor"), "cnpj": r.get("documento"),
            "valor": r.get("valor"), "item": d.get("item"), "grupo": d.get("grupo"), "fonte": r.get("url"), "arquivo": d.get("arquivo")}


# ---------------------------------------------------------------- diárias

def _ano(a: str) -> int:
    return int(a) + (2000 if len(a) == 2 else 0)


def periodo_para_datas(periodo: str) -> tuple[str | None, str | None]:
    """Período do demonstrativo -> (início, fim) em AAAA-MM-DD. Aceita "25/02 A 01/03/2026", "17 A 20/07/26", "15 E 16/6/2026",
    "05/02/2026" e o número de série do Excel ("46197")."""
    texto = (periodo or "").strip()
    if re.fullmatch(r"\d{5}(\.\d+)?", texto):
        dia = date.fromordinal(date(1899, 12, 30).toordinal() + int(float(texto))).isoformat()
        return dia, dia
    partes = re.findall(r"\d{1,2}(?:/\d{1,2}(?:/\d{2,4})?)?", texto)
    if not partes:
        return None, None
    fim_p = partes[-1].split("/")
    if len(fim_p) != 3:
        return None, None
    try:
        fim = date(_ano(fim_p[2]), int(fim_p[1]), int(fim_p[0]))
    except ValueError:
        return None, None
    ini_p = partes[0].split("/")
    try:
        mes_ini = int(ini_p[1]) if len(ini_p) > 1 else (fim.month if int(ini_p[0]) <= fim.day else fim.month - 1 or 12)
        ano_ini = _ano(ini_p[2]) if len(ini_p) > 2 else (fim.year if mes_ini <= fim.month else fim.year - 1)
        return date(ano_ini, mes_ini, int(ini_p[0])).isoformat(), fim.isoformat()
    except ValueError:
        return None, fim.isoformat()


def registros_diarias(linhas: list[list[str]]) -> list[dict]:
    """Linhas de deputados (cargo "DEPUTADO(A)") do demonstrativo; as colunas vêm do cabeçalho (NOME, CARGO, DESTINO, FINALIDADE, PERÍODO, VALOR)."""
    cab = next((i for i, lin in enumerate(linhas) if {"nome", "cargo", "destino"} <= {normalizar.sem_acento(c) for c in lin}), None)
    if cab is None:
        return []
    col = {normalizar.sem_acento(c): i for i, c in enumerate(linhas[cab]) if c}
    registros = []
    for lin in linhas[cab + 1:]:
        def campo(nome, lin=lin):
            i = col.get(nome)
            return lin[i].strip() if i is not None and i < len(lin) else ""
        if normalizar.sem_acento(campo("cargo")).startswith("deputad") and campo("nome"):
            registros.append({"nome": campo("nome"), "destino": campo("destino"), "motivo": campo("finalidade"), "periodo": campo("periodo"),
                              "valor": normalizar.valor_br(campo("valor"))})
    return registros


def itens_diarias(c, registros: list[dict], lista: list[dict], arquivo: str) -> list[dict]:
    ligados = ligador(c)({r["nome"] for r in registros}, lista)
    itens = []
    for r in registros:
        if r["nome"] not in ligados:
            c.avisar(f"RR: diária de {r['nome']!r} não casou com nenhum deputado")
            continue
        ini, fim = periodo_para_datas(r["periodo"])
        itens.append({"idDeputado": ligados[r["nome"]], "data": ini or fim, "dataFim": fim, "destino": r["destino"] or None, "motivo": r["motivo"] or None,
                      "valor": r["valor"], "fonte": DIARIAS_PAGINA, "arquivo": arquivo})
    return itens


def despesas_diaria(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens no formato do `diarias_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = [f"{i.get('arquivo')}|{i['idDeputado']}|{i.get('data')}|{i.get('dataFim')}|{i.get('valor')}|{i.get('destino')}|{i.get('motivo')}" for i in itens]
    return [Despesa(fonte_id=F_TRANSPARENCIA, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="diaria", parlamentar=i["idDeputado"], ano=ano,
                    data=i.get("data"), valor=i.get("valor"),
                    detalhes={"ordem": ordem, "dataFim": i.get("dataFim"), "destino": i.get("destino"), "motivo": i.get("motivo"), "arquivo": i.get("arquivo")})
            for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True))]


def item_diaria(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "data": r.get("data"), "dataFim": d.get("dataFim"), "destino": d.get("destino"), "motivo": d.get("motivo"),
            "valor": r.get("valor"), "fonte": r.get("url"), "arquivo": d.get("arquivo")}


ITENS = {"verba": (despesas_verba, item_verba), "diaria": (despesas_diaria, item_diaria)}


def itens_gravados_de(registros, tipo: str) -> list[dict]:
    """Despesas `tipo` de `registros` (dicts do armazém) como itens do arquivo antigo, na ordem gravada."""
    _, item = ITENS[tipo]
    return [item(r) for r in por_ordem(d for d in registros if d["tipo"] == tipo)]


def itens_gravados(c, tipo: str, ano: int) -> list[dict]:
    return itens_gravados_de(c.armazem.ler(c.CHAVE, "despesa", ano), tipo)


def trocar_despesas(c, ano: int, tipo: str, itens: list[dict]) -> None:
    """Troca as despesas `tipo` do ano e mantém as dos outros tipos, que dividem o arquivo."""
    novas, _ = ITENS[tipo]
    mantidas = [Despesa.model_validate(d) for d in c.armazem.ler(c.CHAVE, "despesa", ano) if d["tipo"] != tipo]
    c.substituir("despesa", ano, mantidas + novas(itens, ano))
    c.contagem["despesa"] -= len(mantidas)


def encerrado_despesa(c, arquivo: str, tipo: str, ano: int) -> bool:
    return encerrado(c, arquivo, ano, "despesa", lambda d: d["tipo"] == tipo)


def trocar_links_do_mes(c, itens: list[dict], arquivos: list[dict], lista: list[dict]) -> None:
    caminhos = {i: caminho_do_demonstrativo(por_tipo) for i, por_tipo in verbas_por_deputado(c, arquivos, lista)}
    for item in itens:
        item["fonte"] = VERBAS_PAGINA
        if item["idDeputado"] in caminhos:
            item["arquivo"] = caminhos[item["idDeputado"]]


def verbas_do_ano(c, lista_arquivos: Lista, lista: list[dict], ano: int, meses: list[tuple[int, str]]) -> None:
    if encerrado_despesa(c, "verbas", "verba", ano):
        return
    coleta = coleta_lida(c, "verbas", ano)
    lidos = set(((coleta or {}).get("detalhes") or {}).get("meses") or [])
    recentes = meses_recentes(c.hoje, MESES_REVISTOS + 1)
    itens = itens_gravados(c, "verba", ano)
    mudou = coleta is None
    falhas, interrompido = 0, None
    for mes, caminho in sorted(meses):
        try:
            if not (c.completa or mes not in lidos or (ano, mes) in recentes):
                antigos = [i for i in itens if i["mes"] == mes and comum.link_temporario(i.get("fonte"))]
                if antigos:   # só lista a pasta, sem baixar nada, para trocar o link guardado
                    trocar_links_do_mes(c, antigos, lista_arquivos.pasta(caminho)[1], lista)
                    mudou = True
                continue
            arquivos = lista_arquivos.pasta(caminho)[1]
            achados = itens_verba(c, arquivos, lista, mes)
            if not achados and not arquivos:
                continue
            itens = [i for i in itens if i["mes"] != mes] + achados
            lidos.add(mes)
            mudou = True
        except PrazoEsgotado as e:
            interrompido = e
            break
        except Exception as e:  # noqa: BLE001
            falhas += 1
            c.avisar(f"RR: verbas {ano}-{mes:02d}: {e}")
    if mudou:
        itens.sort(key=lambda i: (i["mes"], str(i["idDeputado"]), i["item"]))
        trocar_despesas(c, ano, "verba", itens)
        c.gravar([coleta_arquivo("verbas", ano, c.hoje, meses=sorted(lidos))])
        print(f"RR: verbas {ano} {len(itens)} lançamentos em {len(lidos)} meses ({falhas} falhas)")
    if interrompido:
        raise interrompido


def verbas(c) -> None:
    lista = com_deputados(c, "verbas")
    if not lista:
        return
    lista_arquivos = Lista(c, VERBAS_PAGINA)
    por_ano: dict[int, list] = {}
    for ano, mes, caminho in meses_da_lista(lista_arquivos):
        por_ano.setdefault(ano, []).append((mes, caminho))
    for ano, meses in sorted(por_ano.items()):
        try:
            verbas_do_ano(c, lista_arquivos, lista, ano, meses)
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            c.avisar(f"RR: verbas {ano}: {e}")


def pasta_da_diaria(item: dict) -> str:
    return (item.get("arquivo") or "").rpartition("/")[0]


def diarias(c) -> None:
    lista = com_deputados(c, "diárias")
    if not lista:
        return
    lista_arquivos = Lista(c, DIARIAS_PAGINA)
    recentes = meses_recentes(c.hoje, MESES_REVISTOS + 1)
    coletas: dict[int, dict | None] = {}
    novos: dict[int, list] = {}
    releidas: set[str] = set()
    lidas: dict[int, set] = {}
    interrompido = None
    for ano, mes, caminho in meses_da_lista(lista_arquivos):
        if ano not in coletas:
            coletas[ano] = None if encerrado_despesa(c, "diarias", "diaria", ano) else (coleta_lida(c, "diarias", ano) or {})
        coleta = coletas[ano]
        if coleta is None:
            continue
        pasta = caminho.rstrip("/")
        antes = set((coleta.get("detalhes") or {}).get("pastas") or [])
        if not (c.completa or not coleta or pasta not in antes or (ano, mes) in recentes):
            continue
        try:
            arquivos = lista_arquivos.pasta(caminho)[1]
            pdfs = [a for a in arquivos if a["tipo"] == "pdf" and not re.search(r"sem efeito", a["nome"], re.I)]
            planilhas = [a for a in arquivos if a["tipo"] in ("xlsx", "ods") and not re.search(r"sem efeito", a["nome"], re.I)]
            achados = []
            for p in planilhas:
                registros = registros_diarias(linhas_planilha(baixar(c, p["url"]), p["tipo"]))
                achados += itens_diarias(c, registros, lista, (pdfs[0] if pdfs else p)["caminho"])
        except PrazoEsgotado as e:
            interrompido = e
            break
        except Exception as e:  # noqa: BLE001
            c.avisar(f"RR: diárias {ano}-{mes:02d}: {e}")
            continue
        for i in achados:
            novos.setdefault(int((i["data"] or f"{ano}")[:4]), []).append(i)
        releidas.add(pasta)
        lidas.setdefault(ano, set()).add(pasta)
    anos = set(novos) | set(lidas) | set(c.armazem.anos(c.CHAVE, "despesa"))
    for ano in sorted(anos):
        if encerrado_despesa(c, "diarias", "diaria", ano):
            continue
        atuais = itens_gravados(c, "diaria", ano)
        mantidos = [i for i in atuais if pasta_da_diaria(i) not in releidas]
        itens = mantidos + novos.get(ano, [])
        if ano not in lidas and len(mantidos) == len(atuais) and not novos.get(ano):
            continue
        itens.sort(key=lambda i: (i["data"] or "", str(i["idDeputado"])))
        trocar_despesas(c, ano, "diaria", itens)
        pastas = set(((coleta_lida(c, "diarias", ano) or {}).get("detalhes") or {}).get("pastas") or []) | lidas.get(ano, set())
        c.gravar([coleta_arquivo("diarias", ano, c.hoje, pastas=sorted(pastas))])
        print(f"RR: diárias {ano} {len(itens)} registros")
    if interrompido:
        raise interrompido


# ---------------------------------------------------------------- gabinete

def simbolo_do_cargo(cargo: str | None) -> tuple[str | None, str | None]:
    """"FS-11 Secretario Parlamentar " -> ("FS-11", "Secretario Parlamentar"); cargo sem símbolo ("MOTORISTA") -> (None, cargo)."""
    t = compactar(cargo)
    m = re.match(r"([A-Z]{1,4}-[A-Z0-9]+)\s+(.*)$", t or "")
    return (m.group(1), m.group(2)) if m else (None, t)


def servidores_do_gabinete(ligar, linhas: list[list[str]], lista: list[dict]) -> list[dict]:
    """Servidores lotados em "GAB. DEP. <nome>" da planilha de pessoal (colunas pelo cabeçalho). O gabinete só vale se o nome liga a um único deputado
    (`ligar(nomes, deputados)`); presidência, lideranças e unidades ficam de fora. A planilha só lista quem está na folha do mês, sem remuneração. O id sai da
    matrícula que a fonte publica."""
    cab = next((i for i, lin in enumerate(linhas) if {"matricula", "nome", "setor"} <= {normalizar.sem_acento(c) for c in lin}), None)
    if cab is None:
        return []
    col = {normalizar.sem_acento(c): i for i, c in enumerate(linhas[cab])}

    def campo(lin, nome):
        i = next((i for c, i in col.items() if c.startswith(nome)), None)
        return lin[i].strip() if i is not None and i < len(lin) else ""

    registros = [lin for lin in linhas[cab + 1:] if re.match(r"GAB\. DEP\. \S", campo(lin, "setor"))]
    nomes = {campo(lin, "setor"): campo(lin, "setor")[len("GAB. DEP. "):].strip() for lin in registros}
    ligados = ligar(set(nomes.values()), lista)
    itens = {}
    for lin in registros:
        id_dep, matricula, nome = ligados.get(nomes[campo(lin, "setor")]), campo(lin, "matricula"), campo(lin, "nome")
        if not id_dep or not matricula or not nome:
            continue
        simbolo, cargo = simbolo_do_cargo(campo(lin, "cargo"))
        iid = ids_.gerar_id("srv", FONTE_ID, matricula)
        itens[iid] = {"id": iid, "idDeputado": id_dep, "matricula": matricula, "nome": titulo(nome), "cargo": cargo, "simbolo": simbolo,
                      "vinculo": compactar(campo(lin, "desc")), "admissao": normalizar.data_br_iso(campo(lin, "dt"))}
    return sorted(itens.values(), key=ordem_gabinete)


def ordem_gabinete(i: dict) -> tuple:
    return (i["idDeputado"], i["simbolo"] or "", i["nome"], i["matricula"])


def servidor(item: dict) -> Servidor:
    """Item do `gabinete.json` antigo como `Servidor`."""
    detalhes = {k: item.get(k) for k in ("simbolo", "vinculo", "admissao") if item.get(k) is not None}
    return Servidor(fonte_id=F_GESTAO, id_fonte=str(item["matricula"]), url=GESTAO_PAGINA, matricula=str(item["matricula"]), nome=item["nome"],
                    cargo=item.get("cargo"), gabinete_de=item["idDeputado"], detalhes=detalhes)


def item_servidor(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"id": ids_.gerar_id("srv", FONTE_ID, r["id_fonte"]), "idDeputado": r["gabinete_de"], "matricula": r["id_fonte"], "nome": r["nome"],
            "cargo": r.get("cargo"), "simbolo": d.get("simbolo"), "vinculo": d.get("vinculo"), "admissao": d.get("admissao")}


def gabinete(c) -> None:
    lista = com_deputados(c, "gabinete")
    if not lista:
        return
    lista_arquivos = Lista(c, GESTAO_PAGINA)
    for ano, mes, caminho in reversed(meses_da_lista(lista_arquivos)):
        planilha = next((a for a in lista_arquivos.pasta(caminho)[1] if a["tipo"] == "xlsx" and "servidores" in normalizar.sem_acento(a["nome"])), None)
        if planilha:
            break
    else:
        raise RuntimeError("gestão de pessoal sem planilha CONSULTA SERVIDORES")
    itens = servidores_do_gabinete(ligador(c), linhas_xlsx(baixar(c, planilha["url"])), lista)
    if not itens:
        raise RuntimeError("nenhum servidor ligado a gabinete de deputado; mantém o arquivo anterior")
    c.substituir("servidor", None, [servidor(i) for i in itens])
    c.gravar([coleta_arquivo("gabinete", None, c.hoje, referencia=f"{ano}-{mes:02d}")])
    print(f"RR: gabinetes {len(itens)} servidores de {len({i['idDeputado'] for i in itens})} deputados ({mes:02d}/{ano})")


# ---------------------------------------------------------------- contratos do órgão (pastas por processo, só links)

def rotulo_do_arquivo(nome: str) -> str:
    base = "Documento"
    for padrao, rotulo in ((r"ADITIVO", "Termo aditivo"), (r"APOSTIL", "Termo de apostilamento"), (r"RERRATIFIC", "Termo de rerratificação"),
                           (r"CONTRATO", "Contrato")):
        if re.search(padrao, nome, re.I):
            base = rotulo
            break
    return f"Publicação: {base.lower()}" if re.search(r"PUBLIC", nome, re.I) else base


def item_orgao(numero: str, arquivos: list[dict], fonte: str, processo: str | None) -> tuple[str, dict]:
    """(id `ctr_`, item) de contrato da Assembleia (despesa do órgão, não de deputado), no formato do `orgao_<ano>.json` antigo. Fornecedor, valor e vigência
    ficam só no PDF e não são lidos."""
    item = {"tipo": "contrato", "idFonte": numero, "numero": numero, "fornecedor": None, "nomeChave": normalizar.nome_chave(None), "cnpj": None, "objeto": None,
            "inicio": None, "fim": None, "valor": None, "arquivos": [a for a in arquivos if a.get("url")], "fonte": fonte, "processo": processo}
    return ids_.gerar_id("ctr", f"{FONTE_ID}_contrato", numero), item


def contratos_da_pasta(nome_pasta: str, arquivos: list[dict], fonte: str) -> dict:
    """{id: item} dos contratos de uma pasta de processo. Um contrato por número "NN-AAAA" dos arquivos que começam com CONTRATO (sem publicação); os demais PDFs
    vão para o contrato do mesmo número ou, sendo um só na pasta, para ele. Pasta sem contrato (só empenho) não gera item."""
    pdfs = [a for a in arquivos if a["tipo"] == "pdf"]
    contratos = {}
    for a in pdfs:
        m = NUMERO_CONTRATO.match(a["nome"])
        if m and not re.search(r"PUBLIC", a["nome"], re.I):
            contratos.setdefault((int(m.group(2)), int(m.group(1))), [])
    if not contratos:
        return {}
    for a in sorted(pdfs, key=lambda a: (bool(re.search(r"PUBLIC", a["nome"], re.I)), a["nome"])):
        m = NUMERO_CONTRATO.search(a["nome"])
        chave = (int(m.group(2)), int(m.group(1))) if m else None
        if chave not in contratos:
            if len(contratos) != 1:
                continue
            chave = next(iter(contratos))
        contratos[chave].append({"url": fonte, "arquivo": a.get("caminho") or a["nome"], "nome": rotulo_do_arquivo(a["nome"]), "data": None})
    processo = re.search(r"(\d+)-(\d{4})\s*$", nome_pasta.strip())
    itens = {}
    for (ano, n), arquivos_c in sorted(contratos.items()):
        iid, item = item_orgao(f"{n:02d}/{ano}", arquivos_c, fonte, f"{int(processo.group(1))}/{processo.group(2)}" if processo else None)
        itens[iid] = item
    return itens


def contrato(item: dict, ano: int) -> Contrato:
    """Item do `orgao_<ano>.json` antigo como `Contrato`."""
    detalhes = {"arquivos": item["arquivos"]} if item.get("arquivos") else {}
    if item.get("processo") is not None:
        detalhes["processo"] = item["processo"]
    return Contrato(fonte_id=F_CONTRATOS, id_fonte=item["idFonte"], url=item.get("fonte"), tipo="contrato", numero=item.get("numero"), objeto=item.get("objeto"),
                    fornecedor=item.get("fornecedor"), documento=item.get("cnpj"), valor=item.get("valor"), inicio=item.get("inicio"), fim=item.get("fim"),
                    ano=ano, detalhes=detalhes)


def item_contrato(r: dict) -> tuple[str, dict]:
    """`Contrato` do portal gravado (dict do armazém) como (id `ctr_`, item) do `orgao_<ano>.json`."""
    d = r.get("detalhes") or {}
    nome = r.get("fornecedor")
    item = {"tipo": "contrato", "idFonte": r["id_fonte"], "numero": r.get("numero"), "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome),
            "cnpj": r.get("documento"), "objeto": r.get("objeto"), "inicio": r.get("inicio"), "fim": r.get("fim"), "valor": r.get("valor"),
            "arquivos": d.get("arquivos") or [], "fonte": r.get("url"), "processo": d.get("processo")}
    return ids_.gerar_id("ctr", f"{FONTE_ID}_contrato", r["id_fonte"]), item


def trocar_contratos(c, ano: int, fonte_id: str, novos: list[Contrato]) -> None:
    """Troca os contratos do ano que vêm de `fonte_id` e mantém os das outras fontes (portal, licitações e PNCP dividem o arquivo do ano)."""
    mantidos = [Contrato.model_validate(d) for d in c.armazem.ler(c.CHAVE, "contrato", ano) if d["fonte_id"] != fonte_id]
    c.substituir("contrato", ano, mantidos + list(novos))
    c.contagem["contrato"] -= len(mantidos)


def encerrado_contrato(c, arquivo: str, fonte_id: str, ano: int) -> bool:
    return encerrado(c, arquivo, ano, "contrato", lambda d: d["fonte_id"] == fonte_id)


def contratos_do_ano(c, lista: Lista, caminho_ano: str, ano: int) -> None:
    itens = {}
    for nome, caminho in lista.pasta(caminho_ano)[0]:
        itens |= contratos_da_pasta(nome, lista.pasta(caminho)[1], CONTRATOS_PAGINA)
    if not itens and any(d["fonte_id"] == F_CONTRATOS for d in c.armazem.ler(c.CHAVE, "contrato", ano)):
        raise RuntimeError(f"{ano} sem contrato na lista; mantém o arquivo anterior")
    trocar_contratos(c, ano, F_CONTRATOS, [contrato(i, ano) for i in itens.values()])
    c.gravar([coleta_arquivo("orgao", ano, c.hoje)])
    print(f"RR: {ano} contratos {len(itens)} do órgão (só links dos PDFs)")


def contratos_do_orgao(c) -> None:
    lista = Lista(c, CONTRATOS_PAGINA)
    for nome_ano, caminho_ano in lista.raiz[0]:
        ano = comum.ano_da_pasta(nome_ano)
        if not ano or encerrado_contrato(c, "orgao", F_CONTRATOS, ano):
            continue
        try:
            contratos_do_ano(c, lista, caminho_ano, ano)
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            c.avisar(f"RR: contratos {ano}: {e}")


# ---------------------------------------------------------------- licitações e contratações diretas (XLSX mensal acumulado no ano)

def tipo_da_planilha(nome: str) -> str | None:
    n = nome.upper()
    if not n.endswith(".XLSX"):
        return None
    return "contratacao_direta" if "DIRETAS" in n else "licitacao" if "LICITA" in n else None


def cnpj_do_texto(texto: str | None) -> str | None:
    """CNPJ válido quando o texto do vencedor traz exatamente um ("LOTE ÚNICO: GRZ LTDA CNPJ: 07.872.397/0001-50")."""
    achados = {normalizar.documento(x) for x in CNPJ_NO_TEXTO.findall(texto or "")}
    doc = next(iter(achados)) if len(achados) == 1 else None
    return doc[1] if doc and doc[0] == "cnpj" else None


def itens_licitacoes(linhas: list[list[str]], tipo: str, fonte: str, mes: int, arquivo: str | None = None) -> dict:
    """{id: item} de uma planilha de licitações ou de contratações diretas (dispensa e inexigibilidade). As colunas vêm do cabeçalho (mudam de ordem entre
    meses); a planilha de cada mês traz o ano inteiro, então a mais nova vale. Id do processo (e do número do procedimento nas diretas, em que um processo tem
    várias dispensas); se ainda repetir, acrescenta o edital."""
    cab = next((i for i, lin in enumerate(linhas) if "objeto" in {normalizar.sem_acento(c) for c in lin}), None)
    if cab is None:
        return {}
    col = [normalizar.sem_acento(c) for c in linhas[cab]]

    def achar(teste):
        return next((i for i, c in enumerate(col) if teste(c)), None)

    pos = {"procedimento": achar(lambda c: c.startswith("procedimento")), "processo": achar(lambda c: "processo" in c),
           "edital": achar(lambda c: "edital" in c), "modalidade": achar(lambda c: c.startswith("modalidade")),
           "objeto": achar(lambda c: c == "objeto"), "estimado": achar(lambda c: c.startswith("despesa")),
           "vencedor": achar(lambda c: c.startswith("vencedor")), "data": achar(lambda c: c == "data"),
           "valor": achar(lambda c: c.startswith("valor homologado")), "situacao": achar(lambda c: c.startswith("situa"))}
    itens, vistos = {}, set()
    for lin in linhas[cab + 1:]:
        def campo(nome, lin=lin):
            i = pos.get(nome)
            return lin[i].strip() if i is not None and i < len(lin) else ""

        def valor(nome):
            return normalizar.valor_br(campo(nome)) if campo(nome) not in ("", "-") else None
        if not campo("objeto") or not campo("processo"):
            continue
        base = f"{campo('procedimento')}|{campo('processo')}" if tipo == "contratacao_direta" else campo("processo")
        idf = base if base not in vistos else f"{base}|{campo('edital')}"
        vistos.add(base)
        vencedor = compactar(campo("vencedor"))
        diario = bool(vencedor and re.match(r"DOALE", vencedor, re.I))
        iid = ids_.gerar_id("lic", f"{FONTE_ID}_{tipo}", idf)
        itens[iid] = {"tipo": tipo, "idFonte": idf, "processo": campo("processo"), "procedimento": campo("procedimento") or None,
                      "edital": campo("edital") or None, "modalidade": compactar(campo("modalidade")), "objeto": compactar(campo("objeto")),
                      "valorEstimado": valor("estimado"), "vencedor": None if diario or vencedor in (None, "-") else vencedor,
                      "cnpj": cnpj_do_texto(vencedor), "referenciaDiario": vencedor if diario else None,
                      "data": periodo_para_datas(campo("data"))[1], "valorHomologado": valor("valor"),
                      "situacao": compactar(campo("situacao")), "mes": mes, "fonte": fonte, "arquivo": arquivo}
    return itens


EXTRAS_LICITACAO = ("procedimento", "edital", "modalidade", "valorEstimado", "referenciaDiario", "data", "situacao", "mes", "arquivo")


def licitacao(item: dict, ano: int) -> Contrato:
    """Item do `licitacoes_<ano>.json` antigo como `Contrato`."""
    return Contrato(fonte_id=F_LICITACOES, id_fonte=f"{item['tipo']}|{item['idFonte']}", url=item.get("fonte"), tipo=TIPO_NOVO[item["tipo"]],
                    numero=item.get("processo"), objeto=item.get("objeto"), fornecedor=item.get("vencedor"), documento=item.get("cnpj"),
                    valor=item.get("valorHomologado"), ano=ano, detalhes={k: item[k] for k in EXTRAS_LICITACAO if item.get(k) is not None})


def item_licitacao(r: dict) -> tuple[str, dict]:
    """`Contrato` de licitação gravado (dict do armazém) como (id `lic_`, item) do `licitacoes_<ano>.json`."""
    d = r.get("detalhes") or {}
    tipo = TIPO_ANTIGO[r["tipo"]]
    id_fonte = r["id_fonte"].partition("|")[2]
    item = {"tipo": tipo, "idFonte": id_fonte, "processo": r.get("numero"), "procedimento": d.get("procedimento"), "edital": d.get("edital"),
            "modalidade": d.get("modalidade"), "objeto": r.get("objeto"), "valorEstimado": d.get("valorEstimado"), "vencedor": r.get("fornecedor"),
            "cnpj": r.get("documento"), "referenciaDiario": d.get("referenciaDiario"), "data": d.get("data"), "valorHomologado": r.get("valor"),
            "situacao": d.get("situacao"), "mes": d.get("mes"), "fonte": r.get("url"), "arquivo": d.get("arquivo")}
    return ids_.gerar_id("lic", f"{FONTE_ID}_{tipo}", id_fonte), item


def licitacoes_do_ano(c, lista: Lista, ano: int, meses: list[tuple[int, str]]) -> None:
    """Lê o mês mais novo que tem planilha de cada tipo (a planilha traz o ano acumulado). Planilha já lida só é baixada de novo quando o mês mudou, é recente ou na
    leitura completa; senão ficam os registros gravados do tipo. `arquivo` de cada item é o PDF do mesmo mês (ou a planilha)."""
    coleta = coleta_lida(c, "licitacoes", ano)
    antes = ((coleta or {}).get("detalhes") or {}).get("referencia") or {}
    recentes = meses_recentes(c.hoje, MESES_REVISTOS + 1)
    achados: dict[str, tuple] = {}
    for mes, caminho in sorted(meses, reverse=True):
        arquivos = lista.pasta(caminho)[1]
        for a in arquivos:
            tipo = tipo_da_planilha(a["nome"])
            if tipo and tipo not in achados:
                pdf = next((p for p in arquivos if p["tipo"] == "pdf" and tipo_da_planilha(re.sub(r"\.pdf$", ".xlsx", p["nome"], flags=re.I)) == tipo), None)
                achados[tipo] = (mes, a, (pdf or a)["caminho"])
        if len(achados) == len(TIPOS_LICITACAO):
            break
    gravados = [d for d in c.armazem.ler(c.CHAVE, "contrato", ano) if d["fonte_id"] == F_LICITACOES]
    novos, referencia, lidos = [], {}, 0
    for tipo, (mes, a, caminho) in achados.items():
        referencia[tipo] = f"{ano}-{mes:02d}"
        if c.completa or coleta is None or antes.get(tipo) != referencia[tipo] or (ano, mes) in recentes:
            novos += [licitacao(i, ano) for i in itens_licitacoes(linhas_xlsx(baixar(c, a["url"])), tipo, LICITACOES_PAGINA, mes, caminho).values()]
            lidos += 1
        else:
            novos += [Contrato.model_validate(d) for d in gravados if d["tipo"] == TIPO_NOVO[tipo]]
    if not novos:
        if gravados:
            raise RuntimeError(f"{ano} sem planilha de licitações na lista; mantém o arquivo anterior")
        return
    trocar_contratos(c, ano, F_LICITACOES, novos)
    c.gravar([coleta_arquivo("licitacoes", ano, c.hoje, referencia=referencia)])
    print(f"RR: {ano} licitações {sum(r.tipo == 'licitacao' for r in novos)} e contratações diretas {sum(r.tipo == 'dispensa' for r in novos)} do órgão "
          f"({lidos} planilhas lidas)")


def licitacoes(c) -> None:
    lista = Lista(c, LICITACOES_PAGINA)
    meses_por_ano: dict[int, list] = {}
    for ano, mes, caminho in meses_da_lista(lista):
        meses_por_ano.setdefault(ano, []).append((mes, caminho))
    for ano, meses in sorted(meses_por_ano.items()):
        if encerrado_contrato(c, "licitacoes", F_LICITACOES, ano):
            continue
        try:
            licitacoes_do_ano(c, lista, ano, meses)
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            c.avisar(f"RR: licitações {ano}: {e}")


# ---------------------------------------------------------------- contratos no PNCP

EXTRAS_PNCP = ("tipoContrato", "categoria", "processo", "assinatura")
ROTULO_PNCP = "Contrato no PNCP"


def contrato_pncp(item: dict, ano: int) -> Contrato:
    """Item do `pncp_<ano>.json` antigo como `Contrato` (mesmo resultado de `pncp.itens_do_orgao`)."""
    detalhes = {k: item[k] for k in EXTRAS_PNCP if item.get(k)}
    arquivos = item.get("arquivos") or []
    if arquivos and arquivos[0].get("data"):
        detalhes["publicacao"] = arquivos[0]["data"]
    return Contrato(fonte_id=F_PNCP, id_fonte=item["idFonte"], url=item.get("fonte"), tipo="contrato", numero=item.get("numero"), objeto=item.get("objeto"),
                    fornecedor=item.get("fornecedor"), documento=item.get("cnpj"), valor=item.get("valor"), inicio=item.get("inicio"), fim=item.get("fim"),
                    ano=ano, detalhes=detalhes)


def item_contrato_pncp(r: dict) -> tuple[str, dict]:
    """`Contrato` do PNCP gravado (dict do armazém) como (id `ctr_`, item) do `pncp_<ano>.json`."""
    d = r.get("detalhes") or {}
    link = r.get("url")
    arquivos = [{"url": link, "nome": ROTULO_PNCP, "data": d.get("publicacao")}] if link and link != pncp.SITE else []
    nome = r.get("fornecedor")
    item = {"tipo": "contrato", "idFonte": r["id_fonte"], "numero": r.get("numero"), "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome),
            "cnpj": r.get("documento"), "objeto": r.get("objeto"), "inicio": r.get("inicio"), "fim": r.get("fim"), "valor": r.get("valor"), "arquivos": arquivos,
            "fonte": link, **{k: d.get(k) for k in EXTRAS_PNCP}}
    return ids_.gerar_id("ctr", f"{comum.FONTE_PNCP}_contrato", r["id_fonte"]), item


def pncp_do_ano(c, ano: int) -> None:
    """Contratos do órgão no PNCP no ano (as atas do PNCP não têm fornecedor nem valor). Lista vazia com o ano já gravado é falha da fonte: mantém o anterior."""
    if encerrado_contrato(c, "pncp", F_PNCP, ano):
        return
    itens = pncp.itens_do_orgao(F_PNCP, pncp.registros(c, "contratos", CNPJ_ORGAO, ano), ano=ano)
    if not itens and any(r["fonte_id"] == F_PNCP for r in c.armazem.ler(c.CHAVE, "contrato", ano)):
        raise RuntimeError(f"PNCP devolveu lista vazia para {ano}; mantém o arquivo anterior")
    trocar_contratos(c, ano, F_PNCP, itens)
    c.gravar([coleta_arquivo("pncp", ano, c.hoje)])
    print(f"RR: {ano} contratos do órgão no PNCP {len(itens)}")


def contratos_no_pncp(c) -> None:
    for ano in range(pncp.PRIMEIRO_ANO, c.hoje.year + 1):
        try:
            pncp_do_ano(c, ano)
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            c.avisar(f"RR: contratos no PNCP {ano}: {e}")
        pncp.time.sleep(pncp.PAUSA)


def concluir(c) -> None:
    """Última etapa: a releitura completa só vale como feita se nenhuma etapa avisou falha."""
    if c.completa and not c.avisos:
        c.marcar_completa()


def etapas(c) -> list:
    return [("verbas", lambda: verbas(c)), ("diárias", lambda: diarias(c)), ("gabinete", lambda: gabinete(c)),
            ("contratos do órgão", lambda: contratos_do_orgao(c)), ("licitações e contratações diretas", lambda: licitacoes(c)),
            ("contratos no PNCP", lambda: contratos_no_pncp(c)), ("concluir", lambda: concluir(c))]


# ---------------------------------------------------------------- contratos da API (amostras reais das fontes)

def _coletor():
    from coleta.estaduais.rr import Coletor

    return Coletor()


def _buscar_listagem(ctx):
    c = _coletor()
    lista = Lista(c, VERBAS_PAGINA)
    ano = lista.raiz[0][-1][1]
    mes = lista.pasta(ano)[0][-1][1]
    r = c.post(comum.AJAX, data={"action": "wpdf_load_folder_data", "folder_name": mes.rstrip("/").split("/")[-1], "folder_path": mes, "sid": lista.sid,
                                 "wpdf_nonce": lista.nonce}, timeout=20)
    trechos = re.findall(r'<li class="file_record".*?</li>', r.json()["inner_content"], re.S)[:4]
    return {"raiz": "".join(f'<li data-type="folder" data-name="{n}" data-path="{p}"></li>' for n, p in lista.raiz[0]), "pasta": "".join(trechos)}


def _conferir_listagem(registro):
    falhas = []
    if not comum.entradas(registro["raiz"])[0]:
        falhas.append("lista de arquivos sem pastas por ano")
    arquivos = comum.entradas(registro["pasta"])[1]
    if not arquivos:
        falhas.append("pasta mensal sem arquivos com link de download")
    falhas += [f"nome de arquivo fora do padrão 'Dep. Nome - Mês Ano': {a['nome']}" for a in arquivos if nome_do_arquivo(a["nome"]) is None]
    return falhas, []


def _buscar_verba(ctx):
    c = _coletor()
    lista = Lista(c, VERBAS_PAGINA)
    mes = lista.pasta(lista.raiz[0][-1][1])[0][-1][1]
    odt = next(a for a in lista.pasta(mes)[1] if a["tipo"] == "odt")
    return {"arquivo": odt["nome"], "linhas": linhas_odf(baixar(c, odt["url"]))}


def _conferir_verba(registro):
    falhas = []
    if nome_do_arquivo(registro["arquivo"]) is None:
        falhas.append("nome do ODT fora do padrão")
    if not parse_verba(registro["linhas"]):
        falhas.append("demonstrativo sem item de despesa com valor")
    todos = [lin for lin in registro["linhas"] if len(lin) >= 2 and re.fullmatch(r"\d\.\d+", lin[0].strip())]
    desconhecidos = [lin[0] for lin in todos if lin[0].strip() not in CATEGORIAS]
    return falhas, [f"item de despesa novo: {', '.join(desconhecidos)}"] if desconhecidos else []


def _indice_cabecalho(linhas):
    return next((i for i, lin in enumerate(linhas) if {"nome", "cargo", "destino"} <= {normalizar.sem_acento(c) for c in lin}), None)


def _buscar_diarias(ctx):
    c = _coletor()
    lista = Lista(c, DIARIAS_PAGINA)
    for _, _, caminho in reversed(meses_da_lista(lista)):
        for a in lista.pasta(caminho)[1]:
            if a["tipo"] in ("xlsx", "ods") and not re.search(r"sem efeito", a["nome"], re.I):
                linhas = linhas_planilha(baixar(c, a["url"]), a["tipo"])
                cab = _indice_cabecalho(linhas)
                if cab is None:
                    continue
                dep = [lin for lin in linhas[cab + 1:] if any(re.match(r"(?i)deputad", x) for x in lin)][:3]
                if dep:
                    return {"arquivo": a["nome"], "linhas": [*linhas[: cab + 1], *dep]}
    raise RuntimeError("nenhuma planilha de diárias com linha de deputado")


def _conferir_diarias(registro):
    falhas = []
    registros = registros_diarias(registro["linhas"])
    if not registros:
        falhas.append("planilha de diárias sem linha de deputado (cabeçalho NOME/CARGO/DESTINO mudou?)")
    for r in registros:
        if not periodo_para_datas(r["periodo"])[1]:
            falhas.append(f"período ilegível: {r['periodo']!r}")
        if r["valor"] is None:
            falhas.append("diária sem valor")
    return falhas, []


def _buscar_gabinete(ctx):
    c = _coletor()
    lista = Lista(c, GESTAO_PAGINA)
    for _, _, caminho in reversed(meses_da_lista(lista)):
        planilha = next((a for a in lista.pasta(caminho)[1] if a["tipo"] == "xlsx" and "servidores" in normalizar.sem_acento(a["nome"])), None)
        if planilha:
            linhas = linhas_xlsx(baixar(c, planilha["url"]))
            cab = next(i for i, lin in enumerate(linhas) if "Nome" in lin)
            gabinetes = {}
            for lin in linhas[cab + 1:]:
                if len(lin) > 6 and lin[6].startswith("GAB. DEP.") and lin[6] not in gabinetes and "-" in lin[5][:6]:
                    gabinetes[lin[6]] = lin
            outro = next(lin for lin in linhas[cab + 1:] if len(lin) > 6 and not lin[6].startswith("GAB."))
            return {"arquivo": planilha["nome"], "linhas": [*linhas[: cab + 1], *list(gabinetes.values())[:3], outro]}
    raise RuntimeError("gestão de pessoal sem planilha CONSULTA SERVIDORES")


def _conferir_gabinete(registro):
    cab = registro["linhas"][0] if registro["linhas"] and "Setor" in registro["linhas"][0] else next((lin for lin in registro["linhas"] if "Setor" in lin), None)
    if cab is None:
        return ["planilha de pessoal sem o cabeçalho (Matrícula, Nome, Setor...)"], []
    lista = [{"id": "x", "nome": lin[6][len("GAB. DEP. "):], "nomeCivil": lin[6][len("GAB. DEP. "):]} for lin in registro["linhas"]
             if len(lin) > 6 and lin[6].startswith("GAB. DEP.")]
    itens = servidores_do_gabinete(ligador_de_amostra(), registro["linhas"], lista)
    falhas = [] if itens else ["planilha de pessoal sem servidor em setor 'GAB. DEP. <nome>'"]
    for i in itens:
        falhas += campos_vazios(i, ("matricula", "nome", "cargo", "admissao"), "servidor de gabinete")
    return falhas, [] if any(i["simbolo"] for i in itens) else ["cargo de gabinete sem símbolo (FS-11...)"]


def _buscar_contratos(ctx):
    lista = Lista(_coletor(), CONTRATOS_PAGINA)
    for nome_ano, caminho_ano in reversed(lista.raiz[0]):
        for nome, caminho in reversed(lista.pasta(caminho_ano)[0]):
            arquivos = lista.pasta(caminho)[1]
            if contratos_da_pasta(nome, arquivos, CONTRATOS_PAGINA) and len(arquivos) > 2:
                return {"pasta": nome, "arquivos": arquivos}
    raise RuntimeError("nenhuma pasta de processo com contrato")


def _conferir_contratos(registro):
    itens = contratos_da_pasta(registro["pasta"], registro["arquivos"], CONTRATOS_PAGINA)
    if not itens:
        return ["pasta de processo sem arquivo 'CONTRATO NN-AAAA'"], []
    falhas = []
    for i in itens.values():
        falhas += campos_vazios(i, ("numero", "processo", "arquivos"), "contrato")
        if not any(a["nome"] == "Contrato" for a in i["arquivos"]):
            falhas.append("contrato sem o PDF do contrato")
    return falhas, [] if any(a["nome"].startswith("Publicação") for i in itens.values() for a in i["arquivos"]) else ["pasta sem PDF de publicação"]


def _buscar_licitacoes(ctx):
    c = _coletor()
    lista = Lista(c, LICITACOES_PAGINA)
    saida = {}
    for _, _, caminho in reversed(meses_da_lista(lista)):
        for a in lista.pasta(caminho)[1]:
            tipo = tipo_da_planilha(a["nome"])
            if tipo and tipo not in saida:
                linhas = linhas_xlsx(baixar(c, a["url"]))
                cab = next(i for i, lin in enumerate(linhas) if "objeto" in {normalizar.sem_acento(x) for x in lin})
                comcnpj = [lin for lin in linhas[cab + 1:] if CNPJ_NO_TEXTO.search(" ".join(lin))]
                resto = [lin for lin in linhas[cab + 1:] if lin not in comcnpj and len(lin) > 4 and lin[0].strip()]
                saida[tipo] = {"arquivo": a["nome"], "linhas": [*linhas[: cab + 1], *comcnpj[:1], *resto[:2]]}
        if len(saida) == len(TIPOS_LICITACAO):
            return saida
    raise RuntimeError("licitações sem planilha de licitação e de contratação direta")


def _conferir_licitacoes(registro):
    falhas = []
    for tipo in TIPOS_LICITACAO:
        itens = itens_licitacoes(registro[tipo]["linhas"], tipo, LICITACOES_PAGINA, 1)
        if not itens:
            falhas.append(f"planilha de {tipo} sem linha com objeto e processo (cabeçalho mudou?)")
        for i in itens.values():
            falhas += campos_vazios(i, ("processo", "modalidade", "objeto", "situacao"), tipo)
            if tipo == "contratacao_direta" and not i["procedimento"]:
                falhas.append("contratação direta sem número do procedimento")
        if itens and not any(i["data"] for i in itens.values()):
            falhas.append(f"{tipo}: nenhuma data legível")
    return falhas, []


def _buscar_pncp(ctx):
    c = _coletor()
    ano = c.hoje.year
    dados = pncp.pagina(c, "contratos", cnpjOrgao=CNPJ_ORGAO, dataInicial=f"{ano}0101", dataFinal=f"{ano}1231", pagina=1, tamanhoPagina=50)["data"]
    return {"contratos": [r for r in dados if r.get("tipoPessoa") == "PJ"][:2]}


def _conferir_pncp(registro):
    falhas = []
    if not pncp.itens_do_orgao(F_PNCP, registro["contratos"]):
        falhas.append("PNCP /contratos sem contrato do órgão no ano")
    for r in registro["contratos"]:
        falhas += campos_vazios(r, ("numeroControlePNCP", "numeroContratoEmpenho", "anoContrato", "objetoContrato", "valorGlobal", "niFornecedor",
                                          "nomeRazaoSocialFornecedor"), "contrato", vazios=(None, ""))
    return falhas, []


CONTRATOS_GASTOS = [
    {"nome": "estadual_rr_listagem", "fonte": VERBAS_PAGINA, "buscar": _buscar_listagem, "html": _conferir_listagem},
    {"nome": "estadual_rr_verba", "fonte": VERBAS_PAGINA, "buscar": _buscar_verba, "html": _conferir_verba},
    {"nome": "estadual_rr_diarias", "fonte": DIARIAS_PAGINA, "buscar": _buscar_diarias, "html": _conferir_diarias},
    {"nome": "estadual_rr_gabinete", "fonte": GESTAO_PAGINA, "buscar": _buscar_gabinete, "html": _conferir_gabinete},
    {"nome": "estadual_rr_contratos", "fonte": CONTRATOS_PAGINA, "buscar": _buscar_contratos, "html": _conferir_contratos},
    {"nome": "estadual_rr_licitacoes", "fonte": LICITACOES_PAGINA, "buscar": _buscar_licitacoes, "html": _conferir_licitacoes},
    {"nome": "estadual_rr_pncp", "fonte": f"{pncp.API}/contratos", "buscar": _buscar_pncp, "html": _conferir_pncp},
]
