"""Leitura dos ZIPs do TSE (CSV em latin-1, separado por ";") e os resumos de cada conjunto, como os coletores antigos
(`scripts/coletar_tse_*.py`) os calculavam. Cada `resumir_*` devolve `{UF: {local: resumo}}` (ou o resumo por eleito) sem tocar em disco."""

import csv
import io
import json
import zipfile
import zlib
from collections import defaultdict
from pathlib import Path

from nucleo.normalizar import documento

csv.field_size_limit(1 << 24)

TIPOS_AGREMIACAO = {"COLIGAÇÃO": "C", "FEDERAÇÃO": "F", "PARTIDO ISOLADO": "I"}
PROPORCIONAIS = {"DEPUTADO FEDERAL", "DEPUTADO ESTADUAL", "DEPUTADO DISTRITAL", "VEREADOR"}
MUNICIPAIS = {"PREFEITO", "VICE-PREFEITO", "VEREADOR"}
TOP_LOCAIS = {"VEREADOR": 5, "PREFEITO": 10, "VICE-PREFEITO": 10}   # demais cargos: 10
TOP_MUNICIPIOS = 10
TOP_DOADORES = 5
TOP_GASTOS = 6
TOP_ORIGINARIOS = 5
REPASSES = ("partido", "outros candidatos")
LIMITES_DE_IDADE = (18, 25, 35, 45, 55, 65, 75)   # CD_FAIXA_ETARIA -> faixa: 16-17, 18-24, 25-34, 35-44, 45-54, 55-64, 65-74, 75+


def linhas_csv(caminho: Path, nome: str | None = None):
    """Linhas (dicts) do CSV `nome` do ZIP; sem `nome`, de cada CSV de UF (o *_BRASIL.csv repete os outros e fica de fora)."""
    with zipfile.ZipFile(caminho) as z:
        nomes = [nome] if nome else [n for n in sorted(z.namelist()) if n.lower().endswith(".csv") and not n.upper().endswith("_BRASIL.CSV")]
        for n in nomes:
            with z.open(n) as f:
                yield from csv.DictReader(io.TextIOWrapper(f, encoding="latin-1", newline=""), delimiter=";")


def csvs_por_uf(caminho: Path):
    """(UF, linhas) de cada CSV de UF do ZIP, na ordem dos nomes; a UF vem do fim do nome do arquivo."""
    with zipfile.ZipFile(caminho) as z:
        for nome in sorted(z.namelist()):
            if not nome.lower().endswith(".csv") or nome.upper().endswith("_BRASIL.CSV"):
                continue
            with z.open(nome) as f:
                yield nome.rsplit("_", 1)[1][:2], csv.DictReader(io.TextIOWrapper(f, encoding="latin-1", newline=""), delimiter=";")


def inteiro(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def limpo(v: str) -> str:
    return "" if v == "#NULO" else v


# ---------------------------------------------------------------- coligações

def resumir_coligacoes(caminho: Path, eleitos_por_uf: dict[str, set]) -> dict[str, dict]:
    """{UF: {"CARGO|código do local": {"coligacoes": [[tipo, nome, composição, situação]], "coligacaoDoPartido": {sigla: índice}}}}.
    Só os partidos que elegeram alguém (`eleitos_por_uf[UF]` = {(cargo, unidade eleitoral, partido)}); suplentes de senador ficam de fora."""
    saida = {}
    for uf, linhas in csvs_por_uf(caminho):
        quero = eleitos_por_uf.get(uf, set())
        mapa = defaultdict(lambda: {"coligacoes": [], "coligacaoDoPartido": {}})
        for lin in linhas:
            cargo = lin["DS_CARGO"].upper()
            if "SUPLENTE" in cargo or (cargo, lin["SG_UE"], lin["SG_PARTIDO"]) not in quero:
                continue
            d = mapa[f"{cargo}|{lin['SG_UE']}"]
            c = [TIPOS_AGREMIACAO.get(lin["TP_AGREMIACAO"].upper(), "I"), limpo(lin["NM_COLIGACAO"]),
                 limpo(lin["DS_COMPOSICAO_COLIGACAO"]), lin["DS_SITUACAO"].capitalize()]
            if c not in d["coligacoes"]:
                d["coligacoes"].append(c)
            d["coligacaoDoPartido"][lin["SG_PARTIDO"]] = d["coligacoes"].index(c)
        saida[uf] = dict(mapa)
    return saida


# ---------------------------------------------------------------- partidos

def resumir_partidos(caminho: Path) -> dict[str, dict]:
    """{UF: {"CARGO|local": {"totalVotos": n, "partidos": {sigla: [legenda, nominais, federação]}}}}, só cargos proporcionais."""
    saida = {}
    for uf, linhas in csvs_por_uf(caminho):
        mapa = defaultdict(lambda: {"totalVotos": 0, "partidos": {}})
        for lin in linhas:
            cargo = lin["DS_CARGO"].upper()
            if cargo not in PROPORCIONAIS:
                continue
            leg, nom = inteiro(lin["QT_TOTAL_VOTOS_LEG_VALIDOS"]), inteiro(lin["QT_VOTOS_NOMINAIS_VALIDOS"])
            d = mapa[f"{cargo}|{lin['SG_UE']}"]
            d["totalVotos"] += leg + nom
            p = d["partidos"].setdefault(lin["SG_PARTIDO"], [0, 0, "" if lin["SG_FEDERACAO"] == "#NULO" else lin["SG_FEDERACAO"]])
            p[0] += leg
            p[1] += nom
        if mapa:
            saida[uf] = dict(mapa)
    return saida


# ---------------------------------------------------------------- disputa

def resumir_disputa(detalhe: Path, vagas: Path) -> dict[str, dict]:
    """{UF: {"CARGO|local": {"turnos": {turno: {aptos, comparecimento, abstencoes, brancos, nulos, validos}}, "vagas": n|None}}}."""
    dados = defaultdict(lambda: {"turnos": {}, "vagas": None})
    for lin in linhas_csv(detalhe):
        t = dados[(lin["SG_UF"], lin["DS_CARGO"].upper(), lin["SG_UE"])]["turnos"].setdefault(
            lin["NR_TURNO"], dict.fromkeys(("aptos", "comparecimento", "abstencoes", "brancos", "nulos", "validos"), 0))
        t["aptos"] += inteiro(lin["QT_APTOS"])
        t["comparecimento"] += inteiro(lin["QT_COMPARECIMENTO"])
        t["abstencoes"] += inteiro(lin["QT_ABSTENCOES"])
        t["brancos"] += inteiro(lin["QT_VOTOS_BRANCOS"])
        t["nulos"] += inteiro(lin["QT_TOTAL_VOTOS_NULOS"])
        t["validos"] += inteiro(lin["QT_TOTAL_VOTOS_VALIDOS"])
    for lin in linhas_csv(vagas):
        dados[(lin["SG_UF"], lin["DS_CARGO"].upper(), lin["SG_UE"])]["vagas"] = inteiro(lin["QT_VAGA"])
    por_uf = defaultdict(dict)
    for (uf, cargo, ue), d in dados.items():
        por_uf[uf][f"{cargo}|{ue}"] = d
    return dict(por_uf)


# ---------------------------------------------------------------- eleitorado

def faixa(cd: int) -> int | None:
    if cd < 1600:
        return None
    # o código é idade inicial*100 + idade final (ex.: 2529); 9999 = 100 anos ou mais
    return sum(cd // 100 >= lim for lim in LIMITES_DE_IDADE)


def _novo() -> dict:
    return {"total": 0, "porGenero": [0, 0], "porFaixaEtaria": [0] * 8, "porEscolaridade": [0] * 8}


def _somar(r: dict, lin: dict) -> None:
    n = int(lin["QT_ELEITORES"])
    r["total"] += n
    if lin["CD_GENERO"] in ("2", "4"):
        r["porGenero"][0 if lin["CD_GENERO"] == "2" else 1] += n
    f = faixa(int(lin["CD_FAIXA_ETARIA"]))
    if f is not None:
        r["porFaixaEtaria"][f] += n
    e = int(lin["CD_GRAU_ESCOLARIDADE"])
    if 1 <= e <= 8:
        r["porEscolaridade"][e - 1] += n


def resumir_eleitorado(caminho: Path) -> dict[str, dict]:
    """{UF: {código TSE do município: {total, porGenero, porFaixaEtaria, porEscolaridade}, "_uf": total do estado}}."""
    saida = {}
    for uf, linhas in csvs_por_uf(caminho):
        mapa = defaultdict(_novo)
        for lin in linhas:
            _somar(mapa[lin["CD_MUNICIPIO"]], lin)
            _somar(mapa["_uf"], lin)
        saida[uf] = dict(mapa)
    return saida


# ---------------------------------------------------------------- contas

def valor(v: str) -> float:
    try:
        return float((v or "0").replace(".", "").replace(",", "."))
    except ValueError:
        return 0.0


def nulo(v: str | None) -> str | None:
    v = (v or "").strip()
    return None if not v or v.startswith("#NULO") or v in ("-1", "-4") else v


def resumir_contas(caminho: Path, ano: int, alvo: dict[str, str]) -> dict[str, dict]:
    """{UF: {sq da prestação: resumo}} de cada eleito de `alvo` ({sq: UF}; vice usa a prestação do titular). Não guarda CPF de doador; de
    doador pessoa jurídica guarda também o CNPJ (`doadoresPJ`, `originariosPJ`)."""
    receita = defaultdict(float)
    repasse = {}   # SQ_RECEITA de repasse de partido/outro candidato -> SQ_CANDIDATO
    por_origem = defaultdict(lambda: defaultdict(float))
    doadores = defaultdict(dict)       # sq -> chave do doador -> [nome, origem, valor]
    doadores_pj = defaultdict(dict)    # sq -> CNPJ do doador -> [nome, origem, valor]
    for lin in linhas_csv(caminho, f"receitas_candidatos_{ano}_BRASIL.csv"):
        sq = lin["SQ_CANDIDATO"]
        if sq not in alvo:
            continue
        v = valor(lin["VR_RECEITA"])
        origem = nulo(lin["DS_ORIGEM_RECEITA"]) or "Não informada"
        receita[sq] += v
        por_origem[sq][origem] += v
        if any(r in origem.lower() for r in REPASSES):
            repasse[lin["SQ_RECEITA"]] = sq
        if origem == "Recursos próprios" or "próprios" in origem:
            continue
        nome = nulo(lin["NM_DOADOR_RFB"]) or nulo(lin["NM_DOADOR"])
        if nome:
            d = doadores[sq].setdefault(nulo(lin["NR_CPF_CNPJ_DOADOR"]) or nome, [nome, origem, 0.0])
            d[2] += v
            doc = documento(lin["NR_CPF_CNPJ_DOADOR"])
            if doc and doc[0] == "cnpj":
                doadores_pj[sq].setdefault(doc[1], [nome, origem, 0.0])[2] += v

    originarios = defaultdict(dict)       # sq -> chave do doador -> [nome, valor]
    originarios_pj = defaultdict(dict)    # sq -> CNPJ do doador originário -> [nome, valor]
    for lin in linhas_csv(caminho, f"receitas_candidatos_doador_originario_{ano}_BRASIL.csv"):
        sq = repasse.get(lin["SQ_RECEITA"])
        nome = sq and (nulo(lin["NM_DOADOR_ORIGINARIO_RFB"]) or nulo(lin["NM_DOADOR_ORIGINARIO"]))
        if nome:
            d = originarios[sq].setdefault(nulo(lin["NR_CPF_CNPJ_DOADOR_ORIGINARIO"]) or nome, [nome, 0.0])
            d[1] += valor(lin["VR_RECEITA"])
            doc = documento(lin["NR_CPF_CNPJ_DOADOR_ORIGINARIO"])
            if doc and doc[0] == "cnpj":
                originarios_pj[sq].setdefault(doc[1], [nome, 0.0])[1] += valor(lin["VR_RECEITA"])

    despesa = defaultdict(float)
    por_gasto = defaultdict(lambda: defaultdict(float))
    dono = {}   # SQ_DESPESA -> SQ_CANDIDATO (o arquivo de pagamentos não traz o candidato)
    for lin in linhas_csv(caminho, f"despesas_contratadas_candidatos_{ano}_BRASIL.csv"):
        sq = lin["SQ_CANDIDATO"]
        if sq not in alvo:
            continue
        dono[lin["SQ_DESPESA"]] = sq
        v = valor(lin["VR_DESPESA_CONTRATADA"])
        despesa[sq] += v
        por_gasto[sq][nulo(lin["DS_ORIGEM_DESPESA"]) or "Não informada"] += v
    pago = defaultdict(float)
    for lin in linhas_csv(caminho, f"despesas_pagas_candidatos_{ano}_BRASIL.csv"):
        sq = dono.get(lin["SQ_DESPESA"])
        if sq:
            pago[sq] += valor(lin["VR_PAGTO_DESPESA"])

    por_uf = defaultdict(dict)
    for sq, uf in alvo.items():
        if sq not in receita and sq not in despesa:
            continue
        top = sorted(doadores[sq].values(), key=lambda d: -d[2])[:TOP_DOADORES]
        orig = sorted(originarios[sq].values(), key=lambda d: -d[1])[:TOP_ORIGINARIOS]
        gastos = sorted(por_gasto[sq].items(), key=lambda g: -g[1])[:TOP_GASTOS]
        por_uf[uf][sq] = {
            "receitas": round(receita[sq], 2), "despesasContratadas": round(despesa[sq], 2), "despesasPagas": round(pago[sq], 2),
            "origensReceita": sorted(([k, round(v, 2)] for k, v in por_origem[sq].items() if v), key=lambda x: -x[1]),
            "principaisDoadores": [[n, o, round(v, 2)] for n, o, v in top if v > 0],
            "doadoresOriginarios": [[n, round(v, 2)] for n, v in orig if v > 0],
            "doadoresPJ": sorted(([c, n, o, round(v, 2)] for c, (n, o, v) in doadores_pj[sq].items() if v > 0), key=lambda d: d[0]),
            "originariosPJ": sorted(([c, n, round(v, 2)] for c, (n, v) in originarios_pj[sq].items() if v > 0), key=lambda d: d[0]),
            "gastosPorCategoria": [[k, round(v, 2)] for k, v in gastos if v > 0],
        }
    return dict(por_uf)


# ---------------------------------------------------------------- seções

def coordenada(v: str) -> float | None:
    try:
        x = float(v)
    except ValueError:
        return None
    return round(x, 4) if x and abs(x) > 0.01 and x != -1 else None


def _linhas_com_colunas(caminho: Path):
    """(colunas, linhas) de cada CSV do ZIP, sem montar dicionários (são dezenas de milhões de linhas)."""
    with zipfile.ZipFile(caminho) as z:
        for nome in z.namelist():
            if nome.lower().endswith(".csv"):
                with z.open(nome) as f:
                    r = csv.reader(io.TextIOWrapper(f, encoding="latin-1", newline=""), delimiter=";")
                    cab = next(r)
                    yield {c: i for i, c in enumerate(cab)}, r


def carregar_locais(caminho: Path) -> dict:
    """(UF, município, zona, local) -> (latitude, longitude)."""
    locais = {}
    for col, linhas in _linhas_com_colunas(caminho):
        i = {k: col[k] for k in ("SG_UF", "CD_MUNICIPIO", "NR_ZONA", "NR_LOCAL_VOTACAO", "NR_LATITUDE", "NR_LONGITUDE")}
        for lin in linhas:
            k = (lin[i["SG_UF"]], int(lin[i["CD_MUNICIPIO"]]), int(lin[i["NR_ZONA"]]), int(lin[i["NR_LOCAL_VOTACAO"]]))
            if k not in locais:
                locais[k] = (coordenada(lin[i["NR_LATITUDE"]]), coordenada(lin[i["NR_LONGITUDE"]]))
    return locais


class SomaDeSecoes:
    """Votos por eleito somados ZIP a ZIP (um por UF); `resumir` fecha o resultado como o `coletar_tse_secoes.py` antigo."""

    def __init__(self, alvo: dict[str, tuple[str, str]], coords: dict):
        self.alvo, self.coords = alvo, coords
        self.total = defaultdict(int)       # (sq, turno) -> votos
        self.por_local = defaultdict(int)   # (sq, turno, uf, município, zona, local) -> votos
        self.nome_local = {}
        self.por_mun = defaultdict(int)     # (sq, turno, nome do município) -> votos
        self.por_cod = defaultdict(int)     # (sq, turno, código TSE do município) -> votos

    def somar(self, caminho: Path) -> None:
        for col, linhas in _linhas_com_colunas(caminho):
            sq_i, t_i, v_i = col["SQ_CANDIDATO"], col["NR_TURNO"], col["QT_VOTOS"]
            uf_i, mun_i, nm_i, z_i, loc_i, nl_i = (col["SG_UF"], col["CD_MUNICIPIO"], col["NM_MUNICIPIO"],
                                                   col["NR_ZONA"], col["NR_LOCAL_VOTACAO"], col["NM_LOCAL_VOTACAO"])
            for lin in linhas:
                sq = lin[sq_i]
                if sq not in self.alvo:
                    continue
                turno, votos = int(lin[t_i]), int(lin[v_i])
                self.total[(sq, turno)] += votos
                chave = (sq, turno, lin[uf_i], int(lin[mun_i]), int(lin[z_i]), int(lin[loc_i]))
                self.por_local[chave] += votos
                if chave not in self.nome_local:
                    self.nome_local[chave] = lin[nl_i].strip()
                self.por_mun[(sq, turno, lin[nm_i].strip())] += votos
                self.por_cod[(sq, turno, int(lin[mun_i]))] += votos

    def resumir(self) -> dict[str, dict]:
        """{UF: {sq: {turno, totalVotos, locaisDeVotacao?, municipios?, votosPorMunicipio?}}}; vale o último turno do eleito."""
        ultimo = {}
        for (sq, turno) in self.total:
            ultimo[sq] = max(ultimo.get(sq, 0), turno)
        locais_de = defaultdict(list)
        for chave, v in self.por_local.items():
            if ultimo.get(chave[0]) == chave[1] and v > 0:
                locais_de[chave[0]].append((v, chave))
        mun_de = defaultdict(list)
        for (sq, turno, nome), v in self.por_mun.items():
            if ultimo.get(sq) == turno and v > 0:
                mun_de[sq].append([nome, v])
        cod_de = defaultdict(list)
        for (sq, turno, cod), v in self.por_cod.items():
            if ultimo.get(sq) == turno and v > 0:
                cod_de[sq].append([cod, v])
        por_uf = defaultdict(dict)
        for sq, turno in ultimo.items():
            uf, cargo = self.alvo[sq]
            item = {"turno": turno, "totalVotos": self.total[(sq, turno)]}
            if cargo != "PRESIDENTE":
                top = sorted(locais_de[sq], key=lambda x: -x[0])[:TOP_LOCAIS.get(cargo, 10)]
                item["locaisDeVotacao"] = [[self.nome_local[c], *self.coords.get((c[2], c[3], c[4], c[5]), (None, None)), v] for v, c in top]
            if cargo not in MUNICIPAIS:
                item["municipios"] = sorted(mun_de[sq], key=lambda x: -x[1])[:TOP_MUNICIPIOS]
                if cargo != "PRESIDENTE":
                    item["votosPorMunicipio"] = sorted(cod_de[sq], key=lambda x: -x[1])
            por_uf[uf][sq] = item
        return dict(por_uf)


def assinatura_dos_eleitos(eleitos: list[dict]) -> int:
    """Número que muda quando muda a lista de eleitos (sequencial, chapa, UF, cargo, unidade e partido): os resumos dependem dela."""
    chaves = ("sequencial", "sequencialChapa", "uf", "cargo", "unidadeEleitoral", "partido")
    texto = json.dumps(sorted([str(e.get(c)) for c in chaves] for e in eleitos), ensure_ascii=False)
    return zlib.crc32(texto.encode("utf-8"))
