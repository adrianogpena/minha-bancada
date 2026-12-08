"""Assembleia do Rio Grande do Norte (ALRN), parte legislativa: deputados, proposições, tramitação, presença, votações, pautas e atas, normas e
os contratos e atas de registro de preços do órgão (PNCP).

Porte de `scripts/coletar_estadual_rn.py`. Fonte: API aberta do portal Transparência Legislativa (a mesma que o site usa; o CPF que ela devolve não
é gravado), `comum.API`. A API já traz o id do deputado em cada registro, então não há ligação por nome (`self.ligar` não é usada aqui).

Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma):

- `deputados`: `Parlamentar` (`detalhes`: `titular`, `ordem` = posição na API, `iniciativas` = ids de iniciativa PARLAMENTAR).
- `projetos`: `Proposicao` de projetos e propostas desde 2023 (`detalhes`: tipoDescricao, linkTexto, idsAutores, idsDeputados, emTramitacao). A leitura
  incremental só vê projetos novos (a API lista da mais nova para a mais antiga): arquivamentos de projetos antigos entram na completa (a cada 14 dias).
- `tramitação`: `Tramitacao` por movimento de cada projeto de deputado (`detalhes.observacao`); `Visto(arquivo="tramitacao")` guarda quando foi lido.
- `presença`: `PresencaSessao` (a presença crua de cada sessão plenária lida) e `Presenca` por deputado e ano (`detalhes.licenca`).
- `votações`: `Votacao`, `Voto` (`detalhes.ordem`) e `MateriaVotada` das votações nominais de plenário.
- `contratos do órgão`: `Contrato` do PNCP (contratos e atas de registro de preços do CNPJ da Assembleia), um ano por vez.
- `pautas e atas`: `Sessao` (`tipo` pauta ou ata; `detalhes`: reuniao, arquivos, processos), `Visto(arquivo="pautas")` e `Falha(arquivo="pautas")`.
- `normas`: `Norma` de projetos de deputado que viraram lei, decreto legislativo ou resolução (`detalhes`: situacao, idsDeputados, idProcesso).
- `completa`: fecha a leitura completa (`marcar_completa`) se as etapas que leem a completa terminaram.

`ColetaArquivo` guarda o `coletadoEm`/`completaEm` dos arquivos antigos.
"""

import re
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from coleta.adaptadores import pncp
from coleta.base import PrazoEsgotado
from coleta.estaduais.rn import comum
from coleta.estaduais.rn.comum import (
    ANO_INICIAL, API, ATAS_SITE, CASA, CHAVE, CNPJ_ORGAO, DESDE, EM_PARALELO, F_API, F_PNCP, F_SITE, F_VIDEOS, LEGISLATURA, RELER_NORMA_DIAS,
    RELER_PAUTAS_DIAS, RENOVAR_FALHA_DIAS, SITE, SITUACOES_NORMA, TAMANHO, TIMEOUT, TIPO_PLENARIO, TIPOS_NORMA, UF, VOTOS, compactar, curta,
    dia_local, titulo)
from nucleo import normalizar
from nucleo.esquemas import Autor, Norma, Parlamentar, Presenca, Proposicao, Sessao, Tramitacao, Votacao, Voto
from nucleo.esquemas.base import Registro


class PresencaSessao(Registro):
    """Presença crua de uma sessão plenária lida (`registros`: [{id do deputado, evento: {chave}}]); a soma por deputado e ano sai daqui."""

    ENTIDADE = "presenca_sessao"
    data: str | None = None
    registros: list[dict] = []


class MateriaVotada(Registro):
    """Matéria de uma votação nominal (de deputado ou não); `id_fonte` = "PL-394-2026"."""

    ENTIDADE = "materia_votada"
    tipo: str | None = None
    tipo_descricao: str | None = None
    numero: int | str | None = None
    ementa: str | None = None


# ---------------------------------------------------------------- deputados

def partido_atual(p: dict) -> str | None:
    atuais = [f for f in p.get("filiacoes") or [] if not (f.get("vigencia") or {}).get("fim")]
    atuais.sort(key=lambda f: (f.get("vigencia") or {}).get("inicio") or "")
    return comum.sigla_partido(atuais[-1]["partido"].get("nome") or atuais[-1]["partido"].get("sigla")) if atuais else None


def deputado(p: dict) -> dict:
    pid = p["id"]
    return {"id": str(pid), "nome": titulo(normalizar.nome_limpo(p["nomeParlamentar"])), "nomeCivil": titulo((p.get("pessoa") or {}).get("nome")),
            "foto": f"{API}/parlamentar/fotografia/{pid}", "email": None, "titular": True, "partido": partido_atual(p),
            "iniciativas": [i["id"] for i in p.get("iniciativas") or [] if i.get("tipo") == "PARLAMENTAR"],
            "fonte": f"{SITE}/parlamentar/{pid}"}


def parlamentar(d: dict, ordem: int) -> Parlamentar:
    return Parlamentar(fonte_id=F_API, id_fonte=d["id"], url=d["fonte"], casa=CASA, uf=UF, nome=d["nome"], nome_civil=d.get("nomeCivil"),
                       partido=d.get("partido"), foto=d.get("foto"), legislatura=LEGISLATURA, email=d.get("email"),
                       detalhes={"titular": d.get("titular", True), "ordem": ordem, "iniciativas": d.get("iniciativas") or []})


# ---------------------------------------------------------------- projetos

def eh_projeto(p: dict) -> bool:
    d = normalizar.sem_acento(((p.get("propositura") or {}).get("tipo") or {}).get("descricao") or "")
    return d.startswith(("projeto", "proposta"))


def materia(p: dict, ids: list[str]) -> tuple[str, dict]:
    prop = p["propositura"]
    tipo = prop["tipo"]
    return f"{tipo['sigla']}-{prop['numero']}-{prop['ano']}", {
        "tipo": tipo["sigla"], "tipoDescricao": titulo(tipo["descricao"]), "numero": prop["numero"], "ano": prop["ano"],
        "dataApresentacao": normalizar.data_iso(p.get("dataEntrada")), "ementa": " ".join((p.get("ementa") or "").split()),
        "situacao": "Arquivado" if p.get("dataArquivamento") else None, "emTramitacao": not p.get("dataArquivamento"), "linkTexto": None,
        "idsAutores": ids, "idsDeputados": ids, "fonte": f"{SITE}/projeto/{p['id']}"}


def montar_materias(por_deputado: dict[str, list[dict]]) -> dict[int, dict]:
    """{ano: {chave: matéria}} com os ids dos deputados que apresentaram cada projeto."""
    ids_por_chave: dict[str, set] = {}
    brutos: dict[str, dict] = {}
    for pid, lista in por_deputado.items():
        for p in lista:
            chave, _ = materia(p, [])
            ids_por_chave.setdefault(chave, set()).add(pid)
            brutos[chave] = p
    por_ano: dict[int, dict] = {}
    for chave, p in sorted(brutos.items()):
        _, m = materia(p, sorted(ids_por_chave[chave]))
        por_ano.setdefault(m["ano"], {})[chave] = m
    return por_ano


def proposicao(chave: str, m: dict, nomes: dict) -> Proposicao:
    ids = [str(i) for i in m.get("idsAutores") or []]
    return Proposicao(
        fonte_id=F_API, id_fonte=chave, url=m.get("fonte"), casa=CASA, tipo=m.get("tipo"), numero=None if m.get("numero") is None else str(m["numero"]),
        ano=m.get("ano"), ementa=m.get("ementa"), data=m.get("dataApresentacao"), situacao=m.get("situacao"),
        autores=[Autor(nome=nomes.get(i, i), id_fonte=i) for i in ids],
        detalhes={"tipoDescricao": m.get("tipoDescricao"), "linkTexto": m.get("linkTexto"), "emTramitacao": m.get("emTramitacao")})


def movimentos_da_tramitacao(tramitacao: list[dict]) -> list[dict]:
    """Andamentos do processo em ordem cronológica: {data, texto (situação), orgao (setor)}; a API os devolve do mais novo para o mais antigo."""
    itens = []
    for t in tramitacao:
        sit = (t.get("situacaoProcesso") or {}).get("nome")
        setor = ((t.get("origem") or {}).get("setor") or {})
        if not sit:
            continue
        itens.append({"data": dia_local((t.get("origem") or {}).get("data")), "texto": sit,
                      **({"orgao": titulo(setor["nome"])} if setor.get("nome") else {}),
                      **({"observacao": " ".join(t["observacao"].split())} if t.get("observacao") else {})})
    return sorted(itens, key=lambda m: m["data"] or "")


def tramitacoes(chave: str, ano: int | None, url: str | None, movimentos: list[dict]) -> list[Tramitacao]:
    return [Tramitacao(fonte_id=F_API, id_fonte=f"{chave}#{i:04d}", url=url, proposicao=chave, casa=CASA, ano=ano, data=mov.get("data"),
                       descricao=mov.get("texto"), orgao=mov.get("orgao"), detalhes={"observacao": mov["observacao"]} if mov.get("observacao") else {})
            for i, mov in enumerate(movimentos)]


def id_do_processo(url: str | None) -> str | None:
    achou = re.search(r"/projeto/(\d+)$", url or "")
    return achou.group(1) if achou else None


# ---------------------------------------------------------------- presença e votações

def situacao_presenca(evento) -> str:
    chave = (evento or {}).get("chave")
    if chave == "presenca":
        return "presente"
    if chave and chave.startswith("ausencia-justificada"):
        return "licenca"
    return "ausente"


def somar_presenca(sessoes: list[tuple[str, list[dict]]]) -> dict:
    """{(idDeputado, ano): {presente, ausente, licenca, totalSessoes}} a partir de [(data, registros de reuniao/presenca)]."""
    soma: dict[tuple, dict] = {}
    for data, registros in sessoes:
        ano = data[:4]
        for r in registros:
            c = soma.setdefault((str(r["id"]), ano), {"presente": 0, "ausente": 0, "licenca": 0, "totalSessoes": 0})
            c[situacao_presenca(r.get("evento"))] += 1
            c["totalSessoes"] += 1
    return soma


def presenca(pid: str, ano: str, c: dict, url: str | None = None) -> Presenca:
    return Presenca(fonte_id=F_API, id_fonte=f"{pid}|{ano}", url=url or f"{SITE}/parlamentar/{pid}", parlamentar=pid, ano=int(ano), sessoes=c["totalSessoes"],
                    presencas=c["presente"], ausencias=c["ausente"], detalhes={"licenca": c["licenca"]})


def votacao(processo: dict, detalhe: dict, ids: set) -> tuple[dict, dict] | None:
    """(votação, matéria votada) de um processo, ou None se não houver votos nominais."""
    votos = []
    for v in (detalhe.get("votacao") or {}).get("dados") or []:
        rotulo = VOTOS.get(v.get("voto"))
        pid = str((v.get("parlamentar") or {}).get("id"))
        if rotulo and pid in ids:
            votos.append([pid, rotulo])
    if not votos:
        return None
    res = detalhe["votacao"].get("resumo") or {}
    abertura = processo["resultadoVotacao"]["dataSituacaoAbertura"]
    resultado = processo["resultadoVotacao"].get("resultadoVotacao")
    prop = processo["propositura"]
    return ({"data": normalizar.data_iso(abertura), "idMateria": f"{prop['tipo']['sigla']}-{prop['numero']}-{prop['ano']}", "aprovada": resultado == "A",
             "resultado": {"A": "Aprovado", "R": "Rejeitado"}.get(resultado), "sim": res.get("sim"), "nao": res.get("nao"),
             "abstencoes": res.get("abstencao"), "votos": votos,
             "fonte": f"{SITE}/evento-legislativo/{processo['resultadoVotacao']['reuniao']['id']}"},
            {"tipo": prop["tipo"]["sigla"], "tipoDescricao": titulo(prop["tipo"]["descricao"]), "numero": prop["numero"], "ano": prop["ano"],
             "ementa": " ".join((processo.get("ementa") or "").split())})


def materia_votada(v: dict, m: dict) -> MateriaVotada:
    return MateriaVotada(fonte_id=F_API, id_fonte=v["idMateria"], url=v["fonte"], ano=m["ano"], tipo=m["tipo"], tipo_descricao=m["tipoDescricao"],
                         numero=m["numero"], ementa=m["ementa"])


def registros_da_votacao(vid: str, v: dict) -> list[Registro]:
    """`Votacao` e um `Voto` por deputado (a matéria votada é de `materia_votada`)."""
    achados: list[Registro] = [
        Votacao(fonte_id=F_API, id_fonte=vid, url=v["fonte"], casa=CASA, data=v["data"], proposicao=v["idMateria"], resultado=v["resultado"],
                detalhes={"aprovada": v["aprovada"], "sim": v["sim"], "nao": v["nao"], "abstencoes": v["abstencoes"]})]
    achados += [Voto(fonte_id=F_API, id_fonte=f"{vid}|{pid}", url=v["fonte"], ano=int(v["data"][:4]) if v["data"] else None, votacao=vid, parlamentar=pid,
                     voto=rotulo, detalhes={"ordem": i}) for i, (pid, rotulo) in enumerate(v["votos"])]
    return achados


# ---------------------------------------------------------------- pautas e atas

def processos_da_pauta(por_fase: dict[int, list[dict]], ids: set) -> list[dict]:
    """Processos de uma sessão (fase 1 ordem do dia, 2 expediente), ligados ao deputado pelo id de `iniciativa.parlamentar`."""
    achados = []
    for fase, lista in sorted(por_fase.items()):
        for p in lista:
            prop = p.get("propositura") or {}
            pid = str(((p.get("iniciativa") or {}).get("parlamentar") or {}).get("id") or "")
            achados.append({"id": p["id"], "tipo": (prop.get("tipo") or {}).get("sigla"), "numero": prop.get("numero"), "ano": prop.get("ano"),
                            "fase": fase, "ementa": curta(p.get("ementa")), "idDeputado": pid if pid in ids else None})
    return achados


def item_pauta(r: dict, processos: list[dict]) -> dict | None:
    if not processos:
        return None
    tipo = (r.get("tipoReuniao") or {}).get("nome")
    titulo_sessao = compactar(f"{tipo or 'Sessão'} {r.get('numero') or ''}")
    link = f"{SITE}/evento-legislativo/{r['id']}"
    return {"id": str(r["id"]), "reuniao": r["id"], "tipo": "ordem-do-dia", "titulo": titulo_sessao, "data": dia_local(r.get("dataInicio")),
            "arquivos": [{"nome": titulo_sessao, "url": link}], "processos": processos,
            "idsDeputados": sorted({p["idDeputado"] for p in processos if p["idDeputado"]}), "fonte": link}


def itens_ata(r: dict, videos: list[dict]) -> list[dict]:
    """Uma ata por vídeo da sessão que tem o texto da ata publicado (`ata`); só o link é guardado."""
    achados = []
    for v in videos:
        if v.get("ata") and v.get("hash"):
            nome = compactar(v.get("titulo")) or "Ata da sessão"
            achados.append({"id": str(v["id"]), "reuniao": r["id"], "tipo": "atas", "titulo": nome, "data": dia_local(r.get("dataInicio")),
                            "arquivos": [{"nome": nome, "url": f"{ATAS_SITE}/video/ata/{v['hash']}"}], "fonte": f"{SITE}/evento-legislativo/{r['id']}"})
    return achados


def sessao_do_item(i: dict, ano: int) -> Sessao:
    ata = i["tipo"] == "atas"
    return Sessao(fonte_id=F_VIDEOS if ata else F_SITE, id_fonte=f"{i['tipo']}|{i['id']}", url=i.get("fonte"), ano=ano, casa=CASA, data=i.get("data"),
                  tipo="ata" if ata else "pauta", titulo=i.get("titulo"),
                  detalhes={"reuniao": i.get("reuniao"), "arquivos": i.get("arquivos") or [], **({} if ata else {"processos": i.get("processos") or []})})


# ---------------------------------------------------------------- normas

def eh_de_deputado(p: dict, ids: set) -> bool:
    ini = p.get("iniciativa") or {}
    return ini.get("tipo") == "PARLAMENTAR" and str((ini.get("parlamentar") or {}).get("id")) in ids


def situacao_da_norma(tramitacao: list[dict]) -> dict | None:
    """Andamento que fez do projeto uma norma (27 Lei Sancionada, 26 Lei Promulgada, 127 Decreto Legislativo, 128 Resolução): o que tem
    link do Diário Oficial e, entre iguais, o mais antigo."""
    achadas = []
    for t in tramitacao:
        sit = t.get("situacaoProcesso") or {}
        if sit.get("id") in SITUACOES_NORMA:
            achadas.append({"id": sit["id"], "nome": sit.get("nome"), "data": dia_local((t.get("origem") or {}).get("data")), "linkDOE": t.get("linkDOE")})
    return min(achadas, key=lambda a: (not a["linkDOE"], a["data"] or "9999", a["id"])) if achadas else None


def norma(p: dict, sit: dict) -> tuple[str, dict]:
    """(chave do projeto de origem, norma). Número e ano são os do projeto: o cadastro não traz o número oficial da norma."""
    prop = p["propositura"]
    tipo = prop["tipo"]
    return f"{tipo['sigla']}-{prop['numero']}-{prop['ano']}", {
        "tipo": f"{titulo(tipo['descricao'])} {SITUACOES_NORMA[sit['id']]}", "numero": prop["numero"], "ano": prop["ano"], "data": sit["data"],
        "ementa": curta(p.get("ementa")), "situacao": sit["nome"], "idsDeputados": [str(p["iniciativa"]["parlamentar"]["id"])],
        "fonte": sit["linkDOE"] or f"{SITE}/projeto/{p['id']}", "idProcesso": p["id"]}


def registro_da_norma(chave: str, n: dict) -> Norma:
    return Norma(fonte_id=F_API, id_fonte=chave, url=n.get("fonte"), casa=CASA, tipo=n.get("tipo"), numero=None if n.get("numero") is None else str(n["numero"]),
                 ano=n.get("ano"), data=n.get("data"), ementa=n.get("ementa"), proposicao=chave,
                 detalhes={"situacao": n.get("situacao"), "idsDeputados": n.get("idsDeputados") or [], "idProcesso": n.get("idProcesso")})


# ---------------------------------------------------------------- coletor

class Legislativo:
    """Etapas legislativas da ALRN; misturada em `Coletor` (que fornece `self.json`, `self.gravar`, `self.hoje`...)."""

    _sessoes_plenarias: list[dict] | None = None
    _completas: set   # etapas que leram a completa nesta coleta (criado em `Coletor.__init__`)

    def etapas_legislativas(self) -> list:
        return [("deputados", self.coletar_deputados), ("projetos", self.coletar_projetos), ("tramitação", self.coletar_tramitacao),
                ("presença", self.coletar_presenca), ("votações", self.coletar_votacoes), ("contratos do órgão", self.coletar_orgao),
                ("pautas e atas", self.coletar_pautas_atas), ("normas", self.coletar_normas), ("completa", self.fechar_completa)]

    # ------------------------------------------------------------ rede

    def pegar(self, caminho: str, **params):
        return self.json(f"{API}/{caminho}", params=params or None, timeout=TIMEOUT)

    def paginas(self, caminho: str, **params):
        """Itens de `dados` de todas as páginas (pagina começa em 0), na ordem da API."""
        pagina = 0
        while True:
            d = self.pegar(caminho, pagina=pagina, tamanhoPagina=TAMANHO, **params)
            yield from d.get("dados", [])
            if len(d.get("dados", [])) < TAMANHO:
                return
            pagina += 1

    def sessoes_plenarias(self) -> list[dict]:
        """Reuniões realizadas de tipo plenário desde ANO_INICIAL (a API devolve da mais nova para a mais antiga); lidas uma vez por coleta."""
        if self._sessoes_plenarias is None:
            achadas = []
            for r in self.paginas("reuniao", situacao="R", tipoOrdenacao="DESC"):
                if (r.get("dataInicio") or "") < DESDE:
                    break
                if (r.get("tipoReuniao") or {}).get("id") in TIPO_PLENARIO:
                    achadas.append(r)
            self._sessoes_plenarias = achadas
        return self._sessoes_plenarias

    def _deputados(self) -> list[dict]:
        lista = comum.deputados(self)
        if not lista:
            raise RuntimeError("sem deputados gravados: a etapa de deputados ainda não rodou")
        return lista

    def _coletado(self, arquivo: str, ano: int | None) -> dict | None:
        return next((r for r in self.armazem.ler(CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)

    def _completa_lida(self, etapa: str) -> None:
        self._completas.add(etapa)

    def fechar_completa(self) -> None:
        """Só marca a leitura completa se projetos e normas a fizeram nesta coleta (cada uma testa `self.completa` antes)."""
        if self.completa and {"projetos", "normas"} <= self._completas:
            self.marcar_completa()

    def devido(self, visto: str, pid) -> bool:
        return (self.hoje - date.fromisoformat(visto)).days >= RELER_NORMA_DIAS + zlib.crc32(str(pid).encode()) % RELER_NORMA_DIAS

    # ------------------------------------------------------------ deputados

    def coletar_deputados(self) -> None:
        brutos = self.pegar("parlamentar")["dados"]
        deputados = [parlamentar(deputado(p), i) for i, p in enumerate(brutos)]
        if not deputados:
            raise RuntimeError("API sem deputados")
        self.substituir("parlamentar", None, deputados)
        print(f"RN: {len(deputados)} deputados")

    # ------------------------------------------------------------ projetos

    def projetos_do_deputado(self, d: dict, desde: str = DESDE) -> list[dict]:
        achados = []
        for ini in d["iniciativas"]:
            for p in self.paginas("processo", iniciativa=ini):
                if (p.get("dataEntrada") or "") < desde:
                    break
                if eh_projeto(p):
                    achados.append(p)
        return achados

    def coletar_projetos(self) -> None:
        deputados = self._deputados()
        hoje = self.hoje
        anos = range(ANO_INICIAL, hoje.year + 1)
        coletados = {ano: self._coletado("materias", ano) for ano in anos}
        incremental = not self.completa and all(coletados.values())
        desde = (date.fromisoformat(coletados[hoje.year]["coletado_em"]) - timedelta(days=1)).isoformat() if incremental else DESDE
        falhou: list[str] = []

        def um(d):
            try:
                return d["id"], self.projetos_do_deputado(d, desde)
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                falhou.append(d["id"])
                self.avisar(f"RN: projetos de {d['nome']}: {e}")
                return d["id"], []

        with ThreadPoolExecutor(EM_PARALELO) as ex:
            por_deputado = dict(ex.map(um, deputados))
        por_ano = montar_materias(por_deputado)
        juntar = incremental or bool(falhou)   # autores já gravados não se perdem se a leitura foi parcial
        nomes = {d["id"]: d["nome"] for d in deputados}
        registros: list[Registro] = []
        for ano, materias in por_ano.items():
            antigos = {r["id_fonte"]: r for r in self.armazem.ler(CHAVE, "proposicao", ano)} if juntar else {}
            for chave, m in materias.items():
                if chave in antigos:
                    ids = sorted({a["id_fonte"] for a in antigos[chave].get("autores") or []} | set(m["idsDeputados"]))
                    m = {**m, "idsAutores": ids, "idsDeputados": ids}
                registros.append(proposicao(chave, m, nomes))
        for ano in anos:
            completa_em = (coletados[ano] or {}).get("completa_em") if incremental else hoje
            registros.append(comum.coleta_arquivo("materias", ano, hoje, completa_em))
        self.gravar(registros)
        if not falhou and not incremental:
            self._completa_lida("projetos")
        total = sum(len(m) for m in por_ano.values())
        print(f"RN: {total} projetos em {len(por_ano)} anos" + (f" (lidos desde {desde})" if incremental else ""))

    # ------------------------------------------------------------ tramitação

    def coletar_tramitacao(self) -> None:
        """Um GET processo/<id>/tramitacao por projeto de deputado: o nunca lido primeiro, depois os em tramitação relidos a cada 7 a 13 dias
        (escalonado por id); arquivado, uma vez lido, não é relido."""
        hoje = self.hoje
        agora = hoje.isoformat()
        vistas = {r["item"]: r["dia"] for r in self.armazem.ler(CHAVE, "visto") if r["arquivo"] == "tramitacao"}
        alvos = {}
        for r in self.armazem.ler(CHAVE, "proposicao"):
            pid = id_do_processo(r.get("url"))
            if pid:
                alvos[pid] = (r.get("ano"), r["id_fonte"], r)
        novos = [pid for pid in alvos if pid not in vistas]
        velhos = [pid for pid, (_, _, r) in alvos.items() if pid in vistas and (r.get("detalhes") or {}).get("emTramitacao") and self.devido(vistas[pid], pid)]
        falhas = []

        def uma(pid):
            try:
                return pid, movimentos_da_tramitacao(self.pegar(f"processo/{pid}/tramitacao"))
            except PrazoEsgotado:
                raise
            except Exception:  # noqa: BLE001
                falhas.append(pid)
                return pid, None

        lidos = 0
        novas: dict[tuple, list[Tramitacao]] = {}
        marcas: list[Registro] = []
        try:
            with ThreadPoolExecutor(EM_PARALELO) as ex:
                for pid, movs in ex.map(uma, novos + velhos):
                    if movs is None:
                        continue
                    ano, chave, r = alvos[pid]
                    if movs:
                        novas[(ano, chave)] = tramitacoes(chave, ano, r.get("url"), movs)
                    marcas.append(comum.visto("tramitacao", pid, agora))
                    lidos += 1
        finally:
            for ano in {a for a, _ in novas}:
                trocadas = {c for a, c in novas if a == ano}
                mantidas = [t for t in self.armazem.ler_modelos(CHAVE, Tramitacao, ano) if t.proposicao not in trocadas]
                self.substituir("tramitacao", ano, mantidas + [t for (a, _), lista in novas.items() if a == ano for t in lista])
            self.gravar([*marcas, comum.coleta_arquivo("tramitacao_vistas", None, agora)])
        print(f"RN: tramitação de {lidos} projetos lida ({len(novos)} nunca lidos, {len(velhos)} relidos)")
        if falhas:
            self.avisar(f"RN: a API respondeu erro na tramitação de {len(falhas)} projetos (tentados de novo na próxima coleta)")

    # ------------------------------------------------------------ presença

    def coletar_presenca(self) -> None:
        ids = {d["id"] for d in self._deputados()}
        sessoes = self.sessoes_plenarias()
        hoje = self.hoje
        guardadas = {r["id_fonte"]: r for r in self.armazem.ler(CHAVE, "presenca_sessao")}
        falhas_antigas = {r["item"]: r["dia"] for r in self.armazem.ler(CHAVE, "falha") if r["arquivo"] == "presenca"}
        recentes = (hoje - timedelta(days=RENOVAR_FALHA_DIAS)).isoformat()
        # sessão antiga já lida não muda (as dos últimos dias são lidas de novo); com erro, só é tentada de novo depois de RENOVAR_FALHA_DIAS
        pendentes = [r for r in sessoes if (str(r["id"]) not in guardadas or (r["dataInicio"] or "") >= recentes)
                     and (hoje - date.fromisoformat(falhas_antigas.get(str(r["id"]), "2000-01-01"))).days >= RENOVAR_FALHA_DIAS]
        falhas: list[int] = []
        novas: list[PresencaSessao] = []

        def uma(r):
            try:
                registros = self.pegar(f"reuniao/presenca/{r['id']}")["dados"]
            except PrazoEsgotado:
                raise
            except Exception:  # noqa: BLE001
                falhas.append(r["id"])
                return None
            return PresencaSessao(fonte_id=F_API, id_fonte=str(r["id"]), url=f"{SITE}/evento-legislativo/{r['id']}", data=r["dataInicio"],
                                  registros=[{"id": x["id"], "evento": {"chave": (x.get("evento") or {}).get("chave")}} for x in registros])

        try:
            with ThreadPoolExecutor(EM_PARALELO) as ex:
                for x in ex.map(uma, pendentes):
                    if x:
                        novas.append(x)
                        guardadas[x.id_fonte] = x.model_dump(mode="json")
        finally:   # prazo esgotado no meio: o que já foi lido fica guardado para a próxima
            self.gravar(novas)
            atuais = {i: d for i, d in falhas_antigas.items() if i not in guardadas}
            atuais.update({str(i): hoje.isoformat() for i in falhas})
            self.substituir("falha", None, [comum.falha("presenca", i, d) for i, d in atuais.items()])
        lidas = [(guardadas[str(r["id"])]["data"], guardadas[str(r["id"])]["registros"]) for r in sessoes if str(r["id"]) in guardadas]
        soma = somar_presenca(lidas)
        itens = [presenca(pid, ano, c) for (pid, ano), c in sorted(soma.items()) if pid in ids]
        self.gravar([*itens, comum.coleta_arquivo("presenca", None, hoje)])
        print(f"RN: presença {len(itens)} registros em {len(lidas)} de {len(sessoes)} sessões plenárias ({len(pendentes)} lidas agora)")
        sem_presenca = [int(i) for i in atuais if int(i) in {r["id"] for r in sessoes}]
        if sem_presenca:
            self.avisar(f"RN: a API respondeu erro em {len(sem_presenca)} sessões plenárias (ids {min(sem_presenca)} a {max(sem_presenca)}), fora da presença")

    # ------------------------------------------------------------ votações

    def coletar_votacoes(self) -> None:
        ids = {d["id"] for d in self._deputados()}
        plenarias = {r["id"] for r in self.sessoes_plenarias()}
        candidatas = []
        for p in self.paginas("processo/ultimas-votacoes"):
            rv = p.get("resultadoVotacao") or {}
            if p.get("tipoVotacao") == "A" and (rv.get("dataSituacaoAbertura") or "") >= DESDE and (rv.get("reuniao") or {}).get("id") in plenarias:
                candidatas.append(p)
        existentes = {r["id_fonte"] for r in self.armazem.ler(CHAVE, "votacao")}
        sem_detalhe: list[str] = []

        def uma(p):
            vid = f"{p['id']}-{p['resultadoVotacao']['reuniao']['id']}"
            if vid in existentes:
                return vid, None
            try:
                return vid, votacao(p, self.pegar(f"processo/{p['id']}/detalhamento-votacao/{p['resultadoVotacao']['reuniao']['id']}"), ids)
            except PrazoEsgotado:
                raise
            except Exception:  # noqa: BLE001
                sem_detalhe.append(vid)
                return vid, None

        with ThreadPoolExecutor(EM_PARALELO) as ex:
            resultados = list(ex.map(uma, candidatas))
        registros: list[Registro] = []
        for vid, r in resultados:
            if r:
                registros += [*registros_da_votacao(vid, r[0]), materia_votada(*r)]
        self.gravar(registros)
        print(f"RN: {len(existentes) + sum(1 for _, r in resultados if r)} votações nominais de plenário ({len(candidatas)} votações abertas em sessões plenárias)")
        if sem_detalhe:
            self.avisar(f"RN: a API respondeu erro no detalhe de {len(sem_detalhe)} votações de plenário")

    # ------------------------------------------------------------ contratos e atas de registro de preços do órgão (PNCP)

    def orgao_do_ano(self, ano: int) -> None:
        if self.ano_encerrado("contrato", ano):
            return
        contratos = pncp.registros(self, "contratos", CNPJ_ORGAO, ano)
        time.sleep(pncp.PAUSA)
        atas = pncp.registros(self, "atas", CNPJ_ORGAO, ano)
        itens = pncp.itens_do_orgao(F_PNCP, contratos, atas, ano=ano)
        if not itens and any(True for _ in self.armazem.ler(CHAVE, "contrato", ano)):
            raise RuntimeError(f"PNCP devolveu lista vazia para {ano}; mantém o arquivo anterior")
        self.substituir("contrato", ano, itens)
        self.gravar([comum.coleta_arquivo("orgao", ano, self.hoje)])
        n_atas = sum(i.tipo == "ata" for i in itens)
        print(f"RN: {ano} contratos {len(itens) - n_atas} e atas de registro {n_atas} do órgão (PNCP)")

    def coletar_orgao(self) -> None:
        for ano in range(ANO_INICIAL, self.hoje.year + 1):
            try:
                self.orgao_do_ano(ano)
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"RN: contratos e atas de registro {ano}: {e}")
            time.sleep(pncp.PAUSA)

    # ------------------------------------------------------------ pautas e atas das sessões plenárias

    def ler_reuniao(self, r: dict, ids: set) -> list[dict]:
        por_fase = {fase: self.pegar("processo", reuniao=r["id"], faseReuniao=fase).get("dados") or [] for fase in (1, 2)}
        videos = self.pegar(f"legis-videos/reuniao/{r['id']}").get("dados") or []
        return [i for i in [item_pauta(r, processos_da_pauta(por_fase, ids)), *itens_ata(r, videos)] if i]

    def coletar_pautas_atas(self) -> None:
        ids = {d["id"] for d in self._deputados()}
        sessoes = self.sessoes_plenarias()
        hoje = self.hoje
        agora = hoje.isoformat()
        anos = range(ANO_INICIAL, hoje.year + 1)
        estado = {a: {"itens": {r["id_fonte"]: Sessao.model_validate(r) for r in self.armazem.ler(CHAVE, "sessao", a)},
                      "lidas": {r["item"]: r["dia"] for r in self.armazem.ler(CHAVE, "visto", a) if r["arquivo"] == "pautas"},
                      "falhas": {r["item"]: r["dia"] for r in self.armazem.ler(CHAVE, "falha", a) if r["arquivo"] == "pautas"}} for a in anos}
        recentes = (hoje - timedelta(days=RELER_PAUTAS_DIAS)).isoformat()
        recentes_falha = hoje - timedelta(days=RENOVAR_FALHA_DIAS)

        def ano_de(r):
            return int(r["dataInicio"][:4])

        pendentes = [r for r in sessoes if ano_de(r) in estado and (str(r["id"]) not in estado[ano_de(r)]["lidas"] or (r["dataInicio"] or "") >= recentes)
                     and date.fromisoformat(estado[ano_de(r)]["falhas"].get(str(r["id"]), "2000-01-01")) <= recentes_falha]

        def uma(r):
            try:
                return r, self.ler_reuniao(r, ids)
            except PrazoEsgotado:
                raise
            except Exception:  # noqa: BLE001
                return r, None

        try:
            with ThreadPoolExecutor(EM_PARALELO) as ex:
                for r, itens in ex.map(uma, pendentes):
                    e, rid, ano = estado[ano_de(r)], str(r["id"]), ano_de(r)
                    if itens is None:
                        e["falhas"][rid] = agora
                        continue
                    e["itens"] = {k: v for k, v in e["itens"].items() if v.detalhes.get("reuniao") != r["id"]}
                    for i in itens:
                        s = sessao_do_item(i, ano)
                        e["itens"][s.id_fonte] = s
                    e["lidas"][rid] = agora
                    e["falhas"].pop(rid, None)
        finally:
            for a, e in estado.items():
                self.substituir("sessao", a, e["itens"].values())
                self.substituir("visto", a, [comum.visto("pautas", i, d, a) for i, d in e["lidas"].items()])
                self.substituir("falha", a, [comum.falha("pautas", i, d, a) for i, d in e["falhas"].items()])
                self.gravar([comum.coleta_arquivo("pautas", a, agora)])
        todas = [i for e in estado.values() for i in e["itens"].values()]
        print(f"RN: pautas {sum(i.tipo == 'pauta' for i in todas)} e atas {sum(i.tipo == 'ata' for i in todas)} em {len(sessoes)} sessões plenárias "
              f"({len(pendentes)} lidas agora)")
        falhas = sum(len(e["falhas"]) for e in estado.values())
        if falhas:
            self.avisar(f"RN: pauta ou ata de {falhas} sessões plenárias respondeu erro; tentadas de novo em {RENOVAR_FALHA_DIAS} dias")

    # ------------------------------------------------------------ normas (projetos de deputado que viraram lei, decreto legislativo ou resolução)

    def candidatos_a_norma(self, ids: set, desde: str, ate: str) -> dict[int, dict]:
        achados = {}
        for tipo in TIPOS_NORMA:
            for p in self.paginas("processo", tipoPropositura=tipo, dataInicio=desde, dataFinal=ate):
                if eh_de_deputado(p, ids):
                    achados[p["id"]] = p
        return achados

    def coletar_normas(self) -> None:
        ids = {d["id"] for d in self._deputados()}
        hoje = self.hoje
        agora = hoje.isoformat()
        coletado = self._coletado("normas_vistas", None)
        vistos = {r["item"]: {"visto": r["dia"], "arquivado": (r.get("detalhes") or {}).get("arquivado", False),
                              **({"norma": True} if (r.get("detalhes") or {}).get("norma") else {})}
                  for r in self.armazem.ler(CHAVE, "visto") if r["arquivo"] == "normas"}
        completa = self.completa or not coletado
        desde = DESDE if completa else (date.fromisoformat(coletado["coletado_em"]) - timedelta(days=1)).isoformat()
        candidatas = self.candidatos_a_norma(ids, desde, f"{hoje.year}-12-31")
        fila = [pid for pid, p in candidatas.items() if str(pid) not in vistos
                or (p.get("dataArquivamento") and not vistos[str(pid)]["arquivado"] and not vistos[str(pid)].get("norma"))]
        pedidos = set(fila)
        fila += [int(pid) for pid, v in vistos.items() if int(pid) not in pedidos and not v["arquivado"] and not v.get("norma") and self.devido(v["visto"], pid)]
        achadas, falhas = 0, []
        novos: list[Registro] = []

        def uma(pid):
            try:
                sit = situacao_da_norma(self.pegar(f"processo/{pid}/tramitacao"))
                if not sit:
                    return pid, None
                return pid, norma(candidatas.get(pid) or self.pegar(f"processo/{pid}"), sit)
            except PrazoEsgotado:
                raise
            except Exception:  # noqa: BLE001
                falhas.append(pid)
                return pid, None

        try:
            with ThreadPoolExecutor(EM_PARALELO) as ex:
                for pid, n in ex.map(uma, fila):
                    if pid in falhas:
                        continue
                    antigo = vistos.get(str(pid)) or {}
                    arquivado = bool(candidatas[pid].get("dataArquivamento")) if pid in candidatas else antigo.get("arquivado", False)
                    novos.append(comum.visto("normas", pid, agora, arquivado=arquivado, **({"norma": True} if n else {})))
                    if n:
                        novos.append(registro_da_norma(*n))
                        achadas += 1
        finally:
            completa_em = agora if completa else (coletado or {}).get("completa_em")
            self.gravar(novos)
            anos = {int(r["data"][:4]) if r.get("data") else r.get("ano") for r in self.armazem.ler(CHAVE, "norma")}
            self.gravar([comum.coleta_arquivo("normas", a, agora) for a in sorted(a for a in anos if a)]
                        + [comum.coleta_arquivo("normas_vistas", None, agora, completa_em)])
        if completa and not falhas:
            self._completa_lida("normas")
        total = sum(1 for _ in self.armazem.ler(CHAVE, "norma"))
        print(f"RN: {total} normas de autoria de deputado ({achadas} novas; {len(fila)} projetos lidos de {len(vistos)} acompanhados)"
              + ("" if completa else f" (lista desde {desde})"))
        if falhas:
            self.avisar(f"RN: a API respondeu erro na tramitação de {len(falhas)} projetos (tentados de novo na próxima coleta)")


# ---------------------------------------------------------------- contratos (amostras reduzidas das respostas reais)

def _sem_cpf(o):
    if isinstance(o, dict):
        return {k: _sem_cpf(v) for k, v in o.items() if k != "cpf"}
    if isinstance(o, list):
        return [_sem_cpf(i) for i in o]
    return o


def campos_vazios(obj: dict, campos, rotulo: str, vazios=(None, "", [], {})) -> list[str]:
    return [f"{rotulo} sem {c}" for c in campos if obj.get(c) in vazios]


def conferir_deputados(registro):
    falhas = []
    if not registro["parlamentar"]:
        return ["parlamentar sem deputados"], []
    for p in registro["parlamentar"]:
        d = deputado(p)
        falhas += campos_vazios(d, ("id", "nome", "nomeCivil", "partido"), "deputado")
        if not d["iniciativas"]:
            falhas.append("deputado sem iniciativa PARLAMENTAR")
    return falhas, []


def conferir_projetos(registro):
    projetos = [p for p in registro["processos"] if eh_projeto(p)]
    if not projetos:
        return ["processo sem nenhum projeto na amostra"], []
    falhas = []
    for p in projetos:
        _, m = materia(p, ["1"])
        falhas += campos_vazios(m, ("tipo", "numero", "ano", "ementa", "dataApresentacao"), "projeto")
    return falhas, []


def conferir_presenca(registro):
    falhas = []
    if not any((r.get("tipoReuniao") or {}).get("id") in TIPO_PLENARIO for r in registro["reunioes"]):
        falhas.append("lista de reuniões sem sessão plenária")
    soma = somar_presenca([("2026-01-01", registro["presenca"])])
    if not soma:
        falhas.append("presença sem deputados")
    if not any(c["presente"] for c in soma.values()):
        falhas.append("nenhum presente na sessão de amostra")
    return falhas, []


def conferir_votacao(registro):
    ids = {str(v["parlamentar"]["id"]) for v in registro["detalhe"]["votacao"]["dados"]}
    r = votacao(registro["processo"], registro["detalhe"], ids)
    if not r:
        return ["votação de amostra sem votos reconhecidos"], []
    falhas = []
    v, m = r
    falhas += campos_vazios(v, ("data", "idMateria", "resultado", "sim"), "votação", vazios=(None,))
    if not m["ementa"]:
        falhas.append("matéria votada sem ementa")
    return falhas, []


def conferir_orgao(registro):
    falhas = []
    itens = pncp.itens_do_orgao(F_PNCP, registro["contratos"], registro["atas"])
    if not any(i.tipo == "contrato" for i in itens):
        falhas.append("PNCP /contratos sem contrato do órgão no ano")
    if not any(i.tipo == "ata" for i in itens):
        falhas.append("PNCP /atas sem ata de registro de preços do órgão no ano")
    for r in registro["contratos"]:
        falhas += campos_vazios(r, ("numeroControlePNCP", "objetoContrato", "valorGlobal", "dataVigenciaInicio", "dataVigenciaFim", "niFornecedor",
                                    "nomeRazaoSocialFornecedor"), "contrato", vazios=(None, ""))
    for r in registro["atas"]:
        falhas += campos_vazios(r, ("numeroControlePNCPAta", "numeroAtaRegistroPreco", "objetoContratacao", "vigenciaInicio", "vigenciaFim"), "ata", vazios=(None, ""))
    falhas += ["contrato ou ata sem link do PNCP" for i in itens if not i.url or i.url == pncp.SITE]
    return falhas, []


def conferir_pauta(registro):
    falhas = []
    ids = {str(p["iniciativa"]["parlamentar"]["id"]) for lista in registro["fases"].values() for p in lista if (p.get("iniciativa") or {}).get("parlamentar")}
    processos = processos_da_pauta({int(f): lista for f, lista in registro["fases"].items()}, ids)
    item = item_pauta(registro["reuniao"], processos)
    if not item:
        return ["pauta da sessão sem processos"], []
    falhas += campos_vazios(item, ("titulo", "data", "fonte"), "pauta")
    for p in processos:
        falhas += campos_vazios(p, ("id", "tipo", "numero", "ano", "ementa"), "processo da pauta")
    if not any(p["idDeputado"] for p in processos):
        falhas.append("nenhum processo da pauta com iniciativa de deputado")
    return falhas, []


def conferir_atas(registro):
    itens = itens_ata(registro["reuniao"], registro["videos"])
    if not itens:
        return ["legis-videos sem ata (campos ata e hash)"], []
    return campos_vazios(itens[0], ("titulo", "data", "fonte"), "ata"), []


def conferir_normas(registro):
    falhas = []
    sit = situacao_da_norma(registro["tramitacao"])
    if not sit:
        return ["tramitação sem situação de lei sancionada ou promulgada (ids 26, 27, 127, 128)"], []
    chave, n = norma(registro["processo"], sit)
    falhas += campos_vazios(n, ("tipo", "numero", "ano", "data", "ementa", "situacao", "fonte"), "norma")
    if not registro["lista"] or not all((p.get("iniciativa") or {}).get("tipo") for p in registro["lista"]):
        falhas.append("lista de processos por tipo sem iniciativa")
    return falhas, []


PROCESSO_NORMA = 51724

CONTRATOS_LEGISLATIVO = [
    {"nome": "estadual_rn_deputados", "fonte": f"{API}/parlamentar", "buscar": None, "usados": [], "html": conferir_deputados},
    {"nome": "estadual_rn_projetos", "fonte": f"{API}/processo", "buscar": None, "usados": [], "html": conferir_projetos},
    {"nome": "estadual_rn_presenca", "fonte": f"{API}/reuniao", "buscar": None, "usados": [], "html": conferir_presenca},
    {"nome": "estadual_rn_votacao", "fonte": f"{API}/processo/ultimas-votacoes", "buscar": None, "usados": [], "html": conferir_votacao},
    {"nome": "estadual_rn_orgao", "fonte": f"{pncp.API}/contratos", "buscar": None, "usados": [], "html": conferir_orgao},
    {"nome": "estadual_rn_pauta", "fonte": f"{API}/processo?reuniao=", "buscar": None, "usados": [], "html": conferir_pauta},
    {"nome": "estadual_rn_atas", "fonte": f"{API}/legis-videos/reuniao", "buscar": None, "usados": [], "html": conferir_atas},
    {"nome": "estadual_rn_normas", "fonte": f"{API}/processo/{PROCESSO_NORMA}/tramitacao", "buscar": None, "usados": [], "html": conferir_normas},
]
