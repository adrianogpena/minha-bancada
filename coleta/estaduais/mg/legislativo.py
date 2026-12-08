"""Assembleia de Minas Gerais (ALMG), parte legislativa: deputados e proposições.

Porte de `scripts/coletar_estadual_mg.py`. Fonte: API pública de dados abertos (`comum.API`, JSON, sem login). O portal pede no máximo 2
requisições simultâneas e 1 s entre elas, com bloqueio sem aviso: o ritmo vem de `fontes/estaduais-mg.yaml` (conexões 2, pausa 1 s).

- `deputados`: `deputados/em_exercicio` (id, nome, partido) e `deputados/lista_telefonica` (nome civil, e-mail); troca a lista toda. Lista vazia: avisa e
  as outras etapas não rodam (a lista anterior fica).
- `proposicoes`: `proposicoes/pesquisa/direcionada?ini=&fim=&tp=100&p=` (uma janela por mês: a API só pagina até 10 mil resultados; autores no campo
  `autor`: "Deputado Fulano   PARTIDO"; texto em `ementa`, ou em `assunto` nos tipos sem ementa). Com `ord=3` a lista vem da última ação mais recente
  para a mais antiga (`dataUltimaAcao`): a coleta diária lê só as primeiras páginas, até chegar na data da coleta anterior (com 1 dia de folga), e a
  completa, por janelas mensais, só se repete a cada `RENOVAR_COMPLETA_DIAS`. Ano anterior ao passado com arquivo não é lido de novo na completa.

Não existe na API (Swagger conferido): remuneração, presença e votações nominais. A ALMG não publica salários nominais.
Não coletado: foto (a API não traz URL), comissões, pronunciamentos, reuniões do plenário.
"""

import re
from datetime import date, timedelta

from coleta.base import PrazoEsgotado
from coleta.estaduais.mg import comum
from coleta.estaduais.mg.comum import API, PROPOSICOES_PAGINA, TIMEOUT, UF
from nucleo import normalizar

TAMANHO_PAGINA = 100
PRIMEIRO_ANO_PROPOSICOES = 2023
LIMITE_EMENTA = 400
ORDEM_ULTIMA_ACAO = 3


def montar_deputados(em_exercicio: list[dict], telefonica: list[dict]) -> list[dict]:
    por_id = {t["id"]: t for t in telefonica}
    deputados = []
    for d in em_exercicio:
        t = por_id.get(d["id"], {})
        deputados.append({"id": str(d["id"]), "nome": normalizar.nome_limpo(d["nome"]), "nomeCivil": t.get("nomeServidor") or None, "foto": None,
                          "email": comum.email(t.get("email")), "titular": True, "partido": comum.sigla_partido(d.get("partido")),
                          "fonte": f"{API}/deputados/{d['id']}?formato=json"})
    return deputados


def autores_deputados(autor: str) -> list[str]:
    nomes = []
    for linha in (autor or "").splitlines():
        m = re.match(r"\s*Deputad[oa]\s+(.+)", linha)
        if m:
            nomes.append(re.split(r"\s{2,}", m.group(1).strip())[0].strip())
    return nomes


def proposicao_url(item: dict) -> str:
    return f"{PROPOSICOES_PAGINA}?tipo={item.get('siglaTipoProjeto')}&num={item.get('numero')}&ano={item.get('ano')}"


def movimentos(item: dict) -> list[dict]:
    """listaHistoricoTramitacoes -> [{data, texto, orgao}] em ordem de passo; sem texto nem local, o passo não entra."""
    achados = sorted(item.get("listaHistoricoTramitacoes") or [], key=lambda h: h.get("passo") or 0)
    return [{"data": normalizar.data_iso(h.get("data")), "texto": " ".join(h["historico"].split()) if h.get("historico") else h["local"],
             **({"orgao": h["local"]} if h.get("historico") and h.get("local") else {})}
            for h in achados if h.get("historico") or h.get("local")]


def janelas_do_ano(ano: int, hoje: date) -> list[tuple[str, str]]:
    """Uma janela de publicação por mês (AAAAMMDD): a API corta a paginação em 10 mil resultados por consulta."""
    janelas = []
    for mes in range(1, 13):
        inicio = date(ano, mes, 1)
        if inicio > hoje:
            break
        fim = date(ano + (mes == 12), mes % 12 + 1, 1).toordinal() - 1
        janelas.append((inicio.strftime("%Y%m%d"), date.fromordinal(fim).strftime("%Y%m%d")))
    return janelas


def juntar_alteradas(por_ano: dict, novas: dict) -> None:
    """Põe cada matéria nova ou alterada no arquivo do ano de publicação, tirando a versão antiga de onde estiver."""
    for chave, m in novas.items():
        ano = comum.ano_do_arquivo(chave, m)
        if ano not in por_ano:
            continue
        for materias_ano in por_ano.values():
            materias_ano.pop(chave, None)
        por_ano[ano][chave] = m


class Legislativo:
    """Etapas legislativas do `Coletor`; precisa de `self.json`, `self.ligar`, `self.armazem`, `self.hoje` e `self.RENOVAR_COMPLETA_DIAS`."""

    _sem_deputados = False

    def pegar(self, caminho: str, **params) -> dict:
        return self.json(f"{API}/{caminho}", params={"formato": "json", **params}, timeout=TIMEOUT)

    def etapas_legislativas(self):
        return [("deputados", self.deputados), ("proposicoes", self.proposicoes)]

    # ------------------------------------------------------------ deputados

    def deputados(self) -> None:
        em_exercicio = self.pegar("deputados/em_exercicio").get("list") or []
        telefonica = self.pegar("deputados/lista_telefonica").get("list") or []
        if not em_exercicio:
            self._sem_deputados = True
            self.avisar("MG: lista de deputados vazia")
            return
        deputados = montar_deputados(em_exercicio, telefonica)
        self.substituir("parlamentar", None, [comum.parlamentar(d, i) for i, d in enumerate(deputados)])

    def deputados_gravados(self) -> list[dict]:
        if self._sem_deputados:
            return []
        deputados = comum.deputados(self.armazem)
        if not deputados:
            self.avisar("MG: sem deputados gravados")
        return deputados

    # ------------------------------------------------------------ proposições

    def materias(self, itens: list[dict], deputados: list[dict]) -> dict:
        nomes = sorted({a for i in itens for a in autores_deputados(i.get("autor"))})
        ids = self.ligar(nomes, deputados, uf=UF) if nomes else {}
        achadas = {}
        for i in itens:
            autores = sorted({ids[a] for a in autores_deputados(i.get("autor")) if a in ids})
            if not autores:
                continue
            ementa = " ".join((i.get("ementa") or i.get("assunto") or "").split())
            if len(ementa) > LIMITE_EMENTA:
                ementa = ementa[:LIMITE_EMENTA].rsplit(" ", 1)[0] + "..."
            url = proposicao_url(i)
            numero, ano = str(i.get("numero") or ""), str(i.get("ano") or "")
            achadas[f"{i['siglaTipoProjeto']}-{numero}-{ano}"] = {
                "tipo": i["siglaTipoProjeto"], "tipoDescricao": i.get("tipoProjeto"), "numero": int(numero) if numero.isdigit() else None,
                "ano": int(ano) if ano.isdigit() else None, "dataApresentacao": normalizar.data_iso(i.get("dataPublicacao")), "ementa": ementa,
                "situacao": i.get("situacao"), "emTramitacao": (i.get("dominio") == "Tramitação") if i.get("dominio") else None,
                "linkTexto": url, **({"movimentos": mov} if (mov := movimentos(i)) else {}), "idsAutores": autores, "idsDeputados": autores, "fonte": url}
        return achadas

    def proposicoes_da_janela(self, ini: str, fim: str) -> list[dict]:
        itens, pagina = [], 1
        while True:
            r = self.pegar("proposicoes/pesquisa/direcionada", ini=ini, fim=fim, tp=TAMANHO_PAGINA, p=pagina)["resultado"]
            if r.get("erro"):
                raise RuntimeError(f"erro na página {pagina} de {ini}-{fim}")
            itens += r.get("listaItem") or []
            if len(r.get("listaItem") or []) < TAMANHO_PAGINA or len(itens) >= r.get("noOcorrencias", 0):
                return itens
            pagina += 1

    def proposicoes_do_ano(self, ano: int) -> list[dict]:
        itens = []
        for ini, fim in janelas_do_ano(ano, self.hoje):
            itens += self.proposicoes_da_janela(ini, fim)
        return itens

    def proposicoes_alteradas(self, desde: date) -> list[dict]:
        """Proposições com última ação a partir de `desde` (menos 1 dia de folga): a lista vem ordenada por `dataUltimaAcao`, da mais recente para a mais antiga."""
        limite = (desde - timedelta(days=1)).isoformat()
        itens, pagina = [], 1
        while True:
            r = self.pegar("proposicoes/pesquisa/direcionada", ini=f"{PRIMEIRO_ANO_PROPOSICOES}0101", fim=self.hoje.strftime("%Y%m%d"),
                           tp=TAMANHO_PAGINA, p=pagina, ord=ORDEM_ULTIMA_ACAO)["resultado"]
            if r.get("erro"):
                raise RuntimeError(f"erro na página {pagina} das alteradas")
            lista = r.get("listaItem") or []
            for i in lista:
                if (normalizar.data_iso(i.get("dataUltimaAcao")) or limite) < limite:
                    return itens
                itens.append(i)
            if len(lista) < TAMANHO_PAGINA or len(itens) >= r.get("noOcorrencias", 0):
                return itens
            pagina += 1

    def gravar_ano(self, ano: int, materias: dict, deputados: list[dict], completa_em: str | None) -> None:
        """Troca o ano inteiro (proposições e tramitações) e guarda quando foi lido."""
        nomes = {d["id"]: d["nome"] for d in deputados}
        proposicoes, andamentos = comum.registros_do_ano(materias, nomes, ano)
        self.substituir("proposicao", ano, proposicoes)
        self.substituir("tramitacao", ano, andamentos)
        self.gravar([comum.coleta_arquivo("materias", ano, self.hoje.isoformat(), completa_em)])

    def proposicoes(self) -> None:
        deputados = self.deputados_gravados()
        if not deputados:
            return
        hoje = self.hoje
        anos = list(range(PRIMEIRO_ANO_PROPOSICOES, hoje.year + 1))
        metas = {ano: comum.metadados(self.armazem, "materias", ano) for ano in anos}
        ultimo = metas[hoje.year]
        completa_em = ultimo.get("completaEm")
        if (all(metas.values()) and completa_em and ultimo.get("coletadoEm")
                and (hoje - date.fromisoformat(completa_em)).days < self.RENOVAR_COMPLETA_DIAS):
            self._incremental(anos, metas, deputados)
        else:
            self._completa_de_proposicoes(anos, metas, deputados)

    def _incremental(self, anos: list[int], metas: dict, deputados: list[dict]) -> None:
        try:
            itens = self.proposicoes_alteradas(date.fromisoformat(metas[self.hoje.year]["coletadoEm"]))
            antes = {ano: comum.materias_do_ano(self.armazem, ano) for ano in anos}
            por_ano = {ano: dict(m) for ano, m in antes.items()}
            juntar_alteradas(por_ano, self.materias(itens, deputados))
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            self.avisar(f"MG: proposições alteradas: {type(e).__name__}: {str(e)[:120]}")
            return
        for ano, achadas in por_ano.items():
            if ano == self.hoje.year or achadas != antes[ano]:
                self.gravar_ano(ano, achadas, deputados, metas[ano].get("completaEm"))

    def _completa_de_proposicoes(self, anos: list[int], metas: dict, deputados: list[dict]) -> None:
        falhas = 0
        for ano in anos:
            if metas[ano] and ano < self.hoje.year - 1:
                continue
            try:
                achadas = self.materias(self.proposicoes_do_ano(ano), deputados)
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                falhas += 1
                self.avisar(f"MG: proposições {ano}: {type(e).__name__}: {str(e)[:120]}")
                continue
            self.gravar_ano(ano, achadas, deputados, self.hoje.isoformat())
        if not falhas:
            self.marcar_completa()
