"""
Deputados distritais do Distrito Federal (Câmara Legislativa, CLDF), fora do SAPL.

Fontes abertas e lidas aqui (CKAN https://dados.cl.df.gov.br; a URL de cada recurso sai sempre da lista do `package_show`, nunca fixa):
  - lista de deputados: eleitos de 2022 do TSE (dados/tse/2022/DF.json, cargo "DEPUTADO DISTRITAL");
  - verbas indenizatórias (`verbas-indenizatorias`): um recurso por ano (2023 em diante), CSV `;` ou XLSX, que mudam de colunas
    e de formato de data entre os anos (o tipo vem do conteúdo e as colunas do cabeçalho). O CPF do deputado não é gravado;
  - gabinete (`relacao-nominal-de-deputados-e-servidores`): CSV mensal da Câmara; entram os servidores lotados em "GABINETE DO
    DEPUTADO <nome>" que não foram desligados (a folha não traz remuneração);
  - contratos e atas do órgão (`contratos-atas-de-registro-de-preco-acordos-e-convenios`): planilha XLSX única, aba CKAN, com o link do PDF;
  - licitações (`licitacoes`): CSV cp1252 único;
  - proposições (PLE, https://ple.cl.df.gov.br/pleservico/api/public, sem chave): `materias_<ano>.json` de 2023 em diante, só PL, PLC, PELO,
    PDL e PR com deputado distrital na `autoria` (Poder Executivo, Mesa, comissões e outros órgãos ficam fora). `etapa` é a fase, não o
    resultado: vira `situacao` e `emTramitacao` fica nulo. O link é o documento principal (`#/visualizar-documento/<id>`), a única página
    pública (a da proposição pede login).
Fora: emendas (sem coluna de autor) e tabelas de remuneração (só por cargo).

Cada recurso só é baixado de novo quando o `last_modified` dele no CKAN muda; ano encerrado com arquivo (`comum.ano_encerrado`) não é
relido. As verbas de uma planilha valem pelo ano da data do comprovante (o recurso de um ano traz lançamentos de dezembro do anterior).
"""

import csv
import io
import json
import re
import time
from datetime import date, timedelta
from functools import partial

import requests

import coleta_comum as comum
import ids
import nucleo_identidades

UF = "DF"
FONTE_ID = "df_cldf"
TSE_ARQUIVO = comum.arquivo_tse(UF)
TSE_FICHA = comum.ficha_tse(UF)
SITE = "https://dados.cl.df.gov.br"
SLUG_VERBAS = "verbas-indenizatorias"
SLUG_SERVIDORES = "relacao-nominal-de-deputados-e-servidores"
SLUG_CONTRATOS = "contratos-atas-de-registro-de-preco-acordos-e-convenios"
SLUG_LICITACOES = "licitacoes"
CKAN_VERBAS, CKAN_SERVIDORES, CKAN_CONTRATOS, CKAN_LICITACOES = (f"{SITE}/api/3/action/package_show?id={s}" for s in
                                                                  (SLUG_VERBAS, SLUG_SERVIDORES, SLUG_CONTRATOS, SLUG_LICITACOES))
PAGINA_VERBAS, PAGINA_SERVIDORES, PAGINA_CONTRATOS, PAGINA_LICITACOES = (f"{SITE}/dataset/{s}" for s in
                                                                         (SLUG_VERBAS, SLUG_SERVIDORES, SLUG_CONTRATOS, SLUG_LICITACOES))
PRIMEIRO_ANO = 2023
LEGISLATURA = "2023-2026"
ligar = partial(nucleo_identidades.ligar_nomes, uf=UF)
_GABINETE = re.compile(r"^GABINETE D[OA] DEPUTAD[OA]\s+(.+)$", re.I)


def deputados_do_tse() -> list[dict]:
    return comum.deputados_do_tse(TSE_ARQUIVO, TSE_FICHA)


def pacote(s, url: str) -> list[dict]:
    """Recursos do `package_show` do CKAN."""
    return comum.get(s, url).json()["result"]["resources"]


def baixar(s, recurso: dict) -> bytes:
    return comum.baixar(s, recurso["url"], timeout=120)


def decodificar(conteudo: bytes) -> str:
    """UTF-8 (com ou sem BOM) ou, se não for, cp1252 (as licitações)."""
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252")


def serial_iso(valor) -> str | None:
    """Número de dias do Excel ("45301" ou "45301.0") -> "AAAA-MM-DD"; outro texto vira None."""
    try:
        dias = int(float(str(valor).strip()))
    except ValueError:
        return None
    return (date(1899, 12, 30) + timedelta(days=dias)).isoformat() if 20000 < dias < 80000 else None


def data_da_celula(texto, dia_primeiro: bool = False) -> str | None:
    """Data de uma célula de verba: serial do Excel, "AAAA-MM-DD hh:mm:ss", "dd/mm/aaaa" ou "m/d/aaaa". `dia_primeiro`: o CSV
    publica sempre dd/mm/aaaa. Nas planilhas, data com os dois números até 12 e diferentes não diz se o mês vem primeiro:
    fica None, não se adivinha."""
    t = str(texto or "").strip()
    if re.fullmatch(r"\d+(\.0+)?", t):
        return serial_iso(t)
    if (iso := comum.data_iso(t)):
        return comum.data_plausivel(iso)
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
    if not m:
        return None
    a, b, ano = int(m[1]), int(m[2]), m[3]
    if dia_primeiro or a > 12 or a == b:
        return comum.data_plausivel(comum.data_br_iso(f"{a:02d}/{b:02d}/{ano}"))
    if b > 12:
        return comum.data_plausivel(comum.data_br_iso(f"{b:02d}/{a:02d}/{ano}"))
    return None


def valor_da_celula(texto) -> float | None:
    """"R$ 5.600,00" (valor BR) ou "219.95" / "500" (número puro das planilhas)."""
    t = str(texto if texto is not None else "").strip()
    if not t:
        return None
    if "R$" in t or "," in t:
        return comum.valor_br(t)
    try:
        return float(t)
    except ValueError:
        return comum.valor_br(t)


def campo_da_coluna(cabecalho: str) -> str | None:
    """Campo da verba que a coluna traz, pelo texto do cabeçalho; CPF e colunas desconhecidas vêm None (CPF nunca é lido)."""
    h = comum.sem_acento(cabecalho)
    if "data" in h:
        return "data"
    if "cpf" in h:
        return None
    if "cnpj" in h:
        return "cnpj"
    if "nome" in h and ("parlamentar" in h or "deputad" in h):
        return "deputado"
    if "nome" in h:
        return "fornecedor"
    if "valor" in h:
        return "valor"
    if "classifica" in h:
        return "categoria"
    if "observa" in h:
        return "observacao"
    if "comprovante" in h or "recibo" in h or "nota" in h:
        return "documento"
    return None


def _alinhar_linha(lin: dict, letras: list[str], campos: dict) -> dict:
    """Linha de XLSX {letra: texto} com as células da coluna do CPF do prestador em diante uma coluna à esquerda do cabeçalho (a
    célula do CPF ficou de fora): se o valor não está na coluna dele, mas está na anterior, desloca esses campos uma coluna à direita."""
    valor, doc = (next((c for c in letras if campos.get(c) == campo), None) for campo in ("valor", "documento"))
    if not valor or not doc or valor_da_celula(lin.get(valor)) is not None or letras.index(doc) < 1:
        return lin
    corte = letras.index(doc) - 1
    deslocada = {(letras[letras.index(c) + 1] if letras.index(c) >= corte and letras.index(c) + 1 < len(letras) else c): v
                 for c, v in lin.items() if c in letras}
    return deslocada if valor_da_celula(deslocada.get(valor)) is not None else lin


def linhas_verbas(conteudo: bytes) -> list[dict]:
    """Linhas de uma planilha de verbas (XLSX se o conteúdo começa com `PK`, senão CSV) como {campo: texto}, sem o CPF e com a
    `data` já em ISO (ou None)."""
    xlsx = conteudo[:2] == b"PK"
    if xlsx:
        linhas = comum.xlsx_linhas(conteudo)
        if not linhas:
            return []
        letras = sorted(linhas[0], key=lambda c: (len(c), c))
        campos = {letra: campo_da_coluna(texto) for letra, texto in linhas[0].items()}
        brutas = [{campos[c]: v for c, v in _alinhar_linha(lin, letras, campos).items() if campos.get(c)} for lin in linhas[1:]]
    else:
        texto = decodificar(conteudo)
        primeira = texto.splitlines()[0] if texto else ""
        delimitador = ";" if primeira.count(";") >= primeira.count(",") else ","
        leitor = csv.reader(io.StringIO(texto), delimiter=delimitador)
        cabecalho = [campo_da_coluna(c) for c in next(leitor, [])]
        brutas = [{c: v.strip() for c, v in zip(cabecalho, lin, strict=False) if c} for lin in leitor]
    saida = []
    for lin in brutas:
        if lin.get("deputado") and valor_da_celula(lin.get("valor")) is not None:
            saida.append({**lin, "data": data_da_celula(lin.get("data"), dia_primeiro=not xlsx)})
    return saida


def itens_verba(linhas: list[dict], ano_recurso: int, deputados: list[dict]) -> tuple[list[dict], int]:
    """(itens, quantos ficaram fora) das linhas do recurso de um ano. A planilha de um ano repete lançamentos do vizinho (a de 2023
    traz janeiro de 2024, que a de 2024 também traz): só vale a data do próprio ano, e sem data legível a linha fica sem mês."""
    ligados = ligar({lin["deputado"] for lin in linhas}, deputados)
    itens, fora = [], 0
    for lin in linhas:
        pid, data = ligados.get(lin["deputado"]), lin.get("data")
        if not pid:
            continue
        if data and int(data[:4]) != ano_recurso:
            fora += 1
            continue
        doc = (lin.get("cnpj") or "").strip()
        doc = doc[:-2] if re.fullmatch(r"\d+\.0", doc) else doc
        itens.append({"idDeputado": pid, "mes": int(data[5:7]) if data else None, "data": data, "categoria": comum.compactar(lin.get("categoria")),
                      **comum.fornecedor(lin.get("fornecedor"), doc), "documento": comum.compactar(lin.get("documento")),
                      "observacao": comum.compactar(lin.get("observacao")), "valor": valor_da_celula(lin.get("valor")), "fonte": PAGINA_VERBAS})
    itens.sort(key=lambda i: (i["data"] or "", i["idDeputado"], i["documento"] or "", i["valor"]))
    return itens, fora


def recursos_por_ano(recursos: list[dict]) -> dict[int, dict]:
    """{ano: recurso mais recentemente modificado} dos recursos de verbas com o ano no nome (o mesmo ano pode ter CSV e XLSX)."""
    achados: dict[int, dict] = {}
    for r in recursos:
        m = re.search(r"\b(20\d\d)\b", r.get("name") or "")
        if m and r.get("url") and (int(m[1]) not in achados or (r.get("last_modified") or "") > (achados[int(m[1])].get("last_modified") or "")):
            achados[int(m[1])] = r
    return achados


def coletar_verbas(s, deputados: list[dict], pasta, hoje: date) -> None:
    for ano, recurso in sorted(recursos_por_ano(pacote(s, CKAN_VERBAS)).items(), reverse=True):
        arq = pasta / f"verbas_{ano}.json"
        if ano < PRIMEIRO_ANO or comum.ano_encerrado(ano, hoje, arq):
            continue
        modificado = recurso.get("last_modified")
        if modificado and (comum.ler(arq, {}) or {}).get("recursoModificadoEm") == modificado:
            print(f"DF: verbas {ano} sem mudança na fonte desde {modificado}")
            continue
        comum.tentar(UF, f"verbas {ano}", partial(verbas_do_ano, s, recurso, ano, deputados, arq, hoje))


def verbas_do_ano(s, recurso: dict, ano: int, deputados: list[dict], arq, hoje: date) -> None:
    itens, fora = itens_verba(linhas_verbas(baixar(s, recurso)), ano, deputados)
    if not itens:
        raise RuntimeError(f"{ano} sem lançamento ligado a deputado; mantém o arquivo anterior")
    comum.salvar(arq, {"coletadoEm": hoje.isoformat(), "fonte": PAGINA_VERBAS, "recursoModificadoEm": recurso.get("last_modified"), "itens": itens})
    print(f"DF: verbas {ano} {len(itens)} lançamentos ({fora} com data de outro ano ficam de fora)")


# ---------------------------------------------------------------- gabinete


def titulo(nome: str) -> str:
    return comum.titulo_de_nome(nome)


def servidores_do_gabinete(linhas: list[dict], deputados: list[dict]) -> list[dict]:
    """Servidores sem desligamento lotados em "GABINETE DO(A) DEPUTADO(A) <nome>"; o gabinete só vale se o nome liga a um único deputado.
    O deputado (cargo DEPUTADO DISTRITAL), a Mesa e as lideranças ficam de fora. O cargo vai também em `simbolo`: o DF não tem símbolo."""
    registros = [lin for lin in linhas if _GABINETE.match(lin.get("Lotacao", "").strip()) and not lin.get("Desligamento", "").strip()
                 and comum.sem_acento(lin.get("CargoFuncao")) != "deputado distrital"]
    nomes = {lin["Lotacao"]: _GABINETE.match(lin["Lotacao"].strip())[1].strip() for lin in registros}
    ligados = ligar(set(nomes.values()), deputados)
    itens = {}
    for lin in registros:
        id_dep, matricula, nome = ligados.get(nomes[lin["Lotacao"]]), lin.get("Matricula", "").strip(), lin.get("Nome", "").strip()
        if not id_dep or not matricula or not nome:
            continue
        cargo = titulo(lin.get("CargoFuncao") or lin.get("CargoEfetivo") or "") or None
        iid = ids.gerar_id("srv", FONTE_ID, matricula)
        itens[iid] = {"id": iid, "idDeputado": id_dep, "matricula": matricula, "nome": titulo(nome), "cargo": cargo, "simbolo": cargo,
                      "vinculo": titulo(lin.get("CategoriaEfetivo") or "") or None, "admissao": comum.data_iso(lin.get("Admissao"))}
    return sorted(itens.values(), key=lambda i: (i["idDeputado"], i["cargo"] or "", i["nome"], i["matricula"]))


def recurso_mais_novo(recursos: list[dict]) -> tuple[str, dict]:
    """(AAAA-MM, recurso) do CSV mensal mais novo, pelo nome "2026-10"."""
    meses = [(m[0], r) for r in recursos if r.get("url") and (m := re.fullmatch(r"\s*(\d{4}-\d{2})\s*", r.get("name") or ""))]
    if not meses:
        raise RuntimeError("relação nominal sem recurso mensal")
    return max(meses, key=lambda x: x[0])


def coletar_gabinete(s, deputados: list[dict], pasta, hoje: date) -> None:
    mes, recurso = recurso_mais_novo(pacote(s, CKAN_SERVIDORES))
    linhas = list(csv.DictReader(io.StringIO(decodificar(baixar(s, recurso)))))
    itens = servidores_do_gabinete(linhas, deputados)
    if not itens:
        raise RuntimeError("nenhum servidor ligado a gabinete de deputado; mantém o arquivo anterior")
    comum.salvar(pasta / "gabinete.json", {"coletadoEm": hoje.isoformat(), "referencia": mes, "fonte": PAGINA_SERVIDORES, "itens": itens})
    print(f"DF: gabinetes {len(itens)} servidores de {len({i['idDeputado'] for i in itens})} deputados ({mes})")


# ---------------------------------------------------------------- contratos do órgão


def linhas_contratos(conteudo: bytes) -> list[dict]:
    """Linhas da aba CKAN como {coluna sem acento: texto}, pelo cabeçalho."""
    linhas = comum.xlsx_abas(conteudo).get("CKAN") or []
    if not linhas:
        return []
    colunas = {letra: comum.sem_acento(texto) for letra, texto in linhas[0].items()}
    return [{colunas[c]: v.strip() for c, v in lin.items() if c in colunas} for lin in linhas[1:]]


def _coluna(lin: dict, prefixo: str) -> str:
    return next((v for c, v in lin.items() if c.startswith(prefixo)), "")


def _numero(lin: dict) -> str:
    """Coluna do número ("N°Contrato", "Nº  da licitacao"): a que começa com "n" e não é a do nome."""
    return next((v for c, v in lin.items() if c.startswith("n") and not c.startswith("nome")), "")


def itens_contratos(linhas: list[dict]) -> dict[int, dict]:
    """{ano: {id: item}} dos contratos, atas de registro de preço, acordos e convênios da planilha. O ano é o da contratação."""
    por_ano: dict[int, dict] = {}
    vistos: set = set()
    for lin in linhas:
        numero, processo, empresa = _numero(lin), lin.get("processosei", ""), _coluna(lin, "nomedaempresa")
        if not (numero or processo) or not empresa:
            continue
        inicio = serial_iso(_coluna(lin, "data inicio"))
        ano = int((serial_iso(_coluna(lin, "ano da contrata")) or inicio or "0000")[:4])
        if ano < 1990:
            continue
        base = f"{numero}|{processo}"
        id_fonte = base if base not in vistos else f"{base}|{comum.sem_acento(empresa)}"
        vistos.add(base)
        modalidade = comum.compactar(_coluna(lin, "modalidade"))
        tipo = "ata_registro" if "ata" in comum.sem_acento(modalidade).split() else "contrato"
        pdf = lin.get("arquivo (contrato e aditivos)", "")
        valor = comum.valor_br(_coluna(lin, "valordocontrato"))
        iid, item = comum.item_orgao(FONTE_ID, tipo, id_fonte, fornecedor_nome=empresa, documento=_coluna(lin, "cnpj") or None,
                                     valor=valor or None, inicio=inicio, fim=serial_iso(_coluna(lin, "data termino")),
                                     objeto=_coluna(lin, "objetodocontrato"), numero=numero or None,
                                     arquivos=[{"url": pdf, "nome": "Contrato e aditivos", "data": None}] if pdf.startswith("http") else (),
                                     fonte=pdf if pdf.startswith("http") else PAGINA_CONTRATOS, modalidade=modalidade,
                                     processo=processo or None)
        por_ano.setdefault(ano, {})[iid] = item
    return por_ano


def coletar_contratos(s, pasta, hoje: date) -> None:
    recursos = [r for r in pacote(s, CKAN_CONTRATOS) if (r.get("url") or "").lower().endswith(".xlsx")]
    if not recursos:
        raise RuntimeError("contratos sem planilha XLSX no CKAN")
    recurso = max(recursos, key=lambda r: r.get("last_modified") or "")
    modificado = recurso.get("last_modified")
    por_ano = itens_contratos(linhas_contratos(baixar(s, recurso)))
    if not por_ano:
        raise RuntimeError("planilha de contratos sem item; mantém os arquivos anteriores")
    for ano, itens in sorted(por_ano.items()):
        arq = pasta / f"orgao_{ano}.json"
        if comum.ano_encerrado(ano, hoje, arq):
            continue
        comum.salvar(arq, {"coletadoEm": hoje.isoformat(), "fonte": PAGINA_CONTRATOS, "recursoModificadoEm": modificado, "itens": itens})
        print(f"DF: {ano} contratos e atas do órgão {len(itens)}")


# ---------------------------------------------------------------- licitações


def itens_licitacoes(texto: str) -> dict[int, dict]:
    """{ano: {id: item}} das licitações do CSV `;` (id do processo)."""
    por_ano: dict[int, dict] = {}
    for lin in csv.DictReader(io.StringIO(texto), delimiter=";"):
        lin = {comum.sem_acento(c): (v or "").strip() for c, v in lin.items() if c}
        processo = lin.get("processo", "")
        ano = lin.get("ano", "")
        if not processo or not ano.isdigit():
            continue
        data = comum.data_br_iso(lin.get("data da sessao publica"))
        numero = _numero(lin)
        iid = ids.gerar_id("lic", f"{FONTE_ID}_licitacao", processo)
        por_ano.setdefault(int(ano), {})[iid] = {
            "tipo": "licitacao", "idFonte": processo, "processo": processo, "procedimento": None,
            "edital": f"{numero}/{ano}" if numero else None, "modalidade": comum.compactar(lin.get("modalidade")),
            "objeto": comum.compactar(lin.get("objeto")), "demandante": comum.compactar(lin.get("demandante")),
            "valorEstimado": comum.valor_br(lin.get("estimado r$")), "vencedor": None, "cnpj": None, "referenciaDiario": None, "data": data,
            "valorHomologado": comum.valor_br(lin.get("licitado r$")), "situacao": comum.compactar(lin.get("situacao")),
            "mes": int(data[5:7]) if data else None, "fonte": PAGINA_LICITACOES, "arquivo": None}
    return por_ano


def coletar_licitacoes(s, pasta, hoje: date) -> None:
    recursos = [r for r in pacote(s, CKAN_LICITACOES) if (r.get("url") or "").lower().endswith(".csv")]
    if not recursos:
        raise RuntimeError("licitações sem CSV no CKAN")
    recurso = max(recursos, key=lambda r: r.get("last_modified") or "")
    por_ano = itens_licitacoes(decodificar(baixar(s, recurso)))
    if not por_ano:
        raise RuntimeError("CSV de licitações sem item; mantém os arquivos anteriores")
    for ano, itens in sorted(por_ano.items()):
        arq = pasta / f"licitacoes_{ano}.json"
        if comum.ano_encerrado(ano, hoje, arq):
            continue
        comum.salvar(arq, {"coletadoEm": hoje.isoformat(), "fonte": PAGINA_LICITACOES, "recursoModificadoEm": recurso.get("last_modified"),
                           "itens": itens})
        print(f"DF: {ano} licitações {len(itens)}")


# ---------------------------------------------------------------- proposições (PLE, API pública sem chave)

PLE = "https://ple.cl.df.gov.br"
API_PLE = f"{PLE}/pleservico/api"
TIPOS_PLE_URL = f"{API_PLE}/public/tipo-proposicao/ativas"
FILTRO_PLE = f"{API_PLE}/public/proposicao/filter"
DOCUMENTOS_PLE = f"{API_PLE}/public/proposicao/documento"
PAGINA_DOCUMENTO_PLE = f"{PLE}/#/visualizar-documento/"
TIPOS_PLE = ("Projeto de Lei", "Projeto de Lei Complementar", "Proposta de Emenda à Lei Orgânica", "Projeto de Decreto Legislativo", "Projeto de Resolução")
TIPOS_DOCUMENTO_PLE = (25, 66, 77)   # id do tipo de documento (`/public/tipo-documento/ativas`) de PL, PLC e PDL; PEL e PR ficam sem lista própria
PAUSA_PLE = 0.4
LINKS_UM_A_UM = 40   # até tantos links faltando, cada um vem do próprio `idProposicao`; acima disso lê-se a lista dos documentos
_SIGLA_PLE = re.compile(r"([A-Z]+) (\d+)/(\d{4})")
_AUTOR_DEPUTADO = re.compile(r"Deputad[oa]\s")


def _post_ple(s, url: str, corpo: dict, tentativas: int = 3):
    for n in range(tentativas):
        try:
            r = s.post(url, data=json.dumps(corpo).encode("utf-8"), headers={"Content-Type": "application/json; charset=utf-8"}, timeout=90)
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError):
            if n == tentativas - 1:
                raise
            time.sleep(3 * (n + 1))


def _paginas_ple(s, url: str, corpo: dict, ordem: str) -> list[dict]:
    """Todas as páginas (2000 itens) de uma consulta; confere que a quantidade lida é o `totalElements` (filtro desconhecido a API ignora)."""
    achados, pagina = {}, 0
    while True:
        r = _post_ple(s, f"{url}?page={pagina}&size=2000&sort={ordem}", corpo)
        for item in r["content"]:
            achados[item["id"]] = item
        pagina += 1
        if pagina >= r["totalPages"]:
            break
        time.sleep(PAUSA_PLE)
    if len(achados) != r["totalElements"]:
        raise RuntimeError(f"lista incompleta: {len(achados)} de {r['totalElements']}")
    return list(achados.values())


def proposicoes_ple(s, ano: int, tipo: str) -> list[dict]:
    itens = _paginas_ple(s, FILTRO_PLE, {"ano": ano, "tipoProposicao": tipo}, "id,desc")
    if any(i.get("tipoProposicao") != tipo for i in itens):
        raise RuntimeError(f"filtro por tipo ignorado ({tipo})")
    return itens


def autores_ple(autoria) -> list[str]:
    """Os deputados de `autoria` ("Deputado A, Deputada B"; Poder Executivo, Mesa, comissões e outros órgãos ficam fora; o nome de deputado não
    tem vírgula, então o que vem depois dela, mesmo sem "Deputado", é outro autor e fica fora)."""
    partes = [a.split(",")[0].strip() for a in re.split(r",\s*(?=Deputad[oa]\s)", autoria or "")]
    return list(dict.fromkeys(a for a in partes if _AUTOR_DEPUTADO.match(a)))


def itens_proposicoes_ple(itens: list[dict], deputados: list[dict], links: dict) -> dict:
    """{id: matéria} só das proposições com ao menos um deputado distrital como autor. `links` {id: url do documento} (id sem link fica sem)."""
    autores = {i["id"]: autores_ple(i.get("autoria")) for i in itens}
    ligados = ligar([a for nomes in autores.values() for a in nomes], deputados)
    saida = {}
    for i in itens:
        m = _SIGLA_PLE.fullmatch(i.get("siglaNumeroAno") or "")
        ids_dep = list(dict.fromkeys(ligados[a] for a in autores[i["id"]] if a in ligados))
        if not m or not ids_dep:
            continue
        link = links.get(i["id"])
        saida[str(i["id"])] = {
            "tipo": m[1], "tipoDescricao": i["tipoProposicao"], "numero": int(m[2]), "ano": int(m[3]), "dataApresentacao": i.get("dataLeitura"),
            "ementa": comum.compactar(i.get("ementa")), "situacao": comum.compactar((i.get("etapa") or "").split(",")[0]), "emTramitacao": None,
            "linkTexto": link, "idsAutores": autores[i["id"]], "idsDeputados": ids_dep, "fonte": link or PLE}
    return saida


def links_documentos_ple(s, faltam: list[dict]) -> dict:
    """{idProposicao: URL do documento principal (o de mesmo tipo da proposição, o de menor id)} das proposições de `faltam`."""
    docs = {}
    if len(faltam) > LINKS_UM_A_UM:
        for tipo in TIPOS_DOCUMENTO_PLE:
            for d in _paginas_ple(s, DOCUMENTOS_PLE, {"idTipoDocumento": tipo}, "id,asc"):
                docs.setdefault(d["idProposicao"], d["id"])
    for i in faltam:
        if i["id"] in docs:
            continue
        try:
            achados = _post_ple(s, f"{DOCUMENTOS_PLE}?page=0&size=100", {"idProposicao": i["id"]})["content"]
        except (requests.RequestException, ValueError, KeyError) as e:
            comum.avisar(f"DF: documento da proposição {i['id']}: {e}")
            continue
        ids_doc = [d["id"] for d in achados if d.get("idProposicao") == i["id"] and d.get("nomeTipoDocumento") == i["tipoProposicao"]]
        if ids_doc:
            docs[i["id"]] = min(ids_doc)
        time.sleep(PAUSA_PLE)
    return {k: f"{PAGINA_DOCUMENTO_PLE}{v}" for k, v in docs.items()}


def coletar_proposicoes(s, deputados, pasta, hoje: date) -> None:
    for ano in range(PRIMEIRO_ANO, hoje.year + 1):
        arq = pasta / f"materias_{ano}.json"
        if comum.ano_encerrado(ano, hoje, arq):
            continue
        try:
            itens = [i for tipo in TIPOS_PLE for i in proposicoes_ple(s, ano, tipo)]
            antes = (comum.ler(arq) or {}).get("materias") or {}
            com_deputado = [i for i in itens if autores_ple(i.get("autoria"))]
            links = {i["id"]: antes[str(i["id"])]["linkTexto"] for i in com_deputado if (antes.get(str(i["id"])) or {}).get("linkTexto")}
            faltam = [i for i in com_deputado if i["id"] not in links and _SIGLA_PLE.fullmatch(i.get("siglaNumeroAno") or "")]
            if faltam:
                links.update(links_documentos_ple(s, faltam))
            materias = itens_proposicoes_ple(itens, deputados, links)
        except Exception as e:  # noqa: BLE001 - lista incompleta ou fora do ar: o arquivo anterior fica
            comum.avisar(f"DF: proposições {ano}: {e}; mantém o arquivo anterior")
            continue
        comum.salvar(arq, {"coletadoEm": hoje.isoformat(), "fonte": PLE, "materias": materias})
        print(f"DF: {ano} proposições {len(materias)} (de {len(itens)} de projeto)")


def coletar() -> None:
    pasta = comum.DADOS / UF
    hoje = date.today()
    deputados = deputados_do_tse()
    if not deputados:
        comum.avisar("DF: sem eleitos de 2022 em dados/tse/2022/DF.json")
        return
    comum.salvar(pasta / "deputados.json", {"fonte": "https://divulgacandcontas.tse.jus.br/divulga/#/home", "host": None, "legislatura": LEGISLATURA,
                                            "deputados": deputados})
    s = comum.sessao()
    comum.rodar_etapas(UF, [("verbas", partial(coletar_verbas, s, deputados, pasta, hoje)),
                            ("gabinete", partial(coletar_gabinete, s, deputados, pasta, hoje)),
                            ("contratos", partial(coletar_contratos, s, pasta, hoje)),
                            ("licitações", partial(coletar_licitacoes, s, pasta, hoje)),
                            ("proposições", partial(coletar_proposicoes, s, deputados, pasta, hoje))])
    print(f"DF: {len(deputados)} deputados")


# ---------------------------------------------------------------- contratos de API (tests/fixtures/contratos)

_CKAN_USADOS = ["result.resources[].name", "result.resources[].url", "result.resources[].last_modified"]


def _recurso_mais_novo(url: str, aceita) -> dict:
    s = comum.sessao()
    return max((r for r in pacote(s, url) if aceita(r)), key=lambda r: r.get("last_modified") or "")


def _contrato_verbas(ctx):
    s = comum.sessao()
    recurso = recursos_por_ano(pacote(s, CKAN_VERBAS))[date.today().year]
    texto = decodificar(baixar(s, recurso))
    leitor = list(csv.reader(io.StringIO(texto), delimiter=";"))[:6]
    manter = [i for i, c in enumerate(leitor[0]) if "cpf" not in c.lower()]
    return {"linhas": [";".join(lin[i] for i in manter if i < len(lin)) for lin in leitor]}


def _conferir_verbas(registro):
    linhas = linhas_verbas("\n".join(registro["linhas"]).encode("utf-8"))
    falhas = [] if linhas else ["nenhuma linha de verba legível"]
    for lin in linhas:
        if not data_da_celula(lin.get("data")) or valor_da_celula(lin.get("valor")) is None or not lin.get("categoria"):
            falhas.append("linha de verba sem data, valor ou classificação")
    return falhas, []


def _contrato_servidores(ctx):
    s = comum.sessao()
    _, recurso = recurso_mais_novo(pacote(s, CKAN_SERVIDORES))
    linhas = decodificar(baixar(s, recurso)).split("\n")
    gabinete = [lin for lin in linhas[1:] if "GABINETE DO DEPUTADO" in lin.upper()]
    return {"linhas": [linhas[0], *gabinete[:3], *[lin for lin in gabinete if "DEPUTADO DISTRITAL" not in lin][:3]]}


def _conferir_servidores(registro):
    colunas = next(csv.reader([registro["linhas"][0]]))
    falhas = comum.faltando(colunas, ("Matricula", "Nome", "CargoFuncao", "Lotacao", "Admissao", "Desligamento"), "relação nominal")
    leitor = list(csv.DictReader(io.StringIO("\n".join(registro["linhas"]))))
    if not any(_GABINETE.match(lin["Lotacao"]) for lin in leitor):
        falhas.append("nenhuma lotação 'GABINETE DO DEPUTADO ...'")
    return falhas, []


def _contrato_contratos(ctx):
    s = comum.sessao()
    recurso = _recurso_mais_novo(CKAN_CONTRATOS, lambda r: (r.get("url") or "").lower().endswith(".xlsx"))
    linhas = comum.xlsx_abas(baixar(s, recurso)).get("CKAN") or []
    return {"linhas": linhas[:6]}


def _conferir_contratos(registro):
    falhas = []
    colunas = list(registro["linhas"][0].values())
    esperadas = ("ProcessoSEI", "Arquivo (Contrato e aditivos)", "NomeDaEmpresa", "ObjetoDoContrato", "CNPJ", "ValorDoContrato")
    falhas += comum.faltando([comum.sem_acento(c) for c in colunas], [comum.sem_acento(c) for c in esperadas], "planilha de contratos")
    return falhas, []


def _contrato_licitacoes(ctx):
    s = comum.sessao()
    recurso = _recurso_mais_novo(CKAN_LICITACOES, lambda r: (r.get("url") or "").lower().endswith(".csv"))
    return {"linhas": decodificar(baixar(s, recurso)).split("\n")[:6]}


def _contrato_proposicoes(ctx):
    return _post_ple(comum.sessao(), f"{FILTRO_PLE}?page=0&size=3&sort=id,desc", {"ano": date.today().year, "tipoProposicao": "Projeto de Lei"})


def _conferir_licitacoes(registro):
    cabecalho = next(csv.reader([registro["linhas"][0]], delimiter=";"))
    falhas = comum.faltando([comum.sem_acento(c) for c in cabecalho], ("processo", "objeto", "modalidade", "ano", "data da sessao publica",
                                                                       "estimado r$", "licitado r$", "situacao"), "CSV de licitações")
    if not itens_licitacoes("\n".join(registro["linhas"])):
        falhas.append("nenhuma licitação legível")
    return falhas, []


CONTRATOS = [
    {"nome": "estadual_df_ckan_verbas", "fonte": CKAN_VERBAS, "buscar": lambda ctx: comum.contrato_json(CKAN_VERBAS), "usados": _CKAN_USADOS},
    {"nome": "estadual_df_ckan_servidores", "fonte": CKAN_SERVIDORES, "buscar": lambda ctx: comum.contrato_json(CKAN_SERVIDORES), "usados": _CKAN_USADOS},
    {"nome": "estadual_df_ckan_contratos", "fonte": CKAN_CONTRATOS, "buscar": lambda ctx: comum.contrato_json(CKAN_CONTRATOS), "usados": _CKAN_USADOS},
    {"nome": "estadual_df_ckan_licitacoes", "fonte": CKAN_LICITACOES, "buscar": lambda ctx: comum.contrato_json(CKAN_LICITACOES), "usados": _CKAN_USADOS},
    {"nome": "estadual_df_proposicoes", "fonte": FILTRO_PLE, "buscar": _contrato_proposicoes,
     "usados": ["content[].id", "content[].tipoProposicao", "content[].siglaNumeroAno", "content[].ementa", "content[].autoria", "content[].dataLeitura",
                "content[].etapa", "totalElements", "totalPages"]},
    {"nome": "estadual_df_verbas", "fonte": PAGINA_VERBAS, "buscar": _contrato_verbas, "html": _conferir_verbas},
    {"nome": "estadual_df_servidores", "fonte": PAGINA_SERVIDORES, "buscar": _contrato_servidores, "html": _conferir_servidores},
    {"nome": "estadual_df_contratos", "fonte": PAGINA_CONTRATOS, "buscar": _contrato_contratos, "html": _conferir_contratos},
    {"nome": "estadual_df_licitacoes", "fonte": PAGINA_LICITACOES, "buscar": _contrato_licitacoes, "html": _conferir_licitacoes},
]


if __name__ == "__main__":
    comum.principal(coletar)
