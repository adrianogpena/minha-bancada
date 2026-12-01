"""
Coleta dados públicos da API de Dados Abertos da Câmara dos Deputados
e guarda um cache bruto em dados/ (essa pasta é salva no repositório,
assim o histórico de votações vai crescendo a cada execução).

Uso:
    python scripts/coletar_congresso.py                 # coleta completa
    python scripts/coletar_congresso.py --limite 10     # só 10 deputados (teste rápido)
    python scripts/coletar_congresso.py --dias 60       # janela inicial de votações

Documentação da API: https://dadosabertos.camara.leg.br/swagger/api.html
"""

import argparse
import datetime as dt
import time
import csv
import html
import io
import json
import os
import re
import sys
import unicodedata
import zipfile
from collections import Counter
from concurrent.futures import CancelledError, ThreadPoolExecutor, as_completed
from pathlib import Path

import cadastro_proposicoes
import coleta_comum as comum
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

API = os.environ.get("CAMARA_API", "https://dadosabertos.camara.leg.br/api/v2")
RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "dados"
INICIO_LEGISLATURA = "2023-02-01"  # 57ª legislatura
LEGISLATURA = 57
ARQUIVOS_CAMARA = "https://dadosabertos.camara.leg.br/arquivos"
BLOCOS_COMPLEMENTO = ("profissoes", "ocupacoes", "mandatosExternos", "historico", "discursos", "discursosResumo", "eventos")
DISCURSOS_RECENTES = 5  # os discursos mais recentes do mandato atual que a ficha mostra
EVENTOS_RECENTES = 5  # os eventos (audiências e reuniões) mais recentes que a ficha lista
TEMAS_DISCURSO = 8  # palavras mais frequentes nos sumários dos discursos
JANELA_INCREMENTAL = 7  # discursos e eventos dos últimos N dias são relidos a cada coleta; o que é mais antigo vira contagem guardada
RENOVAR_COMPLETA_DIAS = 14  # releitura completa de segurança dos discursos e eventos (pega correção em data antiga)
PALAVRAS_VAZIAS = frozenset(
    "sobre entre contra ainda assim porque quando durante também mesmo todos todas sendo outros outras ações ação "
    "pelo pela pelos pelas deste desta desse dessa nesta neste essa esse esta este seus suas cujo cuja como mais "
    "menos tendo havia foram será serão deputado deputada deputados deputadas orador oradora discurso discursos "
    "registro comentário comentários defesa críticas crítica apoio homenagem congratulações votação projeto "
    "projetos plenário câmara brasil nacional federal país".split())
TRABALHADORES_SENADO = 2  # o Senado responde 503 quando apertado
PRAZO_DEPUTADOS_MIN = int(os.environ.get("CAMARA_PRAZO_DEPUTADOS_MIN", "45"))  # passado o prazo, a coleta de deputados guarda o que leu e segue
TRABALHADORES = int(os.environ.get("CAMARA_TRABALHADORES", "10"))  # requisições em paralelo; seja gentil com a API pública (429 e 5xx são repetidos com espera)


def sessao() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "Accept": "application/json",
        "User-Agent": "minha-bancada (projeto de transparencia; github.com)",
    })
    retry = Retry(total=5, backoff_factor=1.5,
                  status_forcelist=(429, 500, 502, 503, 504),
                  allowed_methods=("GET",))
    s.mount("https://", HTTPAdapter(max_retries=retry, pool_maxsize=TRABALHADORES * 2))
    s.mount("http://", HTTPAdapter(max_retries=retry, pool_maxsize=TRABALHADORES * 2))
    return s


S = sessao()


def get(caminho: str, **params) -> dict:
    url = caminho if caminho.startswith("http") else f"{API}{caminho}"
    r = S.get(url, params=params or None, timeout=60)
    if not r.ok:
        corpo = r.text[:200].replace("\n", " ")
        raise RuntimeError(f"HTTP {r.status_code} em {r.url}: {corpo}")
    return r.json()


AVISOS: list[str] = []


def avisar(msg: str) -> None:
    """Mostra o problema no log; no GitHub Actions os primeiros viram anotações
    visíveis no resumo da execução."""
    print(f"  ! {msg}", file=sys.stderr)
    AVISOS.append(msg)
    if os.environ.get("GITHUB_ACTIONS") and len(AVISOS) <= 8:
        print(f"::warning::{msg[:900]}")


def get_todos(caminho: str, **params) -> list:
    """Segue a paginação (links rel=next) e junta todos os itens."""
    params.setdefault("itens", 100)
    resp = get(caminho, **params)
    itens = list(resp.get("dados", []))
    while True:
        prox = next((lin["href"] for lin in resp.get("links", []) if lin.get("rel") == "next"), None)
        if not prox:
            break
        resp = get(prox)
        itens.extend(resp.get("dados", []))
    return itens


def salvar(caminho: Path, obj) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(caminho)


def ler(caminho: Path, padrao):
    if caminho.exists():
        return json.loads(caminho.read_text(encoding="utf-8"))
    return padrao


# ---------------------------------------------------------------- deputados

_CADASTROS: dict = {}


def cadastro() -> cadastro_proposicoes.Cadastro:
    """Cadastro de proposições (dados/proposicoes_cadastro/), carregado uma vez por pasta de dados."""
    pasta = DADOS / "proposicoes_cadastro"
    if pasta not in _CADASTROS:
        _CADASTROS[pasta] = cadastro_proposicoes.Cadastro(pasta)
    return _CADASTROS[pasta]


def ids_de_projetos(tipos) -> set:
    """Ids (texto) das proposições dos deputados cujo tipo está em `tipos`: o cadastro e, até a migração terminar,
    os arquivos de deputado ainda no formato antigo."""
    ids = {str(p["id"]) for p in cadastro().todos() if p["siglaTipo"] in tipos}
    for arq in (DADOS / "proposicoes").glob("*.json"):
        ids |= {str(p["id"]) for p in cadastro_proposicoes.itens_legados(ler(arq, {})) if p.get("siglaTipo") in tipos}
    return ids


def coletar_proposicoes(dep: dict) -> list:
    """A API aceita no máximo 3 meses por consulta. Guardamos o que já foi coletado em dados/proposicoes/ (só os ids
    de cada deputado) e dados/proposicoes_cadastro/ (tipo, número e ementa de cada proposição, uma vez só); ambos
    vão para o git. Nas execuções seguintes, buscamos só o período novo."""
    did = dep["id"]
    arquivo = DADOS / "proposicoes" / f"{did}.json"
    cache = ler(arquivo, {"ate": None, "ids": []})
    cad = cadastro()
    for p in cadastro_proposicoes.itens_legados(cache):     # arquivo no formato antigo: a ementa passa para o cadastro
        cad.registrar(p)
    ids = cadastro_proposicoes.ids_de(cache)
    hoje = dt.date.today()
    # id sem entrada no cadastro (execução interrompida antes de gravá-lo): relê desde o começo da legislatura
    perdido = any(cad.get(i) is None for i in ids)
    inicio = (dt.date.fromisoformat(cache["ate"]) - dt.timedelta(days=10)) if cache["ate"] and not perdido \
        else dt.date.fromisoformat(INICIO_LEGISLATURA)
    por_id = {i: cad.get(i) for i in ids if cad.get(i) is not None}
    completo = True
    atual = inicio
    while atual <= hoje:
        fim = min(atual + dt.timedelta(days=88), hoje)
        try:
            for p in get_todos("/proposicoes", idDeputadoAutor=did,
                               dataApresentacaoInicio=atual.isoformat(),
                               dataApresentacaoFim=fim.isoformat(),
                               ordem="DESC", ordenarPor="id"):
                por_id[p["id"]] = {"id": p["id"], "siglaTipo": p.get("siglaTipo"),
                                   "numero": p.get("numero"), "ano": p.get("ano"),
                                   "ementa": (p.get("ementa") or "").strip()}
        except Exception as e:
            avisar(f"proposições de {dep.get('nome')} de {atual} a {fim}: {e}")
            completo = False
        atual = fim + dt.timedelta(days=1)
    itens = sorted(por_id.values(), key=lambda p: p["id"], reverse=True)
    for p in itens:
        cad.registrar(p)
    cad.gravar()
    # só avança a data se tudo deu certo, para tentar de novo o que falhou
    salvar(arquivo, {"ate": hoje.isoformat() if completo else cache["ate"], "ids": [p["id"] for p in itens]})
    return itens


def coletar_cota_csv(ano: int) -> dict[int, list]:
    """Cota parlamentar do ano de todos os deputados num arquivo só (~4 MB zipado), com o CNPJ/CPF do fornecedor.
    Devolve {id do deputado: despesas, da mais recente para a mais antiga}; vazio se o arquivo não puder ser lido."""
    r = S.get(f"https://www.camara.leg.br/cotas/Ano-{ano}.csv.zip", timeout=180)
    r.raise_for_status()
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    texto = zf.read(zf.namelist()[0]).decode("utf-8-sig")
    por_dep: dict[int, list] = {}
    for lin in csv.DictReader(io.StringIO(texto), delimiter=";"):
        # ideCadastro é o id do deputado na API; nuDeputadoId é outra numeração. Vem vazio nas lideranças.
        if not lin.get("ideCadastro", "").isdigit() or lin.get("numAno") != str(ano):
            continue
        por_dep.setdefault(int(lin["ideCadastro"]), []).append({
            "mes": int(lin["numMes"]) if lin.get("numMes", "").isdigit() else None,
            "tipo": lin.get("txtDescricao"), "valor": float(lin["vlrLiquido"] or 0),
            **comum.fornecedor(lin.get("txtFornecedor"), lin.get("txtCNPJCPF")),
            "data": comum.data_iso(lin.get("datEmissao")), "documento": lin.get("urlDocumento") or None,
        })
    for lista in por_dep.values():
        lista.sort(key=lambda i: i["data"] or "", reverse=True)
    print(f"Cota {ano} (CSV): {sum(len(v) for v in por_dep.values())} despesas de {len(por_dep)} deputados")
    return por_dep


def _dia(texto: str | None) -> str | None:
    return (texto or "")[:10] or None


def _palavras_tema(sumario: str | None) -> list[str]:
    """Palavras com 5+ letras do sumário de um discurso, em minúsculas e sem as vazias."""
    texto = html.unescape(sumario or "").lower()
    return [p for p in re.findall(r"[a-zà-ú]{5,}", texto) if p not in PALAVRAS_VAZIAS]


def coletar_complementos(dep: dict, anterior: dict, hoje: dt.date) -> dict:
    """Profissões, ocupações anteriores, mandatos fora da Câmara, histórico de partido/situação na legislatura e últimos discursos.
    Cada bloco falha sozinho (mantém o que já havia). Só relê quando o anterior tem mais de 1 + id % 7 dias
    (cada deputado em um dia, para espalhar as chamadas); `complementosEm` guarda a data da última leitura."""
    did = dep["id"]
    em = anterior.get("complementosEm")
    if em and (hoje - dt.date.fromisoformat(em)).days < 1 + did % 7:
        return {k: anterior[k] for k in (*BLOCOS_COMPLEMENTO, "leituraIncremental", "complementosEm") if k in anterior}
    inc = dict(anterior.get("leituraIncremental") or {})  # por recurso: corte, completaEm e a contagem do que é mais antigo que o corte

    def _data(x):
        return _dia(x.get("dataHoraInicio")) or ""

    def itens_desde(recurso):
        """Itens de /deputados/{id}/{recurso} desde o corte guardado, ou da legislatura inteira na primeira leitura e na completa de segurança.
        Devolve (itens, estado anterior aproveitável ou {}, corte novo)."""
        est = inc.get(recurso) or {}
        completa_em = est.get("completaEm")
        incremental = bool(est.get("base") is not None and est.get("corte") and completa_em
                           and (hoje - dt.date.fromisoformat(completa_em)).days < RENOVAR_COMPLETA_DIAS)
        desde = est["corte"] if incremental else INICIO_LEGISLATURA
        lista = get_todos(f"/deputados/{did}/{recurso}", ordem="DESC", ordenarPor="dataHoraInicio", dataInicio=desde)
        if incremental:  # não depende de a API tratar dataInicio como inclusivo: o que é anterior ao corte já está na contagem
            lista = [x for x in lista if _data(x) >= desde]
        corte = max((hoje - dt.timedelta(days=JANELA_INCREMENTAL)).isoformat(), desde if incremental else "")
        return lista, (est if incremental else {}), corte

    def guardar(recurso, est, corte, base):
        inc[recurso] = {"corte": corte, "completaEm": est.get("completaEm") or hoje.isoformat(), "base": base}

    def profissoes():
        return [{"titulo": x["titulo"].strip(), "desde": _dia(x.get("dataHora"))}
                for x in get(f"/deputados/{did}/profissoes").get("dados", []) if (x.get("titulo") or "").strip()]

    def ocupacoes():
        return [{"titulo": x["titulo"].strip(), "entidade": (x.get("entidade") or "").strip() or None,
                 "uf": x.get("entidadeUF") or None, "inicio": x.get("anoInicio"), "fim": x.get("anoFim")}
                for x in get(f"/deputados/{did}/ocupacoes").get("dados", []) if (x.get("titulo") or "").strip()]

    def mandatos_externos():
        return [{"cargo": x.get("cargo"), "uf": x.get("siglaUf"), "municipio": x.get("municipio") or None,
                 "inicio": x.get("anoInicio"), "fim": x.get("anoFim"), "partido": x.get("siglaPartidoEleicao")}
                for x in get(f"/deputados/{did}/mandatosExternos").get("dados", [])]

    def historico():
        return [{"data": _dia(x.get("dataHora")), "partido": (x.get("siglaPartido") or "").strip() or None,
                 "situacao": x.get("situacao"), "condicao": x.get("condicaoEleitoral"),
                 "descricao": (x.get("descricaoStatus") or "").strip() or None}
                for x in get(f"/deputados/{did}/historico").get("dados", []) if x.get("idLegislatura") == LEGISLATURA]

    def discursos():
        r = get(f"/deputados/{did}/discursos", itens=DISCURSOS_RECENTES, ordem="DESC", ordenarPor="dataHoraInicio",
                dataInicio=INICIO_LEGISLATURA)
        return [{"data": _dia(x.get("dataHoraInicio")), "tipo": x.get("tipoDiscurso"),
                 "fase": (x.get("faseEvento") or {}).get("titulo"),
                 "sumario": " ".join(html.unescape(x.get("sumario") or "").split()) or None,
                 "link": x.get("urlTexto") or x.get("urlVideo") or x.get("urlAudio")}
                for x in r.get("dados", [])]

    def discursos_resumo():
        lista, est, corte = itens_desde("discursos")
        base = est.get("base") or {}
        por_ano, por_tipo, palavras = (Counter(base.get(k) or {}) for k in ("porAno", "porTipo", "palavras"))
        novo = [Counter(c) for c in (por_ano, por_tipo, palavras)]  # a contagem que fica guardada: só o que é anterior ao corte
        for x in lista:
            ano = _data(x)[:4] or "?"
            tipo = (x.get("tipoDiscurso") or "").strip().title() or "Outros"
            tema = set(_palavras_tema(x.get("sumario")))
            por_ano[ano] += 1
            por_tipo[tipo] += 1
            palavras.update(tema)
            if _data(x) < corte:
                novo[0][ano] += 1
                novo[1][tipo] += 1
                novo[2].update(tema)
        guardar("discursos", est, corte, {"porAno": dict(novo[0]), "porTipo": dict(novo[1]), "palavras": dict(novo[2])})
        return {"total": sum(por_ano.values()), "porAno": dict(sorted(por_ano.items(), reverse=True)),
                "porTipo": dict(por_tipo.most_common()),
                "temas": [[p, n] for p, n in palavras.most_common(TEMAS_DISCURSO) if n > 1]}

    def eventos():
        lista, est, corte = itens_desde("eventos")
        por_ano = Counter((est.get("base") or {}).get("porAno") or {})
        antigos = Counter(por_ano)
        for x in lista:
            ano = _data(x)[:4] or "?"
            por_ano[ano] += 1
            if _data(x) < corte:
                antigos[ano] += 1
        recentes = [{"id": x.get("id"), "data": _dia(x.get("dataHoraInicio")), "tipo": x.get("descricaoTipo"),
                     "titulo": " ".join(html.unescape(x.get("descricao") or "").split())[:200] or None,
                     "orgao": ", ".join(o["sigla"] for o in x.get("orgaos") or [] if o.get("sigla")) or None}
                    for x in lista[:EVENTOS_RECENTES]]
        if est:  # leitura incremental: completa os mais recentes com os que já estavam guardados
            vistos = {r["id"] for r in recentes}
            recentes += [r for r in (anterior.get("eventos") or {}).get("recentes", []) if r.get("id") not in vistos]
            recentes.sort(key=lambda r: r.get("data") or "", reverse=True)
        guardar("eventos", est, corte, {"porAno": dict(antigos)})
        return {"total": sum(por_ano.values()), "porAno": dict(sorted(por_ano.items(), reverse=True)),
                "recentes": recentes[:EVENTOS_RECENTES]}

    saida, falhou = {}, 0
    for nome, f in zip(BLOCOS_COMPLEMENTO, (profissoes, ocupacoes, mandatos_externos, historico, discursos, discursos_resumo, eventos)):
        try:
            saida[nome] = f()
        except Exception as e:  # complemento da ficha: sem ele o perfil só não mostra o bloco
            avisar(f"{nome} de {dep.get('nome')}: {e}")
            falhou += 1
            if nome in anterior:
                saida[nome] = anterior[nome]
    saida["leituraIncremental"] = inc
    if falhou == 0:
        saida["complementosEm"] = hoje.isoformat()
    elif "complementosEm" in anterior:
        saida["complementosEm"] = anterior["complementosEm"]
    return saida


def coletar_deputado(dep: dict, ano: int, cota: dict[int, list] | None = None, limite_em: float | None = None) -> dict:
    if limite_em is not None and time.monotonic() > limite_em:
        raise CancelledError
    did = dep["id"]
    detalhe = get(f"/deputados/{did}").get("dados", {})

    proposicoes = coletar_proposicoes(dep)

    if cota is not None:
        itens_cota = cota.get(did, [])
    else:
        try:
            despesas = get_todos(f"/deputados/{did}/despesas", ano=ano,
                                 ordem="DESC", ordenarPor="dataDocumento")
        except Exception as e:
            avisar(f"despesas de {dep.get('nome')}: {e}")
            despesas = []
        itens_cota = [{"mes": d.get("mes"), "tipo": d.get("tipoDespesa"), "valor": d.get("valorLiquido") or 0,
                       **comum.fornecedor(d.get("nomeFornecedor"), d.get("cnpjCpfFornecedor")),
                       "data": comum.data_iso(d.get("dataDocumento")), "documento": d.get("urlDocumento")} for d in despesas]

    frentes = None
    try:
        frentes = [{"id": f["id"], "titulo": (f.get("titulo") or "").strip()}
                   for f in get(f"/deputados/{did}/frentes").get("dados", []) if f.get("idLegislatura") == LEGISLATURA]
    except Exception as e:  # a frente é complemento: sem ela o perfil só não mostra o bloco
        avisar(f"frentes de {dep.get('nome')}: {e}")

    complementos = coletar_complementos(dep, ler(DADOS / "deputados" / f"{did}.json", {}), dt.date.today())

    status = detalhe.get("ultimoStatus", {}) or {}
    return {
        "id": did,
        "nome": status.get("nomeEleitoral") or dep.get("nome"),
        "nomeCivil": detalhe.get("nomeCivil"),
        "partido": status.get("siglaPartido") or dep.get("siglaPartido"),
        "uf": status.get("siglaUf") or dep.get("siglaUf"),
        "foto": status.get("urlFoto") or dep.get("urlFoto"),
        "email": comum.email(status.get("email") or dep.get("email")),
        "situacao": status.get("situacao"),
        "condicaoEleitoral": status.get("condicaoEleitoral"),
        "gabinete": {k: v for k, v in (status.get("gabinete") or {}).items()
                     if k in ("predio", "sala", "andar", "telefone", "email") and v},
        "nascimento": detalhe.get("dataNascimento"),
        "municipioNascimento": detalhe.get("municipioNascimento"),
        "ufNascimento": detalhe.get("ufNascimento"),
        "escolaridade": detalhe.get("escolaridade"),
        "redesSociais": detalhe.get("redeSocial") or [],
        "proposicoes": [
            {"id": p["id"], "tipo": p.get("siglaTipo"), "numero": p.get("numero"),
             "ano": p.get("ano"), "ementa": (p.get("ementa") or "").strip()}
            for p in proposicoes
        ],
        "despesas": {"ano": ano, "itens": itens_cota},
        **({"frentes": frentes} if frentes is not None else {}),
        **complementos,
        "coletadoEm": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    }


def coletar_deputados(limite: int | None) -> list:
    lista = get_todos("/deputados", ordem="ASC", ordenarPor="nome")
    if limite:
        lista = lista[:limite]
    print(f"Deputados em exercício: {len(lista)}")
    ano = dt.date.today().year
    try:
        cota = coletar_cota_csv(ano) or None
    except Exception as e:  # sem o CSV, a cota vem da API, deputado a deputado
        avisar(f"cota pelo CSV anual: {e}")
        cota = None
    if cota and not cota.keys() & {d["id"] for d in lista}:  # o arquivo mudou de coluna ou de numeração
        avisar("cota pelo CSV anual: nenhuma despesa ligada a deputado em exercício; usando a API")
        cota = None
    resumo, falhas, adiados = [], 0, 0
    limite_em = time.monotonic() + PRAZO_DEPUTADOS_MIN * 60
    with ThreadPoolExecutor(TRABALHADORES) as ex:
        futuros = {ex.submit(coletar_deputado, d, ano, cota, limite_em): d for d in lista}
        for i, f in enumerate(as_completed(futuros), 1):
            dep = futuros[f]
            try:
                dados = f.result()
                salvar(DADOS / "deputados" / f"{dep['id']}.json", dados)
                resumo.append(dep["id"])
            except CancelledError:  # prazo esgotado: fica a ficha da execução anterior, se houver
                adiados += 1
                if (DADOS / "deputados" / f"{dep['id']}.json").exists():
                    resumo.append(dep["id"])
                else:
                    falhas += 1
            except Exception as e:  # um deputado com erro não derruba a coleta
                falhas += 1
                avisar(f"deputado {dep.get('nome')} ({dep['id']}): {e}")
            if i % 50 == 0:
                print(f"  {i}/{len(lista)}")
    cadastro().gravar(forcar=True)
    salvar(DADOS / "deputados.json", sorted(resumo))
    if adiados:
        avisar(f"prazo de {PRAZO_DEPUTADOS_MIN} min esgotado: {adiados} deputados ficam para a próxima execução")
    print(f"Deputados salvos: {len(resumo)}, falhas: {falhas}")
    if lista and falhas > len(lista) * 0.2:
        raise SystemExit("Muitas falhas ao coletar deputados; abortando para não publicar dados incompletos.")
    return resumo

# ---------------------------------------------------------------- detalhes das proposições

# tipos que são projetos de verdade; requerimentos, emendas e pareceres ficam só na lista
TIPOS_PRINCIPAIS = {"PL", "PLP", "PEC", "PDL", "PRC", "PLN", "PFC", "PLV", "MPV", "PLS", "PDC", "PDS"}
ORCAMENTO_DETALHES = int(os.environ.get("DETALHES_POR_EXECUCAO", "4000"))
RENOVAR_APOS_DIAS = 7  # proposição ainda em tramitação é consultada de novo depois disso


def id_da_uri(uri: str | None) -> str | None:
    """Id da proposição no fim de uma URI da API (.../proposicoes/2270800), ou None."""
    m = re.search(r"/proposicoes/(\d+)/?$", uri or "")
    return m.group(1) if m else None


def id_deputado_da_uri(uri: str | None) -> str | None:
    """Id do deputado no fim de uma URI da API (.../deputados/220645), ou None."""
    m = re.search(r"/deputados/(\d+)/?$", uri or "")
    return m.group(1) if m else None


def coletar_detalhes_proposicoes() -> None:
    """Situação atual de cada projeto (aprovado, arquivado, em tramitação...).
    Guardado em dados/proposicoes_detalhe.json (vai para o git). Há muitos
    projetos, então cada execução consulta no máximo ORCAMENTO_DETALHES:
    primeiro os que nunca foram consultados, depois os mais desatualizados
    que ainda tramitam. Com os dias o cache se completa."""
    arquivo = DADOS / "proposicoes_detalhe.json"
    cache = ler(arquivo, {})
    todos = ids_de_projetos(TIPOS_PRINCIPAIS)
    # projeto principal de um apensado pode ser de autor fora da legislatura (e é nele que a Câmara registra o relator): entra na fila
    # e o projeto que veio do Senado (ids_camara_do_senado), para a ficha da matéria do Senado seguir o que acontece na Câmara
    principais = ({c["apensadoA"] for c in cache.values() if c.get("apensadoA")} | ids_camara_do_senado()) - todos
    todos |= principais
    hoje = dt.date.today()
    limite_velho = (hoje - dt.timedelta(days=RENOVAR_APOS_DIAS)).isoformat()
    novos = sorted(todos - cache.keys(), reverse=True)
    velhos = sorted((i for i in todos & cache.keys()
                     if not cache[i].get("finalizada") and cache[i].get("consultadoEm", "") < limite_velho),
                    key=lambda i: cache[i].get("consultadoEm", ""))
    # entradas gravadas antes do código da situação existir: relidas aos poucos, as mais antigas primeiro
    sem_codigo = sorted((i for i in todos & cache.keys() if "codSituacao" not in cache[i] and i not in velhos),
                        key=lambda i: cache[i].get("consultadoEm", ""))
    fila = (novos + velhos + sem_codigo)[:ORCAMENTO_DETALHES]
    print(f"Detalhes de proposições: {len(todos)} projetos, {len(novos)} novos, {len(velhos)} a renovar, {len(sem_codigo)} sem código da situação; consultando {len(fila)}")

    def buscar(pid: str) -> tuple[str, dict]:
        d = get(f"/proposicoes/{pid}").get("dados", {}) or {}
        st = d.get("statusProposicao") or d.get("ultimoStatus") or {}
        situacao = st.get("descricaoSituacao") or ""
        # só para quem não está no cadastro de proposições dos deputados: tipo, número e ementa não existem em outro arquivo
        quem = {"tipo": d.get("siglaTipo"), "numero": d.get("numero"), "ano": d.get("ano"), "ementa": (d.get("ementa") or "").strip() or None} if pid in principais else {}
        return pid, {
            **quem,
            "dataApresentacao": comum.data_iso(d.get("dataApresentacao")),
            "situacao": situacao or None,
            "codSituacao": st.get("codSituacao"),
            "tramitacao": st.get("descricaoTramitacao"),
            "codTipoTramitacao": st.get("codTipoTramitacao"),
            "despacho": (st.get("despacho") or "").strip() or None,
            "orgao": st.get("siglaOrgao"),
            "dataSituacao": comum.data_iso(st.get("dataHora")),
            "regime": st.get("regime"),
            "relator": id_deputado_da_uri(st.get("uriUltimoRelator")),
            "inteiroTeor": d.get("urlInteiroTeor"),
            "ementaDetalhada": (d.get("ementaDetalhada") or "").strip() or None,
            "palavrasChave": (d.get("keywords") or "").strip() or None,
            "apensadoA": id_da_uri(d.get("uriPropPrincipal")),
            "anterior": id_da_uri(d.get("uriPropAnterior")),
            "posterior": id_da_uri(d.get("uriPropPosterior")),
            "consultadoEm": hoje.isoformat(),
            "finalizada": situacao_final(situacao),
        }

    feitos = falhas = 0
    with ThreadPoolExecutor(TRABALHADORES) as ex:
        for f in as_completed([ex.submit(buscar, i) for i in fila]):
            try:
                pid, info = f.result()
                cache[pid] = info
                feitos += 1
            except Exception as e:
                falhas += 1
                if falhas <= 5:
                    avisar(f"detalhe de proposição: {e}")
            if feitos and feitos % 1000 == 0:
                salvar(arquivo, cache)  # não perde o trabalho se a execução for interrompida
    salvar(arquivo, cache)
    print(f"Detalhes salvos: {feitos}, falhas: {falhas}, no cache: {len(cache)}")


# mesmos tipos que o site trata como projeto (TIPOS_PROJETO em site/assets/js)
TIPOS_PROJETO = {"PL", "PLP", "PEC", "PDL", "PRC", "PLC", "PLS", "PRS", "PDS", "PLN", "PFC", "PLV", "MPV"}
ORCAMENTO_AUTORES = int(os.environ.get("AUTORES_POR_EXECUCAO", "6000"))


def autores_da_resposta(autores: list) -> dict:
    """De /proposicoes/{id}/autores para {"idPrincipal": idDeputadoPrincipal, "autores": [[idDeputado, nome, tipo], ...]},
    na ordem de assinatura. Quem não é deputado (Executivo, Senado, comissões) entra com id nulo e o
    `tipo` da Câmara ("Órgão do Poder Executivo"...); para deputados o tipo é omitido.
    O principal é quem assinou primeiro (proponente 1, senão ordemAssinatura 1); se não for deputado, idPrincipal fica nulo."""
    lista = sorted((a for a in autores if a.get("nome")), key=lambda a: a.get("ordemAssinatura") or 10**6)
    saida = []
    for a in lista:
        m = re.search(r"/deputados/(\d+)$", a.get("uri") or "")
        if m:
            saida.append([int(m.group(1)), a["nome"].strip()])
        else:
            saida.append([None, a["nome"].strip(), (a.get("tipo") or "").strip() or None])
    if not lista:
        return {"idPrincipal": None, "autores": []}
    i = next((k for k, a in enumerate(lista) if a.get("proponente") == 1), 0)
    return {"idPrincipal": saida[i][0], "autores": saida}


def coletar_autores_proposicoes() -> None:
    """Quem assinou cada projeto e em que ordem, para o site separar autor principal
    de coautor. Guardado em dados/proposicoes_autores.json (vai para o git). A autoria
    não muda, então cada projeto é consultado uma vez só; cada execução consulta no
    máximo ORCAMENTO_AUTORES (os mais novos primeiro) e com os dias o arquivo se completa."""
    arquivo = DADOS / "proposicoes_autores.json"
    cache = ler(arquivo, {})
    todos = ids_de_projetos(TIPOS_PROJETO) | ids_camara_do_senado()
    faltam = todos - cache.keys()
    fila = sorted(faltam, key=int, reverse=True)[:ORCAMENTO_AUTORES]
    print(f"Autores de proposições: {len(todos)} projetos, {len(faltam)} sem autoria; consultando {len(fila)}")

    def buscar(pid: str) -> tuple[str, dict]:
        return pid, autores_da_resposta(get(f"/proposicoes/{pid}/autores").get("dados", []) or [])

    feitos = falhas = 0
    with ThreadPoolExecutor(TRABALHADORES) as ex:
        for f in as_completed([ex.submit(buscar, i) for i in fila]):
            try:
                pid, info = f.result()
                cache[pid] = info
                feitos += 1
            except Exception as e:
                falhas += 1
                if falhas <= 5:
                    avisar(f"autores de proposição: {e}")
            if feitos and feitos % 1000 == 0:
                salvar(arquivo, cache)  # não perde o trabalho se a execução for interrompida
    if feitos:  # sem nada novo (ou com a API fora do ar) o arquivo anterior fica como está
        salvar(arquivo, cache)
    print(f"Autores salvos: {feitos}, falhas: {falhas}, no arquivo: {len(cache)}")


ORCAMENTO_EX_DEPUTADOS = int(os.environ.get("EX_DEPUTADOS_POR_EXECUCAO", "500"))


def partidos_da_resposta(historico: list, ultimo_status: dict | None) -> dict:
    """De /deputados/{id}/historico (todas as legislaturas) e do `ultimoStatus` para {"partido": sigla final, "historico": [{"data", "partido"}]},
    só com os registros que têm partido e data, em ordem de data."""
    registros = sorted({(_dia(x.get("dataHora")), (x.get("siglaPartido") or "").strip())
                        for x in historico if _dia(x.get("dataHora")) and (x.get("siglaPartido") or "").strip()})
    final = ((ultimo_status or {}).get("siglaPartido") or "").strip() or (registros[-1][1] if registros else None)
    return {"partido": final, "historico": [{"data": d, "partido": p} for d, p in registros]}


def coletar_partidos_ex_deputados() -> None:
    """Partido (e histórico de partido) de quem assina projetos como deputado mas não está em dados/deputados/ (ex-deputados),
    para mostrar a sigla nos coautores. Guardado em dados/partidos_ex_deputados.json; cada pessoa é consultada uma vez só
    (o mandato já acabou), no máximo ORCAMENTO_EX_DEPUTADOS por execução."""
    arquivo = DADOS / "partidos_ex_deputados.json"
    cache = ler(arquivo, {})
    em_exercicio = {p.stem for p in (DADOS / "deputados").glob("*.json")}
    autores = {str(a[0]) for aut in (ler(DADOS / "proposicoes_autores.json", {}) or {}).values() for a in aut.get("autores", []) if a[0]}
    faltam = sorted(autores - em_exercicio - cache.keys(), key=int, reverse=True)
    fila = faltam[:ORCAMENTO_EX_DEPUTADOS]
    print(f"Partido de ex-deputados: {len(faltam)} sem registro; consultando {len(fila)}")

    def buscar(did: str) -> tuple[str, dict]:
        status = get(f"/deputados/{did}").get("dados", {}).get("ultimoStatus")
        return did, partidos_da_resposta(get(f"/deputados/{did}/historico").get("dados", []), status)

    feitos = falhas = 0
    with ThreadPoolExecutor(TRABALHADORES) as ex:
        for f in as_completed([ex.submit(buscar, i) for i in fila]):
            try:
                did, info = f.result()
                cache[did] = info
                feitos += 1
            except Exception as e:
                falhas += 1
                if falhas <= 5:
                    avisar(f"partido de ex-deputado: {e}")
    if feitos:
        salvar(arquivo, cache)
    print(f"Partidos de ex-deputados salvos: {feitos}, falhas: {falhas}, no arquivo: {len(cache)}")


ORCAMENTO_TRAMITACOES = int(os.environ.get("TRAMITACOES_POR_EXECUCAO", "3000"))
RELATOR = re.compile(r"Designad[oa] Relator[a]?,?\s*(?:Dep\.|Sen\.)?\s*([^()]+?)(?:\s*\(([^)]*)\))?(?:\.|$)", re.I)


def tramitacao_da_resposta(tramitacoes: list, relacionadas: list) -> dict:
    """De /proposicoes/{id}/tramitacoes e /relacionadas para {"eventos": [[data, órgão, tramitação, situação, despacho], ...],
    "relator": "Nome (PARTIDO-UF)" | None, "relacionadas": [[id, "TIPO nº/ano"], ...]}. Eventos na ordem da sequência; o relator é o último
    designado no despacho (a API só dá a URI do relator, sem nome)."""
    ordem = sorted(tramitacoes, key=lambda t: (t.get("dataHora") or "", t.get("sequencia") or 0))
    eventos, relator = [], None
    for t in ordem:
        despacho = (t.get("despacho") or "").strip()
        eventos.append([comum.data_iso(t.get("dataHora")), t.get("siglaOrgao"), t.get("descricaoTramitacao"),
                        t.get("descricaoSituacao"), despacho[:250] or None])
        m = RELATOR.search(despacho) if "elator" in (t.get("descricaoTramitacao") or "") else None
        if m:
            relator = (m.group(1).strip() + (f" ({m.group(2).strip()})" if m.group(2) else ""))
    rel = {}
    for r in relacionadas:
        i = id_da_uri(r.get("uri"))
        if i:
            rel[i] = f"{r.get('siglaTipo') or ''} {r.get('numero') or ''}/{r.get('ano') or ''}".strip()
    return {"eventos": eventos, "relator": relator, "relacionadas": [[i, rel[i]] for i in sorted(rel, key=int)]}


def coletar_tramitacoes_proposicoes() -> None:
    """Linha do tempo de cada projeto e os projetos relacionados, em dados/proposicoes_tramitacoes.json (vai para o git).
    Cada execução consulta no máximo ORCAMENTO_TRAMITACOES: primeiro os nunca consultados (mais novos antes), depois os
    que ainda tramitam, relidos depois de RENOVAR_APOS_DIAS. Projeto finalizado (pelo detalhe) não é relido."""
    arquivo = DADOS / "proposicoes_tramitacoes.json"
    cache = ler(arquivo, {})
    detalhes = ler(DADOS / "proposicoes_detalhe.json", {})
    todos = ids_de_projetos(TIPOS_PROJETO) | ids_camara_do_senado()
    hoje = dt.date.today()
    limite_velho = (hoje - dt.timedelta(days=RENOVAR_APOS_DIAS)).isoformat()
    novos = sorted(todos - cache.keys(), key=int, reverse=True)
    velhos = sorted((i for i in todos & cache.keys()
                     if not (detalhes.get(i) or {}).get("finalizada") and cache[i].get("consultadoEm", "") < limite_velho),
                    key=lambda i: cache[i].get("consultadoEm", ""))
    fila = (novos + velhos)[:ORCAMENTO_TRAMITACOES]
    print(f"Tramitações de proposições: {len(todos)} projetos, {len(novos)} novos, {len(velhos)} a renovar; consultando {len(fila)}")

    def buscar(pid: str) -> tuple[str, dict]:
        tram = get(f"/proposicoes/{pid}/tramitacoes").get("dados", []) or []
        rel = get(f"/proposicoes/{pid}/relacionadas").get("dados", []) or []
        return pid, {**tramitacao_da_resposta(tram, rel), "consultadoEm": hoje.isoformat()}

    feitos = falhas = 0
    with ThreadPoolExecutor(TRABALHADORES) as ex:
        for f in as_completed([ex.submit(buscar, i) for i in fila]):
            try:
                pid, info = f.result()
                cache[pid] = info
                feitos += 1
            except Exception as e:
                falhas += 1
                if falhas <= 5:
                    avisar(f"tramitação de proposição: {e}")
            if feitos and feitos % 1000 == 0:
                salvar(arquivo, cache)
    if feitos:
        salvar(arquivo, cache)
    print(f"Tramitações salvas: {feitos}, falhas: {falhas}, no arquivo: {len(cache)}")


def baixar_arquivo_camara(caminho: str) -> list:
    """Arquivo em lote da Câmara (https://dadosabertos.camara.leg.br/arquivos/...): devolve a lista `dados` do JSON."""
    r = S.get(f"{ARQUIVOS_CAMARA}/{caminho}", timeout=300)
    r.raise_for_status()
    return r.json().get("dados", [])


def coletar_temas_proposicoes() -> None:
    """Temas oficiais dos projetos, do arquivo anual proposicoesTemas-{ano}.json (um download por ano da legislatura).
    Guardado em dados/proposicoes_temas.json como {id do projeto: [temas]} (vai para o git). Um ano que falha
    mantém o que já estava guardado."""
    arquivo = DADOS / "proposicoes_temas.json"
    cache = ler(arquivo, {})
    mudou = False
    for ano in range(int(INICIO_LEGISLATURA[:4]), dt.date.today().year + 1):
        try:
            linhas = baixar_arquivo_camara(f"proposicoesTemas/json/proposicoesTemas-{ano}.json")
        except Exception as e:
            avisar(f"temas das proposições de {ano}: {e}")
            continue
        novos: dict[str, list] = {}
        for lin in sorted(linhas, key=lambda x: -(x.get("relevancia") or 0)):
            pid = id_da_uri(lin.get("uriProposicao"))
            if pid and lin.get("siglaTipo") in TIPOS_PROJETO and lin.get("tema") and lin["tema"] not in novos.setdefault(pid, []):
                novos[pid].append(lin["tema"])
        cache.update(novos)
        mudou = True
        print(f"Temas {ano}: {len(novos)} projetos")
    if mudou:
        salvar(arquivo, cache)


def coletar_orgaos_deputados() -> None:
    """Comissões e outros órgãos de cada deputado na legislatura, do arquivo orgaosDeputados-L57.json.
    Guardado em dados/orgaos_deputados.json como {id do deputado: [órgãos]} (vai para o git)."""
    por_dep: dict[str, list] = {}
    for lin in baixar_arquivo_camara(f"orgaosDeputados/json/orgaosDeputados-L{LEGISLATURA}.json"):
        m = re.search(r"/deputados/(\d+)$", lin.get("uriDeputado") or "")
        if not m or not lin.get("siglaOrgao"):
            continue
        por_dep.setdefault(m.group(1), []).append({
            "sigla": lin["siglaOrgao"], "nome": (lin.get("nomePublicacaoOrgao") or lin.get("nomeOrgao") or "").strip(),
            "cargo": lin.get("cargo") or None, "inicio": lin.get("dataInicio") or None, "fim": lin.get("dataFim") or None,
        })
    if por_dep:
        salvar(DADOS / "orgaos_deputados.json", por_dep)
    print(f"Órgãos: {sum(len(v) for v in por_dep.values())} participações de {len(por_dep)} deputados")


def coletar_orientacoes() -> None:
    """Orientação de cada bancada (partido, federação, bloco, Governo...) nas votações nominais já guardadas, do arquivo
    anual votacoesOrientacoes-{ano}.json. Guardado em dados/orientacoes.json como {id da votação: {bancada: orientação}}
    (vai para o git), sem as orientações em branco. Um ano que falha mantém o que já estava guardado."""
    arquivo = DADOS / "orientacoes.json"
    cache = ler(arquivo, {})
    nominais: dict[str, set] = {}
    for arq in (DADOS / "votacoes").glob("*.json"):
        for v in ler(arq, {}).values():
            if v.get("votos"):
                nominais.setdefault(v["data"][:4], set()).add(v["id"])
    mudou = False
    for ano, ids in sorted(nominais.items()):
        try:
            linhas = baixar_arquivo_camara(f"votacoesOrientacoes/json/votacoesOrientacoes-{ano}.json")
        except Exception as e:
            avisar(f"orientações das votações de {ano}: {e}")
            continue
        for lin in linhas:
            if lin.get("idVotacao") in ids and lin.get("siglaBancada") and (lin.get("orientacao") or "").strip():
                cache.setdefault(lin["idVotacao"], {})[lin["siglaBancada"].strip()] = lin["orientacao"].strip()
                mudou = True
    if mudou:
        salvar(arquivo, cache)
    print(f"Orientações: {len(cache)} votações")


def coletar_blocos() -> None:
    """Blocos partidários e federações da legislatura com os partidos de cada um (/blocos e /blocos/{id}/partidos).
    Guardado em dados/blocos.json como [{nome, federacao, partidos}] (vai para o git): serve para ligar o nome truncado
    do bloco em votacoesOrientacoes ("Bl UniPpPsd...") aos partidos. Se a API falhar, o arquivo anterior fica."""
    blocos = []
    for b in get_todos("/blocos", idLegislatura=LEGISLATURA):
        partidos = get(f"/blocos/{b['id']}/partidos").get("dados", [])
        blocos.append({"nome": b["nome"], "federacao": bool(b.get("federacao")), "partidos": [p["sigla"] for p in partidos]})
    if blocos:
        salvar(DADOS / "blocos.json", blocos)
        registrar_historico_blocos(blocos, dt.date.today())
    print(f"Blocos: {len(blocos)}")


def registrar_historico_blocos(blocos: list, hoje: dt.date) -> None:
    """Guarda em dados/blocos_historico.json ([{desde, legislatura, blocos}], do mais antigo ao mais novo) a composição dos blocos
    a cada vez que ela muda: a Câmara só publica a de agora, então o histórico começa no primeiro dia coletado. Sem mudança, nada é gravado."""
    arquivo = DADOS / "blocos_historico.json"
    historico = ler(arquivo, [])
    chave = lambda lista: sorted((b["nome"], bool(b["federacao"]), sorted(b["partidos"])) for b in lista)
    if historico and historico[-1]["legislatura"] == LEGISLATURA and chave(historico[-1]["blocos"]) == chave(blocos):
        return
    historico.append({"desde": hoje.isoformat(), "legislatura": LEGISLATURA, "blocos": blocos})
    salvar(arquivo, historico)


def coletar_votacoes_proposicoes() -> None:
    """Votações de cada projeto (nominais ou não), do arquivo anual votacoesProposicoes-{ano}.json: um download por ano da
    legislatura no lugar de uma chamada a /proposicoes/{id}/votacoes por projeto. Guardado em dados/proposicoes_votacoes.json
    como {id do projeto: [{id, data, descricao}]} (vai para o git), só dos projetos dos deputados. Um ano que falha mantém
    o que já estava guardado."""
    arquivo = DADOS / "proposicoes_votacoes.json"
    cache = ler(arquivo, {})
    meus = ids_de_projetos(TIPOS_PROJETO) | ids_camara_do_senado()
    mudou = False
    for ano in range(int(INICIO_LEGISLATURA[:4]), dt.date.today().year + 1):
        try:
            linhas = baixar_arquivo_camara(f"votacoesProposicoes/json/votacoesProposicoes-{ano}.json")
        except Exception as e:
            avisar(f"votações das proposições de {ano}: {e}")
            continue
        for lin in linhas:
            pid = str((lin.get("proposicao_") or lin.get("proposicao") or {}).get("id") or "")
            if pid not in meus or not lin.get("idVotacao"):
                continue
            lista = cache.setdefault(pid, [])
            if not any(x["id"] == lin["idVotacao"] for x in lista):
                lista.append({"id": lin["idVotacao"], "data": lin.get("data"), "descricao": (lin.get("descricao") or "").strip()[:300]})
                mudou = True
    if mudou:
        for lista in cache.values():
            lista.sort(key=lambda x: x["data"] or "")
        salvar(arquivo, cache)
    print(f"Votações de projetos: {sum(len(v) for v in cache.values())} votações em {len(cache)} projetos")


def tipo_evento(descricao_tipo: str | None) -> str:
    """Classe do evento da Câmara para a presença: sessoes (Sessão Deliberativa do Plenário), comissoes (reuniões e
    audiências, que são das comissões) ou outros (sessões solenes, seminários, visitas...)."""
    t = (descricao_tipo or "").strip()
    if t == "Sessão Deliberativa":
        return "sessoes"
    if t.startswith(("Reunião", "Audiência")):
        return "comissoes"
    return "outros"


def coletar_presenca_eventos() -> None:
    """Presença dos deputados nos eventos da Câmara, de eventosPresencaDeputados-{ano}.json (~30 MB por ano) e da lista de
    eventos do ano, que dá o tipo de cada um. Guardado em dados/presenca_eventos.json como
    {ano: {sessoesDeliberativas, deputados: {id: {sessoes, comissoes, outros}}}} (vai para o git): `sessoesDeliberativas` é o
    total de sessões deliberativas encerradas do ano. Anos encerrados já guardados não são baixados de novo; um ano que
    falha mantém o que já estava guardado."""
    arquivo = DADOS / "presenca_eventos.json"
    cache = ler(arquivo, {})
    hoje = dt.date.today()
    for ano in range(int(INICIO_LEGISLATURA[:4]), hoje.year + 1):
        if str(ano) in cache and ano < hoje.year:
            continue
        try:
            eventos = {e["id"]: e for e in baixar_arquivo_camara(f"eventos/json/eventos-{ano}.json")}
            presencas = baixar_arquivo_camara(f"eventosPresencaDeputados/json/eventosPresencaDeputados-{ano}.json")
        except Exception as e:
            avisar(f"presença em eventos de {ano}: {e}")
            continue
        vistos: set[tuple] = set()
        deputados: dict[str, dict] = {}
        for lin in presencas:
            chave = (lin.get("idEvento"), lin.get("idDeputado"))
            if None in chave or chave in vistos:
                continue
            vistos.add(chave)
            classe = tipo_evento((eventos.get(lin["idEvento"]) or {}).get("descricaoTipo"))
            d = deputados.setdefault(str(lin["idDeputado"]), {"sessoes": 0, "comissoes": 0, "outros": 0})
            d[classe] += 1
        sessoes = sum(1 for e in eventos.values() if tipo_evento(e.get("descricaoTipo")) == "sessoes" and (e.get("situacao") or "").startswith("Encerrada"))
        cache[str(ano)] = {"sessoesDeliberativas": sessoes, "deputados": deputados}
        print(f"Presença {ano}: {len(deputados)} deputados, {sessoes} sessões deliberativas")
        salvar(arquivo, cache)


def situacao_final(situacao: str) -> bool:
    """True quando a proposição não vai mais tramitar (não precisa ser reconsultada)."""
    s = (situacao or "").lower()
    return any(k in s for k in ("arquivad", "transformad", "retirad", "perdeu a eficácia", "vetad", "sancionad", "devolvid"))


# ---------------------------------------------------------------- senado

SENADO = os.environ.get("SENADO_API", "https://legis.senado.leg.br/dadosabertos")
SENADO_ADM = os.environ.get("SENADO_ADM_API", "https://adm.senado.gov.br/adm-dadosabertos/api/v1")


def coletar_senado() -> None:
    r = S.get(f"{SENADO}/senador/lista/atual.json", timeout=60)
    r.raise_for_status()
    lista = r.json()["ListaParlamentarEmExercicio"]["Parlamentares"]["Parlamentar"]
    if isinstance(lista, dict):
        lista = [lista]
    senadores = []
    for s in lista:
        ident = s.get("IdentificacaoParlamentar", {})
        mandato = s.get("Mandato", {}) or {}
        fim = max((mandato.get(k, {}) or {}).get("DataFim") or "" for k in
                  ("PrimeiraLegislaturaDoMandato", "SegundaLegislaturaDoMandato")) or None
        exercicios = (mandato.get("Exercicios", {}) or {}).get("Exercicio") or []
        if isinstance(exercicios, dict):
            exercicios = [exercicios]
        abertos = [x.get("DataInicio") for x in exercicios if not x.get("DataFim") and x.get("DataInicio")]
        senadores.append({
            "titular": (mandato.get("Titular", {}) or {}).get("NomeParlamentar"),
            "exercicioDesde": max(abertos) if abertos else None,
            "id": ident.get("CodigoParlamentar"),
            "nome": ident.get("NomeParlamentar"),
            "nomeCivil": ident.get("NomeCompletoParlamentar"),
            "partido": ident.get("SiglaPartidoParlamentar"),
            "uf": ident.get("UfParlamentar") or mandato.get("UfParlamentar"),
            "foto": ident.get("UrlFotoParlamentar"),
            "pagina": ident.get("UrlPaginaParlamentar"),
            "email": comum.email(ident.get("EmailParlamentar")),
            "genero": ident.get("SexoParlamentar"),
            "participacao": mandato.get("DescricaoParticipacao"),
            "fimMandato": fim,
        })
    salvar(DADOS / "senado.json", senadores)
    print(f"Senadores em exercício: {len(senadores)}")


# ---------------------------------------------------------------- senado: votos e autorias

TIPOS_PROJETO_SENADO = TIPOS_PRINCIPAIS | {"PLC", "PRS", "PDS", "PLS"}


def get_senado(caminho: str, **params):
    r = S.get(f"{SENADO}{caminho}", params=params or None, headers={"Accept": "application/json"}, timeout=180)
    if not r.ok:
        raise RuntimeError(f"HTTP {r.status_code} em {r.url}: {r.text[:200]!r}")
    return r.json()


# siglas de voto do Senado (campo siglaVotoParlamentar) -> chaves que o site usa
VOTOS_SENADO = {"sim": "sim", "não": "nao", "abstenção": "abstencao", "obstrução": "obstrucao",
                "presidente (art. 51 risf)": "art17",
                "votou": "secreto"}  # votação secreta: o Senado informa que votou, mas não como
# quem não registrou voto (licenças, missão, atividade parlamentar, presença sem voto, dispositivo não citado)
SEM_VOTO_SENADO = {"ncom", "ls", "lp", "lap", "mis", "ap", "p-nrv", "na"}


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
    data = comum.data_iso(v.get("dataSessao"))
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


def reclassificar_votos_senado(pasta: Path) -> int:
    """Reaplica a classificação aos votos já salvos, a partir do rótulo original (3º item). Devolve quantos mudaram."""
    mudaram = 0
    for arq in sorted(pasta.glob("[0-9]*.json")):
        mapa, alterado = ler(arq, {}), False
        for v in mapa.values():
            for x in v["votos"]:
                if len(x) > 2:
                    sigla, _, desc = x[2].partition("|")
                    tipo = tipo_voto_senado(sigla, desc)
                    if tipo != x[1]:
                        x[1], alterado = tipo, True
                        mudaram += 1
        if alterado:
            salvar(arq, mapa)
    return mudaram


def coletar_votacoes_senado() -> None:
    """Votações nominais do Plenário do Senado, com o voto de cada senador (endpoint /votacao).
    Um arquivo por ano em dados/senado_votacoes/ (vai para o git)."""
    pasta = DADOS / "senado_votacoes"
    pasta.mkdir(parents=True, exist_ok=True)
    hoje = dt.date.today()
    ultimo_ano = max((int(a.stem) for a in pasta.glob("[0-9]*.json")), default=int(INICIO_LEGISLATURA[:4]))
    # arquivos de antes de guardarmos o rótulo original do voto: consulta de novo
    sem_rotulo = [int(a.stem) for a in pasta.glob("[0-9]*.json")
                  if any(len(v["votos"][0]) < 3 for v in ler(a, {}).values() if v.get("votos"))]
    # arquivos de antes de guardarmos voto secreto e placar oficial: consulta de novo
    sem_detalhe = [int(a.stem) for a in pasta.glob("[0-9]*.json") if any("secreta" not in v for v in ler(a, {}).values())]
    if sem_rotulo or sem_detalhe:
        ultimo_ano = min([ultimo_ano, *sem_rotulo, *sem_detalhe])
    reclassificados = reclassificar_votos_senado(pasta)
    if reclassificados:
        print(f"  Votos do Senado reclassificados a partir do rótulo original: {reclassificados}")
    total = 0
    for ano in range(ultimo_ano, hoje.year + 1):
        try:
            dados = get_senado("/votacao", dataInicio=f"{ano}-01-01", dataFim=min(dt.date(ano, 12, 31), hoje).isoformat())
        except Exception as e:
            avisar(f"votações do Senado em {ano}: {str(e)[:200]}")
            continue
        achadas = [n for n in (normalizar_votacao_senado(v) for v in dados if isinstance(v, dict)) if n]
        if not achadas:
            avisar(f"votações do Senado em {ano}: {len(dados)} itens, nenhum com votos individuais")
            continue
        mapa = ler(pasta / f"{ano}.json", {})
        for n in achadas:
            if n["data"][:4] == str(ano):
                # a orientação das lideranças vem de outra consulta (coletar_orientacoes_senado): não se perde ao reler o ano
                antes = mapa.get(n["id"]) or {}
                mapa[n["id"]] = {**n, **({"orientacoes": antes["orientacoes"]} if "orientacoes" in antes else {})}
        salvar(pasta / f"{ano}.json", mapa)
        total += len(achadas)
        print(f"  Senado {ano}: {len(achadas)} votações nominais")
    print(f"Votações nominais do Senado coletadas: {total}")
    # resumo dos rótulos de voto por classificação, para conferir se o mapeamento está certo
    rotulos: dict[str, dict[str, int]] = {}
    for arq in pasta.glob("[0-9]*.json"):
        for v in ler(arq, {}).values():
            for x in v["votos"]:
                if len(x) > 2:
                    r = rotulos.setdefault(x[1], {})
                    r[x[2]] = r.get(x[2], 0) + 1
    salvar(pasta / "_rotulos.json", rotulos)
    for tipo, r in rotulos.items():
        print(f"  {tipo}: {sorted(r.items(), key=lambda kv: -kv[1])[:6]}")


def coletar_ceaps_senado() -> None:
    """Gastos da cota (CEAPS) do ano corrente, de todos os senadores, numa chamada só.
    Fica em dados/senado_ceaps.json (não vai para o git: é baixado de novo a cada execução)."""
    ano = dt.date.today().year
    r = S.get(f"{SENADO_ADM}/senadores/despesas_ceaps/{ano}", headers={"Accept": "application/json"}, timeout=180)
    r.raise_for_status()
    itens: dict[str, list] = {}
    for d in r.json():
        if not d.get("codSenador"):
            continue
        itens.setdefault(str(d["codSenador"]), []).append({
            "mes": d.get("mes"), "tipo": d.get("tipoDespesa"), "valor": d.get("valorReembolsado") or 0,
            **comum.fornecedor(d.get("fornecedor"), d.get("cpfCnpj")), "data": comum.data_iso(d.get("data")),
        })
    for lista in itens.values():
        lista.sort(key=lambda i: i["data"] or "", reverse=True)
    salvar(DADOS / "senado_ceaps.json", {"ano": ano, "itens": itens})
    print(f"CEAPS {ano}: {sum(len(v) for v in itens.values())} despesas de {len(itens)} senadores")


def chave_nome(nome: str | None) -> str:
    """Nome sem acento, maiúsculo e sem espaços repetidos, para ligar listas que escrevem o nome de formas diferentes."""
    sem = unicodedata.normalize("NFD", nome or "")
    return " ".join("".join(c for c in sem if not unicodedata.combining(c)).upper().split())


def coletar_recursos_senado() -> None:
    """Recursos e benefícios de cada senador em exercício (gastos fora da cota, auxílio-moradia, imóvel funcional,
    pessoal) e os escritórios de apoio nos estados. Fica em dados/senado_recursos.json (não vai para o git)."""
    senadores = ler(DADOS / "senado.json", [])
    if not senadores:
        raise RuntimeError("lista de senadores vazia; recursos não coletados")
    ano = dt.date.today().year
    cab = {"Accept": "application/json"}

    def buscar(s: dict) -> tuple[str, dict | None]:
        r = S.get(f"{SENADO_ADM}/senadores/{s['id']}/recursos-utilizados", params={"ano": ano}, headers=cab, timeout=60)
        r.raise_for_status()
        dados = r.json().get("data") or []
        if not dados:
            return str(s["id"]), None
        d = dados[0]
        fora = d.get("gastosNaoInclusos") or {}
        return str(s["id"]), {
            "foraCota": [[x["recurso"], x.get("valor") or 0] for x in fora.get("despesas") or [] if x.get("valor")],
            "totalForaCota": fora.get("totalValor") or 0,
            "beneficios": [[x["beneficio"], x.get("utilizacao")] for x in d.get("beneficios") or []],
            "pessoal": [[x["local"], x.get("quantidade") or 0] for x in d.get("pessoal") or []],
        }

    recursos: dict[str, dict] = {}
    falhas = 0
    with ThreadPoolExecutor(TRABALHADORES_SENADO) as ex:
        for f in as_completed([ex.submit(buscar, s) for s in senadores]):
            try:
                sid, item = f.result()
                if item:
                    recursos[sid] = item
            except Exception as e:
                falhas += 1
                if falhas <= 5:
                    avisar(f"recursos de senador: {e}")

    escritorios: dict[str, list] = {}
    try:
        r = S.get(f"{SENADO_ADM}/senadores/escritorios-apoio", headers=cab, timeout=60)
        r.raise_for_status()
        por_nome = {(chave_nome(s.get("nome")), s.get("uf")): str(s["id"]) for s in senadores}
        for e in r.json().get("data") or []:
            sid = por_nome.get((chave_nome((e.get("parlamentar") or {}).get("nome")), (e.get("parlamentar") or {}).get("estado")))
            setor = e.get("setor") or {}
            if sid and (setor.get("endereco") or setor.get("telefone")):
                escritorios.setdefault(sid, []).append({k: setor[k] for k in ("nome", "endereco", "telefone") if setor.get(k)})
    except Exception as e:
        avisar(f"escritórios de apoio: {e}")

    salvar(DADOS / "senado_recursos.json", {"ano": ano, "recursos": recursos, "escritorios": escritorios})
    print(f"Recursos de {len(recursos)} senadores, escritórios de {len(escritorios)}, falhas: {falhas}")


def coletar_aposentados_senado() -> None:
    """Ex-senadores que recebem aposentadoria parlamentar (IPC e PSSC): tipo, início e valor mensal. Fica em
    dados/senado_aposentados.json (não vai para o git). A fonte só traz o nome, sem código de senador: a ligação à pessoa é de nucleo_identidades.py."""
    r = S.get(f"{SENADO_ADM}/senadores/aposentados", headers={"Accept": "application/json"}, timeout=60)
    r.raise_for_status()
    itens = []
    for x in r.json():
        valor = str(x.get("remuneracao") or "").replace(".", "").replace(",", ".")
        itens.append({"nome": (x.get("nome") or "").strip(), "tipo": (x.get("tipo") or "").strip(), "inicio": x.get("dataInicial"),
                      "valor": float(valor) if valor else None})
    itens = [i for i in itens if i["nome"]]
    if not itens:
        raise RuntimeError("lista de aposentados vazia")
    salvar(DADOS / "senado_aposentados.json", {"coletadoEm": dt.date.today().isoformat(), "itens": itens})
    print(f"Aposentados do Senado: {len(itens)}")


def _lista(x) -> list:
    """A API do Senado devolve objeto no lugar de lista quando há um item só."""
    return [x] if isinstance(x, dict) else (x or [])


def ficha_senador(comissoes: dict, mandatos: dict) -> dict:
    """Comissões (as atuais e as encerradas no mandato corrente) e mandatos do senador, com as filiações de cada um."""
    membro = ((comissoes.get("MembroComissaoParlamentar") or {}).get("Parlamentar") or {}).get("MembroComissoes") or {}
    comis = []
    for c in _lista(membro.get("Comissao")):
        ident, fim = c.get("IdentificacaoComissao") or {}, c.get("DataFim")
        if fim and fim < INICIO_LEGISLATURA:
            continue
        comis.append({"codigo": ident.get("CodigoComissao"), "sigla": ident.get("SiglaComissao"), "nome": ident.get("NomeComissao"),
                      "casa": ident.get("SiglaCasaComissao"), "cargo": c.get("DescricaoParticipacao"),
                      "inicio": comum.data_iso(c.get("DataInicio")), "fim": comum.data_iso(fim)})
    comis.sort(key=lambda c: (c["fim"] is not None, c["fim"] or "", c["sigla"] or ""))
    mand = []
    for m in _lista(((mandatos.get("MandatoParlamentar") or {}).get("Parlamentar") or {}).get("Mandatos", {}).get("Mandato")):
        legs = [m.get(k) or {} for k in ("PrimeiraLegislaturaDoMandato", "SegundaLegislaturaDoMandato")]
        partidos = [{"sigla": x.get("Sigla"), "filiacao": comum.data_iso(x.get("DataFiliacao")), "desfiliacao": comum.data_iso(x.get("DataDesfiliacao"))}
                    for x in _lista((m.get("Partidos") or {}).get("Partido"))]
        mand.append({"codigo": m.get("CodigoMandato"), "uf": m.get("UfParlamentar"), "cargo": m.get("DescricaoParticipacao"),
                     "inicio": comum.data_iso(legs[0].get("DataInicio")), "fim": comum.data_iso(legs[1].get("DataFim") or legs[0].get("DataFim")),
                     "partidos": sorted(partidos, key=lambda x: x["filiacao"] or "", reverse=True)})
    mand.sort(key=lambda m: m["inicio"] or "", reverse=True)
    return {"comissoes": comis, "mandatos": mand}


def coletar_ficha_senado() -> None:
    """Comissões e histórico de mandatos de cada senador em exercício. Fica em dados/senado_ficha.json (não vai para o git)."""
    senadores = ler(DADOS / "senado.json", [])
    if not senadores:
        raise RuntimeError("lista de senadores vazia; fichas não coletadas")
    fichas: dict[str, dict] = {}
    falhas = 0

    def buscar(s: dict) -> tuple[str, dict]:
        return str(s["id"]), ficha_senador(get_senado(f"/senador/{s['id']}/comissoes.json"), get_senado(f"/senador/{s['id']}/mandatos.json"))

    with ThreadPoolExecutor(TRABALHADORES_SENADO) as ex:
        for f in as_completed([ex.submit(buscar, s) for s in senadores]):
            try:
                sid, ficha = f.result()
                fichas[sid] = ficha
            except Exception as e:
                falhas += 1
                if falhas <= 5:
                    avisar(f"ficha de senador: {e}")
    salvar(DADOS / "senado_ficha.json", fichas)
    print(f"Fichas de {len(fichas)} senadores (comissões e mandatos), falhas: {falhas}")


IDENTIFICACAO_SENADO = re.compile(r"^(?P<tipo>\S+)\s+(?P<numero>[\d.]+)/(?P<ano>\d{4})$")


def primeiro_autor_senado(autoria: str | None, nome: str | None) -> bool:
    """True se o senador é o primeiro autor listado (ordem 1), o 'autor principal' do site."""
    m = re.match(r"\s*Senador(?:a)?\s+(.+?)\s*\(", (autoria or "").split(", Senador")[0])
    return bool(m and nome and m.group(1).strip().lower() == nome.strip().lower())


AUTOR_SENADO = re.compile(r"(?:Senador(?:a)?|Deputad[oa](?: Federal)?)\s+([^()]+?)\s*\(([^/()]*)/([A-Z]{2})?\)")
MAX_COAUTORES = 10  # nomes guardados por projeto; o total fica em totalAutores


def autores_senado(autoria: str | None) -> list:
    """Parlamentares do campo `autoria` ("Senador A (PT/SP), Senadora B (PL/RJ)") como [nome, partido, uf], na ordem de assinatura."""
    return [[n.strip(), (pt or "").strip() or None, uf or None] for n, pt, uf in AUTOR_SENADO.findall(autoria or "")]


def autoria_senado(p: dict, nome: str | None) -> dict | None:
    """Processo do endpoint /processo -> item de autoria. None para o que o site não mostra (antes de 2019 ou sem número)."""
    m = IDENTIFICACAO_SENADO.match(p.get("identificacao") or "")
    if not m or not p.get("codigoMateria") or int(m["ano"]) < 2019:  # mandato mais antigo em exercício começou em 2019
        return None
    autores = autores_senado(p.get("autoria"))
    outros = [a for a in autores if not (nome and a[0].lower() == nome.strip().lower())]
    return {"id": str(p["codigoMateria"]), "processo": p["id"], "tipo": m["tipo"], "numero": m["numero"].replace(".", ""), "ano": int(m["ano"]),
            "ementa": (p.get("ementa") or "").strip(), "principal": primeiro_autor_senado(p.get("autoria"), nome),
            **({"totalAutores": len(autores), "coautores": [a[0] for a in outros[:MAX_COAUTORES]],
                "partidosDistintos": len({a[1] for a in autores if a[1]})} if len(autores) > 1 else {}),
            **({"parceiros": outros} if 1 < len(autores) <= 30 else {}),
            "dataApresentacao": comum.data_iso(p.get("dataApresentacao")),
            "situacao": p.get("situacaoAtual"), "dataSituacao": comum.data_iso(p.get("dataSituacaoAtual")),
            # marca de alteração da matéria: o detalhe (coletar_processos_senado) só é relido quando ela muda
            **({"atualizadoEm": p["dataUltimaAtualizacao"]} if p.get("dataUltimaAtualizacao") else {})}


def coletar_autorias_senado() -> None:
    """Matérias de que cada senador em exercício é autor ou coautor, com a situação atual (endpoint /processo).
    As autorias não vão para o git; dados/senado_materias.json (situação dos projetos) vai, para o resumo diário."""
    senadores = ler(DADOS / "senado.json", [])
    if not senadores:
        raise RuntimeError("lista de senadores vazia; autorias não coletadas")
    autorias: dict[str, list] = {}

    def buscar(s: dict) -> tuple[str, list]:
        itens = [a for a in (autoria_senado(p, s.get("nome")) for p in get_senado("/processo", codigoParlamentarAutor=s["id"])) if a]
        return str(s["id"]), sorted(itens, key=lambda i: (i["ano"], int(re.sub(r"\D", "", i["numero"]) or 0)), reverse=True)

    falhas = 0
    with ThreadPoolExecutor(TRABALHADORES_SENADO) as ex:
        for f in as_completed([ex.submit(buscar, s) for s in senadores]):
            try:
                sid, itens = f.result()
                autorias[sid] = itens
            except Exception as e:
                falhas += 1
                if falhas <= 5:
                    avisar(f"autorias de senador: {e}")
    salvar(DADOS / "senado_autorias.json", autorias)
    print(f"Autorias de {len(autorias)} senadores, falhas: {falhas}")

    # situação dos projetos, uma vez por matéria (coautorias repetem a mesma)
    arquivo = DADOS / "senado_materias.json"
    materias = {i["id"]: {"situacao": i["situacao"], "dataSituacao": i["dataSituacao"], "dataApresentacao": i["dataApresentacao"], "processo": i["processo"]}
                for itens in autorias.values() for i in itens if i["tipo"] in TIPOS_PROJETO_SENADO}
    if falhas:  # senador que falhou não pode apagar do cache o que já se sabia sobre ele
        materias = {**ler(arquivo, {}), **materias}
    salvar(arquivo, materias)
    print(f"Matérias do Senado: {len(materias)} projetos")


# ---------------------------------------------------------------- senado: detalhe de cada matéria (linha do tempo, relatoria, emendas, outra Casa)

ORCAMENTO_PROCESSOS_SENADO = int(os.environ.get("PROCESSOS_SENADO_POR_EXECUCAO", "2000"))
RENOVAR_PROCESSO_SENADO_DIAS = 7   # matéria sem marca de alteração na lista: relida depois disso, enquanto tramita
TAMANHO_INFORME = 400
DOCS_FORA = {"Emenda", "Avulso de emendas"}   # as emendas vêm de /processo/emenda, uma a uma
DOC_SENADO = re.compile(r"^https?://legis\.senado\.(?:leg|gov)\.br/sdleg-getter/dadosabertos/documento/([0-9a-f-]{36})$")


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
    itens = decisoes if isinstance(decisoes, list) else [decisoes]
    textos = [str(x.get("descricao") or x.get("tipoDecisao") or x.get("decisao") or "").strip() if isinstance(x, dict) else str(x).strip() for x in itens]
    return "; ".join(t for t in textos if t) or None


def processo_senado(d: dict, relatorias: list, emendas: list) -> dict:
    """Detalhe da matéria (/processo/{id}), relatorias (/processo/relatoria) e emendas (/processo/emenda) -> registro compacto de
    dados/senado_processos/<ano>.json. Listas como tuplas na ordem do docstring de cada campo, para o arquivo ficar pequeno."""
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
                documentos.append([comum.data_iso(x.get("data")), x.get("tipo"), (x.get("identificacao") or "").strip() or None,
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
                        comum.data_iso(r.get("dataDesignacao")), comum.data_iso(r.get("dataDestituicao")), r.get("descricaoTipoEncerramento")]
                       for r in sorted(relatorias, key=lambda r: r.get("dataDesignacao") or "")],
        # [número, autoria, data, tipo, descrição, turno, documento (uuid ou link), decisão]
        "emendas": [[e.get("numero"), (e.get("autoria") or "").strip() or None, comum.data_iso(e.get("dataApresentacao")), e.get("tipo"),
                     " ".join((e.get("descricaoDocumentoEmenda") or "").split()) or None, e.get("turnoApresentacao"), doc_senado(e.get("urlDocumentoEmenda")),
                     _decisao_emenda(e.get("decisoes"))]
                    for e in sorted(emendas, key=lambda e: int(e["numero"]) if str(e.get("numero") or "").isdigit() else 10**6)],
    }.items() if v not in (None, [], "")}


def ids_camara_do_senado(dados: Path | None = None) -> set:
    """Ids na Câmara dos projetos que vieram do Senado (campo `camara` de dados/senado_processos/): entram na coleta de detalhe,
    autores, tramitação e votações da Câmara, para a ficha seguir o projeto na outra Casa."""
    pasta = (dados or DADOS) / "senado_processos"
    return {str(r["camara"]) for arq in pasta.glob("[0-9]*.json") for r in ler(arq, {}).values() if r.get("camara")}


def coletar_processos_senado(hoje: dt.date | None = None) -> None:
    """Detalhe de cada projeto dos senadores em exercício: linha do tempo, documentos, relatoria, emendas, número na Câmara e norma gerada.
    Um arquivo por ano da matéria em dados/senado_processos/ (vai para o git). Incremental: a matéria só é relida quando a marca
    `dataUltimaAtualizacao` da lista de autorias muda (ou depois de RENOVAR_PROCESSO_SENADO_DIAS, se a lista não trouxer a marca);
    no máximo ORCAMENTO_PROCESSOS_SENADO por execução, as mais novas antes."""
    hoje = hoje or dt.date.today()
    pasta = DADOS / "senado_processos"
    materias = {i["id"]: i for itens in (ler(DADOS / "senado_autorias.json", {}) or {}).values() for i in itens if i["tipo"] in TIPOS_PROJETO_SENADO}
    if not materias:
        raise RuntimeError("sem autorias do Senado; detalhes das matérias não coletados")
    por_ano = {int(a.stem): ler(a, {}) for a in pasta.glob("[0-9]*.json")}
    cache = {mid: r for anos in por_ano.values() for mid, r in anos.items()}
    limite = (hoje - dt.timedelta(days=RENOVAR_PROCESSO_SENADO_DIAS)).isoformat()

    def precisa(m: dict) -> bool:
        r = cache.get(m["id"])
        if not r:
            return True
        if m.get("atualizadoEm"):
            return m["atualizadoEm"] != r.get("atualizadoEm")
        return r.get("tramitando", True) and r.get("consultadoEm", "") < limite

    fila = sorted((m for m in materias.values() if precisa(m)), key=lambda m: (m["ano"], int(m["id"])), reverse=True)
    print(f"Detalhe das matérias do Senado: {len(materias)} projetos, {len(fila)} novos ou alterados; consultando {min(len(fila), ORCAMENTO_PROCESSOS_SENADO)}")
    fila = fila[:ORCAMENTO_PROCESSOS_SENADO]

    def camara_id(registro: dict, anterior: dict) -> dict:
        """{camara: id na Câmara, camaraNumero: "PLP 299/2026"} do número que a matéria tem na Câmara; o id já achado não é procurado de novo."""
        for casa, sigla, numero, ano, _ in registro.get("outrasCasas") or []:
            if casa != "CD" or sigla not in TIPOS_PROJETO:
                continue
            rotulo = f"{sigla} {numero}/{ano}"
            if anterior.get("camara") and anterior.get("camaraNumero") == rotulo:
                return {"camara": anterior["camara"], "camaraNumero": rotulo}
            try:
                achados = get("/proposicoes", siglaTipo=sigla, numero=numero, ano=ano).get("dados") or []
            except Exception as e:   # sem o id da Câmara a ficha só não liga à outra Casa
                avisar(f"projeto do Senado na Câmara ({rotulo}): {e}")
                achados = []
            return {"camara": str(achados[0]["id"]), "camaraNumero": rotulo} if achados else {}
        return {}

    def buscar(m: dict) -> tuple[dict, dict]:
        d = get_senado(f"/processo/{m['processo']}")
        reg = processo_senado(d, get_senado("/processo/relatoria", codigoMateria=m["id"]) or [],
                              get_senado("/processo/emenda", codigoMateria=m["id"]) or [])
        reg.update(camara_id(reg, cache.get(m["id"]) or {}))
        return m, {**reg, "processo": m["processo"], **({"atualizadoEm": m["atualizadoEm"]} if m.get("atualizadoEm") else {}),
                   "consultadoEm": hoje.isoformat()}

    def gravar(anos: set) -> None:
        for ano in anos:
            salvar(pasta / f"{ano}.json", dict(sorted(por_ano[ano].items(), key=lambda kv: int(kv[0]))))

    feitos = falhas = 0
    mudados: set = set()
    with ThreadPoolExecutor(TRABALHADORES_SENADO) as ex:
        for f in as_completed([ex.submit(buscar, m) for m in fila]):
            try:
                m, reg = f.result()
            except Exception as e:
                falhas += 1
                if falhas <= 5:
                    avisar(f"detalhe de matéria do Senado: {e}")
                continue
            por_ano.setdefault(m["ano"], {})[m["id"]] = reg
            mudados.add(m["ano"])
            feitos += 1
            if feitos % 300 == 0:   # não perde o trabalho se a execução for interrompida
                gravar(mudados)
    gravar(mudados)
    print(f"Detalhes de matérias do Senado salvos: {feitos}, falhas: {falhas}, no arquivo: {sum(len(x) for x in por_ano.values())}")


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


ORCAMENTO_ORIENTACOES_SENADO = int(os.environ.get("ORIENTACOES_SENADO_POR_EXECUCAO", "300"))


def coletar_orientacoes_senado(hoje: dt.date | None = None) -> None:
    """Orientação de cada liderança nas votações nominais do Senado já guardadas (campo `orientacoes` em dados/senado_votacoes/<ano>.json).
    Uma consulta por dia de sessão, só para votações ainda sem o campo; no máximo ORCAMENTO_ORIENTACOES_SENADO dias por execução, os
    mais recentes antes. Dia recente (até 2 dias) sem orientação publicada fica sem o campo e é consultado de novo na próxima vez."""
    hoje = hoje or dt.date.today()
    pasta = DADOS / "senado_votacoes"
    arquivos = {a: ler(a, {}) for a in sorted(pasta.glob("[0-9]*.json"))}
    dias = sorted({v["data"] for mapa in arquivos.values() for v in mapa.values()
                   if "orientacoes" not in v and (v.get("sessao") or {}).get("votacao") is not None}, reverse=True)
    print(f"Orientações do Senado: {len(dias)} dias de votação sem orientação; consultando {min(len(dias), ORCAMENTO_ORIENTACOES_SENADO)}")
    recente = (hoje - dt.timedelta(days=2)).isoformat()
    lidos = {}
    for dia in dias[:ORCAMENTO_ORIENTACOES_SENADO]:
        try:
            lidos[dia] = orientacoes_senado(get_senado(f"/plenario/votacao/orientacaoBancada/{dia.replace('-', '')}"))
        except Exception as e:
            avisar(f"orientações do Senado em {dia}: {str(e)[:200]}")
    com = 0
    for arq, mapa in arquivos.items():
        mudou = False
        for v in mapa.values():
            if v["data"] not in lidos or "orientacoes" in v:
                continue
            o = lidos[v["data"]].get(int((v.get("sessao") or {}).get("votacao", -1)))
            if o or v["data"] < recente:
                v["orientacoes"] = o or {}
                com += bool(o)
                mudou = True
        if mudou:
            salvar(arq, mapa)
    print(f"Orientações do Senado gravadas: {com} votações com orientação")


# ---------------------------------------------------------------- senado: relatorias, discursos, cargos, licenças e lideranças

def _ano(d: str | None) -> int | None:
    return int(d[:4]) if d and d[:4].isdigit() else None


def relatorias_senador(itens: list) -> dict | None:
    """Relatorias do senador na legislatura (endpoint /processo/relatoria): totais por ano e por colegiado e as mais recentes."""
    itens = [i for i in itens if (comum.data_iso(i.get("dataDesignacao")) or "") >= INICIO_LEGISLATURA and i.get("codigoMateria")]
    if not itens:
        return None
    itens.sort(key=lambda i: i.get("dataDesignacao") or "", reverse=True)
    return {
        "total": len(itens), "tramitando": sum(1 for i in itens if i.get("tramitando") == "S"),
        "porAno": sorted(Counter(_ano(i["dataDesignacao"]) for i in itens).items()),
        "porColegiado": Counter(i.get("siglaColegiado") or "?" for i in itens).most_common(8),
        "recentes": [{"id": str(i["codigoMateria"]), "materia": i.get("identificacaoProcesso"), "ementa": (i.get("ementaProcesso") or "").strip()[:300],
                      "colegiado": i.get("siglaColegiado"), "tipo": i.get("descricaoTipoRelator"), "desde": comum.data_iso(i.get("dataDesignacao")),
                      "ate": comum.data_iso(i.get("dataDestituicao")), "tramitando": i.get("tramitando") == "S"} for i in itens[:20]],
    }


# termos de indexação que só descrevem o tipo de ato e não dizem do que o pronunciamento trata
ASSUNTOS_GENERICOS = {"alteração", "criação", "lei federal", "projeto de lei", "congresso nacional", "apreciação", "criterios", "critérios", "definição",
                      "competencia", "competência", "fixação", "regulamentação", "instituição", "constituição federal", "veto", "veto (vet)", "veto parcial",
                      "registro", "apresentação", "requerimento", "senado federal", "medida provisória (mpv)", "projeto de lei complementar (plp)"}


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
    itens = []
    for c in cargos:
        inicio, fim = comum.data_iso(c.get("DataInicio")), comum.data_iso(c.get("DataFim"))
        if (fim and fim < INICIO_LEGISLATURA) or (not fim and (inicio or "") < INICIO_LEGISLATURA):
            continue
        ident = c.get("IdentificacaoComissao") or {}
        itens.append({"sigla": ident.get("SiglaComissao"), "nome": ident.get("NomeComissao"), "cargo": c.get("DescricaoCargo"), "inicio": inicio, "fim": fim})
    return sorted(itens, key=lambda c: (c["fim"] is None, c["fim"] or "", c["inicio"] or ""), reverse=True)


def licencas_senador(licencas: list) -> list:
    """Licenças e afastamentos desde o início da legislatura, da mais recente para a mais antiga."""
    itens = [{"inicio": comum.data_iso(x.get("DataInicio")), "fim": comum.data_iso(x.get("DataFim")), "tipo": x.get("DescricaoTipoAfastamento")}
             for x in licencas if (comum.data_iso(x.get("DataFim") or x.get("DataInicio")) or "") >= INICIO_LEGISLATURA]
    return sorted(itens, key=lambda x: x["inicio"] or "", reverse=True)


def liderancas_senado(lista: list) -> dict:
    """{código do senador: [lideranças atuais]} a partir de /composicao/lideranca (Senado e Congresso; a Câmara fica de fora)."""
    por: dict[str, list] = {}
    for x in lista:
        if x.get("casa") not in ("SF", "CN") or not x.get("codigoParlamentar"):
            continue
        por.setdefault(str(x["codigoParlamentar"]), []).append({
            "unidade": x.get("descricaoTipoUnidadeLideranca"), "cargo": x.get("descricaoTipoLideranca"), "casa": x["casa"],
            "partido": x.get("siglaPartidoFiliacao"), "desde": comum.data_iso(x.get("dataDesignacao"))})
    return por


def _itens_senado(resposta: dict, *caminho: str) -> list:
    for k in caminho[:-1]:
        resposta = (resposta or {}).get(k) or {}
    return _lista((resposta or {}).get(caminho[-1]))


def coletar_atividade_senado() -> None:
    """Relatorias, discursos e apartes, cargos em comissões, licenças e lideranças de cada senador em exercício.
    Fica em dados/senado_atividade.json (não vai para o git). Cada fonte falha sozinha: o senador guarda o que conseguiu ler."""
    senadores = ler(DADOS / "senado.json", [])
    if not senadores:
        raise RuntimeError("lista de senadores vazia; atividade não coletada")
    hoje = dt.date.today()
    try:
        liderancas = liderancas_senado(get_senado("/composicao/lideranca"))
    except Exception as e:
        avisar(f"lideranças do Senado: {e}")
        liderancas = {}
    falhas = Counter()

    def buscar(s: dict) -> tuple[str, dict]:
        sid, r = str(s["id"]), {}

        def tentar(campo, fn):
            try:
                r[campo] = fn()
            except Exception as e:
                falhas[campo] += 1
                if falhas[campo] <= 3:
                    avisar(f"{campo} do senador {sid}: {e}")

        def falas():
            pron = []
            for ano in range(int(INICIO_LEGISLATURA[:4]), hoje.year + 1):  # a API devolve no máximo um ano por consulta
                fim = min(hoje, dt.date(ano, 12, 31))
                pron += _itens_senado(get_senado(f"/senador/{sid}/discursos.json", dataInicio=f"{ano}0101", dataFim=f"{fim:%Y%m%d}"),
                                      "DiscursosParlamentar", "Parlamentar", "Pronunciamentos", "Pronunciamento")
            apartes = _itens_senado(get_senado(f"/senador/{sid}/apartes.json"), "ApartesParlamentar", "Parlamentar", "Apartes", "Aparte")
            return discursos_senador(pron, apartes)

        tentar("relatorias", lambda: relatorias_senador(_lista(get_senado("/processo/relatoria", codigoParlamentar=sid))))
        tentar("discursos", falas)
        tentar("cargos", lambda: cargos_senador(_itens_senado(get_senado(f"/senador/{sid}/cargos.json"), "CargoParlamentar", "Parlamentar", "Cargos", "Cargo")))
        tentar("licencas", lambda: licencas_senador(_itens_senado(get_senado(f"/senador/{sid}/licencas.json"), "LicencaParlamentar", "Parlamentar", "Licencas", "Licenca")))
        return sid, {k: v for k, v in r.items() if v}

    atividade: dict[str, dict] = {}
    with ThreadPoolExecutor(TRABALHADORES_SENADO) as ex:
        for f in as_completed([ex.submit(buscar, s) for s in senadores]):
            try:
                sid, a = f.result()
                atividade[sid] = a
            except Exception as e:
                avisar(f"atividade de senador: {e}")
    for sid, itens in liderancas.items():
        if sid in atividade:
            atividade[sid]["liderancas"] = itens
    salvar(DADOS / "senado_atividade.json", atividade)
    print(f"Atividade de {len(atividade)} senadores, falhas: {dict(falhas)}")


# ---------------------------------------------------------------- votações

def janelas(inicio: dt.date, fim: dt.date):
    """Quebra o período em janelas de até 30 dias, sem atravessar o ano
    (a API recusa intervalos longos)."""
    atual = inicio
    while atual <= fim:
        limite = min(atual + dt.timedelta(days=29), fim, dt.date(atual.year, 12, 31))
        yield atual, limite
        atual = limite + dt.timedelta(days=1)


def coletar_votos(votacao: dict) -> dict:
    votos = get(f"/votacoes/{votacao['id']}/votos").get("dados", [])
    proposicao, ementa, prop_id = votacao.get("proposicaoObjeto"), None, None
    if votos:  # só nas nominais: busca a proposição votada, que a lista nem sempre traz
        try:
            det = get(f"/votacoes/{votacao['id']}").get("dados", {}) or {}
            afetadas = det.get("proposicoesAfetadas") or []
            if afetadas:
                p = afetadas[0]
                prop_id = p.get("id")
                proposicao = proposicao or f"{p.get('siglaTipo')} {p.get('numero')}/{p.get('ano')}"
                ementa = (p.get("ementa") or "").strip() or None
        except Exception as e:
            avisar(f"detalhe da votação {votacao['id']}: {e}")
    return {
        "id": votacao["id"],
        "data": comum.data_iso(votacao.get("data") or votacao.get("dataHoraRegistro")),
        "hora": (votacao.get("dataHoraRegistro") or "")[11:16],
        "orgao": votacao.get("siglaOrgao"),
        "descricao": (votacao.get("descricao") or "").strip(),
        "proposicao": proposicao,
        "propId": prop_id,
        "ementa": ementa,
        "aprovada": votacao.get("aprovacao"),
        "votos": [[v["deputado_"]["id"], v.get("tipoVoto")]
                  for v in votos if v.get("deputado_")],
    }


def coletar_votacoes(dias_iniciais: int) -> None:
    pasta = DADOS / "votacoes"
    hoje = dt.date.today()
    arquivos = sorted(pasta.glob("*.json"))
    ultima = None
    for arq in arquivos:
        for v in ler(arq, {}).values():
            d = dt.date.fromisoformat(v["data"])
            ultima = d if ultima is None or d > ultima else ultima
    # recoleta alguns dias para pegar votações registradas com atraso
    inicio = (ultima - dt.timedelta(days=3)) if ultima else hoje - dt.timedelta(days=dias_iniciais)
    print(f"Votações de {inicio} a {hoje}")

    encontradas = []
    for a, b in janelas(inicio, hoje):
        try:
            lote = get_todos("/votacoes", dataInicio=a.isoformat(), dataFim=b.isoformat(),
                             ordem="ASC", ordenarPor="dataHoraRegistro", itens=200)
        except Exception as e:
            avisar(f"votações de {a} a {b}: {e}")
            continue
        # por enquanto só o Plenário, onde todos os deputados votam
        encontradas += [v for v in lote if v.get("siglaOrgao") == "PLEN"]
    print(f"Votações no Plenário encontradas: {len(encontradas)}")
    # votações antigas salvas antes de guardarmos a proposição votada: completa uma vez
    novas = {v["id"] for v in encontradas}
    for arq in arquivos:
        for v in ler(arq, {}).values():
            if v.get("votos") and ("ementa" not in v or "propId" not in v) and v["id"] not in novas:
                encontradas.append({"id": v["id"], "data": v["data"],
                                    "dataHoraRegistro": f"{v['data']}T{v.get('hora') or '00:00'}:00",
                                    "siglaOrgao": v.get("orgao"), "descricao": v.get("descricao"),
                                    "proposicaoObjeto": v.get("proposicao"), "aprovacao": v.get("aprovada")})

    por_ano: dict[str, dict] = {}
    with ThreadPoolExecutor(TRABALHADORES) as ex:
        for f in as_completed([ex.submit(coletar_votos, v) for v in encontradas]):
            try:
                v = f.result()
            except Exception as e:
                avisar(f"votos: {e}")
                continue
            ano = v["data"][:4]
            if ano not in por_ano:
                por_ano[ano] = ler(pasta / f"{ano}.json", {})
            por_ano[ano][v["id"]] = v
    for ano, mapa in por_ano.items():
        salvar(pasta / f"{ano}.json", mapa)
    total = sum(len(ler(a, {})) for a in pasta.glob("*.json"))
    print(f"Votações no histórico: {total}")


PORTAL_CAMARA = "https://www.camara.leg.br/deputados"
TRABALHADORES_PORTAL = 3  # o portal é HTML, não API: ritmo menor
MESES_PORTAL = ("JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ")


def _texto_html(trecho: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", trecho)).split())


def _linhas_tabela(pagina: str, id_tabela: str) -> list[list[str]]:
    m = re.search(rf'<table[^>]*id="{id_tabela}".*?<tbody>(.*?)</tbody>', pagina, re.S)
    if not m:
        return []
    return [[_texto_html(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)] for tr in re.findall(r"<tr>(.*?)</tr>", m.group(1), re.S)]


def ler_recursos_camara(pagina: str) -> dict | None:
    """Bloco 'Recursos' (benefícios e pessoal de gabinete) e verba de gabinete da página do deputado no portal da Câmara.
    None se a página não tem o bloco (layout mudou ou deputado sem ficha)."""
    secao = re.search(r'id="recursos-section">(.*?)</section>', pagina, re.S)
    if not secao:
        return None
    beneficios = []
    for bloco in re.split(r'<div class="beneficio\b', secao.group(1))[1:]:
        titulo = re.search(r'class="beneficio__titulo">(.*?)<a\b', bloco, re.S) or re.search(r'class="beneficio__titulo">(.*?)</h3>', bloco, re.S)
        info = re.search(r'<(a|span)\b[^>]*class="[^"]*beneficio__info\b[^"]*"[^>]*>(.*?)</\1>', bloco, re.S)
        if titulo and info and _texto_html(titulo.group(1)).lower() != "salário mensal bruto":
            beneficios.append([_texto_html(titulo.group(1)), _texto_html(info.group(2))])
    if not beneficios:
        return None
    atual = re.search(r"recursos atualizadas em (\d\d)/(\d\d)/(\d{4}) (\d\d:\d\d)", pagina)
    ano = re.search(r"verba-gabinete\?ano=(\d{4})", pagina)
    resultado: dict = {"ano": int(ano.group(1)) if ano else dt.date.today().year, "beneficios": beneficios}
    if atual:
        resultado["atualizadoEm"] = f"{atual.group(3)}-{atual.group(2)}-{atual.group(1)}T{atual.group(4)}"
    pizza = {l[0].lower(): comum.valor_br(l[1]) for l in _linhas_tabela(pagina, "percentualgastoverbagabinete") if len(l) >= 2}
    meses = [[MESES_PORTAL.index(l[0].upper()) + 1, comum.valor_br(l[1])] for l in _linhas_tabela(pagina, "gastomensalverbagabinete")
             if len(l) >= 2 and l[0].upper() in MESES_PORTAL and comum.valor_br(l[1]) is not None]
    if pizza.get("gasto") is not None:
        limite = re.search(r"limite mensal de R\$ ([\d.,]+) para pagar", pagina)
        resultado["verba"] = {"gasto": pizza["gasto"], "naoUtilizado": pizza.get("não utilizado") or 0, "porMes": meses,
                              **({"limiteMensal": comum.valor_br(limite.group(1))} if limite else {})}
    return resultado


def ler_pessoal_gabinete(pagina: str) -> dict | None:
    """Contagem por grupo funcional dos secretários em exercício, da página 'Pessoal de gabinete'. Nomes e salários ficam de fora.
    None se a página não tem a seção 'Em exercício' (layout mudou)."""
    m = re.search(r'titulo-secao__texto">Em exercício<(.*?)(?:titulo-secao__texto">Histórico|</main>|$)', pagina, re.S)
    if not m:
        return None
    ano = re.search(r"Pessoal de gabinete - (\d{4})", pagina)
    contagem: dict[str, int] = {}
    for tr in re.findall(r"<tr class=\"d-md-flex\">(.*?)</tr>", m.group(1), re.S):
        celulas = [_texto_html(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(celulas) >= 2 and celulas[1]:
            contagem[celulas[1].capitalize()] = contagem.get(celulas[1].capitalize(), 0) + 1
    return {"ano": int(ano.group(1)) if ano else dt.date.today().year, "total": sum(contagem.values()),
            "porGrupo": sorted(contagem.items(), key=lambda x: (-x[1], x[0]))}


_ROTULOS_PRESENCA = (
    ("Total de sessões deliberativas com Ordem do Dia iniciada", "sessoesOD"),
    ("Total de ausências não justificadas em sessões deliberativas com Ordem do Dia", "ausenciasOD"),
    ("Total de dias com sessões deliberativas realizadas", "dias"),
    ("Total de dias com presença nas sessões deliberativas", "presentes"),
    ("Total de dias com ausências justificadas", "justificadas"),
    ("Total de dias com ausências não justificadas", "naoJustificadas"),
)


def ler_verba_ano(pagina: str) -> list[list] | None:
    """Verba de gabinete mês a mês de um ano ([mês, disponível, gasto]) da página 'verba-gabinete?ano='. None sem tabela."""
    m = re.search(r"<table.*?<tbody>(.*?)</tbody>", pagina, re.S)
    if not m:
        return None
    meses = []
    for tr in re.findall(r"<tr>(.*?)</tr>", m.group(1), re.S):
        c = [_texto_html(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(c) >= 3 and c[0].isdigit() and comum.valor_br(c[2]) is not None:
            meses.append([int(c[0]), comum.valor_br(c[1]), comum.valor_br(c[2])])
    return meses or None


def ler_presenca_plenario(pagina: str) -> dict | None:
    """Totais do ano na página 'presenca-plenario/<ano>': sessões com Ordem do Dia, ausências e dias de presença,
    ausência justificada e não justificada. None se a página não traz os totais."""
    resultado: dict = {}
    for tr in re.findall(r"<tr>(.*?)</tr>", pagina, re.S):
        c = [_texto_html(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(c) >= 2 and c[1].isdigit():
            for rotulo, chave in _ROTULOS_PRESENCA:
                if c[0].startswith(rotulo):
                    resultado[chave] = int(c[1])
    return resultado if len(resultado) == len(_ROTULOS_PRESENCA) else None


def ler_presenca_comissoes(pagina: str) -> dict | None:
    """Totais do ano na página 'presenca-comissoes/<ano>', que traz uma linha por dia com um <div> por reunião: o vínculo do
    deputado com a comissão e a frequência. `titular` são as reuniões como membro titular (presentes + justificadas +
    naoJustificadas + escusas); `outras`, as presenças como suplente ou não membro. {} sem reuniões; None se o layout mudou."""
    tabela = re.search(r"<table[^>]*>(.*?)</table>", pagina, re.S)
    if not tabela or "Tipo de Reuni" not in tabela.group(1):
        return None
    chaves = {"Presença": "presentes", "Ausência justificada": "justificadas", "Ausência não justificada": "naoJustificadas", "Escusa": "escusas"}
    total = dict.fromkeys(("titular", *chaves.values(), "outras"), 0)
    linhas = reunioes = 0
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tabela.group(1), re.S):
        c = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if not c:
            continue
        linhas += 1
        if len(c) != 4:
            return None
        vinculos, frequencias = ([_texto_html(x) for x in re.findall(r"<div[^>]*>(.*?)</div>", c[i], re.S)] for i in (1, 3))
        if not vinculos or len(vinculos) != len(frequencias):
            return None
        for vinculo, frequencia in zip(vinculos, frequencias, strict=True):
            if vinculo.startswith("Titular - ") and frequencia in chaves:
                total["titular"] += 1
                total[chaves[frequencia]] += 1
                reunioes += 1
            elif frequencia == "Presença":
                total["outras"] += 1
                reunioes += 1
    if linhas and not reunioes:
        return None
    return total if linhas else {}


def coletar_recursos_camara() -> None:
    """Benefícios (imóvel funcional, auxílio-moradia, viagens, passaporte diplomático), pessoal e verba de gabinete de cada
    deputado, e a frequência dele no plenário e nas comissões, raspados da página dele no portal da Câmara (não estão na
    API). Fica em dados/camara_recursos.json (não vai para o git; o Actions o guarda em cache). Fonte opcional: uma página que falha mantém o que já estava guardado."""
    ids = ler(DADOS / "deputados.json", [])
    if not ids:
        raise RuntimeError("lista de deputados vazia; recursos não coletados")
    arquivo = DADOS / "camara_recursos.json"
    recursos = ler(arquivo, {}).get("recursos", {})

    hoje = dt.date.today()
    primeiro = hoje.year - (hoje.year - 2023) % 4  # primeiro ano da legislatura atual
    anos_antigos = list(range(primeiro, hoje.year))

    def pagina(url: str) -> str:
        r = S.get(url, headers={"Accept": "text/html"}, timeout=60)
        r.raise_for_status()
        return r.text

    def buscar(did) -> tuple[str, dict | None]:
        item = ler_recursos_camara(pagina(f"{PORTAL_CAMARA}/{did}"))
        if not item:
            return str(did), None
        antes = recursos.get(str(did), {})
        # anos encerrados só são lidos uma vez; {} marca "página lida, sem dados"
        verba = {a: v for a, v in antes.get("verbaAnos", {}).items() if int(a) in anos_antigos}
        presenca = {a: v for a, v in antes.get("presenca", {}).items() if int(a) in anos_antigos}
        def pessoal(t):
            if (p := ler_pessoal_gabinete(t)):
                item["pessoal"] = p

        etapas = [("pessoal-gabinete", pessoal)]
        etapas += [(f"verba-gabinete?ano={a}", lambda t, a=a: verba.__setitem__(str(a), ler_verba_ano(t) or []))
                   for a in anos_antigos if str(a) not in verba]
        etapas += [(f"presenca-plenario/{a}", lambda t, a=a: presenca.__setitem__(str(a), ler_presenca_plenario(t) or {}))
                   for a in anos_antigos if str(a) not in presenca]
        etapas.append((f"presenca-plenario/{hoje.year}", lambda t: presenca.__setitem__(str(hoje.year), ler_presenca_plenario(t) or {})))
        comissoes = {a: v for a, v in antes.get("presencaComissoes", {}).items() if int(a) in anos_antigos or int(a) == hoje.year}

        def frequencia(texto, ano):
            if (lido := ler_presenca_comissoes(texto)) is None:
                raise ValueError("página sem a tabela de frequência esperada")
            comissoes[str(ano)] = lido

        etapas += [(f"presenca-comissoes/{a}", lambda t, a=a: frequencia(t, a))
                   for a in [*(a for a in anos_antigos if str(a) not in comissoes), hoje.year]]
        for caminho, aplicar in etapas:
            try:
                aplicar(pagina(f"{PORTAL_CAMARA}/{did}/{caminho}"))
            except Exception as e:  # complemento do complemento: mantém o que já tinha
                avisar(f"{caminho} do deputado {did} (portal): {e}")
        item["verbaAnos"], item["presenca"], item["presencaComissoes"] = verba, presenca, comissoes
        return str(did), item

    falhas = sem_bloco = 0
    with ThreadPoolExecutor(TRABALHADORES_PORTAL) as ex:
        for f in as_completed([ex.submit(buscar, d) for d in ids]):
            try:
                did, item = f.result()
            except Exception as e:
                falhas += 1
                if falhas <= 5:
                    avisar(f"recursos de deputado (portal): {e}")
                continue
            if item:
                recursos[did] = item
            else:
                sem_bloco += 1
    if sem_bloco:
        avisar(f"recursos de deputado: {sem_bloco} páginas sem o bloco 'Recursos' (o layout do portal mudou?)")
    if recursos:
        salvar(arquivo, {"recursos": recursos})
    print(f"Recursos de {len(recursos)} deputados (portal), sem bloco: {sem_bloco}, falhas: {falhas}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--limite", type=int, help="coletar só os N primeiros deputados (teste)")
    p.add_argument("--dias", type=int, default=90, help="dias de votações na primeira coleta")
    p.add_argument("--so", choices=["deputados", "votacoes", "proposicoes", "senado"], help="coletar só uma parte")
    a = p.parse_args()
    if a.so in (None, "deputados"):
        coletar_deputados(a.limite)
        try:
            coletar_recursos_camara()
        except Exception as e:  # raspagem: complemento opcional, não derruba a coleta
            avisar(f"recursos de deputado (portal): {e}")
    if a.so in (None, "votacoes"):
        coletar_votacoes(a.dias)
    if a.so in (None, "proposicoes"):
        try:
            coletar_detalhes_proposicoes()
        except Exception as e:  # os detalhes são um complemento: não derrubam a coleta
            avisar(f"detalhes das proposições: {e}")
        try:
            coletar_autores_proposicoes()
        except Exception as e:
            avisar(f"autores das proposições: {e}")
        try:
            coletar_partidos_ex_deputados()
        except Exception as e:
            avisar(f"partido de ex-deputados: {e}")
        try:
            coletar_tramitacoes_proposicoes()
        except Exception as e:
            avisar(f"tramitações das proposições: {e}")
        for etapa in (coletar_temas_proposicoes, coletar_orgaos_deputados, coletar_orientacoes,
                      coletar_blocos, coletar_votacoes_proposicoes, coletar_presenca_eventos):  # complementos: cada um falha sozinho
            try:
                etapa()
            except Exception as e:
                avisar(f"{etapa.__name__}: {e}")
    if a.so in (None, "senado"):
        try:
            coletar_senado()
        except Exception as e:
            avisar(f"senado: {e}")
        for etapa in (coletar_votacoes_senado, coletar_orientacoes_senado, coletar_autorias_senado, coletar_processos_senado, coletar_ceaps_senado, coletar_recursos_senado, coletar_aposentados_senado, coletar_ficha_senado, coletar_atividade_senado):  # complementos: cada um falha sozinho
            try:
                etapa()
            except Exception as e:
                avisar(f"{etapa.__name__}: {e}")
    salvar(DADOS / "meta.json", {
        "atualizadoEm": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "fonte": "API de Dados Abertos da Câmara dos Deputados",
        "fonteUrl": "https://dadosabertos.camara.leg.br",
    })


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::error::Coleta interrompida: {str(e)[:900]}")
        raise
    if AVISOS:
        print(f"Concluído com {len(AVISOS)} avisos.")
