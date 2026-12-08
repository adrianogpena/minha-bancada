"""Assembleia Legislativa de Pernambuco (Alepe), fora do SAPL: deputados, verba indenizatória, proposições, gabinete e contratos do órgão.

Fontes (abertas, sem login): lista da legislatura e verba no portal `www.alepe.pe.gov.br/servicos/transparencia`; em exercício, proposições (XML), servidores e
contratos na API `dadosabertos.alepe.pe.gov.br`. Não existe remuneração por pessoa, presença nem votação nas fontes abertas.
Os módulos `legado*.py` devolvem os arquivos antigos de `dados/estaduais/PE/`.

Etapas: `deputados`, `verbas`, `proposições`, `gabinete`, `contratos do órgão` e `concluir` (última). Incremental: verba lê os meses que faltam e os `MESES_RECENTES`
últimos; proposições releem o ano inteiro (a API filtra por ano, não por data de alteração); gabinete e contratos são lidos inteiros (uma chamada). Ano anterior
ao passado já lido não é baixado de novo. A releitura completa (a cada `RENOVAR_COMPLETA_DIAS`) refaz todos os meses da verba.
"""

import re
from concurrent.futures import ThreadPoolExecutor

from coleta.base import Coletor as Base
from coleta.base import PrazoEsgotado, meses_recentes
from coleta.estaduais.pe import comum
from coleta.estaduais.pe.comum import CHAVE, UF


def _coletor():
    return Coletor()


def _contrato_deputados(ctx):
    c = _coletor()
    return {"lista": comum.baixar_json(c, comum.DEPUTADOS_URL)[:2], "parlamentares": comum.baixar_json(c, comum.PARLAMENTARES_URL)[:2]}


def _conferir_deputados(registro):
    falhas = []
    for d in registro["lista"]:
        falhas += [f"deputados.php sem {campo}" for campo in ("id", "nome", "partido", "email", "foto") if campo not in d]
    for p in registro["parlamentares"]:
        falhas += comum.campos_vazios(p, ("nomeParlamentar", "partido"), "parlamentares")
    return falhas or ([] if registro["lista"] and registro["parlamentares"] else ["lista vazia"]), []


def _contrato_verba(ctx):
    c = _coletor()
    ano = c.hoje.year - 1
    meses = comum.baixar_json(c, comum.MESES_URL, dep="4508", ano=ano)
    lancamentos = comum.baixar_json(c, comum.LANCAMENTOS_URL, dep="4508", ano=ano, mes=meses[0]["mes"])[:2]
    return {"ano": ano, "meses": meses[:2], "lancamentos": lancamentos, "notas": comum.baixar_json(c, comum.NOTAS_URL, docid=lancamentos[0]["docid"])[:2],
            "rubricas": comum.baixar_json(c, comum.RUBRICAS_URL, ano=ano)[:3]}


def _conferir_verba(registro):
    falhas = []
    if not registro["meses"] or "mes" not in registro["meses"][0]:
        falhas.append("dep-meses sem mes")
    for linha in registro["lancamentos"]:
        falhas += comum.campos_vazios(linha, ("docid", "numero", "tipo", "total"), "lançamento", vazios=(None, ""))
        if linha.get("tipo") not in comum.TIPOS_LANCAMENTO:
            falhas.append(f"tipo de lançamento novo: {linha.get('tipo')}")
    if not registro["lancamentos"]:
        falhas.append("nenhum lançamento")
    for n in registro["notas"]:
        falhas += comum.campos_vazios(n, ("rubrica", "data", "cnpj", "empresa", "valor"), "nota", vazios=(None, ""))
    for r in registro["rubricas"]:
        falhas += comum.campos_vazios(r, ("numero_categoria", "nome_categoria"), "rubrica", vazios=(None, ""))
    return falhas, []


def _contrato_proposicoes(tipo):
    def buscar(ctx):
        c = _coletor()
        texto = c.baixar(f"{comum.API}/proposicoes/{tipo}/", params={"formato": "json", "ano": c.hoje.year}, timeout=120).decode("utf-8")
        tag = comum.TAG_PROPOSICAO[tipo]
        achados = re.findall(rf"<{tag} .*?</{tag}>", texto, re.S)
        com_deputado = [a for a in achados if 'tipo="DEPUTADO"' in a]
        return {"xml": "<?xml version='1.0' encoding='utf-8'?>\n<{}s>{}</{}s>".format(tag, "".join(com_deputado[:2]), tag)}
    return buscar


def _conferir_proposicoes(tipo):
    def conferir(registro):
        itens = comum.parse_proposicoes(registro["xml"].encode("utf-8"), tipo)
        falhas = [] if itens else ["nenhuma proposição"]
        for i in itens:
            falhas += comum.campos_vazios(i, ("docid", "numero", "ano", "ementa", "data"), "proposição")
            if not i["autores"]:
                falhas.append("proposição sem autor deputado")
        return falhas, []
    return conferir


CONTRATOS = [
    {"nome": "estadual_pe_deputados", "fonte": comum.DEPUTADOS_URL, "buscar": _contrato_deputados, "html": _conferir_deputados},
    {"nome": "estadual_pe_verba", "fonte": comum.VERBA_PAGINA, "buscar": _contrato_verba, "html": _conferir_verba},
    *({"nome": f"estadual_pe_{t}", "fonte": f"{comum.API}/proposicoes/{t}/", "buscar": _contrato_proposicoes(t), "html": _conferir_proposicoes(t)}
      for t in comum.TIPOS_PROPOSICAO),
]


def _erro_de_conexao(e: Exception) -> bool:
    return any(k.__name__ == "ConnectionError" for k in type(e).__mro__)


class Coletor(Base):
    CHAVE = CHAVE
    UF = UF
    CONTRATOS = CONTRATOS
    portal_no_ar = True   # a verba vem do portal, que às vezes não aceita conexão (visto no GitHub Actions); as proposições não

    def falhou(self, etapa: str, e: Exception) -> None:
        """Falha de uma parte da etapa: avisa (com a chave, para a releitura completa não valer) e deixa as outras seguirem."""
        if isinstance(e, PrazoEsgotado):
            raise e
        self.avisar(f"{CHAVE}: {etapa}: {type(e).__name__}: {str(e)[:120]}")

    def deputados(self) -> None:
        try:
            lista = comum.baixar_json(self, comum.DEPUTADOS_URL)
            lidos = comum.montar_deputados(lista, comum.baixar_json(self, comum.PARLAMENTARES_URL), self.ligar)
        except Exception as e:  # noqa: BLE001
            self.falhou("lista de deputados", e)
            self.portal_no_ar = not _erro_de_conexao(e)
            lidos = []
        if lidos:
            self.substituir("parlamentar", None, [comum.parlamentar(d, n) for n, d in enumerate(lidos)])
            sem_id = [d["nome"] for d in lidos if d["id"].startswith("sem-")]
            if sem_id:
                self.avisar(f"PE: sem id na lista da legislatura (sem verba): {', '.join(sem_id)}")
        elif comum.deputados(self):
            self.avisar("PE: usando a lista de deputados da coleta anterior")
        else:
            self.avisar(f"{CHAVE}: lista de deputados vazia")
            return
        print(f"PE: {len(comum.deputados(self))} deputados")

    def _com_deputados(self, etapa: str) -> list[dict] | None:
        deputados = comum.deputados(self)
        if not deputados:
            self.avisar(f"{CHAVE}: {etapa}: sem deputados gravados")
            return None
        return deputados

    # ------------------------------------------------------------ verba indenizatória

    def verba_do_mes(self, id_deputado: str, ano: int, mes: int, rubricas: dict) -> list[dict]:
        itens = []
        for linha in comum.baixar_json(self, comum.LANCAMENTOS_URL, dep=id_deputado, ano=ano, mes=mes):
            notas = comum.baixar_json(self, comum.NOTAS_URL, docid=linha["docid"])
            itens += comum.itens_verba(linha, notas, id_deputado, ano, mes, rubricas)
        return itens

    def verba_do_ano(self, deputados: list[dict], ano: int) -> list[dict]:
        rubricas = {r["numero_categoria"]: r["nome_categoria"] for r in comum.baixar_json(self, comum.RUBRICAS_URL, ano=ano)}
        existentes = [] if self.completa else [comum.item_verba(r) for r in self.armazem.ler(CHAVE, "despesa", ano)]
        novos = meses_recentes(self.hoje, comum.MESES_RECENTES)
        itens = [i for i in existentes if (ano, i["mes"]) not in novos]
        guardados = {(i["idDeputado"], i["mes"]) for i in itens}

        def um(d):
            achados = []
            for m in comum.baixar_json(self, comum.MESES_URL, dep=d["id"], ano=ano):
                mes = int(m["mes"])
                if (d["id"], mes) not in guardados:
                    achados += self.verba_do_mes(d["id"], ano, mes, rubricas)
            return achados

        with ThreadPoolExecutor(max_workers=comum.EM_PARALELO) as pool:
            for achados in pool.map(um, [d for d in deputados if not d["id"].startswith("sem-")]):
                itens += achados
        return comum.ordenar_verbas(itens)

    def verbas(self) -> None:
        if not self.portal_no_ar:
            self.avisar(f"{CHAVE}: verbas: portal fora do ar; mantém os arquivos anteriores")
            return
        deputados = self._com_deputados("verbas")
        if deputados is None:
            return
        for ano in range(comum.PRIMEIRO_ANO, self.hoje.year + 1):
            if comum.encerrado(self, "verbas", ano):
                continue
            try:
                itens = self.verba_do_ano(deputados, ano)
                self.substituir("despesa", ano, comum.despesas(itens, ano))
                self.gravar([comum.coleta_arquivo("verbas", ano, self.hoje)])
                print(f"PE: {ano} verba {len(itens)} notas")
            except Exception as e:  # noqa: BLE001
                self.falhou(f"verba {ano}", e)

    # ------------------------------------------------------------ proposições

    def proposicoes_do_ano(self, deputados: list[dict], ano: int) -> int:
        achadas = {}
        for tipo in comum.TIPOS_PROPOSICAO:
            props = comum.baixar_proposicoes(self, ano, tipo)
            nomes = sorted({a for p in props for a in p["autores"]})
            achadas.update(comum.materias(props, self.ligar(nomes, deputados) if nomes else {}, tipo))
        por_id = {d["id"]: d["nome"] for d in deputados}
        self.substituir("proposicao", ano, [comum.proposicao(k, m, por_id, ano) for k, m in achadas.items()])
        self.gravar([comum.coleta_arquivo("materias", ano, self.hoje)])
        return len(achadas)

    def proposicoes(self) -> None:
        deputados = self._com_deputados("proposições")
        if deputados is None:
            return
        for ano in range(comum.PRIMEIRO_ANO, self.hoje.year + 1):
            if comum.encerrado(self, "materias", ano):
                continue
            try:
                print(f"PE: {ano} proposições {self.proposicoes_do_ano(deputados, ano)}")
            except Exception as e:  # noqa: BLE001
                self.falhou(f"proposições {ano}", e)

    # ------------------------------------------------------------ gabinete e contratos do órgão

    def gabinete(self) -> None:
        deputados = self._com_deputados("gabinete")
        if deputados is None:
            return
        itens = comum.servidores_do_gabinete(comum.baixar_json(self, comum.SERVIDORES_URL), deputados, self.ligar)
        if not itens:
            raise RuntimeError("nenhum servidor ligado a gabinete de deputado; mantém o arquivo anterior")
        self.substituir("servidor", None, comum.servidores(itens))
        self.gravar([comum.coleta_arquivo("gabinete", None, self.hoje)])
        print(f"PE: gabinetes {len(itens)} servidores de {len({i['idDeputado'] for i in itens})} deputados")

    def orgao(self) -> None:
        por_ano = comum.contratos_por_ano(comum.baixar_json(self, comum.CONTRATOS_URL))
        if not por_ano:
            raise RuntimeError("API de contratos devolveu lista vazia; mantém os arquivos anteriores")
        for ano, itens in por_ano.items():
            self.substituir("contrato", ano, [comum.contrato(i, ano) for i in itens.values()])
            self.gravar([comum.coleta_arquivo("orgao", ano, self.hoje)])
        print(f"PE: contratos do órgão {sum(len(i) for i in por_ano.values())} em {len(por_ano)} anos")

    def concluir(self) -> None:
        """Última etapa: a releitura completa só vale como feita se nenhuma etapa falhou (aviso da base, "<chave>: <etapa>: erro"); aviso de dado não conta."""
        if self.completa and not any(a.startswith(f"{CHAVE}:") for a in self.avisos):
            self.marcar_completa()

    def etapas(self):
        return [("deputados", self.deputados), ("verbas", self.verbas), ("proposições", self.proposicoes), ("gabinete", self.gabinete),
                ("contratos do órgão", self.orgao), ("concluir", self.concluir)]
