"""Parte legislativa da Câmara Legislativa do DF (CLDF): deputados distritais e proposições.

Porte de `scripts/coletar_estadual_df.py`. A CLDF não usa SAPL.

- `deputados`: eleitos de 2022 do TSE (`coletor.deputados_do_tse`, cargo "DEPUTADO DISTRITAL"). Troca a lista toda; sem eleitos, só avisa e mantém a anterior.
- `proposições` (PLE, `https://ple.cl.df.gov.br/pleservico/api/public`, sem chave): de 2023 em diante, só PL, PLC, PEL, PDL e PR com deputado distrital na `autoria`
  (Poder Executivo, Mesa, comissões e outros órgãos ficam fora). `etapa` é a fase, não o resultado: vira `situacao` e `emTramitacao` fica nulo. O link é o documento
  principal (`#/visualizar-documento/<id>`), a única página pública (a da proposição pede login). Ano anterior ao passado já lido não é relido; o ano lido de novo
  não busca outra vez o link do documento que já tem. A lista tem de vir completa (`totalElements`), senão o ano anterior fica.
"""

import re
import time

from coleta.base import PrazoEsgotado
from coleta.estaduais.df import comum
from coleta.estaduais.df.comum import DOCUMENTOS_PLE, FILTRO_PLE, PAGINA_DOCUMENTO_PLE, PLE, PRIMEIRO_ANO, UF, compactar

TIPOS_PLE = ("Projeto de Lei", "Projeto de Lei Complementar", "Proposta de Emenda à Lei Orgânica", "Projeto de Decreto Legislativo", "Projeto de Resolução")
TIPOS_DOCUMENTO_PLE = (25, 66, 77)   # id do tipo de documento (`/public/tipo-documento/ativas`) de PL, PLC e PDL; PEL e PR ficam sem lista própria
LINKS_UM_A_UM = 40   # até tantos links faltando, cada um vem do próprio `idProposicao`; acima disso lê-se a lista dos documentos
TENTATIVAS = 3
ESPERA_ERRO = 3   # segundos de espera por tentativa (3, 6...)
_SIGLA_PLE = re.compile(r"([A-Z]+) (\d+)/(\d{4})")
_AUTOR_DEPUTADO = re.compile(r"Deputad[oa]\s")


# ---------------------------------------------------------------- deputados

def deputados(c) -> None:
    lista = c.deputados_do_tse(UF)
    if not lista:
        c.avisar("DF: sem eleitos de 2022 do TSE para deputado distrital; mantém a lista anterior")
        return
    c.substituir("parlamentar", None, [comum.parlamentar(d, n) for n, d in enumerate(lista)])
    print(f"DF: {len(lista)} deputados")


# ---------------------------------------------------------------- proposições (PLE, API pública sem chave)

def _post_ple(c, url: str, corpo: dict):
    for n in range(TENTATIVAS):
        try:
            return c.post(url, json=corpo, timeout=90).json()
        except (OSError, ValueError):
            if n == TENTATIVAS - 1:
                raise
            time.sleep(ESPERA_ERRO * (n + 1))


def _paginas_ple(c, url: str, corpo: dict, ordem: str) -> list[dict]:
    """Todas as páginas (2000 itens) de uma consulta; confere que a quantidade lida é o `totalElements` (filtro desconhecido a API ignora)."""
    achados, pagina = {}, 0
    while True:
        r = _post_ple(c, f"{url}?page={pagina}&size=2000&sort={ordem}", corpo)
        for item in r["content"]:
            achados[item["id"]] = item
        pagina += 1
        if pagina >= r["totalPages"]:
            break
    if len(achados) != r["totalElements"]:
        raise RuntimeError(f"lista incompleta: {len(achados)} de {r['totalElements']}")
    return list(achados.values())


def proposicoes_ple(c, ano: int, tipo: str) -> list[dict]:
    itens = _paginas_ple(c, FILTRO_PLE, {"ano": ano, "tipoProposicao": tipo}, "id,desc")
    if any(i.get("tipoProposicao") != tipo for i in itens):
        raise RuntimeError(f"filtro por tipo ignorado ({tipo})")
    return itens


def autores_ple(autoria) -> list[str]:
    """Os deputados de `autoria` ("Deputado A, Deputada B"; Poder Executivo, Mesa, comissões e outros órgãos ficam fora; o nome de deputado não tem vírgula, então o
    que vem depois dela, mesmo sem "Deputado", é outro autor e fica fora)."""
    partes = [a.split(",")[0].strip() for a in re.split(r",\s*(?=Deputad[oa]\s)", autoria or "")]
    return list(dict.fromkeys(a for a in partes if _AUTOR_DEPUTADO.match(a)))


def itens_proposicoes_ple(c, itens: list[dict], deputados_: list[dict], links: dict) -> tuple[dict, dict]:
    """({id: matéria}, {nome do autor: id do deputado}) só das proposições com ao menos um deputado distrital como autor. `links` {id: url do documento} (id sem link
    fica sem)."""
    autores = {i["id"]: autores_ple(i.get("autoria")) for i in itens}
    ligados = c.ligar([a for nomes in autores.values() for a in nomes], deputados_, uf=UF)
    saida = {}
    for i in itens:
        m = _SIGLA_PLE.fullmatch(i.get("siglaNumeroAno") or "")
        ids_dep = list(dict.fromkeys(ligados[a] for a in autores[i["id"]] if a in ligados))
        if not m or not ids_dep:
            continue
        link = links.get(i["id"])
        saida[str(i["id"])] = {
            "tipo": m[1], "tipoDescricao": i["tipoProposicao"], "numero": int(m[2]), "ano": int(m[3]), "dataApresentacao": i.get("dataLeitura"),
            "ementa": compactar(i.get("ementa")), "situacao": compactar((i.get("etapa") or "").split(",")[0]), "emTramitacao": None,
            "linkTexto": link, "idsAutores": autores[i["id"]], "idsDeputados": ids_dep, "fonte": link or PLE}
    return saida, ligados


def links_documentos_ple(c, faltam: list[dict]) -> dict:
    """{idProposicao: URL do documento principal (o de mesmo tipo da proposição, o de menor id)} das proposições de `faltam`."""
    docs = {}
    if len(faltam) > LINKS_UM_A_UM:
        for tipo in TIPOS_DOCUMENTO_PLE:
            for d in _paginas_ple(c, DOCUMENTOS_PLE, {"idTipoDocumento": tipo}, "id,asc"):
                docs.setdefault(d["idProposicao"], d["id"])
    for i in faltam:
        if i["id"] in docs:
            continue
        try:
            achados = _post_ple(c, f"{DOCUMENTOS_PLE}?page=0&size=100", {"idProposicao": i["id"]})["content"]
        except (OSError, ValueError, KeyError) as e:
            c.avisar(f"DF: documento da proposição {i['id']}: {e}")
            continue
        ids_doc = [d["id"] for d in achados if d.get("idProposicao") == i["id"] and d.get("nomeTipoDocumento") == i["tipoProposicao"]]
        if ids_doc:
            docs[i["id"]] = min(ids_doc)
    return {k: f"{PAGINA_DOCUMENTO_PLE}{v}" for k, v in docs.items()}


def proposicoes(c) -> None:
    lista = comum.deputados(c)
    if not lista:
        c.avisar("DF: proposições: sem deputados gravados (etapa deputados)")
        return
    for ano in range(PRIMEIRO_ANO, c.hoje.year + 1):
        if comum.encerrado(c, "materias", ano):
            continue
        try:
            itens = [i for tipo in TIPOS_PLE for i in proposicoes_ple(c, ano, tipo)]
            antes = {r["id_fonte"]: (r.get("detalhes") or {}).get("linkTexto") for r in c.armazem.ler(c.CHAVE, "proposicao", ano)}
            com_deputado = [i for i in itens if autores_ple(i.get("autoria"))]
            links = {i["id"]: antes[str(i["id"])] for i in com_deputado if antes.get(str(i["id"]))}
            faltam = [i for i in com_deputado if i["id"] not in links and _SIGLA_PLE.fullmatch(i.get("siglaNumeroAno") or "")]
            if faltam:
                links.update(links_documentos_ple(c, faltam))
            materias, ligados = itens_proposicoes_ple(c, itens, lista, links)
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001 - lista incompleta ou fora do ar: o arquivo anterior fica
            c.avisar(f"DF: proposições {ano}: {e}; mantém o arquivo anterior")
            continue
        c.substituir("proposicao", ano, [comum.proposicao(k, m, ligados) for k, m in materias.items()])
        c.gravar([comum.coleta_arquivo("materias", ano, c.hoje)])
        print(f"DF: {ano} proposições {len(materias)} (de {len(itens)} de projeto)")


def etapas(c) -> list:
    return [("deputados", lambda: deputados(c)), ("proposições", lambda: proposicoes(c))]


# ---------------------------------------------------------------- contrato da API

def _buscar_proposicoes(ctx):
    from coleta.estaduais.df import Coletor

    c = Coletor()
    return _post_ple(c, f"{FILTRO_PLE}?page=0&size=3&sort=id,desc", {"ano": c.hoje.year, "tipoProposicao": "Projeto de Lei"})


CONTRATOS_LEGISLATIVO = [
    {"nome": "estadual_df_proposicoes", "fonte": FILTRO_PLE, "buscar": _buscar_proposicoes,
     "usados": ["content[].id", "content[].tipoProposicao", "content[].siglaNumeroAno", "content[].ementa", "content[].autoria", "content[].dataLeitura",
                "content[].etapa", "totalElements", "totalPages"]},
]
