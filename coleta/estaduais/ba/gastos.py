"""Assembleia da Bahia (ALBA), parte de gastos: verba indenizatória, contratos do órgão e regras da verba.

Porte de `scripts/coletar_estadual_ba.py`. A ALBA não publica remuneração, diárias, gabinete nem licitações em formato que o coletor antigo lia; nada disso
foi perdido no porte. Fontes: a planilha anual de verbas indenizatórias, a tabela HTML de contratos e a tabela HTML de normas da verba (PDFs, só links), todas
em `www.al.ba.gov.br` (host só responde a IP do Brasil: `brasil: true` no registro de fontes).

Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma). A de verba lê os deputados gravados pela etapa `deputados`:

- `verba`: planilha de cada ano desde 2023 (`Despesa` `tipo` "verba"; `categoria` como a fonte publica; `detalhes`: `processo`, `notaFiscal`, `ordem`). O ano
  corrente é relido todo dia; ano anterior já lido só na releitura completa.
- `contratos do órgão`: tabela de contratos desde 2023 (`Contrato` `tipo` "contrato"; sem CNPJ, o fornecedor é só o nome; `detalhes`: `modalidade`,
  `situacao`, `arquivos` [{url, nome, data}]), gravada por ano de início. Ano anterior ao passado já lido só é relido na releitura completa.
- `regras da verba`: normas da verba (`RegraRessarcimento`, só links), troca o registro todo.

`ColetaArquivo` (de `comum.py`) guarda o `coletadoEm` de `verbas_<ano>.json` e `orgao_<ano>.json`; é também o que diz que o ano foi lido.
"""

import io
import re
import zipfile
from urllib.parse import quote
from xml.etree import ElementTree

from coleta.base import PrazoEsgotado
from coleta.estaduais.ba import comum
from coleta.estaduais.ba.comum import (
    ANO_CONTRATOS, ANO_VERBA, CASA, CHAVE, CONTRATOS_PAGINA, REGRAS_PAGINA, SITE, TIMEOUT, TIMEOUT_ARQUIVO, VERBA_EXCEL, VERBA_PAGINA, decodificar, iso_data,
    limpar, sem_espacos)
from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.esquemas import Contrato, Despesa
from nucleo.esquemas.base import Registro

F_VERBAS = f"{CHAVE}.ba_verbas"
F_CONTRATOS = f"{CHAVE}.ba_contratos"
F_REGRAS = f"{CHAVE}.ba_verbas_regula"
FONTE_CONTRATO = "alba_ba_contrato"   # string de fonte do coletor antigo: entra nos ids `ctr_`, não pode mudar


class RegraRessarcimento(Registro):
    """`regras_ressarcimento.json`: normas da verba (links). O ano do arquivo vai em `ano_documento`."""

    ENTIDADE = "regra_ressarcimento"
    titulo: str | None = None
    ano_documento: int | None = None
    url_documento: str | None = None
    documentos: list[dict] = []


NS_XLSX = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _textos_xlsx(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    raiz = ElementTree.fromstring(z.read("xl/sharedStrings.xml"))
    return ["".join(t.text or "" for t in si.iter(f"{{{NS_XLSX['m']}}}t")) for si in raiz.findall("m:si", NS_XLSX)]


def xlsx_linhas(conteudo: bytes) -> list[dict]:
    """Primeira planilha como lista de linhas {coluna (A, B...): texto}, sem espaços nas pontas e sem células vazias."""
    z = zipfile.ZipFile(io.BytesIO(conteudo))
    textos = _textos_xlsx(z)
    linhas = []
    for row in ElementTree.fromstring(z.read("xl/worksheets/sheet1.xml")).iter(f"{{{NS_XLSX['m']}}}row"):
        celulas = {}
        for c in row.findall("m:c", NS_XLSX):
            v = c.find("m:v", NS_XLSX)
            if v is None or v.text is None:
                continue
            celulas[re.match(r"[A-Z]+", c.get("r")).group(0)] = textos[int(v.text)] if c.get("t") == "s" else v.text
        aparadas = {col: t.strip() for col, t in celulas.items() if t.strip()}
        if aparadas:
            linhas.append(aparadas)
    return linhas


def ids_unicos(chaves: list[str]) -> list[str]:
    """Um id por chave: a chave se é nova; "chave#2", "chave#3"... se já saiu (a fonte repete linhas idênticas e as duas valem)."""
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


# ---------------------------------------------------------------- verba indenizatória (planilha anual)

def itens_verba(linhas: list[dict], ligar, ano: int) -> tuple[list[dict], set]:
    """Linhas da planilha (cabeçalho "DEPUTADO (A)" em alguma coluna) viram itens no formato do `verbas_<ano>.json` antigo; devolve também nomes sem par.
    `ligar(nomes)` devolve {nome: id do deputado}."""
    cab = next((linha for linha in linhas if "DEPUTADO (A)" in linha.values()), None)
    if not cab:
        return [], set()
    col = {v: k for k, v in cab.items()}
    dados = linhas[linhas.index(cab) + 1:]
    nomes = {sem_espacos(linha.get(col["DEPUTADO (A)"], "")) for linha in dados} - {""}
    ligacao = ligar(sorted(nomes))
    itens, sem_par = [], set()
    for linha in dados:
        nome = sem_espacos(linha.get(col["DEPUTADO (A)"], ""))
        pid = ligacao.get(nome)
        if not pid:
            if nome:
                sem_par.add(nome)
            continue
        quando = comum.data_serial(linha.get(col.get("DATA")))
        itens.append({"idDeputado": pid, "mes": quando.month if quando else None, "categoria": sem_espacos(linha.get(col["CATEGORIA"], "")) or None,
                      "fornecedor": None, "cnpj": None, "valor": normalizar.valor_br(linha.get(col["VALOR (R$)"])),
                      "processo": linha.get(col["N° PROCESSO"]) if "N° PROCESSO" in col else None,
                      "notaFiscal": linha.get(col["N° NF"]) if "N° NF" in col else None,
                      "fonte": f"{VERBA_PAGINA}?ano={ano}&deputado={pid}" + (f"&mes={quando.month}" if quando else "")})
    return itens, sem_par


def despesas_verba(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens no formato do `verbas_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = ["|".join(str(i.get(k)) for k in ("idDeputado", "mes", "categoria", "processo", "notaFiscal", "valor")) for i in itens]
    saida = []
    for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True)):
        detalhes = {"ordem": ordem, **{k: i[k] for k in ("processo", "notaFiscal") if i.get(k) is not None}}
        saida.append(Despesa(fonte_id=F_VERBAS, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="verba", parlamentar=i["idDeputado"], ano=ano,
                             mes=i.get("mes"), valor=i.get("valor"), categoria=i.get("categoria"), detalhes=detalhes))
    return saida


def item_verba(r: dict) -> dict:
    """`Despesa` gravada (dict do armazém) como item do `verbas_<ano>.json`."""
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "categoria": r.get("categoria"), "fornecedor": None, "cnpj": None, "valor": r.get("valor"),
            "processo": d.get("processo"), "notaFiscal": d.get("notaFiscal"), "fonte": r.get("url")}


# ---------------------------------------------------------------- contratos do órgão

def contratos_da_pagina(html: str) -> dict:
    """{id na fonte: item} dos contratos da tabela, no formato do `orgao_<ano>.json` antigo; sem CNPJ, o fornecedor é só o nome."""
    itens = {}
    for tr in re.findall(r'<tr class="table-itens[^"]*">(.*?)</tr>', html, re.S):
        link = re.search(r'href="(/transparencia/contratos-convenios/detalhar/(\d+))"', tr)
        celulas = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if not link or len(celulas) < 8:
            continue
        numero = limpar(celulas[0])
        inicio = iso_data(limpar(celulas[1]))
        if not numero or not inicio:
            continue
        arquivos = [{"url": f"{SITE}{u}" if u.startswith("/") else u, "nome": nome, "data": None}
                    for nome, c in (("Aditivos", celulas[6]), ("Anexo", celulas[7])) for u in re.findall(r'href="([^"#][^"]*)"', c)]
        fornecedor = limpar(celulas[2]) or None
        itens[link.group(2)] = {
            "tipo": "contrato", "idFonte": link.group(2), "numero": numero, "fornecedor": fornecedor, "nomeChave": normalizar.nome_chave(fornecedor), "cnpj": None,
            "objeto": None, "inicio": inicio, "fim": None, "valor": normalizar.valor_br(limpar(celulas[5])), "arquivos": arquivos, "fonte": f"{SITE}{link.group(1)}",
            "modalidade": limpar(celulas[3]) or None, "situacao": limpar(celulas[4]) or None}
    return itens


def contrato(item: dict) -> Contrato:
    """Item do `orgao_<ano>.json` antigo como `Contrato`."""
    detalhes = {k: item[k] for k in ("modalidade", "situacao") if item.get(k) is not None}
    if item.get("arquivos"):
        detalhes["arquivos"] = item["arquivos"]
    return Contrato(fonte_id=F_CONTRATOS, id_fonte=str(item["idFonte"]), url=item.get("fonte"), orgao=CASA, tipo="contrato", numero=item.get("numero"),
                    objeto=item.get("objeto"), fornecedor=item.get("fornecedor"), valor=item.get("valor"), inicio=item.get("inicio"), fim=item.get("fim"),
                    ano=int(item["inicio"][:4]), detalhes=detalhes)


def item_contrato(r: dict) -> tuple[str, dict]:
    """`Contrato` gravado (dict do armazém) como (id `ctr_`, item) do `orgao_<ano>.json`."""
    d = r.get("detalhes") or {}
    nome = r.get("fornecedor")
    item = {"tipo": "contrato", "idFonte": r["id_fonte"], "numero": r.get("numero"), "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome), "cnpj": None,
            "objeto": r.get("objeto"), "inicio": r.get("inicio"), "fim": r.get("fim"), "valor": r.get("valor"),
            "arquivos": [{"url": a.get("url"), "nome": a.get("nome"), "data": a.get("data")} for a in d.get("arquivos") or []], "fonte": r.get("url"),
            "modalidade": d.get("modalidade"), "situacao": d.get("situacao")}
    return ids_.gerar_id("ctr", FONTE_CONTRATO, r["id_fonte"]), item


# ---------------------------------------------------------------- regras da verba (PDFs como link)

def normas_da_verba(html: str) -> list[dict]:
    normas = []
    for tr in re.findall(r'<tr class="table-itens[^"]*">(.*?)</tr>', html, re.S):
        titulo = re.search(r"<strong>(.*?)</strong>", tr, re.S)
        pdf = re.search(r'href="(/fserver/[^"]+\.pdf)"', tr)
        ano = re.match(r"\s*(\d{4})\s*-", limpar(titulo.group(1))) if titulo else None
        if titulo and pdf and ano:
            normas.append({"titulo": limpar(titulo.group(1)), "url": SITE + quote(pdf.group(1), safe=":/%"), "ano": int(ano.group(1)), "atualizadoEm": None})
    return normas


def regra(r: dict) -> RegraRessarcimento:
    """`regras_ressarcimento.json` antigo como `RegraRessarcimento`."""
    return RegraRessarcimento(fonte_id=F_REGRAS, id_fonte="verba", url=r.get("fonte") or REGRAS_PAGINA, titulo=r.get("titulo"), ano_documento=r.get("ano"),
                              url_documento=r.get("url"), documentos=r.get("documentos") or [])


def item_regra(r: dict) -> dict:
    return {"url": r.get("url_documento"), "ano": r.get("ano_documento"), "titulo": r.get("titulo"), "fonte": r.get("url"),
            "documentos": [{"titulo": x.get("titulo"), "url": x.get("url"), "ano": x.get("ano"), "atualizadoEm": x.get("atualizadoEm")}
                           for x in r.get("documentos") or []]}


# ---------------------------------------------------------------- coletor

class Gastos:
    """Etapas de gastos da ALBA; misturada em `Coletor` (que fornece `self.baixar`, `self.gravar`, `self.ligar`... e `_deputados` da parte legislativa)."""

    def etapas_gastos(self) -> list:
        return [("verba", self.coletar_verba), ("contratos do órgão", self.coletar_contratos), ("regras da verba", self.coletar_regras)]

    def _lido(self, arquivo: str, ano: int) -> bool:
        return any(r["arquivo"] == arquivo for r in self.armazem.ler(CHAVE, "coleta_arquivo", ano))

    def coletar_verba(self) -> None:
        deputados = self._deputados()
        hoje = self.hoje

        def ligar(nomes):
            return self.ligar(nomes, deputados, uf=comum.UF)

        for ano in range(ANO_VERBA, hoje.year + 1):
            if ano < hoje.year - (1 if self.completa else 0) and self._lido("verbas", ano):
                continue
            linhas = xlsx_linhas(self.baixar(VERBA_EXCEL, params={"ano": ano}, timeout=TIMEOUT_ARQUIVO))
            itens, sem_par = itens_verba(linhas, ligar, ano)
            if itens or ano == hoje.year:
                self.substituir("despesa", ano, despesas_verba(itens, ano))
                self.gravar([comum.coleta_arquivo(F_VERBAS, "verbas", ano, hoje)])
            print(f"BA: verbas {ano}: {len(itens)} lançamentos")
            if sem_par:
                self.avisar(f"BA: verba {ano} sem deputado atual ({len(sem_par)}): {sorted(sem_par)[:10]}")

    def coletar_contratos(self) -> None:
        hoje = self.hoje
        itens: dict = {}
        for pagina in range(0, 20):
            params = {"dataInicio": f"{ANO_CONTRATOS}-01-01", "dataFim": f"{hoje.year}-12-31", "page": pagina, "size": 200}
            novos = {k: v for k, v in contratos_da_pagina(decodificar(self.baixar(CONTRATOS_PAGINA, params=params, timeout=TIMEOUT))).items() if k not in itens}
            if not novos:
                break
            itens |= novos
        if not itens:
            raise RuntimeError("página de contratos sem linhas; mantém os arquivos anteriores")
        por_ano: dict[int, list] = {}
        for i in itens.values():
            por_ano.setdefault(int(i["inicio"][:4]), []).append(i)
        for ano, grupo in sorted(por_ano.items()):
            if ano < hoje.year - 1 and not self.completa and self._lido("contratos", ano):
                continue
            self.substituir("contrato", ano, [contrato(i) for i in grupo])
            self.gravar([comum.coleta_arquivo(F_CONTRATOS, "contratos", ano, hoje)])
        print(f"BA: contratos do órgão: {len(itens)} em {len(por_ano)} anos")

    def coletar_regras(self) -> None:
        normas = normas_da_verba(decodificar(self.baixar(REGRAS_PAGINA, timeout=TIMEOUT)))
        if not normas:
            raise RuntimeError("nenhuma norma da verba na página; mantém o arquivo anterior")
        nova = max(normas, key=lambda n: n["ano"])
        self.substituir("regra_ressarcimento", None, [regra({"url": nova["url"], "ano": nova["ano"], "titulo": nova["titulo"], "fonte": REGRAS_PAGINA,
                                                              "documentos": normas})])
        print(f"BA: regras da verba: {len(normas)} normas")


# ---------------------------------------------------------------- contratos (amostras reduzidas das respostas reais)

def conferir_verba(registro):
    nomes = {sem_espacos(linha.get("F", "")) for linha in registro["linhas"][3:]}
    itens, _ = itens_verba(registro["linhas"], lambda ns: {n: "x" for n in ns if n in nomes}, 2026)
    if not itens:
        return ["planilha de verba sem lançamentos reconhecidos"], []
    return ["lançamento sem valor, mês ou categoria" for i in itens if i["valor"] is None or not i["mes"] or not i["categoria"]], []


def conferir_contratos(registro):
    itens = contratos_da_pagina(registro["html"])
    if not itens:
        return ["tabela de contratos sem linhas reconhecidas"], []
    falhas = []
    for i in itens.values():
        falhas += comum.campos_vazios(i, ("numero", "fornecedor", "inicio", "valor", "fonte"), "contrato")
    return falhas, []


def conferir_regras(registro):
    normas = normas_da_verba(registro["html"])
    if not normas or not all(n["url"].endswith(".pdf") for n in normas):
        return ["tabela de normas da verba sem PDF"], []
    return [], []


CONTRATOS_GASTOS = [
    {"nome": "estadual_ba_verba", "fonte": VERBA_PAGINA, "buscar": None, "usados": [], "html": conferir_verba},
    {"nome": "estadual_ba_contratos", "fonte": CONTRATOS_PAGINA, "buscar": None, "usados": [], "html": conferir_contratos},
    {"nome": "estadual_ba_regras", "fonte": REGRAS_PAGINA, "buscar": None, "usados": [], "html": conferir_regras},
]
