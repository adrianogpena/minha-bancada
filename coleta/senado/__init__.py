"""Senado e legislaturas: senadores, votações nominais, autorias e detalhe das matérias, cota (CEAPS), recursos, aposentados, ficha,
atividade e quem exerceu mandato desde a 55ª legislatura (API de Dados Abertos e dados abertos administrativos do Senado).

Porte da parte do Senado de `scripts/coletar_congresso.py` e de `scripts/coletar_legislaturas.py`. O Senado responde 503 quando apertado:
duas conexões por vez (`conexoes: 2` em `fontes/senado.yaml`). Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma):

- `senadores`: `/senador/lista/atual.json` -> `Parlamentar` (casa `senado`; o resto de senado.json em `detalhes`). Refeito inteiro.
- `votacoes`: `/votacao` por ano desde 2023 -> `Votacao` e um `Voto` por senador (`detalhes.rotulo` guarda a sigla e a descrição como o Senado
  publicou, para reclassificar sem consultar de novo). Ano anterior ao passado já gravado não é lido; os outros são relidos por inteiro
  (e todos, na releitura completa a cada `RENOVAR_COMPLETA_DIAS` dias). A orientação das lideranças fica em `detalhes.orientacoes`.
- `orientacoes`: `/plenario/votacao/orientacaoBancada/{AAAAMMDD}`, uma consulta por dia de sessão sem orientação (até 300 por execução).
- `autorias`: `/processo?codigoParlamentarAutor=` de cada senador -> `Proposicao` (uma por matéria) e `AutoriaSenador` (senador x matéria).
  Senador que falha mantém o que havia; sem falhas, o que saiu das listas sai do armazém.
- `processos`: `/processo/{id}`, relatoria e emendas de cada projeto -> `ProcessoSenado`. Só relê a matéria cuja marca `dataUltimaAtualizacao`
  mudou (sem a marca: depois de 7 dias, enquanto tramita), até 2000 por execução, as mais novas primeiro. Acha o id do projeto na Câmara.
- `ceaps`: gastos da cota do ano corrente, de todos os senadores, numa chamada -> `Despesa` (`tipo="cota"`); o ano é trocado inteiro.
- `recursos`: recursos fora da cota, benefícios, pessoal e escritórios de apoio -> `RecursosSenador` (o ano é trocado inteiro).
- `aposentados`: ex-senadores com aposentadoria parlamentar -> `AposentadoSenado` (refeito inteiro).
- `ficha`: comissões e mandatos -> `FichaSenador`. `atividade`: relatorias, discursos, cargos, licenças e lideranças -> `AtividadeSenador`.
- `legislaturas`: ver `legislaturas.py` (`LegislaturaParlamentar` da Câmara e do Senado).
"""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta

from coleta.base import Coletor as Base
from coleta.base import PrazoEsgotado
from coleta.senado import legislaturas, parsers
from coleta.senado import registros as registros_
from coleta.senado.registros import (
    ANO_INICIAL, CAMARA_API, CHAVE, CONEXOES, F_ATIVIDADE, F_FICHA, F_PROCESSO, F_RECURSOS, PAGINA_MATERIA, PAGINA_SENADOR, PAGINA_TRANSPARENCIA, SENADO,
    SENADO_ADM, TIPOS_PROJETO, TIPOS_PROJETO_SENADO, AtividadeSenador, AutoriaSenador, FichaSenador, ProcessoSenado, RecursosSenador, fornecedor)
from nucleo.esquemas import Proposicao, Votacao, Voto
from nucleo.normalizar import data_iso, sem_acento_maiusculo

JSON = {"Accept": "application/json"}
ORCAMENTO_PROCESSOS = 2000        # matérias lidas por execução
RENOVAR_PROCESSO_DIAS = 7         # matéria sem marca de alteração na lista: relida depois disso, enquanto tramita
ORCAMENTO_ORIENTACOES = 300       # dias de votação consultados por execução
GRAVAR_A_CADA = 300               # não perde o trabalho se a execução for interrompida


def campos(base: str, *nomes: str) -> list[str]:
    return [f"{base}.{n}" if base else n for n in nomes]


def _contrato(nome: str, fonte: str, usados: list[str]) -> dict:
    return {"nome": nome, "fonte": fonte, "buscar": None, "usados": usados}


def _nome_do_escritorio(nome: str | None) -> str:
    """O escritório de apoio só traz o nome do senador (sem código): sem acento, maiúsculo e sem espaços repetidos, mais a UF, achamos o código
    entre os senadores em exercício."""
    return " ".join(sem_acento_maiusculo(nome or "").upper().split())


_LISTA = "ListaParlamentarEmExercicio.Parlamentares.Parlamentar[]"


class Coletor(Base):
    CHAVE = CHAVE
    CONTRATOS = [
        _contrato("senado_lista", f"{SENADO}/senador/lista/atual.json",
                  campos(_LISTA, "IdentificacaoParlamentar", "Mandato")
                  + campos(f"{_LISTA}.Mandato", "DescricaoParticipacao", "UfParlamentar", "Titular.NomeParlamentar", "PrimeiraLegislaturaDoMandato.DataFim",
                           "SegundaLegislaturaDoMandato.DataFim", "Exercicios.Exercicio[].DataInicio", "Exercicios.Exercicio[].DataFim")
                  + campos(f"{_LISTA}.IdentificacaoParlamentar", "CodigoParlamentar", "NomeParlamentar", "NomeCompletoParlamentar", "SiglaPartidoParlamentar",
                           "UfParlamentar", "UrlFotoParlamentar", "UrlPaginaParlamentar", "EmailParlamentar", "SexoParlamentar")),
        _contrato("senado_comissoes", f"{SENADO}/senador/{{id}}/comissoes",
                  campos("MembroComissaoParlamentar.Parlamentar.MembroComissoes.Comissao[]", "DescricaoParticipacao", "DataInicio")
                  + campos("MembroComissaoParlamentar.Parlamentar.MembroComissoes.Comissao[].IdentificacaoComissao", "CodigoComissao", "SiglaComissao",
                           "NomeComissao", "SiglaCasaComissao")),
        _contrato("senado_mandatos", f"{SENADO}/senador/{{id}}/mandatos",
                  campos("MandatoParlamentar.Parlamentar.Mandatos.Mandato[]", "CodigoMandato", "UfParlamentar", "DescricaoParticipacao",
                         "PrimeiraLegislaturaDoMandato.DataInicio", "SegundaLegislaturaDoMandato.DataFim", "Partidos.Partido[].Sigla",
                         "Partidos.Partido[].DataFiliacao")),
        _contrato("senado_votacoes", f"{SENADO}/votacao",
                  campos("[]", "codigoSessaoVotacao", "dataSessao", "descricaoVotacao", "identificacao", "codigoMateria", "ementa", "resultadoVotacao",
                         "votacaoSecreta") + campos("[].votos[]", "codigoParlamentar", "siglaVotoParlamentar", "descricaoVotoParlamentar")),
        _contrato("senado_processos", f"{SENADO}/processo?codigoParlamentarAutor={{id}}",
                  campos("[]", "id", "identificacao", "codigoMateria", "ementa", "autoria", "dataApresentacao", "situacaoAtual", "dataSituacaoAtual")),
        _contrato("senado_processo_detalhe", f"{SENADO}/processo/{{id}}",
                  campos("", "apelido", "tramitando", "normaGerada", "outrosNumeros", "processosRelacionados", "deliberacao", "classificacoes", "despachos",
                         "autuacoes") + campos("documento", "url", "indexacao", "autoria")
                  + campos("documento.autoria[]", "autor", "siglaTipo", "codigoParlamentar", "siglaPartido", "uf", "ordem")
                  + campos("autuacoes[].situacoes[]", "inicio", "fim", "sigla", "descricao")
                  + campos("autuacoes[].informesLegislativos[]", "data", "descricao", "documentosAssociados")
                  + campos("outrosNumeros[]", "casaIdentificadora", "sigla", "numero", "ano", "tramitando", "externaAoCongresso")),
        _contrato("senado_relatoria_materia", f"{SENADO}/processo/relatoria?codigoMateria={{id}}",
                  campos("[]", "codigoParlamentar", "nomeParlamentar", "siglaPartidoParlamentar", "ufParlamentar", "siglaColegiado", "nomeColegiado",
                         "descricaoTipoRelator", "dataDesignacao", "dataDestituicao", "descricaoTipoEncerramento")),
        _contrato("senado_emendas", f"{SENADO}/processo/emenda?codigoMateria={{id}}",
                  campos("[]", "numero", "autoria", "dataApresentacao", "tipo", "descricaoDocumentoEmenda", "turnoApresentacao", "urlDocumentoEmenda",
                         "decisoes")),
        _contrato("senado_orientacoes", f"{SENADO}/plenario/votacao/orientacaoBancada/{{AAAAMMDD}}",
                  campos("votacoes[]", "sequencialVotacao", "orientacoesLideranca") + campos("votacoes[].orientacoesLideranca[]", "partido", "voto", "dataHora")),
        _contrato("senado_ceaps", f"{SENADO_ADM}/senadores/despesas_ceaps/{{ano}}",
                  campos("[]", "codSenador", "mes", "tipoDespesa", "valorReembolsado", "fornecedor", "cpfCnpj", "data")),
        _contrato("senado_recursos", f"{SENADO_ADM}/senadores/{{id}}/recursos-utilizados?ano={{ano}}",
                  campos("", "statusCode", "data[].gastosNaoInclusos.totalValor", "data[].gastosNaoInclusos.despesas[].recurso",
                         "data[].gastosNaoInclusos.despesas[].valor", "data[].beneficios[].beneficio", "data[].beneficios[].utilizacao",
                         "data[].pessoal[].local", "data[].pessoal[].quantidade")),
        _contrato("senado_escritorios", f"{SENADO_ADM}/senadores/escritorios-apoio",
                  campos("", "data[].parlamentar.nome", "data[].parlamentar.estado", "data[].setor.endereco", "data[].setor.telefone")),
        _contrato("senado_aposentados", f"{SENADO_ADM}/senadores/aposentados", campos("[]", "nome", "tipo", "dataInicial", "remuneracao")),
    ]

    def etapas(self):
        return [("senadores", self.senadores), ("votacoes", self.votacoes), ("orientacoes", self.orientacoes), ("autorias", self.autorias),
                ("processos", self.processos), ("ceaps", self.ceaps), ("recursos", self.recursos), ("aposentados", self.aposentados),
                ("ficha", self.ficha), ("atividade", self.atividade), ("legislaturas", lambda: legislaturas.coletar(self))]

    # ------------------------------------------------------------------ rede e armazém

    def api(self, caminho: str, **params):
        return self.json(f"{SENADO}{caminho}", params=params or None, headers=JSON, timeout=180)

    def adm(self, caminho: str, **params):
        return self.json(f"{SENADO_ADM}{caminho}", params=params or None, headers=JSON, timeout=180)

    def _paralelo(self, itens, fn, descricao: str, falhas: Counter):
        """Gera (item, resultado) de `fn(item)` em `CONEXOES` threads. Falha vira aviso (as 5 primeiras) e entra em `falhas[descricao]`;
        o prazo esgotado sobe."""
        with ThreadPoolExecutor(CONEXOES) as ex:
            futuros = {ex.submit(fn, i): i for i in itens}
            for f in as_completed(futuros):
                try:
                    yield futuros[f], f.result()
                except PrazoEsgotado:
                    for g in futuros:
                        g.cancel()
                    raise
                except Exception as e:  # noqa: BLE001
                    falhas[descricao] += 1
                    if falhas[descricao] <= 5:
                        self.avisar(f"{descricao}: {e}")

    def senadores_guardados(self) -> list[dict]:
        """Senadores em exercício da última etapa `senadores`, na ordem da lista: [{id, nome, uf}]."""
        achados = sorted(self.armazem.ler(CHAVE, "parlamentar"), key=lambda p: (p.get("detalhes") or {}).get("ordem", 0))
        return [{"id": p["id_fonte"], "nome": p.get("nome"), "uf": p.get("uf")} for p in achados]

    def _exigir_senadores(self, para: str) -> list[dict]:
        senadores = self.senadores_guardados()
        if not senadores:
            raise RuntimeError(f"lista de senadores vazia; {para} não coletados")
        return senadores

    def _trocar(self, modelo, novos: list, manter) -> None:
        """Troca no armazém, ano a ano, o que `manter(r)` recusa pelos `novos` (que vencem em chave repetida)."""
        por_ano: dict = defaultdict(list)
        for r in self.armazem.ler_modelos(CHAVE, modelo):
            if manter(r):
                por_ano[r.ano].append(r)
        for r in novos:
            por_ano[r.ano].append(r)
        for ano in set(por_ano) | set(self.armazem.anos(CHAVE, modelo.ENTIDADE)):
            self.substituir(modelo.ENTIDADE, ano, por_ano.get(ano, []))

    # ------------------------------------------------------------------ senadores

    def senadores(self):
        resposta = self.api("/senador/lista/atual.json")
        self.gravar_amostra("senado_lista", resposta)
        lista = [s for s in parsers.senadores(resposta) if s["id"]]
        if not lista:
            raise RuntimeError("lista de senadores vazia")
        registros = [registros_.parlamentar_do_senado(s, ordem) for ordem, s in enumerate(lista)]
        self.substituir("parlamentar", None, registros)
        print(f"Senadores em exercício: {len(registros)}")

    # ------------------------------------------------------------------ votações

    def gravar_votacoes(self, ano: int, achadas: list[dict]) -> None:
        guardadas = list(self.armazem.ler_modelos(CHAVE, Votacao, ano))
        orientacoes = {v.id_fonte: v.detalhes["orientacoes"] for v in guardadas if "orientacoes" in v.detalhes}   # vêm de outra consulta
        lidas = {n["id"] for n in achadas}
        pares = [registros_.votacao_e_votos(n, orientacoes.get(n["id"])) for n in achadas]
        self.substituir("votacao", ano, [v for v in guardadas if v.id_fonte not in lidas] + [v for v, _ in pares])
        votos = [v for v in self.armazem.ler_modelos(CHAVE, Voto, ano) if v.votacao not in lidas]
        self.substituir("voto", ano, votos + [v for _, vs in pares for v in vs])

    def reclassificar_votos(self) -> int:
        """Reaplica a classificação aos votos já guardados, a partir do rótulo original. Devolve quantos mudaram."""
        mudaram = 0
        for ano in self.armazem.anos(CHAVE, "voto"):
            alterados = []
            for v in self.armazem.ler_modelos(CHAVE, Voto, ano):
                if v.detalhes.get("rotulo") is None:
                    continue
                sigla, _, desc = v.detalhes["rotulo"].partition("|")
                tipo = parsers.tipo_voto_senado(sigla, desc)
                if tipo != v.voto:
                    v.voto = tipo
                    alterados.append(v)
            mudaram += len(alterados)
            self.gravar(alterados)
        return mudaram

    def votacoes(self):
        """Votações nominais do Plenário (endpoint /votacao), com o voto de cada senador."""
        reclassificados = self.reclassificar_votos()
        if reclassificados:
            print(f"  Votos do Senado reclassificados a partir do rótulo original: {reclassificados}")
        falhou = False
        for ano in range(ANO_INICIAL, self.hoje.year + 1):
            if not self.completa and self.ano_encerrado("votacao", ano):
                continue
            try:
                dados = self.api("/votacao", dataInicio=f"{ano}-01-01", dataFim=min(date(ano, 12, 31), self.hoje).isoformat())
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                falhou = True
                self.avisar(f"votações do Senado em {ano}: {str(e)[:200]}")
                continue
            achadas = [n for n in (parsers.normalizar_votacao_senado(v) for v in dados if isinstance(v, dict)) if n]
            if not achadas:
                falhou = True
                self.avisar(f"votações do Senado em {ano}: {len(dados)} itens, nenhum com votos individuais")
                continue
            self.gravar_votacoes(ano, [n for n in achadas if n["data"][:4] == str(ano)])
        if self.completa and not falhou:
            self.marcar_completa()

    def orientacoes(self):
        """Orientação de cada liderança nas votações nominais já guardadas (`detalhes.orientacoes`). Uma consulta por dia de sessão, só para
        votações ainda sem o campo, as mais recentes primeiro. Dia recente (até 2 dias) sem orientação publicada fica sem o campo e é
        consultado de novo na próxima vez."""
        por_ano = {ano: list(self.armazem.ler_modelos(CHAVE, Votacao, ano)) for ano in self.armazem.anos(CHAVE, "votacao")}
        dias = sorted({v.data for vs in por_ano.values() for v in vs
                       if "orientacoes" not in v.detalhes and (v.detalhes.get("sessao") or {}).get("votacao") is not None}, reverse=True)
        recente = (self.hoje - timedelta(days=2)).isoformat()
        lidos = {}
        for dia in dias[:ORCAMENTO_ORIENTACOES]:
            try:
                lidos[dia] = parsers.orientacoes_senado(self.api(f"/plenario/votacao/orientacaoBancada/{dia.replace('-', '')}"))
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"orientações do Senado em {dia}: {str(e)[:200]}")
        for vs in por_ano.values():
            mudadas = []
            for v in vs:
                if v.data not in lidos or "orientacoes" in v.detalhes:
                    continue
                o = lidos[v.data].get(int((v.detalhes.get("sessao") or {}).get("votacao", -1)))
                if o or v.data < recente:
                    v.detalhes = {**v.detalhes, "orientacoes": o or {}}
                    mudadas.append(v)
            self.gravar(mudadas)

    # ------------------------------------------------------------------ autorias e detalhe das matérias

    def autorias(self):
        """Matérias de que cada senador em exercício é autor ou coautor, com a situação atual (endpoint /processo)."""
        senadores = self._exigir_senadores("autorias")

        def buscar(s: dict) -> list:
            itens = [a for a in (parsers.autoria_senado(p, s["nome"]) for p in self.api("/processo", codigoParlamentarAutor=s["id"])) if a]
            return sorted(itens, key=lambda i: (i["ano"], int("".join(c for c in i["numero"] if c.isdigit()) or 0)), reverse=True)

        falhas: Counter = Counter()
        lidos = {s["id"]: itens for s, itens in self._paralelo(senadores, buscar, "autorias de senador", falhas)}
        proposicoes, autorias = {}, []
        for sid, itens in lidos.items():
            for ordem, a in enumerate(itens):
                proposicao, autoria = registros_.proposicao_e_autoria(sid, a, ordem)
                proposicoes[a["id"]] = proposicao
                autorias.append(autoria)
        # só quem está em exercício e falhou mantém o que já se sabia; autoria de ex-senador sai, junto com a matéria
        falharam = {s["id"] for s in senadores} - set(lidos)
        self._trocar(AutoriaSenador, autorias, lambda r: r.parlamentar in falharam)
        # senador que falhou não pode apagar do armazém o que já se sabia sobre ele
        self._trocar(Proposicao, list(proposicoes.values()), (lambda r: True) if falhas else (lambda r: False))
        print(f"Autorias de {len(lidos)} senadores, falhas: {sum(falhas.values())}; matérias: {len(proposicoes)}")

    def id_camara(self, reg: dict, anterior: ProcessoSenado | None) -> tuple[str | None, str | None]:
        """(id na Câmara, "PLP 299/2026") do número que a matéria tem na Câmara; o id já achado não é procurado de novo."""
        for casa, sigla, numero, ano, _ in reg.get("outrasCasas") or []:
            if casa != "CD" or sigla not in TIPOS_PROJETO:
                continue
            rotulo = f"{sigla} {numero}/{ano}"
            if anterior and anterior.camara and anterior.camara_numero == rotulo:
                return anterior.camara, rotulo
            try:
                achados = self.json(f"{CAMARA_API}/proposicoes", params={"siglaTipo": sigla, "numero": numero, "ano": ano}, headers=JSON, timeout=60).get("dados") or []
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001  sem o id da Câmara a ficha só não liga à outra Casa
                self.avisar(f"projeto do Senado na Câmara ({rotulo}): {e}")
                achados = []
            return (str(achados[0]["id"]), rotulo) if achados else (None, None)
        return None, None

    def processos(self):
        """Detalhe de cada projeto dos senadores em exercício: linha do tempo, documentos, relatoria, emendas, número na Câmara e norma gerada."""
        materias = {p.id_fonte: p for p in self.armazem.ler_modelos(CHAVE, Proposicao) if p.tipo in TIPOS_PROJETO_SENADO}
        if not materias:
            raise RuntimeError("sem autorias do Senado; detalhes das matérias não coletados")
        cache = {r.id_fonte: r for r in self.armazem.ler_modelos(CHAVE, ProcessoSenado)}
        limite = (self.hoje - timedelta(days=RENOVAR_PROCESSO_DIAS)).isoformat()

        def precisa(m: Proposicao) -> bool:
            r = cache.get(m.id_fonte)
            if not r:
                return True
            if m.detalhes.get("atualizadoEm"):
                return m.detalhes["atualizadoEm"] != r.atualizado_em
            return r.detalhe.get("tramitando", True) and (r.consultado_em or "") < limite

        fila = sorted((m for m in materias.values() if precisa(m)), key=lambda m: (m.ano, int(m.id_fonte)), reverse=True)
        print(f"Detalhe das matérias do Senado: {len(materias)} projetos, {len(fila)} novos ou alterados; consultando {min(len(fila), ORCAMENTO_PROCESSOS)}")

        def buscar(m: Proposicao) -> ProcessoSenado:
            d = self.api(f"/processo/{m.detalhes['processo']}")
            reg = parsers.processo_senado(d, self.api("/processo/relatoria", codigoMateria=m.id_fonte) or [],
                                          self.api("/processo/emenda", codigoMateria=m.id_fonte) or [])
            camara, numero = self.id_camara(reg, cache.get(m.id_fonte))
            return ProcessoSenado(fonte_id=F_PROCESSO, id_fonte=m.id_fonte, url=f"{PAGINA_MATERIA}/{m.id_fonte}", ano=m.ano, processo=m.detalhes["processo"],
                                  atualizado_em=m.detalhes.get("atualizadoEm"), consultado_em=self.hoje.isoformat(), camara=camara, camara_numero=numero,
                                  detalhe=reg)

        feitos, pendentes, falhas = 0, [], Counter()
        try:
            for _, registro in self._paralelo(fila[:ORCAMENTO_PROCESSOS], buscar, "detalhe de matéria do Senado", falhas):
                pendentes.append(registro)
                feitos += 1
                if feitos % GRAVAR_A_CADA == 0:
                    self.gravar(pendentes)
                    pendentes = []
        finally:
            self.gravar(pendentes)
        print(f"Detalhes de matérias do Senado salvos: {feitos}, falhas: {sum(falhas.values())}, no armazém: {len(cache) + feitos}")

    # ------------------------------------------------------------------ cota, recursos e aposentados

    def ceaps(self):
        """Gastos da cota (CEAPS) do ano corrente, de todos os senadores, numa chamada só."""
        ano = self.hoje.year
        dados = self.adm(f"/senadores/despesas_ceaps/{ano}")
        por: dict[str, list] = {}
        for d in dados:
            if not d.get("codSenador"):
                continue
            por.setdefault(str(d["codSenador"]), []).append({
                "mes": d.get("mes"), "tipo": d.get("tipoDespesa"), "valor": d.get("valorReembolsado") or 0,
                **fornecedor(d.get("fornecedor"), d.get("cpfCnpj")), "data": data_iso(d.get("data"))})
        if not por:
            self.avisar(f"CEAPS {ano}: resposta sem despesas; fica o que havia")
            return
        registros = []
        for cod, itens in por.items():
            itens.sort(key=lambda i: i["data"] or "", reverse=True)
            registros += registros_.despesas_da_cota(cod, ano, itens)
        self.substituir("despesa", ano, registros)
        print(f"CEAPS {ano}: {len(registros)} despesas de {len(por)} senadores")

    def recursos(self):
        """Recursos e benefícios de cada senador em exercício (gastos fora da cota, auxílio-moradia, imóvel funcional, pessoal) e os escritórios
        de apoio nos estados."""
        senadores = self._exigir_senadores("recursos")
        ano = self.hoje.year

        def buscar(s: dict) -> dict | None:
            dados = self.adm(f"/senadores/{s['id']}/recursos-utilizados", ano=ano).get("data") or []
            if not dados:
                return None
            d = dados[0]
            fora = d.get("gastosNaoInclusos") or {}
            return {
                "foraCota": [[x["recurso"], x.get("valor") or 0] for x in fora.get("despesas") or [] if x.get("valor")],
                "totalForaCota": fora.get("totalValor") or 0,
                "beneficios": [[x["beneficio"], x.get("utilizacao")] for x in d.get("beneficios") or []],
                "pessoal": [[x["local"], x.get("quantidade") or 0] for x in d.get("pessoal") or []],
            }

        falhas: Counter = Counter()
        recursos = {s["id"]: item for s, item in self._paralelo(senadores, buscar, "recursos de senador", falhas) if item}
        escritorios: dict[str, list] = {}
        try:
            por_nome = {(_nome_do_escritorio(s["nome"]), s["uf"]): s["id"] for s in senadores}
            for e in self.adm("/senadores/escritorios-apoio").get("data") or []:
                p = e.get("parlamentar") or {}
                sid = por_nome.get((_nome_do_escritorio(p.get("nome")), p.get("estado")))
                setor = e.get("setor") or {}
                if sid and (setor.get("endereco") or setor.get("telefone")):
                    escritorios.setdefault(sid, []).append({k: setor[k] for k in ("nome", "endereco", "telefone") if setor.get(k)})
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            self.avisar(f"escritórios de apoio: {e}")
        self.substituir("recursos_senador", ano, [
            RecursosSenador(fonte_id=F_RECURSOS, id_fonte=sid, url=f"{PAGINA_TRANSPARENCIA}/{sid}", ano=ano, parlamentar=sid,
                            recursos=recursos.get(sid), escritorios=escritorios.get(sid))
            for sid in sorted(set(recursos) | set(escritorios), key=int)])
        print(f"Recursos de {len(recursos)} senadores, escritórios de {len(escritorios)}, falhas: {sum(falhas.values())}")

    def aposentados(self):
        """Ex-senadores que recebem aposentadoria parlamentar (IPC e PSSC): tipo, início e valor mensal. A fonte só traz o nome, sem código de
        senador: a ligação à pessoa é de `nucleo.identidades`."""
        itens = []
        for x in self.adm("/senadores/aposentados"):
            valor = str(x.get("remuneracao") or "").replace(".", "").replace(",", ".")
            itens.append({"nome": (x.get("nome") or "").strip(), "tipo": (x.get("tipo") or "").strip(), "inicio": x.get("dataInicial"),
                          "valor": float(valor) if valor else None})
        itens = [i for i in itens if i["nome"]]
        if not itens:
            raise RuntimeError("lista de aposentados vazia")
        registros = registros_.aposentados_da_lista(itens, self.hoje.isoformat())
        self.substituir("aposentado", None, registros)
        print(f"Aposentados do Senado: {len(registros)}")

    # ------------------------------------------------------------------ ficha e atividade

    def ficha(self):
        """Comissões e histórico de mandatos de cada senador em exercício."""
        senadores = self._exigir_senadores("fichas")

        def buscar(s: dict) -> dict:
            return parsers.ficha_senador(self.api(f"/senador/{s['id']}/comissoes.json"), self.api(f"/senador/{s['id']}/mandatos.json"))

        falhas: Counter = Counter()
        fichas = {s["id"]: f for s, f in self._paralelo(senadores, buscar, "ficha de senador", falhas)}
        em_exercicio = {s["id"] for s in senadores}
        anteriores = [r for r in self.armazem.ler_modelos(CHAVE, FichaSenador) if r.parlamentar not in fichas and r.parlamentar in em_exercicio]
        self.substituir("ficha", None, anteriores + [
            FichaSenador(fonte_id=F_FICHA, id_fonte=sid, url=f"{PAGINA_SENADOR}/{sid}", parlamentar=sid, **f) for sid, f in fichas.items()])
        print(f"Fichas de {len(fichas)} senadores (comissões e mandatos), falhas: {sum(falhas.values())}")

    def atividade(self):
        """Relatorias, discursos e apartes, cargos em comissões, licenças e lideranças de cada senador em exercício. Cada fonte falha sozinha:
        o senador guarda o que conseguiu ler (e o que já tinha, do que falhou)."""
        senadores = self._exigir_senadores("atividade")
        anterior = {r.parlamentar: r.atividade for r in self.armazem.ler_modelos(CHAVE, AtividadeSenador)}
        try:
            liderancas = parsers.liderancas_senado(self.api("/composicao/lideranca"))
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            self.avisar(f"lideranças do Senado: {e}")
            liderancas = {sid: a["liderancas"] for sid, a in anterior.items() if "liderancas" in a}
        falhas: Counter = Counter()

        def buscar(s: dict) -> dict:
            sid, r = s["id"], {}

            def tentar(campo, fn):
                try:
                    r[campo] = fn()
                except PrazoEsgotado:
                    raise
                except Exception as e:  # noqa: BLE001
                    falhas[campo] += 1
                    if falhas[campo] <= 3:
                        self.avisar(f"{campo} do senador {sid}: {e}")
                    if campo in anterior.get(sid, {}):
                        r[campo] = anterior[sid][campo]

            def falas():
                pron = []
                for ano in range(ANO_INICIAL, self.hoje.year + 1):  # a API devolve no máximo um ano por consulta
                    fim = min(self.hoje, date(ano, 12, 31))
                    pron += parsers.itens(self.api(f"/senador/{sid}/discursos.json", dataInicio=f"{ano}0101", dataFim=f"{fim:%Y%m%d}"),
                                          "DiscursosParlamentar", "Parlamentar", "Pronunciamentos", "Pronunciamento")
                apartes = parsers.itens(self.api(f"/senador/{sid}/apartes.json"), "ApartesParlamentar", "Parlamentar", "Apartes", "Aparte")
                return parsers.discursos_senador(pron, apartes)

            tentar("relatorias", lambda: parsers.relatorias_senador(parsers.lista(self.api("/processo/relatoria", codigoParlamentar=sid))))
            tentar("discursos", falas)
            tentar("cargos", lambda: parsers.cargos_senador(parsers.itens(self.api(f"/senador/{sid}/cargos.json"), "CargoParlamentar", "Parlamentar", "Cargos", "Cargo")))
            tentar("licencas", lambda: parsers.licencas_senador(parsers.itens(self.api(f"/senador/{sid}/licencas.json"), "LicencaParlamentar", "Parlamentar", "Licencas", "Licenca")))
            return {k: v for k, v in r.items() if v}

        atividade = {s["id"]: a for s, a in self._paralelo(senadores, buscar, "atividade de senador", falhas)}
        for sid, itens in liderancas.items():
            if sid in atividade:
                atividade[sid]["liderancas"] = itens
        self.substituir("atividade", None, [
            AtividadeSenador(fonte_id=F_ATIVIDADE, id_fonte=sid, url=f"{PAGINA_SENADOR}/{sid}", parlamentar=sid, atividade=a) for sid, a in atividade.items()])
        print(f"Atividade de {len(atividade)} senadores, falhas: {dict(falhas)}")
