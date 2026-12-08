"""Gastos da Assembleia de Sergipe (Alese): ressarcimento (verba indenizatória), folha dos deputados, gabinete, contratos e atas do órgão e PNCP.

Porte de `scripts/coletar_estadual_se.py`. Fonte: portal da transparência (WordPress + Download Manager): `GET /wp-json/wp/v2/pages?slug=<slug>` devolve a página com as
abas Ano > Mês e, em cada mês, `data-downloadurl=".../download/<slug>/?wpdmdl=<ID>"`, que entrega o PDF (texto, sem OCR) sem login nem captcha. O mês de cada PDF é o da
aba e é conferido com o cabeçalho do PDF (diferente: o PDF é descartado com aviso). Leitura com `pypdf`.

Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma). Leem os deputados gravados pela etapa `deputados`:

- `ressarcimento` (`ressarcimento-dos-deputados`): um PDF por mês: deputado, inciso do art. 4º (rótulo da fonte), valor, e o total do deputado, que tem de fechar com a
  soma dos itens (senão o bloco é descartado); sem fornecedor, CNPJ nem nota. PDF já lido só volta a ser lido nos dois meses mais recentes e só na leitura completa.
- `remuneração e gabinete` (`subsidio-e-remuneracoes`, só 2025 em diante: 2023 e 2024 têm outro layout de PDF): dos deputados (cargo "Deputado") ficam bruto, descontos
  e líquido; os valores por coluna não são gravados porque a ordem das colunas no texto do PDF não é confiável. Do último mês publicado sai o gabinete (lotação
  "GABINETE DO DEPUTADO <nome>", id `srv_` da matrícula, sem valores).
- `contratos do órgão` (`contratos`): lista de PDFs por ano: só título e link (fornecedor, valor e vigência estão dentro do PDF e o título é livre). Ata de registro de
  preços: título com "Registro de Preços". Um ano só é regravado quando a data de modificação da página muda.
- `contratos no PNCP`: fornecedor, CNPJ e valor dos contratos do órgão (CNPJ 13.170.840/0001-44), um ano por vez.

Não coletado: diárias (slug `diarias`: o PDF quebra cada registro em várias linhas e colunas desalinhadas; sem leitura por coordenadas não há confiança suficiente) e
emendas parlamentares (a página aponta para um painel Power BI do Executivo).
"""

import re
from html import unescape

from coleta.adaptadores import pncp
from coleta.base import PrazoEsgotado, meses_recentes
from coleta.estaduais.se import comum
from coleta.estaduais.se.comum import (
    API_PAGINAS, CNPJ_ORGAO, F_CONTRATOS, F_PNCP, FONTE_ID, MESES_RECENTES, PAGINAS, PDF, PRIMEIRO_ANO, PRIMEIRO_ANO_FOLHA, UF, compactar, texto_do_pdf, titulo, url_pdf)
from nucleo import ids as ids_
from nucleo import normalizar

NUM = r"\d{1,3}(?:\.\d{3})*,\d\d"


def chave_sem_espaco(nome: str) -> str:
    return normalizar.sem_acento(nome).replace(" ", "")


def reparar_nome(nome: str, deputados: list[dict]) -> str:
    """O PDF da folha parte palavras ("CA VALCANTE", "BA TALHA"): quando o nome sem espaços é igual ao de um só deputado (nome ou nome civil), vale o nome do deputado;
    senão o nome como veio."""
    alvo = chave_sem_espaco(nome)
    achados = {d["nome"] for d in deputados for campo in ("nome", "nomeCivil") if d.get(campo) and chave_sem_espaco(d[campo]) == alvo}
    return achados.pop() if len(achados) == 1 else nome


def com_deputados(c, rotulo: str) -> list[dict] | None:
    lista = comum.deputados(c)
    if not lista:
        c.avisar(f"SE: {rotulo}: sem deputados gravados (etapa deputados)")
        return None
    return lista


# ---------------------------------------------------------------- páginas do portal e PDFs

def arquivos_da_pagina(html: str) -> list[dict]:
    """[{ano, mes, id, slug}] na ordem da página: o ano vem do título da seção e o mês do rótulo da aba, antes de cada link de download. A ordem dos links dentro do ano
    não vale (há meses fora de lugar): vale o rótulo da aba."""
    ano = mes = None
    achados = []
    padrao = (r'elementor-heading-title[^>]*>\s*(\d{4})\s*<|elementor-tab-mobile-title[^>]*>\s*([^\W\d_]+)'
              r'|data-downloadurl="[^"]*?/download/([^/"]+)/\?wpdmdl=(\d+)')
    for m in re.finditer(padrao, html):
        if m.group(1):
            ano, mes = int(m.group(1)), None
        elif m.group(2):
            mes = normalizar.mes_numero(m.group(2))
        elif ano and mes:
            achados.append({"ano": ano, "mes": mes, "id": m.group(4), "slug": m.group(3)})
    return achados


def buscar_pagina(c, slug: str) -> tuple[str, str | None]:
    """(HTML da página, data de modificação) de `wp-json/wp/v2/pages?slug=`."""
    paginas = c.json(API_PAGINAS.format(slug), timeout=90)
    if not paginas:
        raise RuntimeError(f"página {slug} não existe mais no portal")
    return paginas[0]["content"]["rendered"], paginas[0].get("modified")


def baixar_pdf(c, arquivo: dict) -> list[str]:
    return texto_do_pdf(c.baixar(url_pdf(arquivo), timeout=180))


# ---------------------------------------------------------------- ressarcimento (verba indenizatória)

def _ano_mes(texto: str) -> tuple[int, int] | None:
    m = re.search(r"(\d\d)/(\d{4})", texto)
    return (int(m.group(2)), int(m.group(1))) if m else None


def blocos_ressarcimento(c, linhas: list[str]) -> tuple[tuple[int, int] | None, list[dict]]:
    """((ano, mês) de pagamento do cabeçalho, [{deputado, competencia, itens: [(rótulo, valor)], total}]). O bloco do deputado fecha no "Total:"; bloco sem total ou com
    soma diferente do total é descartado (não vira dado)."""
    pagamento, blocos, atual = None, [], None
    for linha in (l.strip() for l in linhas):
        if linha.startswith("Mês/Ano de Pagamento"):
            pagamento = _ano_mes(linha)
        elif linha.startswith("Deputado:"):
            nome = compactar(linha.split(":", 1)[1])
            if atual and atual["deputado"] == nome:
                continue
            atual = {"deputado": nome, "competencia": None, "itens": [], "total": None}
            blocos.append(atual)
        elif atual is not None and linha.startswith("Competência:"):
            atual["competencia"] = _ano_mes(linha)
        elif atual is not None and (m := re.match(r"^\d+\s+(Art\..*?)\s+(?:R\$\s*)?(" + NUM + r")$", linha)):
            atual["itens"].append((compactar(m.group(1)), normalizar.valor_br(m.group(2))))
        elif atual is not None and (m := re.match(r"^Total:\s*(?:R\$\s*)?(" + NUM + r")$", linha)):
            atual["total"] = normalizar.valor_br(m.group(1))
            atual = None
    validos = []
    for b in blocos:
        if b["total"] is None or not b["itens"] or abs(sum(v for _, v in b["itens"]) - b["total"]) > 0.01:
            c.avisar(f"SE: ressarcimento de {b['deputado']} descartado (itens não fecham com o total)")
        else:
            validos.append(b)
    return pagamento, validos


def itens_ressarcimento(c, linhas: list[str], arquivo: dict, deputados: list[dict]) -> list[dict]:
    pagamento, blocos = blocos_ressarcimento(c, linhas)
    if pagamento != (arquivo["ano"], arquivo["mes"]):
        raise RuntimeError(f"PDF {arquivo['id']} é do pagamento {pagamento}, a aba diz {arquivo['ano']}-{arquivo['mes']:02d}")
    ligados = c.ligar(sorted({b["deputado"] for b in blocos}), deputados, uf=UF)
    itens = []
    for b in blocos:
        if b["deputado"] not in ligados:
            continue
        competencia = f"{b['competencia'][0]}-{b['competencia'][1]:02d}" if b["competencia"] else None
        for rotulo, valor in b["itens"]:
            itens.append({"idDeputado": ligados[b["deputado"]], "mes": arquivo["mes"], "competencia": competencia, "categoria": rotulo, "valor": valor,
                          "fornecedor": None, "cnpj": None, "pdf": arquivo["id"], "fonte": url_pdf(arquivo)})
    return itens


# ---------------------------------------------------------------- folha de pagamento (remuneração e gabinete)

REGISTRO_FOLHA = re.compile(r"^(\d{6}) (.+?) (?:" + NUM + r"\s*)+?(\d\d/\d\d/\d{4}) (.*?) ((?:" + NUM + r" ?)+)(.*)$")
FIM_DE_PAGINA = ("Página", "DETALHAMENTO")


def registros_da_folha(linhas: list[str]) -> list[str]:
    """Um texto por servidor: a linha da matrícula (6 dígitos) e, quando a lotação quebrou em outras linhas, as seguintes até os valores."""
    registros = []
    for linha in linhas:
        if re.match(r"^\d{6} ", linha):
            registros.append(linha)
        elif registros and not linha.startswith(FIM_DE_PAGINA) and not REGISTRO_FOLHA.match(registros[-1]):
            registros[-1] = f"{registros[-1]} {linha.strip()}"
    return registros


def servidores_da_folha(linhas: list[str]) -> tuple[tuple[int, int] | None, list[dict]]:
    """((ano, mês) do cabeçalho, [servidor]). Do texto só entram o que é confiável: matrícula, nome, admissão, lotação, cargo e as três últimas colunas (rendimentos,
    descontos, líquido), conferidas por rendimentos - descontos = líquido."""
    texto = " ".join(linhas[:40])
    cab = re.search(r"([A-ZÇ]+)/(\d{4})", texto)
    mes = normalizar.mes_numero(cab.group(1)) if cab else None
    referencia = (int(cab.group(2)), mes) if cab and mes else None
    servidores = []
    for reg in registros_da_folha(linhas):
        m = REGISTRO_FOLHA.match(reg)
        if not m:
            continue
        valores = [normalizar.valor_br(v) for v in re.findall(NUM, m.group(5))]
        if len(valores) < 5 or abs(valores[-5] - valores[-2] - valores[-1]) > 0.02:
            continue
        servidores.append({"matricula": m.group(1), "nome": compactar(m.group(2)), "admissao": normalizar.data_br_iso(m.group(3)), "lotacao": compactar(m.group(4)),
                           "cargo": compactar(m.group(6)), "bruto": valores[-5], "descontos": valores[-2], "liquido": valores[-1]})
    return referencia, servidores


def nome_da_lotacao(lotacao: str | None) -> str | None:
    m = re.match(r"^GABINETE D[OA] DEPUTAD[OA]\s+(.+)$", lotacao or "")
    return compactar(m.group(1)) if m else None


def eh_deputado(servidor: dict) -> bool:
    return (servidor["cargo"] or "").lower() in ("deputado", "deputada")


def itens_remuneracao(c, servidores: list[dict], arquivo: dict, deputados: list[dict]) -> list[dict]:
    """Folha dos deputados (cargo "Deputado"), ligados pelo nome civil; sem ligação pelo nome, tenta o nome da lotação do gabinete."""
    meus = [s for s in servidores if eh_deputado(s)]
    nomes = {s["matricula"]: reparar_nome(s["nome"], deputados) for s in meus}
    lotacoes = {s["matricula"]: reparar_nome(nome_da_lotacao(s["lotacao"]) or "", deputados) for s in meus}
    ligados = c.ligar(sorted(set(nomes.values()) | {n for n in lotacoes.values() if n}), deputados, uf=UF)
    itens = []
    for s in meus:
        id_dep = ligados.get(nomes[s["matricula"]]) or ligados.get(lotacoes[s["matricula"]])
        if id_dep:
            itens.append({"idDeputado": id_dep, "mes": arquivo["mes"], "bruto": s["bruto"], "liquido": s["liquido"], "componentes": {"descontos": s["descontos"]},
                          "matricula": s["matricula"], "pdf": arquivo["id"], "fonte": url_pdf(arquivo)})
    return sorted(itens, key=lambda i: (i["idDeputado"], i["mes"]))


def servidores_do_gabinete(c, servidores: list[dict], deputados: list[dict]) -> list[dict]:
    """Servidores (menos o próprio deputado) com lotação "GABINETE DO(A) DEPUTADO(A) <nome>" ligada a um só deputado. Id `srv_` da matrícula; sem valores."""
    nomes = {s["lotacao"]: reparar_nome(nome_da_lotacao(s["lotacao"]), deputados) for s in servidores if nome_da_lotacao(s["lotacao"])}
    ligados = c.ligar(sorted(set(nomes.values())), deputados, uf=UF)
    itens = {}
    for s in servidores:
        id_dep = ligados.get(nomes.get(s["lotacao"]))
        if not id_dep or eh_deputado(s):
            continue
        iid = ids_.gerar_id("srv", FONTE_ID, s["matricula"])
        itens[iid] = {"id": iid, "idDeputado": id_dep, "matricula": s["matricula"], "nome": titulo(s["nome"]), "cargo": s["cargo"], "simbolo": s["cargo"],
                      "admissao": s["admissao"]}
    return sorted(itens.values(), key=comum.ordem_gabinete)


# ---------------------------------------------------------------- um arquivo por ano, só os PDFs novos

def pdfs_do_ano(c, arquivo: str, tipo: str, ano: int, arquivos: list[dict], ler_pdf, forcar=()) -> None:
    """Troca as despesas `tipo` do ano pelas dos PDFs lidos. Ano encerrado já lido não é baixado. PDF já lido (id guardado em `pdfs`, na coleta do ano) só volta a ser lido
    nos meses recentes e só na leitura completa; `forcar`: ids lidos sempre. `ler_pdf(arquivo, linhas)` devolve os itens. Prazo esgotado grava o que leu antes de parar."""
    if comum.encerrado(c, arquivo, ano):
        return
    coleta = comum.coleta_lida(c, arquivo, ano)
    completa_em = coleta.get("completa_em") if coleta else None
    completa_velha = c.completa or coleta is None
    recentes = meses_recentes(c.hoje, MESES_RECENTES)
    lidos = dict(((coleta or {}).get("detalhes") or {}).get("pdfs") or {})
    itens = comum.itens_gravados(c, tipo, ano)
    novos = falhas = 0
    interrompido = None
    for a in sorted((x for x in arquivos if x["ano"] == ano), key=lambda x: (x["mes"], x["id"])):
        if a["id"] in lidos and a["id"] not in forcar and not (completa_velha and (ano, a["mes"]) in recentes):
            continue
        try:
            achados = ler_pdf(a, baixar_pdf(c, a))
        except PrazoEsgotado as e:
            interrompido = e
            break
        except Exception as e:  # noqa: BLE001
            falhas += 1
            c.avisar(f"SE: {arquivo} {ano}-{a['mes']:02d} (PDF {a['id']}): {e}")
            continue
        itens = [i for i in itens if i.get("pdf") != a["id"]] + achados
        lidos[a["id"]] = a["mes"]
        novos += 1
    if novos or coleta is None:
        completa = c.hoje.isoformat() if completa_velha and not falhas and not interrompido else completa_em
        comum.trocar_despesas(c, ano, tipo, sorted(itens, key=lambda i: (i["mes"], i["idDeputado"], i.get("categoria") or "", i.get("matricula") or "")))
        c.gravar([comum.coleta_arquivo(arquivo, ano, c.hoje, completa_em=completa, pdfs=lidos)])
    print(f"SE: {arquivo} {ano}: {novos} PDFs lidos, {len(lidos)} no arquivo ({falhas} falhas)")
    if interrompido:
        raise interrompido


def ressarcimento(c) -> None:
    lista = com_deputados(c, "ressarcimento")
    if not lista:
        return
    arquivos = arquivos_da_pagina(buscar_pagina(c, PAGINAS["ressarcimento"][0])[0])
    if not arquivos:
        raise RuntimeError("nenhum PDF de ressarcimento na página; mantém os arquivos anteriores")
    for ano in range(PRIMEIRO_ANO, c.hoje.year + 1):
        try:
            pdfs_do_ano(c, "verbas", "verba", ano, arquivos, lambda a, linhas: itens_ressarcimento(c, linhas, a, lista))
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            c.avisar(f"SE: ressarcimento {ano}: {e}")


def folha(c) -> None:
    lista = com_deputados(c, "remuneração e gabinete")
    if not lista:
        return
    arquivos = [a for a in arquivos_da_pagina(buscar_pagina(c, PAGINAS["folha"][0])[0]) if a["ano"] >= PRIMEIRO_ANO_FOLHA]
    if not arquivos:
        raise RuntimeError("nenhum PDF da folha na página; mantém os arquivos anteriores")
    ultimo = max(arquivos, key=lambda a: (a["ano"], a["mes"], a["id"]))
    coleta = comum.coleta_lida(c, "gabinete", None)
    gabinete_lido = ((coleta or {}).get("detalhes") or {}).get("pdf") == ultimo["id"]
    gabinete = {}

    def ler_pdf(a, linhas):
        referencia, servidores = servidores_da_folha(linhas)
        if referencia != (a["ano"], a["mes"]):
            raise RuntimeError(f"PDF {a['id']} é da folha {referencia}, a aba diz {a['ano']}-{a['mes']:02d}")
        if not servidores:
            raise RuntimeError("nenhum servidor lido da folha")
        if a["id"] == ultimo["id"]:
            gabinete["itens"] = servidores_do_gabinete(c, servidores, lista)
        return itens_remuneracao(c, servidores, a, lista)

    for ano in range(PRIMEIRO_ANO_FOLHA, c.hoje.year + 1):
        try:
            pdfs_do_ano(c, "remuneracao", "remuneracao", ano, arquivos, ler_pdf, () if gabinete_lido or ano != ultimo["ano"] else (ultimo["id"],))
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            c.avisar(f"SE: remuneração {ano}: {e}")
    if gabinete.get("itens"):
        url = url_pdf(ultimo)
        c.substituir("servidor", None, [comum.servidor(i, url) for i in gabinete["itens"]])
        c.gravar([comum.coleta_arquivo("gabinete", None, c.hoje, pdf=ultimo["id"], referencia=f"{ultimo['ano']}-{ultimo['mes']:02d}", fonte=url)])
        print(f"SE: gabinetes {len(gabinete['itens'])} servidores de {len({i['idDeputado'] for i in gabinete['itens']})} deputados ({ultimo['ano']}-{ultimo['mes']:02d})")
    elif not gabinete_lido:
        raise RuntimeError("gabinete não lido do último PDF da folha; mantém o arquivo anterior")


# ---------------------------------------------------------------- contratos e atas de registro de preço do órgão

def itens_contratos(html: str, ano: int) -> dict:
    """{id: item} do ano da página de contratos: título e link do PDF (o título é livre; fornecedor e valor ficam dentro do PDF e não são lidos). Ata de registro de preços:
    título com "Registro de Preços"; o resto é contrato (inclui aditivos). Id `ctr_` do slug do download, que é o id na fonte."""
    itens = {}
    ano_aba = ultimo = None
    padrao = (r'elementor-heading-title[^>]*>\s*(\d{4})\s*<|package-title"><a href=\'[^\']*/download/([^/\']+)/\'>(.*?)</a>'
              r'|data-downloadurl="[^"]*?/download/([^/"]+)/\?wpdmdl=(\d+)')
    for m in re.finditer(padrao, html, re.S):
        if m.group(1):
            ano_aba = int(m.group(1))
        elif m.group(2):
            ultimo = None
            nome = compactar(unescape(m.group(3)))
            if ano_aba != ano or not nome:
                continue
            ata = "registro de preco" in normalizar.sem_acento(nome)
            iid, item = comum.item_portal("ata_registro" if ata else "contrato", m.group(2), nome, [])
            itens[iid] = item
            ultimo = (iid, m.group(2), nome)
        elif ultimo and ultimo[1] == m.group(4):
            itens[ultimo[0]]["arquivos"] = [{"url": PDF.format(m.group(4), m.group(5)), "nome": ultimo[2], "data": None}]
    return itens


def anos_da_pagina(html: str) -> list[int]:
    return sorted({int(a) for a in re.findall(r'elementor-heading-title[^>]*>\s*(\d{4})\s*<', html)})


def contratos_do_orgao(c) -> None:
    html, modificado = buscar_pagina(c, PAGINAS["contratos"][0])
    anos = [a for a in anos_da_pagina(html) if a >= PRIMEIRO_ANO]
    if not anos:
        raise RuntimeError("página de contratos sem anos; mantém os arquivos anteriores")
    for ano in anos:
        coleta = comum.coleta_lida(c, "orgao", ano)
        if comum.encerrado(c, "orgao", ano) or (coleta and coleta.get("atualizacao") == modificado):
            continue
        itens = itens_contratos(html, ano)
        if not itens:
            c.avisar(f"SE: contratos {ano}: nenhum item na página; mantém o arquivo anterior")
            continue
        comum.trocar_contratos(c, ano, F_CONTRATOS, [comum.contrato(i, ano) for i in itens.values()])
        c.gravar([comum.coleta_arquivo("orgao", ano, c.hoje, atualizacao=modificado)])
        n_atas = sum(i["tipo"] == "ata_registro" for i in itens.values())
        print(f"SE: {ano} contratos {len(itens) - n_atas} e atas de registro {n_atas} do órgão (só título e link)")


# ---------------------------------------------------------------- contratos no PNCP

def pncp_do_ano(c, ano: int) -> None:
    """Contratos do órgão no PNCP no ano (as atas do PNCP não têm fornecedor nem valor). Lista vazia com o ano já gravado é falha da fonte: mantém o anterior."""
    if comum.encerrado(c, "pncp", ano):
        return
    itens = pncp.itens_do_orgao(F_PNCP, pncp.registros(c, "contratos", CNPJ_ORGAO, ano), ano=ano)
    if not itens and any(r["fonte_id"] == F_PNCP for r in c.armazem.ler(c.CHAVE, "contrato", ano)):
        raise RuntimeError(f"PNCP devolveu lista vazia para {ano}; mantém o arquivo anterior")
    comum.trocar_contratos(c, ano, F_PNCP, itens)
    c.gravar([comum.coleta_arquivo("pncp", ano, c.hoje)])
    print(f"SE: {ano} contratos do órgão no PNCP {len(itens)}")


def contratos_no_pncp(c) -> None:
    for ano in range(pncp.PRIMEIRO_ANO, c.hoje.year + 1):
        try:
            pncp_do_ano(c, ano)
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            c.avisar(f"SE: contratos no PNCP {ano}: {e}")
        pncp.time.sleep(pncp.PAUSA)


def etapas(c) -> list:
    return [("ressarcimento", lambda: ressarcimento(c)), ("remuneração e gabinete", lambda: folha(c)), ("contratos do órgão", lambda: contratos_do_orgao(c)),
            ("contratos no PNCP", lambda: contratos_no_pncp(c))]


# ---------------------------------------------------------------- contratos da API

def _coletor():
    from coleta.estaduais.se import Coletor

    return Coletor()


def _trecho_pagina(html: str, n: int) -> str:
    """Da primeira seção de ano até o n-ésimo link de download (com as abas dos meses no meio)."""
    inicio = html.rfind("<", 0, html.find("elementor-heading-title"))
    fim = 0
    for _ in range(n):
        fim = html.find("</a>", html.find("data-downloadurl", fim)) + 4
    return html[inicio:fim]


def _buscar_ressarcimento(ctx):
    c = _coletor()
    html = buscar_pagina(c, PAGINAS["ressarcimento"][0])[0]
    return {"html": _trecho_pagina(html, 2), "linhas": baixar_pdf(c, arquivos_da_pagina(html)[0])[:40]}


def _conferir_ressarcimento(registro):
    falhas = []
    if not arquivos_da_pagina(registro["html"]):
        falhas.append("página do ressarcimento sem ano, aba de mês e link wpdmdl")
    pagamento, blocos = blocos_ressarcimento(_coletor(), registro["linhas"])
    if not pagamento or not blocos:
        falhas.append("PDF do ressarcimento sem 'Mês/Ano de Pagamento' ou sem bloco de deputado que feche com o total")
    for b in blocos:
        falhas += comum.campos_vazios(b, ("deputado", "competencia", "total"), "bloco de ressarcimento")
    return falhas, []


def _buscar_folha(ctx):
    c = _coletor()
    html = buscar_pagina(c, PAGINAS["folha"][0])[0]
    linhas = baixar_pdf(c, arquivos_da_pagina(html)[0])
    registros = [l for l in linhas if re.match(r"^\d{6} ", l)]
    deputados = [l for l in registros if l.endswith(("Deputado", "Deputada"))][:2]
    gabinete = [l for l in registros if "GABINETE DO DEPUTADO" in l and not l.endswith(("Deputado", "Deputada"))][:2]
    return {"html": _trecho_pagina(html, 2), "linhas": linhas[:36] + deputados + gabinete}


def _conferir_folha(registro):
    falhas = []
    if not arquivos_da_pagina(registro["html"]):
        falhas.append("página da folha sem ano, aba de mês e link wpdmdl")
    referencia, servidores = servidores_da_folha(registro["linhas"])
    if not referencia:
        falhas.append("PDF da folha sem 'MÊS/ANO' no cabeçalho")
    if not any(eh_deputado(s) for s in servidores):
        falhas.append("PDF da folha sem servidor de cargo 'Deputado' legível")
    if not any(nome_da_lotacao(s["lotacao"]) and not eh_deputado(s) for s in servidores):
        falhas.append("PDF da folha sem servidor lotado em 'GABINETE DO DEPUTADO'")
    for s in servidores:
        falhas += comum.campos_vazios(s, ("matricula", "nome", "admissao", "lotacao", "cargo", "bruto", "liquido"), "servidor da folha")
    return falhas, []


def _buscar_contratos(ctx):
    html = buscar_pagina(_coletor(), PAGINAS["contratos"][0])[0]
    return {"html": _trecho_pagina(html, 3)}


def _conferir_contratos(registro):
    falhas = []
    anos = anos_da_pagina(registro["html"])
    itens = itens_contratos(registro["html"], anos[0]) if anos else {}
    if not itens:
        falhas.append("página de contratos sem item (título e link de download)")
    if not all(i["arquivos"] for i in itens.values()):
        falhas.append("item de contrato sem link wpdmdl")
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
        falhas += comum.campos_vazios(r, ("numeroControlePNCP", "numeroContratoEmpenho", "anoContrato", "objetoContrato", "valorGlobal", "niFornecedor",
                                          "nomeRazaoSocialFornecedor"), "contrato", vazios=(None, ""))
    return falhas, []


CONTRATOS_GASTOS = [
    {"nome": "estadual_se_ressarcimento", "fonte": PAGINAS["ressarcimento"][1], "buscar": _buscar_ressarcimento, "html": _conferir_ressarcimento},
    {"nome": "estadual_se_folha", "fonte": PAGINAS["folha"][1], "buscar": _buscar_folha, "html": _conferir_folha},
    {"nome": "estadual_se_contratos", "fonte": PAGINAS["contratos"][1], "buscar": _buscar_contratos, "html": _conferir_contratos},
    {"nome": "estadual_se_pncp", "fonte": f"{pncp.API}/contratos", "buscar": _buscar_pncp, "html": _conferir_pncp},
]
