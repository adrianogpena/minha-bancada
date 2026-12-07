"""Leitura das respostas do Senado: cada função recebe o JSON da API e devolve o formato que o coletor grava (sem rede, sem disco)."""

import re
from collections import Counter

from coleta.senado.registros import ANO_MAIS_ANTIGO_AUTORIA, INICIO_LEGISLATURA, email
from nucleo.normalizar import data_iso

# siglas de voto do Senado (campo siglaVotoParlamentar) -> chaves que o site usa
VOTOS_SENADO = {"sim": "sim", "não": "nao", "abstenção": "abstencao", "obstrução": "obstrucao",
                "presidente (art. 51 risf)": "art17",
                "votou": "secreto"}  # votação secreta: o Senado informa que votou, mas não como
# quem não registrou voto (licenças, missão, atividade parlamentar, presença sem voto, dispositivo não citado)
SEM_VOTO_SENADO = {"ncom", "ls", "lp", "lap", "mis", "ap", "p-nrv", "na"}

IDENTIFICACAO_SENADO = re.compile(r"^(?P<tipo>\S+)\s+(?P<numero>[\d.]+)/(?P<ano>\d{4})$")
AUTOR_SENADO = re.compile(r"(?:Senador(?:a)?|Deputad[oa](?: Federal)?)\s+([^()]+?)\s*\(([^/()]*)/([A-Z]{2})?\)")
MAX_COAUTORES = 10  # nomes guardados por projeto; o total fica em totalAutores
TAMANHO_INFORME = 400
DOCS_FORA = {"Emenda", "Avulso de emendas"}   # as emendas vêm de /processo/emenda, uma a uma
DOC_SENADO = re.compile(r"^https?://legis\.senado\.(?:leg|gov)\.br/sdleg-getter/dadosabertos/documento/([0-9a-f-]{36})$")

# termos de indexação que só descrevem o tipo de ato e não dizem do que o pronunciamento trata
ASSUNTOS_GENERICOS = {"alteração", "criação", "lei federal", "projeto de lei", "congresso nacional", "apreciação", "criterios", "critérios", "definição",
                      "competencia", "competência", "fixação", "regulamentação", "instituição", "constituição federal", "veto", "veto (vet)", "veto parcial",
                      "registro", "apresentação", "requerimento", "senado federal", "medida provisória (mpv)", "projeto de lei complementar (plp)"}


def lista(x) -> list:
    """A API do Senado devolve objeto no lugar de lista quando há um item só."""
    return [x] if isinstance(x, dict) else (x or [])


def itens(resposta: dict, *caminho: str) -> list:
    for k in caminho[:-1]:
        resposta = (resposta or {}).get(k) or {}
    return lista((resposta or {}).get(caminho[-1]))


# ---------------------------------------------------------------- senadores

def senadores(resposta: dict) -> list[dict]:
    """/senador/lista/atual.json -> um dicionário por senador em exercício (as chaves de senado.json)."""
    saida = []
    for s in lista(resposta["ListaParlamentarEmExercicio"]["Parlamentares"]["Parlamentar"]):
        ident = s.get("IdentificacaoParlamentar", {})
        mandato = s.get("Mandato", {}) or {}
        fim = max((mandato.get(k, {}) or {}).get("DataFim") or "" for k in
                  ("PrimeiraLegislaturaDoMandato", "SegundaLegislaturaDoMandato")) or None
        abertos = [x.get("DataInicio") for x in lista((mandato.get("Exercicios", {}) or {}).get("Exercicio")) if not x.get("DataFim") and x.get("DataInicio")]
        saida.append({
            "titular": (mandato.get("Titular", {}) or {}).get("NomeParlamentar"),
            "exercicioDesde": max(abertos) if abertos else None,
            "id": ident.get("CodigoParlamentar"),
            "nome": ident.get("NomeParlamentar"),
            "nomeCivil": ident.get("NomeCompletoParlamentar"),
            "partido": ident.get("SiglaPartidoParlamentar"),
            "uf": ident.get("UfParlamentar") or mandato.get("UfParlamentar"),
            "foto": ident.get("UrlFotoParlamentar"),
            "pagina": ident.get("UrlPaginaParlamentar"),
            "email": email(ident.get("EmailParlamentar")),
            "genero": ident.get("SexoParlamentar"),
            "participacao": mandato.get("DescricaoParticipacao"),
            "fimMandato": fim,
        })
    return saida


def ficha_senador(comissoes: dict, mandatos: dict) -> dict:
    """Comissões (as atuais e as encerradas no mandato corrente) e mandatos do senador, com as filiações de cada um."""
    membro = ((comissoes.get("MembroComissaoParlamentar") or {}).get("Parlamentar") or {}).get("MembroComissoes") or {}
    comis = []
    for c in lista(membro.get("Comissao")):
        ident, fim = c.get("IdentificacaoComissao") or {}, c.get("DataFim")
        if fim and fim < INICIO_LEGISLATURA:
            continue
        comis.append({"codigo": ident.get("CodigoComissao"), "sigla": ident.get("SiglaComissao"), "nome": ident.get("NomeComissao"),
                      "casa": ident.get("SiglaCasaComissao"), "cargo": c.get("DescricaoParticipacao"),
                      "inicio": data_iso(c.get("DataInicio")), "fim": data_iso(fim)})
    comis.sort(key=lambda c: (c["fim"] is not None, c["fim"] or "", c["sigla"] or ""))
    mand = []
    for m in lista(((mandatos.get("MandatoParlamentar") or {}).get("Parlamentar") or {}).get("Mandatos", {}).get("Mandato")):
        legs = [m.get(k) or {} for k in ("PrimeiraLegislaturaDoMandato", "SegundaLegislaturaDoMandato")]
        partidos = [{"sigla": x.get("Sigla"), "filiacao": data_iso(x.get("DataFiliacao")), "desfiliacao": data_iso(x.get("DataDesfiliacao"))}
                    for x in lista((m.get("Partidos") or {}).get("Partido"))]
        mand.append({"codigo": m.get("CodigoMandato"), "uf": m.get("UfParlamentar"), "cargo": m.get("DescricaoParticipacao"),
                     "inicio": data_iso(legs[0].get("DataInicio")), "fim": data_iso(legs[1].get("DataFim") or legs[0].get("DataFim")),
                     "partidos": sorted(partidos, key=lambda x: x["filiacao"] or "", reverse=True)})
    mand.sort(key=lambda m: m["inicio"] or "", reverse=True)
    return {"comissoes": comis, "mandatos": mand}


# ---------------------------------------------------------------- votações

def tipo_voto_senado(sigla: str | None, descricao: str | None) -> str:
    """Normaliza o voto para as chaves que o site usa. Quem não votou fica como 'ausente'."""
    s = (sigla or "").strip().lower()
    if s in SEM_VOTO_SENADO:
        return "ausente"
    if s in VOTOS_SENADO:
        return VOTOS_SENADO[s]
    # sigla nova: tenta pela descrição. "Não compareceu" e "Presente – Não registrou voto" não são voto contra
    t = f"{sigla or ''} {descricao or ''}".lower()
    if any(k in t for k in ("compareceu", "licen", "ausente", "missão", "missao", "representa", "presente", "atividade", "não citado", "nao citado")):
        return "ausente"
    if re.search(r"\bsim\b|favor", t):
        return "sim"
    if re.search(r"\bn[aã]o\b|contr", t):
        return "nao"
    if "absten" in t:
        return "abstencao"
    if "obstru" in t:
        return "obstrucao"
    if "presidente" in t or "art. 51" in t:
        return "art17"
    return "outro"


def resultado_senado(texto: str | None) -> int | None:
    t = (texto or "").strip().lower()
    if t in ("a", "aprovado", "aprovada", "aprovado(a)") or "aprovad" in t:
        return 1
    if t in ("r", "rejeitado", "rejeitada", "p", "prejudicado", "prejudicada") or "rejeitad" in t or "prejudicad" in t:
        return 0
    return None


def normalizar_votacao_senado(v: dict) -> dict | None:
    """Votação do endpoint /votacao. Votações simbólicas ou sem voto individual não entram."""
    votos = []
    for x in v.get("votos") or []:
        cod = x.get("codigoParlamentar")
        if cod is None:
            continue
        sigla, desc = x.get("siglaVotoParlamentar"), x.get("descricaoVotoParlamentar")
        # 3º item: rótulo como o Senado publicou, para poder reclassificar sem consultar de novo
        votos.append([str(cod), tipo_voto_senado(sigla, desc), f"{sigla or ''}|{desc or ''}"])
    data = data_iso(v.get("dataSessao"))
    if not votos or not data:
        return None
    resultado = v.get("resultadoVotacao")
    # placar oficial do Senado; nulo em parte das votações (aí o site conta os votos individuais)
    totais = {k: v[campo] for k, campo in (("sim", "totalVotosSim"), ("nao", "totalVotosNao"), ("abstencao", "totalVotosAbstencao"))
              if v.get(campo) is not None}
    sessao = {k: v[campo] for k, campo in (("numero", "numeroSessao"), ("tipo", "siglaTipoSessao"), ("sequencial", "sequencialSessao"),
                                           ("votacao", "sequencialVotacao")) if v.get(campo) is not None}
    return {
        "id": str(v["codigoSessaoVotacao"]), "data": data, "hora": None,
        "descricao": (v.get("descricaoVotacao") or "").strip(),
        "proposicao": v.get("identificacao") or None, "propId": v.get("codigoMateria"),
        "ementa": (v.get("ementa") or "").strip() or None,
        "aprovada": resultado_senado(resultado), "resultadoTexto": resultado,
        "secreta": str(v.get("votacaoSecreta") or "").upper() == "S",
        "totais": totais or None, "sessao": sessao or None, "processo": v.get("idProcesso"),
        "votos": votos,
    }


def orientacoes_senado(resposta: dict) -> dict[int, dict]:
    """/plenario/votacao/orientacaoBancada/{AAAAMMDD} -> {sequencial da votação: {partido ou bloco: orientação}}; vale a última orientação dada."""
    saida = {}
    for v in (resposta or {}).get("votacoes") or []:
        if v.get("sequencialVotacao") is None:
            continue
        o = {}
        for x in sorted(v.get("orientacoesLideranca") or [], key=lambda x: x.get("dataHora") or ""):
            if (x.get("partido") or "").strip() and (x.get("voto") or "").strip():
                o[x["partido"].strip()] = x["voto"].strip().capitalize()
        saida[int(v["sequencialVotacao"])] = o
    return saida


# ---------------------------------------------------------------- autorias

def primeiro_autor_senado(autoria: str | None, nome: str | None) -> bool:
    """True se o senador é o primeiro autor listado (ordem 1), o 'autor principal' do site."""
    m = re.match(r"\s*Senador(?:a)?\s+(.+?)\s*\(", (autoria or "").split(", Senador")[0])
    return bool(m and nome and m.group(1).strip().lower() == nome.strip().lower())


def autores_senado(autoria: str | None) -> list:
    """Parlamentares do campo `autoria` ("Senador A (PT/SP), Senadora B (PL/RJ)") como [nome, partido, uf], na ordem de assinatura."""
    return [[n.strip(), (pt or "").strip() or None, uf or None] for n, pt, uf in AUTOR_SENADO.findall(autoria or "")]


def autoria_senado(p: dict, nome: str | None) -> dict | None:
    """Processo do endpoint /processo -> item de autoria. None para o que o site não mostra (antes de 2019 ou sem número)."""
    m = IDENTIFICACAO_SENADO.match(p.get("identificacao") or "")
    if not m or not p.get("codigoMateria") or int(m["ano"]) < ANO_MAIS_ANTIGO_AUTORIA:
        return None
    autores = autores_senado(p.get("autoria"))
    outros = [a for a in autores if not (nome and a[0].lower() == nome.strip().lower())]
    return {"id": str(p["codigoMateria"]), "processo": p["id"], "tipo": m["tipo"], "numero": m["numero"].replace(".", ""), "ano": int(m["ano"]),
            "ementa": (p.get("ementa") or "").strip(), "principal": primeiro_autor_senado(p.get("autoria"), nome),
            **({"totalAutores": len(autores), "coautores": [a[0] for a in outros[:MAX_COAUTORES]],
                "partidosDistintos": len({a[1] for a in autores if a[1]})} if len(autores) > 1 else {}),
            **({"parceiros": outros} if 1 < len(autores) <= 30 else {}),
            "dataApresentacao": data_iso(p.get("dataApresentacao")),
            "situacao": p.get("situacaoAtual"), "dataSituacao": data_iso(p.get("dataSituacaoAtual")),
            # marca de alteração da matéria: o detalhe só é relido quando ela muda
            **({"atualizadoEm": p["dataUltimaAtualizacao"]} if p.get("dataUltimaAtualizacao") else {})}


# ---------------------------------------------------------------- detalhe da matéria

def doc_senado(url: str | None) -> str | None:
    """Link de documento do Senado -> só o código (uuid), que o site completa com SENADO_DOC; outro link fica inteiro."""
    m = DOC_SENADO.match(url or "")
    return m.group(1) if m else (url or None)


def _sim(x) -> bool:
    return str(x or "").strip().lower() in ("sim", "s")


def indexacao_senado(texto: str | None) -> list[str]:
    """Termos de indexação do Senado (" ALTERAÇÃO ,  LEI KANDIR ,  ... . ") -> lista na ordem, sem repetição nem os termos genéricos."""
    vistos, saida = set(), []
    for t in re.split(r"\s+[,.](?=\s|$)", texto or ""):
        t = " ".join(t.split()).strip(" ,.")
        if t and t.lower() not in vistos and t.lower() not in ASSUNTOS_GENERICOS:
            vistos.add(t.lower())
            saida.append(t)
    return saida


def _decisao_emenda(decisoes) -> str | None:
    if not decisoes:
        return None
    itens_ = decisoes if isinstance(decisoes, list) else [decisoes]
    textos = [str(x.get("descricao") or x.get("tipoDecisao") or x.get("decisao") or "").strip() if isinstance(x, dict) else str(x).strip() for x in itens_]
    return "; ".join(t for t in textos if t) or None


def processo_senado(d: dict, relatorias: list, emendas: list) -> dict:
    """Detalhe da matéria (/processo/{id}), relatorias (/processo/relatoria) e emendas (/processo/emenda) -> registro compacto.
    Listas como tuplas na ordem do comentário de cada campo, para o arquivo ficar pequeno."""
    doc = d.get("documento") or {}
    autoria = sorted(doc.get("autoria") or d.get("autoriaIniciativa") or [], key=lambda a: a.get("ordem") or 0)
    situacoes, informes, documentos, vistos = [], [], [], set()
    for au in d.get("autuacoes") or []:
        for s in au.get("situacoes") or []:
            situacoes.append([s.get("inicio"), s.get("fim"), s.get("sigla"), s.get("descricao"), (s.get("colegiado") or {}).get("sigla")])
        for i in au.get("informesLegislativos") or []:
            informes.append([(i.get("data") or "")[:16] or None, (i.get("colegiado") or {}).get("sigla"),
                             " ".join((i.get("descricao") or "").split())[:TAMANHO_INFORME] or None])
            for x in i.get("documentosAssociados") or []:
                if x.get("tipo") in DOCS_FORA or not x.get("url") or x["url"] in vistos:
                    continue
                vistos.add(x["url"])
                documentos.append([data_iso(x.get("data")), x.get("tipo"), (x.get("identificacao") or "").strip() or None,
                                   (x.get("autoria") or "").strip() or None, doc_senado(x["url"])])
    despachos = []
    for x in d.get("despachos") or []:
        if _sim(x.get("cancelado")):
            continue
        for p in x.get("providencias") or []:
            destinos = [(u.get("colegiado") or {}).get("sigla") for u in p.get("unidadesDestinatarias") or [] if (u.get("colegiado") or {}).get("sigla")]
            terminativa = any(u.get("tipoAnaliseDeliberacao") == "TERMINATIVA" for u in p.get("unidadesDestinatarias") or [])
            despachos.append([x.get("data"), p.get("descricao"), destinos, terminativa])
    delib = d.get("deliberacao") or {}
    norma = d.get("normaGerada") or {}
    return {k: v for k, v in {
        "apelido": (d.get("apelido") or "").strip() or None,
        "texto": doc_senado(doc.get("url")),
        "tramitando": _sim(d.get("tramitando")),
        "classificacoes": [c["descricaoHierarquia"] for c in d.get("classificacoes") or [] if c.get("descricaoHierarquia")],
        "indexacao": indexacao_senado(doc.get("indexacao")),
        # [código no Senado, nome, tipo (SENADOR, DEPUTADO, COMISSAO...), partido, UF]
        "autores": [[str(a["codigoParlamentar"]) if a.get("codigoParlamentar") else None, a["autor"].strip(), a.get("siglaTipo"), a.get("siglaPartido"), a.get("uf")]
                    for a in autoria if (a.get("autor") or "").strip()],
        "situacoes": situacoes,          # [início, fim, sigla, descrição, colegiado]
        "informes": informes,            # [data e hora, colegiado, descrição]
        "documentos": documentos,        # [data, tipo, identificação, autoria, documento (uuid ou link)]
        "despachos": despachos,          # [data, providência, colegiados de destino, terminativa]
        "deliberacao": {"data": delib.get("data"), "tipo": delib.get("tipoDeliberacao"), "destino": delib.get("destino")} if delib.get("data") else None,
        # [Casa, sigla, número, ano, tramitando]: o mesmo projeto com número de outra Casa
        "outrasCasas": [[o.get("casaIdentificadora"), o.get("sigla"), int(o["numero"]), o.get("ano"), _sim(o.get("tramitando"))]
                        for o in d.get("outrosNumeros") or [] if not _sim(o.get("externaAoCongresso")) and str(o.get("numero") or "").isdigit()],
        "relacionados": [[r.get("tipoRelacao"), r.get("sigla"), r.get("numero"), r.get("ano")] for r in d.get("processosRelacionados") or []],
        "norma": {"codigo": norma.get("codigo"), "descricao": norma.get("descricao"), "data": norma.get("dataAssinatura"),
                  "publicacao": norma.get("veiculoPublicacao")} if norma.get("codigo") else None,
        # [código do senador, nome, partido, UF, colegiado, nome do colegiado, tipo de relator, desde, até, encerramento]
        "relatorias": [[str(r["codigoParlamentar"]) if r.get("codigoParlamentar") else None, r.get("nomeParlamentar"), r.get("siglaPartidoParlamentar"),
                        r.get("ufParlamentar"), r.get("siglaColegiado"), r.get("nomeColegiado"), r.get("descricaoTipoRelator"),
                        data_iso(r.get("dataDesignacao")), data_iso(r.get("dataDestituicao")), r.get("descricaoTipoEncerramento")]
                       for r in sorted(relatorias, key=lambda r: r.get("dataDesignacao") or "")],
        # [número, autoria, data, tipo, descrição, turno, documento (uuid ou link), decisão]
        "emendas": [[e.get("numero"), (e.get("autoria") or "").strip() or None, data_iso(e.get("dataApresentacao")), e.get("tipo"),
                     " ".join((e.get("descricaoDocumentoEmenda") or "").split()) or None, e.get("turnoApresentacao"), doc_senado(e.get("urlDocumentoEmenda")),
                     _decisao_emenda(e.get("decisoes"))]
                    for e in sorted(emendas, key=lambda e: int(e["numero"]) if str(e.get("numero") or "").isdigit() else 10**6)],
    }.items() if v not in (None, [], "")}


# ---------------------------------------------------------------- atividade

def _ano(d: str | None) -> int | None:
    return int(d[:4]) if d and d[:4].isdigit() else None


def relatorias_senador(itens_: list) -> dict | None:
    """Relatorias do senador na legislatura (endpoint /processo/relatoria): totais por ano e por colegiado e as mais recentes."""
    itens_ = [i for i in itens_ if (data_iso(i.get("dataDesignacao")) or "") >= INICIO_LEGISLATURA and i.get("codigoMateria")]
    if not itens_:
        return None
    itens_.sort(key=lambda i: i.get("dataDesignacao") or "", reverse=True)
    return {
        "total": len(itens_), "tramitando": sum(1 for i in itens_ if i.get("tramitando") == "S"),
        "porAno": sorted(Counter(_ano(i["dataDesignacao"]) for i in itens_).items()),
        "porColegiado": Counter(i.get("siglaColegiado") or "?" for i in itens_).most_common(8),
        "recentes": [{"id": str(i["codigoMateria"]), "materia": i.get("identificacaoProcesso"), "ementa": (i.get("ementaProcesso") or "").strip()[:300],
                      "colegiado": i.get("siglaColegiado"), "tipo": i.get("descricaoTipoRelator"), "desde": data_iso(i.get("dataDesignacao")),
                      "ate": data_iso(i.get("dataDestituicao")), "tramitando": i.get("tramitando") == "S"} for i in itens_[:20]],
    }


def discursos_senador(pronunciamentos: list, apartes: list) -> dict | None:
    """Pronunciamentos do senador (um ano por consulta, juntos aqui) e apartes na legislatura: total, por ano, assuntos mais indexados e os mais recentes."""
    pronunciamentos = sorted({p["CodigoPronunciamento"]: p for p in pronunciamentos}.values(), key=lambda p: p.get("DataPronunciamento") or "", reverse=True)
    apartes = [a for a in apartes if (a.get("DataPronunciamento") or "") >= INICIO_LEGISLATURA]
    if not pronunciamentos and not apartes:
        return None
    assuntos = Counter(t.strip().lower() for p in pronunciamentos for t in (p.get("Indexacao") or "").split(",") if t.strip() and t.strip().lower() not in ASSUNTOS_GENERICOS)
    return {
        "total": len(pronunciamentos), "apartes": len(apartes),
        "porAno": sorted(Counter(_ano(p["DataPronunciamento"]) for p in pronunciamentos).items()),
        "assuntos": assuntos.most_common(12),
        "recentes": [{"id": str(p["CodigoPronunciamento"]), "data": p.get("DataPronunciamento"), "tipo": (p.get("TipoUsoPalavra") or {}).get("Descricao"),
                      "resumo": (p.get("TextoResumo") or "").strip()[:300], "url": p.get("UrlTexto")} for p in pronunciamentos[:5]],
    }


def cargos_senador(cargos: list) -> list:
    """Cargos em comissões (presidente, vice, relator) desde o início da legislatura. Sem data de fim, só vale o que começou nela."""
    saida = []
    for c in cargos:
        inicio, fim = data_iso(c.get("DataInicio")), data_iso(c.get("DataFim"))
        if (fim and fim < INICIO_LEGISLATURA) or (not fim and (inicio or "") < INICIO_LEGISLATURA):
            continue
        ident = c.get("IdentificacaoComissao") or {}
        saida.append({"sigla": ident.get("SiglaComissao"), "nome": ident.get("NomeComissao"), "cargo": c.get("DescricaoCargo"), "inicio": inicio, "fim": fim})
    return sorted(saida, key=lambda c: (c["fim"] is None, c["fim"] or "", c["inicio"] or ""), reverse=True)


def licencas_senador(licencas: list) -> list:
    """Licenças e afastamentos desde o início da legislatura, da mais recente para a mais antiga."""
    saida = [{"inicio": data_iso(x.get("DataInicio")), "fim": data_iso(x.get("DataFim")), "tipo": x.get("DescricaoTipoAfastamento")}
             for x in licencas if (data_iso(x.get("DataFim") or x.get("DataInicio")) or "") >= INICIO_LEGISLATURA]
    return sorted(saida, key=lambda x: x["inicio"] or "", reverse=True)


def liderancas_senado(lista_: list) -> dict:
    """{código do senador: [lideranças atuais]} a partir de /composicao/lideranca (Senado e Congresso; a Câmara fica de fora)."""
    por: dict[str, list] = {}
    for x in lista_:
        if x.get("casa") not in ("SF", "CN") or not x.get("codigoParlamentar"):
            continue
        por.setdefault(str(x["codigoParlamentar"]), []).append({
            "unidade": x.get("descricaoTipoUnidadeLideranca"), "cargo": x.get("descricaoTipoLideranca"), "casa": x["casa"],
            "partido": x.get("siglaPartidoFiliacao"), "desde": data_iso(x.get("dataDesignacao"))})
    return por
