"""Ministros de Estado: quem ocupa cada pasta (Planalto e Wikipédia), requerimentos a ministro na Câmara e no Senado e licenças de parlamentares
que viraram ministro.

Grava (pasta `ministros`; a ligação de cada requerimento ao ministro da pasta e dos nomes às pessoas é de `nucleo.identidades`, no `gerar`):

- `Ministro` do Planalto (`ministros.planalto_ministros`): `cargo`, `nome`, `inicio` (dia da coleta em que o par cargo+nome apareceu), `fim` (dia em que
  sumiu; ausente = em exercício) e, em `detalhes`, `ordem` (posição na lista), `coletadoEm` e `atualizadoEm` (o "Atualizado em" da página). A página não
  tem datas: `inicio`/`fim` são os dias vistos.
- `Ministro` da Wikipédia (`ministros.wikipedia_gabinete_api`): `cargo` (ministério), `nome`, `inicio` (posse), `fim` (saída) e, em `detalhes`,
  `pasta` (chave de `nucleo.regras_ministerios`; vazia se não reconhecida), `interino`, `ordem` e `coletadoEm`.
- `Proposicao` da Câmara (`ministros.camara_arquivo_proposicoes`, casa `camara`): requerimentos de informação (RIC) a ministro e de convocação/convite
  (REQ), do arquivo anual; `autores` com o id do deputado; em `detalhes`, `inteiroTeor`, `tramitacao`, `dataStatus`, `orgao`, `coletadoEm` e, lidos da
  tramitação do RIC, `remessa` (ofício ao ministério), `prazoFim`, `resposta`, `lidoEm` (data do status lido) e `temas` (oficiais da Câmara).
- `Proposicao` do Senado (`ministros.senado_requerimentos`, casa `senado`): requerimentos de informações e de convocação de autoridades que citam
  ministro; `tipo` = tipoConteudo; em `detalhes`, `identificacao`, `autoria`, `tramitando`, `deliberacao`, `dataDeliberacao`, `documento` e `coletadoEm`.
- `Parlamentar` de licença (`ministros.camara_historico`, `ministros.senado_afastados`): deputados da legislatura fora de exercício que se licenciaram
  para ser ministro (`detalhes.historico`) e senadores afastados para cargo de ministro ou secretário (`detalhes.afastamentos`).

Incremental: a tramitação de um RIC só é relida quando o status mudou desde `lidoEm` e enquanto não chegou a resposta; ano encerrado (anterior ao
passado) com tudo lido e com tema não é baixado de novo. O prazo da coleta corta a leitura das tramitações: o que ficou sem ler vai para a próxima.
"""

import re
import time
from concurrent.futures import ThreadPoolExecutor

from coleta.base import Coletor as Base
from coleta.base import PrazoEsgotado
from nucleo import normalizar, regras_ministerios
from nucleo.esquemas import Autor, Ministro, Parlamentar, Proposicao

CHAVE = "ministros"
F_PLANALTO = "ministros.planalto_ministros"
F_GABINETE = "ministros.wikipedia_gabinete_api"
F_CAMARA = "ministros.camara_arquivo_proposicoes"
F_SENADO = "ministros.senado_requerimentos"
F_CAMARA_HISTORICO = "ministros.camara_historico"
F_SENADO_AFASTADOS = "ministros.senado_afastados"

API = "https://dadosabertos.camara.leg.br/api/v2"
ARQUIVOS = "https://dadosabertos.camara.leg.br/arquivos"
SENADO = "https://legis.senado.leg.br/dadosabertos"
PLANALTO = "https://www.gov.br/planalto/pt-br/conheca-a-presidencia/ministros-e-ministras"
GABINETE_PAGINA = "Lista de membros do gabinete de Lula (2023–presente)"
GABINETE_URL = "https://pt.wikipedia.org/wiki/Lista_de_membros_do_gabinete_de_Lula_(2023%E2%80%93presente)"
GABINETE_API = "https://pt.wikipedia.org/w/api.php"
FICHA_CAMARA = "https://www.camara.leg.br/proposicoesWeb/fichadetramitacao?idProposicao="
PERFIL_DEPUTADO = "https://www.camara.leg.br/deputados/"
PERFIL_SENADOR = "https://www25.senado.leg.br/web/senadores/senador/-/perfil/"
LEGISLATURA = 57
MINIMO_GABINETE = 40        # menos linhas que isso é mudança de layout da tabela
MINIMO_PLANALTO = 20        # menos que isso na página é mudança de layout, não reforma ministerial
ANO_INICIAL = 2023          # governo atual começa em 1º de janeiro de 2023
TRABALHADORES = 6
TIPOS_SENADO = ("Informações", "Convocação de autoridades")
LEITURA = ("remessa", "prazoFim", "resposta", "lidoEm", "temas")
JSON = {"Accept": "application/json"}


def fonte_camara(ano: int) -> str:
    return f"{ARQUIVOS}/proposicoes/json/proposicoes-{ano}.json"


def fonte_senado(ano: int) -> str:
    return f"{SENADO}/processo?sigla=RQS&ano={ano}"


FONTE_LICENCAS = {"camara": f"{API}/deputados/{{id}}/historico", "senado": f"{SENADO}/senador/lista/afastados.json"}


def limpar(html: str | None) -> str:
    """Texto de um trecho de HTML: sem tags, entidades resolvidas e espaços compactados."""
    import html as h

    return " ".join(h.unescape(re.sub(r"<[^>]+>", " ", html or "")).split())


def compactar(texto) -> str | None:
    return " ".join((texto or "").split()) or None


def ministro(texto: str | None) -> bool:
    return "ministr" in normalizar.sem_acento(texto or "")


def convocacao(texto: str | None) -> bool:
    return ministro(texto) and re.search(r"convoca|convite|convida", normalizar.sem_acento(texto or "")) is not None


def _numero(valor):
    return int(valor) if valor is not None and str(valor).isdigit() else valor


def _id(valor):
    return int(valor) if valor is not None and str(valor).isdigit() else valor


# ---------------------------------------------------------------- Planalto

def ler_planalto(html: str) -> tuple[list[dict], str | None]:
    """[{cargo, nome}] e o "Atualizado em" (ISO) da página: cada cargo vem em negrito e o nome no parágrafo seguinte."""
    corpo = html[html.find('id="parent-fieldname-text"'):] if 'id="parent-fieldname-text"' in html else html
    pares = re.findall(r"<p[^>]*>\s*<strong>(.*?)</strong>\s*</p>\s*<p[^>]*>(.*?)</p>", corpo, re.S)
    lista = [{"cargo": limpar(c), "nome": limpar(n)} for c, n in pares]
    m = re.search(r'documentModified">.*?class="value">\s*(\d\d/\d\d/\d{4})', html, re.S)
    return [x for x in lista if x["cargo"] and x["nome"]], normalizar.data_br_iso(m.group(1)) if m else None


def atualizar_planalto(anterior: dict | None, lidos: list[dict], hoje: str) -> dict:
    """Mantém `vistoDesde` de quem continua, abre quem entrou e fecha (`vistoAte`) quem saiu."""
    def chave(x):
        return normalizar.sem_acento(x["cargo"]), normalizar.sem_acento(x["nome"])

    antes = {chave(x): x for x in (anterior or {}).get("atuais", [])}
    atuais = [{**x, "vistoDesde": antes.get(chave(x), {}).get("vistoDesde") or hoje} for x in lidos]
    agora = {chave(x) for x in lidos}
    saidas = [{**x, "vistoAte": hoje} for k, x in antes.items() if k not in agora]
    return {"atuais": atuais, "anteriores": (anterior or {}).get("anteriores", []) + saidas}


def registros_planalto(novo: dict, coletado: str, atualizado: str | None) -> list[Ministro]:
    registros = []
    for itens in (novo["atuais"], novo["anteriores"]):
        for ordem, x in enumerate(itens):
            registros.append(Ministro(fonte_id=F_PLANALTO, id_fonte=f"{x['cargo']}|{x['nome']}|{x['vistoDesde']}", url=PLANALTO, nome=x["nome"],
                                      cargo=x["cargo"], inicio=x["vistoDesde"], fim=x.get("vistoAte"),
                                      detalhes={"ordem": ordem, "coletadoEm": coletado, "atualizadoEm": atualizado}))
    return registros


def planalto_de(registros) -> dict:
    """{atuais, anteriores} no formato de planalto.json, na ordem em que foram gravados."""
    meus = [r for r in registros if r.fonte_id == F_PLANALTO]

    def lista(escolhidos):
        itens = []
        for r in sorted(escolhidos, key=lambda r: r.detalhes.get("ordem", 0)):
            item = {"cargo": r.cargo, "nome": r.nome, "vistoDesde": r.inicio}
            if r.fim:
                item["vistoAte"] = r.fim
            itens.append(item)
        return itens

    return {"atuais": lista(r for r in meus if not r.fim), "anteriores": lista(r for r in meus if r.fim)}


# ---------------------------------------------------------------- gabinete (Wikipédia)

def _celula_wiki(c: str) -> str:
    """Texto visível de uma célula de wikitexto: sem referências, ficheiros, modelos, tags nem colchetes de link."""
    c = re.sub(r"<ref[^>]*?/>|<ref[^>]*>.*?</ref>|<!--.*?-->", "", c, flags=re.S)
    c = re.sub(r"\[\[(?:Ficheiro|Arquivo|File):[^\]]*\]\]", "", c)
    c = re.sub(r"\{\{[^{}]*\}\}", "", c)
    c = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", c)
    return limpar(c.replace("'", ""))


def _data_wiki(c: str) -> str | None:
    """"1.º de janeiro de 2023" -> "2023-01-01"; "Em exercício" ou vazio -> None."""
    m = re.search(r"(\d{1,2})\D{0,3}\s+de\s+([^\W\d_]+)\s+de\s+(\d{4})", _celula_wiki(c))
    mes = normalizar.mes_numero(m.group(2)) if m else None
    return f"{m.group(3)}-{mes:02d}-{int(m.group(1)):02d}" if m and mes else None


def ler_gabinete(wikitexto: str) -> list[dict]:
    """[{ministerio, pasta, nome, posse, saida?, interino?}] da primeira tabela do artigo. A linha tem ministério, foto, nome, partido,
    posse, saída e, às vezes, referência; quando o ministério ocupa várias linhas (`rowspan`) as seguintes começam na foto."""
    ini = wikitexto.find("{|")
    tabela = wikitexto[ini:wikitexto.find("\n|}", ini)] if ini >= 0 else ""
    itens, ministerio = [], None
    for linha in tabela.split("\n|-")[1:]:
        cel = [c[1:] for c in linha.strip().split("\n") if c.startswith("|") and not c.startswith("|}")]
        if linha.lstrip().startswith("!") or len(cel) < 5:
            continue
        if not cel[0].lstrip().startswith(("[[Ficheiro", "[[Arquivo", "[[File")):
            ministerio = _celula_wiki(re.sub(r'^\s*rowspan="?\d+"?\s*\|', "", cel[0]))
            cel = cel[1:]
        nome = _celula_wiki(cel[1])
        posse = _data_wiki(cel[3])
        if not (ministerio and nome and posse):
            continue
        item = {"ministerio": ministerio, "pasta": regras_ministerios.pasta_do_cargo(ministerio),
                "nome": re.sub(r"\s*\(interin[ao]\)", "", nome).strip(), "posse": posse}
        if saida := _data_wiki(cel[4]):
            item["saida"] = saida
        if "interin" in nome.lower():
            item["interino"] = True
        itens.append(item)
    return itens


def registros_gabinete(itens: list[dict], coletado: str) -> list[Ministro]:
    registros = {}
    for ordem, i in enumerate(itens):
        detalhes = {"pasta": i.get("pasta"), "ordem": ordem, "coletadoEm": coletado}
        if i.get("interino"):
            detalhes["interino"] = True
        registros[f"{i['ministerio']}|{i['nome']}|{i['posse']}"] = Ministro(
            fonte_id=F_GABINETE, id_fonte=f"{i['ministerio']}|{i['nome']}|{i['posse']}", url=GABINETE_URL, nome=i["nome"], cargo=i["ministerio"],
            inicio=i["posse"], fim=i.get("saida"), detalhes=detalhes)
    return list(registros.values())


def gabinete_de(registros) -> list[dict]:
    itens = []
    for r in sorted((r for r in registros if r.fonte_id == F_GABINETE), key=lambda r: r.detalhes.get("ordem", 0)):
        item = {"ministerio": r.cargo, "pasta": r.detalhes.get("pasta"), "nome": r.nome, "posse": r.inicio}
        if r.fim:
            item["saida"] = r.fim
        if r.detalhes.get("interino"):
            item["interino"] = True
        itens.append(item)
    return itens


# ---------------------------------------------------------------- Câmara e Senado

def filtrar_camara(props: list, autores: list) -> dict:
    """{id: item} dos RIC a ministro e REQ de convocação/convite de ministro, com os autores como vieram."""
    por_prop: dict[int, list] = {}
    for a in sorted(autores, key=lambda a: int(a.get("ordemAssinatura") or 0)):
        por_prop.setdefault(a["idProposicao"], []).append([a.get("idDeputadoAutor") or None, a.get("nomeAutor")])
    itens = {}
    for p in props:
        if not ((p["siglaTipo"] == "RIC" and ministro(p.get("ementa"))) or (p["siglaTipo"] == "REQ" and convocacao(p.get("ementa")))):
            continue
        st = p.get("ultimoStatus") or {}
        itens[str(p["id"])] = {
            "tipo": p["siglaTipo"], "numero": p["numero"], "ano": p["ano"], "ementa": compactar(p.get("ementa")),
            "dataApresentacao": normalizar.data_iso(p.get("dataApresentacao")), "inteiroTeor": p.get("urlInteiroTeor") or None,
            "situacao": st.get("descricaoSituacao"), "tramitacao": st.get("descricaoTramitacao"),
            "dataStatus": normalizar.data_iso(st.get("data")), "orgao": st.get("siglaOrgao"), "autores": por_prop.get(p["id"], []),
        }
    return itens


def temas_dos_ric(linhas: list) -> dict[str, list[str]]:
    """{id do RIC: temas oficiais da Câmara, do mais ao menos relevante}, do arquivo anual proposicoesTemas. Só os RIC têm tema
    nesse arquivo; convocações (REQ) ficam sem."""
    por_id: dict[str, list[str]] = {}
    for lin in sorted(linhas, key=lambda x: -(x.get("relevancia") or 0)):
        m = re.search(r"/proposicoes/(\d+)/?$", lin.get("uriProposicao") or "")
        if m and lin.get("siglaTipo") == "RIC" and lin.get("tema") and lin["tema"] not in por_id.setdefault(m.group(1), []):
            por_id[m.group(1)].append(lin["tema"])
    return por_id


PRAZO = re.compile(r"a (\d\d/\d\d/\d{4})\)")


def leitura_tramitacao(tramitacoes: list) -> dict:
    """remessa (ofício ao ministério), fim do prazo de resposta e dia em que a resposta chegou, da tramitação do RIC."""
    saida = {}
    for t in tramitacoes:
        desc, dia = normalizar.sem_acento(t.get("descricaoTramitacao")), normalizar.data_iso(t.get("dataHora"))
        if desc.startswith("remessa a ministerio"):
            saida["remessa"] = dia
        elif desc.startswith("abertura de prazo") and (m := PRAZO.search(t.get("despacho") or "")):
            saida["prazoFim"] = normalizar.data_br_iso(m.group(1))
        elif desc.startswith("recebimento de resposta") and "resposta" not in saida:
            saida["resposta"] = dia
    return saida


def pendente(novo: dict, velho: dict | None) -> bool:
    """RIC cuja tramitação precisa ser lida: sem resposta registrada e com status diferente do lido."""
    return novo["tipo"] == "RIC" and not (velho or {}).get("resposta") and (velho or {}).get("lidoEm") != novo["dataStatus"]


def filtrar_senado(processos: list) -> dict:
    itens = {}
    for p in processos:
        if (p.get("tipoConteudo") or "").strip() not in TIPOS_SENADO or not ministro(p.get("ementa")):
            continue
        itens[str(p["id"])] = {
            "identificacao": p.get("identificacao"), "tipoConteudo": p["tipoConteudo"].strip(), "ementa": compactar(p.get("ementa")),
            "autoria": p.get("autoria"), "dataApresentacao": normalizar.data_iso(p.get("dataApresentacao")), "tramitando": p.get("tramitando") == "Sim",
            "deliberacao": p.get("siglaTipoDeliberacao"), "dataDeliberacao": normalizar.data_iso(p.get("dataDeliberacao")),
            "documento": p.get("urlDocumento"),
        }
    return itens


def registro_camara(id_: str, item: dict, ano: int, coletado: str) -> Proposicao:
    detalhes = {k: item.get(k) for k in ("inteiroTeor", "tramitacao", "dataStatus", "orgao")}
    detalhes.update({k: item[k] for k in LEITURA if k in item})
    detalhes["coletadoEm"] = coletado
    if item.get("ano") != ano:
        detalhes["ano"] = item.get("ano")
    autores = [Autor(nome=nome or "", id_fonte=None if idd is None else str(idd)) for idd, nome in item.get("autores", [])]
    return Proposicao(fonte_id=F_CAMARA, id_fonte=id_, url=f"{FICHA_CAMARA}{id_}", casa="camara", tipo=item.get("tipo"),
                      numero=None if item.get("numero") is None else str(item["numero"]), ano=ano, ementa=item.get("ementa"),
                      data=item.get("dataApresentacao"), situacao=item.get("situacao"), autores=autores, detalhes=detalhes)


def item_camara(r: Proposicao) -> dict:
    d = r.detalhes
    item = {"tipo": r.tipo, "numero": _numero(r.numero), "ano": d.get("ano", r.ano), "ementa": r.ementa, "dataApresentacao": r.data,
            "inteiroTeor": d.get("inteiroTeor"), "situacao": r.situacao, "tramitacao": d.get("tramitacao"), "dataStatus": d.get("dataStatus"),
            "orgao": d.get("orgao"), "autores": [[_id(a.id_fonte), a.nome or None] for a in r.autores]}
    item.update({k: d[k] for k in LEITURA if k in d})
    return item


def registro_senado(id_: str, item: dict, ano: int, coletado: str) -> Proposicao:
    detalhes = {k: item.get(k) for k in ("identificacao", "autoria", "tramitando", "deliberacao", "dataDeliberacao", "documento")}
    detalhes["coletadoEm"] = coletado
    return Proposicao(fonte_id=F_SENADO, id_fonte=id_, url=item.get("documento") or f"{SENADO}/processo/{id_}", casa="senado", tipo=item.get("tipoConteudo"),
                      ano=ano, ementa=item.get("ementa"), data=item.get("dataApresentacao"), detalhes=detalhes)


def item_senado(r: Proposicao) -> dict:
    d = r.detalhes
    return {"identificacao": d.get("identificacao"), "tipoConteudo": r.tipo, "ementa": r.ementa, "autoria": d.get("autoria"),
            "dataApresentacao": r.data, "tramitando": d.get("tramitando"), "deliberacao": d.get("deliberacao"),
            "dataDeliberacao": d.get("dataDeliberacao"), "documento": d.get("documento")}


# ---------------------------------------------------------------- licenças

def afastamentos_senado(lista: dict) -> dict:
    """{codigo: {nome, afastamentos}} dos exercícios encerrados para ocupar cargo de ministro/secretário."""
    raiz = next(iter(lista.values()))
    saida = {}
    for p in raiz["Parlamentares"]["Parlamentar"]:
        ex = ((p.get("Mandato") or {}).get("Exercicios") or {}).get("Exercicio") or []
        afast = [{"inicio": normalizar.data_iso(e.get("DataInicio")), "fim": normalizar.data_iso(e.get("DataFim")),
                  "cargo": e.get("DescricaoCargoAssumido"), "uf": e.get("UFCargoAssumido")}
                 for e in (ex if isinstance(ex, list) else [ex]) if ministro(e.get("DescricaoCausaAfastamento"))]
        if afast:
            ident = p["IdentificacaoParlamentar"]
            saida[ident["CodigoParlamentar"]] = {"nome": ident["NomeParlamentar"], "afastamentos": afast}
    return saida


def registros_licencas(camara: dict, senado: dict, coletado: str) -> list[Parlamentar]:
    registros = [Parlamentar(fonte_id=F_CAMARA_HISTORICO, id_fonte=str(did), url=f"{PERFIL_DEPUTADO}{did}", casa="camara", nome=v["nome"],
                             detalhes={"historico": v["historico"], "coletadoEm": coletado}) for did, v in camara.items()]
    registros += [Parlamentar(fonte_id=F_SENADO_AFASTADOS, id_fonte=str(cod), url=f"{PERFIL_SENADOR}{cod}", casa="senado", nome=v["nome"],
                              detalhes={"afastamentos": v["afastamentos"], "coletadoEm": coletado}) for cod, v in senado.items()]
    return registros


def licencas_de(registros) -> dict:
    camara = {r.id_fonte: {"nome": r.nome, "historico": r.detalhes["historico"]} for r in registros if r.casa == "camara"}
    senado = {r.id_fonte: {"nome": r.nome, "afastamentos": r.detalhes["afastamentos"]} for r in registros if r.casa == "senado"}
    return {"camara": camara, "senado": senado}


CONTRATOS = [
    {"nome": "camara_arquivo_proposicoes", "fonte": f"{ARQUIVOS}/proposicoes/json/proposicoes-{{ano}}.json", "buscar": None,
     "usados": ["dados[].id", "dados[].siglaTipo", "dados[].numero", "dados[].ano", "dados[].ementa", "dados[].dataApresentacao", "dados[].urlInteiroTeor",
                "dados[].ultimoStatus.data", "dados[].ultimoStatus.descricaoSituacao", "dados[].ultimoStatus.descricaoTramitacao",
                "dados[].ultimoStatus.siglaOrgao"]},
    {"nome": "camara_tramitacoes_ric", "fonte": f"{API}/proposicoes/{{id}}/tramitacoes", "buscar": None,
     "usados": ["dados[].descricaoTramitacao", "dados[].despacho", "dados[].dataHora"]},
    {"nome": "camara_arquivo_autores", "fonte": f"{ARQUIVOS}/proposicoesAutores/json/proposicoesAutores-{{ano}}.json", "buscar": None,
     "usados": ["dados[].idProposicao", "dados[].idDeputadoAutor", "dados[].nomeAutor", "dados[].ordemAssinatura"]},
    {"nome": "camara_arquivo_temas_ric", "fonte": f"{ARQUIVOS}/proposicoesTemas/json/proposicoesTemas-{{ano}}.json", "buscar": None,
     "usados": ["dados[].uriProposicao", "dados[].siglaTipo", "dados[].tema", "dados[].relevancia"]},
    {"nome": "senado_requerimentos", "fonte": f"{SENADO}/processo?sigla=RQS&ano={{ano}}", "buscar": None,
     "usados": ["[].id", "[].identificacao", "[].tipoConteudo", "[].ementa", "[].autoria", "[].dataApresentacao", "[].tramitando", "[].urlDocumento"]},
    {"nome": "senado_afastados", "fonte": f"{SENADO}/senador/lista/afastados.json", "buscar": None,
     "usados": ["AfastamentoAtual.Parlamentares.Parlamentar[].IdentificacaoParlamentar.CodigoParlamentar",
                "AfastamentoAtual.Parlamentares.Parlamentar[].IdentificacaoParlamentar.NomeParlamentar", "**DescricaoCausaAfastamento",
                "**DescricaoCargoAssumido", "**DataInicio", "**DataFim"]},
    {"nome": "planalto_ministros", "fonte": PLANALTO, "buscar": None, "usados": []},
]


class Coletor(Base):
    CHAVE = CHAVE
    CONTRATOS = CONTRATOS

    def etapas(self):
        etapas = [("planalto", self.planalto), ("gabinete", self.gabinete), ("licencas", self.licencas)]
        for ano in range(self.hoje.year, ANO_INICIAL - 1, -1):   # do ano corrente para trás: o prazo corta os anos velhos primeiro
            etapas += [(f"camara {ano}", lambda a=ano: self.camara(a)), (f"senado {ano}", lambda a=ano: self.senado(a))]
        return etapas

    # ------------------------------------------------------------ gravação

    def _trocar(self, modelo, ano: int | None, fonte_id: str, novos) -> None:
        """Troca no arquivo da entidade (e ano) os registros da fonte, mantendo os das outras fontes."""
        resto = [r for r in self.armazem.ler_modelos(self.CHAVE, modelo, ano) if r.fonte_id != fonte_id]
        self.substituir(modelo.ENTIDADE, ano, resto + list(novos))

    def _lido(self, chave: str) -> bool:
        return chave in self.estado.get("lidos", [])

    def _marcar_lido(self, chave: str) -> None:
        lidos = self.estado.setdefault("lidos", [])
        if chave not in lidos:
            lidos.append(chave)

    # ------------------------------------------------------------ rede

    def todos(self, caminho: str, **params) -> list:
        """Segue a paginação (links rel=next) da API da Câmara e junta todos os itens."""
        resp = self.json(f"{API}{caminho}", params={"itens": 100, **params}, headers=JSON, timeout=60)
        itens = list(resp.get("dados", []))
        while prox := next((lin["href"] for lin in resp.get("links", []) if lin.get("rel") == "next"), None):
            resp = self.json(prox, headers=JSON, timeout=60)
            itens.extend(resp.get("dados", []))
        return itens

    def baixar_arquivo(self, nome: str, ano: int) -> list:
        """Arquivo anual da Câmara (o de proposições passa de 70 MB e às vezes chega cortado: tenta de novo)."""
        url = f"{ARQUIVOS}/{nome}/json/{nome}-{ano}.json"
        for tentativa in range(3):
            try:
                return self.json(url, timeout=300)["dados"]
            except PrazoEsgotado:
                raise
            except Exception:  # noqa: BLE001
                if tentativa == 2:
                    raise
                time.sleep(5)

    def ler_tramitacao(self, id_: str) -> dict:
        return leitura_tramitacao(self.json(f"{API}/proposicoes/{id_}/tramitacoes", headers=JSON, timeout=60).get("dados", []))

    # ------------------------------------------------------------ etapas

    def planalto(self) -> None:
        lidos, atualizado = ler_planalto(self.get(PLANALTO, headers={"Accept": "text/html"}).text)   # sem Accept HTML o gov.br responde 401/404
        if len(lidos) < MINIMO_PLANALTO:
            raise RuntimeError(f"só {len(lidos)} ministros reconhecidos na página; mantendo a lista anterior")
        anterior = planalto_de(self.armazem.ler_modelos(self.CHAVE, Ministro))
        novo = atualizar_planalto(anterior, lidos, self.hoje.isoformat())
        self._trocar(Ministro, None, F_PLANALTO, registros_planalto(novo, self.hoje.isoformat(), atualizado))

    def gabinete(self) -> None:
        params = {"action": "parse", "page": GABINETE_PAGINA, "prop": "wikitext", "format": "json", "formatversion": 2, "redirects": 1}
        itens = ler_gabinete(self.json(GABINETE_API, timeout=60, params=params)["parse"]["wikitext"])
        if len(itens) < MINIMO_GABINETE:
            raise RuntimeError(f"só {len(itens)} linhas na tabela do gabinete; mantendo a lista anterior")
        self._trocar(Ministro, None, F_GABINETE, registros_gabinete(itens, self.hoje.isoformat()))

    def historico_deputado(self, did: int) -> list:
        return [{"data": normalizar.data_iso(x.get("dataHora")), "situacao": x.get("situacao"), "condicao": x.get("condicaoEleitoral"),
                 "descricao": (x.get("descricaoStatus") or "").strip() or None}
                for x in self.json(f"{API}/deputados/{did}/historico", headers=JSON, timeout=60).get("dados", [])
                if x.get("idLegislatura") == LEGISLATURA]

    def licencas_camara(self) -> dict:
        """Deputados da legislatura fora de exercício que se licenciaram para ser ministro, com o histórico da legislatura."""
        atuais = {d["id"] for d in self.todos("/deputados")}
        fora = {d["id"]: d["nome"] for d in self.todos("/deputados", idLegislatura=LEGISLATURA) if d["id"] not in atuais}
        with ThreadPoolExecutor(4) as ex:
            hist = dict(zip(fora, ex.map(self.historico_deputado, fora)))
        return {str(did): {"nome": fora[did], "historico": h} for did, h in hist.items() if any(ministro(x["descricao"]) for x in h)}

    def licencas(self) -> None:
        senado = {}
        for lista in ("atual", "afastados"):
            senado.update(afastamentos_senado(self.json(f"{SENADO}/senador/lista/{lista}.json", headers=JSON, timeout=120)))
        camara = self.licencas_camara()
        self.substituir("parlamentar", None, registros_licencas(camara, senado, self.hoje.isoformat()))

    def camara(self, ano: int) -> None:
        antigo = {r.id_fonte: item_camara(r) for r in self.armazem.ler_modelos(self.CHAVE, Proposicao, ano) if r.fonte_id == F_CAMARA}
        if self.ano_encerrado("proposicao", ano) and all(i["tipo"] != "RIC" or (i.get("lidoEm") and "temas" in i) for i in antigo.values()):
            return   # ano encerrado só para de ser lido depois que todas as tramitações foram lidas uma vez
        itens = filtrar_camara(self.baixar_arquivo("proposicoes", ano), self.baixar_arquivo("proposicoesAutores", ano))
        try:
            temas = temas_dos_ric(self.baixar_arquivo("proposicoesTemas", ano))
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            self.avisar(f"ministros: temas dos RIC de {ano}: {e}")
            temas = None
        fila = []
        for id_, item in itens.items():
            velho = antigo.get(id_) or {}
            item.update({k: velho[k] for k in LEITURA if k in velho})
            if temas is not None and item["tipo"] == "RIC":
                item["temas"] = temas.get(id_, [])
            if pendente(item, velho):
                fila.append(id_)
        esgotado = []

        def ler(id_):
            try:
                return id_, self.ler_tramitacao(id_)
            except PrazoEsgotado:
                esgotado.append(id_)
            except Exception as e:  # noqa: BLE001
                self.avisar(f"ministros: tramitação do RIC {id_}: {e}")
            return id_, None

        lidos = 0
        with ThreadPoolExecutor(TRABALHADORES) as ex:
            for id_, r in ex.map(ler, fila):
                if r is not None:
                    itens[id_].update({**r, "lidoEm": itens[id_]["dataStatus"]})
                    lidos += 1
        coletado = self.hoje.isoformat()
        self._trocar(Proposicao, ano, F_CAMARA, (registro_camara(id_, item, ano, coletado) for id_, item in itens.items()))
        if lidos < len(fila):
            self.avisar(f"ministros: Câmara {ano}: {len(fila) - lidos} tramitações ficaram para a próxima coleta")
        if esgotado:
            raise PrazoEsgotado("prazo de coleta esgotado")

    def senado(self, ano: int) -> None:
        chave = f"senado-{ano}"
        guardado = any(r.fonte_id == F_SENADO for r in self.armazem.ler_modelos(self.CHAVE, Proposicao, ano))
        if ano < self.hoje.year - 1 and (guardado or self._lido(chave)):
            return
        itens = filtrar_senado(self.json(fonte_senado(ano), headers=JSON, timeout=120))
        coletado = self.hoje.isoformat()
        self._trocar(Proposicao, ano, F_SENADO, (registro_senado(id_, item, ano, coletado) for id_, item in itens.items()))
        self._marcar_lido(chave)
