"""Leitura dos CSV do TSE e montagem dos eleitos (sem rede): porte das funções de `scripts/coletar_tse_eleitos.py`."""

import csv
import io
import zipfile
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlparse

ANO_EM_ANDAMENTO = 2026
# 2014 e 2018 entram só para os cargos federais (sem bens, redes nem fotos)
SO_CARGOS = {2014: {"DEPUTADO FEDERAL", "SENADOR"}, 2018: {"DEPUTADO FEDERAL", "SENADOR"}}
MAJORITARIOS = {"PRESIDENTE", "GOVERNADOR", "PREFEITO"}
COLUNAS = ["SQ_CANDIDATO", "NR_TURNO", "DS_CARGO", "DS_SIT_TOT_TURNO", "SG_UF", "SG_UE", "NM_UE",
           "NR_CANDIDATO", "NM_CANDIDATO", "NM_URNA_CANDIDATO", "SG_PARTIDO", "SG_FEDERACAO",
           "NM_FEDERACAO", "DT_NASCIMENTO", "DS_GENERO", "DS_GRAU_INSTRUCAO", "DS_OCUPACAO",
           "DS_COR_RACA", "NM_COLIGACAO", "CD_ELEICAO", "DS_SITUACAO_CANDIDATURA",
           "DS_ESTADO_CIVIL", "SG_UF_NASCIMENTO", "DS_EMAIL", "NM_SOCIAL_CANDIDATO",
           "DS_COMPOSICAO_COLIGACAO"]
OBRIGATORIAS = {"SQ_CANDIDATO", "DS_CARGO", "DS_SIT_TOT_TURNO", "SG_UF", "SG_UE", "NM_UE", "NR_CANDIDATO"}
ELEITO = {"ELEITO", "ELEITO POR QP", "ELEITO POR MÉDIA", "ELEITO POR MEDIA"}
SEGUNDO_TURNO = {"2º TURNO", "2O TURNO", "2° TURNO"}
VICES = {"VICE-PREFEITO": "PREFEITO", "VICE-GOVERNADOR": "GOVERNADOR", "VICE-PRESIDENTE": "PRESIDENTE"}
CARGOS_COM_FOTO = {"PRESIDENTE", "VICE-PRESIDENTE", "GOVERNADOR", "VICE-GOVERNADOR", "DEPUTADO ESTADUAL", "DEPUTADO DISTRITAL"}


def linhas_csv(caminho: Path) -> Iterator[dict]:
    """Lê os CSVs de dentro do zip. Se houver o arquivo nacional (_BRASIL), usa só ele, para não contar ninguém duas vezes."""
    with zipfile.ZipFile(caminho) as z:
        nomes = [n for n in z.namelist() if n.lower().endswith(".csv")]
        brasil = [n for n in nomes if n.upper().endswith("_BRASIL.CSV")]
        for nome in brasil or nomes:
            with z.open(nome) as bruto:
                texto = io.TextIOWrapper(bruto, encoding="latin-1", newline="")
                leitor = csv.reader(texto, delimiter=";", quotechar='"')
                cabecalho = next(leitor)
                for linha in leitor:
                    yield dict(zip(cabecalho, linha, strict=False))


def limpo(v: str | None) -> str | None:
    v = (v or "").strip()
    return None if not v or v.startswith("#NULO") or v in ("-1", "-3", "-4", "#NE", "#NE#") else v


def numero(v: str | None) -> float:
    v = (v or "0").strip()
    if "," in v:
        v = v.replace(".", "").replace(",", ".")
    try:
        return float(v)
    except ValueError:
        return 0.0


def titulo(s: str | None) -> str | None:
    """'SÃO JOSÉ DOS CAMPOS' -> 'São José dos Campos'"""
    if not s:
        return s
    pequenas = {"de", "da", "do", "das", "dos", "e"}
    partes = s.lower().split()
    return " ".join(p if (i and p in pequenas) else p[:1].upper() + p[1:] for i, p in enumerate(partes))


def frase(s: str | None) -> str | None:
    """'SUPERIOR COMPLETO' -> 'Superior completo'"""
    return s[:1].upper() + s[1:].lower() if s else s


def url_rede(v: str | None) -> str | None:
    """Só aceita endereços http(s); o TSE traz também @usuario e texto solto."""
    v = (v or "").strip()
    if not v or v.startswith("#"):
        return None
    if not v.lower().startswith(("http://", "https://")):
        v = "https://" + v.lstrip("@/")
    try:
        partes = urlparse(v)
    except ValueError:
        return None
    return v if partes.netloc and "." in partes.netloc else None


def data_iso(v: str | None) -> str | None:
    if v and "/" in v:
        d, m, a = v.split("/")
        return f"{a}-{m}-{d}"
    return v


def situacao(lin: dict) -> str | None:
    s = (lin.get("DS_SIT_TOT_TURNO") or "").strip().upper()
    if s in ELEITO or (s.startswith("ELEITO") and "NÃO" not in s):
        return "eleito"
    if s in SEGUNDO_TURNO or ("TURNO" in s and "2" in s):
        return "2turno"
    return None


def ultimo_turno(linhas: Iterator[dict], ano: int) -> dict[str, dict]:
    """Fica com a linha do último turno de cada candidato (só as COLUNAS)."""
    candidatos: dict[str, dict] = {}
    verificado = False
    for lin in linhas:
        if not verificado:
            faltando = OBRIGATORIAS - lin.keys()
            if faltando:
                raise RuntimeError(f"Colunas ausentes no arquivo do TSE {ano}: {sorted(faltando)}. Colunas encontradas: {sorted(lin.keys())[:60]}")
            verificado = True
        sq = lin["SQ_CANDIDATO"]
        try:
            turno = int(lin.get("NR_TURNO") or 1)
        except ValueError:
            turno = 1
        atual = candidatos.get(sq)
        if atual is None or turno >= atual["_turno"]:
            enxuto = {k: lin.get(k) for k in COLUNAS}
            enxuto["_turno"] = turno
            candidatos[sq] = enxuto
    return candidatos


def montar_eleitos(candidatos: dict[str, dict], ano: int) -> tuple[dict[str, dict], str | None]:
    """Eleitos (e finalistas do 2º turno do ano em andamento) com as chaves do formato antigo; devolve também um aviso, se houver."""
    aviso = None
    if ano == ANO_EM_ANDAMENTO:
        for lin in candidatos.values():
            if (lin["DS_CARGO"].strip().upper() in ("PRESIDENTE", "GOVERNADOR") and lin["_turno"] == 2
                    and (lin.get("DS_SIT_TOT_TURNO") or "").strip().upper().startswith("#NULO")):
                lin["DS_SIT_TOT_TURNO"] = "2º TURNO"
        finalistas = Counter(lin["SG_UE"] for lin in candidatos.values()
                             if lin["DS_CARGO"].strip().upper() in ("PRESIDENTE", "GOVERNADOR") and situacao(lin) == "2turno")
        estranhos = {ue: n for ue, n in finalistas.items() if n != 2}
        if estranhos:
            aviso = f"TSE {ano}: lugares com número de finalistas diferente de 2: {estranhos}"

    chapas = {}
    titulares = {}
    for sq, lin in candidatos.items():
        cargo = lin["DS_CARGO"].strip().upper()
        if cargo in VICES.values() and situacao(lin):
            chapas[(cargo, lin["SG_UE"], lin["NR_CANDIDATO"])] = situacao(lin)
            titulares[(cargo, lin["SG_UE"], lin["NR_CANDIDATO"])] = sq

    # chapa com mais de um vice (troca antes da eleição): fica o registro mais recente
    vice_da_chapa = {}
    for sq, lin in candidatos.items():
        cargo = lin["DS_CARGO"].strip().upper()
        if cargo in VICES:
            chave = (cargo, lin["SG_UE"], lin["NR_CANDIDATO"])
            atual = vice_da_chapa.get(chave)
            if atual is None or (lin["_turno"], int(sq)) > (candidatos[atual]["_turno"], int(atual)):
                vice_da_chapa[chave] = sq

    eleitos = {}
    for sq, lin in candidatos.items():
        cargo = lin["DS_CARGO"].strip().upper()
        if cargo in VICES:
            if vice_da_chapa.get((cargo, lin["SG_UE"], lin["NR_CANDIDATO"])) != sq:
                continue
            sit = chapas.get((VICES[cargo], lin["SG_UE"], lin["NR_CANDIDATO"]))
        else:
            sit = situacao(lin)
        if not sit or "SUPLENTE" in cargo or cargo not in SO_CARGOS.get(ano, {cargo}):
            continue
        chapa_sq = titular_nome = None
        if cargo in VICES:
            chapa_sq = titulares.get((VICES[cargo], lin["SG_UE"], lin["NR_CANDIDATO"]))
            if chapa_sq:
                tl = candidatos[chapa_sq]
                titular_nome = titulo(limpo(tl.get("NM_URNA_CANDIDATO"))) or titulo(limpo(tl.get("NM_CANDIDATO")))
        nascimento = data_iso(limpo(lin.get("DT_NASCIMENTO")))
        eleitos[sq] = {
            "sequencial": sq,
            "nome": titulo(limpo(lin.get("NM_CANDIDATO"))),
            "urna": titulo(limpo(lin.get("NM_URNA_CANDIDATO"))) or titulo(limpo(lin.get("NM_CANDIDATO"))),
            "cargo": cargo,
            "situacao": sit,
            "partido": limpo(lin.get("SG_PARTIDO")),
            "federacao": limpo(lin.get("SG_FEDERACAO")) or limpo(lin.get("NM_FEDERACAO")),
            "numero": limpo(lin.get("NR_CANDIDATO")),
            "uf": lin["SG_UF"].strip().upper(),
            "unidadeEleitoral": lin["SG_UE"].strip(),
            "municipio": titulo(limpo(lin.get("NM_UE"))) if cargo in ("VEREADOR", "PREFEITO", "VICE-PREFEITO") else None,
            "nascimento": nascimento,
            "genero": limpo(lin.get("DS_GENERO")),
            "instrucao": frase(limpo(lin.get("DS_GRAU_INSTRUCAO"))),
            "ocupacao": frase(limpo(lin.get("DS_OCUPACAO"))),
            "corRaca": frase(limpo(lin.get("DS_COR_RACA"))),
            "coligacao": titulo(limpo(lin.get("NM_COLIGACAO"))),
            "composicaoColigacao": limpo(lin.get("DS_COMPOSICAO_COLIGACAO")),
            "estadoCivil": frase(limpo(lin.get("DS_ESTADO_CIVIL"))),
            "ufNascimento": limpo(lin.get("SG_UF_NASCIMENTO")),
            "nomeSocial": titulo(limpo(lin.get("NM_SOCIAL_CANDIDATO"))),
            "email": (limpo(lin.get("DS_EMAIL")) or "").lower() if "@" in (lin.get("DS_EMAIL") or "") else None,
            "eleicao": limpo(lin.get("CD_ELEICAO")),
            "resultado": frase(limpo(lin.get("DS_SIT_TOT_TURNO"))),
            "sequencialChapa": chapa_sq,
            "titular": titular_nome,
            "votos": [],
            "bens": [],
            "totalBens": 0.0,
            "redes": [],
            "foto": None,
        }
    return eleitos, aviso


def somar_votos(linhas: Iterator[dict], ano: int, eleitos: dict[str, dict]) -> None:
    """Votos de cada eleito (e a data da eleição) por turno, somando as zonas; nos majoritários, também a porcentagem dos válidos."""
    ids = set(eleitos)
    for e in eleitos.values():
        if e.get("sequencialChapa"):
            ids.add(e["sequencialChapa"])
    votos: dict[str, dict] = {}
    totais: dict[tuple, float] = {}
    for lin in linhas:
        cargo = (lin.get("DS_CARGO") or "").strip().upper()
        if cargo in SO_CARGOS.get(ano, {cargo}) and cargo:
            turno = int(lin.get("NR_TURNO") or 1)
            qt = numero(lin.get("QT_VOTOS_NOMINAIS_VALIDOS") or lin.get("QT_VOTOS_NOMINAIS"))
            if cargo in MAJORITARIOS:
                chave = (cargo, lin["SG_UE"].strip(), turno)
                totais[chave] = totais.get(chave, 0.0) + qt
            sq = lin.get("SQ_CANDIDATO")
            if sq in ids:
                d = votos.setdefault(sq, {}).setdefault(turno, [limpo(lin.get("DT_ELEICAO")), 0.0])
                d[1] += qt
    for e in eleitos.values():
        fonte_sq = e.get("sequencialChapa") or e["sequencial"]
        turnos = []
        for turno, (data, qt) in sorted(votos.get(fonte_sq, {}).items()):
            total = totais.get((e["cargo"].replace("VICE-", ""), e["unidadeEleitoral"], turno))
            turnos.append({"turno": turno, "data": data_iso(data), "votos": int(qt),
                           "percentual": round(100 * qt / total, 2) if total else None})
        e["votos"] = turnos


def somar_bens(linhas: Iterator[dict], eleitos: dict[str, dict]) -> None:
    """Bens declarados, só dos eleitos."""
    for lin in linhas:
        e = eleitos.get(lin.get("SQ_CANDIDATO"))
        if not e:
            continue
        valor = numero(lin.get("VR_BEM_CANDIDATO"))
        e["totalBens"] += valor
        e["bens"].append([frase(limpo(lin.get("DS_TIPO_BEM_CANDIDATO"))) or "Outros",
                          (limpo(lin.get("DS_BEM_CANDIDATO")) or "")[:160], round(valor, 2)])


def fechar_bens(eleitos: dict[str, dict]) -> None:
    for e in eleitos.values():
        e["totalBens"] = round(e["totalBens"], 2)
        e["bens"].sort(key=lambda b: -b[2])


def somar_redes(linhas: Iterator[dict], eleitos: dict[str, dict]) -> None:
    for lin in linhas:
        e = eleitos.get(lin.get("SQ_CANDIDATO"))
        link = url_rede(lin.get("DS_URL"))
        if e and link and link not in e["redes"]:
            e["redes"].append(link)


def ordenar(lista: list[dict]) -> list[dict]:
    return sorted(lista, key=lambda e: (e["cargo"], e["municipio"] or "", e["urna"] or ""))
