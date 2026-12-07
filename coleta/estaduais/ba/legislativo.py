"""Assembleia da Bahia (ALBA), parte legislativa: deputados, proposições com tramitação, presença em plenário e emendas.

Porte de `scripts/coletar_estadual_ba.py` (a parte de gastos, que não está aqui, é de `gastos.py`). A ALBA não publica votações (só no NoPaper,
atrás do Cloudflare), pautas nem normas com autoria, então não há `Votacao`, `Voto`, `Norma` nem pauta nesta chave.

Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma):

- `deputados`: página de deputados e a ficha de cada um (`Parlamentar`; `detalhes`: `titular`, `ordem` = posição na página).
- `proposicoes`: lista por tipo desde 2023 e o detalhe de cada uma (`Proposicao` só das que têm deputado autor; `Tramitacao` por movimento;
  `Vista` guarda o dia em que o detalhe foi lido, inclusive das proposições que não são de deputado). Detalhe nunca lido é lido; o do ano corrente
  é relido a cada 7 a 20 dias (escalonado por proposição); ano encerrado só uma vez.
- `presenca`: sessões plenárias (`Sessao` = sessão já somada) e a contagem de presença por deputado, ano e mês (`Presenca`). Cada sessão é
  lida uma vez; vai até 18/06/2025 (depois a ALBA migrou para o NoPaper).
- `emendas`: ZIP do CKAN (`Emenda` por emenda de deputado; `Transferencia` por pagamento a partir de 2026). O ano lido é substituído inteiro.

`ColetaArquivo` guarda o `coletadoEm` dos arquivos antigos. Nome de deputado só é ligado por `self.ligar`.
"""

import csv
import io
import re
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from coleta.base import PrazoEsgotado
from coleta.estaduais.ba import comum
from coleta.estaduais.ba.comum import (
    ANO_PAGAMENTOS, ANO_PRESENCA, ANO_PROPOSICOES, CASA, CHAVE, EM_PARALELO, EMENDAS_API, EMENDAS_CSV, EMENDAS_PAGINA, F_DEPUTADOS, F_EMENDAS,
    F_FREQUENCIA, F_PROPOSICOES, F_SESSOES, FICHA_URL, FREQUENCIA, LEGISLATURA, LISTA_URL, PAGAMENTOS_CSV, PROPOSICAO, PROPOSICOES,
    RENOVAR_DETALHE_DIAS, SESSOES, TIMEOUT, TIMEOUT_ARQUIVO, UF, decodificar, iso_data, limpar, sem_espacos)
from nucleo import normalizar
from nucleo.esquemas import Autor, Emenda, Parlamentar, Presenca, Proposicao, Sessao, Tramitacao, Transferencia
from nucleo.esquemas.base import Registro
from nucleo.ids import gerar_id

TIPOS = {  # valor do filtro `tipo` -> (sigla, descrição)
    "PL.": ("PL", "Projeto de Lei"),
    "PLC": ("PLC", "Projeto de Lei Complementar"),
    "PEC": ("PEC", "Proposta de Emenda à Constituição"),
    "PDL": ("PDL", "Projeto de Decreto Legislativo"),
    "PRS": ("PRS", "Projeto de Resolução"),
}


class Vista(Registro):
    """Dia em que o detalhe de uma proposição foi lido (`id_fonte` = "PL-25662-2025"); também das que não são de deputado."""

    ENTIDADE = "vista_proposicao"
    dia: str


# ---------------------------------------------------------------- deputados

def cartoes(html: str) -> list[dict]:
    """Cartões da página de deputados: id da ficha, nome parlamentar, partido e foto."""
    lista = []
    for m in re.finditer(r'<div class="col-md-3">(.*?<div class="partido-nome">.*?)</div>', html, re.S):
        bloco = m.group(1)
        link = re.search(r'<div class="deputado-nome">\s*<a href="/deputados/deputado-estadual/(\d+)">(.*?)</a>', bloco, re.S)
        if not link:
            continue
        foto = re.search(r'<img src="([^"]+)"', bloco)
        partido = re.search(r'<div class="partido-nome">(.*)', bloco, re.S)
        lista.append({"id": link.group(1), "nome": limpar(link.group(2)),
                      "foto": f"{comum.SITE}{foto.group(1)}" if foto and foto.group(1).startswith("/") else (foto.group(1) if foto else None),
                      "partido": comum.sigla_partido(limpar(partido.group(1))) if partido else None})
    return lista


def ficha(html: str) -> dict:
    nome = re.search(r"<strong>Nome:\s*</strong>\s*<span>(.*?)</span>", html, re.S)
    email = re.search(r'<a href="\.email"><span>([^<@\s]+@[^<\s]+)</span>', html)
    return {"nomeCivil": limpar(nome.group(1)) if nome else None, "email": comum.email(email.group(1)) if email else None}


# ---------------------------------------------------------------- proposições

def ultima_pagina(html: str) -> int:
    m = re.search(r'page=(\d+)(?:&amp;|&)size=\d+"\s+title="Última Página"', html)
    return int(m.group(1)) + 1 if m else 1


def proposicoes_da_lista(html: str) -> list[dict]:
    """Linhas da tabela: slug da página, sigla, número, ano, ementa e o link do texto original."""
    lista = []
    for tr in re.findall(r'<tr class="table-itens">(.*?)</tr>', html, re.S):
        link = re.search(r'href="/atividade-legislativa-nova/proposicao/([A-Z.]+-(\d+)-(\d{4}))"', tr)
        if not link:
            continue
        ementa = re.search(r'<span class="fe-html-ativ">(.*?)</span>', tr, re.S)
        texto = re.search(r'href="(https?://[^"]+)"', tr)
        sigla = link.group(1).split("-")[0].rstrip(".")
        lista.append({"slug": link.group(1), "sigla": sigla, "numero": int(link.group(2)), "ano": int(link.group(3)),
                      "ementa": limpar(ementa.group(1)) if ementa else None, "linkTexto": texto.group(1) if texto else None})
    return lista


def movimento(linha: str) -> dict:
    """"24/01/2025 - Recebido" -> {"data": "2025-01-24", "texto": "Recebido"}; linha sem data fica só com o texto."""
    m = re.match(r"\s*(\d\d/\d\d/\d{4})\s*-\s*(.*)", linha, re.S)
    return {"data": iso_data(m.group(1)), "texto": m.group(2).strip()} if m else {"data": None, "texto": linha}


def detalhe_proposicao(html: str) -> dict:
    autor = re.search(r"Autor:\s*<span>(.*?)</span>", html, re.S)
    entrada = re.search(r"<strong>Data de Entrada:</strong>\s*<span>(.*?)</span>", html, re.S)
    ementa = re.search(r"<strong>Ementa:</strong>\s*<span>(.*?)</span>", html, re.S)
    tramitacao = []
    bloco = re.search(r'<div class="inter-title">TRAMITAÇÃO</div>(.*?)</div>\s*</div>\s*</div>', html, re.S)
    if bloco:
        tramitacao = [limpar(x) for x in re.findall(r"<span>(.*?)</span>", bloco.group(1), re.S)]
    uteis = [t for t in tramitacao if not re.search(r"- (Recebido|Encaminhado)", t)]
    movimentos = [movimento(t) for t in tramitacao]
    return {"movimentos": movimentos, "autor": limpar(autor.group(1)) if autor else "", "dataApresentacao": iso_data(limpar(entrada.group(1))) if entrada else None,
            "ementa": limpar(ementa.group(1)) if ementa else None, "situacao": (uteis or tramitacao or [None])[-1]}


def autores(texto: str) -> list[str]:
    partes = re.split(r"\s*[,;/]\s*|\s+E\s+", texto or "")
    return [nome for p in partes if (nome := re.sub(r"(?i)^(DEPUTAD[OA]|DEP\.?)\s+", "", p.strip()).strip(" ."))]


def chave_proposicao(p: dict) -> str:
    return f"{p['sigla']}-{p['numero']}-{p['ano']}"


# ---------------------------------------------------------------- emendas (CKAN)

def url_zip_emendas(pacote: dict) -> str:
    for r in pacote["result"]["resources"]:
        if (r.get("format") or "").upper() == "ZIP":
            return r["url"]
    raise RuntimeError("dataset de emendas sem recurso ZIP")


def itens_emendas(texto: str, ligar) -> tuple[dict, set]:
    """({ano: [itens]}, nomes sem par) a partir do CSV de despesas; só emendas de deputados que `ligar(nomes)` liga a um id."""
    linhas = list(csv.DictReader(io.StringIO(texto), delimiter=";"))
    cab = {normalizar.sem_acento(k): k for k in (linhas[0] if linhas else {})}

    def campo(linha, nome):
        return linha.get(next((orig for sem, orig in cab.items() if sem.startswith(nome)), ""), "")

    ligacao = ligar({sem_espacos(campo(linha, "nome do deputado")) for linha in linhas})
    por_ano: dict[int, list] = {}
    sem_par = set()
    for linha in linhas:
        nome = sem_espacos(campo(linha, "nome do deputado"))
        pid = ligacao.get(nome)
        if not pid:
            if nome:
                sem_par.add(nome)
            continue
        ano = int(campo(linha, "ano exerc") or 0) or None
        if not ano:
            continue
        por_ano.setdefault(ano, []).append({
            "idDeputado": pid, "ano": ano, "objeto": sem_espacos(campo(linha, "acao do programa")) or None,
            "orgao": sem_espacos(campo(linha, "orgao")) or None, "unidade": sem_espacos(campo(linha, "unidade orcamentaria")) or None,
            "numero": campo(linha, "num_codigo") or None, "orcado": normalizar.valor_br(campo(linha, "valor orcado atual")),
            "empenhado": normalizar.valor_br(campo(linha, "valor empenhado")), "liquidado": normalizar.valor_br(campo(linha, "valor liquidado")),
            "pago": normalizar.valor_br(campo(linha, "valor pago")), "fonte": EMENDAS_PAGINA})
    return por_ano, sem_par


def itens_pagamentos(texto: str, emendas: set, ano_minimo: int = ANO_PAGAMENTOS) -> dict:
    """{ano do pagamento: [itens]} do CSV de pagamentos; só de emendas em `emendas` (num_codigo), pagos a partir de `ano_minimo`. Sem idDeputado: `numero` aponta a emenda."""
    linhas = list(csv.DictReader(io.StringIO(texto), delimiter=";"))
    cab = {normalizar.sem_acento(k): k for k in (linhas[0] if linhas else {})}

    def campo(linha, nome):
        return (linha.get(next((orig for sem, orig in cab.items() if sem.startswith(nome)), "")) or "").strip()

    efetivado = {"sim": True, "nao": False}
    por_ano: dict[int, list] = {}
    for linha in linhas:
        numero = campo(linha, "num_codigo_exec")
        data = iso_data(campo(linha, "data do pagamento"))
        if numero not in emendas or not data or int(data[:4]) < ano_minimo:
            continue
        por_ano.setdefault(int(data[:4]), []).append({
            "numero": numero, "data": data, "credor": sem_espacos(campo(linha, "razaosocialcredor")) or None,
            "valor": normalizar.valor_br(campo(linha, "val_pagto_nob")), "objeto": sem_espacos(campo(linha, "objeto")) or None,
            "empenho": campo(linha, "num_empenho") or None, "efetivado": efetivado.get(normalizar.sem_acento(campo(linha, "pagamento_efetivado")).lower())})
    for itens in por_ano.values():
        itens.sort(key=lambda i: (i["data"], i["numero"], i["empenho"] or ""))
    return por_ano


def emenda(item: dict, ordem: int, nome_deputado: str | None = None) -> Emenda:
    """Item do arquivo antigo -> `Emenda`: `autor` = id do deputado na ALBA, `id_fonte` = número da emenda (sem número, id gerado do conteúdo)."""
    numero = item.get("numero")
    ident = numero or gerar_id("emd", F_EMENDAS, "|".join(str(item.get(c)) for c in ("idDeputado", "ano", "objeto", "orgao", "unidade", "orcado", "empenhado")))
    return Emenda(fonte_id=F_EMENDAS, id_fonte=ident, url=item.get("fonte") or EMENDAS_PAGINA, ano=item["ano"], autor=item["idDeputado"], numero=numero,
                  valor_empenhado=item.get("empenhado"), valor_pago=item.get("pago"),
                  detalhes={"objeto": item.get("objeto"), "orgao": item.get("orgao"), "unidade": item.get("unidade"), "orcado": item.get("orcado"),
                            "liquidado": item.get("liquidado"), "ordem": ordem})


def pagamento(item: dict, ordem: int) -> Transferencia:
    """Item do arquivo antigo -> `Transferencia` (origem = UF, destino = credor); o id sai do conteúdo do pagamento."""
    conteudo = "|".join(str(item.get(c)) for c in ("numero", "empenho", "data", "valor", "credor", "objeto", "efetivado"))
    return Transferencia(fonte_id=F_EMENDAS, id_fonte=gerar_id("pag", F_EMENDAS, conteudo), url=EMENDAS_PAGINA, origem=UF, destino=item.get("credor"),
                         data=item.get("data"), ano=int(item["data"][:4]), valor=item.get("valor"), finalidade=item.get("objeto"),
                         detalhes={"numero": item.get("numero"), "empenho": item.get("empenho"), "efetivado": item.get("efetivado"), "ordem": ordem})


# ---------------------------------------------------------------- presença em plenário

def sessoes_da_lista(html: str) -> list[dict]:
    """Linhas da lista de sessões (número, tipo, data e o link da frequência, depois dos vídeos por orador): id, número, tipo e data ISO."""
    padrao = (r'<td width="100"><span>(.*?)</span></td>\s*<td><span>(.*?)</span></td>\s*<td><span>(\d{2}/\d{2}/\d{4})</span></td>'
              r'(?:(?!<td width="100"><span>).)*?/atividade-legislativa/frequencia-sessao/(\d+)')
    return [{"id": m.group(4), "numero": limpar(m.group(1)), "tipo": limpar(m.group(2)), "data": iso_data(m.group(3))}
            for m in re.finditer(padrao, html, re.S) if iso_data(m.group(3))]


def frequencia_da_sessao(html: str) -> dict | None:
    """{"data": ISO, "titulo": "52ª Sessão Ordinária", "presencas": {nome: True/False}} da página de frequência; None se o formato mudou."""
    cab = re.search(r'titulo-presidente">\s*(.*?)\s+-\s+(\d{2}/\d{2}/\d{4})', html, re.S)
    data = iso_data(cab.group(2)) if cab else None
    if not data:
        return None
    presencas = {}
    for nome, resposta in re.findall(r'<tr class="table-itens[^"]*">\s*<td><span>(.*?)</span></td>\s*<td><span>(.*?)</span></td>', html, re.S):
        nome, resposta = sem_espacos(limpar(nome)), normalizar.sem_acento(limpar(resposta)).lower()
        if nome and resposta in ("sim", "nao"):
            presencas[nome] = resposta == "sim"
    return {"data": data, "titulo": limpar(cab.group(1)), "presencas": presencas}


def somar_presenca(contagem: dict, frequencia: dict, ligacao: dict) -> set:
    """Soma uma sessão em `contagem` {(idDeputado, período): [presente, ausente]} para o ano e para o mês; devolve as chaves que mudaram."""
    ano, mes = frequencia["data"][:4], frequencia["data"][:7]
    mudadas = set()
    for nome, presente in frequencia["presencas"].items():
        pid = ligacao.get(nome)
        for periodo in ((pid, ano), (pid, mes)) if pid else ():
            contagem.setdefault(periodo, [0, 0])[0 if presente else 1] += 1
            mudadas.add(periodo)
    return mudadas


def periodo_de(ano: int, mes: int | None) -> str:
    return str(ano) if mes is None else f"{ano}-{mes:02d}"


def presenca(chave: tuple, contagem: list, licenca: int = 0) -> Presenca:
    """`chave` = (idDeputado, período "2025" ou "2025-03"); `contagem` = [presente, ausente]."""
    pid, periodo = chave
    p, a = contagem
    return Presenca(fonte_id=F_FREQUENCIA, id_fonte=f"{pid}|{periodo}", url=SESSOES, parlamentar=pid, ano=int(periodo[:4]),
                    mes=int(periodo[5:]) if len(periodo) > 4 else None, sessoes=p + a, presencas=p, ausencias=a, detalhes={"licenca": licenca})


def sessao_lida(id_sessao: str, data: str) -> Sessao:
    return Sessao(fonte_id=F_SESSOES, id_fonte=str(id_sessao), url=f"{FREQUENCIA}/{id_sessao}", casa=CASA, data=data)


# ---------------------------------------------------------------- coletor

class Legislativo:
    """Etapas legislativas da ALBA; misturada em `Coletor` (que fornece `self.baixar`, `self.gravar`, `self.ligar`...)."""

    def etapas_legislativas(self) -> list:
        return [("deputados", self.coletar_deputados), ("proposições", self.coletar_proposicoes), ("emendas", self.coletar_emendas),
                ("presença", self.coletar_presenca)]

    def _deputados(self) -> list[dict]:
        lista = comum.deputados(self)
        if not lista:
            raise RuntimeError("sem deputados gravados: a etapa de deputados ainda não rodou")
        return lista

    # ------------------------------------------------------------ deputados

    def coletar_deputados(self) -> None:
        lista = cartoes(decodificar(self.baixar(LISTA_URL, timeout=TIMEOUT)))
        if not lista:
            raise RuntimeError("página de deputados sem cartões")

        def completar(item):
            ordem, d = item
            url = f"{FICHA_URL}/{d['id']}"
            try:
                dados = ficha(decodificar(self.baixar(url, timeout=TIMEOUT)))
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"BA: ficha de {d['id']}: {e}")
                dados = {"nomeCivil": None, "email": None}
            return Parlamentar(fonte_id=F_DEPUTADOS, id_fonte=d["id"], url=url, casa=CASA, uf=UF, nome=d["nome"], nome_civil=dados["nomeCivil"],
                               partido=d["partido"], foto=d["foto"], legislatura=LEGISLATURA, email=dados["email"],
                               detalhes={"titular": True, "ordem": ordem})

        with ThreadPoolExecutor(EM_PARALELO) as ex:
            deputados = list(ex.map(completar, enumerate(lista)))
        self.substituir("parlamentar", None, deputados)
        print(f"BA: {len(deputados)} deputados")

    # ------------------------------------------------------------ proposições

    def listar_proposicoes(self) -> dict:
        """{slug: item da lista} dos tipos de projeto desde ANO_PROPOSICOES."""
        achados = {}
        params = {"dataInicio": f"01/01/{ANO_PROPOSICOES}", "dataFim": self.hoje.strftime("%d/%m/%Y"), "size": 20}
        for tipo in TIPOS:
            try:
                primeira = decodificar(self.baixar(PROPOSICOES, params={**params, "tipo": tipo, "page": 0}, timeout=TIMEOUT))
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"BA: proposições {tipo}: {e}")
                continue
            paginas = [primeira]

            def pagina(n, tipo=tipo):
                try:
                    return decodificar(self.baixar(PROPOSICOES, params={**params, "tipo": tipo, "page": n}, timeout=TIMEOUT))
                except PrazoEsgotado:
                    raise
                except Exception as e:  # noqa: BLE001
                    self.avisar(f"BA: proposições {tipo} página {n}: {e}")
                    return ""

            with ThreadPoolExecutor(EM_PARALELO) as ex:
                paginas += list(ex.map(pagina, range(1, ultima_pagina(primeira))))
            for h in paginas:
                for p in proposicoes_da_lista(h):
                    achados[p["slug"]] = p
            print(f"BA: proposições {tipo}: {len(paginas)} páginas")
        return achados

    def precisa_detalhe(self, chave: str, ano: int, vistas: dict) -> bool:
        """Detalhe nunca lido, ou do ano corrente e lido há tempo demais (prazo diferente por proposição, para não renovar tudo no mesmo dia)."""
        if chave not in vistas:
            return True
        prazo = RENOVAR_DETALHE_DIAS + zlib.crc32(chave.encode()) % 14
        return ano >= self.hoje.year and (self.hoje - date.fromisoformat(vistas[chave])).days >= prazo

    def coletar_proposicoes(self) -> None:
        deputados = self._deputados()
        hoje = self.hoje
        lista = self.listar_proposicoes()
        vistas = {v["id_fonte"]: v["dia"] for v in self.armazem.ler(CHAVE, "vista_proposicao")}
        chaves = {slug: chave_proposicao(p) for slug, p in lista.items()}
        sem_cache = {slug: p for slug, p in lista.items() if self.precisa_detalhe(chaves[slug], p["ano"], vistas)}

        def detalhe(item):
            slug, p = item
            try:
                return slug, detalhe_proposicao(decodificar(self.baixar(f"{PROPOSICAO}/{slug}", timeout=TIMEOUT)))
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"BA: proposição {slug}: {e}")
                return slug, None

        with ThreadPoolExecutor(EM_PARALELO) as ex:
            detalhes = dict(ex.map(detalhe, sem_cache.items()))
        ligacao = self.ligar(sorted({a for d in detalhes.values() if d for a in autores(d["autor"])}), deputados, uf=UF)
        nomes = {d["id"]: d["nome"] for d in deputados}
        registros: list = []
        sem_par = set()
        n_proposicoes = 0
        for slug, p in lista.items():
            d = detalhes.get(slug)
            if slug not in sem_cache or not d:   # não precisava ler, ou a leitura falhou: fica o que já havia
                continue
            chave = chaves[slug]
            url = f"{PROPOSICAO}/{slug}"
            registros.append(Vista(fonte_id=F_PROPOSICOES, id_fonte=chave, ano=p["ano"], dia=hoje.isoformat()))
            ids = sorted({ligacao[a] for a in autores(d["autor"]) if a in ligacao})
            if not ids:
                sem_par.add(d["autor"])
                continue
            registros.append(Proposicao(
                fonte_id=F_PROPOSICOES, id_fonte=chave, url=url, casa=CASA, tipo=p["sigla"], numero=str(p["numero"]), ano=p["ano"],
                ementa=d["ementa"] or p["ementa"], data=d["dataApresentacao"], situacao=d["situacao"],
                autores=[Autor(nome=nomes.get(i, i), id_fonte=i) for i in ids],
                detalhes={"tipoDescricao": next(desc for sg, desc in TIPOS.values() if sg == p["sigla"]), "linkTexto": p["linkTexto"],
                          "idsAutores": ids, "idsDeputados": ids, "emTramitacao": None}))
            n_proposicoes += 1
            registros.extend(Tramitacao(fonte_id=F_PROPOSICOES, id_fonte=f"{chave}#{i:04d}", url=url, proposicao=chave, casa=CASA, ano=p["ano"],
                                        data=m["data"], descricao=m["texto"]) for i, m in enumerate(d["movimentos"]))
        anos = {p["ano"] for p in lista.values()} | set(self.armazem.anos(CHAVE, "vista_proposicao"))
        registros.extend(comum.coleta_arquivo(F_PROPOSICOES, "materias", ano, hoje) for ano in sorted(anos))
        self.gravar(registros)
        print(f"BA: {n_proposicoes} projetos de deputados novos ou relidos ({len(lista)} lidos, {len(detalhes)} detalhes)")
        if sem_par:
            self.avisar(f"BA: autores sem deputado da lista ({len(sem_par)}): {sorted(sem_par)[:12]}")

    # ------------------------------------------------------------ emendas

    def coletar_emendas(self) -> None:
        deputados = self._deputados()
        pacote = self.json(EMENDAS_API, timeout=TIMEOUT)
        z = zipfile.ZipFile(io.BytesIO(self.baixar(url_zip_emendas(pacote), timeout=TIMEOUT_ARQUIVO)))

        def ligar(nomes):
            return self.ligar(sorted(nomes), deputados, uf=UF)

        por_ano, sem_par = itens_emendas(decodificar(z.read(EMENDAS_CSV)), ligar)
        pagamentos_texto = decodificar(z.read(PAGAMENTOS_CSV))
        for ano, itens in sorted(por_ano.items()):
            self.substituir("emenda", ano, [emenda(i, n) for n, i in enumerate(itens)])
            self.gravar([comum.coleta_arquivo(F_EMENDAS, "emendas", ano, self.hoje)])
        print(f"BA: emendas: {sum(len(v) for v in por_ano.values())} itens em {len(por_ano)} anos")
        numeros = {i["numero"] for itens in por_ano.values() for i in itens if i["numero"]}
        pagamentos = itens_pagamentos(pagamentos_texto, numeros)
        for ano, itens in sorted(pagamentos.items()):
            self.substituir("transferencia", ano, [pagamento(i, n) for n, i in enumerate(itens)])
            self.gravar([comum.coleta_arquivo(F_EMENDAS, "pagamentos", ano, self.hoje)])
        print(f"BA: pagamentos de emendas: {sum(len(v) for v in pagamentos.values())} itens em {len(pagamentos)} anos")
        if sem_par:
            self.avisar(f"BA: emendas sem deputado atual ({len(sem_par)}): {sorted(sem_par)[:10]}")

    # ------------------------------------------------------------ presença

    def listar_sessoes(self, desde: int) -> dict:
        """{id: sessão} das sessões plenárias de `desde` até hoje; lê as páginas de cada ano até uma vir sem sessão nova."""
        achadas = {}
        for ano in range(desde, self.hoje.year + 1):
            params = {"dataInicio": f"{ano}-01-01", "dataFim": f"{ano}-12-31"}
            for pagina in range(0, 60):
                novas = [x for x in sessoes_da_lista(decodificar(self.baixar(SESSOES, params={**params, "page": pagina}, timeout=TIMEOUT)))
                         if x["id"] not in achadas]
                if not novas:
                    break
                achadas.update({x["id"]: x for x in novas})
        return achadas

    def coletar_presenca(self) -> None:
        """Cada sessão é lida uma vez: as sessões já somadas (`Sessao`) não voltam e a presença nova se soma ao que está gravado."""
        deputados = self._deputados()
        hoje = self.hoje
        lidas = {r["id_fonte"]: r["data"] for r in self.armazem.ler(CHAVE, "sessao")}
        contagem = {(r["parlamentar"], periodo_de(r["ano"], r.get("mes"))): [r.get("presencas", 0), r.get("ausencias", 0)]
                    for r in self.armazem.ler(CHAVE, "presenca")}
        ultimo = max(lidas.values(), default=None)
        desde = max(ANO_PRESENCA, int(ultimo[:4])) if ultimo else ANO_PRESENCA
        sessoes = self.listar_sessoes(desde)
        pendentes = [x for i, x in sorted(sessoes.items()) if i not in lidas]

        def ler_sessao(x):
            try:
                return x, frequencia_da_sessao(decodificar(self.baixar(f"{FREQUENCIA}/{x['id']}", timeout=TIMEOUT)))
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"BA: frequência da sessão {x['id']}: {e}")
                return x, None

        novas_lidas: dict[str, str] = {}
        mudadas: set = set()

        def salvar():
            registros = [sessao_lida(i, d) for i, d in novas_lidas.items()] + [presenca(k, contagem[k]) for k in sorted(mudadas)]
            registros.append(comum.coleta_arquivo(F_FREQUENCIA, "presenca", None, hoje))
            self.gravar(registros)
            novas_lidas.clear()
            mudadas.clear()

        novas = 0
        try:
            for inicio in range(0, len(pendentes), 40):
                with ThreadPoolExecutor(EM_PARALELO) as ex:
                    lidos = list(ex.map(ler_sessao, pendentes[inicio: inicio + 40]))
                ligacao = self.ligar(sorted({n for _, f in lidos if f for n in f["presencas"]}), deputados, uf=UF)
                for x, f in lidos:
                    if not f or f["data"] != x["data"]:
                        continue
                    if not f["presencas"]:   # solene ou especial, sem quadro de presença: depois de 60 dias não volta a ser lida
                        if (hoje - date.fromisoformat(f["data"])).days > 60:
                            lidas[x["id"]] = novas_lidas[x["id"]] = f["data"]
                        continue
                    mudadas |= somar_presenca(contagem, f, ligacao)
                    lidas[x["id"]] = novas_lidas[x["id"]] = f["data"]
                    novas += 1
                salvar()
        except PrazoEsgotado:
            salvar()
            self.avisar("BA: prazo esgotado na presença; as sessões lidas ficaram guardadas")
        print(f"BA: presença: {novas} sessões novas de {len(pendentes)} pendentes ({len(lidas)} lidas), {len(contagem)} contagens")
        if not lidas:
            raise RuntimeError("nenhuma sessão lida")


# ---------------------------------------------------------------- contratos (amostras reduzidas das respostas reais)

def conferir_deputados(registro):
    falhas = []
    lista = cartoes(registro["lista"])
    if not lista or not all(d["id"] and d["nome"] and d["partido"] and d["foto"] for d in lista):
        falhas.append("cartões de deputados sem id, nome, partido ou foto")
    dados = ficha(registro["ficha"])
    if not dados["nomeCivil"]:
        falhas.append("ficha sem 'Nome:'")
    return falhas, [] if dados["email"] else ["ficha sem e-mail"]


def conferir_proposicoes(registro):
    falhas = []
    if ultima_pagina(registro["lista"]) < 2:
        falhas.append("paginação (link 'Última Página') não reconhecida")
    itens = proposicoes_da_lista(registro["lista"])
    if not itens or not all(i["ementa"] and i["linkTexto"] for i in itens):
        falhas.append("lista de proposições sem ementa ou link do texto")
    d = detalhe_proposicao(registro["detalhe"])
    falhas += comum.campos_vazios(d, ("autor", "ementa", "dataApresentacao", "situacao"), "proposição")
    return falhas, []


def conferir_emendas(registro):
    falhas = []
    for arquivo in (EMENDAS_CSV, PAGAMENTOS_CSV):
        if arquivo not in registro["arquivos"]:
            falhas.append(f"ZIP sem {arquivo}")
    linha = registro["pagamentos"].splitlines()[1].split(";")
    pagos = itens_pagamentos(registro["pagamentos"], {linha[9].strip('" ')}, 0)
    if not pagos or any(not i["data"] or i["valor"] is None for v in pagos.values() for i in v):
        falhas.append("pagamentos de emendas sem data ou valor")
    por_ano, _ = itens_emendas(registro["csv"], lambda nomes: {n: "x" for n in nomes})
    itens = [i for v in por_ano.values() for i in v]
    if not itens or any(i["empenhado"] is None or not i["objeto"] for i in itens):
        falhas.append("emendas sem ação ou valor empenhado")
    return falhas, []


def conferir_presenca(registro):
    falhas = []
    sessoes = sessoes_da_lista(registro["lista"])
    if not sessoes or not all(x["id"] and x["tipo"] and x["data"] for x in sessoes):
        falhas.append("lista de sessões sem id, tipo ou data")
    f = frequencia_da_sessao(registro["frequencia"])
    if not f or not f["presencas"]:
        falhas.append("frequência da sessão sem data ou sem deputados")
    return falhas, []


CONTRATOS_LEGISLATIVO = [
    {"nome": "estadual_ba_deputados", "fonte": LISTA_URL, "buscar": None, "usados": [], "html": conferir_deputados},
    {"nome": "estadual_ba_proposicoes", "fonte": PROPOSICOES, "buscar": None, "usados": [], "html": conferir_proposicoes},
    {"nome": "estadual_ba_emendas", "fonte": EMENDAS_PAGINA, "buscar": None, "usados": [], "html": conferir_emendas},
    {"nome": "estadual_ba_presenca", "fonte": SESSOES, "buscar": None, "usados": [], "html": conferir_presenca},
]
