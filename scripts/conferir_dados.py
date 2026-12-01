"""
Confere se o gerar.py levou os dados de dados/ para site/dados/ sem perder, alterar ou inventar informação.
Roda depois do gerar.py, sem internet.

As contas são refeitas aqui, a partir do bruto, sem as funções de soma dos geradores (só as de normalizar nome e voto).

  perdido    está no bruto e não está no site, sem corte nem filtro declarado
  alterado   está nos dois com valor, voto ou total diferente
  inventado  está no site e não está no bruto, ou está repetido
  ligacao    id citado que não existe, id repetido, registro em mais de uma pessoa, ambíguo que ligou assim mesmo
  mudou      registro que apontava para uma pessoa na conferência anterior e agora aponta para outra, ou deixou de ligar

  vazio      a verificação não comparou nada

Fonte principal ausente ou vazia (CEAPS, listas da Câmara, do Senado e de cada Assembleia) também conta como perdido.
Gasto zerado na Casa inteira conta como perdido: bruto e site batem, mas a coleta não ligou despesa a ninguém.

Cortes (listas que o site encurta de propósito) e exclusões (o que não liga) não são problema: são contados à parte.
Não prova que uma ligação está certa; para isso o relatório lista as ligações de confiança baixa.

Uso:
    python scripts/conferir_dados.py [--saida relatorio.json] [--retrato dados/conferencia/ligacoes.json] [--estrito]

--retrato compara as ligações com as da conferência anterior e regrava o arquivo. --estrito termina com erro se houver problema.
"""

import argparse
import gc
import json
import os
import re
import statistics
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from functools import cache
from pathlib import Path

import nucleo_candidaturas
import nucleo_fornecedores
import gerar
import gerar_coautoria
import gerar_emendas
import gerar_estaduais
import gerar_ministros
import gerar_politicos
import gerar_proposicoes
import gerar_tribunais
import nucleo_identidades
import ids
import regras_ministerios
from coletar_prefeituras import TODAS
from coleta_comum import data_plausivel

RAIZ = Path(__file__).resolve().parent.parent
TOLERANCIA = 0.02   # em reais: os totais do site são arredondados em centavos
EXEMPLOS = 5
TIPOS_COM_PROBLEMA = ("perdido", "alterado", "inventado", "ligacao", "mudou", "vazio")
# podem não ter o que comparar sem que falte dado: primeira conferência com retrato; nenhum nome ambíguo
PODEM_FICAR_VAZIAS = {"ligações: mudanças desde a conferência anterior", "ligações: ambíguo não liga"}


def ler(caminho: Path, padrao=None):
    if caminho.exists():
        return json.loads(caminho.read_bytes())   # em bytes, sem a camada de texto: são dezenas de milhares de arquivos
    return padrao


@cache
def ler_uma_vez(caminho: Path):
    """Para o que mais de uma parte lê (candidatos do TSE, pessoas, fichas p/t). Quem recebe não altera; conferir() esvazia."""
    return ler(caminho)


# o mesmo nome, sigla ou tipo se repete em centenas de milhares de registros
chave_nome = cache(gerar_politicos.chave_nome)
partido_id = cache(nucleo_identidades.partido_id)


@cache
def emenda_coletiva(tipo: str | None) -> bool:
    texto = nucleo_identidades.sem_acento(tipo).lower()
    return any(t in texto for t in nucleo_identidades.EMENDAS_COLETIVAS)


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
        if emenda_coletiva(i.get("tipo")):
            r.excluir("emendas: autor coletivo (bancada, comissão, relator)", numero(i.get("empenhado")))
            continue
        individuais[assinatura(i)] += 1
        por_autor[(nucleo_identidades.norm_nome(i["autor"]), str(i.get("codigo") or "")[4:8])].append(assinatura(i))
    r.contar("emendas: itens do site vindos da fonte", sum(no_site.values()))
    for item, n in (no_site - individuais).items():
        r.problema("emendas: itens do site vindos da fonte", "inventado", f"{sorted(donos[item])}: {item} (x{n})")

    ligados = {}
    r.contar("emendas: autor inteiro em uma pessoa só", len(por_autor))
    for (autor, _), dele in por_autor.items():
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
            ligados[autor] = next(iter(pessoas))   # com dois códigos de autor, vale o último ligado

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

REFERENCIAS = (("pessoas", re.compile(rb'"(pes_[0-9a-f]{12})"')),
               ("fornecedores", re.compile(rb'"(for_(?:\d{8}|pf_[0-9a-f]{12}|n_[0-9a-f]{12}))"')))
LEITURAS_SIMULTANEAS = 8   # na varredura do site inteiro o tempo é quase todo de abrir arquivo


def referencias_do_arquivo(arq: Path) -> list:
    texto = arq.read_bytes()
    return [{i.decode() for i in padrao.findall(texto)} for _, padrao in REFERENCIAS]


def conferir_nucleo(r: Relatorio, bruto: Path, site: Path):
    nucleo = site / "nucleo"
    pessoas = ler_uma_vez(nucleo / "pessoas.json") or []
    ids = {"pessoas": {p["id"] for p in pessoas}, "fornecedores": {f["id"] for f in ler(nucleo / "fornecedores.json", []) or []}}
    for nome, arquivo in (("pessoas", "pessoas.json"), ("fornecedores", "fornecedores.json"), ("mandatos", "mandatos.json")):
        todos = [x["id"] for x in ler_uma_vez(nucleo / arquivo) or []]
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
    arquivos = [a for a in site.rglob("*.json") if "historico" not in a.relative_to(site).parts]   # o histórico guarda ids de dias antigos
    with ThreadPoolExecutor(LEITURAS_SIMULTANEAS) as executor:
        lidos = list(executor.map(referencias_do_arquivo, arquivos))   # na ordem dos arquivos
    for arq, por_tipo in zip(arquivos, lidos):
        for (nome, _), achados in zip(REFERENCIAS, por_tipo):
            r.contar(f"núcleo: referências a {nome}", len(achados))
            for i in achados - ids[nome]:
                orfaos[nome].setdefault(i, arq.relative_to(site).as_posix())
    for nome, faltam in orfaos.items():
        for i, onde in sorted(faltam.items()):
            r.problema(f"núcleo: referências a {nome}", "ligacao", f"{i} (citado em {onde}) não existe no núcleo")

    do_tse, cargo_tse, nascimento = defaultdict(set), {}, {}
    for pasta in sorted(p for p in (bruto / "tse").glob("*") if p.is_dir() and p.name.isdigit()):
        for arq in sorted(pasta.glob("[A-Z][A-Z].json")):
            for e in ler_uma_vez(arq):
                chave = (int(pasta.name), str(e["sequencial"]))
                cargo_tse[chave] = e["cargo"]
                nascimento[chave] = e.get("nascimento")
    unidos = {r_ for grupo in (ler(bruto / "tse" / "mesma_pessoa.json", {}) or {}).get("grupos", []) for r_ in grupo}
    donos = defaultdict(set)
    for p in pessoas:
        fontes = p.get("fontes", {})
        registros_dela = [(ano, str(seq)) for ano, seq, *_ in fontes.get("tse", [])]
        mais_recentes = set()   # unida pelo título de eleitor: vale o nascimento da eleição mais recente
        if any(f"{ano}:{seq}" in unidos for ano, seq in registros_dela):
            com_data = [c for c in registros_dela if nascimento.get(c)]
            ultimo = max((ano for ano, _ in com_data), default=None)
            mais_recentes = {nascimento[c] for c in com_data if c[0] == ultimo}
        for ano, seq, cargo, _ in fontes.get("tse", []):
            chave = (ano, str(seq))
            do_tse[chave].add(p["id"])
            r.contar("núcleo: cargo e nascimento do TSE")
            if chave in cargo_tse and cargo != cargo_tse[chave]:
                r.problema("núcleo: cargo e nascimento do TSE", "alterado", f"{p['id']} {chave}: cargo {cargo_tse[chave]!r} virou {cargo!r}")
            if nascimento.get(chave) and p.get("nascimento") not in (mais_recentes or {nascimento[chave]}):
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


# --- Comparação de registros ----------------------------------------------------------------------

def curto(v) -> str:
    return repr(v)[:120]


def igual(r: Relatorio, verificacao: str, onde: str, esperado, achado):
    """Acusa o campo diferente. Não conta: quem chama conta o registro."""
    if esperado != achado:
        r.problema(verificacao, "alterado", f"{onde}: bruto {curto(esperado)}, site {curto(achado)}")


def registros(r: Relatorio, verificacao: str, onde: str, bruto: dict, site: list, chave: str = "id"):
    """`bruto`: {id: {campo: valor esperado}}; `site`: lista de registros. Acusa o que falta, sobra, repete ou mudou."""
    r.conjunto(verificacao, onde, bruto, [x[chave] for x in site])
    for x in site:
        for campo, v in bruto.get(x[chave], {}).items():
            igual(r, verificacao, f"{onde} {x[chave]} {campo}", v, x.get(campo))


def juntar_arquivos(pasta: Path, padrao: str, chave: str) -> dict:
    saida = {}
    for arq in sorted(pasta.glob(padrao)):
        saida.update((ler(arq, {}) or {}).get(chave, {}))
    return saida


def arquivos_tse(bruto: Path):
    """(ano, UF, eleitos) de dados/tse/<ano>/<UF>.json."""
    for pasta in sorted(p for p in (bruto / "tse").glob("[0-9]*") if p.is_dir() and p.name.isdigit()):
        for arq in sorted(pasta.glob("[A-Z][A-Z].json")):
            yield int(pasta.name), arq.stem, ler_uma_vez(arq)


def resumos_tse(bruto: Path):
    lidos = {}

    def ler_resumo(pasta: str, ano: int, uf: str) -> dict:
        if (pasta, ano, uf) not in lidos:
            lidos[(pasta, ano, uf)] = ler(bruto / "tse" / pasta / str(ano) / f"{uf}.json", {}) or {}
        return lidos[(pasta, ano, uf)]
    return ler_resumo


def uf_do_tse(e: dict) -> str:
    return "BR" if e["uf"] in ("BR", "BRASIL") else e["uf"]


def pessoas_do_tse(site: Path) -> dict:
    return {(ano, str(seq)): p["id"] for p in ler_uma_vez(site / "nucleo" / "pessoas.json") or []
            for ano, seq, *_ in p.get("fontes", {}).get("tse", [])}


def donos_das_casas(site: Path) -> dict:
    """{(casa, id na Casa; "UF:id" nas Assembleias): pessoa}."""
    donos = {}
    for p in ler_uma_vez(site / "nucleo" / "pessoas.json") or []:
        f = p.get("fontes", {})
        donos.update({(casa, str(f[casa])): p["id"] for casa in ("camara", "senado") if f.get(casa)})
        donos.update({("estadual", f"{uf}:{i}"): p["id"] for uf, i in f.get("estadual", [])})
    return donos


def votos_somados(e: dict):
    return sum(v.get("votos") or 0 for v in e.get("votos") or [])


# --- Fichas do TSE e dos senadores ----------------------------------------------------------------

def conferir_fichas_tse(r: Relatorio, bruto: Path, site: Path):
    resumo = resumos_tse(bruto)
    pessoas = pessoas_do_tse(site)
    custos, bens, todos = defaultdict(list), defaultdict(dict), {}
    esperadas = {}                                 # (arquivo, sequencial) -> (ano, registro)

    def contas_cruas(ano, e):
        return resumo("contas", ano, e["uf"]).get(e.get("sequencialChapa") or e["sequencial"])

    for ano, _, eleitos in arquivos_tse(bruto):
        for e in eleitos:
            todos[(ano, str(e["sequencial"]))] = e
            c = contas_cruas(ano, e)
            if not e["cargo"].startswith("VICE-") and e.get("situacao") == "eleito" and c and c.get("receitas") and votos_somados(e) > 0:
                custo = c["receitas"] / votos_somados(e)
                custos[(ano, e["cargo"])].append(custo)
                custos[(ano, e["cargo"], e.get("partido"))].append(custo)
            if e.get("totalBens") is not None and e.get("nascimento"):
                bens[(chave_nome(e.get("nome"), None), e["nascimento"])].setdefault(ano, [e["cargo"], e["totalBens"]])
            if ano == gerar_politicos.ELEICAO_NOVA or e["cargo"] in gerar_politicos.MANDATO_ATUAL.get(ano, ()):
                local = e["unidadeEleitoral"] if e["cargo"] in gerar_politicos.MUNICIPAIS else uf_do_tse(e)
                chave = (f"t/{ano}/{local}", str(e["sequencial"]))
                if chave in esperadas:
                    r.problema("tse: fichas", "perdido", f"{chave}: dois registros com o mesmo sequencial, só um tem ficha")
                esperadas[chave] = (ano, e)
            else:
                r.excluir("tse: eleito sem ficha própria (cargo que vem da Câmara e do Senado, ou mandato encerrado)")
    medianas = {k: (statistics.median(v), len(v)) for k, v in custos.items() if len(v) >= gerar_politicos.MIN_COMPARACAO}

    def contas_esperadas(ano, e):
        c = contas_cruas(ano, e)
        if not c or not c.get("receitas") or votos_somados(e) <= 0:
            return c
        extra = {"valor": round(c["receitas"] / votos_somados(e), 2)}
        for nome, chave in (("cargo", (ano, e["cargo"])), ("partido", (ano, e["cargo"], e.get("partido")))):
            if chave in medianas and not e["cargo"].startswith("VICE-"):
                extra[nome] = {"mediana": round(medianas[chave][0], 2), "n": medianas[chave][1]}
        return {**c, "custoVoto": extra}

    arquivos = {a.relative_to(site / "p").with_suffix("").as_posix(): ler_uma_vez(a) for a in (site / "p" / "t").rglob("*.json")}
    no_site = {(nome, seq): f for nome, mapa in arquivos.items() for seq, f in mapa.items() if seq != gerar_politicos.COMUNS}
    r.conjunto("tse: fichas", "p/t/", esperadas, no_site)
    r.contar("tse: contas, custo do voto e patrimônio", 0)
    comuns = defaultdict(lambda: defaultdict(dict))
    for chave, (ano, e) in esperadas.items():
        local = f"{e['cargo']}|{e['unidadeEleitoral']}"
        for grupo, k in (("disputa", f"{e['cargo'].replace('VICE-', '')}|{e['unidadeEleitoral']}"), ("partidos", local), ("coligacoes", local)):
            if k in resumo(grupo, ano, e["uf"]):
                comuns[chave[0]][grupo][k] = resumo(grupo, ano, e["uf"])[k]
        f = no_site.get(chave)
        if f is None:
            continue
        onde = f"{chave[0]} {chave[1]}"
        novos = {"cargoTse": e["cargo"], "ano": ano, "fonte": "tse", "estado": e["situacao"] if ano == gerar_politicos.ELEICAO_NOVA else "atual",
                 "pessoa": pessoas.get((ano, chave[1])), "secoes": resumo("secoes", ano, e["uf"]).get(e.get("sequencialChapa") or e["sequencial"])}
        novos["inicioMandato"], novos["fimMandato"] = gerar_politicos.MANDATOS.get(ano, {}).get(e["cargo"], (None, None))
        for campo, v in {**{k: v for k, v in e.items() if k != "cargo"}, **novos}.items():
            igual(r, "tse: fichas", f"{onde} {campo}", v, f.get(campo))
        r.contar("tse: contas, custo do voto e patrimônio")
        igual(r, "tse: contas, custo do voto e patrimônio", f"{onde} contas", contas_esperadas(ano, e), f.get("contas"))
        anos = bens.get((chave_nome(e.get("nome"), None), e.get("nascimento")), {})
        igual(r, "tse: contas, custo do voto e patrimônio", f"{onde} patrimonio",
              [[a, *anos[a]] for a in sorted(anos)] if len(anos) > 1 else None, f.get("patrimonio"))
    r.contar("tse: disputa, partidos e coligações das fichas", len(arquivos))
    for nome, mapa in arquivos.items():
        igual(r, "tse: disputa, partidos e coligações das fichas", nome, {g: dict(v) for g, v in comuns.get(nome, {}).items()},
              mapa.get(gerar_politicos.COMUNS, {}))

    indice = {a.stem: ler(a) for a in (site / "indice").glob("[A-Z][A-Z].json")}
    do_tse = [(uf, x) for uf, lista in indice.items() for x in lista
              if str(x.get("arquivoFicha", "")).startswith("t/") and not (uf == "BR" and x.get("uf"))]   # em BR, quem tem `uf` é cópia
    r.conjunto("tse: índice de políticos", "indice/", [(uf_do_tse(e), c[0], c[1]) for c, (_, e) in esperadas.items()],
               [(uf, x["arquivoFicha"], str(x["id"])) for uf, x in do_tse])
    for uf, x in do_tse:
        achado = esperadas.get((x["arquivoFicha"], str(x["id"])))
        if achado:
            e = achado[1]
            for campo, v in (("nome", e.get("urna")), ("partido", e.get("partido")), ("municipio", e.get("municipio")),
                             ("totalBens", e.get("totalBens") or None), ("foto", e.get("foto"))):
                igual(r, "tse: índice de políticos", f"{uf} {x['id']} {campo}", v, x.get(campo))

    # senadores em p/senado.json e o bloco "como foi eleito" de deputados federais e senadores
    senado = ler(site / "p" / "senado.json", {}) or {}
    senadores = {str(s["id"]): s for s in ler(bruto / "senado.json", []) or []}
    r.conjunto("tse: fichas dos senadores", "p/senado.json", senadores, senado)
    for sid, s in senadores.items():
        for campo, v in s.items():
            if campo != "cargo" and sid in senado:
                igual(r, "tse: fichas dos senadores", f"{sid} {campo}", v, senado[sid].get(campo))
    blocos = [(f"senado {i}", f.get("eleicao")) for i, f in senado.items()]
    blocos += [(f"deputado {a.stem}", (ler(a) or {}).get("eleicao")) for a in (site / "deputado").glob("*.json")]
    r.contar("tse: eleição de deputados e senadores", 0)
    for onde, b in blocos:
        if not b:
            continue
        r.contar("tse: eleição de deputados e senadores")
        e = todos.get((b.get("ano"), str(b.get("sequencial"))))
        if not e:
            r.problema("tse: eleição de deputados e senadores", "inventado", f"{onde}: {b.get('ano')} {b.get('sequencial')} não está no TSE")
            continue
        for campo, v in (*((c, e.get(c)) for c in ("eleicao", "unidadeEleitoral", "uf", "resultado", "votos", "titular")),
                         ("cargoTse", e["cargo"]), ("contas", contas_esperadas(b["ano"], e))):
            igual(r, "tse: eleição de deputados e senadores", f"{onde} {campo}", v, b.get(campo))


# --- Candidaturas e disputas ----------------------------------------------------------------------

def conferir_candidaturas(r: Relatorio, bruto: Path, site: Path):
    resumo = resumos_tse(bruto)
    pessoas = pessoas_do_tse(site)
    esperadas, disputas, lidas = {}, defaultdict(dict), set()
    for ano, uf, eleitos in arquivos_tse(bruto):
        lidas.add((ano, uf))
        disputa, partidos, aliancas = (resumo(p, ano, uf) for p in ("disputa", "partidos", "coligacoes"))
        for chave in sorted(set(disputa) | set(partidos) | set(aliancas), key=lambda c: (c.startswith("VICE-"), c)):
            cargo, local = chave.split("|")
            base = cargo.replace("VICE-", "")
            did = nucleo_candidaturas.id_disputa(ano, base, local)
            if cargo != base and did in disputas[ano]:
                continue
            chave = f"{base}|{local}"
            d = {"cargo": base, "local": local, "uf": uf}
            if chave in disputa:
                d.update(vagas=disputa[chave].get("vagas"), turnos=disputa[chave].get("turnos"))
            if chave in partidos:
                somas = {}
                for sigla, (legenda, nominais, federacao) in partidos[chave]["partidos"].items():
                    fed = nucleo_identidades.federacao_de(federacao)
                    s = somas.setdefault(partido_id(sigla) or sigla, [0, 0, *([nucleo_identidades.federacao_id(fed)] if fed else [])])
                    s[0] += legenda
                    s[1] += nominais
                d.update(totalVotosPartidos=partidos[chave]["totalVotos"], partidos=somas)
            if chave in aliancas:
                a = aliancas[chave]
                d["coligacoes"] = [{"tipo": t, "nome": n or None, "composicao": c, "situacao": s,
                                    "comEleitos": sorted(partido_id(p) or p for p, j in a["coligacaoDoPartido"].items() if j == i)}
                                   for i, (t, n, c, s) in enumerate(a["coligacoes"])]
            disputas[ano][did] = d
        for e in eleitos:
            seq = str(e["sequencial"])
            vice = e["cargo"].startswith("VICE-")
            c = None if vice else resumo("contas", ano, uf).get(e.get("sequencialChapa") or e["sequencial"])
            fed = nucleo_identidades.federacao_de(e.get("federacao"))
            x = {"eleicao": ano, "pessoa": pessoas.get((ano, seq)), "cargo": e["cargo"], "uf": uf_do_tse(e),
                 "local": e["unidadeEleitoral"] if e["unidadeEleitoral"] != e["uf"] else None,
                 "partido": partido_id(e.get("partido")),
                 "federacao": nucleo_identidades.federacao_id(fed) if fed else None, "numero": e.get("numero"), "resultado": e.get("resultado"),
                 "situacao": e.get("situacao") if e.get("situacao") != "eleito" else None, "votos": votos_somados(e) or None,
                 "percentual": e["votos"][-1].get("percentual") if e.get("votos") else None, "bens": e.get("totalBens") or None,
                 "chapa": ids.gerar_id("can", f"tse:{ano}", e["sequencialChapa"]) if vice and e.get("sequencialChapa") else None,
                 "receitas": None, "despesas": None, "origens": None, "custoVoto": None}
            if c:
                x.update(receitas=c["receitas"], despesas=c.get("despesasPagas"),
                         origens={nucleo_candidaturas.ORIGENS.get(o) or re.sub(r"[^a-z0-9]+", "_", nucleo_identidades.sem_acento(o).lower()).strip("_"): v
                                  for o, v in c["origensReceita"]} or None,
                         custoVoto=round(c["receitas"] / votos_somados(e), 2) if c["receitas"] and votos_somados(e) > 0 else None)
            if (ano, seq) in esperadas:
                r.problema("candidaturas: uma por registro do TSE", "perdido", f"{ano} {seq}: sequencial repetido no TSE")
            esperadas[(ano, seq)] = x

    no_site = [c for a in sorted((site / "nucleo" / "candidaturas").glob("*.json")) for c in ler(a, [])]
    r.conjunto("candidaturas: uma por registro do TSE", "nucleo/candidaturas", esperadas, [(c["eleicao"], str(c["sequencial"])) for c in no_site])
    r.contar("candidaturas: conteúdo", 0)
    for c in no_site:
        x = esperadas.get((c["eleicao"], str(c["sequencial"])))
        if x is None:
            continue
        r.contar("candidaturas: conteúdo")
        onde = f"{c['eleicao']} {c['sequencial']}"
        igual(r, "candidaturas: conteúdo", f"{onde} id", ids.gerar_id("can", f"tse:{c['eleicao']}", c["sequencial"]), c["id"])
        for campo, v in x.items():
            igual(r, "candidaturas: conteúdo", f"{onde} {campo}", v, c.get(campo))

    achadas = {int(a.stem): ler(a, {}) for a in (site / "nucleo" / "disputas").glob("*.json")}
    r.conjunto("disputas: todas e só as do TSE", "nucleo/disputas",
               [(a, i) for a, m in disputas.items() for i in m], [(a, i) for a, m in achadas.items() for i in m])
    r.contar("disputas: vagas, votos por partido e coligações", 0)
    for ano, mapa in disputas.items():
        for did, d in mapa.items():
            s = achadas.get(ano, {}).get(did)
            if s is None:
                continue
            r.contar("disputas: vagas, votos por partido e coligações")
            for campo in sorted(set(d) | set(s)):
                igual(r, "disputas: vagas, votos por partido e coligações", f"{ano} {d['cargo']}|{d['local']} {campo}", d.get(campo), s.get(campo))
    sem_eleito = sum(1 for pasta in ("disputa", "partidos", "coligacoes") for a in (bruto / "tse" / pasta).glob("[0-9]*/[A-Z][A-Z].json")
                     if (int(a.parent.name), a.stem) not in lidas)
    if sem_eleito:
        r.excluir("disputas: arquivo do TSE de ano e UF sem lista de eleitos", n=sem_eleito)


# --- Mandatos e vereadores ------------------------------------------------------------------------

def conferir_mandatos(r: Relatorio, bruto: Path, site: Path):
    mandatos = ler_uma_vez(site / "nucleo" / "mandatos.json") or []
    do_tse = pessoas_do_tse(site)
    hoje = date.today().isoformat()

    esperados = defaultdict(list)                  # (pessoa, cargo, início, UF, município) -> registros do TSE
    for ano, _, eleitos in arquivos_tse(bruto):
        for e in eleitos:
            ini, fim = gerar_politicos.MANDATOS.get(ano, {}).get(e["cargo"], (None, None))
            pessoa = do_tse.get((ano, str(e["sequencial"])))
            if e.get("situacao") != "eleito" or not ini or not pessoa:
                r.excluir("mandatos: registro do TSE sem mandato (não eleito, sem período do cargo ou sem pessoa)")
                continue
            municipio = e["unidadeEleitoral"] if e["cargo"] in gerar_politicos.MUNICIPAIS else None
            esperados[(pessoa, e["cargo"], ini, uf_do_tse(e), municipio)].append((ano, fim, e))

    def chave_de(m):
        return (m["pessoa"], m["cargo"], m["inicio"], m["uf"], m.get("municipio"))

    r.conjunto("mandatos: um por eleito do TSE", "mandatos.json", esperados, [chave_de(m) for m in mandatos if m.get("eleicao")])
    for m in mandatos:
        dele = esperados.get(chave_de(m)) if m.get("eleicao") else None
        if not dele:
            continue
        if len(dele) > 1:
            r.excluir("mandatos: eleito repetido no TSE (um mandato só)", n=len(dele) - 1)
        ano, fim, e = next((x for x in dele if str(x[2]["sequencial"]) == str(m.get("fontes", {}).get("tse"))), dele[0])
        onde = f"{m['id']} {m['cargo']} {m['uf']}"
        for campo, v, s in (("eleicao", ano, m["eleicao"]), ("fim", fim, m.get("fim")),
                            ("fontes.tse", str(e["sequencial"]), str(m.get("fontes", {}).get("tse"))),
                            ("partidoEleicao", partido_id(e.get("partido")), m.get("partidoEleicao"))):
            igual(r, "mandatos: um por eleito do TSE", f"{onde} {campo}", v, s)

    r.contar("mandatos: status coerente com o período", len(mandatos))
    for m in mandatos:
        s, ini, fim = m.get("status"), m["inicio"], m.get("fim") or "9999"
        if s not in ("atual", "fora_de_exercicio", "futuro", "encerrado") or (s == "encerrado" and fim > hoje) or (s == "atual" and ini > hoje):
            r.problema("mandatos: status coerente com o período", "alterado", f"{m['id']}: {s} de {ini} a {m.get('fim')}")

    # quem está em exercício: a lista da Casa tem de aparecer num mandato da mesma pessoa
    donos = donos_das_casas(site)
    listas = [("camara", str(i)) for i in ler(bruto / "deputados.json", []) or [] if (bruto / "deputados" / f"{i}.json").exists()]
    listas += [("senado", str(s["id"])) for s in ler(bruto / "senado.json", []) or []]
    for pasta in sorted(p for p in (bruto / "estaduais").glob("*") if p.is_dir()):
        listas += [("estadual", f"{pasta.name}:{d['id']}") for d in (ler(pasta / "deputados.json", {}) or {}).get("deputados", [])]
    casas = ("camara", "senado", "estadual")
    citados = [(c, str(m["fontes"][c]), m["pessoa"]) for m in mandatos for c in casas if c in m.get("fontes", {})]
    # a mesma pessoa em dois registros de uma Casa (dois ids na Assembleia) tem um mandato só, que cita um deles
    cobertas = {(c, p) for c, _, p in citados}
    r.contar("mandatos: quem está em exercício", len(listas))
    for chave in listas:
        if chave in donos and (chave[0], donos[chave]) not in cobertas:
            r.problema("mandatos: quem está em exercício", "perdido", f"{chave}: {donos[chave]} sem mandato com essa fonte")
    na_lista = set(listas)
    for casa, ident, pessoa in citados:
        if (casa, ident) not in na_lista:
            r.problema("mandatos: quem está em exercício", "inventado", f"{casa} {ident} não está na lista da Casa")
        elif donos.get((casa, ident)) != pessoa:
            r.problema("mandatos: quem está em exercício", "ligacao", f"{casa} {ident}: mandato de {pessoa}, registro de {donos.get((casa, ident))}")
    r.contar("mandatos: sem eleição só com fonte de exercício", 0)
    for m in mandatos:
        if m.get("eleicao"):
            continue
        r.contar("mandatos: sem eleição só com fonte de exercício")
        if not set(m.get("fontes", {})) & {*casas, "planalto", "vereador_pe", "vereador_pb", "vereador_sapl"}:
            r.problema("mandatos: sem eleição só com fonte de exercício", "inventado", f"{m['id']} {m['cargo']} {m['uf']}")

    conferir_vereadores(r, bruto, site, mandatos, hoje)


def conferir_vereadores(r: Relatorio, bruto: Path, site: Path, mandatos: list, hoje: str):
    """Folha do TCE (PE, PB) e SAPL (demais UFs) -> mandatos de vereador e o link da Câmara na ficha."""
    ligacoes = ler(site / "nucleo" / "ligacoes.json", {}) or {}
    ambiguos = {(a["fonte"], a.get("uf"), a["id"].split("|", 1)[1]) for a in ligacoes.get("ambiguos", [])
                if str(a.get("fonte")).startswith("vereador_")}
    sem_codigo = {(uf, m) for uf, lista in ligacoes.get("municipiosSemCodigo", {}).items() for m in lista}
    inicio = gerar_politicos.MANDATOS[2024]["VEREADOR"][0]
    brutos = {}                                    # (fonte, "unidade|matrícula|ingresso") -> (UF, item)
    for uf, fonte, lista in nucleo_identidades.itens_vereadores(bruto):
        for it in lista:
            brutos[(fonte, f"{it['unidade']}|{it['matricula']}|{it['ingresso'] or ''}")] = (uf, it)
    citadas = {(f, c): m for m in mandatos for f, c in m.get("fontes", {}).items() if f.startswith("vereador_")}
    r.contar("vereadores: mandatos vêm da folha do TCE ou do SAPL", len(citadas))
    for (fonte, chave), m in citadas.items():
        if (fonte, chave) not in brutos:
            r.problema("vereadores: mandatos vêm da folha do TCE ou do SAPL", "inventado", f"{fonte} {chave}")
            continue
        uf, it = brutos[(fonte, chave)]
        igual(r, "vereadores: mandatos vêm da folha do TCE ou do SAPL", f"{chave} uf", uf, m["uf"])
        if not m.get("eleicao"):
            igual(r, "vereadores: mandatos vêm da folha do TCE ou do SAPL", f"{chave} inicio", max(it["ingresso"] or inicio, inicio), m["inicio"])
    def quem(fonte, uf, it):
        return {(fonte, uf, it["municipio"], nucleo_identidades.norm_nome(n)) for n in (it["nome"], it.get("urna")) if n}

    # outra matrícula ou outro período de quem já tem a folha citada num mandato do município
    cobertos = set().union(*(quem(f, *brutos[(f, c)]) for f, c in citadas if (f, c) in brutos))
    r.contar("vereadores: todos num mandato ou com motivo", len(brutos))
    for (fonte, chave), (uf, it) in brutos.items():
        if (fonte, chave) in citadas:
            continue
        if quem(fonte, uf, it) & cobertos:
            r.excluir("vereadores: outro registro ou período da mesma pessoa no mesmo mandato")
        elif (uf, it["municipio"]) in sem_codigo:
            r.excluir("vereadores: município sem código no TSE")
        elif (fonte, uf, nucleo_identidades.norm_nome(it["nome"])) in ambiguos:
            r.excluir("vereadores: nome ambíguo no município")
        elif it.get("afastamento") and it["afastamento"] < hoje:
            r.excluir("vereadores: eleito já afastado (o mandato do TSE não cita a folha)")
        else:
            r.problema("vereadores: todos num mandato ou com motivo", "perdido", f"{uf} {fonte} {it['municipio']}: {it['nome']} ({chave})")

    camara_de = {}
    for m in sorted(mandatos, key=lambda m: m["inicio"]):
        if url := m.get("fontes", {}).get("vereador_sapl"):
            camara_de[m["pessoa"]] = url.split("|")[0]
    r.contar("vereadores: Câmara na ficha", 0)
    for arq in (site / "p" / "t" / "2024").glob("*.json"):
        for seq, f in ler_uma_vez(arq).items():
            if seq != gerar_politicos.COMUNS and f.get("cargoTse") == "VEREADOR":
                esperado = camara_de.get(f.get("pessoa"))
                if esperado or f.get("camara"):
                    r.contar("vereadores: Câmara na ficha")
                    igual(r, "vereadores: Câmara na ficha", f"{arq.stem} {seq}", esperado, f.get("camara"))


# --- Ministros e tribunais ------------------------------------------------------------------------

def conferir_ministros(r: Relatorio, bruto: Path, site: Path):
    pastas = {a.stem: ler(a) for a in (site / "ministerio").glob("*.json")}
    fichas = {a.stem: ler(a) for a in (site / "ministro").glob("*.json")}

    esperados, nomes_autores = defaultdict(dict), {}
    for casa in ("camara", "senado"):
        for arq in sorted((bruto / "ministros").glob(f"{casa}_*.json")):
            for rid, it in (ler(arq, {}) or {}).get("itens", {}).items():
                citadas = regras_ministerios.pastas_do_texto(it["ementa"])
                if casa == "camara":
                    nomes_autores.update({str(a[0]): a[1] for a in it.get("autores", [])})
                if not citadas:
                    r.excluir("ministros: requerimento sem pasta na ementa")
                    continue
                campos = gerar_ministros.CAMPOS_CAMARA if casa == "camara" else gerar_ministros.CAMPOS_SENADO
                x = {"fonte": casa, "idFonte": str(rid), "data": it.get("dataApresentacao"),
                     **{c: it[c] for c in campos if it.get(c) not in (None, "")}}
                if casa == "camara":
                    x["autores"] = [str(a[0]) for a in it.get("autores", [])]
                    informacao = it["tipo"] == "RIC"
                else:
                    informacao = it.get("tipoConteudo") == "Informações"
                esperados[citadas[0]][f"{casa}-{rid}"] = (x, informacao)
    r.contar("ministros: requerimentos", 0)
    r.conjunto("ministros: requerimentos", "pastas", [(p, i) for p, m in esperados.items() for i in m],
               [(p, q["id"]) for p, d in pastas.items() for q in d["requerimentos"]])
    for pasta, d in pastas.items():
        for q in d["requerimentos"]:
            if q["id"] in esperados.get(pasta, {}):
                x, informacao = esperados[pasta][q["id"]]
                for campo, v in x.items():
                    igual(r, "ministros: requerimentos", f"{q['id']} {campo}", v, q.get(campo))
                igual(r, "ministros: requerimentos", f"{q['id']} natureza é de informação", informacao, q.get("natureza") == "informacao")

    resumo = {x["pasta"]: x for x in ler(site / "ministerios.json", []) or []}
    r.conjunto("ministros: totais por pasta", "ministerios.json", pastas, resumo)
    for pasta, x in resumo.items():
        meus = esperados.get(pasta, {}).values()
        for campo, v in (("total", len(meus)), ("informacao", sum(i for _, i in meus)),
                         ("convocacao", sum(not i for _, i in meus)), ("respondidos", sum(1 for q, _ in meus if q.get("resposta")))):
            igual(r, "ministros: totais por pasta", f"{pasta} {campo}", v, x.get(campo))
    com_ficha = {str(i) for i in ler(bruto / "deputados.json", []) or []}
    fora = ler(site / "ministros_autores.json", {}) or {}
    r.conjunto("ministros: autores de fora da lista", "ministros_autores.json",
               {a: n for a, n in nomes_autores.items() if a not in com_ficha}.items(), fora.items())

    planalto = ler(bruto / "ministros" / "planalto.json", {}) or {}
    cargos = {}
    for x in [*planalto.get("atuais", []), *planalto.get("anteriores", [])]:
        pasta = regras_ministerios.pasta_do_cargo(x["cargo"])
        if pasta and nucleo_identidades.norm_nome(x["nome"]):
            cargos[(pasta, x["nome"].strip())] = {"cargo": x["cargo"], "fim": x.get("vistoAte"), "atual": not x.get("vistoAte")}
        else:
            r.excluir("ministros: cargo da lista do Planalto sem pasta")
    nas_pastas = [(p, c) for p, d in pastas.items() for c in d["ministros"]]
    r.conjunto("ministros: lista do Planalto", "pastas", cargos, [(p, c["nome"]) for p, c in nas_pastas])
    for pasta, c in nas_pastas:
        for campo, v in cargos.get((pasta, c["nome"]), {}).items():
            igual(r, "ministros: lista do Planalto", f"{pasta} {c['nome']} {campo}", v, c.get(campo))
    r.conjunto("ministros: fichas", "ministro/", [(c["pessoa"], p, c["nome"], c["inicio"]) for p, c in nas_pastas],
               [(pid, c["pasta"], c["nome"], c["inicio"]) for pid, f in fichas.items() for c in f["cargos"]])
    atuais = {}
    for pasta, c in sorted(nas_pastas, key=lambda x: x[1]["inicio"], reverse=True):
        if c["atual"]:
            atuais.setdefault(pasta, c["nome"])
    r.conjunto("ministros: índice dos atuais", "indice/MIN.json", atuais.items(),
               [(x["id"], x["nome"]) for x in ler(site / "indice" / "MIN.json", []) or []])

    conferir_viagens(r, bruto, site, fichas)
    conferir_orcamento(r, bruto, pastas)


def conferir_viagens(r: Relatorio, bruto: Path, site: Path, fichas: dict):
    viagens = {v["id"]: {**v, "ano": int(a.stem)} for a in sorted((bruto / "viagens_ministros").glob("[0-9]*.json"))
               for v in (ler(a, {}) or {}).get("itens", [])}
    ligadas = ((ler(site / "nucleo" / "ligacoes.json", {}) or {}).get("ministros") or {}).get("viagens", {})
    blocos = [(pid, c["viagens"]) for pid, f in fichas.items() for c in f["cargos"] if c.get("viagens")]
    r.contar("ministros: viagens", 0)
    r.conjunto("ministros: viagens", "fichas", [(v[0], i) for i, v in ligadas.items() if i in viagens],
               [(pid, v["id"]) for pid, b in blocos for v in b["itens"]])
    for i, v in viagens.items():
        if i not in ligadas:
            r.excluir("ministros: viagem sem ministro ligado", sum(numero(v.get(c)) for c in ("diarias", "passagens", "outros")))
    r.contar("ministros: totais de viagens por ano", 0)
    for pid, b in blocos:
        meus = [viagens[v["id"]] for v in b["itens"] if v["id"] in viagens]
        for v in b["itens"]:
            for campo in gerar_ministros.CAMPOS_VIAGEM:
                if v["id"] in viagens:
                    igual(r, "ministros: viagens", f"{v['id']} {campo}", viagens[v["id"]].get(campo), v.get(campo))
        no_site = {a["ano"]: a for a in b["anos"]}
        r.conjunto("ministros: totais de viagens por ano", pid, {v["ano"] for v in meus}, no_site)
        for ano in {v["ano"] for v in meus} & set(no_site):
            do_ano = [v for v in meus if v["ano"] == ano]
            somas = {c: sum(numero(v.get(c)) for v in do_ano) for c in gerar_ministros.VALORES_VIAGEM}
            somas["total"] = somas["diarias"] + somas["passagens"] + somas["outros"] - somas["devolucao"]
            for campo, v in {**somas, "n": len(do_ano)}.items():
                r.valor("ministros: totais de viagens por ano", f"{pid} {ano} {campo}", v, no_site[ano].get(campo))


def conferir_orcamento(r: Relatorio, bruto: Path, pastas: dict):
    r.contar("ministros: orçamento das pastas", 0)
    orcamento = {}
    for arq in sorted((bruto / "orcamento_ministerios").glob("[0-9]*.json")):
        itens = (ler(arq, {}) or {}).get("itens") or {}
        for pasta, codigo in regras_ministerios.ORGAO_SUPERIOR.items():
            if (itens.get(codigo) or {}).get("orgaos"):
                if pasta in pastas:
                    orcamento[(pasta, arq.stem)] = itens[codigo]["orgaos"]
                else:
                    r.excluir("ministros: orçamento de pasta sem página (sem ministro nem requerimento)")
    anos = {(p, a): v for p, d in pastas.items() for a, v in (d.get("orcamento") or {}).get("anos", {}).items()}
    r.conjunto("ministros: orçamento das pastas", "anos", orcamento, anos)
    for chave in set(orcamento) & set(anos):
        igual(r, "ministros: orçamento das pastas", f"{chave} órgãos", orcamento[chave], anos[chave].get("orgaos"))
        for campo in ("empenhado", "liquidado", "pago"):
            r.valor("ministros: orçamento das pastas", f"{chave} {campo}", sum(numero(o.get(campo)) for o in orcamento[chave]), anos[chave].get(campo))


def conferir_tribunais(r: Relatorio, bruto: Path, site: Path):
    tribunais = (ler(bruto / "tribunais" / "tribunais.json", {}) or {}).get("tribunais", {})
    no_site = {t["sigla"]: t for t in ler(site / "tribunais.json", []) or []}
    r.conjunto("tribunais: cortes", "tribunais.json", tribunais, no_site)
    r.contar("tribunais: ministros", 0)
    r.contar("tribunais: acórdãos por relator", 0)
    por_relator = {"TCU": defaultdict(Counter), "STJ": defaultdict(Counter)}
    for dia, relatores in (ler(bruto / "tribunais" / "relatorias_tcu.json", {}) or {}).get("dias", {}).items():
        for nome, tipos in relatores.items():
            por_relator["TCU"][nome][dia[:4]] += sum(tipos.values())
    for recurso in (ler(bruto / "tribunais" / "relatorias_stj.json", {}) or {}).get("recursos", {}).values():
        for nome, anos in recurso.get("contagem", {}).items():
            por_relator["STJ"][nome].update(anos)

    def mostrados_de(anos):
        return dict(sorted(anos.items(), reverse=True)[:gerar_tribunais.ANOS_MOSTRADOS])

    def palavras(nome):
        return {p for p in re.split(r"[^a-z]+", nucleo_identidades.sem_acento(nome).lower()) if p} - {"de", "da", "do", "das", "dos", "e"}

    for sigla, t in tribunais.items():
        s = no_site.get(sigla)
        if not s:
            continue
        atuais = {m["nome"]: {c: m[c] for c in gerar_tribunais.CAMPOS if m.get(c) and not (c == "posseTexto" and m.get("posse"))}
                  for m in t["atuais"]}
        registros(r, "tribunais: ministros", sigla, atuais, s["ministros"], "nome")
        r.conjunto("tribunais: ministros", f"{sigla} saídas", [(m["nome"], m["vistoAte"]) for m in t.get("anteriores", [])],
                   [(m["nome"], m["vistoAte"]) for m in s["saidas"]])
        fora = {m["nome"]: m for m in s.get("outrosRelatores", [])}
        de_cada = defaultdict(Counter)             # ministro -> acórdãos por ano, somando as grafias dele na fonte
        usados = set()
        for nome, anos in por_relator.get(sigla, {}).items():
            if not any(anos.values()):
                continue
            r.contar("tribunais: acórdãos por relator")
            if nome.title() in fora:
                usados.add(nome.title())
                igual(r, "tribunais: acórdãos por relator", f"{sigla} {nome}", mostrados_de(anos), fora[nome.title()]["relatorias"])
                r.cortar("tribunais: anos de relatoria além dos mostrados", len(anos) - len(mostrados_de(anos)))
                continue
            donos = [m for m in s["ministros"] if palavras(nome) <= palavras(m["nome"])]
            if len(donos) != 1:
                r.problema("tribunais: acórdãos por relator", "perdido", f"{sigla} {nome}: {dict(anos)} sem ministro nem em outros relatores")
                continue
            usados.add(donos[0]["nome"])
            de_cada[donos[0]["nome"]].update(anos)
        for m in s["ministros"]:
            if m["nome"] in de_cada:
                anos = de_cada[m["nome"]]
                igual(r, "tribunais: acórdãos por relator", f"{sigla} {m['nome']}", mostrados_de(anos), m.get("relatorias"))
                r.cortar("tribunais: anos de relatoria além dos mostrados", len(anos) - len(mostrados_de(anos)))
        for m in [*s["ministros"], *fora.values()]:
            if m.get("relatorias") and m["nome"] not in usados:
                r.problema("tribunais: acórdãos por relator", "inventado", f"{sigla} {m['nome']}: {m['relatorias']}")


# --- Doadores, empresas e cortes dos fornecedores -------------------------------------------------

def despesas_do_ano(bruto: Path, ano: int):
    """(casa, UF, id do político, valor, fornecedor, documento, data) das cotas e verbas do ano."""
    for did in ler(bruto / "deputados.json", []) or []:
        d = ler(bruto / "deputados" / f"{did}.json") or {}
        if d.get("despesas", {}).get("ano") == ano:
            for i in d["despesas"]["itens"]:
                yield "camara", d["uf"], str(did), numero(i.get("valor")), i.get("fornecedor"), i.get("cnpj"), i.get("data")
    ceaps = ler(bruto / "senado_ceaps.json", {}) or {}
    if ceaps.get("ano") == ano:
        ufs = {str(s["id"]): s.get("uf") for s in ler(bruto / "senado.json", []) or []}
        for sid, itens in ceaps["itens"].items():
            for i in itens:
                yield "senado", ufs.get(sid), sid, numero(i.get("valor")), i.get("fornecedor"), i.get("cnpj"), i.get("data")
    for pasta in sorted(p for p in (bruto / "estaduais").glob("*") if p.is_dir()):
        for i in (ler(pasta / f"verbas_{ano}.json", {}) or {}).get("itens", []):
            if isinstance(i.get("valor"), (int, float)):
                yield "estadual", pasta.name, str(i.get("idDeputado")), i["valor"], i.get("fornecedor"), i.get("cnpj"), i.get("data")


def fornecedores_do_bruto(bruto: Path, ano: int) -> dict:
    """{id do fornecedor: {total, notas, politicos: {(casa, UF, id): valor}, nomes, datas}}."""
    linhas = [(x, nucleo_fornecedores.documento(x[5]), nucleo_fornecedores.nome_chave(x[4])) for x in despesas_do_ano(bruto, ano)]

    def raiz(doc):
        return (doc[0], doc[1][:8] if doc[0] == "cnpj" else doc[1])

    do_nome = defaultdict(set)
    for _, doc, nome in linhas:
        if doc and nome:
            do_nome[nome].add(raiz(doc))
    saida = {}
    for (casa, uf, did, valor, nome, original, data), doc, chave in linhas:
        ident = raiz(doc) if doc else None
        if not ident and not re.sub(r"\D", "", str(original or "")) and len(do_nome.get(chave, ())) == 1:
            ident = next(iter(do_nome[chave]))
        if ident:
            fid = f"for_{ident[1]}" if ident[0] == "cnpj" else ids.gerar_id("for_pf", "cpf", ident[1])
        elif chave:
            fid = ids.gerar_id("for_n", "nome", chave)
        else:
            continue
        f = saida.setdefault(fid, {"total": 0.0, "notas": 0, "politicos": defaultdict(float), "nomes": set(), "datas": []})
        f["total"] += valor
        f["notas"] += 1
        f["politicos"][(casa, uf, did)] += valor
        f["nomes"].add(" ".join((nome or "").split()))
        if data:
            f["datas"].append(data)
    return saida


def conferir_cadastro_de_fornecedores(r: Relatorio, ranking: dict, do_bruto: dict, entidades: dict):
    r.contar("fornecedores: cada um do ranking", 0)
    r.conjunto("fornecedores: cadastro", "nucleo/fornecedores.json", do_bruto, entidades)
    for f in ranking.get("fornecedores", []):
        x = do_bruto.get(f["id"])
        if not x:
            continue
        r.valor("fornecedores: cada um do ranking", f"{f['id']} total", x["total"], f["total"])
        igual(r, "fornecedores: cada um do ranking", f"{f['id']} notas", x["notas"], f["notas"])
        igual(r, "fornecedores: cada um do ranking", f"{f['id']} politicos", len(x["politicos"]), f["politicos"])
        maiores = sorted(x["politicos"].values(), reverse=True)[:nucleo_fornecedores.POLITICOS_POR_FORNECEDOR]
        igual(r, "fornecedores: cada um do ranking", f"{f['id']} maiores políticos", [round(v, 2) for v in maiores],
              [m["valor"] for m in f["maioresPoliticos"]])
        r.cortar("fornecedores: políticos além dos maiores de cada um", len(x["politicos"]) - len(f["maioresPoliticos"]))
    for fid, e in entidades.items():
        if fid in do_bruto:
            outras = {n for n in do_bruto[fid]["nomes"] if n and nucleo_fornecedores.nome_chave(n) != nucleo_fornecedores.nome_chave(e.get("nome"))}
            r.cortar("fornecedores: grafias do nome além das guardadas", len(outras) - len(e.get("nomes", [])))


def conferir_doadores(r: Relatorio, bruto: Path, site: Path, do_bruto: dict, entidades: dict, cruzamentos: list):
    por_nome = defaultdict(set)
    empresas_pj = {i for i, e in entidades.items() if e.get("tipo") == "PJ"}
    for i in empresas_pj:
        for n in (entidades[i].get("nome"), *entidades[i].get("nomes", [])):
            if nucleo_fornecedores.nome_chave(n):
                por_nome[nucleo_fornecedores.nome_chave(n)].add(i)
    esperadas, sem_ligacao = [], 0
    for arq in sorted((bruto / "tse" / "contas").glob("[0-9]*/[A-Z][A-Z].json")):
        ano = int(arq.parent.name)
        for sq, c in (ler(arq, {}) or {}).items():
            if "doadoresPJ" in c:
                lista = [("direto", cnpj, nome, origem, valor) for cnpj, nome, origem, valor in c["doadoresPJ"]]
                lista += [("repasse", cnpj, nome, None, valor) for cnpj, nome, valor in c.get("originariosPJ", [])]
            else:
                lista = [("direto", None, nome, origem, valor) for nome, origem, valor in c.get("principaisDoadores", [])
                         if not any(x in origem.lower() for x in ("partido", "outros candidatos", "próprios"))]
                lista += [("repasse", None, nome, None, valor) for nome, valor in c.get("doadoresOriginarios", [])]
            for via, cnpj, nome, origem, valor in lista:
                achados = {f"for_{cnpj[:8]}"} & empresas_pj if cnpj else por_nome.get(nucleo_fornecedores.nome_chave(nome), set())
                if len(achados) == 1:
                    esperadas.append((next(iter(achados)), ano, str(sq), via, origem, valor))
                else:
                    sem_ligacao += 1
    if sem_ligacao:
        r.excluir("doadores: doação de empresa que não é (ou não é uma só) fornecedora", n=sem_ligacao)
    r.contar("doadores: doações", 0)
    r.conjunto("doadores: doações", "doadores_fornecedores.json", esperadas,
               [(c["fornecedor"], d["eleicao"], str(d["sequencial"]), d["via"], d.get("origem"), d["valor"])
                for c in cruzamentos for d in c["doacoes"]])
    r.contar("doadores: pago pelo mesmo político", 0)
    pessoas, donos = pessoas_do_tse(site), donos_das_casas(site)
    for c in cruzamentos:
        recebeu = do_bruto.get(c["fornecedor"], {}).get("politicos", {})
        for d in c["doacoes"]:
            pessoa = pessoas.get((d["eleicao"], str(d["sequencial"])))
            esperado = sorted((casa, did, round(v, 2)) for (casa, uf, did), v in recebeu.items()
                              if pessoa and donos.get((casa, f"{uf}:{did}" if casa == "estadual" else did)) == pessoa)
            r.contar("doadores: pago pelo mesmo político")
            igual(r, "doadores: pago pelo mesmo político", f"{c['fornecedor']} {d['eleicao']} {d['sequencial']}", esperado,
                  sorted((x["casa"], x["id"], x["valor"]) for x in d.get("pagoPeloMesmoPolitico", [])))
            igual(r, "doadores: pago pelo mesmo político", f"{c['fornecedor']} {d['sequencial']} pessoa", pessoa, d.get("pessoa"))


def conferir_empresas(r: Relatorio, bruto: Path, site: Path, do_bruto: dict, mostrados: set):
    arq = ler(site / "nucleo" / "empresas.json", {}) or {}
    receita, partes = {}, {}
    if (bruto / "receita" / "_coleta.json").exists():
        for fid in mostrados:
            raiz = fid[4:]
            if raiz.isdigit():
                if raiz[:2] not in partes:
                    partes[raiz[:2]] = ler(bruto / "receita" / "cnpj" / f"{raiz[:2]}.json", {}) or {}
                if raiz in partes[raiz[:2]]:
                    receita[fid] = partes[raiz[:2]][raiz]
                else:
                    r.excluir("empresas: CNPJ sem dados da Receita na coleta")
    no_site = arq.get("empresas", {})
    r.contar("empresas: dados da Receita", 0)
    r.conjunto("empresas: dados da Receita", "nucleo/empresas.json", receita, no_site)
    for fid in set(receita) & set(no_site):
        datas = do_bruto.get(fid, {}).get("datas")
        primeira = min(datas) if datas else None
        try:
            dias = (date.fromisoformat(primeira) - date.fromisoformat(receita[fid].get("abertura"))).days
        except (TypeError, ValueError):
            dias = None
        x = {**receita[fid], "primeiraNota": primeira, "diasAteNota": dias}
        for campo in sorted(set(x) | set(no_site[fid])):
            igual(r, "empresas: dados da Receita", f"{fid} {campo}", x.get(campo), no_site[fid].get(campo))
    tabelas = ler(bruto / "receita" / "tabelas.json", {}) or {}
    for nome in ("cnae", "natureza", "qualificacao", "municipio"):
        for codigo, descricao in arq.get("tabelas", {}).get(nome, {}).items():
            igual(r, "empresas: dados da Receita", f"tabela {nome} {codigo}", tabelas.get(nome, {}).get(codigo), descricao)


def conferir_doadores_e_empresas(r: Relatorio, bruto: Path, site: Path):
    ranking = ler(site / "fornecedores.json", {}) or {}
    do_bruto = fornecedores_do_bruto(bruto, ranking["ano"]) if ranking.get("ano") else {}
    entidades = {e["id"]: e for e in ler(site / "nucleo" / "fornecedores.json", []) or []}
    cruzamentos = (ler(site / "doadores_fornecedores.json", {}) or {}).get("cruzamentos", [])
    conferir_cadastro_de_fornecedores(r, ranking, do_bruto, entidades)
    conferir_doadores(r, bruto, site, do_bruto, entidades, cruzamentos)
    conferir_empresas(r, bruto, site, do_bruto,
                      {f["id"] for f in ranking.get("fornecedores", [])} | {c["fornecedor"] for c in cruzamentos})


# --- Prefeituras ----------------------------------------------------------------------------------

def materias_enviadas(materias: dict) -> dict:
    """O que o Executivo enviou, como a página mostra: veto vira VET e a ementa perde espaços repetidos."""
    return {i: {"tipo": "VET" if re.search("veto", m["tipoDescricao"], re.I) else m["tipo"], "ementa": " ".join(m["ementa"].split()),
                **{c: m.get(c) for c in ("tipoDescricao", "numero", "ano", "dataApresentacao", "situacao", "linkTexto")}}
            for i, m in materias.items()}


def conferir_prefeituras(r: Relatorio, bruto: Path, site: Path):
    r.contar("prefeituras: matérias do prefeito", 0)
    esperadas = set()
    for uf, (ue, _) in TODAS.items():
        materias = juntar_arquivos(bruto / "municipais" / uf, "prefeitura_[0-9]*.json", "materias")
        if materias:
            esperadas.add(ue)
            registros(r, "prefeituras: matérias do prefeito", uf, materias_enviadas(materias),
                      (ler(site / "prefeitura" / f"{ue}.json", {}) or {}).get("materias", []))
    r.conjunto("prefeituras: arquivos", "prefeitura/", esperadas, [a.stem for a in (site / "prefeitura").glob("*.json")])


# --- Assembleias: órgão, normas, pautas, governo e coautoria --------------------------------------

def itens_do_orgao(r: Relatorio, uf: str, pasta: Path, itens: list) -> dict:
    """{id: campos esperados}. O contrato do PNCP entra sozinho, completa o item do portal que o cita em `pncp` ou é publicação repetida."""
    portal = juntar_arquivos(pasta, "orgao_[0-9]*.json", "itens")
    pncp = juntar_arquivos(pasta, "pncp_[0-9]*.json", "itens")
    completa = {i["pncp"]: i["id"] for i in itens if i.get("pncp")}
    no_site = {x["id"] for x in itens}

    def assinatura(x):
        return (gerar_estaduais.numero_ano(x.get("numero")) or x["idFonte"], x.get("cnpj") or x.get("nomeChave"),
                x.get("valor"), x.get("assinatura"))

    usadas = {assinatura(x) for i, x in pncp.items() if i in completa or i in no_site}
    esperados = {i: dict(x) for i, x in portal.items()}
    for i, x in sorted(pncp.items(), key=lambda kv: kv[1]["idFonte"]):
        if i in completa and completa[i] in esperados:
            alvo = esperados[completa[i]]
            numero_do_portal = alvo.get("numero")
            alvo.update({c: x.get(c) for c in gerar_estaduais.CAMPOS_DO_PNCP})
            alvo["numero"] = numero_do_portal or x.get("numero")
        elif i in no_site or assinatura(x) not in usadas:
            esperados[i] = dict(x)
            usadas.add(assinatura(x))
        else:
            r.excluir(f"{uf} órgão: publicação repetida no PNCP")
    for x in esperados.values():
        x.pop("arquivos", None)
        for c in ("inicio", "fim"):
            if c in x:
                x[c] = data_plausivel(x[c])
    return esperados


def conferir_orgao(r: Relatorio, uf: str, pasta: Path, site: Path) -> dict:
    """Contratos, atas, ranking de fornecedores, licitações e regras da verba. Devolve o resumo esperado para assembleias.json."""
    arq = ler(site / "orgao" / f"{uf}.json", {}) or {}
    itens = arq.get("itens", [])
    esperados = itens_do_orgao(r, uf, pasta, itens)
    r.contar("assembleias: contratos e atas do órgão", 0)
    registros(r, "assembleias: contratos e atas do órgão", uf, esperados, itens)

    grupos = {}                                    # CNPJ ou nome -> [contratos, valor contratado, atas, valor registrado]
    for x in esperados.values():
        chave = x.get("cnpj") or x.get("nomeChave")
        if not chave:
            r.excluir(f"{uf} órgão: contrato sem fornecedor (fica na lista, fora do ranking)")
            continue
        g = grupos.setdefault(chave, [0, 0.0, 0, 0.0])
        i = 2 if x.get("tipo") == "ata_registro" else 0
        g[i] += 1
        g[i + 1] += numero(x.get("valor"))
    no_ranking = arq.get("fornecedores", [])
    r.contar("assembleias: ranking de fornecedores do órgão", 0)
    r.conjunto("assembleias: ranking de fornecedores do órgão", uf,
               [(g[0], round(g[1], 2), g[2], round(g[3], 2)) for g in grupos.values()],
               [(f["contratos"], f["valorContratado"], f["atas"], f["valorRegistrado"]) for f in no_ranking])
    if grupos:
        for campo, i in (("valorContratado", 1), ("valorRegistrado", 3)):
            r.valor("assembleias: ranking de fornecedores do órgão", f"{uf} soma de {campo}", sum(g[i] for g in grupos.values()),
                    sum(f[campo] for f in no_ranking))

    licitacoes = {}
    for a in sorted(pasta.glob("licitacoes_[0-9]*.json")):
        for i, x in (ler(a, {}) or {}).get("itens", {}).items():
            licitacoes[i] = {**{c: v for c, v in x.items() if c != "fonte"}, "data": data_plausivel(x.get("data"))}
    r.contar("assembleias: licitações", 0)
    registros(r, "assembleias: licitações", uf, licitacoes, arq.get("licitacoes", []))

    regras = ler(pasta / "regras_ressarcimento.json")
    r.contar("assembleias: regras da verba", 0)
    if regras:
        urls = [d["url"] for d in regras["documentos"]] if "documentos" in regras else [regras["url"]] if regras.get("url") else []
        r.conjunto("assembleias: regras da verba", uf, urls, [d["url"] for d in (arq.get("regrasRessarcimento") or {}).get("documentos", [])])
    if not arq:
        return {}
    return {"contratos": sum(x.get("tipo") == "contrato" for x in esperados.values()),
            "atas": sum(x.get("tipo") != "contrato" for x in esperados.values()), "fornecedores": len(grupos)}


def conferir_paginas_da_assembleia(r: Relatorio, pasta: Path, site: Path) -> dict:
    """Órgão, normas sem autoria, pautas e mensagens do governo de uma UF. Devolve o resumo esperado para assembleias.json."""
    uf = pasta.name
    resumo = conferir_orgao(r, uf, pasta, site)

    por_ano = [(ler(a, {}) or {}).get("normas", {}) for a in sorted(pasta.glob("leis_[0-9]*.json"))]
    normas = {i: x for m in por_ano for i, x in m.items()}
    r.contar("assembleias: leis", 0)
    registros(r, "assembleias: leis", uf, normas, (ler(site / "leis" / f"{uf}.json", {}) or {}).get("normas", []))

    pautas = juntar_arquivos(pasta, "pautas_[0-9]*.json", "itens")

    def assinatura(i):
        return json.dumps([i.get(c) or None for c in ("data", "titulo", "fonte", "hora", "situacao", "prazoEmendas", "arquivos")],
                          sort_keys=True, ensure_ascii=False)

    publicadas = []
    for i in pautas.values():
        if i["tipo"] not in gerar_estaduais.TIPOS_PAUTA:
            r.excluir(f"{uf} pautas: tipo sem lugar na página")
            continue
        publicadas.append(i)
        if i.get("arquivos"):
            r.cortar("assembleias: projetos listados na pauta que tem arquivo (a página mostra o arquivo)", len(i.get("processos") or []))
    achadas = (ler(site / "pautas" / f"{uf}.json", {}) or {}).get("itens", [])
    r.contar("assembleias: pautas e atas", 0)
    r.conjunto("assembleias: pautas e atas", uf, [assinatura(i) for i in publicadas], [assinatura(i) for i in achadas])
    if publicadas:
        r.valor("assembleias: pautas e atas", f"{uf} projetos listados",
                sum(len(i.get("processos") or []) for i in publicadas if not i.get("arquivos")),
                sum(len(i.get("projetos", [])) for i in achadas))

    governo = juntar_arquivos(pasta, "governo_[0-9]*.json", "materias")
    r.contar("assembleias: mensagens do governo", 0)
    registros(r, "assembleias: mensagens do governo", uf, materias_enviadas(governo),
              (ler(site / "governo" / f"{uf}.json", {}) or {}).get("materias", []))
    return {**resumo, **({"normas": len(normas)} if normas else {}), **({"pautas": len(publicadas)} if publicadas else {})}


def conferir_autoria_e_pautas_estaduais(r: Relatorio, pasta: Path, site: Path):
    """Coautores de cada proposição, pauta recente na proposição e documentos da sessão nas votações."""
    uf = pasta.name
    deputados = {d["id"]: d for d in (ler(pasta / "deputados.json", {}) or {}).get("deputados", [])}
    materias = juntar_arquivos(pasta, "materias_[0-9]*.json", "materias")

    recentes, documentos = defaultdict(set), defaultdict(list)
    for a in sorted(pasta.glob("pautas_[0-9]*.json")):
        env = ler(a, {}) or {}
        corte = ((date.fromisoformat(env["coletadoEm"][:10]) - timedelta(days=gerar_estaduais.DIAS_NA_PAUTA)).isoformat()
                 if env.get("coletadoEm") else None)
        for i in env.get("itens", {}).values():
            if i["tipo"] in gerar_estaduais.ROTULOS_PAUTA and i.get("data"):
                documentos[i["data"]] += [x["url"] for x in i["arquivos"][:2]]
                r.cortar("assembleias: documentos da sessão além de 2 por pauta ou ata", len(i["arquivos"]) - 2)
            for p in i.get("processos") or []:
                if p.get("tipo") and p.get("numero") and p.get("ano"):
                    if corte and i.get("data") and i["data"] >= corte:
                        recentes[(p["tipo"], str(p["numero"]), str(p["ano"]))].add(i["data"])
                    else:
                        r.cortar("assembleias: projeto em pauta antiga ou sem data, fora da ficha da proposição", 1)

    r.contar("assembleias: coautores", 0)
    r.contar("assembleias: pauta na proposição", 0)
    for pid in deputados:
        for p in (ler(site / "estadual" / uf / f"{pid}.json", {}) or {}).get("proposicoes", []):
            m = materias.get(str(p["id"]))
            if not m:
                continue
            nomes = [deputados[o]["nome"] for o in m["idsDeputados"] if o != pid and o in deputados and deputados[o].get("nome")]
            total = max(len(m.get("idsAutores") or []), len(m["idsDeputados"])) if nomes else None
            r.contar("assembleias: coautores")
            igual(r, "assembleias: coautores", f"{uf}/{pid} {p['id']}", (sorted(nomes), total),
                  (sorted(p.get("coautores", [])), p.get("totalAutores")))
            datas = recentes.get((m["tipo"], str(m["numero"]), str(m["ano"])), set())
            if datas or p.get("pautas"):
                r.contar("assembleias: pauta na proposição")
                igual(r, "assembleias: pauta na proposição", f"{uf}/{pid} {p['id']} datas", sorted(datas),
                      sorted({x["data"] for x in p.get("pautas", [])}))

    votacoes = (ler(pasta / "votacoes.json", {}) or {}).get("votacoes", {})
    r.contar("assembleias: documentos nas votações", 0)
    for v in ler(site / f"votacoes_estadual_{uf}.json", []) or []:
        esperado = documentos.get((votacoes.get(str(v["id"])) or {}).get("data"), [])
        if esperado or v.get("documentos"):
            r.contar("assembleias: documentos nas votações")
            igual(r, "assembleias: documentos nas votações", f"{uf} {v['id']}", sorted(esperado), sorted(u for _, u in v.get("documentos", [])))


def conferir_assembleias_paginas(r: Relatorio, bruto: Path, site: Path):
    indice, vistas = {}, set()
    for pasta in sorted(p for p in (bruto / "estaduais").glob("*") if p.is_dir()):
        if not ler(pasta / "deputados.json"):
            r.excluir(f"{pasta.name}: Assembleia sem deputados.json (o gerar.py não a publica)")
            continue
        vistas.add(pasta.name)
        resumo = conferir_paginas_da_assembleia(r, pasta, site)
        if resumo:
            indice[pasta.name] = resumo
        conferir_autoria_e_pautas_estaduais(r, pasta, site)
    achado = {x["uf"]: x for x in ler(site / "assembleias.json", []) or []}
    r.conjunto("assembleias: índice de órgão, leis e pautas", "assembleias.json", indice, achado)
    for uf in set(indice) & set(achado):
        for campo, v in indice[uf].items():
            igual(r, "assembleias: índice de órgão, leis e pautas", f"{uf} {campo}", v, achado[uf].get(campo))
    for pagina in ("orgao", "leis", "pautas", "governo"):
        for arq in (site / pagina).glob("*.json"):
            r.contar("assembleias: páginas só de Assembleia coletada")
            if arq.stem not in vistas:
                r.problema("assembleias: páginas só de Assembleia coletada", "inventado", f"{pagina}/{arq.name}")


# --- Coautoria da Câmara e do Senado --------------------------------------------------------------

def deputados_e_partido_no_dia(bruto: Path):
    """(deputados, função (id, dia) -> partido na data pelo histórico, ou o atual)."""
    deputados = {}
    for did in ler(bruto / "deputados.json", []) or []:
        d = ler(bruto / "deputados" / f"{did}.json")
        if d:
            deputados[str(did)] = d
    ex = ler(bruto / "partidos_ex_deputados.json", {}) or {}
    atuais = {i: d["partido"] for i, d in ex.items() if d.get("partido")}
    atuais.update({i: d["partido"] for i, d in deputados.items() if d.get("partido")})
    historicos = {i: d["historico"] for i, d in ex.items() if d.get("historico")}
    historicos.update({i: d["historico"] for i, d in deputados.items() if d.get("historico")})

    def partido_no_dia(i: str, dia: str | None) -> str | None:
        ate = [h for h in historicos.get(i, []) if dia and h.get("partido") and h.get("data") and h["data"] <= dia[:10]]
        return max(ate, key=lambda h: h["data"])["partido"] if ate else atuais.get(i)

    return deputados, partido_no_dia


def conferir_coautores_das_proposicoes(r: Relatorio, bruto: Path, fichas: dict, autorias: dict, partido_no_dia):
    detalhes = ler(bruto / "proposicoes_detalhe.json", {}) or {}
    r.contar("câmara: coautores das proposições", 0)
    cortados = {}
    for did, f in fichas.items():
        for p in f.get("proposicoes", []):
            aut = autorias.get(str(p["id"])) or {}
            if not aut.get("autores"):
                continue
            dia = (detalhes.get(str(p["id"])) or {}).get("dataApresentacao") or p.get("dataApresentacao")
            nomes = []
            for i, nome, *_ in aut["autores"]:
                if str(i) != did:
                    sigla = partido_no_dia(str(i), dia)
                    nomes.append(f"{nome} ({sigla})" if sigla else nome)
            if len(nomes) > gerar.MAX_COAUTORES:
                cortados[str(p["id"])] = len(nomes) - gerar.MAX_COAUTORES
                nomes = [*nomes[:gerar.MAX_COAUTORES], f"e mais {len(nomes) - gerar.MAX_COAUTORES}"]
            siglas = {s for i, *_ in aut["autores"] if (s := partido_no_dia(str(i), dia))}
            r.contar("câmara: coautores das proposições")
            for campo, v in (("coautores", nomes or None), ("totalAutores", len(aut["autores"]) if nomes else None),
                             ("principal", str(aut.get("idPrincipal")) == did), ("partidosDistintos", len(siglas) if len(siglas) > 1 else None)):
                igual(r, "câmara: coautores das proposições", f"{did} {p['id']} {campo}", v, p.get(campo))
    r.cortar(f"câmara: nomes de coautores além de {gerar.MAX_COAUTORES} por projeto", sum(cortados.values()))


def conferir_rede_de_coautoria(r: Relatorio, site: Path, deputados: dict, fichas: dict, autorias: dict, partido_no_dia):
    projetos = {str(p["id"]): p.get("dataApresentacao") for d in deputados.values() for p in d["proposicoes"] if p.get("tipo") in gerar.TIPOS_PROJETO}
    parceiros, total, fora = defaultdict(Counter), Counter(), Counter()
    do_partido, com_outros, pares = Counter(), Counter(), Counter()
    lidos = grandes = 0
    for pid, dia in projetos.items():
        juntos = sorted({str(a[0]) for a in (autorias.get(pid) or {}).get("autores", []) if str(a[0]) in deputados})
        if len(juntos) > gerar_coautoria.MAX_AUTORES:
            grandes += 1
        if not 2 <= len(juntos) <= gerar_coautoria.MAX_AUTORES:
            continue
        lidos += 1
        siglas_de = {i: partido_no_dia(i, dia) for i in juntos}
        for i in juntos:
            total[i] += 1
            parceiros[i].update(j for j in juntos if j != i)
            fora[i] += any(siglas_de[j] and siglas_de[j] != siglas_de[i] for j in juntos)
        siglas = sorted({s for s in siglas_de.values() if s})
        do_partido.update(siglas)
        if len(siglas) > 1:
            com_outros.update(siglas)
        pares.update(f"{a}|{b}" for i, a in enumerate(siglas) for b in siglas[i + 1:])
    if grandes:
        r.excluir(f"coautoria: projeto com mais de {gerar_coautoria.MAX_AUTORES} deputados (fora da rede)", n=grandes)
    geral = ler(site / "coautoria.json", {}) or {}
    r.contar("câmara: rede de coautoria", 0)
    if deputados:
        for campo, v in (("projetos", lidos), ("ignorados", grandes), ("pares", dict(pares)),
                         ("partidos", [{"sigla": s, "projetos": n, "comOutros": com_outros[s]} for s, n in sorted(do_partido.items())])):
            r.contar("câmara: rede de coautoria")
            igual(r, "câmara: rede de coautoria", campo, v, geral.get(campo))
    for did, f in fichas.items():
        esperado = None
        if total[did]:
            todos = sorted(parceiros[did].items(), key=lambda x: (-x[1], x[0]))
            esperado = {"projetos": total[did], "outroPartido": fora[did], "parceiros": [list(x) for x in todos[:gerar_coautoria.MAX_PARCEIROS]]}
            r.cortar("câmara: parceiros de coautoria além dos maiores", len(todos) - gerar_coautoria.MAX_PARCEIROS)
        r.contar("câmara: rede de coautoria")
        igual(r, "câmara: rede de coautoria", did, esperado, f.get("coautoria"))


def conferir_coautoria_do_senado(r: Relatorio, bruto: Path, site: Path):
    autorias = ler(bruto / "senado_autorias.json", {}) or {}
    r.contar("senado: coautoria", 0)
    for s in ler(bruto / "senado.json", []) or []:
        sid = str(s["id"])
        meus = [i for i in autorias.get(sid, []) if i.get("tipo") in gerar.TIPOS_PROJETO and i.get("parceiros")]
        vezes, dados = Counter(), {}
        for i in meus:
            for nome, partido, uf in i["parceiros"]:
                vezes[nome] += 1
                dados[nome] = [partido, uf]
        achado = (ler(site / "senador" / f"{sid}.json", {}) or {}).get("coautoria")
        if not meus and not achado:
            continue
        r.contar("senado: coautoria")
        esperado = (len(meus), sum(any(pt and pt != s.get("partido") for _, pt, _ in i["parceiros"]) for i in meus),
                    [[n, *dados[n], q] for n, q in vezes.most_common(10)]) if meus else None
        igual(r, "senado: coautoria", sid, esperado, (achado["projetos"], achado["outroPartido"], achado["parceiros"]) if achado else None)
        r.cortar("senado: parceiros de coautoria além dos 10 maiores", len(vezes) - 10)


def conferir_coautoria(r: Relatorio, bruto: Path, site: Path):
    deputados, partido_no_dia = deputados_e_partido_no_dia(bruto)
    autorias = ler(bruto / "proposicoes_autores.json", {}) or {}
    fichas = {i: ler(site / "deputado" / f"{i}.json", {}) or {} for i in deputados}
    conferir_coautores_das_proposicoes(r, bruto, fichas, autorias, partido_no_dia)
    conferir_rede_de_coautoria(r, site, deputados, fichas, autorias, partido_no_dia)
    conferir_coautoria_do_senado(r, bruto, site)


# --- Tramitação -----------------------------------------------------------------------------------

def conferir_tramitacao(r: Relatorio, bruto: Path, site: Path):
    camara = ler(bruto / "proposicoes_tramitacoes.json", {}) or {}
    arquivos = {a.stem: a for a in (site / "tramitacao").glob("*.json")}
    r.contar("câmara: tramitação", 0)
    r.conjunto("câmara: tramitação", "tramitacao/", camara, arquivos)
    for pid in set(camara) & set(arquivos):
        f = ler(arquivos[pid], {})
        for campo in ("eventos", "relator", "relacionadas"):
            igual(r, "câmara: tramitação", f"{pid} {campo}", camara[pid].get(campo) or None, f.get(campo))

    processos = {}
    for a in sorted((bruto / "senado_processos").glob("[0-9]*.json")):
        processos.update(ler(a, {}) or {})
    no_indice = {i["k"][2:] for i in ler(site / "proposicoes.json", []) or [] if i["k"].startswith("s-")}
    esperados = {m: p for m, p in processos.items() if m in no_indice and p}
    arquivos = {a.stem: a for a in (site / "tramitacao_senado").glob("*.json")}
    r.contar("senado: tramitação", 0)
    r.conjunto("senado: tramitação", "tramitacao_senado/", esperados, arquivos)
    for mid in set(esperados) & set(arquivos):
        f = ler(arquivos[mid], {})
        for campo in ("situacoes", "informes", "documentos", "despachos", "relatorias", "emendas", "relacionados", "processo"):
            v = esperados[mid].get(campo)
            igual(r, "senado: tramitação", f"{mid} {campo}", None if v in (None, "", []) else v, f.get(campo))
    if len(processos) > len(esperados):
        r.excluir("senado: tramitação de matéria que não está no índice (sem autoria de senador em exercício)", n=len(processos) - len(esperados))


# --- Demais cortes do site ------------------------------------------------------------------------

def cortes_das_fichas_da_camara(r: Relatorio, bruto: Path, site: Path, votacoes: dict):
    r.contar("cortes: votações por projeto", 0)
    r.contar("cortes: maiores notas e divergências", 0)
    cortadas = {}
    for did in ler(bruto / "deputados.json", []) or []:
        f = ler(site / "deputado" / f"{did}.json")
        if not f:
            continue
        for p in f["proposicoes"]:
            todas = votacoes.get(str(p["id"]))
            if not todas or p.get("tipo") not in gerar.TIPOS_PROJETO:
                continue
            datas = sorted((v["data"] or "" for v in todas), reverse=True)[:gerar.MAX_VOTACOES_PROJETO]
            r.contar("cortes: votações por projeto")
            igual(r, "cortes: votações por projeto", f"{did} {p['id']}", (len(todas), datas),
                  (p.get("totalVotacoes"), [v["data"] or "" for v in p.get("votacoes", [])]))
            cortadas[str(p["id"])] = len(todas) - len(datas)
        itens = ((ler(bruto / "deputados" / f"{did}.json") or {}).get("despesas") or {}).get("itens", [])
        notas = sorted((i["valor"] for i in itens if i.get("documento") and i.get("valor")), reverse=True)
        r.contar("cortes: maiores notas e divergências")
        igual(r, "cortes: maiores notas e divergências", f"{did} maiores notas", notas[:gerar.MAIORES_NOTAS],
              [i["valor"] for i in f["despesas"].get("maiores", [])])
        r.cortar("câmara: notas com documento fora das maiores", len(notas) - gerar.MAIORES_NOTAS)
        if c := f.get("comportamento"):
            contra = sum(c[k]["total"] - c[k]["seguiu"] for k in ("partido", "governo"))
            igual(r, "cortes: maiores notas e divergências", f"{did} divergências", min(contra, gerar.DIVERGENCIAS), len(c["divergencias"]))
            r.cortar("câmara: divergências além das listadas", contra - len(c["divergencias"]))
    r.cortar(f"câmara: votações além de {gerar.MAX_VOTACOES_PROJETO} por projeto", sum(cortadas.values()))


def contar_cortes(r: Relatorio, bruto: Path, site: Path):
    """Cortes das fichas que não têm conferência própria acima; confere que ficou o que o limite manda."""
    votacoes = ler(bruto / "proposicoes_votacoes.json", {}) or {}
    cortes_das_fichas_da_camara(r, bruto, site, votacoes)

    do_senado = Counter()
    for a in sorted((bruto / "senado_votacoes").glob("[0-9]*.json")):
        do_senado.update(str(v["propId"]) for v in (ler(a, {}) or {}).values() if v.get("propId"))
    r.contar("cortes: votações na ficha da proposição", 0)
    for a in (site / "proposicao").glob("*.json"):
        for i, x in ler(a, {}).items():
            n = len(votacoes.get(i) or []) if a.stem[0] == "c" else do_senado[i]
            if n or x.get("v"):
                r.contar("cortes: votações na ficha da proposição")
                igual(r, "cortes: votações na ficha da proposição", f"{a.stem[0]}-{i}", min(n, gerar_proposicoes.MAX_VOTACOES), len(x.get("v", [])))
                r.cortar(f"proposições: votações além de {gerar_proposicoes.MAX_VOTACOES} na ficha", n - gerar_proposicoes.MAX_VOTACOES)

    ceaps = ler(bruto / "senado_ceaps.json", {}) or {}
    for s in ler(bruto / "senado.json", []) or []:
        itens = (ceaps.get("itens") or {}).get(str(s["id"]), [])
        desp = (ler(site / "senador" / f"{s['id']}.json", {}) or {}).get("despesas")
        if desp:
            r.cortar("senado: despesas além das recentes na ficha", len(itens) - len(desp["recentes"]))
            r.cortar("senado: fornecedores fora dos maiores da ficha",
                     len({i.get("fornecedor") or "Não informado" for i in itens}) - len(desp["fornecedores"]))

    pagos = (ler(bruto / "transferegov" / "pagamentos.json", {}) or {}).get("planos", {})
    codigos = {i["codigo"] for a in (site / "emendas").glob("*.json") for i in ler(a)["itens"] if i.get("planos")}
    r.cortar("emendas Pix: favorecidos além dos maiores de cada plano", sum(
        max(0, len((pagos.get(str(p.get("id"))) or {}).get("favorecidos", [])) - gerar_emendas.FAVORECIDOS_EXIBIDOS)
        for a in (bruto / "transferegov" / "especiais").glob("[0-9]*.json")
        for p in (ler(a, {}) or {}).get("planos", []) if p.get("emenda") in codigos))

    antigos = sum(1 for a in (bruto / "estaduais").glob("*/*_[0-9][0-9][0-9][0-9].json")
                  if re.match(r"(verbas|emendas|diarias|remuneracao)_", a.name) and int(a.stem.rsplit("_", 1)[1]) < gerar_estaduais.INICIO_LEGISLATURA)
    if antigos:
        r.excluir("assembleias: arquivo anterior à legislatura", n=antigos)


# --- Retrato das ligações -------------------------------------------------------------------------

def retrato_das_ligacoes(site: Path, emendas: dict) -> dict:
    """{registro da fonte: para onde ele aponta}. Os candidatos do TSE ficam de fora: são o ponto de partida das pessoas."""
    nucleo = site / "nucleo"
    atual = {f"emendas|{autor}": pessoa for autor, pessoa in emendas.items()}
    for p in ler_uma_vez(nucleo / "pessoas.json") or []:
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


def conferir_cobertura(r: Relatorio, bruto: Path):
    """Acusa o que passaria calado: fonte principal ausente ou vazia e verificação que não comparou nada.
    Fica fora de conferir(): só faz sentido sobre a coleta completa."""
    fontes = {"deputados.json": ler(bruto / "deputados.json"), "senado.json": ler(bruto / "senado.json"),
              "senado_ceaps.json": (ler(bruto / "senado_ceaps.json") or {}).get("itens")}
    pastas = sorted(p for p in (bruto / "estaduais").glob("*") if p.is_dir())
    for pasta in pastas:
        fontes[f"estaduais/{pasta.name}/deputados.json"] = (ler(pasta / "deputados.json") or {}).get("deputados")
    if not pastas:
        fontes["estaduais/"] = None
    r.contar("fontes principais", len(fontes))
    for nome, conteudo in fontes.items():
        if not conteudo or (isinstance(conteudo, dict) and not any(conteudo.values())):
            r.problema("fontes principais", "perdido", f"{nome}: ausente ou vazia")
    com_problema = {v for (v, _), itens in r.problemas.items() if itens}
    for verificacao, n in r.conferidos.items():
        if not n and verificacao not in PODEM_FICAR_VAZIAS | com_problema:
            r.problema(verificacao, "vazio", "nenhum item conferido")


def conferir(bruto: Path, site: Path, retrato: Path | None = None) -> Relatorio:
    r = Relatorio()
    emendas = {}

    def da_emenda():
        emendas.update(conferir_emendas(r, bruto, site))

    partes = [("câmara", conferir_camara), ("senado", conferir_senado), ("emendas", None), ("assembleias", conferir_assembleias),
              ("fornecedores", conferir_fornecedores), ("proposições", conferir_proposicoes), ("núcleo", conferir_nucleo),
              ("fichas do TSE", conferir_fichas_tse), ("candidaturas", conferir_candidaturas), ("mandatos", conferir_mandatos),
              ("ministros", conferir_ministros), ("tribunais", conferir_tribunais), ("doadores e empresas", conferir_doadores_e_empresas),
              ("prefeituras", conferir_prefeituras), ("páginas das Assembleias", conferir_assembleias_paginas),
              ("coautoria", conferir_coautoria), ("tramitação", conferir_tramitacao), ("cortes", contar_cortes)]
    # são milhões de objetos de JSON, sem ciclos: o coletor de ciclos só os percorre de novo a cada leva (um quarto do tempo)
    coletor_ligado = gc.isenabled()
    gc.disable()
    ler_uma_vez.cache_clear()
    try:
        for nome, parte in partes:
            try:   # uma parte quebrada (formato inesperado) não derruba as outras
                da_emenda() if parte is None else parte(r, bruto, site)
            except Exception as e:
                r.contar(f"{nome}: a conferência rodou")
                r.problema(f"{nome}: a conferência rodou", "alterado", f"{type(e).__name__}: {e}")
        atual = retrato_das_ligacoes(site, emendas) if retrato else None
    finally:
        ler_uma_vez.cache_clear()
        if coletor_ligado:
            gc.enable()
    if retrato:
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
    conferir_cobertura(r, args.bruto)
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
