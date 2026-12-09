"""site/dados/plano_governo.json: o plano de governo do candidato a presidente eleito e, para cada proposta que ele enviou ao Congresso,
a que eixo do plano o assunto se liga (tema oficial da Câmara, grau 1; ministério ou órgão beneficiado, grau 2). Só mostra relação de
assunto, sem dizer se o ato segue ou contraria o plano (regras em `nucleo.regras_plano`).

Chave do arquivo: id da pessoa no núcleo (`pes_...`), que serve às fichas de 2022 e de 2026 do mesmo político.
"""

import json
from pathlib import Path

from nucleo import regras_plano
from nucleo.armazem import Armazem
from nucleo.regras_ministerios import PASTAS

ARQUIVO = "plano_governo.json"


def _eleito(base: Path) -> dict | None:
    eleitos = [r for r in Armazem(base).ler("tse-planos", "plano_governo")
               if r.get("cargo") == "PRESIDENTE" and (r.get("situacao") or "").upper().startswith("ELEITO") and "NÃO" not in r["situacao"].upper()]
    return max(eleitos, key=lambda r: r.get("ano") or 0) if eleitos else None


def _pessoa(saida: Path, ano: int, sequencial: str) -> str | None:
    arquivo = saida / "p" / "t" / str(ano) / "BR.json"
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
    plano = _eleito(base)
    if plano is None:
        return {}
    pessoa = _pessoa(saida, plano["ano"], plano["id_fonte"])
    if pessoa is None:
        return {}
    d = plano.get("detalhes") or {}
    return {pessoa: {"ano": plano["ano"], "sequencial": plano["id_fonte"], "nome": plano.get("nome"), "url": plano.get("url"),
                     "paginas": d.get("paginas"), "eixos": d.get("eixos") or [], "relacoes": relacoes(base) if d.get("eixos") else {}}}


def salvar(base: Path, saida: Path) -> int:
    dados = construir(base, saida)
    caminho = saida / ARQUIVO
    if dados:
        caminho.write_text(json.dumps(dados, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    else:
        caminho.unlink(missing_ok=True)
    return len(dados)
