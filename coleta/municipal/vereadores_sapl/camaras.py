"""Vereadores da legislatura 2025-2028 pelo SAPL de cada Câmara Municipal (sistema do Interlegis).

Descoberta: diretório oficial do Interlegis (`orgaosatendidos?servico=SAPL&uf=<UF>&tipocasa=CM&p=<n>`): Câmara, CNPJ, município e URL do
SAPL (a paginação repete casas; a leitura vai até a página sem cards). Leitura por Câmara, no próprio SAPL:
  /api/parlamentares/legislatura/            -> a legislatura que contém 2025-01-01 (o id muda por instância)
  /api/parlamentares/mandato/?legislatura=ID -> titular x suplente, início e fim do mandato (sem partido)
  /api/parlamentares/parlamentar/            -> nome civil e nome parlamentar (sem CPF)
Limites do SAPL: o suplente aparece com o início da legislatura (não registra a posse real); `ativo` não serve.

A descoberta é relida a cada DESCOBERTA_DIAS; cada Câmara só é relida depois de REVISITA_DIAS, escalonada por crc32 da URL, e as sem SAPL em uso a
cada REVISITA_VAZIA_DIAS. Uma Câmara que falha não derruba as outras: guarda o erro e mantém os itens anteriores.
"""

import re
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from urllib.parse import urlsplit

from coleta.adaptadores import sapl
from coleta.base import PrazoEsgotado
from coleta.municipal.vereadores.comum import INICIO_LEGISLATURA, ColetaArquivo, iso, municipio_da_camara
from coleta.municipal.vereadores_sapl import comum
from coleta.municipal.vereadores_sapl.comum import Camara, Leitura, mandato, trocar
from nucleo.esquemas import Parlamentar


# ------------------------------------------------------------------ descoberta

def _texto(trecho: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", trecho)).strip()


def camaras_da_pagina(html: str) -> tuple[list[dict], int]:
    """Cards do Interlegis com serviço SAPL: nome, cnpj, município, url (https, sem barra final)."""
    achadas = []
    cards = html.split('<div class="orgao-atendido">')[1:]
    for card in cards:
        nome = re.search(r'font-weight:bold;margin-bottom:3px;">([^<]+)</div>', card)
        cnpj = re.search(r"(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})", card)
        local = re.search(r"\d{5}-\d{3} - ([^<,]+), ([A-Z]{2})</div>", card)
        servico = next((linha for linha in re.findall(r"<tr[^>]*>(.*?)</tr>", card, re.S)
                        if _texto(linha).startswith("SAPL ") and "http" in linha), None)
        if not (nome and cnpj and servico):
            continue
        url = re.search(r'https?://[^"\'<\s]+', servico)
        if not url:
            continue
        base = urlsplit(url[0])
        achadas.append({"nome": _texto(nome[1]), "cnpj": cnpj[1], "municipio": local[1].strip() if local else municipio_da_camara(_texto(nome[1])),
                        "url": f"https://{base.netloc}"})
    return achadas, len(cards)


def descobrir(c, uf: str) -> list[dict]:
    achadas: dict = {}
    for pagina in range(1, comum.PAGINAS_MAX + 1):
        r = c.get(comum.INTERLEGIS, params={"servico": "SAPL", "uf": uf, "tipocasa": "CM", "p": pagina}, timeout=60)
        da_pagina, total_cards = camaras_da_pagina(r.text)
        if not total_cards:
            break
        achadas.update({x["cnpj"]: x for x in da_pagina})
    return sorted(achadas.values(), key=lambda x: (x["municipio"] or "", x["cnpj"]))


# ------------------------------------------------------------------ leitura de uma Câmara

def legislatura_atual(legislaturas: list[dict]) -> dict | None:
    for leg in legislaturas:
        if (iso(leg.get("data_inicio")) or "9") <= INICIO_LEGISLATURA <= (iso(leg.get("data_fim")) or ""):
            return leg
    return None


def itens_camara(camara: dict, legislatura: dict, mandatos: list[dict], parlamentares: list[dict]) -> list[dict]:
    """Um item por mandato. `afastamento`: fim do mandato quando é anterior ao fim da legislatura ou há causa de fim registrada."""
    por_id = {p["id"]: p for p in parlamentares}
    fim_legislatura = iso(legislatura.get("data_fim"))
    itens = []
    for m in mandatos:
        p = por_id.get(m.get("parlamentar")) or {}
        nome = (p.get("nome_completo") or p.get("nome_parlamentar") or "").strip()
        if not nome:
            continue
        fim = iso(m.get("data_fim_mandato"))
        inicio = iso(m.get("data_inicio_mandato"))
        if (fim and fim < INICIO_LEGISLATURA) or (inicio and fim_legislatura and inicio > fim_legislatura):
            continue    # o filtro `legislatura` de algumas instâncias devolve mandatos de outras legislaturas (Ponte Nova, MG: 2009-2012)
        saiu = bool(m.get("tipo_causa_fim_mandato")) or bool(fim and fim_legislatura and fim < fim_legislatura)
        itens.append({"municipio": camara["municipio"], "camara": camara["url"], "nome": nome,
                      "nomeParlamentar": (p.get("nome_parlamentar") or "").strip() or None, "cargo": "VEREADOR",
                      "idParlamentar": m.get("parlamentar"), "titular": bool(m.get("titular")),
                      "ingresso": iso(m.get("data_inicio_mandato")), "afastamento": fim if saiu else None})
    return sorted(itens, key=lambda i: (i["ingresso"] or "", i["nome"], i["idParlamentar"] or 0))


def ler_camara(c, camara: dict) -> list[dict] | None:
    """Itens da legislatura atual; None quando o SAPL não tem a legislatura (instância vazia ou sem uso)."""
    host = urlsplit(camara["url"]).netloc
    legislatura = legislatura_atual(list(sapl.paginar(c, host, "parlamentares/legislatura")))
    if not legislatura:
        return None
    mandatos = list(sapl.paginar(c, host, "parlamentares/mandato", legislatura=legislatura["id"]))
    if not mandatos:
        return None
    return itens_camara(camara, legislatura, mandatos, list(sapl.paginar(c, host, "parlamentares/parlamentar")))


# ------------------------------------------------------------------ coleta por UF

def vencida(entrada: dict | None, url: str, hoje: date) -> bool:
    """Relê quando nunca lida, ou depois de REVISITA_DIAS (REVISITA_VAZIA_DIAS se vazia; no dia seguinte se deu erro), escalonado por crc32 da URL."""
    if not entrada or not entrada.get("lidoEm"):
        return True
    if entrada.get("erro"):
        return entrada["lidoEm"] < hoje.isoformat()
    dias = comum.REVISITA_DIAS if entrada.get("itens") else comum.REVISITA_VAZIA_DIAS
    dias = max(1, dias - zlib.crc32(url.encode()) % dias)
    return hoje - date.fromisoformat(entrada["lidoEm"]) >= timedelta(days=dias)


def _item(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"municipio": d.get("municipio"), "camara": d.get("camara"), "nome": r["nome"], "nomeParlamentar": d.get("nomeParlamentar"),
            "cargo": d.get("cargo"), "idParlamentar": d.get("idParlamentar"), "titular": d.get("titular"), "ingresso": d.get("ingresso"),
            "afastamento": d.get("afastamento")}


def chave_item(i: dict) -> tuple:
    return (i["ingresso"] or "", i["nome"], i["idParlamentar"] or 0)


def camaras_gravadas(c, uf: str) -> tuple[dict | None, list[dict]]:
    """(leitura do cadastro de Câmaras, Câmaras descobertas) da UF, como estavam em `camaras_sapl.json`."""
    coleta = next((r for r in c.armazem.ler(c.CHAVE, "coleta_arquivo") if r["arquivo"] == "camaras_sapl" and r["uf"] == uf), None)
    camaras = [{"nome": r["nome"], "cnpj": r["cnpj"], "municipio": r.get("municipio"), "url": r["url"]}
               for r in c.armazem.ler(c.CHAVE, "camara") if r["uf"] == uf]
    return coleta, sorted(camaras, key=lambda x: (x["municipio"] or "", x["cnpj"]))


def leituras_gravadas(c, uf: str) -> dict[str, dict]:
    """{url do SAPL: entrada} como estava em `vereadores_sapl.json` (com `itens`)."""
    itens: dict[str, list] = {}
    for r in c.armazem.ler(c.CHAVE, "parlamentar"):
        if r["uf"] == uf:
            itens.setdefault((r.get("detalhes") or {}).get("camara"), []).append(_item(r))
    guardado = {}
    for r in c.armazem.ler(c.CHAVE, "leitura"):
        if r["uf"] == uf:
            guardado[r["url"]] = {"municipio": r.get("municipio"), "nome": r["nome"], "cnpj": r["cnpj"], "lidoEm": r["lido_em"],
                                  "itens": sorted(itens.get(r["url"], []), key=chave_item), **({"erro": r["erro"]} if r.get("erro") else {})}
    return guardado


def coletar_uf(c, uf: str) -> None:
    hoje = c.hoje
    coleta, camaras = camaras_gravadas(c, uf)
    if not coleta or hoje - date.fromisoformat(coleta["coletado_em"]) >= timedelta(days=comum.DESCOBERTA_DIAS):
        camaras = descobrir(c, uf)
        trocar(c, Camara, "camara", uf, [Camara(fonte_id=comum.F_INTERLEGIS, id_fonte=x["cnpj"], url=x["url"], uf=uf, nome=x["nome"], cnpj=x["cnpj"],
                                                municipio=x["municipio"]) for x in camaras])
        c.gravar([ColetaArquivo(fonte_id=comum.F_INTERLEGIS, id_fonte=f"camaras_sapl-{uf}", arquivo="camaras_sapl", uf=uf, coletado_em=hoje.isoformat())])
    guardado = leituras_gravadas(c, uf)
    pendentes = [x for x in camaras if vencida(guardado.get(x["url"]), x["url"], hoje)]

    def uma(camara):
        try:
            return camara, ler_camara(c, camara), None
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            return camara, None, f"{type(e).__name__}: {e}"[:200]

    novos = {x["url"]: guardado[x["url"]] for x in camaras if x["url"] in guardado}
    erros = 0
    try:
        with ThreadPoolExecutor(comum.TRABALHADORES) as pool:
            for camara, itens, erro in pool.map(uma, pendentes):
                antigo = guardado.get(camara["url"]) or {}
                if erro:
                    erros += 1
                novos[camara["url"]] = {"municipio": camara["municipio"], "nome": camara["nome"], "cnpj": camara["cnpj"], "lidoEm": hoje.isoformat(),
                                        "itens": antigo.get("itens", []) if erro else (itens or []), **({"erro": erro} if erro else {})}
    except PrazoEsgotado:
        c.avisar(f"{uf}: prazo esgotado; as Câmaras já lidas ficam guardadas")
    trocar(c, Leitura, "leitura", uf, [
        Leitura(fonte_id=comum.F_SAPL, id_fonte=url, url=url, uf=uf, nome=e["nome"], cnpj=e["cnpj"], municipio=e.get("municipio"), lido_em=e["lidoEm"],
                erro=e.get("erro")) for url, e in novos.items()])
    trocar(c, Parlamentar, "parlamentar", uf, [mandato(uf, i) for e in novos.values() for i in e["itens"]])
    c.gravar([ColetaArquivo(fonte_id=comum.F_SAPL, id_fonte=f"vereadores_sapl-{uf}", arquivo="vereadores_sapl", uf=uf, coletado_em=hoje.isoformat())])
