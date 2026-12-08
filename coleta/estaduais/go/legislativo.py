"""Deputados, votações nominais e requerimentos da Assembleia de Goiás (Alego).

Porte de `scripts/coletar_estadual_go.py`. Fontes: o portal (lista e ficha dos deputados, HTML renderizado no servidor) e a API JSON pública da Transparência
(`votacoes.json`, `requerimentos`). Desde 2023. Host só responde a IP do Brasil (`brasil: true` no registro de fontes).

Não coletado: presença (a API só dá datas e pauta das sessões), emendas (não existem na fonte), projetos de lei e outras proposições (processos/busca-avancada
devolve vazio sem os parâmetros certos; busca-simples dá erro 500).

Etapas:
- `deputados`: relê a lista; a ficha (nome civil, foto) só é lida de quem não tem nome civil gravado.
- `votações`: anos encerrados (anteriores ao passado) vêm do armazém; só o ano passado e o corrente são lidos de novo (a primeira vez, desde 2023).
- `requerimentos`: a API só lista até 2023; o ano já lido não é relido, salvo na releitura completa.
"""

import re

from coleta.base import PrazoEsgotado
from coleta.estaduais.go import comum
from coleta.estaduais.go.comum import UF
from nucleo import normalizar
from nucleo.esquemas import Proposicao

# ---------------------------------------------------------------- deputados


def sigla_partido(texto: str) -> str | None:
    t = comum.texto_html(texto)
    m = re.search(r"\(([^()]+)\)\s*$", t)
    return comum.sigla_partido(m.group(1) if m else t)


def parse_lista(html: str) -> list[dict]:
    """Linhas da tabela de deputados em exercício: id, nome parlamentar, partido (sigla) e e-mail."""
    lista = []
    for trecho in html.split('<tr data-target="search.filterable"')[1:]:
        linha = trecho.split("</tr>", 1)[0]
        m = re.search(r'href="?/deputados/perfil/(\d+)"?>(.*?)</a>', linha, re.S)
        if not m:
            continue
        partido = re.search(r'data-title="Partido">(.*?)</td>', linha, re.S)
        email = re.search(r'href="mailto:([^"]+)"', linha)
        lista.append({"id": m.group(1), "nome": comum.texto_html(m.group(2)), "partido": sigla_partido(partido.group(1)) if partido else None,
                      "email": comum.email(email.group(1)) if email else None})
    return lista


def parse_perfil(html: str) -> dict:
    """Nome civil, foto e e-mail da ficha de um deputado."""
    civil = re.search(r"<b>Nome Civil:</b>\s*<span>(.*?)</span>", html, re.S)
    foto = re.search(r'<img class="foto" src="([^"]+)"', html)
    email = re.search(r"<b>E-mail:</b>\s*<span>(.*?)</span>", html, re.S)
    return {"nomeCivil": comum.texto_html(civil.group(1)) if civil else None, "foto": foto.group(1) if foto else None,
            "email": comum.email(comum.texto_html(email.group(1))) if email else None}


def montar_deputados(lista: list[dict], perfis: dict) -> list[dict]:
    deputados = []
    for d in lista:
        p = perfis.get(d["id"], {})
        deputados.append({"id": d["id"], "nome": d["nome"], "nomeCivil": p.get("nomeCivil"), "foto": p.get("foto"),
                          "email": p.get("email") or d.get("email"), "titular": True, "partido": d.get("partido"),
                          "fonte": comum.PERFIL_URL.format(id=d["id"])})
    return sorted(deputados, key=lambda d: normalizar.sem_acento(d["nome"]))


def coletar_deputados(c) -> list[dict]:
    """A ficha (nome civil, foto) só é lida para quem não tem nome civil nos deputados gravados."""
    lista = parse_lista(comum.pegar_html(c, comum.LISTA_URL))
    anteriores = {d["id"]: d for d in comum.deputados(c) if d.get("nomeCivil")}
    perfis = {}
    for d in lista:
        if d["id"] in anteriores:
            perfis[d["id"]] = {k: anteriores[d["id"]].get(k) for k in ("nomeCivil", "foto", "email")}
            continue
        try:
            perfis[d["id"]] = parse_perfil(comum.pegar_html(c, comum.PERFIL_URL.format(id=d["id"])))
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            c.avisar(f"GO: ficha de {d['nome']}: {e}")
    return montar_deputados(lista, perfis)


def deputados(c) -> None:
    lista = coletar_deputados(c)
    if not lista:
        c.avisar("GO: portal.al.go.leg.br sem deputados em exercício")
        return
    c.substituir("parlamentar", None, [comum.parlamentar(d, n) for n, d in enumerate(lista)])
    print(f"GO: {len(lista)} deputados")


def com_deputados(c, rotulo: str) -> list[dict] | None:
    lista = comum.deputados(c)
    if not lista:
        c.avisar(f"GO: {rotulo}: sem deputados gravados (etapa deputados)")
        return None
    return lista


# ---------------------------------------------------------------- votações


def montar_votacoes(linhas: list[dict], ligacao: dict, ano: int) -> tuple[dict, dict]:
    """Agrupa os votos nominais por pauta (`pauta_id`); voto secreto fica de fora."""
    votacoes, materias = {}, {}
    for lin in linhas:
        if lin.get("tipo_votacao") != "NOMINAL":
            continue
        pauta = str(lin["pauta_id"])
        mes = int(lin.get("mes") or 0)
        resultado = lin.get("resultado_votacao") or ""
        v = votacoes.setdefault(pauta, {"data": lin.get("data_sessao"), "idMateria": pauta, "aprovada": resultado.strip().upper().startswith("APROVADO"),
                                        "resultado": " ".join(resultado.split()) or None, "sim": 0, "nao": 0, "abstencoes": 0, "votos": [],
                                        "fonte": f"{comum.VOTACOES_PAGINA}?tipo=detalhes&ano={ano}&mes={mes}"})
        materias.setdefault(pauta, {"tipo": None, "tipoDescricao": None, "numero": None, "ano": ano, "ementa": " ".join((lin.get("ementa_projeto") or "").split()) or None})
        voto = comum.VOTOS.get(normalizar.sem_acento(lin.get("tipo_voto")).upper().replace(" ", ""))
        if voto == "Sim":
            v["sim"] += 1
        elif voto == "Não":
            v["nao"] += 1
        elif voto:
            v["abstencoes"] += 1
        dep = ligacao.get(lin.get("parlamentar"))
        if dep and voto:
            v["votos"].append([dep, voto])
    return votacoes, materias


def votacoes(c) -> None:
    """Votações de anos encerrados vêm do armazém; só o ano passado e o corrente são lidos de novo (a primeira vez, desde o início da legislatura)."""
    from nucleo import identidades

    lista = com_deputados(c, "votações")
    if lista is None:
        return
    hoje = c.hoje
    anos_gravados = set(c.armazem.anos(c.CHAVE, "votacao"))
    mantidos = {a for a in anos_gravados if a < hoje.year - 1}
    inicio = hoje.year - 1 if mantidos else comum.PRIMEIRO_ANO
    lidos = list(range(inicio, hoje.year + 1))
    novas, materias, sem_par = {}, {}, set()
    for ano in lidos:
        linhas = comum.pegar_json(c, "votacoes.json", tipo="detalhes", ano=ano)
        ligacao = c.ligar(sorted({lin["parlamentar"] for lin in linhas}), lista, uf=UF, sem_nome=True)
        sem_par |= {lin["parlamentar"] for lin in linhas if ligacao.get(lin["parlamentar"]) == identidades.SEM_NOME}
        v, m = montar_votacoes(linhas, ligacao, ano)
        novas.update(v)
        materias.update(m)
    # grava só depois de ler tudo: erro da fonte não apaga o que já havia
    anos_novos = set(range(inicio, hoje.year + 1)) | (anos_gravados - mantidos) | {None}
    por_ano: dict = {a: ([], []) for a in anos_novos}
    for pauta, v in novas.items():
        ano = comum.ano_da_votacao(v) or None
        por_ano.setdefault(ano, ([], []))
        por_ano[ano][0].append(comum.votacao(pauta, v))
        por_ano[ano][1].extend(comum.votos(pauta, v))
    for ano, (vs, vts) in por_ano.items():
        if ano is not None and ano in mantidos:
            continue
        c.substituir("votacao", ano, vs)
        c.substituir("voto", ano, vts)
    por_ano_materia: dict = {a: [] for a in anos_novos if a is not None}
    for pauta, m in materias.items():
        por_ano_materia.setdefault(m.get("ano"), []).append(comum.materia_votada(pauta, m))
    for ano, novas_m in por_ano_materia.items():
        if ano in mantidos:
            continue
        comum.trocar(c, Proposicao, "proposicao", ano, novas_m, lambda d: not d["id_fonte"].startswith("votada|"))
    print(f"GO: {len(novas)} votações nominais")
    if sem_par:
        c.avisar(f"GO: votos ligados a Sem Nome ({len(sem_par)}): {sorted(sem_par)[:12]}")


# ---------------------------------------------------------------- requerimentos


def itens_requerimentos(registros: list[dict], ligacao: dict, ano: int) -> dict:
    materias = {}
    for r in registros:
        dep = ligacao.get((r.get("deputado") or {}).get("nome"))
        if not dep:
            continue
        tipo = (r.get("tipo_requerimento") or {}).get("descricao")
        materias[str(r["id"])] = {"tipo": "REQ", "tipoDescricao": "Requerimento", "numero": r.get("numero"), "ano": ano,
                                  "dataApresentacao": None, "ementa": f"Requerimento nº {r.get('numero')}: {tipo}" if tipo else None,
                                  "situacao": (r.get("etapa") or {}).get("descricao"), "emTramitacao": None,
                                  "linkTexto": r.get("url_download"), "idsAutores": [], "idsDeputados": [dep],
                                  "fonte": f"{comum.REQUERIMENTOS_PAGINA}?ano={ano}&numero={r.get('numero')}"}
    return materias


def requerimentos(c) -> None:
    lista = com_deputados(c, "requerimentos")
    if lista is None:
        return
    for ano in range(comum.PRIMEIRO_ANO, comum.ANO_REQUERIMENTOS_FINAL + 1):
        if comum.coleta_lida(c, "materias", ano) and (comum.encerrado(c, "materias", ano) or not c.completa):
            continue
        registros = comum.paginar(c, "requerimentos", ano=ano)
        ligacao = c.ligar(sorted({(r.get("deputado") or {}).get("nome") for r in registros if (r.get("deputado") or {}).get("nome")}), lista, uf=UF)
        materias = itens_requerimentos(registros, ligacao, ano)
        comum.trocar(c, Proposicao, "proposicao", ano, [comum.requerimento(i, m) for i, m in materias.items()], lambda d: not d["id_fonte"].startswith("requerimento|"))
        c.gravar([comum.coleta_arquivo("materias", ano, c.hoje)])
        print(f"GO: requerimentos {ano}: {len(materias)} de {len(registros)}")


def etapas(c) -> list:
    return [("deputados", lambda: deputados(c)), ("votações", lambda: votacoes(c)), ("requerimentos", lambda: requerimentos(c))]


# ---------------------------------------------------------------- contratos da API


def _coletor():
    from coleta.estaduais.go import Coletor

    return Coletor()


def _contrato_lista(ctx):
    html = comum.pegar_html(_coletor(), comum.LISTA_URL)
    linhas = html.split('<tr data-target="search.filterable"')[1:3]
    return {"html": '<table><tr data-target="search.filterable"' + '<tr data-target="search.filterable"'.join(linhas)}


def conferir_lista(registro):
    lista = parse_lista(registro["html"])
    if not lista:
        return ["lista de deputados sem linhas com /deputados/perfil/<id>"], []
    return comum.campos_vazios(lista[0], ("id", "nome", "partido"), "linha da lista"), []


def _contrato_perfil(ctx):
    html = comum.pegar_html(_coletor(), comum.PERFIL_URL.format(id=117))
    i = html.find('<section class="perfil">')
    return {"html": html[i:i + 1800]}


def conferir_perfil(registro):
    p = parse_perfil(registro["html"])
    return [f"ficha sem {k}" for k in ("nomeCivil", "foto", "email") if not p[k]], []


def conferir_campos(*campos):
    def conferir(registro):
        if not registro:
            return ["resposta sem itens"], []
        return [f"item sem {c}" for c in campos if c not in registro[0]], []
    return conferir


def _contrato_votacoes(ctx):
    c = _coletor()
    dados = comum.pegar_json(c, "votacoes.json", tipo="detalhes", ano=c.hoje.year - 1)
    return [lin for lin in dados if lin.get("tipo_votacao") == "NOMINAL"][:3]


def _contrato_requerimentos(ctx):
    return comum.pegar_json(_coletor(), "requerimentos", ano=comum.ANO_REQUERIMENTOS_FINAL)[:2]


CONTRATOS_LEGISLATIVO = [
    {"nome": "estadual_go_lista", "fonte": comum.LISTA_URL, "buscar": _contrato_lista, "html": conferir_lista},
    {"nome": "estadual_go_perfil", "fonte": comum.PERFIL_URL.format(id=117), "buscar": _contrato_perfil, "html": conferir_perfil},
    {"nome": "estadual_go_requerimentos", "fonte": f"{comum.API}/requerimentos",
     "html": conferir_campos("id", "numero", "deputado", "tipo_requerimento", "etapa", "url_download"), "buscar": _contrato_requerimentos},
    {"nome": "estadual_go_votacoes", "fonte": f"{comum.API}/votacoes.json",
     "html": conferir_campos("data_sessao", "pauta_id", "parlamentar", "tipo_voto", "resultado_votacao", "tipo_votacao", "ementa_projeto"), "buscar": _contrato_votacoes},
]
