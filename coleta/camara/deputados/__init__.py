"""Deputados federais: ficha, cota parlamentar, recursos do portal, órgãos, blocos e presença em eventos (API de Dados Abertos e portal da Câmara).

Porte da parte de deputados de `scripts/coletar_congresso.py`. Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma):

- `deputados`: lista (`/deputados`), cota do ano pelo CSV anual (cai na API por deputado se o CSV não servir), ficha de cada deputado
  (`/deputados/{id}`, frentes e complementos da ficha). Grava `Parlamentar` (a ficha; o que não tem campo vai em `detalhes`, com os nomes
  de chave do arquivo antigo) e `Despesa` (`tipo="cota"`, um registro por item da cota do ano; o ano é trocado inteiro, mas os deputados
  que ficaram para a próxima execução mantêm os deles). `detalhes["naLista"]` marca quem estava em `deputados.json`.
  Complementos (profissões, ocupações, mandatos fora da Câmara, histórico, discursos, eventos): cada deputado é relido a cada `1 + id % 7`
  dias; discursos e eventos pedem só o que tem menos de `JANELA_INCREMENTAL` dias, o resto vira contagem guardada, e a cada
  `RENOVAR_COMPLETA_DIAS` dias a legislatura inteira é relida (`leituraIncremental` na ficha guarda corte, `completaEm` e contagens).
  O prazo do passo é `PRAZO_DEPUTADOS_MIN`: passado, o que falta fica com a ficha anterior.
- `recursos`: página do deputado no portal (benefícios, pessoal e verba de gabinete, frequência em plenário e comissões): `RecursosDeputado`.
  Anos encerrados da legislatura só são lidos uma vez; o ano corrente é relido sempre. Página que falha mantém o que havia.
- `orgaos`: `orgaosDeputados-L57.json` -> `OrgaoDeputado` (o arquivo é refeito inteiro).
- `blocos`: `/blocos` e `/blocos/{id}/partidos` -> `Bloco` (refeito) e `BlocosHistorico` (um registro por mudança de composição).
- `presenca-eventos`: eventos e presença do ano (`eventos-{ano}.json`, `eventosPresencaDeputados-{ano}.json`, ~30 MB) -> `Presenca` por
  deputado e ano (`sessoes`; `comissoes` e `outros` em `detalhes`) e um por ano com `sessoesDeliberativas`. Ano anterior ao corrente já
  gravado não é baixado de novo.

As proposições do deputado (`proposicoes` da ficha antiga) são do coletor camara-proposicoes; `legado.exportar` as devolve de lá.
"""

import csv
import html
import io
import json
import os
import re
import time
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, date, datetime, timedelta

from coleta.base import PrazoEsgotado
from coleta.base import Coletor as Base
from coleta.camara.deputados import portal
from coleta.camara.deputados.registros import (
    API, ARQUIVOS_CAMARA, CHAVE, COTA_CSV, F_BLOCOS, F_COTA, F_DEPUTADO, F_ORGAOS, F_PRESENCA, F_RECURSOS, INICIO_LEGISLATURA, LEGISLATURA,
    PORTAL, Bloco, BlocosHistorico, OrgaoDeputado, RecursosDeputado, email, fornecedor, id_despesa)
from nucleo import normalizar
from nucleo.esquemas import Despesa, Parlamentar, Presenca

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
PRAZO_DEPUTADOS_MIN = int(os.environ.get("CAMARA_PRAZO_DEPUTADOS_MIN", "45"))  # passado o prazo, a coleta de deputados guarda o que leu e segue
TRABALHADORES = int(os.environ.get("CAMARA_TRABALHADORES", "10"))  # requisições em paralelo; seja gentil com a API pública
TRABALHADORES_PORTAL = 3  # o portal é HTML, não API: ritmo menor


class Adiado(Exception):
    """O prazo do passo de deputados acabou antes de este deputado começar: fica a ficha da execução anterior."""


def _dia(texto: str | None) -> str | None:
    return (texto or "")[:10] or None


def palavras_tema(sumario: str | None) -> list[str]:
    """Palavras com 5+ letras do sumário de um discurso, em minúsculas e sem as vazias."""
    texto = html.unescape(sumario or "").lower()
    return [p for p in re.findall(r"[a-zà-ú]{5,}", texto) if p not in PALAVRAS_VAZIAS]


def tipo_evento(descricao_tipo: str | None) -> str:
    """Classe do evento da Câmara para a presença: sessoes (Sessão Deliberativa do Plenário), comissoes (reuniões e
    audiências, que são das comissões) ou outros (sessões solenes, seminários, visitas...)."""
    t = (descricao_tipo or "").strip()
    if t == "Sessão Deliberativa":
        return "sessoes"
    if t.startswith(("Reunião", "Audiência")):
        return "comissoes"
    return "outros"


class Coletor(Base):
    CHAVE = CHAVE
    RENOVAR_COMPLETA_DIAS = RENOVAR_COMPLETA_DIAS
    LIMITE: int | None = int(os.environ.get("CAMARA_LIMITE", "0")) or None   # só os N primeiros deputados (teste rápido)
    CONTRATOS = [
        {"nome": "camara_deputados", "fonte": f"{API}/deputados", "buscar": None,
         "usados": ["dados[].id", "dados[].nome", "dados[].siglaPartido", "dados[].siglaUf", "dados[].urlFoto", "dados[].email", "links[].rel", "links[].href"]},
        {"nome": "camara_deputado", "fonte": f"{API}/deputados/{{id}}", "buscar": None,
         "usados": ["dados.nomeCivil", "dados.dataNascimento", "dados.municipioNascimento", "dados.ufNascimento", "dados.escolaridade", "dados.redeSocial",
                    "dados.ultimoStatus", "dados.ultimoStatus.nomeEleitoral", "dados.ultimoStatus.siglaPartido", "dados.ultimoStatus.siglaUf",
                    "dados.ultimoStatus.urlFoto", "dados.ultimoStatus.email", "dados.ultimoStatus.situacao", "dados.ultimoStatus.condicaoEleitoral",
                    "dados.ultimoStatus.gabinete"]},
        {"nome": "camara_profissoes", "fonte": f"{API}/deputados/{{id}}/profissoes", "buscar": None, "usados": ["dados[].titulo", "dados[].dataHora"]},
        {"nome": "camara_ocupacoes", "fonte": f"{API}/deputados/{{id}}/ocupacoes", "buscar": None,
         "usados": ["dados[].titulo", "dados[].entidade", "dados[].entidadeUF", "dados[].anoInicio", "dados[].anoFim"]},
        {"nome": "camara_mandatos_externos", "fonte": f"{API}/deputados/{{id}}/mandatosExternos", "buscar": None,
         "usados": ["dados[].cargo", "dados[].siglaUf", "dados[].municipio", "dados[].anoInicio", "dados[].anoFim", "dados[].siglaPartidoEleicao"]},
        {"nome": "camara_historico", "fonte": f"{API}/deputados/{{id}}/historico", "buscar": None,
         "usados": ["dados[].idLegislatura", "dados[].dataHora", "dados[].siglaPartido", "dados[].situacao", "dados[].condicaoEleitoral", "dados[].descricaoStatus"]},
        {"nome": "camara_discursos", "fonte": f"{API}/deputados/{{id}}/discursos", "buscar": None,
         "usados": ["dados[].dataHoraInicio", "dados[].tipoDiscurso", "dados[].sumario", "dados[].urlTexto", "dados[].urlVideo", "dados[].urlAudio",
                    "dados[].faseEvento.titulo"]},
        {"nome": "camara_eventos", "fonte": f"{API}/deputados/{{id}}/eventos", "buscar": None,
         "usados": ["dados[].id", "dados[].dataHoraInicio", "dados[].descricao", "dados[].descricaoTipo", "dados[].orgaos[].sigla"]},
        {"nome": "camara_despesas", "fonte": f"{API}/deputados/{{id}}/despesas", "buscar": None,
         "usados": ["dados[].mes", "dados[].tipoDespesa", "dados[].valorLiquido", "dados[].nomeFornecedor", "dados[].dataDocumento", "dados[].urlDocumento"]},
        {"nome": "camara_portal_comissoes", "fonte": f"{PORTAL}/{{id}}/presenca-comissoes/{{ano}}", "buscar": None, "usados": [], "html": portal.conferir_comissoes},
        {"nome": "camara_portal_verba_ano", "fonte": f"{PORTAL}/{{id}}/verba-gabinete?ano={{ano}}", "buscar": None, "usados": [], "html": portal.conferir_verba},
        {"nome": "camara_portal_presenca", "fonte": f"{PORTAL}/{{id}}/presenca-plenario/{{ano}}", "buscar": None, "usados": [], "html": portal.conferir_presenca},
        {"nome": "camara_portal_pessoal", "fonte": f"{PORTAL}/{{id}}/pessoal-gabinete", "buscar": None, "usados": [], "html": portal.conferir_pessoal},
        {"nome": "camara_portal_recursos", "fonte": f"{PORTAL}/{{id}}", "buscar": None, "usados": [], "html": portal.conferir_recursos},
    ]

    def etapas(self):
        return [("deputados", self.deputados), ("recursos", self.recursos), ("orgaos", self.orgaos), ("blocos", self.blocos),
                ("presenca-eventos", self.presenca_eventos)]

    # ------------------------------------------------------------------ rede

    def api(self, caminho: str, **params) -> dict:
        url = caminho if caminho.startswith("http") else f"{API}{caminho}"
        return self.json(url, params=params or None, timeout=60)

    def api_todos(self, caminho: str, **params) -> list:
        """Segue a paginação (links rel=next) e junta todos os itens."""
        params.setdefault("itens", 100)
        resp = self.api(caminho, **params)
        itens = list(resp.get("dados", []))
        while True:
            prox = next((lin["href"] for lin in resp.get("links", []) if lin.get("rel") == "next"), None)
            if not prox:
                break
            resp = self.api(prox)
            itens.extend(resp.get("dados", []))
        return itens

    def arquivo(self, caminho: str) -> list:
        """Arquivo em lote da Câmara (https://dadosabertos.camara.leg.br/arquivos/...): a lista `dados` do JSON."""
        return self.json(f"{ARQUIVOS_CAMARA}/{caminho}", timeout=300).get("dados", [])

    def pagina(self, url: str) -> str:
        return self.get(url, headers={"Accept": "text/html"}, timeout=60).text

    # ------------------------------------------------------------------ deputados

    def cota_csv(self, ano: int) -> dict[int, list]:
        """Cota parlamentar do ano de todos os deputados num arquivo só (~4 MB zipado), com o CNPJ/CPF do fornecedor.
        Devolve {id do deputado: despesas, da mais recente para a mais antiga}."""
        zf = zipfile.ZipFile(io.BytesIO(self.baixar(COTA_CSV.format(ano=ano), timeout=180)))
        texto = zf.read(zf.namelist()[0]).decode("utf-8-sig")
        por_dep: dict[int, list] = {}
        for lin in csv.DictReader(io.StringIO(texto), delimiter=";"):
            # ideCadastro é o id do deputado na API; nuDeputadoId é outra numeração. Vem vazio nas lideranças.
            if not lin.get("ideCadastro", "").isdigit() or lin.get("numAno") != str(ano):
                continue
            por_dep.setdefault(int(lin["ideCadastro"]), []).append({
                "mes": int(lin["numMes"]) if lin.get("numMes", "").isdigit() else None,
                "tipo": lin.get("txtDescricao"), "valor": float(lin["vlrLiquido"] or 0),
                **fornecedor(lin.get("txtFornecedor"), lin.get("txtCNPJCPF")),
                "data": normalizar.data_iso(lin.get("datEmissao")), "documento": lin.get("urlDocumento") or None,
            })
        for lista in por_dep.values():
            lista.sort(key=lambda i: i["data"] or "", reverse=True)
        return por_dep

    def complementos(self, dep: dict, anterior: dict) -> dict:
        """Profissões, ocupações anteriores, mandatos fora da Câmara, histórico de partido/situação na legislatura e últimos discursos.
        Cada bloco falha sozinho (mantém o que já havia). Só relê quando o anterior tem mais de 1 + id % 7 dias
        (cada deputado em um dia, para espalhar as chamadas); `complementosEm` guarda a data da última leitura."""
        did, hoje = dep["id"], self.hoje
        em = anterior.get("complementosEm")
        if em and (hoje - date.fromisoformat(em)).days < 1 + did % 7:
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
                               and (hoje - date.fromisoformat(completa_em)).days < self.RENOVAR_COMPLETA_DIAS)
            desde = est["corte"] if incremental else INICIO_LEGISLATURA
            lista = self.api_todos(f"/deputados/{did}/{recurso}", ordem="DESC", ordenarPor="dataHoraInicio", dataInicio=desde)
            if incremental:  # não depende de a API tratar dataInicio como inclusivo: o que é anterior ao corte já está na contagem
                lista = [x for x in lista if _data(x) >= desde]
            corte = max((hoje - timedelta(days=JANELA_INCREMENTAL)).isoformat(), desde if incremental else "")
            return lista, (est if incremental else {}), corte

        def guardar(recurso, est, corte, base):
            inc[recurso] = {"corte": corte, "completaEm": est.get("completaEm") or hoje.isoformat(), "base": base}

        def profissoes():
            return [{"titulo": x["titulo"].strip(), "desde": _dia(x.get("dataHora"))}
                    for x in self.api(f"/deputados/{did}/profissoes").get("dados", []) if (x.get("titulo") or "").strip()]

        def ocupacoes():
            return [{"titulo": x["titulo"].strip(), "entidade": (x.get("entidade") or "").strip() or None,
                     "uf": x.get("entidadeUF") or None, "inicio": x.get("anoInicio"), "fim": x.get("anoFim")}
                    for x in self.api(f"/deputados/{did}/ocupacoes").get("dados", []) if (x.get("titulo") or "").strip()]

        def mandatos_externos():
            return [{"cargo": x.get("cargo"), "uf": x.get("siglaUf"), "municipio": x.get("municipio") or None,
                     "inicio": x.get("anoInicio"), "fim": x.get("anoFim"), "partido": x.get("siglaPartidoEleicao")}
                    for x in self.api(f"/deputados/{did}/mandatosExternos").get("dados", [])]

        def historico():
            return [{"data": _dia(x.get("dataHora")), "partido": (x.get("siglaPartido") or "").strip() or None,
                     "situacao": x.get("situacao"), "condicao": x.get("condicaoEleitoral"),
                     "descricao": (x.get("descricaoStatus") or "").strip() or None}
                    for x in self.api(f"/deputados/{did}/historico").get("dados", []) if x.get("idLegislatura") == LEGISLATURA]

        def discursos():
            r = self.api(f"/deputados/{did}/discursos", itens=DISCURSOS_RECENTES, ordem="DESC", ordenarPor="dataHoraInicio",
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
                tema = set(palavras_tema(x.get("sumario")))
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
        for nome, f in zip(BLOCOS_COMPLEMENTO, (profissoes, ocupacoes, mandatos_externos, historico, discursos, discursos_resumo, eventos), strict=True):
            try:
                saida[nome] = f()
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001 - complemento da ficha: sem ele o perfil só não mostra o bloco
                self.avisar(f"{nome} de {dep.get('nome')}: {e}")
                falhou += 1
                if nome in anterior:
                    saida[nome] = anterior[nome]
        saida["leituraIncremental"] = inc
        if falhou == 0:
            saida["complementosEm"] = hoje.isoformat()
        elif "complementosEm" in anterior:
            saida["complementosEm"] = anterior["complementosEm"]
        return saida

    def despesas_da_cota(self, did: int, ano: int, itens: list[dict]) -> list[Despesa]:
        repetidas: Counter = Counter()
        saida = []
        for ordem, item in enumerate(itens):
            repeticao = repetidas[json.dumps(item, sort_keys=True, default=str)]
            repetidas[json.dumps(item, sort_keys=True, default=str)] += 1
            saida.append(Despesa(
                fonte_id=F_COTA, id_fonte=id_despesa(did, ano, item, repeticao), url=item.get("documento") or COTA_CSV.format(ano=ano),
                casa="camara", tipo="cota", parlamentar=str(did), ano=ano, mes=item.get("mes"), data=item.get("data"), valor=item.get("valor"),
                categoria=item.get("tipo"), fornecedor=item.get("fornecedor"), documento=item.get("cnpj"),
                detalhes={"documento": item.get("documento"), "ordem": ordem}))
        return saida

    def ficha(self, dep: dict, ano: int, cota: dict[int, list] | None, anterior: dict, limite_em: float) -> tuple[Parlamentar, list[Despesa]]:
        if time.monotonic() > limite_em:
            raise Adiado
        did = dep["id"]
        detalhe = self.api(f"/deputados/{did}").get("dados") or {}

        if cota is not None:
            itens_cota = cota.get(did, [])
        else:
            try:
                despesas = self.api_todos(f"/deputados/{did}/despesas", ano=ano, ordem="DESC", ordenarPor="dataDocumento")
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"despesas de {dep.get('nome')}: {e}")
                despesas = []
            itens_cota = [{"mes": d.get("mes"), "tipo": d.get("tipoDespesa"), "valor": d.get("valorLiquido") or 0,
                           **fornecedor(d.get("nomeFornecedor"), d.get("cnpjCpfFornecedor")),
                           "data": normalizar.data_iso(d.get("dataDocumento")), "documento": d.get("urlDocumento")} for d in despesas]

        frentes = None
        try:
            frentes = [{"id": f["id"], "titulo": (f.get("titulo") or "").strip()}
                       for f in self.api(f"/deputados/{did}/frentes").get("dados", []) if f.get("idLegislatura") == LEGISLATURA]
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001 - a frente é complemento: sem ela o perfil só não mostra o bloco
            self.avisar(f"frentes de {dep.get('nome')}: {e}")

        complementos = self.complementos(dep, anterior)
        status = detalhe.get("ultimoStatus", {}) or {}
        parlamentar = Parlamentar(
            fonte_id=F_DEPUTADO, id_fonte=str(did), url=f"{PORTAL}/{did}", casa="camara", legislatura=str(LEGISLATURA),
            nome=status.get("nomeEleitoral") or dep.get("nome") or "", nome_civil=detalhe.get("nomeCivil"),
            partido=status.get("siglaPartido") or dep.get("siglaPartido"), uf=status.get("siglaUf") or dep.get("siglaUf"),
            foto=status.get("urlFoto") or dep.get("urlFoto"), email=email(status.get("email") or dep.get("email")),
            situacao=status.get("situacao"), nascimento=detalhe.get("dataNascimento"),
            detalhes={
                "condicaoEleitoral": status.get("condicaoEleitoral"),
                "gabinete": {k: v for k, v in (status.get("gabinete") or {}).items() if k in ("predio", "sala", "andar", "telefone", "email") and v},
                "municipioNascimento": detalhe.get("municipioNascimento"), "ufNascimento": detalhe.get("ufNascimento"),
                "escolaridade": detalhe.get("escolaridade"), "redesSociais": detalhe.get("redeSocial") or [],
                **({"frentes": frentes} if frentes is not None else {}),
                **complementos,
                "coletadoEm": datetime.now(UTC).isoformat(timespec="seconds"),
                "despesasAno": ano, "naLista": True,
            })
        return parlamentar, self.despesas_da_cota(did, ano, itens_cota)

    def deputados(self) -> None:
        ano = self.hoje.year
        lista = self.api_todos("/deputados", ordem="ASC", ordenarPor="nome")
        if self.LIMITE:
            lista = lista[:self.LIMITE]
        cota = None
        try:
            cota = self.cota_csv(ano) or None
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001 - sem o CSV, a cota vem da API, deputado a deputado
            self.avisar(f"cota pelo CSV anual: {e}")
        if cota and not cota.keys() & {d["id"] for d in lista}:  # o arquivo mudou de coluna ou de numeração
            self.avisar("cota pelo CSV anual: nenhuma despesa ligada a deputado em exercício; usando a API")
            cota = None
        anteriores = {int(d["id_fonte"]): d.get("detalhes") or {} for d in self.armazem.ler(CHAVE, "parlamentar")}
        fichas: dict[int, tuple[Parlamentar, list[Despesa]]] = {}
        mantidos: set[int] = set()
        falhas = adiados = 0
        prazo = False
        limite_em = time.monotonic() + PRAZO_DEPUTADOS_MIN * 60
        try:
            with ThreadPoolExecutor(TRABALHADORES) as ex:
                futuros = {ex.submit(self.ficha, d, ano, cota, anteriores.get(d["id"], {}), limite_em): d for d in lista}
                for f in as_completed(futuros):
                    dep = futuros[f]
                    try:
                        fichas[dep["id"]] = f.result()
                    except (Adiado, PrazoEsgotado) as e:  # prazo esgotado: fica a ficha da execução anterior, se houver
                        adiados += 1
                        prazo = prazo or isinstance(e, PrazoEsgotado)
                        if dep["id"] in anteriores:
                            mantidos.add(dep["id"])
                        else:
                            falhas += 1
                    except Exception as e:  # noqa: BLE001 - um deputado com erro não derruba a coleta
                        falhas += 1
                        self.avisar(f"deputado {dep.get('nome')} ({dep['id']}): {e}")
        finally:
            muitas_falhas = bool(lista) and falhas > len(lista) * 0.2
            self.gravar_deputados(ano, fichas, mantidos, manter_lista=muitas_falhas)
        if adiados:
            self.avisar(f"prazo de {PRAZO_DEPUTADOS_MIN} min esgotado: {adiados} deputados ficam para a próxima execução")
        if self.completa:
            self.marcar_completa()
        if muitas_falhas:
            raise RuntimeError("Muitas falhas ao coletar deputados; abortando para não publicar dados incompletos.")
        if prazo:
            raise PrazoEsgotado("prazo de coleta esgotado")

    def gravar_deputados(self, ano: int, fichas: dict, mantidos: set[int], manter_lista: bool = False) -> None:
        """Troca as fichas lidas, mantém as dos adiados e tira `naLista` de quem não está mais na lista; a cota do ano é refeita só
        para os deputados lidos. `manter_lista` (muitas falhas): ninguém sai da lista, para a incompleta não substituir a anterior."""
        na_lista = set(fichas) | mantidos
        parlamentares = [p for p, _ in fichas.values()]
        for d in self.armazem.ler(CHAVE, "parlamentar"):
            did = int(d["id_fonte"])
            if did in fichas:
                continue
            det = dict(d.get("detalhes") or {})
            if did in na_lista or (manter_lista and det.get("naLista")):
                det["naLista"] = True
            else:
                det.pop("naLista", None)
            parlamentares.append(Parlamentar.model_validate({**d, "detalhes": det}))
        if parlamentares:
            self.substituir("parlamentar", None, parlamentares)
        if fichas:
            lidos = {str(d) for d in fichas}
            despesas = [Despesa.model_validate(d) for d in self.armazem.ler(CHAVE, "despesa", ano) if d.get("parlamentar") not in lidos]
            despesas += [x for _, itens in fichas.values() for x in itens]
            self.substituir("despesa", ano, despesas)

    # ------------------------------------------------------------------ recursos do portal

    def recursos(self) -> None:
        """Benefícios, pessoal e verba de gabinete de cada deputado e a frequência dele no plenário e nas comissões, raspados da página
        dele no portal da Câmara (não estão na API). Fonte opcional: uma página que falha mantém o que já estava guardado."""
        ids = sorted(int(d["id_fonte"]) for d in self.armazem.ler(CHAVE, "parlamentar") if (d.get("detalhes") or {}).get("naLista"))
        if not ids:
            raise RuntimeError("lista de deputados vazia; recursos não coletados")
        recursos = {d["parlamentar"]: d["recursos"] for d in self.armazem.ler(CHAVE, "recursos_deputado")}
        hoje = self.hoje
        primeiro = hoje.year - (hoje.year - 2023) % 4  # primeiro ano da legislatura atual
        anos_antigos = list(range(primeiro, hoje.year))

        def buscar(did) -> tuple[str, dict | None]:
            item = portal.ler_recursos_camara(self.pagina(f"{PORTAL}/{did}"), hoje)
            if not item:
                return str(did), None
            antes = recursos.get(str(did), {})
            # anos encerrados só são lidos uma vez; {} marca "página lida, sem dados"
            verba = {a: v for a, v in antes.get("verbaAnos", {}).items() if int(a) in anos_antigos}
            presenca = {a: v for a, v in antes.get("presenca", {}).items() if int(a) in anos_antigos}
            comissoes = {a: v for a, v in antes.get("presencaComissoes", {}).items() if int(a) in anos_antigos or int(a) == hoje.year}

            def pessoal(t):
                if (p := portal.ler_pessoal_gabinete(t, hoje)):
                    item["pessoal"] = p

            def frequencia(texto, a):
                if (lido := portal.ler_presenca_comissoes(texto)) is None:
                    raise ValueError("página sem a tabela de frequência esperada")
                comissoes[str(a)] = lido

            paginas = [("pessoal-gabinete", pessoal)]
            paginas += [(f"verba-gabinete?ano={a}", lambda t, a=a: verba.__setitem__(str(a), portal.ler_verba_ano(t) or []))
                        for a in anos_antigos if str(a) not in verba]
            paginas += [(f"presenca-plenario/{a}", lambda t, a=a: presenca.__setitem__(str(a), portal.ler_presenca_plenario(t) or {}))
                        for a in anos_antigos if str(a) not in presenca]
            paginas.append((f"presenca-plenario/{hoje.year}", lambda t: presenca.__setitem__(str(hoje.year), portal.ler_presenca_plenario(t) or {})))
            paginas += [(f"presenca-comissoes/{a}", lambda t, a=a: frequencia(t, a))
                        for a in [*(a for a in anos_antigos if str(a) not in comissoes), hoje.year]]
            for caminho, aplicar in paginas:
                try:
                    aplicar(self.pagina(f"{PORTAL}/{did}/{caminho}"))
                except PrazoEsgotado:
                    raise
                except Exception as e:  # noqa: BLE001 - complemento do complemento: mantém o que já tinha
                    self.avisar(f"{caminho} do deputado {did} (portal): {e}")
            item["verbaAnos"], item["presenca"], item["presencaComissoes"] = verba, presenca, comissoes
            return str(did), item

        falhas = sem_bloco = 0
        lidos: dict[str, dict] = {}
        prazo = False
        with ThreadPoolExecutor(TRABALHADORES_PORTAL) as ex:
            for f in as_completed([ex.submit(buscar, d) for d in ids]):
                try:
                    did, item = f.result()
                except PrazoEsgotado:
                    prazo = True
                    continue
                except Exception as e:  # noqa: BLE001
                    falhas += 1
                    if falhas <= 5:
                        self.avisar(f"recursos de deputado (portal): {e}")
                    continue
                if item:
                    lidos[did] = item
                else:
                    sem_bloco += 1
        if lidos:
            self.gravar(RecursosDeputado(fonte_id=F_RECURSOS, id_fonte=did, url=f"{PORTAL}/{did}", parlamentar=did, recursos=item)
                        for did, item in lidos.items())
        if sem_bloco:
            self.avisar(f"recursos de deputado: {sem_bloco} páginas sem o bloco 'Recursos' (o layout do portal mudou?)")
        if prazo:
            raise PrazoEsgotado("prazo de coleta esgotado")

    # ------------------------------------------------------------------ órgãos, blocos e presença

    def orgaos(self) -> None:
        """Comissões e outros órgãos de cada deputado na legislatura, do arquivo orgaosDeputados-L57.json."""
        arquivo = f"orgaosDeputados/json/orgaosDeputados-L{LEGISLATURA}.json"
        url = f"{ARQUIVOS_CAMARA}/{arquivo}"
        vistos: Counter = Counter()
        registros: list[OrgaoDeputado] = []
        ordens: Counter = Counter()
        for lin in self.arquivo(arquivo):
            m = re.search(r"/deputados/(\d+)$", lin.get("uriDeputado") or "")
            if not m or not lin.get("siglaOrgao"):
                continue
            did = m.group(1)
            base = f"{did}|{lin['siglaOrgao']}|{lin.get('cargo') or ''}|{lin.get('dataInicio') or ''}"
            registros.append(OrgaoDeputado(
                fonte_id=F_ORGAOS, id_fonte=f"{base}|{vistos[base]}", url=url, parlamentar=did, sigla=lin["siglaOrgao"],
                nome=(lin.get("nomePublicacaoOrgao") or lin.get("nomeOrgao") or "").strip(), cargo=lin.get("cargo") or None,
                inicio=lin.get("dataInicio") or None, fim=lin.get("dataFim") or None, detalhes={"ordem": ordens[did]}))
            vistos[base] += 1
            ordens[did] += 1
        if registros:
            self.substituir("orgao_deputado", None, registros)

    def blocos(self) -> None:
        """Blocos partidários e federações da legislatura com os partidos de cada um (/blocos e /blocos/{id}/partidos): serve para ligar
        o nome truncado do bloco em votacoesOrientacoes ("Bl UniPpPsd...") aos partidos. Se a API falhar, o anterior fica."""
        url = f"{API}/blocos?idLegislatura={LEGISLATURA}"
        blocos = []
        for b in self.api_todos("/blocos", idLegislatura=LEGISLATURA):
            partidos = self.api(f"/blocos/{b['id']}/partidos").get("dados", [])
            blocos.append({"nome": b["nome"], "federacao": bool(b.get("federacao")), "partidos": [p["sigla"] for p in partidos]})
        if not blocos:
            return
        nomes: Counter = Counter()
        registros = []
        for i, b in enumerate(blocos):
            id_fonte = b["nome"] if not nomes[b["nome"]] else f"{b['nome']}|{nomes[b['nome']]}"
            nomes[b["nome"]] += 1
            registros.append(Bloco(fonte_id=F_BLOCOS, id_fonte=id_fonte, url=url, nome=b["nome"], federacao=b["federacao"],
                                   partidos=b["partidos"], detalhes={"ordem": i}))
        self.substituir("bloco", None, registros)
        self.registrar_historico_blocos(blocos, url)

    def registrar_historico_blocos(self, blocos: list, url: str) -> None:
        """Guarda a composição dos blocos a cada vez que ela muda: a Câmara só publica a de agora, então o histórico começa no primeiro dia
        coletado. Sem mudança, nada é gravado."""
        historico = list(self.armazem.ler(CHAVE, "blocos_historico"))
        chave = lambda lista: sorted((b["nome"], bool(b["federacao"]), sorted(b["partidos"])) for b in lista)  # noqa: E731
        if historico and historico[-1]["legislatura"] == LEGISLATURA and chave(historico[-1]["blocos"]) == chave(blocos):
            return
        desde = self.hoje.isoformat()
        n = sum(1 for h in historico if h["desde"] == desde)
        self.gravar([BlocosHistorico(fonte_id=F_BLOCOS, id_fonte=f"{desde}|{n:03d}", url=url, ano=self.hoje.year, desde=desde,
                                     legislatura=LEGISLATURA, blocos=blocos)])

    def presenca_eventos(self) -> None:
        """Presença dos deputados nos eventos da Câmara, de eventosPresencaDeputados-{ano}.json (~30 MB por ano) e da lista de eventos do
        ano, que dá o tipo de cada um. `sessoesDeliberativas` é o total de sessões deliberativas encerradas do ano. Anos encerrados já
        guardados não são baixados de novo; um ano que falha mantém o que já estava guardado."""
        for ano in range(int(INICIO_LEGISLATURA[:4]), self.hoje.year + 1):
            if ano < self.hoje.year and self.armazem.caminho(CHAVE, "presenca", ano).exists():
                continue
            try:
                eventos = {e["id"]: e for e in self.arquivo(f"eventos/json/eventos-{ano}.json")}
                presencas = self.arquivo(f"eventosPresencaDeputados/json/eventosPresencaDeputados-{ano}.json")
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"presença em eventos de {ano}: {e}")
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
            url = f"{ARQUIVOS_CAMARA}/eventosPresencaDeputados/json/eventosPresencaDeputados-{ano}.json"
            registros = [Presenca(fonte_id=F_PRESENCA, id_fonte=str(ano), url=url, ano=ano, detalhes={"sessoesDeliberativas": sessoes})]
            registros += [Presenca(fonte_id=F_PRESENCA, id_fonte=f"{ano}-{did}", url=url, parlamentar=did, ano=ano, sessoes=d["sessoes"],
                                   detalhes={"comissoes": d["comissoes"], "outros": d["outros"]}) for did, d in deputados.items()]
            self.substituir("presenca", ano, registros)
