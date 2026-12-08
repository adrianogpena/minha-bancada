"""Proposições da Câmara: cadastro, detalhe, autores, tramitação, temas, votações dos projetos, votos nominais do Plenário e orientações.

Porte das proposições e votações de `scripts/coletar_congresso.py`. Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma):

- `proposicoes`: lista de proposições de cada deputado em exercício (`/proposicoes?idDeputadoAutor=`, janelas de 88 dias). Incremental: relê
  desde `ate` (guardado em `ConsultaDeputado`) menos 10 dias; sem `ate`, ou com uma proposição da lista sem cadastro, relê desde o começo da
  legislatura. Grava `Proposicao` (tipo, número, ano, ementa; `detalhes.noCadastro` e `detalhes.deputadosLista`).
- `detalhes`: situação atual dos projetos principais (`/proposicoes/{id}`): primeiro os nunca lidos, depois os que ainda tramitam, relidos
  depois de `RENOVAR_APOS_DIAS`, depois os gravados sem o código da situação; no máximo `ORCAMENTO_DETALHES` por execução. Entram na fila o
  projeto principal dos apensados e os projetos que vieram do Senado.
- `autores`: autoria (`/proposicoes/{id}/autores`), uma leitura por projeto, no máximo `ORCAMENTO_AUTORES` por execução.
- `partidos`: partido e histórico de partido de quem assina como deputado e não está em exercício (`PartidoExDeputado`), uma leitura por pessoa.
- `tramitacoes`: linha do tempo (`Tramitacao`) e relacionadas (`/tramitacoes` e `/relacionadas`); projeto finalizado não é relido.
- `temas`, `votacoes-proposicoes`: arquivos anuais de temas e de votações dos projetos; um ano que falha mantém o que havia.
- `votacoes`: votações do Plenário (`/votacoes`, janelas de 30 dias) e votos nominais (`Votacao` e `Voto`); relê os últimos 3 dias.
- `orientacoes`: orientação de cada bancada nas votações nominais (arquivo anual) em `Votacao.detalhes.orientacoes`.

A lista de proposições de cada deputado (a ficha antiga) é devolvida aos deputados por `deputadosLista`.
"""

import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta

from coleta.base import PrazoEsgotado
from coleta.base import Coletor as Base
from coleta.camara.proposicoes.registros import (
    API, ARQUIVOS_CAMARA, AUTORES, CADASTRO, CHAVE, DEPUTADOS_LISTA, DETALHE, F_EX_DEPUTADO, F_LISTA, INICIO_LEGISLATURA,
    PORTAL_DEPUTADOS, TEMAS, TIPOS_PRINCIPAIS, TIPOS_PROJETO, TRAMITACAO, VOTACOES, ConsultaDeputado, PartidoExDeputado, aplicar_autores, aplicar_cadastro,
    aplicar_deputado, aplicar_detalhe, aplicar_tramitacao, id_da_uri, id_deputado_da_uri, nova_proposicao, situacao_final, votacao_e_votos)
from nucleo import normalizar
from nucleo.esquemas import Proposicao, Votacao

RENOVAR_APOS_DIAS = 7  # proposição ainda em tramitação é consultada de novo depois disso
ORCAMENTO_DETALHES = int(os.environ.get("DETALHES_POR_EXECUCAO", "4000"))
ORCAMENTO_AUTORES = int(os.environ.get("AUTORES_POR_EXECUCAO", "6000"))
ORCAMENTO_EX_DEPUTADOS = int(os.environ.get("EX_DEPUTADOS_POR_EXECUCAO", "500"))
ORCAMENTO_TRAMITACOES = int(os.environ.get("TRAMITACOES_POR_EXECUCAO", "3000"))
TRABALHADORES = int(os.environ.get("CAMARA_TRABALHADORES", "10"))  # requisições em paralelo; seja gentil com a API pública
DIAS_INICIAIS = 90  # dias de votações na primeira coleta
SALVAR_A_CADA = 1000
RELATOR = re.compile(r"Designad[oa] Relator[a]?,?\s*(?:Dep\.|Sen\.)?\s*([^()]+?)(?:\s*\(([^)]*)\))?(?:\.|$)", re.I)


def _dia(texto: str | None) -> str | None:
    return (texto or "")[:10] or None


def autores_da_resposta(autores: list) -> dict:
    """De /proposicoes/{id}/autores para {"idPrincipal": idDeputadoPrincipal, "autores": [[idDeputado, nome, tipo], ...]},
    na ordem de assinatura. Quem não é deputado (Executivo, Senado, comissões) entra com id nulo e o `tipo` da Câmara
    ("Órgão do Poder Executivo"...); para deputados o tipo é omitido. O principal é quem assinou primeiro (proponente 1, senão
    ordemAssinatura 1); se não for deputado, idPrincipal fica nulo."""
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


def partidos_da_resposta(historico: list, ultimo_status: dict | None) -> dict:
    """De /deputados/{id}/historico (todas as legislaturas) e do `ultimoStatus` para {"partido": sigla final, "historico": [{"data", "partido"}]},
    só com os registros que têm partido e data, em ordem de data."""
    registros = sorted({(_dia(x.get("dataHora")), (x.get("siglaPartido") or "").strip())
                        for x in historico if _dia(x.get("dataHora")) and (x.get("siglaPartido") or "").strip()})
    final = ((ultimo_status or {}).get("siglaPartido") or "").strip() or (registros[-1][1] if registros else None)
    return {"partido": final, "historico": [{"data": d, "partido": p} for d, p in registros]}


def tramitacao_da_resposta(tramitacoes: list, relacionadas: list) -> dict:
    """De /proposicoes/{id}/tramitacoes e /relacionadas para {"eventos": [[data, órgão, tramitação, situação, despacho], ...],
    "relator": "Nome (PARTIDO-UF)" | None, "relacionadas": [[id, "TIPO nº/ano"], ...]}. Eventos na ordem da sequência; o relator é o último
    designado no despacho (a API só dá a URI do relator, sem nome)."""
    ordem = sorted(tramitacoes, key=lambda t: (t.get("dataHora") or "", t.get("sequencia") or 0))
    eventos, relator = [], None
    for t in ordem:
        despacho = (t.get("despacho") or "").strip()
        eventos.append([normalizar.data_iso(t.get("dataHora")), t.get("siglaOrgao"), t.get("descricaoTramitacao"),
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


def janelas(inicio: date, fim: date):
    """Quebra o período em janelas de até 30 dias, sem atravessar o ano (a API recusa intervalos longos)."""
    atual = inicio
    while atual <= fim:
        limite = min(atual + timedelta(days=29), fim, date(atual.year, 12, 31))
        yield atual, limite
        atual = limite + timedelta(days=1)


class Coletor(Base):
    CHAVE = CHAVE
    PASTA_SENADO = "senado"   # coletor do Senado: `processo` com `detalhes.camara` (id na Câmara do projeto que veio do Senado)
    CONTRATOS = [
        {"nome": "camara_proposicoes", "fonte": f"{API}/proposicoes", "buscar": None, "usados": ["dados[].id", "dados[].siglaTipo", "dados[].numero",
                                                                                                "dados[].ano", "dados[].ementa"]},
        {"nome": "camara_proposicao", "fonte": f"{API}/proposicoes/{{id}}", "buscar": None,
         "usados": ["dados.dataApresentacao", "dados.siglaTipo", "dados.numero", "dados.ano", "dados.ementa", "dados.urlInteiroTeor", "dados.statusProposicao",
                    "dados.statusProposicao.descricaoSituacao", "dados.statusProposicao.descricaoTramitacao", "dados.statusProposicao.despacho",
                    "dados.statusProposicao.siglaOrgao", "dados.statusProposicao.dataHora", "dados.statusProposicao.regime"]},
        {"nome": "camara_tramitacoes", "fonte": f"{API}/proposicoes/{{id}}/tramitacoes", "buscar": None,
         "usados": ["dados[].despacho", "dados[].descricaoSituacao", "dados[].dataHora"]},
        {"nome": "camara_votacoes", "fonte": f"{API}/votacoes", "buscar": None,
         "usados": ["dados[].id", "dados[].data", "dados[].dataHoraRegistro", "dados[].siglaOrgao", "dados[].descricao", "dados[].aprovacao"]},
        {"nome": "camara_votos", "fonte": f"{API}/votacoes/{{id}}/votos", "buscar": None, "usados": ["dados[].deputado_.id", "dados[].tipoVoto"]},
        {"nome": "camara_votacao", "fonte": f"{API}/votacoes/{{id}}", "buscar": None, "usados": ["dados.proposicoesAfetadas"]},
    ]

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self._indice: dict[str, Proposicao] | None = None
        self._ano_gravado: dict[str, int | None] = {}
        self._sujas: set[str] = set()
        self._lista: list | None = None

    def etapas(self):
        # tramitacoes por último: é a mais demorada e continua no dia seguinte; antes das votações, o prazo as deixava sem rodar
        return [("proposicoes", self.proposicoes), ("detalhes", self.detalhes), ("autores", self.autores), ("partidos", self.partidos),
                ("temas", self.temas), ("votacoes-proposicoes", self.votacoes_proposicoes), ("votacoes", self.votacoes),
                ("orientacoes", self.orientacoes), ("tramitacoes", self.tramitacoes)]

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

    def lista_deputados(self) -> list:
        if self._lista is None:
            self._lista = self.api_todos("/deputados")
        return self._lista

    def paralelo(self, buscar, fila, aplicar, rotulo: str, salvar=None) -> tuple[int, int]:
        """Roda `buscar(item)` em paralelo e `aplicar(resultado)` aqui, uma a uma. Grava (`salvar`) a cada `SALVAR_A_CADA` e ao fim, também
        quando o prazo acaba. Falha de uma consulta é contada e não derruba as outras."""
        feitos = falhas = 0
        ex = ThreadPoolExecutor(TRABALHADORES)
        try:
            for f in as_completed([ex.submit(buscar, i) for i in fila]):
                try:
                    resultado = f.result()
                except PrazoEsgotado:
                    raise
                except Exception as e:
                    falhas += 1
                    if falhas <= 5:
                        self.avisar(f"{rotulo}: {e}")
                else:
                    aplicar(resultado)
                    feitos += 1
                    if salvar and feitos % SALVAR_A_CADA == 0:
                        salvar()
                self.checar_prazo()
        finally:
            ex.shutdown(wait=False, cancel_futures=True)
            if salvar:
                salvar()
        return feitos, falhas

    # ------------------------------------------------------------------ índice das proposições

    def indice(self) -> dict[str, Proposicao]:
        """Todas as proposições da base, carregadas uma vez; o que muda é gravado por `salvar_props`."""
        if self._indice is None:
            self._indice = {}
            for r in self.armazem.ler_modelos(CHAVE, Proposicao):
                self._indice[r.id_fonte] = r
                self._ano_gravado[r.id_fonte] = r.ano
        return self._indice

    def proposicao(self, pid) -> Proposicao:
        """A proposição `pid` (cria uma vazia se não existe) já marcada para gravar."""
        pid, ind = str(pid), self.indice()
        if pid not in ind:
            ind[pid] = nova_proposicao(pid)
        self._sujas.add(pid)
        return ind[pid]

    def salvar_props(self) -> None:
        if not self._sujas:
            return
        ind = self.indice()
        sujas = sorted(self._sujas)
        movidas = {self._ano_gravado[p] for p in sujas if p in self._ano_gravado and self._ano_gravado[p] != ind[p].ano}
        for antigo in movidas:  # a proposição mudou de ano: sai do arquivo do ano antigo
            restantes = [ind[p] for p, ano in self._ano_gravado.items() if ano == antigo and ind[p].ano == antigo]
            self.substituir("proposicao", antigo, restantes)
        self.gravar(ind[p] for p in sujas)
        for p in sujas:
            self._ano_gravado[p] = ind[p].ano
        self._sujas.clear()

    def ids_de_projetos(self, tipos) -> set[str]:
        """Ids (texto) das proposições do cadastro cujo tipo está em `tipos`."""
        return {pid for pid, r in self.indice().items() if CADASTRO in r.detalhes and r.tipo in tipos}

    def ids_do_senado(self) -> set[str]:
        """Ids na Câmara dos projetos que vieram do Senado: entram na coleta de detalhe, autores, tramitação e votações, para a ficha
        seguir o projeto na outra Casa."""
        try:
            return {str(r["detalhes"]["camara"]) for r in self.armazem.ler(self.PASTA_SENADO, "processo") if (r.get("detalhes") or {}).get("camara")}
        except OSError:
            return set()

    # ------------------------------------------------------------------ lista de proposições por deputado

    def proposicoes(self):
        """A API aceita no máximo 3 meses por consulta: lê só o período novo de cada deputado."""
        ind, hoje = self.indice(), self.hoje
        consultas = {r.id_fonte: r for r in self.armazem.ler_modelos(CHAVE, ConsultaDeputado)}
        lista_de: dict[int, set[str]] = {}
        for pid, r in ind.items():
            for d in r.detalhes.get(DEPUTADOS_LISTA, []):
                lista_de.setdefault(d, set()).add(pid)
        inicios = {}
        for did in sorted({int(d["id"]) for d in self.lista_deputados()}):
            ate = consultas[str(did)].ate if str(did) in consultas else None
            perdido = any(CADASTRO not in ind[p].detalhes for p in lista_de.get(did, ()))   # id sem cadastro: relê desde o começo da legislatura
            inicios[did] = (date.fromisoformat(ate) - timedelta(days=10), ate) if ate and not perdido else (date.fromisoformat(INICIO_LEGISLATURA), ate)
        novas: list[ConsultaDeputado] = []

        def buscar(did):
            self.checar_prazo()
            atual, ate = inicios[did]
            achadas, completo = {}, True
            while atual <= hoje:
                fim = min(atual + timedelta(days=88), hoje)
                try:
                    for p in self.api_todos("/proposicoes", idDeputadoAutor=did, dataApresentacaoInicio=atual.isoformat(),
                                            dataApresentacaoFim=fim.isoformat(), ordem="DESC", ordenarPor="id"):
                        achadas[p["id"]] = p
                except PrazoEsgotado:
                    raise
                except Exception as e:
                    self.avisar(f"proposições do deputado {did} de {atual} a {fim}: {e}")
                    completo = False
                atual = fim + timedelta(days=1)
            return did, (hoje.isoformat() if completo else ate), achadas

        def aplicar(resultado):
            did, ate, achadas = resultado
            for p in achadas.values():
                rec = self.proposicao(p["id"])
                aplicar_cadastro(rec, p.get("siglaTipo"), p.get("numero"), p.get("ano"), p.get("ementa"))
                aplicar_deputado(rec, did)
            novas.append(ConsultaDeputado(fonte_id=F_LISTA, id_fonte=str(did), url=f"{PORTAL_DEPUTADOS}/{did}", ate=ate))

        def salvar():
            self.salvar_props()
            self.gravar(novas)
            novas.clear()

        feitos, falhas = self.paralelo(buscar, list(inicios), aplicar, "proposições de deputado", salvar)
        print(f"Proposições: {feitos} deputados lidos, falhas: {falhas}, no cadastro: {len(self.ids_de_projetos(TIPOS_PROJETO | TIPOS_PRINCIPAIS))} projetos")

    # ------------------------------------------------------------------ detalhe, autores, tramitação

    def detalhes(self):
        """Situação atual de cada projeto (aprovado, arquivado, em tramitação...). Cada execução consulta no máximo ORCAMENTO_DETALHES."""
        ind, hoje = self.indice(), self.hoje
        lidos = {pid: r.detalhes for pid, r in ind.items() if DETALHE in r.detalhes}
        todos = self.ids_de_projetos(TIPOS_PRINCIPAIS)
        # projeto principal de um apensado pode ser de autor fora da legislatura (e é nele que a Câmara registra o relator): entra na fila
        # e o projeto que veio do Senado, para a ficha da matéria do Senado seguir o que acontece na Câmara
        principais = ({d["apensadoA"] for d in lidos.values() if d.get("apensadoA")} | self.ids_do_senado()) - todos
        todos |= principais
        limite_velho = (hoje - timedelta(days=RENOVAR_APOS_DIAS)).isoformat()
        novos = sorted(todos - lidos.keys(), reverse=True)
        velhos = sorted((i for i in todos & lidos.keys() if not lidos[i].get("finalizada") and (lidos[i].get("consultadoEm") or "") < limite_velho),
                        key=lambda i: lidos[i].get("consultadoEm") or "")
        # entradas gravadas antes do código da situação existir: relidas aos poucos, as mais antigas primeiro
        sem_codigo = sorted((i for i in todos & lidos.keys() if "codSituacao" not in lidos[i] and i not in velhos),
                            key=lambda i: lidos[i].get("consultadoEm") or "")
        fila = (novos + velhos + sem_codigo)[:ORCAMENTO_DETALHES]
        print(f"Detalhes de proposições: {len(todos)} projetos, {len(novos)} novos, {len(velhos)} a renovar, {len(sem_codigo)} sem código da situação; "
              f"consultando {len(fila)}")

        def buscar(pid: str):
            d = self.api(f"/proposicoes/{pid}").get("dados", {}) or {}
            st = d.get("statusProposicao") or d.get("ultimoStatus") or {}
            situacao = st.get("descricaoSituacao") or ""
            # só para quem não está no cadastro de proposições dos deputados: tipo, número e ementa não existem em outro lugar
            quem = ({"tipo": d.get("siglaTipo"), "numero": d.get("numero"), "ano": d.get("ano"), "ementa": (d.get("ementa") or "").strip() or None}
                    if pid in principais else {})
            return pid, {
                **quem,
                "dataApresentacao": normalizar.data_iso(d.get("dataApresentacao")),
                "situacao": situacao or None,
                "codSituacao": st.get("codSituacao"),
                "tramitacao": st.get("descricaoTramitacao"),
                "codTipoTramitacao": st.get("codTipoTramitacao"),
                "despacho": (st.get("despacho") or "").strip() or None,
                "orgao": st.get("siglaOrgao"),
                "dataSituacao": normalizar.data_iso(st.get("dataHora")),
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

        def aplicar(resultado):
            pid, info = resultado
            aplicar_detalhe(self.proposicao(pid), info)

        feitos, falhas = self.paralelo(buscar, fila, aplicar, "detalhe de proposição", self.salvar_props)
        print(f"Detalhes salvos: {feitos}, falhas: {falhas}")

    def autores(self):
        """Quem assinou cada projeto e em que ordem. A autoria não muda: cada projeto é consultado uma vez, os mais novos primeiro."""
        ind = self.indice()
        todos = self.ids_de_projetos(TIPOS_PROJETO) | self.ids_do_senado()
        faltam = todos - {pid for pid, r in ind.items() if AUTORES in r.detalhes}
        fila = sorted(faltam, key=int, reverse=True)[:ORCAMENTO_AUTORES]
        print(f"Autores de proposições: {len(todos)} projetos, {len(faltam)} sem autoria; consultando {len(fila)}")

        def buscar(pid: str):
            return pid, autores_da_resposta(self.api(f"/proposicoes/{pid}/autores").get("dados", []) or [])

        def aplicar(resultado):
            pid, info = resultado
            aplicar_autores(self.proposicao(pid), info)

        feitos, falhas = self.paralelo(buscar, fila, aplicar, "autores de proposição", self.salvar_props)
        print(f"Autores salvos: {feitos}, falhas: {falhas}")

    def partidos(self):
        """Partido (e histórico de partido) de quem assina projetos como deputado mas não está na base de deputados (ex-deputados), para mostrar a
        sigla nos coautores. Cada pessoa é consultada uma vez (o mandato já acabou), no máximo ORCAMENTO_EX_DEPUTADOS por execução."""
        ind = self.indice()
        lidos = {r.id_fonte for r in self.armazem.ler_modelos(CHAVE, PartidoExDeputado)}
        conhecidos = {str(d["id"]) for d in self.lista_deputados()} | {r["id_fonte"] for r in self.armazem.ler("camara-deputados", "parlamentar")}
        autores = {a.id_fonte for r in ind.values() if AUTORES in r.detalhes for a in r.autores if a.id_fonte}
        faltam = sorted(autores - conhecidos - lidos, key=int, reverse=True)
        fila = faltam[:ORCAMENTO_EX_DEPUTADOS]
        print(f"Partido de ex-deputados: {len(faltam)} sem registro; consultando {len(fila)}")
        novos: list[PartidoExDeputado] = []

        def buscar(did: str):
            status = self.api(f"/deputados/{did}").get("dados", {}).get("ultimoStatus")
            return did, partidos_da_resposta(self.api(f"/deputados/{did}/historico").get("dados", []), status)

        def aplicar(resultado):
            did, info = resultado
            novos.append(PartidoExDeputado(fonte_id=F_EX_DEPUTADO, id_fonte=did, url=f"{PORTAL_DEPUTADOS}/{did}", parlamentar=did,
                                           partido=info["partido"], historico=info["historico"]))

        def salvar():
            self.gravar(novos)
            novos.clear()

        feitos, falhas = self.paralelo(buscar, fila, aplicar, "partido de ex-deputado", salvar)
        print(f"Partidos de ex-deputados salvos: {feitos}, falhas: {falhas}")

    def tramitacoes(self):
        """Linha do tempo de cada projeto e os projetos relacionados. Cada execução consulta no máximo ORCAMENTO_TRAMITACOES: primeiro os nunca
        consultados (mais novos antes), depois os que ainda tramitam, relidos depois de RENOVAR_APOS_DIAS. Projeto finalizado não é relido."""
        ind, hoje = self.indice(), self.hoje
        todos = self.ids_de_projetos(TIPOS_PROJETO) | self.ids_do_senado()
        lidas = {pid: r.detalhes[TRAMITACAO] for pid, r in ind.items() if TRAMITACAO in r.detalhes}
        limite_velho = (hoje - timedelta(days=RENOVAR_APOS_DIAS)).isoformat()
        novos = sorted(todos - lidas.keys(), key=int, reverse=True)
        velhos = sorted((i for i in todos & lidas.keys() if not ind[i].detalhes.get("finalizada") and (lidas[i].get("consultadoEm") or "") < limite_velho),
                        key=lambda i: lidas[i].get("consultadoEm") or "")
        fila = (novos + velhos)[:ORCAMENTO_TRAMITACOES]
        print(f"Tramitações de proposições: {len(todos)} projetos, {len(novos)} novos, {len(velhos)} a renovar; consultando {len(fila)}")
        eventos: list = []

        def buscar(pid: str):
            tram = self.api(f"/proposicoes/{pid}/tramitacoes").get("dados", []) or []
            rel = self.api(f"/proposicoes/{pid}/relacionadas").get("dados", []) or []
            return pid, {**tramitacao_da_resposta(tram, rel), "consultadoEm": hoje.isoformat()}

        def aplicar(resultado):
            pid, info = resultado
            eventos.extend(aplicar_tramitacao(self.proposicao(pid), info))

        def salvar():
            self.gravar(eventos)
            eventos.clear()
            self.salvar_props()

        feitos, falhas = self.paralelo(buscar, fila, aplicar, "tramitação de proposição", salvar)
        print(f"Tramitações salvas: {feitos}, falhas: {falhas}")

    # ------------------------------------------------------------------ arquivos anuais

    def temas(self):
        """Temas oficiais dos projetos, do arquivo anual proposicoesTemas-{ano}.json (um download por ano da legislatura). Um ano que falha
        mantém o que já estava guardado."""
        try:
            for ano in range(int(INICIO_LEGISLATURA[:4]), self.hoje.year + 1):
                self.checar_prazo()
                try:
                    linhas = self.arquivo(f"proposicoesTemas/json/proposicoesTemas-{ano}.json")
                except Exception as e:
                    self.avisar(f"temas das proposições de {ano}: {e}")
                    continue
                novos: dict[str, list] = {}
                for lin in sorted(linhas, key=lambda x: -(x.get("relevancia") or 0)):
                    pid = id_da_uri(lin.get("uriProposicao"))
                    if pid and lin.get("siglaTipo") in TIPOS_PROJETO and lin.get("tema") and lin["tema"] not in novos.setdefault(pid, []):
                        novos[pid].append(lin["tema"])
                for pid, temas in novos.items():
                    self.proposicao(pid).detalhes[TEMAS] = temas
                print(f"Temas {ano}: {len(novos)} projetos")
                self.salvar_props()
        finally:
            self.salvar_props()

    def votacoes_proposicoes(self):
        """Votações de cada projeto (nominais ou não), do arquivo anual votacoesProposicoes-{ano}.json: um download por ano da legislatura no
        lugar de uma chamada por projeto. Só dos projetos dos deputados. Um ano que falha mantém o que já estava guardado."""
        meus = self.ids_de_projetos(TIPOS_PROJETO) | self.ids_do_senado()
        try:
            for ano in range(int(INICIO_LEGISLATURA[:4]), self.hoje.year + 1):
                self.checar_prazo()
                try:
                    linhas = self.arquivo(f"votacoesProposicoes/json/votacoesProposicoes-{ano}.json")
                except Exception as e:
                    self.avisar(f"votações das proposições de {ano}: {e}")
                    continue
                tocadas = set()
                for lin in linhas:
                    pid = str((lin.get("proposicao_") or lin.get("proposicao") or {}).get("id") or "")
                    if pid not in meus or not lin.get("idVotacao"):
                        continue
                    lista = self.indice()[pid].detalhes.get(VOTACOES, []) if pid in self.indice() else []
                    if any(x["id"] == lin["idVotacao"] for x in lista):
                        continue
                    rec = self.proposicao(pid)
                    rec.detalhes.setdefault(VOTACOES, []).append({"id": lin["idVotacao"], "data": lin.get("data"),
                                                                  "descricao": (lin.get("descricao") or "").strip()[:300]})
                    tocadas.add(pid)
                for pid in tocadas:
                    self.indice()[pid].detalhes[VOTACOES].sort(key=lambda x: x["data"] or "")
                self.salvar_props()
        finally:
            self.salvar_props()

    # ------------------------------------------------------------------ votações

    def votos(self, votacao: dict) -> dict:
        """Uma votação no formato antigo de `votacoes/<ano>.json`, com os votos nominais e a proposição votada."""
        votos = self.api(f"/votacoes/{votacao['id']}/votos").get("dados", [])
        proposicao, ementa, prop_id = votacao.get("proposicaoObjeto"), None, None
        if votos:  # só nas nominais: busca a proposição votada, que a lista nem sempre traz
            try:
                det = self.api(f"/votacoes/{votacao['id']}").get("dados", {}) or {}
                afetadas = det.get("proposicoesAfetadas") or []
                if afetadas:
                    p = afetadas[0]
                    prop_id = p.get("id")
                    proposicao = proposicao or f"{p.get('siglaTipo')} {p.get('numero')}/{p.get('ano')}"
                    ementa = (p.get("ementa") or "").strip() or None
            except PrazoEsgotado:
                raise
            except Exception as e:
                self.avisar(f"detalhe da votação {votacao['id']}: {e}")
        return {
            "id": votacao["id"],
            "data": normalizar.data_iso(votacao.get("data") or votacao.get("dataHoraRegistro")),
            "hora": (votacao.get("dataHoraRegistro") or "")[11:16],
            "orgao": votacao.get("siglaOrgao"),
            "descricao": (votacao.get("descricao") or "").strip(),
            "proposicao": proposicao,
            "propId": prop_id,
            "ementa": ementa,
            "aprovada": votacao.get("aprovacao"),
            "votos": [[v["deputado_"]["id"], v.get("tipoVoto")] for v in votos if v.get("deputado_")],
        }

    def votacoes(self):
        """Votações do Plenário e os votos nominais. Relê os últimos 3 dias para pegar votação registrada com atraso."""
        hoje = self.hoje
        existentes = list(self.armazem.ler_modelos(CHAVE, Votacao))
        ultima = max((date.fromisoformat(v.data) for v in existentes if v.data), default=None)
        inicio = (ultima - timedelta(days=3)) if ultima else hoje - timedelta(days=DIAS_INICIAIS)
        print(f"Votações de {inicio} a {hoje}")
        encontradas = []
        for a, b in janelas(inicio, hoje):
            self.checar_prazo()
            try:
                lote = self.api_todos("/votacoes", dataInicio=a.isoformat(), dataFim=b.isoformat(), ordem="ASC", ordenarPor="dataHoraRegistro", itens=200)
            except Exception as e:
                self.avisar(f"votações de {a} a {b}: {e}")
                continue
            encontradas += [v for v in lote if v.get("siglaOrgao") == "PLEN"]   # por enquanto só o Plenário, onde todos os deputados votam
        print(f"Votações no Plenário encontradas: {len(encontradas)}")
        # votações antigas salvas antes de guardarmos a proposição votada: completa uma vez
        novas = {v["id"] for v in encontradas}
        for v in existentes:
            d = v.detalhes
            if d.get("nominal") and ("ementa" not in d or "propId" not in d) and v.id_fonte not in novas:
                encontradas.append({"id": v.id_fonte, "data": v.data, "dataHoraRegistro": f"{v.data}T{d.get('hora') or '00:00'}:00",
                                    "siglaOrgao": d.get("orgao"), "descricao": v.descricao, "proposicaoObjeto": d.get("proposicao"),
                                    "aprovacao": d.get("aprovada")})
        pendentes: list = []

        def aplicar(v):
            if v["data"]:
                votacao, votos = votacao_e_votos(v)
                pendentes.append(votacao)
                pendentes.extend(votos)

        def salvar():
            self.gravar(pendentes)
            pendentes.clear()

        feitos, falhas = self.paralelo(self.votos, encontradas, aplicar, "votos", salvar)
        print(f"Votações gravadas: {feitos}, falhas: {falhas}")

    def orientacoes(self):
        """Orientação de cada bancada (partido, federação, bloco, Governo...) nas votações nominais já guardadas, do arquivo anual
        votacoesOrientacoes-{ano}.json, sem as orientações em branco. Um ano que falha mantém o que já estava guardado."""
        votacoes = {v.id_fonte: v for v in self.armazem.ler_modelos(CHAVE, Votacao)}
        nominais: dict[str, set] = {}
        for vid, v in votacoes.items():
            if v.detalhes.get("nominal") and v.data:
                nominais.setdefault(v.data[:4], set()).add(vid)
        mudadas: dict[str, Votacao] = {}
        try:
            for ano, ids in sorted(nominais.items()):
                self.checar_prazo()
                try:
                    linhas = self.arquivo(f"votacoesOrientacoes/json/votacoesOrientacoes-{ano}.json")
                except Exception as e:
                    self.avisar(f"orientações das votações de {ano}: {e}")
                    continue
                for lin in linhas:
                    if lin.get("idVotacao") in ids and lin.get("siglaBancada") and (lin.get("orientacao") or "").strip():
                        v = votacoes[lin["idVotacao"]]
                        v.detalhes.setdefault("orientacoes", {})[lin["siglaBancada"].strip()] = lin["orientacao"].strip()
                        mudadas[v.id_fonte] = v
        finally:
            self.gravar(mudadas.values())
        print(f"Orientações: {len(mudadas)} votações")
