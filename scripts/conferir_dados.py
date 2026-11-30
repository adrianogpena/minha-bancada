"""
Confere se o gerar.py levou os dados de dados/ para site/dados/ sem perder, alterar ou inventar informação.
Roda depois do gerar.py, sem internet.

As contas são refeitas aqui, a partir do bruto, sem as funções de soma dos geradores (só as de normalizar nome e voto).

  perdido    está no bruto e não está no site, sem corte nem filtro declarado
  alterado   está nos dois com valor, voto ou total diferente
  inventado  está no site e não está no bruto, ou está repetido
  ligacao    id citado que não existe, id repetido, registro em mais de uma pessoa, ambíguo que ligou assim mesmo
  mudou      registro que apontava para uma pessoa na conferência anterior e agora aponta para outra, ou deixou de ligar

Gasto zerado na Casa inteira conta como perdido: bruto e site batem, mas a coleta não ligou despesa a ninguém.

Cortes (listas que o site encurta de propósito) e exclusões (o que não liga) não são problema: são contados à parte.
Não prova que uma ligação está certa; para isso o relatório lista as ligações de confiança baixa.

Uso:
    python scripts/conferir_dados.py [--saida relatorio.json] [--retrato dados/conferencia/ligacoes.json] [--estrito]

--retrato compara as ligações com as da conferência anterior e regrava o arquivo. --estrito termina com erro se houver problema.
"""

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import gerar
import gerar_estaduais
import identidades

RAIZ = Path(__file__).resolve().parent.parent
TOLERANCIA = 0.02   # em reais: os totais do site são arredondados em centavos
EXEMPLOS = 5
TIPOS_COM_PROBLEMA = ("perdido", "alterado", "inventado", "ligacao", "mudou")


def ler(caminho: Path, padrao=None):
    if caminho.exists():
        return json.loads(caminho.read_text(encoding="utf-8"))
    return padrao


def numero(x) -> float:
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else 0.0


def reais(v: float) -> str:
    return "R$ " + f"{v:,.2f}".translate(str.maketrans(",.", ".,"))


class Relatorio:
    def __init__(self):
        self.conferidos = {}                       # verificação -> quantos itens foram comparados (0 = não testou nada)
        self.problemas = defaultdict(list)         # (verificação, tipo) -> [descrição]
        self.cortes = Counter()                    # motivo -> quantidade que ficou de fora de propósito
        self.exclusoes = defaultdict(lambda: [0, 0.0])   # motivo -> [itens, reais]
        self.fracas = []                           # ligações de confiança baixa
        self.confianca = Counter()                 # (fonte, método, confiança) -> quantas

    def contar(self, verificacao: str, n: int = 1):
        self.conferidos[verificacao] = self.conferidos.get(verificacao, 0) + n

    def problema(self, verificacao: str, tipo: str, texto: str):
        self.problemas[(verificacao, tipo)].append(texto)

    def excluir(self, motivo: str, valor: float = 0.0, n: int = 1):
        self.exclusoes[motivo][0] += n
        self.exclusoes[motivo][1] += valor

    def cortar(self, motivo: str, n: int):
        if n > 0:
            self.cortes[motivo] += n

    def valor(self, verificacao: str, onde: str, bruto: float, site):
        self.contar(verificacao)
        if site is None or abs(bruto - site) > TOLERANCIA:
            self.problema(verificacao, "alterado", f"{onde}: bruto {bruto:.2f}, site {site if site is None else format(site, '.2f')}")

    def conjunto(self, verificacao: str, onde: str, bruto, site):
        """Compara itens como multiconjuntos: o que falta no site é perdido; o que sobra, inventado."""
        bruto, site = Counter(iter(bruto)), Counter(iter(site))   # iter: de um dicionário contam as chaves, não os valores
        self.contar(verificacao, sum(bruto.values()))
        for tipo, sobra in (("perdido", bruto - site), ("inventado", site - bruto)):
            for item, n in sobra.items():
                self.problema(verificacao, tipo, f"{onde}: {item}" + (f" (x{n})" if n > 1 else ""))

    def total_problemas(self) -> int:
        return sum(len(v) for v in self.problemas.values())

    def como_dict(self) -> dict:
        return {
            "problemas": self.total_problemas(),
            "verificacoes": [{"nome": n, "conferidos": q, "problemas": {t: len(self.problemas[(n, t)])
                              for t in TIPOS_COM_PROBLEMA if self.problemas.get((n, t))}} for n, q in sorted(self.conferidos.items())],
            "detalhes": [{"verificacao": v, "tipo": t, "itens": itens} for (v, t), itens in sorted(self.problemas.items()) if itens],
            "cortes": dict(self.cortes),
            "exclusoes": {m: {"itens": n, "valor": round(v, 2)} for m, (n, v) in sorted(self.exclusoes.items())},
            "ligacoesPorMetodo": [[*k, q] for k, q in sorted(self.confianca.items())],
            "ligacoesDeConfiancaBaixa": self.fracas,
        }

    def markdown(self) -> str:
        linhas = ["## Conferência dos dados", "", f"**{self.total_problemas()} problemas** em {len(self.conferidos)} verificações.", "",
                  "| Verificação | Conferidos | Problemas |", "|---|---:|---|"]
        for v in self.como_dict()["verificacoes"]:
            achados = ", ".join(f"{q} {t}" for t, q in v["problemas"].items()) or ("nada para conferir" if not v["conferidos"] else "ok")
            linhas.append(f"| {v['nome']} | {v['conferidos']} | {achados} |")
        for (v, t), itens in sorted(self.problemas.items()):
            if itens:
                linhas += ["", f"### {v}: {t} ({len(itens)})", *[f"- {x}" for x in itens[:EXEMPLOS]]]
        if self.cortes:
            linhas += ["", "### Cortes de propósito", *[f"- {m}: {n}" for m, n in sorted(self.cortes.items())]]
        if self.exclusoes:
            linhas += ["", "### Ficou de fora, com motivo", *[f"- {m}: {n}" + (f" ({reais(v)})" if v else "")
                                                           for m, (n, v) in sorted(self.exclusoes.items())]]
        if self.confianca:
            linhas += ["", "### Ligações por método e confiança", *[f"- {f}, {m}, {c}: {q}" for (f, m, c), q in sorted(self.confianca.items())],
                       "", f"{len(self.fracas)} ligações de confiança baixa (lista completa no relatório em JSON)."]
        return "\n".join(linhas) + "\n"


def conferir_gasto_da_casa(r: Relatorio, casa: str, parlamentares: int, itens):
    if not parlamentares:
        return
    r.contar(f"{casa}: gastos da Casa não zerados")
    if not any(numero(i.get("valor")) for i in itens):
        r.problema(f"{casa}: gastos da Casa não zerados", "perdido", f"nenhum dos {parlamentares} parlamentares tem gasto")


# --- Câmara ---------------------------------------------------------------------------------------

def conferir_camara(r: Relatorio, bruto: Path, site: Path):
    ids = ler(bruto / "deputados.json", []) or []
    deputados = {}
    r.contar("câmara: deputados", len(ids))
    for did in ids:
        d = ler(bruto / "deputados" / f"{did}.json")
        if d:
            deputados[str(did)] = d
        else:
            r.problema("câmara: deputados", "perdido", f"{did}: está em deputados.json, mas o arquivo falta ou está vazio (o gerar.py pula em silêncio)")
    conferir_gasto_da_casa(r, "câmara", len(deputados),
                           (i for d in deputados.values() for i in (d.get("despesas") or {}).get("itens", [])))
    lista = {str(d["id"]): d for d in ler(site / "deputados.json", []) or []}
    r.conjunto("câmara: lista de deputados", "deputados.json", deputados, [str(d["id"]) for d in ler(site / "deputados.json", []) or []])
    r.conjunto("câmara: fichas", "deputado/", deputados, [a.stem for a in (site / "deputado").glob("*.json")])

    votacoes = {}
    for arq in sorted((bruto / "votacoes").glob("*.json")):
        votacoes.update({str(k): v for k, v in ler(arq, {}).items() if v.get("votos")})
    r.conjunto("câmara: votações nominais", "votacoes.json", votacoes, [str(v["id"]) for v in ler(site / "votacoes.json", []) or []])
    votos_de = defaultdict(list)
    for vid, v in votacoes.items():
        esperado = [(str(p), gerar.tipo_voto(t)) for p, t in v["votos"]]
        for p, t in esperado:
            votos_de[p].append((vid, t))
        det = ler(site / "votacao" / f"{vid}.json", {})
        r.conjunto("câmara: votos por votação", vid, esperado, [(str(x["id"]), x["voto"]) for x in det.get("votos", [])])
        r.valor("câmara: placar", vid, len(esperado), sum(det.get("placar", {}).values()))

    for did, d in deputados.items():
        f = ler(site / "deputado" / f"{did}.json")
        if not f:
            continue
        for campo in ("nome", "partido", "uf", "nascimento"):
            r.contar("câmara: dados da ficha")
            if f.get(campo) != d.get(campo):
                r.problema("câmara: dados da ficha", "alterado", f"{did} {campo}: bruto {d.get(campo)!r}, site {f.get(campo)!r}")
        itens = d["despesas"]["itens"]
        total = sum(numero(i.get("valor")) for i in itens)
        desp = f["despesas"]
        r.valor("câmara: total de despesas", did, total, desp["total"])
        r.valor("câmara: total de despesas na lista", did, total, lista.get(did, {}).get("gasto"))
        r.valor("câmara: soma das categorias", did, total, sum(c["total"] for c in desp["porCategoria"]))
        r.valor("câmara: soma dos meses", did, total, sum(v for _, v in desp["porMes"]))
        recentes = Counter(json.dumps(i, sort_keys=True) for i in itens)
        sobra = Counter(json.dumps(i, sort_keys=True) for i in desp["recentes"]) - recentes
        r.contar("câmara: despesas listadas", len(desp["recentes"]))
        for item in sobra:
            r.problema("câmara: despesas listadas", "inventado", f"{did}: {item[:200]}")
        r.cortar("câmara: despesas além das recentes na ficha", len(itens) - len(desp["recentes"]))
        r.cortar("câmara: fornecedores fora dos maiores da ficha",
                 len({i.get("fornecedor") or "Não informado" for i in itens}) - len(desp["fornecedores"]))
        r.conjunto("câmara: proposições da ficha", did, [str(p["id"]) for p in d["proposicoes"]], [str(p["id"]) for p in f["proposicoes"]])
        r.conjunto("câmara: votos da ficha", did, votos_de.get(did, []), [(str(v["id"]), v["voto"]) for v in f["votos"]])

    fora = sum(len(v) for p, v in votos_de.items() if p not in deputados)
    if fora:
        r.excluir("câmara: votos de quem não tem ficha (fora do exercício)", n=fora)


# --- Senado ---------------------------------------------------------------------------------------

def conferir_senado(r: Relatorio, bruto: Path, site: Path):
    senadores = {str(s["id"]): s for s in ler(bruto / "senado.json", []) or []}
    if not senadores:
        r.contar("senado: senadores", 0)
        return
    r.conjunto("senado: senadores", "senado.json", senadores, [str(s["id"]) for s in ler(site / "senado.json", []) or []])
    votacoes = {}
    for arq in sorted((bruto / "senado_votacoes").glob("[0-9]*.json")):
        votacoes.update({str(v["id"]): v for v in ler(arq, {}).values()})
    r.conjunto("senado: votações", "votacoes_senado.json", votacoes, [str(v["id"]) for v in ler(site / "votacoes_senado.json", []) or []])
    votos_de = defaultdict(dict)
    for vid, v in votacoes.items():
        for sid, t, *_ in v["votos"]:
            votos_de[str(sid)][vid] = t
        det = ler(site / "votacao_senado" / f"{vid}.json", {})
        r.conjunto("senado: votos por votação", vid, [(str(s), t) for s, t, *_ in v["votos"]], [(str(x["id"]), x["voto"]) for x in det.get("votos", [])])
    autorias = ler(bruto / "senado_autorias.json", {}) or {}
    ceaps = ler(bruto / "senado_ceaps.json", {}) or {}
    if ceaps:
        conferir_gasto_da_casa(r, "senado", len(senadores), (i for sid in senadores for i in ceaps["itens"].get(sid, [])))
    r.contar("senado: total de despesas", 0)
    lista = {str(s["id"]): s for s in ler(site / "senado.json", []) or []}
    for sid in senadores:
        f = ler(site / "senador" / f"{sid}.json")
        if not f:
            r.problema("senado: senadores", "perdido", f"{sid}: sem senador/{sid}.json")
            continue
        r.conjunto("senado: proposições da ficha", sid, [str(a["id"]) for a in autorias.get(sid, [])], [str(a["id"]) for a in f["proposicoes"]])
        no_site = {str(v["id"]): v["voto"] for v in f["votos"]}
        meus = votos_de.get(sid, {})
        r.conjunto("senado: votos da ficha", sid, meus.items(), [(k, v) for k, v in no_site.items() if k in meus or v != "ausente"])
        if ceaps:
            total = sum(numero(i.get("valor")) for i in ceaps["itens"].get(sid, []))
            r.valor("senado: total de despesas", sid, total, f.get("despesas", {}).get("total"))
            r.valor("senado: total de despesas na lista", sid, total, lista.get(sid, {}).get("gasto"))


# --- Emendas --------------------------------------------------------------------------------------

CAMPOS_EMENDA = ("ano", "codigo", "tipo", "numero", "local", "funcao", "subfuncao", "empenhado", "liquidado", "pago")


def conferir_emendas(r: Relatorio, bruto: Path, site: Path) -> dict:
    """Devolve {autor normalizado: pessoa} do que ligou, para o retrato das ligações."""
    itens = [i for arq in sorted((bruto / "emendas").glob("[0-9]*.json")) for i in (ler(arq, {}) or {}).get("itens", [])]
    # o mesmo código se repete por local, função e subfunção; só a linha idêntica somaria o valor duas vezes
    r.contar("emendas: sem linha repetida na fonte", len(itens))
    for linha, n in Counter(json.dumps(i, sort_keys=True, ensure_ascii=False) for i in itens).items():
        if n > 1:
            r.problema("emendas: sem linha repetida na fonte", "inventado", f"{linha[:200]} (x{n})")
    assinatura = lambda i: tuple(i.get(c) for c in CAMPOS_EMENDA)
    no_site, donos = Counter(), defaultdict(set)
    arquivos = {a.stem: ler(a) for a in (site / "emendas").glob("*.json")}
    for pessoa, f in arquivos.items():
        for i in f["itens"]:
            no_site[assinatura(i)] += 1
            donos[assinatura(i)].add(pessoa)
        for campo in ("empenhado", "liquidado", "pago"):
            r.valor("emendas: totais por ano", f"{pessoa} {campo}", sum(numero(i.get(campo)) for i in f["itens"]), sum(a[campo] for a in f["anos"]))
        for campo in ("empenhado", "pago"):
            r.valor("emendas: totais por área", f"{pessoa} {campo}", sum(numero(i.get(campo)) for i in f["itens"]), sum(a[campo] for a in f["funcoes"]))

    individuais, por_autor = Counter(), defaultdict(list)
    for i in itens:
        if any(t in identidades.sem_acento(i.get("tipo")).lower() for t in identidades.EMENDAS_COLETIVAS):
            r.excluir("emendas: autor coletivo (bancada, comissão, relator)", numero(i.get("empenhado")))
            continue
        individuais[assinatura(i)] += 1
        por_autor[identidades.norm_nome(i["autor"])].append(assinatura(i))
    r.contar("emendas: itens do site vindos da fonte", sum(no_site.values()))
    for item, n in (no_site - individuais).items():
        r.problema("emendas: itens do site vindos da fonte", "inventado", f"{sorted(donos[item])}: {item} (x{n})")

    ligados = {}
    r.contar("emendas: autor inteiro em uma pessoa só", len(por_autor))
    for autor, dele in por_autor.items():
        achados = [a for a in dele if a in no_site]
        if not achados:
            for a in dele:
                r.excluir("emendas: autor sem pessoa ou com nome repetido", numero(a[CAMPOS_EMENDA.index("empenhado")]))
            continue
        pessoas = set().union(*(donos[a] for a in achados))
        if len(achados) != len(dele):
            r.problema("emendas: autor inteiro em uma pessoa só", "perdido", f"{autor}: {len(dele) - len(achados)} de {len(dele)} emendas fora do site")
        if len(pessoas) > 1:
            r.problema("emendas: autor inteiro em uma pessoa só", "ligacao", f"{autor}: dividido entre {sorted(pessoas)}")
        else:
            ligados[autor] = next(iter(pessoas))

    for nome in ("deputados.json", "senado.json"):
        for p in ler(site / nome, []) or []:
            if "empenhado" not in p:
                continue
            ficha = ler(site / ("deputado" if nome == "deputados.json" else "senador") / f"{p['id']}.json", {})
            pessoa = ficha.get("pessoa")
            if pessoa in arquivos:
                r.valor("emendas: totais nas listas", f"{nome} {p['id']}", sum(numero(i.get("empenhado")) for i in arquivos[pessoa]["itens"]), p["empenhado"])
    return ligados


# --- Assembleias ----------------------------------------------------------------------------------

def arquivos_da_legislatura(pasta: Path, padrao: str):
    """(ano do arquivo ou None, item) dos arquivos <padrao> a partir do início da legislatura."""
    for arq in sorted(pasta.glob(padrao)):
        m = re.search(r"_(\d{4})\.json$", arq.name)
        if m and int(m[1]) < gerar_estaduais.INICIO_LEGISLATURA:
            continue
        for item in (ler(arq, {}) or {}).get("itens", []):
            yield (int(m[1]) if m else None), item


def por_deputado(r: Relatorio, uf: str, pasta: Path, padrao: str, deps: set, rotulo: str) -> dict:
    saida = defaultdict(list)
    for ano, it in arquivos_da_legislatura(pasta, padrao):
        did = str(it.get("idDeputado"))
        if did in deps:
            saida[did].append((ano, it))
        else:
            valor = numero(it.get("valor")) or numero(it.get("empenhado"))
            r.excluir(f"{uf} {rotulo}: registro sem deputado da lista", valor)
    return saida


def conferir_assembleia(r: Relatorio, pasta: Path, site: Path):
    uf = pasta.name
    info = ler(pasta / "deputados.json")
    if not info or not info.get("deputados"):
        return
    deps = {str(d["id"]) for d in info["deputados"]}
    r.conjunto("assembleias: lista sem id repetido", uf, deps, [str(d["id"]) for d in info["deputados"]])
    fichas = {a.stem: ler(a) for a in (site / "estadual" / uf).glob("*.json")}
    r.conjunto("assembleias: fichas", uf, deps, fichas)

    verbas = por_deputado(r, uf, pasta, "verbas_*.json", deps, "verba")
    diarias = por_deputado(r, uf, pasta, "diarias_*.json", deps, "diárias")
    emendas = por_deputado(r, uf, pasta, "emendas_*.json", deps, "emendas")
    gabinete = por_deputado(r, uf, pasta, "gabinete.json", deps, "gabinete")
    presenca = por_deputado(r, uf, pasta, "presenca.json", deps, "presença")
    remuneracao = por_deputado(r, uf, pasta, "remuneracao_*.json", deps, "remuneração")

    votacoes = (ler(pasta / "votacoes.json", {}) or {}).get("votacoes", {})
    r.conjunto("assembleias: votações", uf, map(str, votacoes), [str(v["id"]) for v in ler(site / f"votacoes_estadual_{uf}.json", []) or []])
    votos_de = defaultdict(dict)
    for vid, v in votacoes.items():
        for pid, t in v["votos"]:
            if str(pid) in deps:
                votos_de[str(pid)][str(vid)] = gerar_estaduais.tipo_voto(t)
            else:
                r.excluir(f"{uf} votações: voto sem deputado da lista")

    autorias = {"materias": defaultdict(list), "normas": defaultdict(list)}
    for chave, destino in autorias.items():
        for arq in sorted(pasta.glob(f"{chave}_[0-9]*.json")):
            for mid, m in (ler(arq, {}) or {}).get(chave, {}).items():
                for pid in m["idsDeputados"]:
                    if str(pid) in deps:
                        destino[str(pid)].append(str(mid))
                    else:
                        r.excluir(f"{uf} {chave}: autoria sem deputado da lista")

    for pid in deps:
        f = fichas.get(pid)
        if not f:
            continue
        onde = f"{uf}/{pid}"
        r.conjunto("assembleias: proposições", onde, autorias["materias"].get(pid, []), [str(p["id"]) for p in f.get("proposicoes", [])])
        r.conjunto("assembleias: normas", onde, autorias["normas"].get(pid, []), [str(n["id"]) for n in f.get("normas", [])])
        meus = votos_de.get(pid, {})
        no_site = {str(v["id"]): v["voto"] for v in f.get("votos", [])}
        r.conjunto("assembleias: votos", onde, meus.items(), [(k, v) for k, v in no_site.items() if k in meus or v != "ausente"])

        verba = {a["ano"]: a for a in (f.get("verba") or {}).get("anos", [])}
        esperado = defaultdict(float)
        for ano, it in verbas.get(pid, []):
            esperado[ano] += numero(it.get("valor"))
            if not isinstance(it.get("valor"), (int, float)):
                r.excluir(f"{uf} verba: item sem valor numérico (soma como zero)")
        r.conjunto("assembleias: anos de verba", onde, esperado, verba)
        for ano, total in esperado.items():
            a = verba.get(ano)
            if a:
                r.valor("assembleias: total de verba", f"{onde} {ano}", total, a["total"])
                r.valor("assembleias: verba por categoria", f"{onde} {ano}", total, sum(c["total"] for c in a["categorias"]))
                r.valor("assembleias: verba por mês", f"{onde} {ano}", total, sum(m["total"] for m in a["meses"]))
                nomes = {(i["fornecedor"], i.get("cnpj")) for y, i in verbas[pid] if y == ano and i.get("fornecedor")}
                r.cortar("assembleias: fornecedores fora dos maiores da ficha", len(nomes) - len(a["fornecedores"]))
                if "lancamentos" in a:
                    r.valor("assembleias: lançamentos de verba", f"{onde} {ano}", total, sum(numero(x.get("valor")) for x in a["lancamentos"]))

        dele = diarias.get(pid, [])
        anos = (f.get("diarias") or {}).get("anos", [])
        r.valor("assembleias: quantidade de diárias", onde, len(dele), sum(a["quantidade"] for a in anos))
        r.valor("assembleias: total de diárias", onde, sum(numero(i.get("valor")) for _, i in dele), sum(a["total"] for a in anos))
        dele = emendas.get(pid, [])
        anos = (f.get("emendas") or {}).get("anos", [])
        r.valor("assembleias: quantidade de emendas", onde, len(dele), sum(a["quantidade"] for a in anos))
        for campo in ("empenhado", "pago"):
            r.valor("assembleias: total de emendas", f"{onde} {campo}", sum(numero(i.get(campo)) for _, i in dele), sum(a[campo] for a in anos))
        r.conjunto("assembleias: gabinete", onde, [i["nome"] for _, i in gabinete.get(pid, [])],
                   [s["nome"] for s in (f.get("gabinete") or {}).get("servidores", [])])
        r.valor("assembleias: períodos de presença", onde, len(presenca.get(pid, [])), len((f.get("presenca") or {}).get("periodos", [])))
        if remuneracao.get(pid):
            rem = f.get("remuneracao") or {}
            r.contar("assembleias: remuneração")
            if not any((i.get("mes"), i.get("bruto"), i.get("liquido")) == (rem.get("mes"), rem.get("bruto"), rem.get("liquido"))
                       for _, i in remuneracao[pid]):
                r.problema("assembleias: remuneração", "alterado", f"{onde}: o mês exibido não bate com nenhum registro da fonte")


def conferir_assembleias(r: Relatorio, bruto: Path, site: Path):
    for pasta in sorted(p for p in (bruto / "estaduais").glob("*") if p.is_dir()):
        conferir_assembleia(r, pasta, site)


# --- Fornecedores ---------------------------------------------------------------------------------

def conferir_fornecedores(r: Relatorio, bruto: Path, site: Path):
    """O ranking cobre um ano: todo real das cotas e verbas desse ano tem de estar no total ou em totalSemIdentificacao."""
    arq = ler(site / "fornecedores.json")
    if not arq or not arq.get("ano"):
        r.contar("fornecedores: total por casa", 0)
        return
    ano, resumo = arq["ano"], arq["resumo"]
    casas = Counter()
    for did in ler(bruto / "deputados.json", []) or []:
        d = ler(bruto / "deputados" / f"{did}.json") or {}
        if d.get("despesas", {}).get("ano") == ano:
            casas["camara"] += sum(numero(i.get("valor")) for i in d["despesas"]["itens"])
    ceaps = ler(bruto / "senado_ceaps.json", {}) or {}
    if ceaps.get("ano") == ano:
        casas["senado"] += sum(numero(i.get("valor")) for itens in ceaps["itens"].values() for i in itens)
    for pasta in sorted(p for p in (bruto / "estaduais").glob("*") if p.is_dir()):
        casas["estadual"] += sum(numero(i.get("valor")) for i in (ler(pasta / f"verbas_{ano}.json", {}) or {}).get("itens", []))
    total_bruto = sum(casas.values())
    r.valor("fornecedores: nada fora do total", f"ano {ano}", total_bruto, resumo["total"] + resumo["totalSemIdentificacao"])
    r.contar("fornecedores: total por casa", 0)
    if not resumo["totalSemIdentificacao"]:
        for casa, v in casas.items():
            r.valor("fornecedores: total por casa", casa, v, resumo["porCasa"].get(casa, 0.0))
    else:
        for casa, v in casas.items():
            r.contar("fornecedores: total por casa")
            if resumo["porCasa"].get(casa, 0.0) - v > resumo["totalSemIdentificacao"] + TOLERANCIA:
                r.problema("fornecedores: total por casa", "inventado", f"{casa}: bruto {v:.2f}, site {resumo['porCasa'].get(casa):.2f}")
        r.excluir("fornecedores: despesa sem nome nem documento", resumo["totalSemIdentificacao"], resumo["linhas"].get("semNome", 0))
    for f in arq["fornecedores"]:
        r.valor("fornecedores: soma das casas de cada um", f["id"], f["total"], sum(f["porCasa"].values()))
    r.cortar("fornecedores fora do ranking", resumo["fornecedores"] - len(arq["fornecedores"]))


# --- Núcleo e referências -------------------------------------------------------------------------

REFERENCIAS = (("pessoas", re.compile(r'"(pes_[0-9a-f]{12})"')),
               ("fornecedores", re.compile(r'"(for_(?:\d{8}|pf_[0-9a-f]{12}|n_[0-9a-f]{12}))"')))


def conferir_nucleo(r: Relatorio, bruto: Path, site: Path):
    nucleo = site / "nucleo"
    pessoas = ler(nucleo / "pessoas.json", []) or []
    ids = {"pessoas": {p["id"] for p in pessoas}, "fornecedores": {f["id"] for f in ler(nucleo / "fornecedores.json", []) or []}}
    for nome, arquivo in (("pessoas", "pessoas.json"), ("fornecedores", "fornecedores.json"), ("mandatos", "mandatos.json")):
        todos = [x["id"] for x in ler(nucleo / arquivo, []) or []]
        r.contar("núcleo: ids sem repetição", len(todos))
        for i, n in Counter(todos).items():
            if n > 1:
                r.problema("núcleo: ids sem repetição", "ligacao", f"{nome}: {i} aparece {n} vezes")
    candidaturas = []
    for arq in sorted((nucleo / "candidaturas").glob("*.json")):
        candidaturas += [x["id"] for x in ler(arq, [])]
    r.contar("núcleo: ids sem repetição", len(candidaturas))
    for i, n in Counter(candidaturas).items():
        if n > 1:
            r.problema("núcleo: ids sem repetição", "ligacao", f"candidaturas: {i} aparece {n} vezes")

    orfaos = {nome: {} for nome, _ in REFERENCIAS}
    for arq in site.rglob("*.json"):
        if "historico" in arq.relative_to(site).parts:   # o histórico guarda ids de dias antigos
            continue
        texto = arq.read_text(encoding="utf-8")
        for nome, padrao in REFERENCIAS:
            achados = set(padrao.findall(texto))
            r.contar(f"núcleo: referências a {nome}", len(achados))
            for i in achados - ids[nome]:
                orfaos[nome].setdefault(i, arq.relative_to(site).as_posix())
    for nome, faltam in orfaos.items():
        for i, onde in sorted(faltam.items()):
            r.problema(f"núcleo: referências a {nome}", "ligacao", f"{i} (citado em {onde}) não existe no núcleo")

    do_tse, cargo_tse, nascimento = defaultdict(set), {}, {}
    for pasta in sorted(p for p in (bruto / "tse").glob("*") if p.is_dir() and p.name.isdigit()):
        for arq in sorted(pasta.glob("[A-Z][A-Z].json")):
            for e in ler(arq, []):
                chave = (int(pasta.name), str(e["sequencial"]))
                cargo_tse[chave] = e["cargo"]
                nascimento[chave] = e.get("nascimento")
    donos = defaultdict(set)
    for p in pessoas:
        fontes = p.get("fontes", {})
        for ano, seq, cargo, _ in fontes.get("tse", []):
            chave = (ano, str(seq))
            do_tse[chave].add(p["id"])
            r.contar("núcleo: cargo e nascimento do TSE")
            if chave in cargo_tse and cargo != cargo_tse[chave]:
                r.problema("núcleo: cargo e nascimento do TSE", "alterado", f"{p['id']} {chave}: cargo {cargo_tse[chave]!r} virou {cargo!r}")
            if nascimento.get(chave) and p.get("nascimento") != nascimento[chave]:
                r.problema("núcleo: cargo e nascimento do TSE", "alterado",
                           f"{p['id']} {chave}: nascimento {nascimento[chave]} no TSE, {p.get('nascimento')} na pessoa")
        for casa in ("camara", "senado"):
            if fontes.get(casa):
                donos[(casa, str(fontes[casa]))].add(p["id"])
        for uf, did in fontes.get("estadual", []):
            donos[("estadual", f"{uf}:{did}")].add(p["id"])
        for fonte, (metodo, confianca) in p.get("ligacao", {}).items():
            r.confianca[(fonte, metodo, confianca)] += 1
            if confianca == "baixa":
                r.fracas.append({"fonte": fonte, "pessoa": p["id"], "nome": p.get("nome"), "metodo": metodo})
    r.conjunto("núcleo: candidatos do TSE em pessoas", "tse", cargo_tse, [c for c, quem in do_tse.items() for _ in quem])
    r.contar("núcleo: registro em uma pessoa só", len(donos))
    for chave, quem in donos.items():
        if len(quem) > 1:
            r.problema("núcleo: registro em uma pessoa só", "ligacao", f"{chave}: {sorted(quem)}")

    esperados = [("camara", str(i)) for i in ler(bruto / "deputados.json", []) or []]
    esperados += [("senado", str(s["id"])) for s in ler(bruto / "senado.json", []) or []]
    for pasta in sorted(p for p in (bruto / "estaduais").glob("*") if p.is_dir()):
        esperados += [("estadual", f"{pasta.name}:{d['id']}") for d in (ler(pasta / "deputados.json", {}) or {}).get("deputados", [])]
    r.contar("núcleo: parlamentares em pessoas", len(esperados))
    for chave in set(esperados) - set(donos):
        r.problema("núcleo: parlamentares em pessoas", "perdido", f"{chave} não está em nenhuma pessoa")

    ligacoes = ler(nucleo / "ligacoes.json", {}) or {}
    por_id = {p["id"]: p for p in pessoas}
    r.contar("ligações: ambíguo não liga", 0)
    for a in ligacoes.get("ambiguos", []):
        if a["fonte"] not in ("camara", "senado", "estadual"):
            continue
        r.contar("ligações: ambíguo não liga")
        for pid in donos.get((a["fonte"], str(a["id"])), ()):
            if por_id[pid].get("fontes", {}).get("tse") and a["fonte"] in por_id[pid].get("ligacao", {}):
                r.problema("ligações: ambíguo não liga", "ligacao", f"{a['fonte']} {a['id']} ({a['nome']}) é ambíguo e está ligado a {pid}")

    r.contar("ligações: nomes das Assembleias", 0)
    for uf, tabela in ligacoes.get("registros", {}).items():
        for nome, (did, metodo, confianca, pessoa) in tabela["nomes"].items():
            r.contar("ligações: nomes das Assembleias")
            r.confianca[(f"registro {uf}", metodo, confianca)] += 1
            if confianca == "baixa":
                r.fracas.append({"fonte": f"registro {uf}", "nome": nome, "deputado": did, "pessoa": pessoa, "metodo": metodo})
            if nome in tabela["ambiguos"] or nome in tabela["semPar"]:
                r.problema("ligações: nomes das Assembleias", "ligacao", f"{uf} {nome!r}: ligado e também ambíguo ou sem par")
            if not pessoa:
                r.problema("ligações: nomes das Assembleias", "ligacao", f"{uf} {nome!r} aponta para o deputado {did}, que não está na lista")


# --- Proposições ----------------------------------------------------------------------------------

def conferir_proposicoes(r: Relatorio, bruto: Path, site: Path):
    indice = ler(site / "proposicoes.json", []) or []
    chaves = Counter(i["k"] for i in indice)
    r.contar("proposições: sem repetição no índice", len(indice))
    for k, n in chaves.items():
        if n > 1:
            r.problema("proposições: sem repetição no índice", "inventado", f"{k} aparece {n} vezes")
    esperadas = set()
    for did in ler(bruto / "deputados.json", []) or []:
        d = ler(bruto / "deputados" / f"{did}.json") or {}
        esperadas |= {f"c-{p['id']}" for p in d.get("proposicoes", []) if p.get("tipo") in gerar.TIPOS_PROJETO}
    senadores = {str(s["id"]) for s in ler(bruto / "senado.json", []) or []}
    for sid, itens in (ler(bruto / "senado_autorias.json", {}) or {}).items():
        if sid in senadores:
            esperadas |= {f"s-{a['id']}" for a in itens if a.get("tipo") in gerar.TIPOS_PROJETO}
    r.contar("proposições: todas no índice", len(esperadas))
    for k in sorted(esperadas - set(chaves)):
        r.problema("proposições: todas no índice", "perdido", k)
    for casa in ("c", "s"):
        fichas = []
        for arq in sorted((site / "proposicao").glob(f"{casa}-*.json")):
            fichas += [f"{casa}-{i}" for i in ler(arq, {})]
        r.conjunto("proposições: índice e fichas", casa, [k for k in chaves if k.startswith(f"{casa}-")], fichas)
    autorias = ler(site / "nucleo" / "autorias.json", {}) or {}
    citadas = {k for itens in autorias.get("porPessoa", {}).values() for k, _ in itens}
    r.contar("proposições: autorias apontam para o índice", len(citadas))
    for k in sorted(citadas - set(chaves)):
        r.problema("proposições: autorias apontam para o índice", "ligacao", k)
    if autorias.get("semPessoa"):
        r.excluir("proposições: autoria sem pessoa (ex-deputado, comissão, Executivo)", n=autorias["semPessoa"])


# --- Retrato das ligações -------------------------------------------------------------------------

def retrato_das_ligacoes(site: Path, emendas: dict) -> dict:
    """{registro da fonte: para onde ele aponta}. Os candidatos do TSE ficam de fora: são o ponto de partida das pessoas."""
    nucleo = site / "nucleo"
    atual = {f"emendas|{autor}": pessoa for autor, pessoa in emendas.items()}
    for p in ler(nucleo / "pessoas.json", []) or []:
        fontes = p.get("fontes", {})
        for casa in ("camara", "senado"):
            if fontes.get(casa):
                atual[f"{casa}|{fontes[casa]}"] = p["id"]
        for uf, did in fontes.get("estadual", []):
            atual[f"estadual|{uf}|{did}"] = p["id"]
    ligacoes = ler(nucleo / "ligacoes.json", {}) or {}
    for uf, tabela in ligacoes.get("registros", {}).items():
        atual.update({f"registro|{uf}|{nome}": str(v[0]) for nome, v in tabela["nomes"].items()})
    atual.update({f"doador|{k}": v[0] for k, v in ligacoes.get("doadores", {}).get("registros", {}).items()})
    atual.update({f"viagem|{k}": v[0] for k, v in ligacoes.get("ministros", {}).get("viagens", {}).items()})
    for pessoa, itens in (ler(site / "inabilitados_tcu.json", {}) or {}).items():
        atual.update({f"inabilitado|{i.get('processo')}|{i.get('nome')}": pessoa for i in itens})
    for t in ler(site / "tribunais.json", []) or []:
        atual.update({f"tribunal|{m['id']}": m["pessoa"] for m in t.get("ministros", []) if m.get("pessoa")})
    return atual


def conferir_mudancas(r: Relatorio, antes: dict | None, atual: dict):
    """Compara com o retrato anterior. Registro novo não é problema; sem retrato anterior não há o que comparar."""
    r.contar("ligações: mudanças desde a conferência anterior", len(antes or {}))
    for chave, destino in sorted((antes or {}).items()):
        if chave not in atual:
            r.problema("ligações: mudanças desde a conferência anterior", "mudou", f"{chave}: apontava para {destino} e deixou de ligar")
        elif atual[chave] != destino:
            r.problema("ligações: mudanças desde a conferência anterior", "mudou", f"{chave}: {destino} -> {atual[chave]}")


def conferir(bruto: Path, site: Path, retrato: Path | None = None) -> Relatorio:
    r = Relatorio()
    emendas = {}

    def da_emenda():
        emendas.update(conferir_emendas(r, bruto, site))

    partes = [("câmara", conferir_camara), ("senado", conferir_senado), ("emendas", None), ("assembleias", conferir_assembleias),
              ("fornecedores", conferir_fornecedores), ("proposições", conferir_proposicoes), ("núcleo", conferir_nucleo)]
    for nome, parte in partes:
        try:   # uma parte quebrada (formato inesperado) não derruba as outras
            da_emenda() if parte is None else parte(r, bruto, site)
        except Exception as e:
            r.contar(f"{nome}: a conferência rodou")
            r.problema(f"{nome}: a conferência rodou", "alterado", f"{type(e).__name__}: {e}")
    if retrato:
        atual = retrato_das_ligacoes(site, emendas)
        conferir_mudancas(r, ler(retrato), atual)
        retrato.parent.mkdir(parents=True, exist_ok=True)
        # uma ligação por linha: o diff do git mostra o que mudou a cada dia
        retrato.write_text(json.dumps(atual, ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bruto", type=Path, default=RAIZ / "dados")
    ap.add_argument("--site", type=Path, default=RAIZ / "site" / "dados")
    ap.add_argument("--saida", type=Path, help="grava o relatório completo em JSON")
    ap.add_argument("--retrato", type=Path, help="arquivo com as ligações da conferência anterior (é regravado)")
    ap.add_argument("--estrito", action="store_true", help="termina com erro se houver problema")
    args = ap.parse_args(argv)
    if not (args.site / "meta.json").exists():
        raise SystemExit(f"Nada em {args.site}. Rode antes: python scripts/gerar.py")
    r = conferir(args.bruto, args.site, args.retrato)
    texto = r.markdown()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    print(texto)
    if args.saida:
        args.saida.parent.mkdir(parents=True, exist_ok=True)
        args.saida.write_text(json.dumps(r.como_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(texto[:900_000])   # o resumo do Actions tem limite de 1 MB
    if r.total_problemas() and os.environ.get("GITHUB_ACTIONS"):
        print(f"::warning::Conferência dos dados: {r.total_problemas()} problemas (veja o resumo da execução)")
    return 1 if args.estrito and r.total_problemas() else 0


if __name__ == "__main__":
    sys.exit(main())
