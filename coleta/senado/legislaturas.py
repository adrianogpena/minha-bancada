"""Quem exerceu mandato na Câmara e no Senado desde a 55ª legislatura (2015), para ligar o autor de emenda que saiu do cargo.

Fontes, sem chave: Dados Abertos da Câmara (lista de deputados por legislatura e o arquivo com todos os deputados, que tem o nome civil
e o nascimento) e do Senado (senadores em exercício por legislatura; o nascimento só vem no detalhe de cada um).
Grava `legislatura_parlamentar` (um registro por deputado e por senador) e `legislaturas_meta` (data da coleta e legislaturas encerradas).
A ligação com as pessoas é feita em `nucleo.identidades`.

Leitura incremental: legislatura encerrada da Câmara não é baixada de novo; o arquivo de todos os deputados só é baixado quando há
deputado sem nome civil guardado, e o detalhe do senador só para quem ainda não foi lido. A lista do Senado é um pedido só.
"""

import re
from datetime import date

from coleta.base import PrazoEsgotado
from coleta.senado.parsers import lista
from coleta.senado.registros import (
    CAMARA_API, CAMARA_TODOS, CHAVE, F_LEG_CAMARA, F_LEG_META, F_LEG_SENADO, PAGINA_SENADOR, SENADO, LegislaturaParlamentar, LegislaturasMeta,
    legislatura_encerrada, legislaturas)

JSON = {"Accept": "application/json"}
POR_PAGINA = 100
LIMITE_PAGINAS = 40   # uma legislatura tem cerca de 12 páginas; mais que isto é laço na paginação


def _data_iso(texto: str | None) -> str | None:
    return texto if texto and re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto) else None


def _ordenar(itens) -> list[dict]:
    return sorted(({**x, "nomes": sorted(x["nomes"]), "vinculos": sorted(list(v) for v in x["vinculos"])} for x in itens), key=lambda x: int(x["id"]))


def deputados_da_legislatura(c, legislatura: int) -> list[dict]:
    saida = []
    for pagina in range(1, LIMITE_PAGINAS + 1):
        itens = c.json(f"{CAMARA_API}/deputados", headers=JSON, timeout=60,
                       params={"idLegislatura": legislatura, "itens": POR_PAGINA, "pagina": pagina})["dados"]
        saida += itens
        if len(itens) < POR_PAGINA:
            return saida
    raise RuntimeError(f"paginação da {legislatura}ª legislatura não terminou")


def coletar_camara(c, hoje: date, anterior: list[dict], ja_encerradas: set) -> tuple[list[dict], set]:
    """(deputados, legislaturas encerradas já lidas)."""
    deputados = {d["id"]: {**d, "nomes": set(d["nomes"]), "vinculos": {tuple(v) for v in d["vinculos"]}} for d in anterior}
    lidas = set(ja_encerradas)
    for leg in legislaturas(hoje):
        if leg in lidas:
            continue
        itens = deputados_da_legislatura(c, leg)
        for d in deputados.values():
            if itens:
                d["vinculos"] = {v for v in d["vinculos"] if v[1] != leg}
        for i in itens:   # a lista repete o deputado a cada troca de partido
            d = deputados.setdefault(str(i["id"]), {"id": str(i["id"]), "nomes": set(), "vinculos": set()})
            d["nomes"].add(" ".join(i["nome"].split()))
            d["vinculos"].add((i["siglaUf"], leg))
        if itens and legislatura_encerrada(leg, hoje):
            lidas.add(leg)
    if any(not d.get("nomeCivil") for d in deputados.values()):
        todos = c.json(CAMARA_TODOS, timeout=180)["dados"]
        por_id = {x["uri"].rsplit("/", 1)[1]: x for x in todos}
        for did, d in deputados.items():
            x = por_id.get(did)
            if x and not d.get("nomeCivil") and x.get("nomeCivil"):
                d["nomeCivil"] = " ".join(x["nomeCivil"].split())
                if _data_iso(x.get("dataNascimento")):
                    d["nascimento"] = x["dataNascimento"]
                if x.get("nome"):
                    d["nomes"].add(" ".join(x["nome"].split()))
    return _ordenar(d for d in deputados.values() if d["vinculos"]), lidas


def senadores_em_exercicio(c, hoje: date) -> list[dict]:
    """Quem exerceu o mandato nas legislaturas coletadas, ainda sem nascimento."""
    todas = legislaturas(hoje)
    resposta = c.json(f"{SENADO}/senador/lista/legislatura/{todas[0]}/{todas[-1]}", headers=JSON, params={"exercicio": "S"}, timeout=120)
    saida = []
    for x in lista(resposta["ListaParlamentarLegislatura"]["Parlamentares"]["Parlamentar"]):
        ident = x["IdentificacaoParlamentar"]
        vinculos = set()
        for m in lista((x.get("Mandatos") or {}).get("Mandato")):
            for chave in ("PrimeiraLegislaturaDoMandato", "SegundaLegislaturaDoMandato"):
                leg = int((m.get(chave) or {}).get("NumeroLegislatura") or 0)
                if leg in todas and m.get("UfParlamentar"):
                    vinculos.add((m["UfParlamentar"], leg))
        civil = " ".join((ident.get("NomeCompletoParlamentar") or "").split())
        if civil and vinculos:
            saida.append({"id": str(ident["CodigoParlamentar"]), "nomeCivil": civil,
                          "nomes": {" ".join(ident["NomeParlamentar"].split())}, "vinculos": vinculos})
    return saida


def nascimento_senador(c, codigo: str) -> str | None:
    detalhe = c.json(f"{SENADO}/senador/{codigo}", headers=JSON)["DetalheParlamentar"]["Parlamentar"]
    return _data_iso((detalhe.get("DadosBasicosParlamentar") or {}).get("DataNascimento"))


def coletar_senado(c, hoje: date, anterior: list[dict]) -> list[dict]:
    """`nascimento` vazio ("") marca o detalhe já lido que não traz a data; sem a chave, a leitura falhou e é refeita."""
    lidos = {x["id"]: x["nascimento"] for x in anterior if "nascimento" in x}
    senadores = senadores_em_exercicio(c, hoje)
    if not senadores:
        raise RuntimeError("lista de senadores por legislatura vazia")
    for x in senadores:
        if x["id"] in lidos:
            x["nascimento"] = lidos[x["id"]]
            continue
        try:
            x["nascimento"] = nascimento_senador(c, x["id"]) or ""
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            c.avisar(f"nascimento do senador {x['id']}: {e}")
    return _ordenar(senadores)


# ---------------------------------------------------------------- armazém

def _registro(casa: str, x: dict) -> LegislaturaParlamentar:
    camara = casa == "camara"
    return LegislaturaParlamentar(
        fonte_id=F_LEG_CAMARA if camara else F_LEG_SENADO, id_fonte=x["id"], casa=casa,
        url=f"https://www.camara.leg.br/deputados/{x['id']}" if camara else f"{PAGINA_SENADOR}/{x['id']}",
        nome_civil=x.get("nomeCivil"), nascimento=x.get("nascimento"), nomes=x.get("nomes", []), vinculos=x.get("vinculos", []))


def dicionario(r: dict) -> dict:
    """Registro guardado -> item de legislaturas.json."""
    saida = {"id": r["id_fonte"]}
    if r.get("nome_civil") is not None:
        saida["nomeCivil"] = r["nome_civil"]
    if r.get("nascimento") is not None:
        saida["nascimento"] = r["nascimento"]
    return {**saida, "nomes": r.get("nomes", []), "vinculos": r.get("vinculos", [])}


def ler(armazem) -> dict:
    """{camara: [...], senado: [...], encerradas: [...], coletadoEm} guardados (o formato de legislaturas.json)."""
    saida: dict = {"camara": [], "senado": []}
    for r in armazem.ler(CHAVE, "legislatura_parlamentar"):
        saida[r["casa"]].append(dicionario(r))
    for r in armazem.ler(CHAVE, "legislaturas_meta"):
        saida["encerradas"] = r.get("encerradas", [])
        if r.get("coletado_em"):
            saida["coletadoEm"] = r["coletado_em"]
    return saida


def gravar(c, saida: dict) -> None:
    c.substituir("legislatura_parlamentar", None, [_registro(casa, x) for casa in ("camara", "senado") for x in saida.get(casa, [])])
    c.substituir("legislaturas_meta", None, [LegislaturasMeta(
        fonte_id=F_LEG_META, id_fonte="meta", coletado_em=saida.get("coletadoEm"), encerradas=saida.get("encerradas", []))])


def coletar(c) -> dict:
    """A falha de uma Casa vira aviso e mantém o que estava guardado dela."""
    hoje = c.hoje
    saida = ler(c.armazem)
    try:
        saida["camara"], lidas = coletar_camara(c, hoje, saida["camara"], set(saida.get("encerradas", [])))
        saida["encerradas"] = sorted(lidas)
        saida["coletadoEm"] = hoje.isoformat()
        gravar(c, saida)
    except PrazoEsgotado:
        raise
    except Exception as e:  # noqa: BLE001
        c.avisar(f"legislaturas da Câmara: {e}")
    try:
        saida["senado"] = coletar_senado(c, hoje, saida["senado"])
        saida["coletadoEm"] = hoje.isoformat()
        gravar(c, saida)
    except PrazoEsgotado:
        raise
    except Exception as e:  # noqa: BLE001
        c.avisar(f"legislaturas do Senado: {e}")
    return saida
