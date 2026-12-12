"""
Registro de eventos: tudo o que mudou nos dados em cada dia, com fonte, por local e, quando dá, por político.

Compara os dados de duas execuções (duas árvores no formato antigo de `dados/`, montadas com `coleta.legado.exportar_tudo` a partir
do armazém de cada execução) e acrescenta os eventos novos em `base/eventos/AAAA-MM.jsonl`. O registro só cresce: um evento gravado
nunca é apagado nem reescrito, e rodar o mesmo dia de novo não duplica (o id sai do dia, do local, do título e da mudança).
RSS, e-mail e a página Histórico leem essa fonte só (`ler_eventos`); cada evento traz a fonte (`fonte_id`, `url`, `fontes`).

Formato de `base/eventos/`:
    AAAA-MM.jsonl   uma linha por evento (`nucleo.esquemas.Evento`, `model_dump(mode="json")`), ordenado por data e id
    dias.jsonl      uma linha por dia (`nucleo.esquemas.DiaEventos`): instantes das coletas, nome dos locais e cobertura

O dia é o da descoberta: o de 27/10 pode trazer um ato de 26/10 encontrado só nessa coleta, com a data real em `data_do_ato`. Só entra
o que tem data do ato até JANELA_ATO_DIAS (3) dias antes da coleta, ou nenhuma data; o resto continua no site, fora do registro.

Cada evento do dia (formato do extrator, também o que a página Histórico lê; `para_evento`/`do_evento` convertem):
    local         "BR", "UF:SP" ou "MUN:SP" (capital)                 uf          estado de quem aparece (filtro por estado)
    categoria     nova, situacao, votacao, eleicao, ministro, lote    titulo      título curto (ex.: "PL 123/2026")
    politicos     [{codigo: código do "Fique informado" ou null, nome, pagina: página no site ou null}]
    texto         ementa, despacho                                    mudanca     [antes, depois] de uma mudança
    resumo        placar, resultado                                   dataDoAto   data do ato (AAAA-MM-DD); dataDoAtoAproximada: é só a de apresentação
    fontes        [[rótulo, URL], ...]
    relevancia    3 marco (votação, projeto aprovado/sancionado/vetado, eleito), 2 projeto de verdade, 1 o resto
    quantidade    só no evento "lote": quantos registros de baixa relevância ele resume (acima de LIMITE_LOTE por local)
    titulos       só no evento "lote": os títulos resumidos, em ordem
O dia traz também "cobertura": para cada local, o nome, quantos itens saíram (itens) e o status: novidade, irrelevante (dados mudaram
sem virar item), parado, falha (a coleta não gravou nada no dia) ou sem_cobertura.

Uso:
    python -m acompanhar.eventos --antes <base anterior> --depois <base> [--data AAAA-MM-DD] [--site site/dados]
"""

import argparse
import contextlib
import json
import os
import re
import tempfile
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from datetime import date, datetime, timedelta
from pathlib import Path

from acompanhar import historico_ministros
from nucleo import cadastro_proposicoes, identidades, ids, regras_fuso, regras_ministerios
from nucleo.esquemas import DiaEventos, Evento

RAIZ = Path(__file__).resolve().parent.parent
SITE_DADOS = RAIZ / "site" / "dados"
PASTA_EVENTOS = "eventos"
ARQUIVO_DIAS = "dias.jsonl"

CAMARA_API = "https://dadosabertos.camara.leg.br/api/v2"
SENADO_MATERIA = "https://www25.senado.leg.br/web/atividade/materias/-/materia/"
TSE_DADOS = "https://dadosabertos.tse.jus.br"
SENADO_DADOS = "https://legis.senado.leg.br/dadosabertos"
PLANALTO_MINISTROS = "https://www.gov.br/planalto/pt-br/conheca-a-presidencia/ministros-e-ministras"
TSE_CDN = "https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_cand/consulta_cand_{ano}.zip"
UFS = {"AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas", "BA": "Bahia", "CE": "Ceará", "DF": "Distrito Federal",
       "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão", "MT": "Mato Grosso", "MS": "Mato Grosso do Sul", "MG": "Minas Gerais",
       "PA": "Pará", "PB": "Paraíba", "PR": "Paraná", "PE": "Pernambuco", "PI": "Piauí", "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte",
       "RS": "Rio Grande do Sul", "RO": "Rondônia", "RR": "Roraima", "SC": "Santa Catarina", "SP": "São Paulo", "SE": "Sergipe", "TO": "Tocantins"}
# a situação só vira evento para projetos de verdade; requerimentos, emendas e pareceres entram só quando são apresentados
PROJETOS = {"PL", "PLP", "PEC", "PDL", "MPV", "PRC", "PLN", "PLV", "PFC", "PLC", "PLS", "PRS", "PDS"}
LIMITE_TEXTO = 1200
# "projeto de verdade": sigla acima ou, nas Assembleias e prefeituras, o nome do tipo por extenso
DESCRICAO_PROJETO = ("projeto de", "proposta de emenda", "medida provisória")
MARCO_SITUACAO = re.compile(r"aprovad|sancionad|vetad|promulgad|arquivad|rejeitad|retirad|transformad|prejudicad", re.I)
JANELA_ATO_DIAS = 3       # só entra no registro o que tem data do ato até esse tanto de dias antes da coleta (ou nenhuma data)
LIMITE_LOTE = 40          # por local: acima disso, os eventos de baixa relevância viram um evento só
PREFIXOS_BR = ("dados/proposicoes", "dados/proposicoes_cadastro", "dados/proposicoes_detalhe.json", "dados/votacoes", "dados/senado_materias.json",
               "dados/senado_votacoes", "dados/executivo.json", "dados/ministros")
LIMITE_ELEICAO = 200      # por arquivo do TSE; acima disso é carga em lote (eleição nova, recoleta), resumida em um evento só


# ---------------------------------------------------------------- leitura das árvores

class Arvore:
    """Uma árvore no formato antigo de `dados/`: os caminhos têm o prefixo `dados/` (como no git) e `raiz` é a pasta que o substitui."""

    def __init__(self, raiz):
        self.raiz = Path(raiz)

    def _arquivo(self, caminho: str) -> Path:
        return self.raiz / caminho.removeprefix("dados/")

    def carregar(self, caminho: str):
        try:
            return json.loads(self._arquivo(caminho).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def listar(self, prefixo: str) -> list[str]:
        """Arquivos (com o prefixo `dados/`) sob o diretório `prefixo`, ou o próprio arquivo; um prefixo que acaba em `_` casa pelo começo do nome."""
        alvo = self._arquivo(prefixo.rstrip("/"))
        saida = []
        if alvo.is_file():
            saida.append(prefixo)
        elif alvo.is_dir() or prefixo.endswith("_"):
            pasta = alvo if alvo.is_dir() else alvo.parent
            if pasta.is_dir():
                for atual, _, nomes in os.walk(pasta):
                    for nome in nomes:
                        rel = (Path(atual) / nome).relative_to(self.raiz).as_posix()
                        if alvo.is_dir() or f"dados/{rel}".startswith(prefixo):
                            saida.append(f"dados/{rel}")
        return sorted(saida)

    def bytes(self, caminho: str) -> bytes | None:
        try:
            return self._arquivo(caminho).read_bytes()
        except OSError:
            return None


def ler_lote(arv: Arvore, caminhos: list[str]) -> dict:
    """{caminho: JSON} dos arquivos que existem na árvore com JSON válido."""
    return {c: x for c in caminhos if (x := arv.carregar(c)) is not None}


def listar(arv: Arvore, prefixo: str) -> list[str]:
    return arv.listar(prefixo)


def arquivos(antes: Arvore, depois: Arvore, prefixo: str) -> list[str]:
    """Arquivos sob `prefixo` que existem só em uma das árvores ou têm conteúdo diferente."""
    return [c for c in sorted(set(antes.listar(prefixo)) | set(depois.listar(prefixo))) if antes.bytes(c) != depois.bytes(c)]


def objetos_em(arv: Arvore, arquivos_deputados: dict | None = None) -> dict:
    """{id: {id, siglaTipo, numero, ano, ementa}} das proposições da Câmara na árvore: o cadastro (dados/proposicoes_cadastro/)
    e, para dados antigos, os objetos que os arquivos de deputado ainda traziam (`arquivos_deputados`: {caminho: conteúdo})."""
    anos = {int(Path(c).stem) if Path(c).stem.isdigit() else None: arv.carregar(c) for c in arv.listar("dados/proposicoes_cadastro")}
    meta = cadastro_proposicoes.ler_anos(anos)
    for conteudo in (arquivos_deputados or {}).values():
        for p in cadastro_proposicoes.itens_legados(conteudo):
            meta.setdefault(p["id"], p)
    return meta


def na_janela_do_ato(data_ato, dia_coleta: str | None) -> bool:
    """Se uma novidade com essa data do ato entra no registro: data até JANELA_ATO_DIAS antes do dia da coleta, ou sem data (ou ilegível)."""
    try:
        return (date.fromisoformat(dia_coleta) - date.fromisoformat(str(data_ato)[:10])).days <= JANELA_ATO_DIAS
    except (TypeError, ValueError):
        return True


def dia_da_coleta(timestamp: int) -> str:
    """Dia (AAAA-MM-DD, Brasília) em que a coleta rodou: é o dia do registro, e as novidades vão da coleta anterior a ela."""
    return datetime.fromtimestamp(timestamp, regras_fuso.BRASILIA).date().isoformat()


# ---------------------------------------------------------------- nomes e links

class Contexto:
    """Nomes e páginas dos políticos, do que o gerar já montou em `site_dados` e dos dados da árvore `depois` (com alternativas quando falta)."""

    def __init__(self, depois: Arvore, site_dados: Path | None = None):
        site_dados = Path(site_dados) if site_dados else SITE_DADOS
        self.depois = depois
        self.codigos = {}    # código do "Fique informado" -> (nome, página)
        self.deputados = {}  # id da Câmara -> (nome, UF)
        self.capitais = {}
        self.cargos_ministros = {}   # pasta -> cargo do ministro atual ("Ministro(a) da Saúde")
        self.senadores = {}  # id do Senado -> nome
        self.lista_senadores = []   # dados/senado.json, para ligar o texto de autoria (identidades.ligar_autoria_senado)
        for arq in sorted((site_dados / "indice").glob("*.json")) if (site_dados / "indice").is_dir() else []:
            if not arq.stem.isalpha():
                continue
            for x in json.loads(arq.read_text(encoding="utf-8")):
                if x.get("codigoFeed"):
                    self.codigos.setdefault(x["codigoFeed"], (x["nome"], x.get("pagina")))
                    if x["codigoFeed"].startswith("min:"):
                        self.cargos_ministros[x["codigoFeed"][4:]] = x["cargo"]
        with contextlib.suppress(OSError, ValueError, KeyError):
            self.capitais = json.loads((site_dados / "cobertura.json").read_text(encoding="utf-8"))["capitais"]
        try:
            for d in json.loads((site_dados / "deputados.json").read_text(encoding="utf-8")):
                self.deputados[int(d["id"])] = (d["nome"], d["uf"])
        except (OSError, ValueError, KeyError):
            pass
        try:
            self.lista_senadores = depois.carregar("dados/senado.json") or []
            for s in self.lista_senadores:
                self.senadores[str(s["id"])] = s.get("nome")
        except (KeyError, TypeError):
            pass
        self._assembleias = {}

    def assembleia(self, uf: str) -> dict:
        """{host, nomes: {id SAPL: nome}} da Assembleia, na árvore `depois`."""
        if uf not in self._assembleias:
            d = self.depois.carregar(f"dados/estaduais/{uf}/deputados.json") or {}
            self._assembleias[uf] = {"host": d.get("host"), "nomes": {x["id"]: x.get("nome") for x in d.get("deputados", [])}}
        return self._assembleias[uf]

    def politico(self, codigo: str, padrao: str) -> dict:
        nome, pagina = self.codigos.get(codigo, (padrao, None))
        return {"codigo": codigo, "nome": nome, **({"pagina": pagina} if pagina else {})}

    def deputado(self, did: int) -> dict:
        nome, uf = self.deputados.get(did, (None, None))
        if not nome:
            f = self.depois.carregar(f"dados/deputados/{did}.json")
            if isinstance(f, dict) and f.get("nome"):
                nome, uf = f["nome"], f.get("uf")
        return {"codigo": f"dep:{did}", "nome": nome or f"Deputado(a) {did}", "pagina": f"deputado.html?id={did}", "uf": uf}

    def senadores_por_nome(self, autoria: str) -> list:
        """[(id, nome)] dos senadores citados no texto de autoria de um requerimento do Senado."""
        achados = identidades.ligar_autoria_senado([autoria], self.lista_senadores).get(autoria, [])
        return [(a[0], self.senadores.get(a[0])) for a in achados]

    def ministro(self, pasta: str) -> dict:
        """O ministro atual da pasta como "político" do evento (código min:<pasta>, o mesmo do feed); sem ele no índice, o nome da pasta."""
        nome, pagina = self.codigos.get(f"min:{pasta}", (None, None))
        return {"codigo": f"min:{pasta}", "nome": nome or regras_ministerios.PASTAS[pasta][0], "pagina": pagina, "cargo": self.cargos_ministros.get(pasta) or f"Ministério: {regras_ministerios.PASTAS[pasta][0]}"}

    def nome_local(self, codigo: str) -> str:
        if codigo == "BR":
            return "Federal: Câmara, Senado, Presidência e Ministérios"
        tipo, uf = codigo.split(":")
        if tipo == "UF":
            return f"Estado: {UFS.get(uf, uf)}"
        return f"Capital: {self.capitais.get(uf, uf)} ({uf})"


def cortar(texto, n: int = LIMITE_TEXTO) -> str:
    texto = " ".join(str(texto or "").split())
    return texto if len(texto) <= n else texto[: n - 1] + "…"


def evento(local: str, categoria: str, titulo: str, *, uf=None, politicos=None, texto=None, mudanca=None, resumo=None,
           data_do_ato=None, aproximada=False, fontes=None, relevancia=None, quantidade=None, titulos=None) -> dict:
    e = {"local": local, "categoria": categoria, "titulo": titulo, "uf": uf, "politicos": politicos or None, "texto": cortar(texto) or None,
         "mudanca": mudanca, "resumo": resumo, "dataDoAto": data_do_ato, "dataDoAtoAproximada": aproximada or None,
         "fontes": [list(a) for a in (fontes or []) if a and a[1]], "relevancia": relevancia, "quantidade": quantidade, "titulos": titulos}
    return {k: v for k, v in e.items() if v not in (None, [], "")}


def mudou(a, b) -> bool:
    return (a or "") != (b or "")


# ---------------------------------------------------------------- extratores, um por fonte

def fontes_camara(pid, teor=None) -> list:
    return [("Ficha de tramitação (Câmara)", f"https://www.camara.leg.br/proposicoesWeb/fichadetramitacao?idProposicao={pid}"),
            ("API da Câmara", f"{CAMARA_API}/proposicoes/{pid}"), ("Inteiro teor", teor)]


def camara(ctx: Contexto, antes: Arvore, depois: Arvore, **_) -> list:
    """Proposições novas por deputado e mudanças de situação dos projetos."""
    if not listar(antes, "dados/proposicoes"):
        return []   # primeira coleta: tudo seria "novo"
    arquivos_ = arquivos(antes, depois, "dados/proposicoes")
    arquivos_ = [f for f in arquivos_ if re.fullmatch(r"dados/proposicoes/[^/]+\.json", f)]
    a, b = ler_lote(antes, arquivos_), ler_lote(depois, arquivos_)
    novas = defaultdict(list)    # id -> deputados que passaram a constar como autores
    for f in arquivos_:
        ids_ = set(cadastro_proposicoes.ids_de(a.get(f)))
        for pid in cadastro_proposicoes.ids_de(b.get(f)):
            if pid not in ids_:
                novas[pid].append(int(Path(f).stem))
    det_a = antes.carregar("dados/proposicoes_detalhe.json") or {}
    det_b = depois.carregar("dados/proposicoes_detalhe.json") or {}
    saida = []

    def autores(deps):
        ps = [ctx.deputado(d) for d in sorted(deps)]
        return ps, next((p["uf"] for p in ps if p.get("uf")), None)

    meta_depois = objetos_em(depois, b) if novas else {}
    for pid, deps in novas.items():
        if pid not in meta_depois:
            continue
        i = {**meta_depois[pid], "idsDeputados": deps}
        ps, uf = autores(i["idsDeputados"])
        det = det_b.get(str(i["id"])) or {}
        saida.append(evento("BR", "nova", f"{i['siglaTipo']} {i['numero']}/{i['ano']}", uf=uf, politicos=ps, texto=i.get("ementa"),
                            data_do_ato=det.get("dataApresentacao"), fontes=fontes_camara(i["id"], det.get("inteiroTeor"))))
    mudancas = [pid for pid, y in det_b.items() if pid in det_a and (mudou(det_a[pid].get("situacao"), y.get("situacao")) or mudou(det_a[pid].get("tramitacao"), y.get("tramitacao")))]
    if mudancas:
        todos = ler_lote(depois, [f for f in listar(depois, "dados/proposicoes") if re.fullmatch(r"dados/proposicoes/[^/]+\.json", f)])
        meta = {str(pid): {**i, "idsDeputados": []} for pid, i in objetos_em(depois, todos).items()}
        for f, d in todos.items():
            for pid in cadastro_proposicoes.ids_de(d):
                if str(pid) in meta:
                    meta[str(pid)]["idsDeputados"].append(int(Path(f).stem))
        for pid in mudancas:
            i, y, x = meta.get(pid), det_b[pid], det_a[pid]
            if not i or i["siglaTipo"] not in PROJETOS:
                continue
            ps, uf = autores(i["idsDeputados"])
            sit = mudou(x.get("situacao"), y.get("situacao"))
            antes_, depois_ = (x.get("situacao"), y.get("situacao")) if sit else (x.get("tramitacao"), y.get("tramitacao"))
            saida.append(evento("BR", "situacao", f"{i['siglaTipo']} {i['numero']}/{i['ano']}", uf=uf, politicos=ps, texto=y.get("despacho") or i.get("ementa"),
                                mudanca=[antes_ or "—", depois_ or "—"], resumo=None if sit else "Nova tramitação", data_do_ato=y.get("dataSituacao"),
                                fontes=fontes_camara(pid, y.get("inteiroTeor"))))
    return saida


def _politico_senador(ctx: Contexto, sid: str, nome: str | None) -> dict:
    return {"codigo": None, "nome": nome or ctx.senadores.get(sid) or f"Senador(a) {sid}", "pagina": f"politico.html?f=senado&i={sid}"}


def ministros_planalto(ctx: Contexto, antes: Arvore, depois: Arvore) -> list:
    """Troca de ministro (historico_ministros.trocas): o ministro do cargo aparece como político do evento."""
    a = antes.carregar("dados/ministros/planalto.json")
    b = depois.carregar("dados/ministros/planalto.json")
    fontes_ = [("Ministros e Ministras (Planalto)", PLANALTO_MINISTROS)]
    return [evento("BR", "ministro", m["titulo"], politicos=[ctx.ministro(m["pasta"])] if m["pasta"] else None, mudanca=m["mudanca"], resumo=m["resumo"],
                   fontes=fontes_, relevancia=m["relevancia"]) for m in historico_ministros.trocas(a, b)]


def _evento_pedido(m: dict, ctx: Contexto, autores: list, fontes: list, uf=None) -> dict:
    politicos = autores + ([ctx.ministro(m["pasta"])] if m["pasta"] else [])
    return evento("BR", "ministro", m["titulo"], uf=uf, politicos=politicos, texto=m["ementa"], fontes=fontes, mudanca=m["mudanca"], resumo=m["resumo"],
                  data_do_ato=m["dataDoAto"], relevancia=m["relevancia"])


def ministros_camara(ctx: Contexto, antes: Arvore, depois: Arvore, hoje: str, ontem: str) -> list:
    """Requerimentos a ministros na Câmara (historico_ministros.pedidos_camara): autores e ministro da pasta aparecem como políticos."""
    arquivos_ = [f for f in arquivos(antes, depois, "dados/ministros") if re.fullmatch(r"dados/ministros/camara_\d{4}\.json", f)]
    a, b = ler_lote(antes, arquivos_), ler_lote(depois, arquivos_)
    saida = []
    for f in arquivos_:
        for m in historico_ministros.pedidos_camara((a.get(f) or {}).get("itens", {}), (b.get(f) or {}).get("itens", {}), hoje, ontem):
            y = m["item"]
            autores = [ctx.deputado(int(i)) for i, _ in y.get("autores", []) if i is not None]
            saida.append(_evento_pedido(m, ctx, autores, fontes_camara(m["id"], y.get("inteiroTeor")), next((p["uf"] for p in autores if p.get("uf")), None)))
    return saida


def ministros_senado(ctx: Contexto, antes: Arvore, depois: Arvore) -> list:
    """Requerimentos do Senado a ministros (historico_ministros.pedidos_senado)."""
    arquivos_ = [f for f in arquivos(antes, depois, "dados/ministros") if re.fullmatch(r"dados/ministros/senado_\d{4}\.json", f)]
    a, b = ler_lote(antes, arquivos_), ler_lote(depois, arquivos_)
    saida = []
    for f in arquivos_:
        for m in historico_ministros.pedidos_senado((a.get(f) or {}).get("itens", {}), (b.get(f) or {}).get("itens", {})):
            y = m["item"]
            autores = [_politico_senador(ctx, sid, nome) for sid, nome in ctx.senadores_por_nome(y.get("autoria") or "")]
            saida.append(_evento_pedido(m, ctx, autores, [("Documento (Senado)", y.get("documento"))]))
    return saida


def ministros_licencas(ctx: Contexto, antes: Arvore, depois: Arvore) -> list:
    """Parlamentar que se licenciou para ser ministro ou voltou ao mandato (novos registros no histórico da Câmara ou afastamentos do Senado)."""
    a = antes.carregar("dados/ministros/licencas.json")
    b = depois.carregar("dados/ministros/licencas.json")
    if not a or not b:
        return []
    saida = []
    for did, y in b.get("camara", {}).items():
        antigos = {(h["data"], h.get("descricao")) for h in a.get("camara", {}).get(did, {}).get("historico", [])}
        for h in y["historico"]:
            if (h["data"], h.get("descricao")) in antigos or h.get("situacao") not in ("Licença", "Exercício") or h["data"] < "2023-02-02":
                continue
            licenca = h["situacao"] == "Licença"
            saida.append(evento("BR", "ministro", y["nome"], politicos=[ctx.deputado(int(did))], resumo="Licenciou-se para ser ministro" if licenca else "Voltou ao mandato",
                                texto=h.get("descricao"), data_do_ato=h["data"], relevancia=3,
                                fontes=[("Histórico do deputado (API da Câmara)", f"{CAMARA_API}/deputados/{did}/historico")]))
    for sid, y in b.get("senado", {}).items():
        antigos = {(x.get("inicio"), x.get("cargo")) for x in a.get("senado", {}).get(sid, {}).get("afastamentos", [])}
        for x in y["afastamentos"]:
            if (x.get("inicio"), x.get("cargo")) in antigos or "inistro" not in (x.get("cargo") or ""):
                continue
            saida.append(evento("BR", "ministro", y["nome"], politicos=[_politico_senador(ctx, sid, y["nome"])], resumo="Afastou-se do mandato para ser ministro",
                                texto=x.get("cargo"), data_do_ato=x.get("inicio"), relevancia=3,
                                fontes=[("Senadores afastados (Dados Abertos do Senado)", f"{SENADO_DADOS}/senador/lista/afastados.json")]))
    return saida


def ministros(ctx: Contexto, antes: Arvore, depois: Arvore, hoje: str = "", ontem: str = "", **_) -> list:
    """Ministros de Estado (dados/ministros/): troca na lista do Planalto, requerimentos e seu andamento, licenças."""
    if not listar(antes, "dados/ministros"):
        return []   # primeira coleta: tudo seria "novo"
    return (ministros_planalto(ctx, antes, depois) + ministros_camara(ctx, antes, depois, hoje, ontem) + ministros_senado(ctx, antes, depois)
            + ministros_licencas(ctx, antes, depois))


def votos_camara(votos: list) -> str:
    c = Counter(v[1] for v in votos)
    return ", ".join(f"{c[k]} {k.lower()}" for k in ("Sim", "Não", "Abstenção") if c[k])


def votacoes_camara(ctx: Contexto, antes: Arvore, depois: Arvore, **_) -> list:
    if not listar(antes, "dados/votacoes"):
        return []
    arquivos_ = arquivos(antes, depois, "dados/votacoes")
    a, b = ler_lote(antes, arquivos_), ler_lote(depois, arquivos_)
    saida = []
    for f in arquivos_:
        for vid, v in (b.get(f) or {}).items():
            if vid in (a.get(f) or {}):
                continue
            res = {1: "Aprovada", 0: "Rejeitada"}.get(v.get("aprovada"), "Sem resultado informado")
            placar = votos_camara(v.get("votos") or [])
            saida.append(evento("BR", "votacao", v.get("proposicao") or "Votação no Plenário da Câmara", texto=v.get("ementa") or v.get("descricao"),
                                resumo=f"{res}{', ' + placar if placar else ''}", data_do_ato=v.get("data"),
                                fontes=[("Votação no site", f"votacao.html?id={vid}"), ("API da Câmara", f"{CAMARA_API}/votacoes/{vid}"),
                                        ("Ficha de tramitação (Câmara)", f"https://www.camara.leg.br/proposicoesWeb/fichadetramitacao?idProposicao={v['propId']}") if v.get("propId") else None]))
    return saida


def senado(ctx: Contexto, antes: Arvore, depois: Arvore, **_) -> list:
    """Matérias novas e mudanças de situação (o título e o autor vêm de dados/senado_autorias.json, quando o arquivo existe)."""
    a = antes.carregar("dados/senado_materias.json")
    b = depois.carregar("dados/senado_materias.json") or {}
    if not a:
        return []
    autoria = {}
    for sid, itens in (depois.carregar("dados/senado_autorias.json") or {}).items():
        for i in itens:
            autoria.setdefault(i["id"], (sid, i))
    saida = []
    for mid, m in b.items():
        if mid in a and (not a[mid].get("situacao") or not mudou(a[mid].get("situacao"), m.get("situacao"))):
            continue   # sem situação anterior é a coleta preenchendo o campo, não uma mudança
        sid, i = autoria.get(mid, (None, None))
        nome = ctx.senadores.get(sid)
        ps = [{"codigo": None, "nome": nome, "pagina": f"politico.html?f=senado&i={sid}"}] if nome else None
        titulo = f"{i['tipo']} {i['numero']}/{i['ano']}" if i else f"Matéria {mid} do Senado"
        fontes_ = [("Matéria no Senado", SENADO_MATERIA + mid), ("Dados abertos do Senado", "https://legis.senado.leg.br/dadosabertos/processo/" + str(m["processo"]) if m.get("processo") else None)]
        if mid in a:
            saida.append(evento("BR", "situacao", titulo, politicos=ps, texto=i and i["ementa"], mudanca=[a[mid].get("situacao") or "—", m.get("situacao") or "—"], data_do_ato=m.get("dataSituacao"), fontes=fontes_))
        else:
            saida.append(evento("BR", "nova", titulo, politicos=ps, texto=i and i["ementa"], resumo=m.get("situacao"), data_do_ato=m.get("dataApresentacao") or m.get("dataSituacao"), fontes=fontes_))
    return saida


def votacoes_senado(ctx: Contexto, antes: Arvore, depois: Arvore, **_) -> list:
    if not listar(antes, "dados/senado_votacoes"):
        return []
    arquivos_ = arquivos(antes, depois, "dados/senado_votacoes")
    a, b = ler_lote(antes, arquivos_), ler_lote(depois, arquivos_)
    saida = []
    for f in arquivos_:
        for vid, v in (b.get(f) or {}).items():
            if vid in (a.get(f) or {}):
                continue
            tot = v.get("totais") or {}
            placar = ", ".join(f"{tot[k]} {n}" for k, n in (("totalVotosSim", "sim"), ("totalVotosNao", "não"), ("totalVotosAbstencao", "abstenções")) if tot.get(k) is not None)
            res = "Votação secreta" if v.get("secreta") else {1: "Aprovada", 0: "Rejeitada"}.get(v.get("aprovada"), v.get("resultadoTexto") or "Sem resultado informado")
            saida.append(evento("BR", "votacao", f"{v['proposicao']} (Senado)" if v.get("proposicao") else "Votação no Plenário do Senado", texto=v.get("ementa") or v.get("descricao"),
                                resumo=f"{res}{', ' + placar if placar else ''}", data_do_ato=v.get("data"),
                                fontes=[("Votação no site", f"votacao.html?casa=senado&id={vid}"),
                                        ("Matéria no Senado", SENADO_MATERIA + str(v["propId"])) if v.get("propId") else None,
                                        ("Dados abertos do Senado", "https://legis.senado.leg.br/dadosabertos/votacao")]))
    return saida


def executivo(ctx: Contexto, antes: Arvore, depois: Arvore, **_) -> list:
    a = antes.carregar("dados/executivo.json")
    b = depois.carregar("dados/executivo.json") or []
    if a is None:
        return []
    ant = {i["id"]: i for i in a}
    pres = [ctx.politico("pres", "Presidência da República")]
    saida = []
    for i in b:
        x = ant.get(i["id"])
        if x and not mudou(x.get("situacao"), i.get("situacao")):
            continue
        saida.append(evento("BR", "situacao" if x else "nova", f"{i['tipo']} {i['numero']}/{i['ano']}", politicos=pres, texto=i.get("ementa"),
                            mudanca=[x.get("situacao") or "—", i.get("situacao") or "—"] if x else None, resumo=None if x else i.get("situacao"), data_do_ato=i.get("dataSituacao") or i.get("dataApresentacao"),
                            fontes=fontes_camara(i["id"], i.get("inteiroTeor"))))
    return saida


def sapl(ctx: Contexto, antes: Arvore, depois: Arvore, uf: str, arquivo: str, local: str, politicos, host_de, sufixo=r"materias_\d{4}") -> list:
    """Matérias novas e com nova situação num arquivo materias_/governo_/prefeitura_<ano>.json de um estado ou capital."""
    todos = [f for f in arquivos(antes, depois, f"dados/{arquivo}/{uf}") if re.search(sufixo + r"\.json$", f)]
    a, b = ler_lote(antes, todos), ler_lote(depois, todos)
    saida = []
    for f in todos:
        if f not in a and not listar(antes, f"dados/{arquivo}/{uf}"):
            continue   # primeira coleta do estado ou da capital
        ant = (a.get(f) or {}).get("materias", {})
        for mid, m in ((b.get(f) or {}).get("materias") or {}).items():
            novo = mid not in ant
            if not novo and not mudou(ant[mid].get("situacao"), m.get("situacao")):
                continue
            host = host_de(b.get(f))
            titulo = f"{m.get('tipoDescricao') or m.get('tipo', '')} {m.get('numero', '')}/{m.get('ano', '')}".strip()
            saida.append(evento(local, "nova" if novo else "situacao", titulo, uf=uf, politicos=politicos(m), texto=m.get("ementa"),
                                mudanca=None if novo else [ant[mid].get("situacao") or "—", m.get("situacao") or "—"], resumo=m.get("situacao") if novo else None, data_do_ato=m.get("dataApresentacao"), aproximada=not novo,
                                fontes=[("Matéria no sistema legislativo", f"https://{host}/materia/{mid}" if host and str(mid).isdigit() else None), ("Texto", m.get("linkTexto"))]))
    return saida


def estados(ctx: Contexto, antes: Arvore, depois: Arvore, **_) -> list:
    saida = []
    ufs = sorted({f.split("/")[2] for f in arquivos(antes, depois, "dados/estaduais")})
    for uf in ufs:
        if not listar(antes, f"dados/estaduais/{uf}/deputados.json"):
            continue
        ass = ctx.assembleia(uf)
        saida += sapl(ctx, antes, depois, uf, "estaduais", f"UF:{uf}",
                      lambda m, uf=uf, ass=ass: [ctx.politico(f"est:{uf}:{d}", ass["nomes"].get(d) or f"Deputado(a) estadual {d}") for d in m.get("idsDeputados", [])] or None,
                      lambda _, ass=ass: ass["host"])
        gov = [ctx.politico(f"gov:{uf}", f"Governo estadual ({uf})")]
        saida += sapl(ctx, antes, depois, uf, "estaduais", f"UF:{uf}", lambda m, gov=gov: gov, lambda _, ass=ass: ass["host"], r"governo_\d{4}")
        saida += votacoes_estaduais(ctx, antes, depois, uf, ass)
    return saida


def votacoes_estaduais(ctx: Contexto, antes: Arvore, depois: Arvore, uf: str, ass: dict) -> list:
    caminho = f"dados/estaduais/{uf}/votacoes.json"
    a = antes.carregar(caminho)
    if a is None:
        return []
    b = depois.carregar(caminho) or {}
    novas = {k: v for k, v in b.get("votacoes", {}).items() if k not in a.get("votacoes", {})}
    if not novas:
        return []
    arqs = listar(depois, f"dados/estaduais/{uf}/materias_")
    lotes = ler_lote(depois, [f"dados/estaduais/{uf}/materias_votadas.json"] + [x for x in arqs if re.search(r"materias_\d{4}\.json$", x)])
    materias = {}
    for d in lotes.values():
        materias.update(d.get("materias", d) if isinstance(d, dict) else {})
    saida = []
    for v in novas.values():
        m = materias.get(str(v.get("idMateria"))) or {}
        titulo = f"{m.get('tipo', '')} {m.get('numero', '')}/{m.get('ano', '')}".strip() if m else f"Matéria {v.get('idMateria')}"
        placar = f"{v.get('sim', 0)} sim, {v.get('nao', 0)} não, {v.get('abstencoes', 0)} abstenções"
        saida.append(evento(f"UF:{uf}", "votacao", f"{titulo} (votação nominal)", uf=uf, texto=m.get("ementa"), resumo=f"{v.get('resultado') or 'Sem resultado informado'}, {placar}", data_do_ato=v.get("data"),
                            fontes=[("Matéria no sistema legislativo", f"https://{ass['host']}/materia/{v['idMateria']}" if ass.get("host") and v.get("idMateria") else None)]))
    return saida


def capitais(ctx: Contexto, antes: Arvore, depois: Arvore, **_) -> list:
    saida = []
    for uf in sorted({f.split("/")[2] for f in arquivos(antes, depois, "dados/municipais")}):
        if not listar(antes, f"dados/municipais/{uf}"):
            continue
        pref = [ctx.politico(f"pref:{uf}", f"Prefeitura de {ctx.capitais[uf]}" if uf in ctx.capitais else f"Prefeitura da capital ({uf})")]
        saida += sapl(ctx, antes, depois, uf, "municipais", f"MUN:{uf}", lambda m, pref=pref: pref, lambda arq: (arq or {}).get("host"), r"prefeitura_\d{4}")
    return saida


def eleitos(ctx: Contexto, antes: Arvore, depois: Arvore, **_) -> list:
    """Eleitos que entraram, saíram ou mudaram de situação ou partido nos arquivos do TSE (votos e redes sociais ficam de fora: mudam sem novidade)."""
    arquivos_ = [f for f in arquivos(antes, depois, "dados/tse") if re.fullmatch(r"dados/tse/\d{4}/[A-Z]{2}\.json", f)]
    a, b = ler_lote(antes, arquivos_), ler_lote(depois, arquivos_)
    saida = []
    for f in arquivos_:
        if f not in a:
            continue
        ano, uf = f.split("/")[2], f.split("/")[3][:2]
        ant = {c["sequencial"]: c for c in a[f]}
        atual = {c["sequencial"]: c for c in b.get(f, [])}
        fontes_ = [("Candidatos e eleitos (TSE, dados abertos)", TSE_DADOS), ("Arquivo usado", TSE_CDN.format(ano=ano))]
        antes_n = len(saida)
        for sq in sorted(set(ant) | set(atual)):
            x, y = ant.get(sq), atual.get(sq)
            c = y or x
            titulo = f"{c.get('urna') or c['nome']}, {c['cargo'].title()} ({c['partido']}), eleição de {ano}"
            local = "BR" if uf == "BR" else f"UF:{c['uf']}"
            if not x:
                saida.append(evento(local, "eleicao", titulo, uf=None if uf == "BR" else c["uf"], resumo=f"Passou a constar como {c.get('situacao')}", fontes=fontes_))
            elif not y:
                saida.append(evento(local, "eleicao", titulo, uf=None if uf == "BR" else c["uf"], resumo="Deixou de constar entre os eleitos", fontes=fontes_))
            else:
                for campo, rotulo in (("situacao", "Situação"), ("resultado", "Resultado"), ("partido", "Partido")):
                    if mudou(x.get(campo), y.get(campo)):
                        saida.append(evento(local, "eleicao", titulo, uf=None if uf == "BR" else c["uf"], mudanca=[x.get(campo) or "—", y.get(campo) or "—"], resumo=rotulo, fontes=fontes_))
        if len(saida) - antes_n > LIMITE_ELEICAO:
            n = len(saida) - antes_n
            del saida[antes_n:]
            saida.append(evento("BR" if uf == "BR" else f"UF:{uf}", "eleicao", f"Eleitos de {ano}: {n} registros novos ou alterados", uf=None if uf == "BR" else uf,
                                resumo="Carga em lote; a lista completa está nos dados abertos do TSE", fontes=fontes_, relevancia=2))
    return saida


# ---------------------------------------------------------------- relevância, lotes e cobertura

def projeto_de_verdade(titulo: str) -> bool:
    sigla = titulo.split(" ", 1)[0]
    return sigla in PROJETOS or titulo.lower().startswith(DESCRICAO_PROJETO)


def relevancia(e: dict, data: str) -> int:
    """3 marco, 2 projeto de verdade, 1 o resto. Só ordena e filtra na página: nada deixa de ser registrado (exceto o excesso de lote)."""
    if e.get("relevancia"):
        return e["relevancia"]
    if e["categoria"] in ("votacao", "eleicao"):
        return 3
    desconhecido = e["titulo"].startswith("Matéria ")   # matéria do Senado sem o tipo: na dúvida, não esconde
    if not (projeto_de_verdade(e["titulo"]) or desconhecido):
        return 1
    if e["categoria"] == "situacao":
        if e.get("resumo") == "Nova tramitação":   # só andou de lugar; a situação é a mesma
            return 1
        return 3 if MARCO_SITUACAO.search((e.get("mudanca") or ["", ""])[1]) else 2
    return 2


def tipo_do_titulo(titulo: str) -> str:
    m = re.match(r"(.+?)\s+\d+(?:/\d+)?\b", titulo)
    return m.group(1) if m else titulo


def agrupar_lotes(eventos: list) -> list:
    """Por local, o que passa de LIMITE_LOTE entre novidades de baixa relevância (requerimentos, pareceres e afins) vira um evento só,
    com a conta por tipo; o mesmo vale para as mudanças de situação sem data do ato (data aproximada) que não são marco, caso a fonte
    reescreva situações antigas de uma vez. Projetos de verdade novos e marcos nunca entram no lote."""
    saida = eventos
    for chave, titulo, resumo in (
            (lambda e: e["relevancia"] == 1 and e["categoria"] in ("nova", "situacao"), "{n} registros de baixa relevância (requerimentos, pareceres e afins)",
             "Novos ou com nova situação: {conta}. Títulos na lista abaixo."),
            (lambda e: e["relevancia"] == 2 and e.get("dataDoAtoAproximada"), "{n} mudanças de situação sem data do ato conhecida",
             "Com nova situação, de uma vez: {conta}. Títulos na lista abaixo.")):
        grupos = defaultdict(list)
        for e in saida:
            if chave(e):
                grupos[e["local"]].append(e)
        for local, lista in grupos.items():
            if len(lista) <= LIMITE_LOTE:
                continue
            ids_ = {id(e) for e in lista}
            saida = [e for e in saida if id(e) not in ids_]
            tipos = Counter(tipo_do_titulo(e["titulo"]) for e in lista).most_common(8)
            resto = len(lista) - sum(n for _, n in tipos)
            conta = ", ".join(f"{n} {t}" for t, n in tipos) + (f" e mais {resto} de outros tipos" if resto else "")
            ufs = {e.get("uf") for e in lista if e.get("uf")}
            saida.append(evento(local, "lote", titulo.format(n=len(lista)), uf=ufs.pop() if len(ufs) == 1 else None,
                                resumo=resumo.format(conta=conta), relevancia=1, quantidade=len(lista), titulos=sorted(e["titulo"] for e in lista)))
    return saida


ADMINISTRATIVOS = ("coletadoEm", "vistas", "completaEm")   # campos de controle da coleta: mudam todo dia sem trazer dado
ROTULOS_ARQUIVO = {"materias": "matérias", "materias_votadas": "matérias votadas", "governo": "projetos do governo", "votacoes": "votações",
                   "deputados": "deputados", "verbas": "verbas", "remuneracao": "remuneração", "presenca": "presença", "diarias": "diárias",
                   "emendas": "emendas", "proposicoes": "proposições", "ligacoes": "ligação de nomes a deputados",
                   "parcial": "leitura em andamento (parcial)", "presenca_sessoes": "presença em sessões",
                   "planalto": "lista de ministros", "licencas": "licenças de ministros"}


def rotulo_arquivo(caminho: str) -> str:
    nome = re.sub(r"(_\d{4})?\.json$", "", caminho.rsplit("/", 1)[-1])
    if nome.isdigit():
        nome = caminho.split("/")[-2]
    return ROTULOS_ARQUIVO.get(nome, nome.replace("_", " "))


def sem_controle(obj):
    return {k: v for k, v in obj.items() if k not in ADMINISTRATIVOS} if isinstance(obj, dict) else obj


def mudancas_reais(antes: Arvore, depois: Arvore, arquivos_: list[str]) -> list[str]:
    """Rótulos dos arquivos cujo conteúdo mudou de verdade (ignora coletadoEm e afins), sem repetição, em ordem."""
    a, b = ler_lote(antes, arquivos_), ler_lote(depois, arquivos_)
    return sorted({rotulo_arquivo(f) for f in arquivos_ if sem_controle(a.get(f)) != sem_controle(b.get(f))})


def ultima_coleta(depois: Arvore, prefixo: str) -> str | None:
    """Data (AAAA-MM-DD) mais recente de coletadoEm entre os arquivos sem ano e os do último ano do local."""
    arqs = [f for f in listar(depois, prefixo) if f.endswith(".json")]
    anos = {m.group(1) for f in arqs if (m := re.search(r"_(\d{4})\.json$", f))}
    recentes = [f for f in arqs if not re.search(r"_\d{4}\.json$", f) or f.endswith(f"_{max(anos)}.json")]
    datas = [regras_fuso.dia(x["coletadoEm"]) or str(x["coletadoEm"])[:10] for x in ler_lote(depois, recentes).values() if isinstance(x, dict) and x.get("coletadoEm")]
    return max(datas) if datas else None


def ultima_mudanca_registrada(data: str, local: str, dias: Iterable[dict]) -> str | None:
    """Último dia anterior a `data` em que o registro já marcou mudança real (novidade ou mudança sem relevância) no local.
    `dias`: [{data, cobertura}] dos dias já gravados."""
    for d in sorted(dias, key=lambda x: x["data"], reverse=True):
        if d["data"] >= data:
            continue
        item = (d.get("cobertura") or {}).get(local)
        if not item or "status" not in item:
            return None   # dia gravado antes dos status: a data de mudança não é confiável
        if item["status"] in ("novidade", "irrelevante"):
            return d["data"]
    return None


def ordem_local(c):
    return (c != "BR", c.startswith("MUN"), c)


def cobertura(ctx: Contexto, antes: Arvore, depois: Arvore, contagem: dict, data: str, fora: dict | None = None, dias: Iterable[dict] = ()) -> dict:
    """Todo local monitorado no dia, com ou sem novidade: {código: {nome, mudou, itens, status, mudancas, foraDaJanela, ultimaMudanca, ultimaColeta}}.
    foraDaJanela: quantos itens do local ficaram fora do registro por terem data do ato anterior à janela (só no site).
    status: "novidade" (saiu item), "irrelevante" (os dados mudaram mas nada vira item; `mudancas` diz o que), "parado" (nenhum dado novo),
    "falha" (a coleta não gravou nada nesse dia; `ultimaColeta`) e "sem_cobertura" (estado ainda sem fonte coletada).
    Assim "nada aconteceu" se distingue de "o local não foi acompanhado" e uma coleta parada há dias aparece."""
    dias = list(dias)
    prefixos = {"BR": list(PREFIXOS_BR)}
    for tipo, pasta in (("UF", "estaduais"), ("MUN", "municipais")):
        for uf in sorted({f.split("/")[2] for f in listar(depois, f"dados/{pasta}")}):
            if re.fullmatch(r"[A-Z]{2}", uf):
                prefixos[f"{tipo}:{uf}"] = [f"dados/{pasta}/{uf}"]
    saida = {}
    for local in sorted(prefixos, key=ordem_local):
        itens = sum(contagem.get(local, {}).values())
        alterados = [f for p in prefixos[local] for f in arquivos(antes, depois, p)]   # o TSE tem arquivos próprios, fora dos prefixos
        item = {"nome": ctx.nome_local(local), "itens": itens}
        if itens:
            item.update(mudou=True, status="novidade")
        else:
            mudancas = mudancas_reais(antes, depois, alterados)
            item["mudou"] = bool(mudancas)
            if mudancas:
                item.update(status="irrelevante", mudancas=mudancas)
            else:
                coleta = ultima_coleta(depois, prefixos[local][0]) if local != "BR" else None
                if coleta and coleta < data:   # `data` é o dia da coleta: uma última coleta anterior a ele é coleta que não rodou
                    item.update(status="falha", ultimaColeta=coleta)
                else:
                    item["status"] = "parado"
                item["ultimaMudanca"] = ultima_mudanca_registrada(data, local, dias)
        if fora and fora.get(local):
            item["foraDaJanela"] = fora[local]
        saida[local] = {k: v for k, v in item.items() if v is not None}
    for uf in sorted(UFS):
        if f"UF:{uf}" not in saida:
            saida[f"UF:{uf}"] = {"nome": ctx.nome_local(f"UF:{uf}"), "mudou": False, "itens": 0, "status": "sem_cobertura"}
    return dict(sorted(saida.items(), key=lambda kv: ordem_local(kv[0])))


EXTRATORES = (camara, votacoes_camara, senado, votacoes_senado, executivo, ministros, estados, capitais, eleitos)


# ---------------------------------------------------------------- montagem do dia

def na_janela(e: dict, data: str) -> bool:
    """Novidade, mudança ou votação cuja data do ato é antiga (carga de backlog, publicação atrasada) fica só no site, fora do registro.
    Data aproximada (mudança de situação de Assembleia ou capital, que mostra só a data de apresentação) não conta: entra no dia da descoberta."""
    return e.get("dataDoAtoAproximada") or na_janela_do_ato(e.get("dataDoAto"), data)


def dia(data: str, antes: Arvore, depois: Arvore, coleta_em: str | None = None, coleta_ant: str | None = None, *,
        site_dados: Path | None = None, dias: Iterable[dict] = (), ontem: str | None = None) -> dict:
    """O dia no formato da página Histórico (`eventos`, `locais`, `contagem`, `cobertura`...), de duas árvores de `dados/`."""
    ctx = Contexto(depois, site_dados)
    ontem = ontem or (date.fromisoformat(data) - timedelta(days=1)).isoformat()
    eventos = []
    for extrator in EXTRATORES:
        eventos += extrator(ctx, antes, depois, hoje=data, ontem=ontem)
    fora = Counter()
    for e in eventos:
        if not na_janela(e, data):
            fora[e["local"]] += e.get("quantidade", 1)
    eventos = [e for e in eventos if na_janela(e, data)]
    for e in eventos:
        e["relevancia"] = relevancia(e, data)
    eventos = agrupar_lotes(eventos)
    eventos.sort(key=lambda e: (ordem_local(e["local"]), -e["relevancia"]))   # a ordem do arquivo já põe o que importa primeiro
    locais = sorted({e["local"] for e in eventos}, key=ordem_local)
    contagem = {c: {} for c in locais}
    for e in eventos:
        contagem[e["local"]][e["categoria"]] = contagem[e["local"]].get(e["categoria"], 0) + e.get("quantidade", 1)
    quando = {"coletaAnterior": coleta_ant, "coletaEm": coleta_em}
    return {"data": data, **{k: v for k, v in quando.items() if v},
            "locais": {c: ctx.nome_local(c) for c in locais}, "contagem": contagem, "cobertura": cobertura(ctx, antes, depois, contagem, data, fora, dias),
            "eventos": eventos}


def resumo_indice(d: dict) -> dict:
    r_ = Counter()
    for e in d["eventos"]:
        r_[str(e.get("relevancia", 1))] += e.get("quantidade", 1)
    return {"data": d["data"], "total": sum(sum(v.values()) for v in d["contagem"].values()),
            "locais": {c: sum(v.values()) for c, v in d["contagem"].items()}, "relevancias": dict(r_)}


# ---------------------------------------------------------------- do dia aos registros e de volta

CAMPOS_EVENTO = {"local", "categoria", "titulo", "uf", "politicos", "texto", "mudanca", "resumo", "dataDoAto", "dataDoAtoAproximada", "fontes",
                 "relevancia", "quantidade", "titulos"}
CAMPOS_DIA = {"data", "locais", "contagem", "cobertura", "eventos", "coletaEm", "coletaAnterior", "antes", "depois"}


def fonte_do_evento(e: dict) -> str:
    """De onde vêm os dados que mudaram, a partir do próprio evento (serve ao extrator e à conversão do histórico antigo)."""
    local, categoria = e.get("local", "BR"), e.get("categoria")
    if categoria == "eleicao":
        return "tse"
    if local.startswith("UF:"):
        return f"estaduais-{local[3:]}"
    if local.startswith("MUN:"):
        return f"municipais-{local[4:]}"
    if categoria == "ministro":
        return "ministros"
    urls = " ".join(f[1] for f in e.get("fontes", []) if len(f) > 1 and f[1])
    if categoria == "votacao":
        return "senado-votacoes" if "casa=senado" in urls or "senado" in urls.lower() else "camara-votacoes"
    if any(p.get("codigo") == "pres" for p in e.get("politicos") or []):
        return "executivo"
    if e.get("titulo", "").startswith("Matéria ") or "senado.leg.br" in urls:
        return "senado-materias"
    return "camara-proposicoes"


def _id_do_evento(e: dict, data: str, repetida: int) -> str:
    chave = "|".join([data, e["local"], e["categoria"], e["titulo"], json.dumps(e.get("mudanca"), ensure_ascii=False), e.get("resumo") or "",
                      e.get("dataDoAto") or "", (e.get("texto") or "")[:80]] + ([str(repetida)] if repetida else []))
    return ids.gerar_id("evt", fonte_do_evento(e), chave)


def para_evento(e: dict, data: str, ordem: int = 0, repetida: int = 0) -> Evento:
    """Evento do dia (formato do extrator) -> `Evento`; o que o formato não conhece vai para `detalhes`."""
    fontes = [list(f) for f in e.get("fontes", [])]
    politicos = e.get("politicos") or []
    return Evento(fonte_id=fonte_do_evento(e), id_fonte=_id_do_evento(e, data, repetida), url=next((f[1] for f in fontes if len(f) > 1 and f[1]), None),
                  data=data, tipo=e["categoria"], local=e["local"], titulo=e["titulo"], uf=e.get("uf"), pessoa=next((p.get("codigo") for p in politicos if p.get("codigo")), None),
                  politicos=politicos, texto=e.get("texto"), mudanca=e.get("mudanca"), resumo=e.get("resumo"), data_do_ato=e.get("dataDoAto"),
                  aproximada=bool(e.get("dataDoAtoAproximada")), fontes=fontes, relevancia=e.get("relevancia"), quantidade=e.get("quantidade"),
                  titulos=e.get("titulos"), ordem=ordem, detalhes={k: v for k, v in e.items() if k not in CAMPOS_EVENTO})


def do_evento(ev: Evento) -> dict:
    """`Evento` -> evento do dia no formato da página Histórico (só as chaves com valor)."""
    d = {"local": ev.local, "categoria": ev.tipo, "titulo": ev.titulo, "uf": ev.uf, "politicos": ev.politicos or None, "texto": ev.texto,
         "mudanca": ev.mudanca, "resumo": ev.resumo, "dataDoAto": ev.data_do_ato, "dataDoAtoAproximada": True if ev.aproximada else None,
         "fontes": ev.fontes or None, "relevancia": ev.relevancia, "quantidade": ev.quantidade, "titulos": ev.titulos}
    return {**{k: v for k, v in d.items() if v is not None}, **ev.detalhes}


def registros_do_dia(d: dict) -> tuple[list[Evento], DiaEventos]:
    """O dia (formato da página) -> os `Evento` e o `DiaEventos` que o registro guarda."""
    vistos: Counter = Counter()
    eventos = []
    for ordem, e in enumerate(d.get("eventos", [])):
        chave = _id_do_evento(e, d["data"], 0)
        eventos.append(para_evento(e, d["data"], ordem, vistos[chave]))
        vistos[chave] += 1
    dia_ = DiaEventos(fonte_id="acompanhar", id_fonte=d["data"], data=d["data"], coleta_em=d.get("coletaEm"), coleta_anterior=d.get("coletaAnterior"),
                      antes=d.get("antes"), depois=d.get("depois"), locais=d.get("locais", {}), cobertura=d.get("cobertura", {}),
                      detalhes={k: v for k, v in d.items() if k not in CAMPOS_DIA})
    return eventos, dia_


def dia_dos_registros(eventos: Iterable[Evento], dia_: DiaEventos | None, data: str) -> dict:
    """Os registros de um dia -> o dia no formato da página (`contagem` sai dos eventos)."""
    lista = [do_evento(e) for e in sorted(eventos, key=lambda x: x.ordem)]
    contagem: dict = {}
    for e in lista:
        contagem.setdefault(e["local"], {})
        contagem[e["local"]][e["categoria"]] = contagem[e["local"]].get(e["categoria"], 0) + e.get("quantidade", 1)
    saida: dict = {"data": data}
    if dia_:
        saida.update(antes=dia_.antes, depois=dia_.depois, coletaEm=dia_.coleta_em, coletaAnterior=dia_.coleta_anterior)
        saida = {k: v for k, v in saida.items() if v is not None}
        saida.update(dia_.detalhes)
    saida.update(locais=dia_.locais if dia_ else {c: c for c in contagem}, contagem=contagem, cobertura=dia_.cobertura if dia_ else {}, eventos=lista)
    return saida


# ---------------------------------------------------------------- o registro em base/eventos/

def pasta_eventos(base) -> Path:
    return Path(base) / PASTA_EVENTOS


def _ler_linhas(arq: Path) -> list[dict]:
    if not arq.exists():
        return []
    return [json.loads(linha) for linha in arq.read_text(encoding="utf-8").splitlines() if linha.strip()]


def _gravar_linhas(arq: Path, linhas: list[dict]) -> None:
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_name(arq.name + ".tmp")
    tmp.write_text("".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) + "\n" for x in linhas), encoding="utf-8")
    os.replace(tmp, arq)


def gravar_eventos(base, eventos: Iterable[Evento]) -> int:
    """Acrescenta os eventos novos a `base/eventos/AAAA-MM.jsonl`: um id que já consta fica como está (só acréscimo). Devolve quantos entraram."""
    novos: dict[str, list[Evento]] = defaultdict(list)
    for e in eventos:
        novos[(e.data or "")[:7]].append(e)
    total = 0
    for mes, lista in novos.items():
        arq = pasta_eventos(base) / f"{mes}.jsonl"
        linhas = {x["id_fonte"]: x for x in _ler_linhas(arq)}
        for e in lista:
            if e.id_fonte not in linhas:
                linhas[e.id_fonte] = e.model_dump(mode="json")
                total += 1
        _gravar_linhas(arq, sorted(linhas.values(), key=lambda x: (x["data"] or "", x["id_fonte"])))
    return total


def gravar_dias(base, dias: Iterable[DiaEventos]) -> None:
    """Grava os registros de dia em `base/eventos/dias.jsonl`; o mesmo dia é trocado, não repetido."""
    arq = pasta_eventos(base) / ARQUIVO_DIAS
    linhas = {x["data"]: x for x in _ler_linhas(arq)}
    for d in dias:
        linhas[d.data] = d.model_dump(mode="json")
    _gravar_linhas(arq, [linhas[k] for k in sorted(linhas)])


def gravar_dia(base, d: dict) -> int:
    """Grava um dia (formato da página): seus eventos e o registro do dia. Devolve quantos eventos eram novos."""
    eventos, dia_ = registros_do_dia(d)
    n = gravar_eventos(base, eventos)
    gravar_dias(base, [dia_])
    return n


def _data(valor) -> str | None:
    return valor.isoformat() if isinstance(valor, date) else valor


def ler_eventos(base, inicio=None, fim=None) -> Iterator[Evento]:
    """Eventos do dia `inicio` ao dia `fim` (AAAA-MM-DD ou `date`, inclusive; sem limite quando omitido), em ordem de data e id.
    É a leitura que o RSS, o e-mail e a página Histórico usam."""
    inicio, fim = _data(inicio), _data(fim)
    for arq in sorted(pasta_eventos(base).glob("????-??.jsonl")):
        if (inicio and arq.stem < inicio[:7]) or (fim and arq.stem > fim[:7]):
            continue
        for x in _ler_linhas(arq):
            if (inicio and x["data"] < inicio) or (fim and x["data"] > fim):
                continue
            yield Evento.model_validate(x)


def ler_dias(base, inicio=None, fim=None) -> list[DiaEventos]:
    inicio, fim = _data(inicio), _data(fim)
    return [DiaEventos.model_validate(x) for x in _ler_linhas(pasta_eventos(base) / ARQUIVO_DIAS)
            if not ((inicio and x["data"] < inicio) or (fim and x["data"] > fim))]


def eventos_do_dia(base, data) -> list[Evento]:
    """Os eventos de um dia, na ordem da página (`ordem`)."""
    return sorted(ler_eventos(base, data, data), key=lambda e: e.ordem)


# ---------------------------------------------------------------- linha de comando

def registrar(antes_base, depois_base, data: str | None = None, site_dados: Path | None = None, coleta_em: str | None = None) -> dict:
    """Compara a base anterior com a atual e acrescenta o dia a `depois_base/eventos/`. Devolve o dia (formato da página)."""
    from coleta import legado   # tardio: o registro de eventos não precisa do restante da coleta para ler

    agora = datetime.now(regras_fuso.BRASILIA)
    data = data or agora.date().isoformat()
    coleta_em = coleta_em or os.environ.get("COLETA_INICIO") or agora.isoformat(timespec="seconds")
    with tempfile.TemporaryDirectory() as tmp:
        arvores = []
        for nome, base in (("antes", antes_base), ("depois", depois_base)):
            destino = Path(tmp) / nome
            destino.mkdir()
            if base and Path(base).is_dir():
                legado.exportar_tudo(Path(base), destino)
            arvores.append(Arvore(destino))
        dias = [{"data": x.data, "cobertura": x.cobertura} for x in ler_dias(depois_base)]
        anteriores = [x for x in ler_dias(depois_base) if x.data < data]
        coleta_ant = anteriores[-1].coleta_em if anteriores else None
        d = dia(data, arvores[0], arvores[1], coleta_em, coleta_ant, site_dados=site_dados, dias=dias,
                ontem=anteriores[-1].data if anteriores else None)
    gravar_dia(depois_base, d)
    return d


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--antes", required=True, help="base da execução anterior (pasta que não existe = primeira coleta)")
    p.add_argument("--depois", required=True, help="base da execução atual; recebe base/eventos/")
    p.add_argument("--data", help="dia da coleta (AAAA-MM-DD, Brasília); padrão: hoje")
    p.add_argument("--site", default=str(SITE_DADOS), help="site/dados já gerado, para nomes e páginas dos políticos")
    a = p.parse_args()
    d = registrar(a.antes, a.depois, a.data, Path(a.site))
    print(f"Eventos de {d['data']}: {len(d['eventos'])} eventos em {len(d['locais'])} locais")


if __name__ == "__main__":
    main()
