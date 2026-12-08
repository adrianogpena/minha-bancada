"""Parte de gastos da Assembleia do Pará (ALEPA): verba indenizatória, verba de gabinete, diárias, servidores de gabinete, remuneração, contratos e licitações.

Porte das funções de gastos de `scripts/coletar_estadual_pa.py`. Fontes (todas abertas): dashboards DevExpress em `alepa.quartertec.com.br` (verba
indenizatória `dashboard57`, diárias `dashboard58`, contratos `dashboard52` e licitações `dashboard59`, lidos pela API GET /api/dashboard/data) e o
SIGEP (`sigep.alepa.pa.gov.br/transp`: total mensal da verba de gabinete, CSV de pessoal e folha dos deputados).

Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma):

- `verba e gabinete`: por ano (o encerrado só na coleta completa), a grade da verba indenizatória inteira e, mês a mês, o total da verba de gabinete; mês de
  gabinete já lido só volta nos MESES_RECENTES ou quando falta. `Despesa` tipo `verba` (`parlamentar` = id do deputado ligado, `data`, `categoria` = a conta da
  fonte; `detalhes`: `descricao`, `ordem`) e tipo `gabinete` (`categoria` "Verba de gabinete (pessoal)"; `detalhes`: `assessores`, `ordem`). A `ordem` é a posição no
  `verbas_<ano>.json` antigo (verbas primeiro, depois gabinete). `id_fonte` = `verba|<deputado>|<data>|<conta>|<descrição>|<valor>` e `gabinete|<deputado>|<mês>`.
- `diárias`: grade do ano inteiro (ano encerrado só na coleta completa). `Despesa` tipo `diaria` (`categoria` = a conta; `detalhes`: `motivo`, `destino`, `ordem`).
- `servidores de gabinete`: o CSV de pessoal do SIGEP inteiro; só ativo lotado em "GAB. DEP. <nome>" que liga a um deputado. `Servidor` (`id_fonte` = matrícula;
  `gabinete_de` = id do deputado; `cargo` = o símbolo do cargo, como `simbolo` do arquivo antigo). O id `srv_` se refaz com `FONTE_ID`_sigep e a matrícula.
- `remuneração`: folha de cada deputado no SIGEP, de PRIMEIRO_MES_REMUNERACAO ao último mês publicado. Mês já lido só volta nos MESES_RECENTES (contados do último
  publicado); ano encerrado não é relido. `Despesa` tipo `remuneracao` (`valor` = bruto; `detalhes`: `liquido`, `componentes`, `ordem`). O `ColetaArquivo`
  `remuneracao` do ano guarda em `detalhes` os `meses` lidos ({AAAA-MM: dia}) e as `buscas` (termo de busca que deu certo por deputado).
- `contratos e licitações`: as duas grades inteiras. `Contrato` tipo `contrato` (dashboard52; `detalhes`: `modalidade`, `numeroModalidade`, `situacao`), tipo `ata`
  (registro de preços do dashboard59, mesmos `detalhes`; era `ata_registro`), tipo `licitacao` e tipo `dispensa` (era `contratacao_direta`; `valor` = o estimado;
  `detalhes`: `modalidade`, `situacao`, `parRepetido`). Os ids `ctr_` e `lic_` se refazem com `FONTE_ID` e o tipo antigo e o `idFonte` do arquivo antigo.

`ColetaArquivo` guarda o `coletadoEm` de `verbas_<ano>`, `diarias_<ano>`, `remuneracao_<ano>`, `orgao_<ano>`, `licitacoes_<ano>` e `gabinete.json`.
"""

import csv
import io
import json
import re
from datetime import date
from html import unescape

from coleta.base import meses_recentes
from coleta.estaduais.pa import comum
from coleta.estaduais.pa.comum import (
    CASA, CHAVE, CONTRATOS_PAGINA, DASHBOARD_URL, DIARIAS_PAGINA, FONTE_ID, GABINETE_PAGINA, LICITACOES_PAGINA, MESES_RECENTES, SIGEP, UF, VERBA_PAGINA)
from coleta.estaduais.pa.legislativo import _amostra, _gravando
from nucleo import ids, normalizar
from nucleo.esquemas import Contrato, Despesa, Servidor

F_VERBA = f"{CHAVE}.pa_quartertec"
F_DIARIAS = f"{CHAVE}.pa_quartertec_diarias"
F_GABINETE = f"{CHAVE}.pa_sigep"
F_PESSOAL = f"{CHAVE}.pa_sigep_pessoal"
F_REMUNERACAO = f"{CHAVE}.pa_sigep_servidores"
F_CONTRATOS = f"{CHAVE}.pa_contratos"
F_LICITACOES = f"{CHAVE}.pa_licitacoes"

GABINETE_URL = f"{SIGEP}/frame_verbagabinete.php"
PESSOAL_PAGINA = f"{SIGEP}/frame_relacaopessoal.php"
GABINETE_CSV_URL = f"{SIGEP}/downloadcsvpessoal.php"
SERVIDORES_URL = SERVIDORES_PAGINA = f"{SIGEP}/frame_servidores.php"
SIGEP_BASE = f"{SIGEP}/"
SIGEP_HOST = "https://sigep.alepa.pa.gov.br"
DASHBOARD_VERBA, DASHBOARD_DIARIAS = "dashboard57", "dashboard58"
DASHBOARD_CONTRATOS, DASHBOARD_LICITACOES = ("dashboard52", "gridDashboardItem1"), ("dashboard59", "gridDashboardItem2")
PARAMETROS = [{"name": "CPF_Deputados", "value": "7BD68C11-DC21-4571-8EF6-AAB6E15355EF", "type": "System.String", "allowMultiselect": True, "selectAll": True}]
LOTACAO_GABINETE = re.compile(r"^\s*\d*\s*-?\s*GAB\.?\s*DEP\.?\s+(.+)$", re.I)
CATEGORIA_GABINETE = "Verba de gabinete (pessoal)"
PRIMEIRO_MES_REMUNERACAO = (2026, 1)
PAGINAS_BUSCA = 3
MAX_TERMOS = 4
TITULOS_BUSCA = {"dr", "dra", "deleg", "delegado", "delegada", "coronel", "prof", "profa", "dep", "deputado", "deputada", "filho", "junior", "neto"}
PAR_REPETIDO_EMPRESAS = 10   # a partir de quantas empresas a mesma data com o mesmo valor é erro da grade
MODALIDADES_DIRETAS = ("Dispensa", "Inexigibilidade")
TIPO_CONTRATO_NOVO = {"contrato": "contrato", "ata_registro": "ata"}
TIPO_CONTRATO_ANTIGO = {novo: antigo for antigo, novo in TIPO_CONTRATO_NOVO.items()}
TIPOS_ORGAO = ("contrato", "ata")
TIPOS_LICITACAO = ("licitacao", "dispensa")


def ids_unicos(chaves: list[str]) -> list[str]:
    """Um id por chave: a chave se é nova; "chave#2", "chave#3"... se já saiu (a fonte repete linhas e as duas valem)."""
    vistos, saida = set(), []
    for chave in chaves:
        id_fonte, n = chave, 1
        while id_fonte in vistos:
            n += 1
            id_fonte = f"{chave}#{n}"
        vistos.add(id_fonte)
        saida.append(id_fonte)
    return saida


# ---------------------------------------------------------------- dashboards DevExpress

def consulta_dashboard(c, dashboard: str, ano: int) -> dict:
    filtro = {"Filter": [{"dimensions": [{"@ItemType": "Dimension", "@DataMember": "Ano", "@DefaultId": "DataItem0",
                                          "NumericFormat": {"@FormatType": "General"}, "@SortOrder": "Descending"}], "values": [[ano]]}]}
    dados = c.json(DASHBOARD_URL, params={"dashboardId": dashboard, "parameters": json.dumps(PARAMETROS, separators=(",", ":")),
                                          "itemId": "gridDashboardItem2", "query": json.dumps(filtro, separators=(",", ":"))}, timeout=60)
    return dados["ItemData"]["DataStorageDTO"]


def linhas_dashboard(dto: dict) -> list[dict]:
    """Decodifica a grade (Data NL, Deputado, Classificação, Descrição, Valor)."""
    mapas = dto["EncodeMaps"]
    linhas = []
    for fatia in dto["Slices"]:
        chaves = fatia["KeyIds"]
        for chave, valores in fatia["Data"].items():
            indices = json.loads(chave)
            r = {k: mapas[k][i] for k, i in zip(chaves, indices, strict=False)}
            linhas.append({"data": normalizar.data_iso(r.get("DataItem1")) or "", "deputado": r.get("DataItem0"), "conta": r.get("DataItem5"),
                           "descricao": r.get("DataItem2"), "valor": normalizar.valor_br(valores.get("0"))})
    return sorted(linhas, key=lambda lin: (lin["data"], lin["deputado"] or "", lin["descricao"] or ""))


def recortar_dto(dto: dict, n: int = 2) -> dict:
    """Guarda só n células da grade, com os mapas de código reduzidos ao que elas usam."""
    fatia = dto["Slices"][0]
    chaves = list(fatia["Data"])[:n]
    novos = {k: [] for k in fatia["KeyIds"]}
    dados = {}
    for chave in chaves:
        indices = []
        for k, i in zip(fatia["KeyIds"], json.loads(chave), strict=False):
            valor = dto["EncodeMaps"][k][i]
            if valor not in novos[k]:
                novos[k].append(valor)
            indices.append(novos[k].index(valor))
        dados[json.dumps(indices, separators=(",", ":"))] = fatia["Data"][chave]
    return {"EncodeMaps": novos, "Slices": [{"KeyIds": fatia["KeyIds"], "ValueIds": fatia["ValueIds"], "Data": dados}]}


def itens_verba(linhas: list[dict], ids_deputado: dict, ano: int) -> list[dict]:
    itens = []
    for lin in linhas:
        if lin["deputado"] not in ids_deputado or not lin["data"]:
            continue
        itens.append({"idDeputado": ids_deputado[lin["deputado"]], "mes": int(lin["data"][5:7]), "categoria": lin["conta"], "fornecedor": None, "cnpj": None,
                      "valor": lin["valor"], "data": lin["data"], "descricao": lin["descricao"], "fonte": VERBA_PAGINA})
    return [i for i in itens if i["data"].startswith(str(ano))]


def itens_diarias(linhas: list[dict], ids_deputado: dict, ano: int) -> list[dict]:
    itens = []
    for lin in linhas:
        if lin["deputado"] not in ids_deputado or not lin["data"] or not lin["data"].startswith(str(ano)):
            continue
        itens.append({"idDeputado": ids_deputado[lin["deputado"]], "data": lin["data"], "destino": None, "motivo": lin["descricao"], "valor": lin["valor"],
                      "categoria": lin["conta"], "fonte": DIARIAS_PAGINA})
    return itens


# ---------------------------------------------------------------- verba de gabinete (SIGEP)

def parse_gabinetes(html: str) -> list[dict]:
    """[{gabinete, referencia, assessores, total}] da tabela mensal; gabinete sem o prefixo "GAB. DEP."."""
    itens = []
    for linha in re.findall(r"<tr>\s*<td>\s*GAB\..*?</tr>", html, re.S):
        celulas = [comum.limpar(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", linha, re.S)]
        if len(celulas) < 4:
            continue
        nome = re.sub(r"^GAB\.\s*(DEP\.?)?\s*", "", celulas[0])
        itens.append({"gabinete": nome, "referencia": celulas[1], "assessores": int(celulas[2]) if celulas[2].isdigit() else None,
                      "total": normalizar.valor_br(celulas[3])})
    return itens


def itens_gabinete(gabinetes: list[dict], ids_deputado: dict, mes: int) -> list[dict]:
    itens = []
    for g in gabinetes:
        if g["gabinete"] not in ids_deputado or g["total"] is None:
            continue
        itens.append({"idDeputado": ids_deputado[g["gabinete"]], "mes": mes, "categoria": CATEGORIA_GABINETE, "fornecedor": None, "cnpj": None,
                      "valor": g["total"], "assessores": g["assessores"], "fonte": GABINETE_PAGINA})
    return itens


def consulta_gabinete(c, ano: int, mes: int) -> str:
    return c.post(GABINETE_URL, data={"anoref": f"{ano % 100:02d}", "mes": f"{mes:02d}"}, timeout=60).text


def despesas_verba(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens no formato do `verbas_<ano>.json` antigo (verbas da grade e, com `assessores`, verba de gabinete), na ordem do arquivo, como `Despesa`."""
    chaves = [f"gabinete|{i['idDeputado']}|{i['mes']}" if "assessores" in i
              else "|".join(["verba", *(str(i.get(k)) for k in ("idDeputado", "data", "categoria", "descricao", "valor"))]) for i in itens]
    saida = []
    for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True)):
        if "assessores" in i:
            saida.append(Despesa(fonte_id=F_GABINETE, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="gabinete", parlamentar=i["idDeputado"], ano=ano,
                                 mes=i.get("mes"), valor=i.get("valor"), categoria=i.get("categoria"), detalhes={"assessores": i["assessores"], "ordem": ordem}))
        else:
            saida.append(Despesa(fonte_id=F_VERBA, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="verba", parlamentar=i["idDeputado"], ano=ano,
                                 mes=i.get("mes"), data=i.get("data"), valor=i.get("valor"), categoria=i.get("categoria"),
                                 detalhes={"descricao": i.get("descricao"), "ordem": ordem}))
    return saida


def item_verba(r: dict) -> dict:
    """`Despesa` verba ou gabinete gravada (dict do armazém) como item do `verbas_<ano>.json`."""
    d = r.get("detalhes") or {}
    base = {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "categoria": r.get("categoria"), "fornecedor": None, "cnpj": None, "valor": r.get("valor"),
            "fonte": r.get("url")}
    if r["tipo"] == "gabinete":
        return {**base, "assessores": d.get("assessores")}
    return {**base, "data": r.get("data"), "descricao": d.get("descricao")}


def despesas_diarias(itens: list[dict], ano: int) -> list[Despesa]:
    chaves = ["|".join(["diaria", *(str(i.get(k)) for k in ("idDeputado", "data", "categoria", "motivo", "valor"))]) for i in itens]
    saida = []
    for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True)):
        saida.append(Despesa(fonte_id=F_DIARIAS, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="diaria", parlamentar=i["idDeputado"], ano=ano,
                             mes=int(i["data"][5:7]) if i.get("data") else None, data=i.get("data"), valor=i.get("valor"), categoria=i.get("categoria"),
                             detalhes={"motivo": i.get("motivo"), "destino": i.get("destino"), "ordem": ordem}))
    return saida


def item_diaria(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "data": r.get("data"), "destino": d.get("destino"), "motivo": d.get("motivo"), "valor": r.get("valor"),
            "categoria": r.get("categoria"), "fonte": r.get("url")}


# ---------------------------------------------------------------- pessoal do gabinete e remuneração (SIGEP)

def texto_resposta(r) -> str:
    """Corpo em UTF-8 (o SIGEP não informa o charset das páginas e o `requests` erra a detecção)."""
    return r.content.decode("utf-8-sig", errors="replace")


def pedir(c, metodo: str, url: str, **kw) -> str:
    return texto_resposta(getattr(c, metodo.lower())(url, timeout=60, **kw))


def parse_pessoal_csv(texto: str) -> list[dict]:
    """[{matricula, nome, cargo, classificacao, lotacao, situacao}] do CSV `downloadcsvpessoal.php` (Matricula;Nome;Admissao;Exoneracao;
    Cargo/Funcao;Classificacao;Lotacao;Situacao). Datas de admissão e exoneração não são lidas."""
    linhas = csv.reader(io.StringIO(texto), delimiter=";")
    cabecalho = next(linhas, [])
    posicao = {normalizar.sem_acento(c).lower().strip(): i for i, c in enumerate(cabecalho)}
    faltam = [c for c in ("matricula", "nome", "cargo/funcao", "lotacao", "situacao") if c not in posicao]
    if faltam:
        raise RuntimeError(f"CSV de pessoal sem as colunas {', '.join(faltam)}")

    def campo(linha, nome):
        i = posicao.get(nome)
        return comum.compactar(linha[i]) if i is not None and i < len(linha) else None

    return [{"matricula": campo(lin, "matricula"), "nome": campo(lin, "nome"), "cargo": campo(lin, "cargo/funcao"), "classificacao": campo(lin, "classificacao"),
             "lotacao": campo(lin, "lotacao"), "situacao": campo(lin, "situacao")} for lin in linhas if lin]


def simbolo_do_cargo(cargo: str | None) -> str | None:
    """"FUNCAO PUB. APOIO LEGISLATIVO FPAL-04" -> "FPAL-04"; sem símbolo no fim, o cargo inteiro."""
    m = re.search(r"([A-Z]+-[\d.]+)$", cargo or "")
    return m.group(1) if m else cargo


def servidores_do_gabinete(c, linhas: list[dict], deputados: list[dict]) -> list[dict]:
    """Servidores ativos lotados em "<código> - GAB. DEP. <nome>". O gabinete só vale se a lotação liga a um único deputado (`ligar`);
    gabinete de ex-deputado, liderança e diretoria ficam de fora. Sem valores nem datas: o id sai da matrícula que a fonte publica."""
    gabinete = {}
    for lin in linhas:
        m = LOTACAO_GABINETE.match(lin["lotacao"] or "")
        if m and m.group(1).strip():
            gabinete[lin["lotacao"]] = m.group(1).strip()
    ligados = c.ligar(sorted(set(gabinete.values())), deputados)
    itens = {}
    for lin in linhas:
        id_dep = ligados.get(gabinete.get(lin["lotacao"]))
        if not id_dep or not lin["matricula"] or not lin["nome"] or (lin["situacao"] or "").lower() != "ativo":
            continue
        iid = ids.gerar_id("srv", f"{FONTE_ID}_sigep", lin["matricula"])
        itens[iid] = {"id": iid, "idDeputado": id_dep, "matricula": lin["matricula"], "nome": lin["nome"],
                      "simbolo": simbolo_do_cargo(lin["cargo"]) or lin["classificacao"]}
    return sorted(itens.values(), key=ordem_gabinete)


def ordem_gabinete(i: dict) -> tuple:
    return (i["idDeputado"], i["simbolo"] or "", i["nome"], i["matricula"])


def servidor(item: dict) -> Servidor:
    """Item do `gabinete.json` antigo como `Servidor`."""
    return Servidor(fonte_id=F_PESSOAL, id_fonte=str(item["matricula"]), url=PESSOAL_PAGINA, orgao=CASA, matricula=str(item["matricula"]), nome=item["nome"],
                    cargo=item.get("simbolo"), gabinete_de=str(item["idDeputado"]))


def item_servidor(r: dict) -> dict:
    """`Servidor` gravado (dict do armazém) como item do `gabinete.json`."""
    return {"id": ids.gerar_id("srv", f"{FONTE_ID}_sigep", r["id_fonte"]), "idDeputado": r["gabinete_de"], "matricula": r["id_fonte"], "nome": r["nome"],
            "simbolo": r.get("cargo")}


def ultimo_mes_publicado(html: str) -> tuple[int, int]:
    """(ano, mês) que a tela de servidores oferece primeiro: o mais recente com folha publicada."""
    ano = re.search(r'<select[^>]*name="anoref".*?<option value="(\d\d)"', html, re.S)
    mes = re.search(r'<select[^>]*name="mes".*?<option value="(\d\d)"', html, re.S)
    if not ano or not mes:
        raise RuntimeError("tela de servidores sem os filtros de ano e mês")
    return 2000 + int(ano.group(1)), int(mes.group(1))


def parse_servidores(html: str) -> tuple[list[dict], list[str]]:
    """([{matricula, nome, cargo, lotacao, detalhe}], links das outras páginas do resultado). Os links levam tokens da sessão: usar como vieram."""
    linhas = []
    padrao = r'<td>\s*(\d+)\s*</td>\s*<td>\s*<a href="(detalhecc\.php[^"]+)">(.*?)</a>\s*</td>\s*<td>(.*?)</td>\s*<td>(.*?)</td>'
    for matricula, href, nome, cargo, lotacao in re.findall(padrao, html, re.S):
        linhas.append({"matricula": matricula, "nome": comum.limpar(nome), "cargo": comum.limpar(cargo), "lotacao": comum.limpar(lotacao), "detalhe": unescape(href)})
    paginas = [unescape(h) for h in re.findall(r"<a href='(/transp/frame_servidores\.php\?[^']*pg=\d+)'", html)]
    return linhas, list(dict.fromkeys(paginas))


def parse_detalhe(html: str) -> dict:
    """{ano, mes, valores:{rótulo sem acento em minúsculas: valor}} da folha de um servidor (CPF mascarado e demais dados pessoais não são lidos)."""
    periodo = re.search(r"Rendimentos,\s*([^/<\s]+)\s*/\s*(\d{4})", html)
    valores = {}
    for rotulo, valor in re.findall(r"<td[^>]*>([^<]*[A-Za-z][^<]*)</td>\s*<td[^>]*>&nbsp;</td>\s*<td[^>]*>\s*(R\$[^<]*)</td>", html):
        valores[normalizar.sem_acento(comum.limpar(rotulo)).lower()] = normalizar.valor_br(comum.limpar(valor))
    mes = normalizar.MESES.get(normalizar.sem_acento(periodo.group(1)).lower()) if periodo else None
    return {"ano": int(periodo.group(2)) if periodo else None, "mes": mes, "valores": valores}


def componentes_remuneracao(valores: dict) -> dict:
    rotulos = (("remuneracao", "Remuneração"), ("ferias", "Férias"), ("adiantamento de 13o", "Adiantamento de 13º"), ("pecunia", "Pecúnia"),
               ("descontos", "Descontos"), ("redutor cosntitucional", "Redutor Constitucional"), ("redutor constitucional", "Redutor Constitucional"))
    saida = {}
    for chave, rotulo in rotulos:
        if valores.get(chave):
            saida[rotulo] = valores[chave]
    return saida


def com_nome_civil_tse(c, deputados: list[dict]) -> list[dict]:
    """A folha traz o nome civil, que a ficha da Assembleia nem sempre dá certo ("Maria do Carmo Maria Martins"): o nome do TSE
    (eleito de 2022 que `identidades.eleito_do_tse` acha pelo nome de urna) vale primeiro."""
    from nucleo import identidades   # aqui dentro: o módulo é carregado só quando um coletor liga nomes

    eleitos = [{"urna": e["nome"], "nome": e["nomeCivil"]} for e in c.deputados_do_tse(UF) if e.get("nomeCivil")]
    saida = []
    for d in deputados:
        e = identidades.eleito_do_tse(UF, d["nome"], eleitos) if eleitos else None
        saida.append({**d, "nomeCivil": e["nome"]} if e else d)
    return saida


def termos_de_busca(d: dict) -> list[str]:
    """Textos para o filtro de nome (sem acento, o banco da fonte não casa acento): nome civil, nome parlamentar e, por fim, as palavras do nome."""
    inteiros = [normalizar.sem_acento(n).upper() for n in (d.get("nomeCivil"), d.get("nome")) if n]
    palavras = sorted({p for n in inteiros for p in n.split() if len(p) >= 4 and p.lower() not in TITULOS_BUSCA}, key=lambda p: (-len(p), p))
    return list(dict.fromkeys(inteiros + palavras))[:MAX_TERMOS]


def buscar_do_cargo(c, ano: int, mes: int, termo: str, amostra: dict | None = None) -> list[dict]:
    """Linhas de cargo DEPUTADO ESTADUAL que o filtro de nome devolve (segue as páginas do resultado, no máximo PAGINAS_BUSCA)."""
    html = pedir(c, "POST", SERVIDORES_URL, data={"anoref": f"{ano % 100:02d}", "mes": f"{mes:02d}", "b_nome": termo})
    linhas, paginas = parse_servidores(html)
    if amostra is not None and "lista" not in amostra and any(lin["cargo"] == "DEPUTADO ESTADUAL" for lin in linhas):
        amostra["lista"] = html[html.index("<table"): html.index("</table>") + 8]
    for link in paginas[: PAGINAS_BUSCA - 1]:
        if any(lin["cargo"] == "DEPUTADO ESTADUAL" for lin in linhas):
            break
        linhas += parse_servidores(pedir(c, "GET", SIGEP_HOST + link))[0]
    return [lin for lin in linhas if lin["cargo"] == "DEPUTADO ESTADUAL"]


def remuneracao_do_mes(c, ano: int, mes: int, deputados: list[dict], buscas: dict, amostra: dict | None = None) -> list[dict]:
    """Folha do mês de cada deputado: acha a linha pelo nome (nome civil primeiro; o termo que deu certo fica em `buscas` para o mês
    seguinte), liga o nome ao deputado (`ligar`) e abre o detalhe pelo link da lista."""
    achadas: dict = {}
    ligados: dict = {}
    for d in deputados:
        if d["id"] in ligados.values():
            continue
        termos = termos_de_busca(d)
        if buscas.get(d["id"]) in termos:
            termos.remove(buscas[d["id"]])
            termos.insert(0, buscas[d["id"]])
        for termo in termos:
            achadas |= {lin["matricula"]: lin for lin in buscar_do_cargo(c, ano, mes, termo, amostra)}
            ligados = c.ligar(sorted({lin["nome"] for lin in achadas.values()}), deputados)
            if d["id"] in ligados.values():
                buscas[d["id"]] = termo
                break
    por_nome = {lin["nome"]: lin for lin in achadas.values()}
    ligacao = c.ligar(sorted(por_nome), deputados)
    itens, sem_linha = [], []
    for d in deputados:
        nome = next((n for n, id_dep in ligacao.items() if id_dep == d["id"]), None)
        if not nome:
            sem_linha.append(d["nome"])
            continue
        html = pedir(c, "GET", SIGEP_BASE + por_nome[nome]["detalhe"])
        folha = parse_detalhe(html)
        v = folha["valores"]
        if (folha["ano"], folha["mes"]) != (ano, mes) or v.get("total bruto") is None:
            sem_linha.append(d["nome"])
            continue
        if amostra is not None and "detalhe" not in amostra:
            amostra["detalhe"] = html[html.index("<table"): html.index("</table>") + 8]
        itens.append({"idDeputado": d["id"], "mes": mes, "bruto": v.get("total bruto"), "liquido": v.get("total liquido"),
                      "componentes": componentes_remuneracao(v), "fonte": SERVIDORES_PAGINA})
    if sem_linha and itens:
        c.avisar(f"PA: remuneração {ano}-{mes:02d} sem linha de deputado para: {', '.join(sorted(sem_linha))}")
    return sorted(itens, key=lambda i: i["idDeputado"])


def despesas_remuneracao(itens: list[dict], ano: int) -> list[Despesa]:
    chaves = [f"remuneracao|{i['idDeputado']}|{ano}-{i['mes']:02d}" for i in itens]
    return [Despesa(fonte_id=F_REMUNERACAO, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="remuneracao", parlamentar=i["idDeputado"], ano=ano,
                    mes=i["mes"], valor=i.get("bruto"), detalhes={"liquido": i.get("liquido"), "componentes": i.get("componentes") or {}, "ordem": ordem})
            for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True))]


def item_remuneracao(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r["mes"], "bruto": r.get("valor"), "liquido": d.get("liquido"), "componentes": d.get("componentes") or {},
            "fonte": r.get("url")}


# ---------------------------------------------------------------- contratos e licitações do órgão

def consulta_grade(c, dashboard: tuple[str, str]) -> dict:
    """Grade inteira de um dashboard sem parâmetros nem filtro (contratos e licitações do órgão)."""
    dados = c.json(DASHBOARD_URL, params={"dashboardId": dashboard[0], "parameters": "[]", "itemId": dashboard[1], "query": "{}"}, timeout=60)
    return dados["ItemData"]["DataStorageDTO"]


def celulas_grade(dto: dict) -> list[dict]:
    """Uma linha por célula da fatia com mais dimensões: {DataItemN: valor} das dimensões e das medidas (pelo nome da medida)."""
    fatia = max(dto["Slices"], key=lambda f: len(f["KeyIds"]))
    mapas = dto["EncodeMaps"]
    linhas = []
    for chave, valores in fatia["Data"].items():
        linha = {k: mapas[k][i] for k, i in zip(fatia["KeyIds"], json.loads(chave), strict=False)}
        if isinstance(valores, dict):
            linha |= {medida: valores.get(str(pos)) for medida, pos in fatia["ValueIds"].items()}
        linhas.append(linha)
    return linhas


def recortar_grade(dto: dict, filtro, n: int = 2) -> dict:
    """Como `recortar_dto`, mas guarda as n primeiras células da grade cuja linha passa em `filtro`."""
    fatia = max(dto["Slices"], key=lambda f: len(f["KeyIds"]))
    novos = {k: [] for k in fatia["KeyIds"]}
    dados = {}
    for chave, valores in fatia["Data"].items():
        linha = {k: dto["EncodeMaps"][k][i] for k, i in zip(fatia["KeyIds"], json.loads(chave), strict=False)}
        if not filtro(linha) or len(dados) >= n:
            continue
        indices = []
        for k in fatia["KeyIds"]:
            if linha[k] not in novos[k]:
                novos[k].append(linha[k])
            indices.append(novos[k].index(linha[k]))
        dados[json.dumps(indices, separators=(",", ":"))] = valores
    return {"EncodeMaps": novos, "Slices": [{"KeyIds": fatia["KeyIds"], "ValueIds": fatia["ValueIds"], "Data": dados}]}


def modalidade_do_contrato(texto) -> tuple[str | None, str | None]:
    """"008/2026 Pregão" -> ("Pregão", "008/2026")."""
    m = re.match(r"\s*(\S+)\s+(.*\S)\s*$", str(texto or ""))
    return (m.group(2), m.group(1)) if m else (comum.compactar(texto), None)


def item_orgao(tipo: str, id_fonte, *, fornecedor_nome, valor=None, inicio=None, objeto=None, numero=None, fonte=None, **extra) -> tuple[str, dict]:
    """(id `ctr_`, item) de contrato ou ata de registro de preços no formato do `orgao_<ano>.json` antigo. A fonte não traz CNPJ nem arquivos."""
    nome = comum.compactar(fornecedor_nome)
    item = {"tipo": tipo, "idFonte": id_fonte, "numero": numero, "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome), "cnpj": None,
            "objeto": comum.compactar(objeto), "inicio": inicio, "fim": None, "valor": valor, "arquivos": [], "fonte": fonte, **extra}
    return ids.gerar_id("ctr", f"{FONTE_ID}_{tipo}", id_fonte), item


def itens_contratos(linhas: list[dict]) -> dict:
    """{id: item} dos contratos (dashboard52); o id da fonte é o IdApFisContrato. Fiscal e gestor (servidores) ficam de fora; a grade
    não traz valor nem CNPJ."""
    itens = {}
    for lin in sorted(linhas, key=lambda x: str(x.get("DataItem5"))):
        idf = lin.get("DataItem5")
        inicio = normalizar.data_iso(lin.get("DataItem1"))
        if idf is None or not inicio or not comum.compactar(lin.get("DataItem4")):
            continue
        modalidade, numero_mod = modalidade_do_contrato(lin.get("DataItem3"))
        iid, item = item_orgao("contrato", idf, fornecedor_nome=lin["DataItem4"], inicio=inicio, objeto=lin.get("DataItem0"),
                               numero=comum.compactar(lin.get("DataItem8")), fonte=CONTRATOS_PAGINA, modalidade=modalidade,
                               numeroModalidade=numero_mod, situacao=comum.compactar(lin.get("DataItem2")), protocolo=None, diretoria=None)
        itens[iid] = item
    return itens


def itens_atas_registro(linhas: list[dict]) -> dict:
    """{id: item} das licitações do dashboard59 cujo objeto trata de registro de preços. Id da fonte: ano|modalidade|número. O valor é o
    estimado do certame; o vencedor vem só pelo nome."""
    itens, vistos = {}, set()
    for lin in sorted(linhas, key=lambda x: tuple(str(x.get(k)) for k in ("DataItem6", "DataItem0", "DataItem2", "DataItem1"))):
        objeto = comum.compactar(lin.get("DataItem1"))
        if not objeto or "REGISTRO DE PRECO" not in normalizar.sem_acento(objeto).upper() or not comum.compactar(lin.get("DataItem7")):
            continue
        edital = normalizar.data_iso(lin.get("DataItem9"))
        ano = str(lin.get("DataItem6") or "").strip()
        ano = ano if re.fullmatch(r"20\d\d", ano) else (edital or "")[:4]
        numero = comum.compactar(lin.get("DataItem2"))
        modalidade = comum.compactar(lin.get("DataItem0"))
        idf = f"{ano}|{modalidade}|{numero}"
        if not ano or not numero or not edital or idf in vistos:
            continue
        vistos.add(idf)
        valor = lin.get("DataItem11")
        iid, item = item_orgao("ata_registro", idf, fornecedor_nome=lin["DataItem7"], inicio=edital, objeto=objeto, numero=None,
                               valor=valor if isinstance(valor, (int, float)) else None, fonte=LICITACOES_PAGINA, modalidade=modalidade,
                               numeroModalidade=f"{numero}/{ano}", situacao=comum.compactar(lin.get("DataItem10")), protocolo=None, diretoria=None)
        itens[iid] = item
    return itens


def sem_par_repetido(linhas: list[dict]) -> list[dict]:
    """A grade de licitações repete a mesma data e o mesmo valor em dezenas de processos de anos e empresas diferentes (57 em
    2026-11-30): par assim não é de nenhum deles. Essas linhas voltam sem os dois campos e marcadas com `parRepetido`."""
    grupos = {}
    for lin in linhas:
        grupos.setdefault((lin.get("DataItem9"), lin.get("DataItem11")), []).append(lin)
    ruins = {par for par, g in grupos.items()
             if len({x.get("DataItem7") for x in g}) >= PAR_REPETIDO_EMPRESAS and len({x.get("DataItem6") for x in g}) > 1}
    return [{**x, "DataItem9": None, "DataItem11": None, "parRepetido": True} if (x.get("DataItem9"), x.get("DataItem11")) in ruins else x
            for x in linhas]


def itens_licitacoes(linhas: list[dict]) -> dict:
    """{id: item} das demais linhas do dashboard59 (as de registro de preços são atas, em `itens_atas_registro`): licitações e
    contratações diretas. Id da fonte: ano|modalidade|número|empresa, porque o número se repete entre empresas; linhas iguais
    nos quatro são uma só. O valor é o estimado e a empresa vem só pelo nome."""
    itens = {}
    for lin in sorted(linhas, key=lambda x: tuple(str(x.get(k)) for k in ("DataItem6", "DataItem0", "DataItem2", "DataItem7", "DataItem1"))):
        objeto, empresa = comum.compactar(lin.get("DataItem1")), comum.compactar(lin.get("DataItem7"))
        if not objeto or "REGISTRO DE PRECO" in normalizar.sem_acento(objeto).upper():
            continue
        data = normalizar.data_iso(lin.get("DataItem9"))
        ano = str(lin.get("DataItem6") or "").strip()
        ano = ano if re.fullmatch(r"20\d\d", ano) else (data or "")[:4]
        numero, modalidade = comum.compactar(lin.get("DataItem2")), comum.compactar(lin.get("DataItem0"))
        if not ano or not numero:
            continue
        idf = f"{ano}|{modalidade}|{numero}|{normalizar.nome_chave(empresa)}"
        valor = lin.get("DataItem11")
        itens.setdefault(ids.gerar_id("lic", f"{FONTE_ID}_licitacao", idf), {
            "tipo": "contratacao_direta" if modalidade in MODALIDADES_DIRETAS else "licitacao", "idFonte": idf, "ano": int(ano),
            "processo": None, "procedimento": f"{numero}/{ano}", "modalidade": modalidade, "objeto": objeto,
            "valorEstimado": valor if isinstance(valor, (int, float)) and valor > 0 else None, "valorHomologado": None,
            "vencedor": empresa, "cnpj": None, "data": data, "situacao": comum.compactar(lin.get("DataItem10")),
            "parRepetido": bool(lin.get("parRepetido")), "fonte": LICITACOES_PAGINA})
    return itens


def licitacoes_por_ano(itens: dict) -> dict[int, dict]:
    """{ano: {id: item}} pelo ano do processo, de PRIMEIRO_ANO em diante."""
    anos = {}
    for iid, i in itens.items():
        if i["ano"] >= comum.PRIMEIRO_ANO:
            anos.setdefault(i["ano"], {})[iid] = i
    return anos


def orgao_por_ano(itens: dict) -> dict[int, dict]:
    """{ano: {id: item}} pelo ano do início, de PRIMEIRO_ANO em diante."""
    anos = {}
    for iid, i in itens.items():
        ano = int(i["inicio"][:4])
        if ano >= comum.PRIMEIRO_ANO:
            anos.setdefault(ano, {})[iid] = i
    return anos


def contrato(item: dict, ano: int) -> Contrato:
    """Item do `orgao_<ano>.json` antigo como `Contrato` (contrato do dashboard52 ou ata de registro de preços do dashboard59)."""
    detalhes = {k: item[k] for k in ("modalidade", "numeroModalidade", "situacao") if item.get(k) is not None}
    return Contrato(fonte_id=F_CONTRATOS if item["tipo"] == "contrato" else F_LICITACOES, id_fonte=str(item["idFonte"]), url=item.get("fonte"), orgao=CASA,
                    tipo=TIPO_CONTRATO_NOVO[item["tipo"]], numero=item.get("numero"), objeto=item.get("objeto"), fornecedor=item.get("fornecedor"),
                    documento=item.get("cnpj"), valor=item.get("valor"), inicio=item.get("inicio"), fim=item.get("fim"), ano=ano, detalhes=detalhes)


def item_contrato(r: dict) -> tuple[str, dict]:
    """`Contrato` gravado (dict do armazém) como (id `ctr_`, item) do `orgao_<ano>.json`. O `idFonte` do contrato é número na fonte."""
    d = r.get("detalhes") or {}
    tipo = TIPO_CONTRATO_ANTIGO[r["tipo"]]
    nome = r.get("fornecedor")
    id_fonte = int(r["id_fonte"]) if tipo == "contrato" and r["id_fonte"].isdigit() else r["id_fonte"]
    item = {"tipo": tipo, "idFonte": id_fonte, "numero": r.get("numero"), "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome),
            "cnpj": r.get("documento"), "objeto": r.get("objeto"), "inicio": r.get("inicio"), "fim": r.get("fim"), "valor": r.get("valor"), "arquivos": [],
            "fonte": r.get("url"), "modalidade": d.get("modalidade"), "numeroModalidade": d.get("numeroModalidade"), "situacao": d.get("situacao"),
            "protocolo": None, "diretoria": None}
    return ids.gerar_id("ctr", f"{FONTE_ID}_{tipo}", r["id_fonte"]), item


def licitacao(item: dict, ano: int) -> Contrato:
    """Item do `licitacoes_<ano>.json` antigo como `Contrato` `licitacao` (ou `dispensa`, a contratação direta); `valor` = o estimado, a única que a fonte traz."""
    detalhes = {k: item[k] for k in ("modalidade", "situacao") if item.get(k) is not None}
    detalhes["parRepetido"] = bool(item.get("parRepetido"))
    return Contrato(fonte_id=F_LICITACOES, id_fonte=str(item["idFonte"]), url=item.get("fonte"), orgao=CASA,
                    tipo="dispensa" if item["tipo"] == "contratacao_direta" else "licitacao", numero=item.get("procedimento"), objeto=item.get("objeto"),
                    fornecedor=item.get("vencedor"), documento=item.get("cnpj"), valor=item.get("valorEstimado"), inicio=item.get("data"), ano=ano,
                    detalhes=detalhes)


def item_licitacao(r: dict) -> tuple[str, dict]:
    """`Contrato` `licitacao` ou `dispensa` gravado (dict do armazém) como (id `lic_`, item) do `licitacoes_<ano>.json`."""
    d = r.get("detalhes") or {}
    item = {"tipo": "contratacao_direta" if r["tipo"] == "dispensa" else "licitacao", "idFonte": r["id_fonte"], "ano": r["ano"], "processo": None,
            "procedimento": r.get("numero"), "modalidade": d.get("modalidade"), "objeto": r.get("objeto"), "valorEstimado": r.get("valor"),
            "valorHomologado": None, "vencedor": r.get("fornecedor"), "cnpj": r.get("documento"), "data": r.get("inicio"), "situacao": d.get("situacao"),
            "parRepetido": bool(d.get("parRepetido")), "fonte": r.get("url")}
    return ids.gerar_id("lic", f"{FONTE_ID}_licitacao", r["id_fonte"]), item


# ---------------------------------------------------------------- etapas

def marca(fonte_id: str, arquivo: str, ano: int | None, dia, **detalhes):
    """`ColetaArquivo` do arquivo antigo; `detalhes` guarda o que o arquivo tem além dos itens."""
    m = comum.coleta_arquivo(fonte_id, arquivo, ano, dia)
    if detalhes:
        m.detalhes = detalhes
    return m


def marcas(c) -> dict:
    """{(arquivo, ano): registro de `coleta_arquivo`} do que já foi gravado."""
    return {(r["arquivo"], r.get("ano")): r for r in c.armazem.ler(CHAVE, "coleta_arquivo")}


def encerrado(c, arquivo: str, ano: int) -> bool:
    """Ano anterior ao passado com arquivo já gravado: só a coleta completa o lê de novo."""
    return ano < c.hoje.year - 1 and (arquivo, ano) in marcas(c) and not c.completa


def _com_deputados(c) -> list[dict]:
    deputados = comum.deputados(c)
    if not deputados:
        raise RuntimeError("sem deputados gravados (etapa deputados); nada a ligar")
    return deputados


def _trocar(c, modelo, entidade: str, ano: int | None, novos: list, manter) -> None:
    """Troca o ano da entidade e mantém o que `manter(dict)` aceita, de outras origens que dividem o arquivo."""
    mantidos = [modelo.model_validate(d) for d in c.armazem.ler(CHAVE, entidade, ano) if manter(d)]
    c.substituir(entidade, ano, mantidos + list(novos))
    c.contagem[entidade] -= len(mantidos)


def _trocar_despesas(c, ano: int, tipos: set, novas: list[Despesa]) -> None:
    _trocar(c, Despesa, "despesa", ano, novas, lambda d: d["tipo"] not in tipos)


def _trocar_contratos(c, ano: int, tipos: tuple, novos: list[Contrato]) -> None:
    _trocar(c, Contrato, "contrato", ano, novos, lambda d: d["tipo"] not in tipos)


def _despesas_do_ano(c, ano: int, tipos: tuple) -> list[dict]:
    return [r for r in c.armazem.ler(CHAVE, "despesa", ano) if r["tipo"] in tipos]


def verba_e_gabinete(c) -> None:
    """Verba indenizatória (grade do ano inteiro) e verba de gabinete (mês a mês, só os que faltam e os recentes) de cada ano, no `verbas_<ano>.json`."""
    deputados = _com_deputados(c)
    hoje = c.hoje
    recentes = meses_recentes(hoje, MESES_RECENTES)
    amostrada = False
    for ano in range(comum.PRIMEIRO_ANO, hoje.year + 1):
        if encerrado(c, "verbas", ano):
            continue
        dto = consulta_dashboard(c, DASHBOARD_VERBA, ano)
        if _gravando() and not amostrada:
            amostrada = True
            _amostra(c, "estadual_pa_verba_indenizatoria", VERBA_PAGINA, {"DataStorageDTO": recortar_dto(dto)})
        linhas = linhas_dashboard(dto)
        verba = itens_verba(linhas, c.ligar(sorted({lin["deputado"] for lin in linhas if lin["deputado"]}), deputados), ano)
        antigos = sorted((item_verba(r) | {"ordem": (r.get("detalhes") or {}).get("ordem", 0)} for r in _despesas_do_ano(c, ano, ("gabinete",))),
                         key=lambda i: (i["mes"], i["ordem"]))
        guardados = {i["mes"] for i in antigos}
        ate = 12 if ano < hoje.year else hoje.month
        ler = [m for m in range(1, ate + 1) if c.completa or m not in guardados or (ano, m) in recentes]
        novos = []
        for mes in ler:
            html = consulta_gabinete(c, ano, mes)
            gabs = parse_gabinetes(html)
            novos += itens_gabinete(gabs, c.ligar(sorted({g["gabinete"] for g in gabs}), deputados), mes)
            if _gravando() and gabs and (ano, mes) == (hoje.year, max(ler)):
                corpo = "".join(re.findall(r"<tr>\s*<td>\s*GAB\..*?</tr>", html, re.S)[:2])
                _amostra(c, "estadual_pa_verba_gabinete", GABINETE_PAGINA,
                         {"html": html[html.index("<thead>"): html.index("<tbody>") + 7] + corpo + html[html.index("</tbody>"): html.index("</tbody>") + 8]})
        gabinete = sorted([{k: v for k, v in i.items() if k != "ordem"} for i in antigos if i["mes"] not in ler] + novos, key=lambda i: i["mes"])
        _trocar_despesas(c, ano, {"verba", "gabinete"}, despesas_verba(verba + gabinete, ano))
        c.gravar([marca(F_VERBA, "verbas", ano, hoje)])
        print(f"PA: {ano} verbas {len(verba)} + gabinete {len(gabinete)} ({len(ler)} meses de gabinete lidos)")


def diarias(c) -> None:
    deputados = _com_deputados(c)
    hoje = c.hoje
    amostrada = False
    for ano in range(comum.PRIMEIRO_ANO, hoje.year + 1):
        if encerrado(c, "diarias", ano):
            continue
        dto = consulta_dashboard(c, DASHBOARD_DIARIAS, ano)
        if _gravando() and not amostrada:
            amostrada = True
            _amostra(c, "estadual_pa_diarias", DIARIAS_PAGINA, {"DataStorageDTO": recortar_dto(dto)})
        linhas = linhas_dashboard(dto)
        itens = itens_diarias(linhas, c.ligar(sorted({lin["deputado"] for lin in linhas if lin["deputado"]}), deputados), ano)
        _trocar_despesas(c, ano, {"diaria"}, despesas_diarias(itens, ano))
        c.gravar([marca(F_DIARIAS, "diarias", ano, hoje)])
        print(f"PA: {ano} diárias {len(itens)}")


def servidores(c) -> None:
    """Uma só requisição devolve todos os gabinetes (a tela HTML corta em 100 por página; o CSV vem inteiro)."""
    deputados = _com_deputados(c)
    texto = pedir(c, "GET", GABINETE_CSV_URL, params={"nb": "", "cb": "", "lt": "GAB. DEP."})
    itens = servidores_do_gabinete(c, parse_pessoal_csv(texto), deputados)
    if not itens:
        raise RuntimeError("nenhum servidor ligado a gabinete de deputado; mantém o arquivo anterior")
    if _gravando():
        linhas = texto.splitlines()
        inativo = next((lin for lin in linhas[1:] if lin.endswith(";Inativo")), None)
        _amostra(c, "estadual_pa_pessoal_gabinete", PESSOAL_PAGINA, {"csv": "\n".join(linhas[:3] + ([inativo] if inativo else []))})
    c.substituir("servidor", None, [servidor(i) for i in itens])
    c.gravar([marca(F_PESSOAL, "gabinete", None, c.hoje)])
    print(f"PA: gabinetes {len(itens)} servidores de {len({i['idDeputado'] for i in itens})} deputados")


def remuneracao(c) -> None:
    """Folha mensal de cada deputado. Mês já lido fora dos MESES_RECENTES (contados do último publicado) vem do armazém; ano encerrado não é relido.
    Grava ao fim de cada mês, então o prazo da coleta só adia os meses seguintes."""
    deputados = com_nome_civil_tse(c, _com_deputados(c))
    hoje = c.hoje
    pagina = pedir(c, "GET", SERVIDORES_URL)
    ultimo = ultimo_mes_publicado(pagina)
    recentes = meses_recentes(date(ultimo[0], ultimo[1], 1), MESES_RECENTES)
    guardadas = {ano: r for (arquivo, ano), r in marcas(c).items() if arquivo == "remuneracao" and ano is not None}
    buscas = dict(((guardadas[max(guardadas)].get("detalhes") or {}).get("buscas")) or {}) if guardadas else {}
    amostra: dict = {}
    for ano in range(PRIMEIRO_MES_REMUNERACAO[0], ultimo[0] + 1):
        if ano < hoje.year - 1 and ano in guardadas:
            continue
        lidos = dict(((guardadas.get(ano) or {}).get("detalhes") or {}).get("meses") or {})
        itens = [item_remuneracao(r) for r in _despesas_do_ano(c, ano, ("remuneracao",))]
        for mes in range(1, 13):
            periodo = f"{ano}-{mes:02d}"
            if (ano, mes) < PRIMEIRO_MES_REMUNERACAO or (ano, mes) > ultimo or (periodo in lidos and (ano, mes) not in recentes):
                continue
            novos = remuneracao_do_mes(c, ano, mes, deputados, buscas, amostra if _gravando() else None)
            if not novos:
                raise RuntimeError(f"folha de {periodo} sem nenhum deputado; mantém o arquivo anterior")
            itens = sorted([i for i in itens if i["mes"] != mes] + novos, key=lambda i: (i["mes"], i["idDeputado"]))
            lidos[periodo] = hoje.isoformat()
            _trocar_despesas(c, ano, {"remuneracao"}, despesas_remuneracao(itens, ano))
            c.gravar([marca(F_REMUNERACAO, "remuneracao", ano, hoje, meses=lidos, buscas=dict(sorted(buscas.items())))])
            print(f"PA: remuneração {periodo} {len(novos)} deputados")
    if amostra.get("detalhe"):
        cabecalho = pagina[pagina.index("<select"): pagina.index("</select>", pagina.index('name="mes"')) + 9]
        _amostra(c, "estadual_pa_remuneracao", SERVIDORES_PAGINA, {"filtros": cabecalho, "lista": amostra.get("lista", ""), "detalhe": amostra["detalhe"]})


def _existem(c, tipos: tuple) -> bool:
    return any(r["tipo"] in tipos for r in c.armazem.ler(CHAVE, "contrato"))


def orgao(c) -> None:
    """Contratos e atas de registro (`orgao_<ano>.json`) e licitações e contratações diretas (`licitacoes_<ano>.json`): as duas grades inteiras,
    gravadas por ano. Uma parte que falha não impede a outra."""
    hoje = c.hoje
    erros = []
    grade_contratos = consulta_grade(c, DASHBOARD_CONTRATOS)
    grade_licitacoes = consulta_grade(c, DASHBOARD_LICITACOES)
    if _gravando():
        e_ata = lambda lin: "REGISTRO DE PRE" in normalizar.sem_acento(lin.get("DataItem1") or "").upper()  # noqa: E731
        _amostra(c, "estadual_pa_orgao", CONTRATOS_PAGINA, {
            "contratos": recortar_grade(grade_contratos, lambda lin: True, 3), "licitacoes": recortar_grade(grade_licitacoes, e_ata, 2),
            "outras": recortar_grade(grade_licitacoes, lambda lin: not e_ata(lin) and str(lin.get("DataItem6")) >= str(comum.PRIMEIRO_ANO), 3)})
    linhas = sem_par_repetido(celulas_grade(grade_licitacoes))
    try:
        itens = itens_contratos(celulas_grade(grade_contratos))
        n_contratos = len(itens)
        itens |= itens_atas_registro(linhas)
        por_ano = orgao_por_ano(itens)
        if not por_ano and _existem(c, TIPOS_ORGAO):
            raise RuntimeError("dashboards devolveram lista vazia; mantém os arquivos anteriores")
        for ano, do_ano in por_ano.items():
            _trocar_contratos(c, ano, TIPOS_ORGAO, [contrato(i, ano) for i in do_ano.values()])
            c.gravar([marca(F_CONTRATOS, "orgao", ano, hoje)])
        print(f"PA: contratos {n_contratos} e atas de registro {len(itens) - n_contratos} do órgão em {len(por_ano)} anos")
    except Exception as e:  # noqa: BLE001
        erros.append(f"contratos: {e}")
    try:
        por_ano = licitacoes_por_ano(itens_licitacoes(linhas))
        if not por_ano and _existem(c, TIPOS_LICITACAO):
            raise RuntimeError("painel de licitações sem linhas; mantém os arquivos anteriores")
        for ano, do_ano in por_ano.items():
            _trocar_contratos(c, ano, TIPOS_LICITACAO, [licitacao(i, ano) for i in do_ano.values()])
            c.gravar([marca(F_LICITACOES, "licitacoes", ano, hoje)])
        print(f"PA: {sum(map(len, por_ano.values()))} licitações e contratações diretas do órgão")
    except Exception as e:  # noqa: BLE001
        erros.append(f"licitações: {e}")
    if erros:
        raise RuntimeError("; ".join(erros))


def etapas(coletor) -> list:
    return [("verba e gabinete", lambda: verba_e_gabinete(coletor)), ("diárias", lambda: diarias(coletor)),
            ("servidores de gabinete", lambda: servidores(coletor)), ("remuneração", lambda: remuneracao(coletor)),
            ("contratos e licitações", lambda: orgao(coletor))]


# ---------------------------------------------------------------- contratos (amostras reais em tests/fixtures/contratos)

def conferir_dashboard(registro: dict):
    linhas = linhas_dashboard(registro["DataStorageDTO"])
    falhas = [] if linhas else ["grade do dashboard sem linhas"]
    for lin in linhas:
        falhas += comum.campos_vazios(lin, ("data", "deputado", "descricao", "valor"), "linha", vazios=(None, ""))
    return falhas, []


def conferir_gabinete(registro: dict):
    itens = parse_gabinetes(registro["html"])
    falhas = [] if itens else ["tabela de verba de gabinete sem linhas"]
    for i in itens:
        falhas += comum.campos_vazios(i, ("gabinete", "referencia", "assessores", "total"), "gabinete", vazios=(None,))
    return falhas, []


def conferir_pessoal_gabinete(registro: dict):
    linhas = parse_pessoal_csv(registro["csv"])
    falhas = [] if linhas else ["CSV de pessoal sem linhas"]
    for lin in linhas:
        falhas += comum.campos_vazios(lin, ("matricula", "nome", "lotacao", "situacao"), "servidor")
        if not LOTACAO_GABINETE.match(lin["lotacao"] or ""):
            falhas.append("lotação fora do formato '<código> - GAB. DEP. <nome>'")
    if {lin["situacao"] for lin in linhas} - {"Ativo", "Inativo"}:
        falhas.append("situação nova no CSV de pessoal")
    return falhas, []


def conferir_remuneracao(registro: dict):
    falhas = []
    try:
        ultimo_mes_publicado(registro["filtros"])
    except RuntimeError as e:
        falhas.append(str(e))
    linhas, _ = parse_servidores(registro["lista"])
    if not [lin for lin in linhas if lin["cargo"] == "DEPUTADO ESTADUAL"]:
        falhas.append("lista de servidores sem DEPUTADO ESTADUAL")
    for lin in linhas:
        falhas += comum.campos_vazios(lin, ("matricula", "nome", "cargo", "lotacao", "detalhe"), "servidor")
    folha = parse_detalhe(registro["detalhe"])
    falhas += [f"detalhe sem {k}" for k in ("ano", "mes") if not folha[k]]
    falhas += [f"detalhe sem o valor '{r}'" for r in ("remuneracao", "total bruto", "descontos", "total liquido") if folha["valores"].get(r) is None]
    return falhas, []


def conferir_orgao(registro: dict):
    falhas = []
    for chave, itens in (("contratos", itens_contratos(celulas_grade(registro["contratos"]))),
                         ("licitacoes", itens_atas_registro(celulas_grade(registro["licitacoes"])))):
        if not itens:
            falhas.append(f"{chave}: nenhum item lido")
        for i in itens.values():
            falhas += [f"{chave}: faltou {k}" for k in ("fornecedor", "inicio", "objeto", "situacao", "modalidade") if not i[k]]
    outras = itens_licitacoes(celulas_grade(registro["outras"]))
    if not outras:
        falhas.append("outras: nenhum item lido")
    for i in outras.values():
        falhas += [f"outras: faltou {k}" for k in ("vencedor", "objeto", "situacao", "modalidade") if not i[k]]
    return falhas, []


CONTRATOS_GASTOS = [
    {"nome": "estadual_pa_verba_indenizatoria", "fonte": VERBA_PAGINA, "buscar": None, "usados": [], "html": conferir_dashboard},
    {"nome": "estadual_pa_diarias", "fonte": DIARIAS_PAGINA, "buscar": None, "usados": [], "html": conferir_dashboard},
    {"nome": "estadual_pa_verba_gabinete", "fonte": GABINETE_PAGINA, "buscar": None, "usados": [], "html": conferir_gabinete},
    {"nome": "estadual_pa_pessoal_gabinete", "fonte": PESSOAL_PAGINA, "buscar": None, "usados": [], "html": conferir_pessoal_gabinete},
    {"nome": "estadual_pa_remuneracao", "fonte": SERVIDORES_PAGINA, "buscar": None, "usados": [], "html": conferir_remuneracao},
    {"nome": "estadual_pa_orgao", "fonte": CONTRATOS_PAGINA, "buscar": None, "usados": [], "html": conferir_orgao},
]
