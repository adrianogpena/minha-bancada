"""Parte legislativa da Assembleia do Ceará (Alece): deputados, proposições (com a tramitação que a página traz), votações nominais.

Porte das funções legislativas de `scripts/coletar_estadual_ce.py`. A Alece não publica presença, pautas e atas, nem normas com autoria: não há etapa
para elas (como no coletor antigo).

Etapas (ordem de `etapas`): `deputados`, `votações`, `proposições`. Registros e `detalhes` (o que não tem campo no esquema, com as mesmas chaves do
arquivo antigo):
- `Parlamentar` <- `deputados.json` (`id_fonte` = slug da página; `detalhes`: titular, ordem; `url` = ficha).
- `Votacao` <- `votacoes.json` (`id_fonte` = nome do XLSX; `url` = `fonte` (PDF); `proposicao` = o mesmo id; `detalhes`: aprovada, sim, nao, abstencoes),
  `Voto` <- `votos` (`id_fonte` = <votação>|<idDeputado>, com `|n` a partir do segundo voto do mesmo id; `detalhes`: ordem; nome e partido como o XLSX traz),
  `Proposicao` (`fonte_id` = F_TRANSP) <- `materias_votadas.json` (a matéria de cada votação, mesmo id; `detalhes`: tipoDescricao).
- `Proposicao` (`fonte_id` = F_PROPOSICOES) <- `materias_<ano>.json` (projetos de deputados; `id_fonte` = `<sigla>-<número>-<ano>`; `autores` = `idsAutores`
  (= `idsDeputados`); `detalhes`: tipoDescricao, emTramitacao, linkTexto, fonte) e `governo_<ano>.json` (tipo MSG, sem autores; mesmos `detalhes` menos
  emTramitacao). `Tramitacao` <- `movimentos` de cada matéria (`id_fonte` = <matéria>|<nnn>).
- `ColetaArquivo` <- `coletadoEm` de `materias_<ano>.json` e `governo_<ano>.json`.

Rede só por `coletor.baixar`. A página de proposições não tem ordenação nem filtro por data de alteração conhecidos: cada tabela (T e D) é lida inteira todos
os dias, como no coletor antigo; a 31ª legislatura inteira cabe em poucas páginas.
"""

import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

from coleta.base import PrazoEsgotado
from coleta.estaduais.ce import comum
from coleta.estaduais.ce.comum import (
    ANO_PROPOSICOES, CASA, EM_PARALELO, F_DEPUTADOS, F_PROPOSICOES, F_TRANSP, LEGISLATURA, LISTA_URL, PROPOSICOES, SIGLAS_GOVERNO, SITE, TABELAS,
    TABELAS_GOVERNO, TIMEOUT, VOTACOES_URL)
from nucleo import normalizar
from nucleo.esquemas import Autor, Parlamentar, Proposicao, Tramitacao, Votacao, Voto

LOTE_VOTACOES = 20   # XLSX lidos entre uma gravação e outra: o prazo esgotado não perde o que já foi lido


def _gravando() -> bool:
    return os.environ.get("MB_GRAVAR_AMOSTRAS") == "1"


def _amostra(coletor, nome: str, fonte: str, amostra: dict) -> None:
    coletor.gravar_amostra(nome, {"fonte": fonte, "capturadoEm": coletor.hoje.isoformat(), "amostra": amostra})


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


def parlamentar(id_fonte: str, url: str | None, nome: str, nome_civil, partido, foto, email, titular: bool, ordem: int) -> Parlamentar:
    return Parlamentar(fonte_id=F_DEPUTADOS, id_fonte=id_fonte, url=url, casa=CASA, uf=comum.UF, nome=nome, nome_civil=nome_civil, partido=partido,
                       foto=foto, legislatura=LEGISLATURA, email=email, detalhes={"titular": titular, "ordem": ordem})


def recortar_lista(html: str) -> str:
    inicio = [m.start() for m in re.finditer(r'<div\s+class="deputado_card', html)]
    corte = html.find("Suplentes em Exerc")
    titulares = [i for i in inicio if corte < 0 or i < corte][:3]
    suplentes = [i for i in inicio if corte >= 0 and i > corte][:2]
    pedacos = [html[i: html.find("</div>", i) + 6] for i in titulares]
    if suplentes:
        pedacos.append(html[corte - 10: corte + 60])
        pedacos += [html[i: html.find("</div>", i) + 6] for i in suplentes]
    return "\n".join(pedacos)


def deputados(coletor) -> None:
    html = comum.decodificar(coletor.baixar(LISTA_URL, timeout=TIMEOUT), "utf-8")
    lista = cartoes(html)
    if not lista:
        raise RuntimeError("página de deputados sem cartões")
    antigos = {d["id"]: d for d in comum.deputados(coletor)}
    amostrada = []

    def completar(d):
        url = f"{SITE}/deputados/{d['id']}"
        anterior = antigos.get(d["id"]) or {}
        guardada = {"nomeCivil": anterior.get("nomeCivil"), "email": anterior.get("email")}
        if guardada["nomeCivil"] and not coletor.completa:
            return d, url, guardada
        try:
            pagina = comum.decodificar(coletor.baixar(url, timeout=TIMEOUT), "utf-8")
            dados = ficha(pagina)
            if _gravando() and not amostrada and "Nome Completo" in pagina:
                amostrada.append(pagina)
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001 - ficha fora do ar: o deputado entra sem nome civil e e-mail (ou com os guardados)
            coletor.avisar(f"CE: ficha de {d['id']}: {e}")
            dados = guardada
        return d, url, dados

    with ThreadPoolExecutor(EM_PARALELO) as ex:
        completos = list(ex.map(completar, lista))
    if amostrada:
        i = amostrada[0].index("Nome Completo")
        _amostra(coletor, "estadual_ce_deputados", LISTA_URL, {"lista": recortar_lista(html), "ficha": amostrada[0][i - 200: i + 3600]})
    registros = [parlamentar(d["id"], url, d["nome"], dados["nomeCivil"], d["partido"], d["foto"], dados["email"], d["titular"], ordem)
                 for ordem, (d, url, dados) in enumerate(completos)]
    coletor.substituir("parlamentar", None, registros)
    print(f"CE: {len(registros)} deputados ({sum(d['titular'] for d, _, _ in completos)} titulares)")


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
                      "sessao": celulas[2] if len(celulas) > 2 else None, "data": comum.iso_data(celulas[3]) if len(celulas) > 3 else None,
                      "materia": celulas[4] if len(celulas) > 4 else None})
    return lista


def tipo_da_materia(texto: str) -> tuple[str, str | None]:
    t = normalizar.sem_acento(texto)
    for chave, sigla, nome in [("proposta de emenda", "PEC", "Proposta de Emenda à Constituição"),
                               ("lei complementar", "PLC", "Projeto de Lei Complementar"), ("projeto de lei", "PL", "Projeto de Lei"),
                               ("decreto legislativo", "PDL", "Projeto de Decreto Legislativo"), ("resolucao", "PR", "Projeto de Resolução"),
                               ("veto", "VET", "Veto"), ("requerimento", "REQ", "Requerimento"), ("indicacao", "IND", "Indicação")]:
        if chave in t[:120]:
            return sigla, nome
    return "MAT", None


def voto_normalizado(texto: str) -> str | None:
    t = normalizar.sem_acento(re.sub(r"\(.*?\)", "", texto or ""))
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
    return {"data": comum.iso_data("/".join(data.groups())) if data else None,
            "aprovada": (resultado.group(1).lower().startswith("aprov") if resultado else None),
            "resultado": resultado.group(1).capitalize() if resultado else None, "votos": votos, "apuracao": apuracao,
            "numero": numero.group(1) if numero else None, "ano": int(numero.group(2)) if numero else None,
            "tipo": tipo, "tipoDescricao": descricao, "ementa": " ".join((numero.group(3) if numero else materia).split())}


def votacao_gravada(v: dict, dados: dict, ligacao: dict) -> tuple[dict, dict, list]:
    """(votação no formato de `votacoes.json` antigo, matéria votada no de `materias_votadas.json`, [(nome, partido)] de cada voto da votação).
    `v` é a linha da página (`votacoes_da_pagina`), `dados` o XLSX lido, `ligacao` {nome: id do deputado}."""
    escolhidos = [(ligacao[n], voto, n, p) for n, p, voto in dados["votos"] if n in ligacao]
    contagem = {k: int(dados["apuracao"][k]) if str(dados["apuracao"].get(k) or "").isdigit() else sum(1 for _, _, x in dados["votos"] if x == nome)
                for k, nome in (("sim", "sim"), ("nao", "não"), ("abstencao", "abstenção"))}
    votacao_antiga = {"data": dados["data"] or v["data"], "idMateria": v["id"], "aprovada": dados["aprovada"], "resultado": dados["resultado"],
                      "sim": contagem["sim"], "nao": contagem["nao"], "abstencoes": contagem["abstencao"],
                      "votos": [[i, voto] for i, voto, _, _ in escolhidos], "fonte": v["pdf"]}
    materia_antiga = {"tipo": dados["tipo"], "tipoDescricao": dados["tipoDescricao"], "numero": dados["numero"], "ano": dados["ano"],
                      "ementa": dados["ementa"]}
    return votacao_antiga, materia_antiga, [(n, p) for _, _, n, p in escolhidos]


def votacao(vid: str, v: dict) -> Votacao:
    return Votacao(fonte_id=F_TRANSP, id_fonte=vid, url=v.get("fonte"), ano=comum.ano_de(v.get("data")), casa=CASA, data=v.get("data"), proposicao=vid,
                   resultado=v.get("resultado"), detalhes={k: v.get(k) for k in ("aprovada", "sim", "nao", "abstencoes")})


def votos_da_votacao(vid: str, v: dict, nomes: list | None = None) -> list[Voto]:
    """Um `Voto` por item de `v["votos"]` ([[idDeputado, voto]]); `nomes` = [(nome, partido)] na mesma ordem, quando se conhece."""
    vistos: dict[str, int] = {}
    registros = []
    for k, (pid, voto) in enumerate(v.get("votos") or []):
        pid = str(pid)
        vistos[pid] = vistos.get(pid, 0) + 1
        nome, partido = nomes[k] if nomes else (None, None)
        registros.append(Voto(fonte_id=F_TRANSP, id_fonte=f"{vid}|{pid}" + (f"|{vistos[pid]}" if vistos[pid] > 1 else ""), url=v.get("fonte"),
                              ano=comum.ano_de(v.get("data")), votacao=vid, parlamentar=pid, nome=nome, voto=voto, partido=partido, detalhes={"ordem": k}))
    return registros


def materia_votada(vid: str, m: dict, url: str | None) -> Proposicao:
    return Proposicao(fonte_id=F_TRANSP, id_fonte=vid, url=url, casa=CASA, tipo=m.get("tipo"), numero=None if m.get("numero") is None else str(m["numero"]),
                      ano=m.get("ano"), ementa=m.get("ementa"), detalhes={"tipoDescricao": m.get("tipoDescricao")})


def recortar_votacoes_lista(html: str) -> str:
    inicio = html.index("<table")
    linhas = [m.start() for m in re.finditer(r"<tr>", html[inicio:])]
    return html[inicio: inicio + linhas[3] + 2000 if len(linhas) > 3 else inicio + 4000]


def recortar_votacao_xlsx(linhas: list[dict]) -> list[dict]:
    return linhas[:14] + [linha for linha in linhas if linha.get("A", "").upper().startswith("APURA")]


def votacoes(coletor) -> None:
    from nucleo.identidades import SEM_NOME   # aqui dentro: o módulo é carregado só quando um coletor liga nomes

    lista_deputados = comum.deputados(coletor)
    if not lista_deputados:
        coletor.avisar("CE: votações sem deputados gravados")
        return
    html = comum.decodificar(coletor.baixar(VOTACOES_URL, timeout=TIMEOUT), "utf-8")
    lista = votacoes_da_pagina(html)
    if not lista:
        raise RuntimeError("página de votações nominais sem matérias")
    existentes = {r["id_fonte"] for r in coletor.armazem.ler(coletor.CHAVE, "votacao")}
    novas = [v for v in lista if v["id"] not in existentes]
    amostrada = False
    if _gravando():
        _amostra(coletor, "estadual_ce_votacoes_lista", VOTACOES_URL, {"html": recortar_votacoes_lista(html)})

    def uma(v):
        try:
            linhas = comum.xlsx_linhas(coletor.baixar(v["xlsx"], timeout=TIMEOUT))
            return v, linhas, votacao_do_xlsx(linhas)
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            coletor.avisar(f"CE: votação {v['id']}: {e}")
            return v, None, None

    sem_par: set = set()
    gravadas = 0
    for inicio in range(0, len(novas), LOTE_VOTACOES):
        registros = []
        with ThreadPoolExecutor(EM_PARALELO) as ex:
            resultados = list(ex.map(uma, novas[inicio: inicio + LOTE_VOTACOES]))
        for v, linhas, dados in resultados:
            if not dados:
                continue
            nomes = list(dict.fromkeys(n for n, _, _ in dados["votos"]))
            ligacao = coletor.ligar(nomes, lista_deputados, sem_nome=True)
            sem_par |= {n for n in nomes if ligacao.get(n) == SEM_NOME}
            antiga, materia, nomes_votos = votacao_gravada(v, dados, ligacao)
            registros += [votacao(v["id"], antiga), *votos_da_votacao(v["id"], antiga, nomes_votos), materia_votada(v["id"], materia, antiga["fonte"])]
            gravadas += 1
            if _gravando() and not amostrada:
                amostrada = True
                _amostra(coletor, "estadual_ce_votacao_xlsx", VOTACOES_URL, {"linhas": recortar_votacao_xlsx(linhas)})
        coletor.gravar(registros)
    print(f"CE: {len(existentes) + gravadas} votações nominais ({gravadas} novas de {len(lista)} na página)")
    if sem_par:
        print(f"AVISO: CE: votos sem deputado da lista ({len(sem_par)}): {sorted(sem_par)}", file=sys.stderr)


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
    return {"data": comum.iso_data(m.group(1).replace("/", ".")), "texto": m.group(2).strip()} if m else {"data": None, "texto": linha}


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
                      "dataApresentacao": comum.iso_data(comum.limpar(campo_proposicao(bloco, "Entrada:"))), "ementa": comum.limpar(ementa_html),
                      "linkTexto": link.group(1) if link else None, "situacao": situacao, "movimentos": movimentos})
    return itens


def autores(texto: str) -> list[str]:
    """Nomes do campo Autor ("A, COAUTORIA: B", "AUTORIA: DEPUTADO C.")."""
    partes = re.split(r"\s*[,;/]\s*|\s+E\s+|(?i:\s*COAUTOR(?:IA|ES)\s*:?\s*|\s*AUTORIA\s*:\s*)", texto or "")
    return [nome for p in partes if (nome := re.sub(r"(?i)^DEPUTAD[OA]\s+", "", p.strip()).strip(" ."))]


def proposicao(chave: str, m: dict, nomes: dict | None = None) -> Proposicao:
    """`m` no formato de uma matéria de `materias_<ano>.json` (ou de `governo_<ano>.json`, sem `idsAutores`); `nomes` = {id do deputado: nome}."""
    nomes = nomes or {}
    return Proposicao(fonte_id=F_PROPOSICOES, id_fonte=chave, url=m.get("linkTexto") or m.get("fonte"), casa=CASA, tipo=m.get("tipo"),
                      numero=None if m.get("numero") is None else str(m["numero"]), ano=m.get("ano"), ementa=m.get("ementa"), data=m.get("dataApresentacao"),
                      situacao=m.get("situacao"), autores=[Autor(nome=nomes.get(str(i), str(i)), id_fonte=str(i)) for i in m.get("idsAutores") or []],
                      detalhes={k: m[k] for k in ("tipoDescricao", "emTramitacao", "linkTexto", "fonte") if k in m})


def tramitacoes(chave: str, ano: int | None, url: str | None, movimentos: list[dict]) -> list[Tramitacao]:
    return [Tramitacao(fonte_id=F_PROPOSICOES, id_fonte=f"{chave}|{n:03d}", url=url, ano=ano, proposicao=chave, casa=CASA, data=mv.get("data"),
                       descricao=mv.get("texto")) for n, mv in enumerate(movimentos)]


def materia_do_deputado(p: dict, ids: list[str]) -> dict:
    return {"tipo": p["tipo"], "tipoDescricao": p["tipoDescricao"], "numero": p["numero"], "ano": p["ano"], "dataApresentacao": p["dataApresentacao"],
            "ementa": p["ementa"], "situacao": p["situacao"], "emTramitacao": p["emTramitacao"], "linkTexto": p["linkTexto"],
            "idsAutores": ids, "idsDeputados": ids, "fonte": p["fonte"]}


def materia_do_governo(p: dict) -> dict:
    return {"tipo": p["tipo"], "tipoDescricao": p["tipoDescricao"], "numero": p["numero"], "ano": p["ano"], "dataApresentacao": p["dataApresentacao"],
            "ementa": p["ementa"], "situacao": p["situacao"], "emTramitacao": p["emTramitacao"], "linkTexto": p["linkTexto"], "fonte": p["fonte"]}


def recortar_proposicoes(html: str) -> str:
    pos = html.index("&Uacute;ltima")
    blocos = [m.start() for m in re.finditer(r"N&ordm; do Proj\.:", html)]
    fim = blocos[2] if len(blocos) > 2 else len(html)
    return html[max(0, pos - 120): pos + 40] + "\n" + html[blocos[0] - 80: fim]


def proposicoes(coletor) -> None:
    hoje = coletor.hoje
    lista_deputados = comum.deputados(coletor)
    if not lista_deputados:
        coletor.avisar("CE: proposições sem deputados gravados")
        return
    brutos: dict[tuple, dict] = {}
    falhou = False
    for tabela, (sigla, descricao) in (TABELAS | TABELAS_GOVERNO).items():
        for opcao in ("T", "D"):
            base = f"{PROPOSICOES}?nome=31_legislatura&tabela={tabela}&opcao={opcao}"
            try:
                primeira = comum.decodificar(coletor.baixar(base, timeout=TIMEOUT), "utf-8")
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                coletor.avisar(f"CE: proposições {tabela}/{opcao}: {e}")
                falhou = True
                continue
            if _gravando() and tabela == "projeto_lei" and opcao == "D" and "&Uacute;ltima" in primeira:
                _amostra(coletor, "estadual_ce_proposicoes", PROPOSICOES, {"html": recortar_proposicoes(primeira)})
            paginas = {1: primeira}

            def pagina(n, base=base, tabela=tabela, opcao=opcao):
                try:
                    return n, comum.decodificar(coletor.baixar(f"{base}&absolutepage={n}", timeout=TIMEOUT), "utf-8"), True
                except PrazoEsgotado:
                    raise
                except Exception as e:  # noqa: BLE001
                    coletor.avisar(f"CE: proposições {tabela}/{opcao} página {n}: {e}")
                    return n, "", False

            with ThreadPoolExecutor(EM_PARALELO) as ex:
                for n, texto, ok in ex.map(pagina, range(2, ultima_pagina(primeira) + 1)):
                    paginas[n] = texto
                    falhou = falhou or not ok
            for h in paginas.values():
                for p in proposicoes_da_pagina(h):
                    if p["ano"] > hoje.year and p["dataApresentacao"]:   # erro de digitação na fonte ("75/2075" entrado em 2025)
                        p["ano"] = int(p["dataApresentacao"][:4])
                    if p["ano"] >= ANO_PROPOSICOES:
                        brutos[(sigla, p["numero"], p["ano"])] = {**p, "tipo": sigla, "tipoDescricao": descricao, "emTramitacao": opcao == "T",
                                                                 "fonte": base}
            print(f"CE: proposições {tabela}/{opcao}: {len(paginas)} páginas")
    governo = {k: brutos.pop(k) for k in [k for k in brutos if k[0] in SIGLAS_GOVERNO]}
    ligacao = coletor.ligar(list(dict.fromkeys(a for p in brutos.values() for a in autores(p["autor"]))), lista_deputados)
    nomes = {d["id"]: d["nome"] for d in lista_deputados}
    sem_par = set()
    por_ano: dict[int, dict[str, dict]] = {}
    movimentos: dict[str, list] = {}
    for (sigla, numero, ano), p in sorted(brutos.items()):
        ids = sorted({ligacao[a] for a in autores(p["autor"]) if a in ligacao})
        if not ids:
            sem_par.add(p["autor"])
            continue
        chave = f"{sigla}-{numero}-{ano}"
        por_ano.setdefault(ano, {})[chave] = materia_do_deputado(p, ids)
        movimentos[chave] = p.get("movimentos") or []
    do_governo: dict[int, dict[str, dict]] = {}
    for (sigla, numero, ano), p in sorted(governo.items()):
        do_governo.setdefault(ano, {})[f"{sigla}-{numero}-{ano}"] = materia_do_governo(p)
    for ano in sorted(por_ano.keys() | do_governo.keys()):
        novos = [proposicao(c, m, nomes) for c, m in {**por_ano.get(ano, {}), **do_governo.get(ano, {})}.items()]
        trams = [t for c in por_ano.get(ano, {}) for t in tramitacoes(c, ano, por_ano[ano][c]["linkTexto"] or por_ano[ano][c]["fonte"], movimentos[c])]
        if falhou:   # leitura parcial: o que já estava gravado não se perde
            coletor.gravar([*novos, *trams])
        else:
            outros = [r for r in coletor.armazem.ler_modelos(coletor.CHAVE, Proposicao, ano) if r.fonte_id != F_PROPOSICOES]
            coletor.substituir("proposicao", ano, [*outros, *novos])
            coletor.substituir("tramitacao", ano, trams)
        if por_ano.get(ano):
            coletor.gravar([comum.coleta_arquivo(F_PROPOSICOES, "materias", ano, hoje)])
        if do_governo.get(ano):
            coletor.gravar([comum.coleta_arquivo(F_PROPOSICOES, "governo", ano, hoje)])
    print(f"CE: {sum(len(m) for m in por_ano.values())} projetos de deputados em {len(por_ano)} anos ({len(brutos)} lidos)")
    if sem_par:
        print(f"AVISO: CE: autores sem deputado da lista ({len(sem_par)}): {sorted(sem_par)[:15]}", file=sys.stderr)


def etapas(coletor) -> list:
    return [("deputados", lambda: deputados(coletor)), ("votações", lambda: votacoes(coletor)), ("proposições", lambda: proposicoes(coletor))]


# ---------------------------------------------------------------- contratos (amostras reais em tests/fixtures/contratos)

def conferir_deputados(registro):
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


def conferir_votacoes_lista(registro):
    lista = votacoes_da_pagina(registro["html"] + "</td></tr>")
    falhas = []
    if not lista:
        return ["tabela de votações nominais sem links de XLSX"], []
    falhas += ["linha de votação sem id, data, matéria ou PDF" for v in lista if not (v["id"] and v["data"] and v["materia"] and v["pdf"])]
    return falhas, []


def conferir_votacao_xlsx(registro):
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


def conferir_proposicoes(registro):
    falhas = []
    if ultima_pagina(registro["html"]) < 2:
        falhas.append("paginação (link 'Última') não reconhecida")
    itens = proposicoes_da_pagina(registro["html"])
    if not itens:
        return falhas + ["nenhuma proposição reconhecida"], []
    for p in itens:
        falhas += comum.campos_vazios(p, ("autor", "ementa", "dataApresentacao"), "proposição")
    return falhas, []


CONTRATOS_LEGISLATIVO = [
    {"nome": "estadual_ce_deputados", "fonte": LISTA_URL, "buscar": None, "usados": [], "html": conferir_deputados},
    {"nome": "estadual_ce_votacoes_lista", "fonte": VOTACOES_URL, "buscar": None, "usados": [], "html": conferir_votacoes_lista},
    {"nome": "estadual_ce_votacao_xlsx", "fonte": VOTACOES_URL, "buscar": None, "usados": [], "html": conferir_votacao_xlsx},
    {"nome": "estadual_ce_proposicoes", "fonte": PROPOSICOES, "buscar": None, "usados": [], "html": conferir_proposicoes},
]
