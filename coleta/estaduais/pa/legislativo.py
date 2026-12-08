"""Parte legislativa da Assembleia do Pará (ALEPA): deputados, presença, votações nominais, pautas e atas, normas legais.

Porte das funções legislativas de `scripts/coletar_estadual_pa.py`. As proposições de PA só existem como matéria votada (o pager da lista de
proposições não se reproduz): a `Proposicao` é a matéria de uma votação nominal, com o mesmo id (`vot_...`) da `Votacao`.

Etapas (ordem de `etapas`): `deputados`, `presença`, `votações`, `pautas e atas`, `normas`. Registros e `detalhes` (o que não tem campo no esquema,
com as mesmas chaves do arquivo antigo):
- `Parlamentar` <- `deputados.json` (`id_fonte` = id da ficha, ou `sem-<nome>`; `detalhes`: titular, ordem).
- `Presenca` <- `presenca.json` (`id_fonte` = idDeputado|AAAA-MM; `sessoes` = totalSessoes; `detalhes`: licenca).
- `Votacao` <- `votacoes.json` (`id_fonte` = `vot_...`; `detalhes`: aprovada, sim, nao, abstencoes, idProposicao, idVotacao, turno, autor, sessao),
  `Voto` <- `votos` (`id_fonte` = <vot>|<idDeputado>, com `|n` a partir do segundo voto do mesmo id, o de "Sem Nome"; `detalhes`: ordem),
  `Proposicao` <- `materias_votadas.json` (`detalhes`: tipoDescricao), `MesVotacoes` <- `meses`.
- `Sessao` <- `pautas_<ano>.json` (`tipo` pauta ou ata; `detalhes`: id, tipo, arquivos), `MesPautas` <- `meses`.
- `Norma` <- `leis_<ano>.json` (`ano` do registro = o do arquivo; `detalhes`: ano, link, fonte).
- `ColetaArquivo` <- `coletadoEm` de cada arquivo.

Rede só por `coletor.get/post`: os filtros de votações, presença, pautas e atas são callbacks DevExpress por POST (cookie vem do GET da página).
"""

import os
import re
import sys
from datetime import date
from html import unescape

from coleta.base import PrazoEsgotado, meses_recentes
from coleta.estaduais.pa import comum
from coleta.estaduais.pa.comum import (
    ALEPA, CASA, F_ALEPA, F_ATAS, F_NORMAS, F_PAUTAS, F_VOTACAO, F_VOTACOES, FICHA_URL, FREQUENCIA_URL, MESES_RECENTES, NORMAS_API, NORMAS_LIMITE,
    NORMAS_PAGINA, NORMAS_TIPOS, PAUTAS, VOTACAO_URL, VOTACOES_LISTA_URL, VOTACOES_PAGINA, VOTOS_PA)
from nucleo import ids, normalizar
from nucleo.esquemas import Norma, Parlamentar, Presenca, Proposicao, Sessao, Votacao, Voto
from nucleo.esquemas.base import Registro


class MesVotacoes(Registro):
    """Mês da lista de votações já lido (`id_fonte` = AAAA-MM): dia da leitura e as votações (idProposicao|idVotacao) cujo detalhe já foi lido."""

    ENTIDADE = "mes_votacoes"
    lido_em: str
    lidas: list[str] = []


class MesPautas(Registro):
    """Mês de pautas ou atas já lido (`id_fonte` = <tipo>|AAAA-MM): dia da leitura."""

    ENTIDADE = "mes_pautas"
    dia: str


# ---------------------------------------------------------------- deputados e presença

def parse_cartoes(html: str) -> dict:
    """{totalSessoes, deputados:[{id, nome, partido, foto, ficha, presente, licenciado, ausente}]} da página de frequência."""
    total = re.search(r"Total de sess.es:\s*(\d+)", html)
    deputados = []
    for bloco in html.split("card-frequencia-deputados")[1:]:
        h3 = re.search(r"<h3><b>(.*?)</b></h3>", bloco, re.S)
        if not h3:
            continue
        nome_partido = comum.limpar(h3.group(1))
        m = re.match(r"(.*?)\s*\(([^()]*)\)$", nome_partido)
        nome, partido = (m.group(1), m.group(2)) if m else (nome_partido, None)
        link = re.search(r"href='/Institucional/Deputado/(\d+)'", bloco)
        foto = re.search(r'<img src="([^"]+)"', bloco)
        contagens = {k: int(v) for k, v in re.findall(r"<p><b>(Presente|Licenciado|Ausente):\s*</b>(\d+)</p>", bloco)}
        deputados.append({"id": link.group(1) if link else None, "nome": nome, "partido": comum.sigla_partido(partido),
                          "foto": foto.group(1).replace("\\", "/").split("?")[0].replace(" ", "%20") if foto else None,
                          "ficha": FICHA_URL.format(link.group(1)) if link else None,
                          "presente": contagens.get("Presente"), "licenciado": contagens.get("Licenciado"), "ausente": contagens.get("Ausente")})
    return {"totalSessoes": int(total.group(1)) if total else None, "deputados": deputados}


def parse_ficha(html: str) -> dict:
    civil = re.search(r"Nome completo:\s*(?:<[^>]+>\s*)*([^<]+)", html)
    email = re.search(r"mailto:([^\"'>\s]+)", html)
    return {"nomeCivil": " ".join(unescape(civil.group(1)).split()) if civil else None, "email": comum.email(email.group(1)) if email else None}


def id_deputado(d: dict) -> str:
    return d["id"] or "sem-" + re.sub(r"\W+", "-", normalizar.sem_acento(d["nome"]))


def parlamentar(id_fonte: str, url: str | None, nome: str, nome_civil, partido, foto, email, ordem: int) -> Parlamentar:
    return Parlamentar(fonte_id=F_ALEPA, id_fonte=id_fonte, url=url, casa=CASA, uf=comum.UF, nome=nome, nome_civil=nome_civil, partido=partido,
                       foto=foto, legislatura=comum.LEGISLATURA, email=email, detalhes={"titular": True, "ordem": ordem})


def presenca(pid: str, periodo: str, presente, ausente, licenca, total) -> Presenca:
    """`periodo` = "AAAA-MM"; `total` = totalSessoes da página."""
    return Presenca(fonte_id=F_ALEPA, id_fonte=f"{pid}|{periodo}", url=FREQUENCIA_URL, parlamentar=pid, ano=int(periodo[:4]), mes=int(periodo[5:7]),
                    sessoes=total, presencas=presente, ausencias=ausente, detalhes={"licenca": licenca})


def presencas_do_mes(pagina: dict, ano: int, mes: int) -> list[Presenca]:
    return [presenca(id_deputado(d), f"{ano}-{mes:02d}", d["presente"], d["ausente"], d["licenciado"], pagina["totalSessoes"])
            for d in pagina["deputados"] if d["presente"] is not None]


def consulta_frequencia(coletor, ano: int, mes: int) -> str:
    return coletor.post(FREQUENCIA_URL, data={"__DXCallbackName": "cbpFrequencia", "__DXCallbackArgument": "c0:", "ano": str(ano), "mes": str(mes),
                                              "tipoSessao": "0"}, timeout=60).text


# ---------------------------------------------------------------- votações nominais

def parse_lista_votacoes(html: str) -> list[dict]:
    """[{idProposicao, idVotacao, data, titulo}] do mês, sem repetir (cada cartão tem também os links de download)."""
    itens = {}
    padrao = r"<a class='pauta-item-title' href='/Legislativo/DetalhesVotacaoNominal\?IdProposicao=(\d+)&(?:amp;)?IdVotacao=(\d+)'>(.*?)</a>"
    for m in re.finditer(padrao, html, re.S):
        texto = comum.limpar(m.group(3))
        d = re.match(r"(\d{2}/\d{2}/\d{4})\s*-\s*(.*)", texto)
        itens[(m.group(1), m.group(2))] = {"idProposicao": m.group(1), "idVotacao": m.group(2),
                                           "data": normalizar.data_br_iso(d.group(1)) if d else None, "titulo": d.group(2) if d else texto}
    return list(itens.values())


def parse_votacao(html: str) -> dict:
    """{sessaoTipo, sessaoNumero, projeto, data, autor, turno, resultado, votos:{SIM:[[nome, partido]]...}, quantidades:{SIM:n...}}."""
    campos = {normalizar.sem_acento(comum.limpar(k)): comum.limpar(v) for k, v in re.findall(r"<td><strong>(.*?):</strong>(.*?)</td>", html, re.S)}
    votos, quantidades = {}, {}
    partes = re.split(r'<div class="section-title">(.*?)</div>', html)
    for rotulo, corpo in zip(partes[1::2], partes[2::2], strict=False):
        chave = normalizar.sem_acento(comum.limpar(rotulo)).upper()
        itens = [comum.limpar(x) for x in re.findall(r'<div class="voto-item">(.*?)</div>', corpo, re.S)]
        votos[chave] = [[itens[i], itens[i + 1] if i + 1 < len(itens) else None] for i in range(0, len(itens), 2)]
        q = re.search(r"Quantidade:\s*(\d+)", corpo)
        quantidades[chave] = int(q.group(1)) if q else None
    return {"sessaoTipo": campos.get("tipo"), "sessaoNumero": campos.get("numero"), "projeto": campos.get("projeto"),
            "data": normalizar.data_br_iso(campos.get("data")), "autor": campos.get("autor"),
            "turno": campos.get("turno"), "resultado": campos.get("resultado"), "votos": votos, "quantidades": quantidades}


def materia_votada(projeto: str | None, turno: str | None) -> dict:
    """{tipo, tipoDescricao, numero, ano, ementa} do texto "PROJETO DE LEI COMPLEMENTAR N º 10/2026" e do turno."""
    texto = " ".join((projeto or "").split())
    m = re.match(r"(.*?)\s+N\s*[º°o]?\s*(\d+)/(\d{4})$", texto)
    tipo = (m.group(1) if m else texto).strip()
    chave = normalizar.sem_acento(tipo).upper()
    sigla = comum.SIGLAS.get(chave) or "".join(w[0] for w in chave.split() if len(w) > 2) or "VOT"
    return {"tipo": sigla, "tipoDescricao": tipo.capitalize() + (f" ({turno.lower()})" if turno else ""),
            "numero": int(m.group(2)) if m else None, "ano": int(m.group(3)) if m else None, "ementa": None}


def votacao_gravada(lido: dict, item: dict, ligacao: dict) -> tuple[str, dict, dict, list]:
    """(id, votação, matéria votada, [(nome, partido)] de cada voto de `votação["votos"]`) de uma votação lida; o voto de nome sem deputado
    ligado não é gravado. A votação tem o formato de `votacoes.json` antigo."""
    vid = ids.gerar_id("vot", comum.FONTE_ID, f"{item['idProposicao']}|{item['idVotacao']}")
    votos = [(ligacao[n], VOTOS_PA[rotulo], n, p) for rotulo, lista in lido["votos"].items() if rotulo in VOTOS_PA for n, p in lista if n in ligacao]
    votos.sort(key=lambda v: str(v[0]))
    q = lido["quantidades"]
    contagem = {k: q.get(rotulo) if q.get(rotulo) is not None else len(lido["votos"].get(rotulo, []))
                for k, rotulo in (("sim", "SIM"), ("nao", "NAO"), ("abstencoes", "ABSTENCAO"))}
    votacao = {"data": lido["data"] or item["data"], "idMateria": vid, "aprovada": comum.aprovada(lido["resultado"]), "resultado": lido["resultado"], **contagem,
               "votos": [[v[0], v[1]] for v in votos], "fonte": VOTACAO_URL.format(item["idProposicao"], item["idVotacao"]),
               "idProposicao": item["idProposicao"], "idVotacao": item["idVotacao"], "turno": lido["turno"], "autor": lido["autor"],
               "sessao": " ".join(x for x in (lido["sessaoTipo"], lido["sessaoNumero"]) if x) or None}
    return vid, votacao, materia_votada(lido["projeto"] or item["titulo"], lido["turno"]), [(v[2], v[3]) for v in votos]


def votacao(vid: str, v: dict) -> Votacao:
    return Votacao(fonte_id=F_VOTACAO, id_fonte=vid, url=v.get("fonte"), ano=comum.ano_de(v.get("data")), casa=CASA, data=v.get("data"), proposicao=vid,
                   resultado=v.get("resultado"),
                   detalhes={k: v.get(k) for k in ("aprovada", "sim", "nao", "abstencoes", "idProposicao", "idVotacao", "turno", "autor", "sessao")})


def votos_da_votacao(vid: str, v: dict, nomes: list | None = None) -> list[Voto]:
    """Um `Voto` por item de `v["votos"]` ([[idDeputado, voto]]); `nomes` = [(nome, partido)] na mesma ordem, quando se conhece."""
    vistos: dict[str, int] = {}
    registros = []
    for k, (pid, voto) in enumerate(v.get("votos") or []):
        pid = str(pid)
        vistos[pid] = vistos.get(pid, 0) + 1
        nome, partido = nomes[k] if nomes else (None, None)
        registros.append(Voto(fonte_id=F_VOTACAO, id_fonte=f"{vid}|{pid}" + (f"|{vistos[pid]}" if vistos[pid] > 1 else ""), url=v.get("fonte"),
                              ano=comum.ano_de(v.get("data")), votacao=vid, parlamentar=pid, nome=nome, voto=voto, partido=partido, detalhes={"ordem": k}))
    return registros


def materia(vid: str, m: dict, url: str | None) -> Proposicao:
    return Proposicao(fonte_id=F_VOTACAO, id_fonte=vid, url=url, casa=CASA, tipo=m.get("tipo"), numero=None if m.get("numero") is None else str(m["numero"]),
                      ano=m.get("ano"), ementa=m.get("ementa"), detalhes={"tipoDescricao": m.get("tipoDescricao")})


def mes_votacoes(periodo: str, lido_em: str, lidas) -> MesVotacoes:
    return MesVotacoes(fonte_id=F_VOTACOES, id_fonte=periodo, url=VOTACOES_PAGINA, ano=int(periodo[:4]), lido_em=lido_em, lidas=sorted(lidas))


def consulta_lista_votacoes(coletor, ano: int, mes: int) -> str:
    return coletor.post(VOTACOES_LISTA_URL, data={"__DXCallbackName": "cbpPautas", "__DXCallbackArgument": "c0:", "ano": str(ano), "mes": str(mes)},
                        timeout=60).text


def consulta_votacao(coletor, item: dict) -> str:
    return coletor.get(VOTACAO_URL.format(item["idProposicao"], item["idVotacao"]), timeout=60).text


# ---------------------------------------------------------------- normas legais

def parse_norma(n: dict) -> dict | None:
    numero = comum.compactar(n.get("numero"))
    if n.get("id") is None or not numero:
        return None
    return {"tipo": comum.compactar(n.get("tipo")), "numero": numero, "ano": int(n["ano"]) if str(n.get("ano")).isdigit() else None,
            "ementa": comum.compactar(n.get("ementa")), "link": comum.compactar(n.get("link_pdf")), "fonte": NORMAS_PAGINA}


def norma(ano: int, nid, n: dict) -> Norma:
    """`n` no formato de `parse_norma`; `ano` = o do arquivo `leis_<ano>.json` (o da norma fica em `detalhes.ano`)."""
    return Norma(fonte_id=F_NORMAS, id_fonte=str(nid), url=n.get("link") or NORMAS_PAGINA, ano=ano, casa=CASA, tipo=n.get("tipo"), numero=n.get("numero"),
                 ementa=n.get("ementa"), detalhes={"ano": n.get("ano"), "link": n.get("link"), "fonte": n.get("fonte")})


def consulta_normas(coletor, ano: int, tipo: int, numero: str = "") -> list[dict]:
    j = coletor.json(NORMAS_API, params={"ano": ano, "tipo": tipo, "numero": numero, "q": ""}, timeout=60)
    if not j.get("status"):
        raise RuntimeError(f"leis.php ano={ano} tipo={tipo} numero={numero}: status falso")
    lista = j.get("resultados") or []
    if tipo == 4 and not numero and ano == coletor.hoje.year and lista:
        coletor.gravar_amostra("estadual_pa_normas", {"fonte": NORMAS_API, "capturadoEm": coletor.hoje.isoformat(), "amostra": {"resultados": lista[:3]}})
    return lista


def normas_do_tipo(coletor, ano: int, tipo: int) -> dict:
    """{id: norma}. A API devolve no máximo NORMAS_LIMITE por chamada e `numero` casa por trecho: resposta cheia é refeita com mais um
    dígito (0-9) no fim do trecho, até vir menos que o limite; todo número é achado pelo trecho que o começa."""
    achadas, fila, vistos = {}, [""], set()
    while fila:
        trecho = fila.pop(0)
        if trecho in vistos:
            continue
        vistos.add(trecho)
        lista = consulta_normas(coletor, ano, tipo, trecho)
        for n in lista:
            if (achada := parse_norma(n)):
                achadas[str(n["id"])] = achada
        if len(lista) >= NORMAS_LIMITE:
            fila += [trecho + d for d in "0123456789"]
    return achadas


def normas_do_ano(coletor, ano: int) -> dict:
    achadas = {}
    for tipo in NORMAS_TIPOS:
        achadas |= normas_do_tipo(coletor, ano, tipo)
    return dict(sorted(achadas.items(), key=lambda kv: (kv[1]["tipo"] or "", int(kv[1]["numero"]) if kv[1]["numero"].isdigit() else 0, kv[0])))


# ---------------------------------------------------------------- pautas e atas

def parse_pautas(tipo: str, html: str) -> list[dict]:
    """[{id, tipo, titulo, data, arquivos:[{nome, url}]}] de um mês. Pauta: link para a página da pauta; ata: PDF em downloads.alepa.pa.gov.br."""
    itens = {}
    for m in re.finditer(r"<a class='pauta-item-title'(?: target='_blank')? href='([^']+)'>(.*?)</a>", html, re.S):
        href, texto = unescape(m.group(1)), comum.limpar(m.group(2))
        idf = re.search(r"(?:Id=|/)(\d+)(?:\.\w+)?$", href)
        if not idf:
            continue
        d = re.match(r"(\d{2}/\d{2}/\d{4})\s*-\s*(.*)", texto)
        titulo = d.group(2) if d else texto
        itens[idf.group(1)] = {"id": idf.group(1), "tipo": tipo, "titulo": titulo, "data": normalizar.data_br_iso(d.group(1)) if d else None,
                               "arquivos": [{"nome": titulo, "url": href if href.startswith("http") else ALEPA + href}]}
    return list(itens.values())


def sessao(ano: int, i: dict) -> Sessao:
    """`i` no formato de item de `pautas_<ano>.json`; `ano` = o do arquivo."""
    ata = i["tipo"] == "atas"
    arquivos = i.get("arquivos") or []
    return Sessao(fonte_id=F_ATAS if ata else F_PAUTAS, id_fonte=f"{i['tipo']}|{i['id']}", url=arquivos[0]["url"] if arquivos else None, ano=ano, casa=CASA,
                  data=i.get("data"), tipo="ata" if ata else "pauta", titulo=i.get("titulo"),
                  detalhes={"id": i["id"], "tipo": i["tipo"], "arquivos": arquivos})


def mes_pautas(tipo: str, ano: int, mes: int, dia: str) -> MesPautas:
    return MesPautas(fonte_id=F_ATAS if tipo == "atas" else F_PAUTAS, id_fonte=f"{tipo}|{ano}-{mes:02d}", url=PAUTAS[tipo][0], ano=ano, dia=dia)


def consulta_pautas(coletor, tipo: str, ano: int, mes: int) -> str:
    _, url, callback = PAUTAS[tipo]
    return coletor.post(url, data={"__DXCallbackName": callback, "__DXCallbackArgument": "c0:", "ano": str(ano), "mes": str(mes)}, timeout=60).text


# ---------------------------------------------------------------- etapas

def _gravando() -> bool:
    return os.environ.get("MB_GRAVAR_AMOSTRAS") == "1"


def recortar_cartoes(html: str, n: int = 2) -> str:
    inicio = html.index("<h3 class='sub-title'>")
    blocos = [m.start() for m in re.finditer(r'<div id="cardView_DXDataCard\d+"', html)]
    fim = html.index("</table>", blocos[n - 1]) if len(blocos) >= n else len(html)
    fim = blocos[n] if len(blocos) > n else fim
    return html[inicio:fim]


def recortar_votacao(html: str, n: int = 2) -> str:
    inicio = html.index('<table class="table-header">')
    corpo = html[inicio:]

    def reduzir(m):
        itens = re.findall(r'<div class="voto-item">.*?</div>', m.group(2), re.S)[: n * 2]
        return m.group(1) + "".join(itens) + m.group(3)

    return re.sub(r'(<div class="votos-lista">)(.*?)(</div>\s*<p class="quantidade">)', reduzir, corpo, flags=re.S)


def recorte_pautas(html: str, n: int = 2) -> str:
    return "".join(m.group(0) for _, m in zip(range(n), re.finditer(r"<a class='pauta-item-title'.*?</a>", html, re.S), strict=False))


def _amostra(coletor, nome: str, fonte: str, amostra: dict) -> None:
    coletor.gravar_amostra(nome, {"fonte": fonte, "capturadoEm": coletor.hoje.isoformat(), "amostra": amostra})


def deputados(coletor) -> None:
    html = coletor.get(FREQUENCIA_URL, timeout=30).text
    atual = parse_cartoes(html)
    if not atual["deputados"]:
        coletor.avisar("PA: nenhum deputado na página de frequência")
        return
    if _gravando():
        _amostra(coletor, "estadual_pa_frequencia", FREQUENCIA_URL, {"trecho": recortar_cartoes(html)})
    antigos = {d["id"]: d for d in comum.deputados(coletor)}
    registros = []
    ficha_amostrada = False
    for ordem, d in enumerate(atual["deputados"]):
        ficha = {}
        if d["id"]:
            if d["id"] in antigos and antigos[d["id"]].get("nomeCivil"):
                ficha = {"nomeCivil": antigos[d["id"]]["nomeCivil"], "email": antigos[d["id"]].get("email")}
            else:
                try:
                    pagina = coletor.get(d["ficha"], timeout=30).text
                except PrazoEsgotado:
                    raise
                except Exception:  # noqa: BLE001 - ficha fora do ar: o deputado entra sem nome civil e e-mail, como antes
                    pagina = None
                if pagina is not None:
                    ficha = parse_ficha(pagina)
                    if _gravando() and not ficha_amostrada:
                        ficha_amostrada = True
                        i = pagina.index("Nome completo")
                        _amostra(coletor, "estadual_pa_ficha", d["ficha"], {"trecho": pagina[max(i - 400, 0): i + 600],
                                                                           "email": re.search(r"mailto:[^\"']+", pagina).group(0)})
        registros.append(parlamentar(id_deputado(d), d["ficha"] or FREQUENCIA_URL, normalizar.nome_limpo(d["nome"]), ficha.get("nomeCivil"), d["partido"],
                                     d["foto"], ficha.get("email"), ordem))
    coletor.substituir("parlamentar", None, registros)
    print(f"PA: {len(registros)} deputados")


def presencas(coletor) -> None:
    hoje = coletor.hoje
    total = 0
    for ano in range(comum.PRIMEIRO_ANO, hoje.year + 1):
        for mes in (m for m in coletor.meses_a_ler("presenca", ano, MESES_RECENTES) if (ano, m) >= comum.PRIMEIRO_MES):
            pagina = parse_cartoes(consulta_frequencia(coletor, ano, mes))
            novos = presencas_do_mes(pagina, ano, mes) if pagina["totalSessoes"] else []
            outros = [p for p in coletor.armazem.ler_modelos(coletor.CHAVE, Presenca, ano) if p.mes != mes]
            coletor.substituir("presenca", ano, outros + novos)
            total += len(novos)
    coletor.gravar([comum.coleta_arquivo(F_ALEPA, "presenca", None, hoje)])
    print(f"PA: presença {total} registros lidos")


def votacoes(coletor) -> None:
    from nucleo.identidades import SEM_NOME   # aqui dentro: o módulo é carregado só quando um coletor liga nomes

    hoje = coletor.hoje
    lista_deputados = comum.deputados(coletor)
    if not lista_deputados:
        coletor.avisar("PA: votações sem deputados gravados")
        return
    estado = {r["id_fonte"]: r for r in coletor.armazem.ler(coletor.CHAVE, "mes_votacoes")}
    recentes = meses_recentes(hoje, MESES_RECENTES)
    coletor.get(VOTACOES_PAGINA, timeout=30)
    sem_par: set = set()
    lidos = 0
    amostrado = False
    for ano, mes in comum.meses_ate(hoje):
        periodo = f"{ano}-{mes:02d}"
        if periodo in estado and (ano, mes) not in recentes and not coletor.completa:
            continue
        lidas = set(estado.get(periodo, {}).get("lidas", []))
        novos = []
        for item in parse_lista_votacoes(consulta_lista_votacoes(coletor, ano, mes)):
            chave = f"{item['idProposicao']}|{item['idVotacao']}"
            if chave not in lidas:
                html = consulta_votacao(coletor, item)
                novos.append((chave, item, parse_votacao(html), html))
        nomes = sorted({n for _, _, lido, _ in novos for lista in lido["votos"].values() for n, _ in lista})
        ligacao = coletor.ligar(nomes, lista_deputados, sem_nome=True) if nomes else {}
        registros = []
        for chave, item, lido, html in novos:
            lidas.add(chave)
            if not any(lido["votos"].get(r) for r in VOTOS_PA):
                continue
            sem_par |= {n for lista in lido["votos"].values() for n, _ in lista if ligacao.get(n) == SEM_NOME}
            vid, v, m, nomes_votos = votacao_gravada(lido, item, ligacao)
            registros += [votacao(vid, v), *votos_da_votacao(vid, v, nomes_votos), materia(vid, m, v["fonte"])]
            lidos += 1
            if _gravando() and not amostrado:
                amostrado = True
                d = item["data"] or "0000-00-00"
                _amostra(coletor, "estadual_pa_votacao_nominal", VOTACOES_PAGINA, {
                    "lista": f"<a class='pauta-item-title' href='/Legislativo/DetalhesVotacaoNominal?IdProposicao={item['idProposicao']}"
                             f"&IdVotacao={item['idVotacao']}'>{d[8:]}/{d[5:7]}/{d[:4]} - {item['titulo']}</a>", "detalhe": recortar_votacao(html)})
        registros += [mes_votacoes(periodo, hoje.isoformat(), lidas), comum.coleta_arquivo(F_VOTACOES, "votacoes", None, hoje)]
        coletor.gravar(registros)
        estado[periodo] = {"lidas": sorted(lidas)}
    if sem_par:
        print(f"AVISO: PA: votos de nomes ligados a Sem Nome: {', '.join(sorted(sem_par))}", file=sys.stderr)
    print(f"PA: votações {lidos} lidas")


def _por_ano(coletor, rotulo: str, ano: int, fn) -> None:
    """Roda `fn` isolando a falha do ano: o prazo esgotado sobe, qualquer outro erro vira aviso e as demais etapas seguem."""
    try:
        fn()
    except PrazoEsgotado:
        raise
    except Exception as e:  # noqa: BLE001
        coletor.avisar(f"PA: {rotulo} {ano}: {e}")


def pautas_e_atas(coletor) -> None:
    hoje = coletor.hoje
    recentes = meses_recentes(hoje, MESES_RECENTES)

    def do_ano(ano: int) -> None:
        meses = {r["id_fonte"] for r in coletor.armazem.ler(coletor.CHAVE, "mes_pautas", ano)}
        achados = 0
        amostra = {}
        for tipo, (pagina, _, _) in PAUTAS.items():
            coletor.get(pagina, timeout=30)
            for mes in range(1, 13 if ano < hoje.year else hoje.month + 1):
                chave = f"{tipo}|{ano}-{mes:02d}"
                if chave in meses and (ano, mes) not in recentes and not coletor.completa:
                    continue
                html = consulta_pautas(coletor, tipo, ano, mes)
                itens = parse_pautas(tipo, html)
                achados += len(itens)
                if itens and ano == hoje.year and tipo not in amostra and _gravando():
                    amostra[tipo] = recorte_pautas(html)
                coletor.gravar([*(sessao(ano, i) for i in itens), mes_pautas(tipo, ano, mes, hoje.isoformat())])
        coletor.gravar([comum.coleta_arquivo(F_PAUTAS, "pautas", ano, hoje)])
        if len(amostra) == len(PAUTAS):
            _amostra(coletor, "estadual_pa_pautas_atas", comum.PAUTAS_PAGINA, amostra)
        print(f"PA: {ano} pautas e atas lidas {achados}")

    for ano in range(comum.PRIMEIRO_ANO_LEGISLATIVO, hoje.year + 1):
        if not coletor.ano_encerrado("sessao", ano):
            _por_ano(coletor, "pautas e atas", ano, lambda ano=ano: do_ano(ano))


def normas(coletor) -> None:
    hoje = coletor.hoje

    def do_ano(ano: int) -> None:
        anteriores = list(coletor.armazem.ler(coletor.CHAVE, "norma", ano))
        coletado = next((r["coletado_em"] for r in coletor.armazem.ler(coletor.CHAVE, "coleta_arquivo", ano) if r["arquivo"] == "leis"), None)
        recente = coletado and (hoje - date.fromisoformat(coletado)).days < comum.NORMAS_RELER_DIAS
        if anteriores and (coletor.ano_encerrado("norma", ano) or (recente and not coletor.completa)):
            return
        achadas = normas_do_ano(coletor, ano)
        if not achadas and anteriores:
            raise RuntimeError(f"banco de leis devolveu lista vazia para {ano}; mantém o arquivo anterior")
        coletor.substituir("norma", ano, [norma(ano, nid, n) for nid, n in achadas.items()])
        coletor.gravar([comum.coleta_arquivo(F_NORMAS, "leis", ano, hoje)])
        print(f"PA: {ano} normas {len(achadas)}")

    for ano in range(comum.PRIMEIRO_ANO_LEGISLATIVO, hoje.year + 1):
        _por_ano(coletor, "normas", ano, lambda ano=ano: do_ano(ano))


def etapas(coletor) -> list:
    return [("deputados", lambda: deputados(coletor)), ("presença", lambda: presencas(coletor)), ("votações", lambda: votacoes(coletor)),
            ("pautas e atas", lambda: pautas_e_atas(coletor)), ("normas", lambda: normas(coletor))]


# ---------------------------------------------------------------- contratos (amostras reais em tests/fixtures/contratos)

def conferir_frequencia(registro: dict):
    pagina = parse_cartoes(registro["trecho"])
    falhas = []
    if not pagina["totalSessoes"] and pagina["totalSessoes"] != 0:
        falhas.append("sem 'Total de sessões'")
    if not pagina["deputados"]:
        falhas.append("nenhum cartão de deputado")
    for d in pagina["deputados"]:
        falhas += comum.campos_vazios(d, ("id", "nome", "partido", "foto", "presente", "ausente"), "deputado", vazios=(None,))
    return falhas, []


def conferir_ficha(registro: dict):
    ficha = parse_ficha(registro["trecho"] + registro["email"])
    return [f"ficha sem {k}" for k, v in ficha.items() if not v], []


def conferir_votacao(registro: dict):
    itens = parse_lista_votacoes(registro["lista"])
    falhas = [] if itens else ["lista de votações sem item"]
    for i in itens:
        falhas += comum.campos_vazios(i, ("idProposicao", "idVotacao", "data", "titulo"), "item")
    lido = parse_votacao(registro["detalhe"])
    falhas += comum.campos_vazios(lido, ("projeto", "data", "turno", "resultado", "sessaoTipo", "sessaoNumero"), "votação")
    novos = set(lido["votos"]) - set(VOTOS_PA)
    if novos:
        falhas.append(f"voto novo na votação: {', '.join(sorted(novos))}")
    if not any(lido["votos"].get(r) for r in VOTOS_PA):
        falhas.append("votação sem nomes")
    for lista in lido["votos"].values():
        for nome, partido in lista:
            falhas += [f"voto de {nome or '?'} sem {c}" for c, v in (("nome", nome), ("partido", partido)) if not v]
    return falhas, []


def conferir_normas(registro: dict):
    falhas = [] if registro["resultados"] else ["nenhuma norma lida"]
    for n in registro["resultados"]:
        falhas += comum.campos_vazios(parse_norma(n) or {}, ("tipo", "numero", "ano", "ementa", "link"), "norma", vazios=(None, ""))
    return falhas, []


def conferir_pautas(registro: dict):
    falhas = []
    for tipo in PAUTAS:
        itens = parse_pautas(tipo, registro.get(tipo, ""))
        if not itens:
            falhas.append(f"{tipo}: nenhum item")
        for i in itens:
            falhas += comum.campos_vazios(i, ("id", "titulo", "data", "arquivos"), tipo, vazios=(None, ""))
            if not i["arquivos"][0]["url"].startswith("http"):
                falhas.append(f"{tipo}: link sem http")
    return falhas, []


CONTRATOS_LEGISLATIVO = [
    {"nome": "estadual_pa_frequencia", "fonte": FREQUENCIA_URL, "buscar": None, "usados": [], "html": conferir_frequencia},
    {"nome": "estadual_pa_ficha", "fonte": FICHA_URL.format(1024), "buscar": None, "usados": [], "html": conferir_ficha},
    {"nome": "estadual_pa_votacao_nominal", "fonte": VOTACOES_PAGINA, "buscar": None, "usados": [], "html": conferir_votacao},
    {"nome": "estadual_pa_normas", "fonte": NORMAS_API, "buscar": None, "usados": [], "html": conferir_normas},
    {"nome": "estadual_pa_pautas_atas", "fonte": PAUTAS["ordem-do-dia"][0], "buscar": None, "usados": [], "html": conferir_pautas},
]
