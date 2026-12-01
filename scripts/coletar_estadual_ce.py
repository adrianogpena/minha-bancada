"""
Deputados estaduais do Ceará (Alece), fora do SAPL. Grava em dados/estaduais/CE/ (contrato em coleta_comum.py).

Fontes lidas aqui:
  - deputados (HTML estático): https://www.al.ce.gov.br/deputados e a ficha de cada um (nome completo, e-mail);
  - verba de desempenho parlamentar (a cota), CSV por mês, 2021 em diante:
    https://transparencia.al.ce.gov.br/despesas/verba-desempenho-parlamentar/csv?mes=10&ano=2026
  - remuneração dos deputados (CSV mensal de todo o pessoal, só as linhas DEPUTADOS) e diárias (CSV anual);
  - votações nominais: a página /consultas-gerais/votacao-nominal traz todas as matérias com o link do XLSX de cada uma
    (o XLSX tem blocos SIM / NÃO / ABSTENÇÃO por deputado; quem não votou fica em branco);
  - proposições (autoria, ementa, situação): https://www2.al.ce.gov.br/legislativo/proposicoes/numero.php, tipos de projeto e
    indicações; as mensagens do Executivo (tabela projeto_mens) vão para governo_<ano>.json;
  - contratos e atas de registro de preço do órgão: API JSON https://transparencia.al.ce.gov.br/api/contratos (filtro ano_contrato);
  - normativos da VDP (regras da verba): links da página /despesas/verba-desempenho-parlamentar;
  - gabinete: lotação "GABINETE DEPUTADO(A) <nome>" no modal (base64) de cada linha de /gestao-de-pessoas/pessoal (o CSV não traz
    a lotação); ~170 páginas, lidas uma vez por mês publicado.

Não coletado: emendas (a página só publica o quadro consolidado da LOA, sem arquivo aberto), presença (não existe), atas de
sessão (a busca volta vazia), leis promulgadas com autoria (não publica).
"""

import base64
import csv
import io
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from functools import partial

import coleta_comum as comum
import nucleo_identidades

UF = "CE"
PASTA = comum.DADOS / UF
SITE = "https://www.al.ce.gov.br"
TRANSP = "https://transparencia.al.ce.gov.br"
PROPOSICOES = "https://www2.al.ce.gov.br/legislativo/proposicoes/numero.php"
LISTA_URL = f"{SITE}/deputados"
VOTACOES_URL = f"{TRANSP}/consultas-gerais/votacao-nominal"
VDP_PAGINA = f"{TRANSP}/despesas/verba-desempenho-parlamentar"
PESSOAL_PAGINA = f"{TRANSP}/gestao-de-pessoas/pessoal"
DIARIAS_PAGINA = f"{TRANSP}/despesas/despesas-diarias"
LEGISLATURA = "31ª (2023-2027)"
ANO_VDP = 2021
ANO_REMUNERACAO = 2023
ANO_PROPOSICOES = 2023
CONTRATOS_API = f"{TRANSP}/api/contratos"
CONTRATOS_PAGINA = f"{TRANSP}/licitacoes-e-contratos/contratos"
ANO_ORGAO = 2023
FONTE_ID = "alece_ce"
GABINETE_LOTACAO = re.compile(r"^\s*GABINETE\s+(?:DO\s+|DA\s+)?DEPUTAD[OA]\s+(.+)$", re.I)
GABINETE_DIAS = 30   # o gabinete (≈170 páginas) só é relido quando sai mês novo ou a foto passa desta idade
TIMEOUT = 20
TIMEOUT_CSV = 90
EM_PARALELO = 2

TABELAS = {  # tabela em numero.php -> (sigla, descrição)
    "projeto_lei": ("PL", "Projeto de Lei"),
    "projeto_compl": ("PLC", "Projeto de Lei Complementar"),
    "projeto_emen": ("PEC", "Proposta de Emenda à Constituição"),
    "projeto_decre": ("PDL", "Projeto de Decreto Legislativo"),
    "projeto_reso": ("PR", "Projeto de Resolução"),
    "projeto_indi": ("IND", "Projeto de Indicação"),
}
TABELAS_GOVERNO = {"projeto_mens": ("MSG", "Mensagem do Poder Executivo")}   # autor "PODER EXECUTIVO": vai para governo_<ano>.json
ligar = partial(nucleo_identidades.ligar_nomes, uf=UF)


def decodificar(conteudo: bytes, codificacao: str | None = None) -> str:
    if codificacao:
        return conteudo.decode(codificacao, errors="replace")
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252", errors="replace")


baixar = partial(comum.baixar, timeout=TIMEOUT)


def iso_data(texto: str) -> str | None:
    texto = (texto or "").strip()
    for formato in ("%d/%m/%Y", "%d.%m.%y", "%d.%m.%Y"):
        try:
            return datetime.strptime(texto, formato).date().isoformat()
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------- deputados

def cartoes(html: str) -> list[dict]:
    """Cartões da página de deputados; os do bloco "Suplentes em Exercício" saem com titular False."""
    corte = html.find("Suplentes em Exerc")
    lista = []
    for m in re.finditer(r'<div\s+class="deputado_card[^"]*"(.*?)</div>', html, re.S):
        bloco = m.group(1)
        link = re.search(r'<a href="https?://[^/"]+/deputados/([a-z0-9\-]+)"[^>]*>(.*?)</a>', bloco, re.S)
        if not link:
            continue
        foto = re.search(r'src="([^"]+)"', bloco)
        partido = re.search(r'deputado_card--partido[^>]*>(.*?)</p>', bloco, re.S)
        lista.append({"id": link.group(1), "nome": comum.limpar(link.group(2)), "foto": foto.group(1) if foto else None,
                      "partido": comum.sigla_partido(comum.limpar(partido.group(1))) if partido else None,
                      "titular": not (corte >= 0 and m.start() > corte)})
    return lista


def campo_ficha(html: str, rotulo: str) -> str | None:
    m = re.search(rf'<span class="font-weight-bold">\s*{rotulo}\s*</span>\s*<span[^>]*>(.*?)</span>', html, re.S)
    valor = comum.limpar(m.group(1)) if m else ""
    return valor if valor and valor != "-" else None


def ficha(html: str) -> dict:
    email = campo_ficha(html, "E-mails")
    achado = re.search(r"[\w.+-]+@[\w.-]+\.\w+", email or "")
    return {"nomeCivil": campo_ficha(html, "Nome Completo"), "email": comum.email(achado.group(0)) if achado else None}


def coletar_deputados(s) -> list[dict]:
    lista = cartoes(decodificar(baixar(s, LISTA_URL), "utf-8"))
    if not lista:
        raise RuntimeError("página de deputados sem cartões")

    def completar(d):
        url = f"{SITE}/deputados/{d['id']}"
        try:
            dados = ficha(decodificar(baixar(s, url), "utf-8"))
        except Exception as e:
            comum.avisar(f"CE: ficha de {d['id']}: {e}")
            dados = {"nomeCivil": None, "email": None}
        return {"id": d["id"], "nome": d["nome"], "nomeCivil": dados["nomeCivil"], "foto": d["foto"], "email": dados["email"],
                "titular": d["titular"], "partido": d["partido"], "fonte": url}

    with ThreadPoolExecutor(EM_PARALELO) as ex:
        deputados = list(ex.map(completar, lista))
    comum.salvar(PASTA / "deputados.json", {"fonte": LISTA_URL, "host": None, "legislatura": LEGISLATURA, "deputados": deputados})
    print(f"CE: {len(deputados)} deputados ({sum(d['titular'] for d in deputados)} titulares)")
    return deputados


# ---------------------------------------------------------------- CSVs do portal (VDP, remuneração, diárias)

def linhas_csv(texto: str, cabecalho_em: str) -> list[dict]:
    """Linhas do CSV com ';' como dicts de cabeçalho sem acento; ignora o que vem antes da linha com `cabecalho_em`."""
    todas = list(csv.reader(io.StringIO(texto), delimiter=";"))
    inicio = next((i for i, linha in enumerate(todas) if cabecalho_em in [comum.sem_acento(c).upper() for c in linha]), None)
    if inicio is None:
        return []
    cab = [comum.sem_acento(c).upper() for c in todas[inicio]]
    return [dict(zip(cab, linha, strict=False)) for linha in todas[inicio + 1:] if any(c.strip() for c in linha)]


def itens_vdp(linhas: list[dict], ligacao: dict, fonte: str) -> tuple[list[dict], set]:
    itens, sem_par = [], set()
    for linha in linhas:
        nome = linha.get("DEPUTADO", "")
        pid = ligacao.get(nome)
        if not pid:
            sem_par.add(comum.nome_limpo(nome))
            continue
        periodo = (linha.get("PERIODO") or "").split("/")
        itens.append({"idDeputado": pid, "mes": int(periodo[0]) if periodo[0].isdigit() else None,
                      "categoria": comum.compactar(linha.get("DESCRICAO")),
                      **comum.fornecedor(linha.get("CREDOR"), linha.get("CNPJ")), "valor": comum.valor_br(linha.get("VALOR")), "empenho": linha.get("EMPENHO") or None,
                      "descricao": " ".join((linha.get("DESCRICAO") or "").split()) or None, "fonte": fonte})
    return itens, sem_par


def meses_do_ano(ano: int) -> range:
    hoje = date.today()
    return range(1, (hoje.month if ano == hoje.year else 12) + 1)


def coletar_por_ano(s, nome_arquivo: str, fonte: str, ano_inicial: int, dia_por_mes: bool, baixar_periodo, montar) -> set:
    """Baixa cada mês (ou o ano) e grava <nome_arquivo>_<ano>.json; anos passados que já existem não são baixados de novo."""
    sem_par = set()
    for ano in range(ano_inicial, date.today().year + 1):
        destino = PASTA / f"{nome_arquivo}_{ano}.json"
        if ano < date.today().year and destino.exists():
            continue
        periodos = list(meses_do_ano(ano)) if dia_por_mes else [None]

        def um(mes, ano=ano):
            try:
                return montar(ano, mes, baixar_periodo(s, ano, mes))
            except Exception as e:
                comum.avisar(f"CE: {nome_arquivo} {ano}{f'-{mes:02d}' if mes else ''}: {e}")
                return [], set()

        with ThreadPoolExecutor(EM_PARALELO) as ex:
            resultados = list(ex.map(um, periodos))
        itens = [i for r, _ in resultados for i in r]
        for _, sp in resultados:
            sem_par |= sp
        if itens or ano == date.today().year:
            comum.salvar(destino, {"coletadoEm": date.today().isoformat(), "fonte": fonte, "itens": itens})
            print(f"CE: {nome_arquivo} {ano}: {len(itens)} itens")
    return sem_par


def coletar_vdp(s, deputados: list[dict]) -> None:
    def baixar_mes(s, ano, mes):
        return decodificar(baixar(s, f"{TRANSP}/despesas/verba-desempenho-parlamentar/csv?mes={mes}&ano={ano}", timeout=TIMEOUT_CSV))

    def montar(ano, mes, texto):
        linhas = linhas_csv(texto, "DEPUTADO")
        ligacao = ligar({linha["DEPUTADO"] for linha in linhas}, deputados)
        return itens_vdp(linhas, ligacao, f"{VDP_PAGINA}?mes={mes}&ano={ano}")

    sem_par = coletar_por_ano(s, "verbas", VDP_PAGINA, ANO_VDP, True, baixar_mes, montar)
    if sem_par:
        comum.avisar(f"CE: VDP sem deputado atual ({len(sem_par)}): {sorted(sem_par)[:12]}...")


def itens_remuneracao(linhas: list[dict], ligacao: dict, ano: int, mes: int) -> tuple[list[dict], set]:
    itens, sem_par = [], set()
    for linha in linhas:
        if (linha.get("CATEGORIA") or "").strip().upper() != "DEPUTADOS":
            continue
        pid = ligacao.get(linha.get("NOME", ""))
        if not pid:
            sem_par.add(linha.get("NOME", ""))
            continue
        componentes = {"descontosLegais": comum.valor_br(linha.get("DESCONTOS LEGAIS")),
                       "abatimentoTeto": comum.valor_br(linha.get('ABATIMENTO EM FUNCAO DO "TETO" CONSTITUCIONAL')),
                       "decimoTerceiro": comum.valor_br(linha.get("13O SAL / ADTO 13O SAL")),
                       "descontosDecimoTerceiro": comum.valor_br(linha.get("DESCONTOS ADTO 13O SAL"))}
        itens.append({"idDeputado": pid, "mes": mes, "bruto": comum.valor_br(linha.get("REMUNERACAO BRUTA")),
                      "liquido": comum.valor_br(linha.get("REMUNERACAO LIQUIDA")),
                      "componentes": {k: v for k, v in componentes.items() if v}, "fonte": f"{PESSOAL_PAGINA}?mes={mes:02d}&ano={ano}"})
    return itens, sem_par


def coletar_remuneracao(s, deputados: list[dict]) -> None:
    def baixar_mes(s, ano, mes):
        return decodificar(baixar(s, f"{PESSOAL_PAGINA}/csv?mes={mes:02d}&ano={ano}", timeout=TIMEOUT_CSV))

    def montar(ano, mes, texto):
        linhas = linhas_csv(texto, "NOME")
        ligacao = ligar({linha.get("NOME", "") for linha in linhas if (linha.get("CATEGORIA") or "").upper() == "DEPUTADOS"}, deputados)
        return itens_remuneracao(linhas, ligacao, ano, mes)

    sem_par = coletar_por_ano(s, "remuneracao", PESSOAL_PAGINA, ANO_REMUNERACAO, True, baixar_mes, montar)
    if sem_par:
        comum.avisar(f"CE: remuneração sem deputado atual ({len(sem_par)}): {sorted(sem_par)[:12]}")


def itens_diarias(linhas: list[dict], ligacao: dict, ano: int) -> tuple[list[dict], set]:
    itens, sem_par = [], set()
    for linha in linhas:
        nome = linha.get("BENEFICIARIO", "")
        pid = ligacao.get(nome)
        if not pid:
            sem_par.add(nome)
            continue
        itens.append({"idDeputado": pid, "data": iso_data(linha.get("DATA PAGAMENTO")), "destino": None,
                      "motivo": " ".join((linha.get("DESCRICAO") or "").split()) or None, "valor": comum.valor_br(linha.get("VALOR")),
                      "empenho": linha.get("EMPENHO") or None, "fonte": f"{DIARIAS_PAGINA}?ano={ano}"})
    return itens, sem_par


def coletar_diarias(s, deputados: list[dict]) -> None:
    def baixar_ano(s, ano, mes):
        return decodificar(baixar(s, f"{DIARIAS_PAGINA}?ano={ano}&export=csv", timeout=TIMEOUT_CSV))

    def montar(ano, mes, texto):
        linhas = linhas_csv(texto, "BENEFICIARIO")
        ligacao = ligar({linha.get("BENEFICIARIO", "") for linha in linhas}, deputados)
        return itens_diarias(linhas, ligacao, ano)

    coletar_por_ano(s, "diarias", DIARIAS_PAGINA, ANO_REMUNERACAO, False, baixar_ano, montar)


# ---------------------------------------------------------------- votações nominais

def votacoes_da_pagina(html: str) -> list[dict]:
    """Linhas da tabela de votações: sessão, data, matéria e os links do PDF e do XLSX."""
    lista = []
    for tr in re.findall(r"<tr>(.*?)</tr>", html, re.S):
        xlsx = re.search(r'href="([^"]*votacao_nominal_materia_csv/([^"/]+)\.xlsx)"', tr)
        if not xlsx:
            continue
        pdf = re.search(r'href="([^"]*votacao_nominal_materia/[^"]+\.pdf)"', tr)
        celulas = [comum.limpar(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        lista.append({"id": xlsx.group(2), "xlsx": xlsx.group(1), "pdf": pdf.group(1) if pdf else xlsx.group(1),
                      "sessao": celulas[2] if len(celulas) > 2 else None, "data": iso_data(celulas[3]) if len(celulas) > 3 else None,
                      "materia": celulas[4] if len(celulas) > 4 else None})
    return lista


def tipo_da_materia(texto: str) -> tuple[str, str | None]:
    t = comum.sem_acento(texto)
    for chave, sigla, nome in [("proposta de emenda", "PEC", "Proposta de Emenda à Constituição"),
                               ("lei complementar", "PLC", "Projeto de Lei Complementar"), ("projeto de lei", "PL", "Projeto de Lei"),
                               ("decreto legislativo", "PDL", "Projeto de Decreto Legislativo"), ("resolucao", "PR", "Projeto de Resolução"),
                               ("veto", "VET", "Veto"), ("requerimento", "REQ", "Requerimento"), ("indicacao", "IND", "Indicação")]:
        if chave in t[:120]:
            return sigla, nome
    return "MAT", None


def voto_normalizado(texto: str) -> str | None:
    t = comum.sem_acento(re.sub(r"\(.*?\)", "", texto or ""))
    return {"sim": "sim", "nao": "não", "abstencao": "abstenção"}.get(t)


def votacao_do_xlsx(linhas: list[dict]) -> dict | None:
    """Cabeçalho (data, resultado, matéria) e votos [(nome, partido, voto)] de um "RELATÓRIO DE VOTAÇÃO"."""
    cabecalho = " ".join(linha.get("A", "") for linha in linhas[:8])
    data = re.search(r"Data:\s*(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})", cabecalho)
    resultado = re.search(r"Resultado:\s*([A-Za-zÀ-ú]+)", cabecalho)
    materia = next((linha["A"] for linha in linhas[:8] if linha.get("A", "").upper().startswith(("MATERIA", "MATÉRIA"))), "")
    numero = re.search(r"(\d+)\s*/\s*(\d{4})\s*[-–—]\s*(.*)", materia, re.S)
    votos, apuracao = [], {}
    for linha in linhas:
        if linha.get("A", "").upper().startswith("APURA"):
            apuracao = {"sim": linha.get("D"), "nao": linha.get("E"), "abstencao": linha.get("F")}
        if not linha.get("B") or not linha.get("A", "").isdigit():
            continue
        voto = next((voto_normalizado(linha[c]) for c in "DEF" if linha.get(c) and voto_normalizado(linha[c])), None)
        if voto:
            votos.append((linha["B"], linha.get("C"), voto))
    if not votos:
        return None
    tipo, descricao = tipo_da_materia(numero.group(3) if numero else materia)
    return {"data": iso_data("/".join(data.groups())) if data else None, "aprovada": (resultado.group(1).lower().startswith("aprov") if resultado else None),
            "resultado": resultado.group(1).capitalize() if resultado else None, "votos": votos, "apuracao": apuracao,
            "numero": numero.group(1) if numero else None, "ano": int(numero.group(2)) if numero else None,
            "tipo": tipo, "tipoDescricao": descricao, "ementa": " ".join((numero.group(3) if numero else materia).split())}


def coletar_votacoes(s, deputados: list[dict]) -> None:
    lista = votacoes_da_pagina(decodificar(baixar(s, VOTACOES_URL), "utf-8"))
    if not lista:
        raise RuntimeError("página de votações nominais sem matérias")
    existente = comum.ler(PASTA / "votacoes.json", {"votacoes": {}})["votacoes"]
    materias = comum.ler(PASTA / "materias_votadas.json", {})
    novas = [v for v in lista if v["id"] not in existente]

    def uma(v):
        try:
            return v, votacao_do_xlsx(comum.xlsx_linhas(baixar(s, v["xlsx"])))
        except Exception as e:
            comum.avisar(f"CE: votação {v['id']}: {e}")
            return v, None

    with ThreadPoolExecutor(EM_PARALELO) as ex:
        resultados = list(ex.map(uma, novas))
    sem_par = set()
    for v, dados in resultados:
        if not dados:
            continue
        ligacao = ligar({n for n, _, _ in dados["votos"]}, deputados, sem_nome=True)
        sem_par |= {n for n, _, _ in dados["votos"] if ligacao.get(n) == nucleo_identidades.SEM_NOME}
        votos = [[ligacao[n], voto] for n, _, voto in dados["votos"] if n in ligacao]
        contagem = {k: int(dados["apuracao"][k]) if str(dados["apuracao"].get(k) or "").isdigit() else sum(1 for _, _, x in dados["votos"] if x == nome)
                    for k, nome in (("sim", "sim"), ("nao", "não"), ("abstencao", "abstenção"))}
        existente[v["id"]] = {"data": dados["data"] or v["data"], "idMateria": v["id"], "aprovada": dados["aprovada"],
                              "resultado": dados["resultado"], "sim": contagem["sim"], "nao": contagem["nao"],
                              "abstencoes": contagem["abstencao"], "votos": votos, "fonte": v["pdf"]}
        materias[v["id"]] = {"tipo": dados["tipo"], "tipoDescricao": dados["tipoDescricao"], "numero": dados["numero"],
                             "ano": dados["ano"], "ementa": dados["ementa"]}
    comum.salvar(PASTA / "votacoes.json", {"fonte": VOTACOES_URL, "votacoes": existente})
    comum.salvar(PASTA / "materias_votadas.json", materias)
    print(f"CE: {len(existente)} votações nominais ({len(novas)} novas de {len(lista)} na página)")
    if sem_par:
        comum.avisar(f"CE: votos sem deputado da lista ({len(sem_par)}): {sorted(sem_par)}")


# ---------------------------------------------------------------- proposições

def ultima_pagina(html: str) -> int:
    m = re.search(r"absolutepage=(\d+)'>&Uacute;ltima", html)
    return int(m.group(1)) if m else 1


def campo_proposicao(bloco: str, rotulo: str) -> str:
    m = re.search(rf"<b>{re.escape(rotulo)}</b></font>(?:&nbsp;)?<br>\s*<font[^>]*>(.*?)</font>", bloco, re.S)
    return m.group(1) if m else ""


def movimento(linha: str) -> dict:
    """"Em 02.02.23 - Departamento Legislativo" -> {"data": "2023-02-02", "texto": "Departamento Legislativo"}; linha sem data fica só com o texto."""
    m = re.match(r"(?i)\s*em\s+(\d\d[./]\d\d[./]\d{2,4})\s*-\s*(.*)", linha, re.S)
    return {"data": iso_data(m.group(1).replace("/", ".")), "texto": m.group(2).strip()} if m else {"data": None, "texto": linha}


def proposicoes_da_pagina(html: str) -> list[dict]:
    itens = []
    for bloco in html.split("N&ordm; do Proj.:")[1:]:
        cel = re.search(r"</b></font><br>\s*<font[^>]*>(.*?)</font>", bloco, re.S)
        num = re.search(r"(\d+)\s*/\s*(\d{2,4})", comum.limpar(cel.group(1))) if cel else None
        if not num:
            continue
        ano = int(num.group(2))
        ano += 2000 if ano < 100 else 0
        ementa_html = campo_proposicao(bloco, "Ementa:")
        link = re.search(r"href=['\"]([^'\"]+)['\"]", ementa_html)
        trecho = re.search(r"Localiza&ccedil;&atilde;o:</b></font>.*?<br>\s*<font[^>]*>(.*?)</font>", bloco, re.S)
        movimentos = [comum.limpar(x) for x in re.split(r"<br\s*/?>", trecho.group(1))] if trecho else []
        lei = comum.limpar(campo_proposicao(bloco, "Lei:"))
        obs = comum.limpar(campo_proposicao(bloco, "OBS:"))
        situacao = f"Lei {lei}" if lei and lei != "-" else (movimentos[-1] if movimentos else (obs if obs and obs != "-" else None))
        movimentos = [movimento(x) for x in movimentos if x]
        itens.append({"numero": int(num.group(1)), "ano": ano, "autor": comum.limpar(campo_proposicao(bloco, "Autor:")),
                      "dataApresentacao": iso_data(comum.limpar(campo_proposicao(bloco, "Entrada:"))), "ementa": comum.limpar(ementa_html),
                      "linkTexto": link.group(1) if link else None, "situacao": situacao, "movimentos": movimentos})
    return itens


def autores(texto: str) -> list[str]:
    """Nomes do campo Autor ("A, COAUTORIA: B", "AUTORIA: DEPUTADO C.")."""
    partes = re.split(r"\s*[,;/]\s*|\s+E\s+|(?i:\s*COAUTOR(?:IA|ES)\s*:?\s*|\s*AUTORIA\s*:\s*)", texto or "")
    return [nome for p in partes if (nome := re.sub(r"(?i)^DEPUTAD[OA]\s+", "", p.strip()).strip(" ."))]


def coletar_proposicoes(s, deputados: list[dict]) -> None:
    brutos = {}
    sem_par = set()
    for tabela, (sigla, descricao) in (TABELAS | TABELAS_GOVERNO).items():
        for opcao in ("T", "D"):
            base = f"{PROPOSICOES}?nome=31_legislatura&tabela={tabela}&opcao={opcao}"
            try:
                primeira = decodificar(baixar(s, base), "utf-8")
            except Exception as e:
                comum.avisar(f"CE: proposições {tabela}/{opcao}: {e}")
                continue
            paginas = {1: primeira}

            def pagina(n, base=base, tabela=tabela, opcao=opcao):
                try:
                    return n, decodificar(baixar(s, f"{base}&absolutepage={n}"), "utf-8")
                except Exception as e:
                    comum.avisar(f"CE: proposições {tabela}/{opcao} página {n}: {e}")
                    return n, ""

            with ThreadPoolExecutor(EM_PARALELO) as ex:
                paginas.update(ex.map(pagina, range(2, ultima_pagina(primeira) + 1)))
            for h in paginas.values():
                for p in proposicoes_da_pagina(h):
                    if p["ano"] > date.today().year and p["dataApresentacao"]:   # erro de digitação na fonte ("75/2075" entrado em 2025)
                        p["ano"] = int(p["dataApresentacao"][:4])
                    if p["ano"] >= ANO_PROPOSICOES:
                        brutos[(sigla, p["numero"], p["ano"])] = {**p, "tipo": sigla, "tipoDescricao": descricao, "emTramitacao": opcao == "T",
                                                                 "fonte": base}
            print(f"CE: proposições {tabela}/{opcao}: {len(paginas)} páginas")
    siglas_governo = {sigla for sigla, _ in TABELAS_GOVERNO.values()}
    governo = {k: brutos.pop(k) for k in [k for k in brutos if k[0] in siglas_governo]}
    ligacao = ligar({a for p in brutos.values() for a in autores(p["autor"])}, deputados)
    por_ano: dict[int, dict] = {}
    for (sigla, numero, ano), p in sorted(brutos.items()):
        ids = sorted({ligacao[a] for a in autores(p["autor"]) if a in ligacao})
        if not ids:
            sem_par.add(p["autor"])
            continue
        por_ano.setdefault(ano, {})[f"{sigla}-{numero}-{ano}"] = {
            "tipo": sigla, "tipoDescricao": p["tipoDescricao"], "numero": numero, "ano": ano, "dataApresentacao": p["dataApresentacao"],
            "ementa": p["ementa"], "situacao": p["situacao"], "emTramitacao": p["emTramitacao"], "linkTexto": p["linkTexto"],
            **({"movimentos": p["movimentos"]} if p.get("movimentos") else {}), "idsAutores": ids, "idsDeputados": ids, "fonte": p["fonte"]}
    for ano, materias in por_ano.items():
        comum.salvar(PASTA / f"materias_{ano}.json", {"coletadoEm": date.today().isoformat(), "fonte": PROPOSICOES, "materias": materias})
    do_governo: dict[int, dict] = {}
    for (sigla, numero, ano), p in sorted(governo.items()):
        do_governo.setdefault(ano, {})[f"{sigla}-{numero}-{ano}"] = {
            "tipo": sigla, "tipoDescricao": p["tipoDescricao"], "numero": numero, "ano": ano, "dataApresentacao": p["dataApresentacao"],
            "ementa": p["ementa"], "situacao": p["situacao"], "linkTexto": p["linkTexto"], "fonte": p["fonte"]}
    for ano, materias in do_governo.items():
        comum.salvar(PASTA / f"governo_{ano}.json", {"coletadoEm": date.today().isoformat(), "fonte": PROPOSICOES, "materias": materias})
    print(f"CE: {sum(len(m) for m in por_ano.values())} projetos de deputados em {len(por_ano)} anos ({len(brutos)} lidos)")
    if sem_par:
        comum.avisar(f"CE: autores sem deputado da lista ({len(sem_par)}): {sorted(sem_par)[:15]}")


# ---------------------------------------------------------------- despesas do órgão e regras da verba

def tipo_orgao(especie: str | None) -> str:
    return "ata_registro" if re.search(r"ATA\s+DE\s+REGISTRO", especie or "", re.I) else "contrato"


def itens_do_orgao(linhas: list[dict]) -> dict:
    """{id: item} dos contratos da API; a API repete a linha por lote, então vale o id_contrato. Fiscal e gestor (servidores) ficam de fora."""
    itens = {}
    for lin in linhas:
        if not lin.get("id_contrato"):
            continue
        especie = comum.compactar(lin.get("especie_contrato"))
        inicio, fim = (comum.data_plausivel(comum.data_br_iso(lin.get(f"{c}vigencia_contrato"))) for c in ("inicio", "fim"))
        iid, item = comum.item_orgao(
            FONTE_ID, tipo_orgao(especie), str(lin["id_contrato"]), fornecedor_nome=lin.get("contratado_contrato"),
            documento=lin.get("cpfcnpj_contrato"), valor=lin.get("valorvencedor_contrato"), objeto=lin.get("objeto_contrato"),
            inicio=inicio, fim=fim,
            numero=f"{lin.get('numero_contrato')}/{lin.get('ano_contrato')}", fonte=CONTRATOS_PAGINA, especie=especie,
            aditivos=len(lin.get("aditivos") or []))
        itens[iid] = item
    return itens


def contratos_do_ano(s, ano: int) -> list[dict]:
    linhas, pagina = [], 1
    while True:
        r = comum.get(s, CONTRATOS_API, TIMEOUT, params={"ano_contrato": ano, "page": pagina}).json()
        linhas += r.get("data") or []
        if pagina >= ((r.get("pagination") or {}).get("last_page") or 1):
            return linhas
        pagina += 1


def coletar_orgao(s) -> None:
    hoje = date.today()
    for ano in range(ANO_ORGAO, hoje.year + 1):
        arq = PASTA / f"orgao_{ano}.json"
        if comum.ano_encerrado(ano, hoje, arq):
            continue
        itens = itens_do_orgao(contratos_do_ano(s, ano))
        if not itens and comum.ler(arq, {}).get("itens"):
            comum.avisar(f"CE: contratos {ano}: API devolveu lista vazia; mantém o arquivo anterior")
            continue
        comum.salvar(arq, {"coletadoEm": hoje.isoformat(), "fonte": CONTRATOS_PAGINA, "itens": itens})
        print(f"CE: {ano} contratos e atas do órgão {len(itens)}")


def regras_da_vdp(html: str) -> dict | None:
    """Normativos da VDP listados na página ("<a href=PDF>Título</a> (vigente)"); url e ano = o vigente mais novo."""
    docs = []
    for url, titulo, estado in re.findall(r'<li>\s*<a[^>]*href="([^"]+)"[^>]*>([^<]*)</a>(?:\s|&nbsp;)*\(([^)]+)\)', html, re.S):
        nome = comum.limpar(titulo)
        anos = re.findall(r"(?:19|20)\d\d", nome)
        docs.append({"titulo": nome, "url": url, "ano": int(anos[-1]) if anos else None, "vigente": "vigente" in estado.lower()})
    vigentes = [d for d in docs if d["vigente"] and d["ano"]]
    if not vigentes:
        return None
    atual = max(vigentes, key=lambda d: d["ano"])
    return {"url": atual["url"], "ano": atual["ano"], "titulo": atual["titulo"], "fonte": VDP_PAGINA, "documentos": docs}


def coletar_regras(s) -> None:
    regra = regras_da_vdp(decodificar(baixar(s, VDP_PAGINA), "utf-8"))
    if not regra:
        raise RuntimeError("nenhum normativo vigente na página da VDP; mantém o arquivo anterior")
    comum.salvar(PASTA / "regras_ressarcimento.json", regra)


# ---------------------------------------------------------------- gabinete

def registros_pessoal(html: str) -> list[list[str]]:
    """Campos do modal de cada linha (base64 em latin-1, separados por "_"): matrícula, nome, lotação, situação, cargo, nível, ...,
    ano, mês, ... O documento do servidor, que também vem ali, não é guardado."""
    saida = []
    for b in re.findall(r'data-bs-remuneracao="([^"]+)"', html):
        try:
            saida.append(base64.b64decode(b).decode("latin-1").split("_"))
        except ValueError:
            continue
    return [r for r in saida if len(r) >= 10]


def servidores_do_gabinete(registros: list[list[str]], deputados: list[dict]) -> list[dict]:
    """Servidores lotados em "GABINETE DEPUTADO(A) <nome>"; só com lotação ligada a um único deputado (`ligar`). Sem valores."""
    lotacoes = {r[2]: m.group(1).strip() for r in registros if (m := GABINETE_LOTACAO.match(r[2] or ""))}
    ligados = ligar(set(lotacoes.values()), deputados)
    itens = {}
    for r in registros:
        id_dep = ligados.get(lotacoes.get(r[2]))
        if id_dep and r[0] and r[1]:
            itens[r[0]] = {"idDeputado": id_dep, "matricula": r[0], "nome": " ".join(r[1].split()),
                           "simbolo": comum.compactar(r[5].strip("- ")) or comum.compactar(r[4]), "cargo": comum.compactar(r[4])}
    return sorted(itens.values(), key=lambda i: (i["idDeputado"], i["simbolo"] or "", i["nome"], i["matricula"]))


def ultima_pagina_pessoal(html: str) -> int:
    return max([int(n) for n in re.findall(r"[?&;]page=(\d+)", html)] or [1])


def coletar_gabinete(s, deputados: list[dict]) -> None:
    arq = PASTA / "gabinete.json"
    anterior = comum.ler(arq, {})
    primeira = decodificar(baixar(s, PESSOAL_PAGINA), "utf-8")
    regs = registros_pessoal(primeira)
    if not regs:
        raise RuntimeError("página de pessoal sem registros; mantém o arquivo anterior")
    ano, mes = int(regs[0][8]), int(regs[0][9])
    hoje = date.today()
    if (anterior.get("ano"), anterior.get("mes")) == (ano, mes) and anterior.get("coletadoEm") and \
            (hoje - date.fromisoformat(anterior["coletadoEm"])).days < GABINETE_DIAS:
        return

    def pagina(n):
        return decodificar(baixar(s, PESSOAL_PAGINA, {"mes": f"{mes:02d}", "ano": ano, "page": n}), "utf-8")

    primeira = pagina(1)   # a página sem filtro não traz os links de paginação
    regs = registros_pessoal(primeira)
    with ThreadPoolExecutor(EM_PARALELO) as ex:
        for h in ex.map(pagina, range(2, ultima_pagina_pessoal(primeira) + 1)):
            regs += registros_pessoal(h)
    itens = servidores_do_gabinete(regs, deputados)
    if not itens:
        raise RuntimeError("nenhum servidor ligado a gabinete de deputado; mantém o arquivo anterior")
    comum.salvar(arq, {"coletadoEm": hoje.isoformat(), "ano": ano, "mes": mes, "fonte": f"{PESSOAL_PAGINA}?mes={mes:02d}&ano={ano}", "itens": itens})
    print(f"CE: gabinetes {len(itens)} servidores de {len({i['idDeputado'] for i in itens})} deputados ({mes:02d}/{ano})")


# ---------------------------------------------------------------- execução

def coletar() -> None:
    s = comum.sessao()
    deputados = coletar_deputados(s)
    comum.rodar_etapas(UF, [("verba", lambda: coletar_vdp(s, deputados)), ("votações", lambda: coletar_votacoes(s, deputados)),
                            ("proposições", lambda: coletar_proposicoes(s, deputados)), ("remuneração", lambda: coletar_remuneracao(s, deputados)),
                            ("diárias", lambda: coletar_diarias(s, deputados)), ("contratos e atas", lambda: coletar_orgao(s)),
                            ("regras da VDP", lambda: coletar_regras(s)), ("gabinete", lambda: coletar_gabinete(s, deputados))])


# ---------------------------------------------------------------- contratos (amostras reduzidas das respostas reais)

def _recortar_lista(html: str) -> str:
    inicio = [m.start() for m in re.finditer(r'<div\s+class="deputado_card', html)]
    corte = html.find("Suplentes em Exerc")
    titulares = [i for i in inicio if corte < 0 or i < corte][:3]
    suplentes = [i for i in inicio if corte >= 0 and i > corte][:2]
    pedacos = [html[i: html.find("</div>", i) + 6] for i in titulares]
    if suplentes:
        pedacos.append(html[corte - 10: corte + 60])
        pedacos += [html[i: html.find("</div>", i) + 6] for i in suplentes]
    return "\n".join(pedacos)


def _contrato_deputados(ctx):
    s = comum.sessao()
    lista = decodificar(baixar(s, LISTA_URL), "utf-8")
    primeiro = cartoes(lista)[0]["id"]
    pagina = decodificar(baixar(s, f"{SITE}/deputados/{primeiro}"), "utf-8")
    inicio = pagina.index("Nome Completo")
    return {"lista": _recortar_lista(lista), "ficha": pagina[inicio - 200: inicio + 3600]}


def _conferir_deputados(registro):
    falhas = []
    lista = cartoes(registro["lista"])
    if not lista or not all(d["id"] and d["nome"] and d["partido"] and d["foto"] for d in lista):
        falhas.append("cartões de deputados sem slug, nome, partido ou foto")
    if not any(not d["titular"] for d in lista):
        falhas.append("bloco de suplentes não reconhecido")
    dados = ficha(registro["ficha"])
    if not dados["nomeCivil"]:
        falhas.append("ficha sem 'Nome Completo'")
    return falhas, [] if dados["email"] else ["ficha sem e-mail"]


def _contrato_vdp(ctx):
    texto = decodificar(baixar(comum.sessao(), f"{TRANSP}/despesas/verba-desempenho-parlamentar/csv?mes=10&ano=2026", timeout=TIMEOUT_CSV))
    return {"csv": "\n".join(texto.splitlines()[:6])}


def _conferir_vdp(registro):
    linhas = linhas_csv(registro["csv"], "DEPUTADO")
    falhas = []
    if not linhas:
        return ["CSV da VDP sem cabeçalho DEPUTADO ou sem linhas"], []
    falhas += comum.faltando(linhas[0], ("PERIODO", "EMPENHO", "DESCRICAO", "CNPJ", "CREDOR", "VALOR"), "CSV da VDP")
    if comum.valor_br(linhas[0].get("VALOR")) is None:
        falhas.append("VALOR da VDP ilegível")
    return falhas, []


def _contrato_pessoal(ctx):
    texto = decodificar(baixar(comum.sessao(), f"{PESSOAL_PAGINA}/csv?mes=09&ano=2026", timeout=TIMEOUT_CSV))
    linhas = texto.splitlines()
    return {"csv": "\n".join(linhas[:1] + [linha for linha in linhas if ";DEPUTADOS;" in linha][:2])}


def _conferir_pessoal(registro):
    linhas = linhas_csv(registro["csv"], "NOME")
    falhas = []
    if not linhas:
        return ["CSV de pessoal sem cabeçalho NOME ou sem linhas de deputados"], []
    falhas += comum.faltando(linhas[0], ("CATEGORIA", "REMUNERACAO BRUTA", "REMUNERACAO LIQUIDA"), "CSV de pessoal")
    itens, _ = itens_remuneracao(linhas, {linha["NOME"]: "x" for linha in linhas}, 2026, 9)
    if not itens or itens[0]["bruto"] is None:
        falhas.append("remuneração bruta de deputado ilegível")
    return falhas, []


def _contrato_diarias(ctx):
    texto = decodificar(baixar(comum.sessao(), f"{DIARIAS_PAGINA}?ano=2026&export=csv", timeout=TIMEOUT_CSV))
    return {"csv": "\n".join(texto.splitlines()[:4])}


def _conferir_diarias(registro):
    linhas = linhas_csv(registro["csv"], "BENEFICIARIO")
    if not linhas:
        return ["CSV de diárias sem cabeçalho BENEFICIÁRIO ou sem linhas"], []
    falhas = [f"CSV de diárias sem a coluna {c}" for c in ("DESCRICAO", "DATA PAGAMENTO", "VALOR") if c not in linhas[0]]
    itens, _ = itens_diarias(linhas, {linha["BENEFICIARIO"]: "x" for linha in linhas}, 2026)
    if not itens or itens[0]["data"] is None or itens[0]["valor"] is None:
        falhas.append("data ou valor de diária ilegível")
    return falhas, []


def _contrato_votacoes_lista(ctx):
    html = decodificar(baixar(comum.sessao(), VOTACOES_URL), "utf-8")
    inicio = html.index("<table")
    linhas = [m.start() for m in re.finditer(r"<tr>", html[inicio:])]
    return {"html": html[inicio: inicio + linhas[3] + 2000 if len(linhas) > 3 else inicio + 4000]}


def _conferir_votacoes_lista(registro):
    lista = votacoes_da_pagina(registro["html"] + "</td></tr>")
    falhas = []
    if not lista:
        return ["tabela de votações nominais sem links de XLSX"], []
    falhas += ["linha de votação sem id, data, matéria ou PDF" for v in lista if not (v["id"] and v["data"] and v["materia"] and v["pdf"])]
    return falhas, []


def _contrato_votacao_xlsx(ctx):
    s = comum.sessao()
    lista = votacoes_da_pagina(decodificar(baixar(s, VOTACOES_URL), "utf-8"))
    linhas = comum.xlsx_linhas(baixar(s, lista[0]["xlsx"]))
    return {"linhas": linhas[:14] + [linha for linha in linhas if linha.get("A", "").upper().startswith("APURA")]}


def _conferir_votacao_xlsx(registro):
    dados = votacao_do_xlsx(registro["linhas"])
    if not dados:
        return ["XLSX de votação sem data ou sem votos"], []
    falhas = []
    if not dados["numero"] or not dados["ano"]:
        falhas.append("matéria sem número/ano")
    if dados["aprovada"] is None:
        falhas.append("resultado da votação não reconhecido")
    if not {"sim", "não"} & {v for _, _, v in dados["votos"]}:
        falhas.append("nenhum voto SIM ou NÃO")
    return falhas, []


def _contrato_proposicoes(ctx):
    html = decodificar(baixar(comum.sessao(), f"{PROPOSICOES}?nome=31_legislatura&tabela=projeto_lei&opcao=D", timeout=TIMEOUT), "utf-8")
    pos = html.index("&Uacute;ltima")
    blocos = [m.start() for m in re.finditer(r"N&ordm; do Proj\.:", html)]
    fim = blocos[2] if len(blocos) > 2 else len(html)
    return {"html": html[max(0, pos - 120): pos + 40] + "\n" + html[blocos[0] - 80: fim]}


def _conferir_proposicoes(registro):
    falhas = []
    if ultima_pagina(registro["html"]) < 2:
        falhas.append("paginação (link 'Última') não reconhecida")
    itens = proposicoes_da_pagina(registro["html"])
    if not itens:
        return falhas + ["nenhuma proposição reconhecida"], []
    for p in itens:
        falhas += comum.campos_vazios(p, ("autor", "ementa", "dataApresentacao"), "proposição")
    return falhas, []


CONTRATOS = [
    {"nome": "estadual_ce_deputados", "fonte": LISTA_URL, "buscar": _contrato_deputados, "html": _conferir_deputados},
    {"nome": "estadual_ce_vdp", "fonte": VDP_PAGINA, "buscar": _contrato_vdp, "html": _conferir_vdp},
    {"nome": "estadual_ce_pessoal", "fonte": PESSOAL_PAGINA, "buscar": _contrato_pessoal, "html": _conferir_pessoal},
    {"nome": "estadual_ce_diarias", "fonte": DIARIAS_PAGINA, "buscar": _contrato_diarias, "html": _conferir_diarias},
    {"nome": "estadual_ce_votacoes_lista", "fonte": VOTACOES_URL, "buscar": _contrato_votacoes_lista, "html": _conferir_votacoes_lista},
    {"nome": "estadual_ce_votacao_xlsx", "fonte": VOTACOES_URL, "buscar": _contrato_votacao_xlsx, "html": _conferir_votacao_xlsx},
    {"nome": "estadual_ce_proposicoes", "fonte": PROPOSICOES, "buscar": _contrato_proposicoes, "html": _conferir_proposicoes},
]


if __name__ == "__main__":
    comum.principal(coletar)
