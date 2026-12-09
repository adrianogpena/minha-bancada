"""site/dados/plano_governo.json: o plano de governo do candidato eleito a presidente e a governador (o do TSE, com os eixos do sumário) e,
para o presidente, a que eixo do plano o assunto de cada proposta que ele enviou ao Congresso se liga (tema oficial da Câmara, grau 1;
ministério ou órgão beneficiado, grau 2). Só mostra relação de assunto, sem dizer se o ato segue ou contraria o plano (regras em `nucleo.regras_plano`).

Chave do arquivo: id da pessoa no núcleo (`pes_...`), que serve às fichas de 2022 e de 2026 do mesmo político.
"""

import json
from pathlib import Path

from nucleo import regras_plano
from nucleo.armazem import Armazem
from nucleo.regras_ministerios import PASTAS

ARQUIVO = "plano_governo.json"


CARGOS = ("PRESIDENTE", "GOVERNADOR")


def _eleitos(base: Path) -> list[dict]:
    """O plano mais recente de cada eleito (um por cargo e UF)."""
    por_vaga: dict[tuple, dict] = {}
    for r in Armazem(base).ler("tse-planos", "plano_governo"):
        if r.get("cargo") in CARGOS and (r.get("situacao") or "").upper().startswith("ELEITO") and "NÃO" not in r["situacao"].upper():
            vaga = (r["cargo"], r.get("uf"))
            if vaga not in por_vaga or (r.get("ano") or 0) >= (por_vaga[vaga].get("ano") or 0):
                por_vaga[vaga] = r
    return list(por_vaga.values())


def _pessoa(saida: Path, ano: int, uf: str, sequencial: str) -> str | None:
    arquivo = saida / "p" / "t" / str(ano) / f"{uf}.json"
    if not arquivo.exists():
        return None
    ficha = json.loads(arquivo.read_text(encoding="utf-8")).get(sequencial)
    return (ficha or {}).get("pessoa")


def relacoes(base: Path) -> dict[str, dict]:
    """{id da proposição na Câmara: relação com os eixos}; só entram as que têm tema com eixo ou pasta beneficiada."""
    armazem = Armazem(base)
    enviadas = {r["id_fonte"]: r.get("ementa") for r in armazem.ler("executivo", "proposicao")}
    temas = {}
    for r in armazem.ler("camara-proposicoes", "proposicao"):
        if r["id_fonte"] in enviadas:
            temas[r["id_fonte"]] = (r.get("detalhes") or {}).get("temas") or []
    saida = {}
    for id_, ementa in enviadas.items():
        pastas = regras_plano.beneficiados(ementa)
        item = {"temas": temas.get(id_, []), "eixosTema": regras_plano.eixos_dos_temas(temas.get(id_)),
                "orgaos": [PASTAS[p][0] for p in pastas], "eixosOrgao": regras_plano.eixos_das_pastas(pastas)}
        saida[id_] = {k: v for k, v in item.items() if v}
    return saida


def construir(base: Path, saida: Path) -> dict:
    relacionadas = None
    dados = {}
    for plano in _eleitos(base):
        pessoa = _pessoa(saida, plano["ano"], plano["uf"], plano["id_fonte"])
        if pessoa is None:
            continue
        d = plano.get("detalhes") or {}
        item = {"ano": plano["ano"], "cargo": plano["cargo"], "uf": plano["uf"], "sequencial": plano["id_fonte"], "nome": plano.get("nome"),
                "url": plano.get("url"), "paginas": d.get("paginas"), "eixos": d.get("eixos") or []}
        if plano["cargo"] == "PRESIDENTE":
            if relacionadas is None:
                relacionadas = relacoes(base)
            item["relacoes"] = relacionadas if item["eixos"] else {}
        dados[pessoa] = item
    return dados


def salvar(base: Path, saida: Path) -> int:
    dados = construir(base, saida)
    caminho = saida / ARQUIVO
    if dados:
        caminho.write_text(json.dumps(dados, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    else:
        caminho.unlink(missing_ok=True)
    return len(dados)
