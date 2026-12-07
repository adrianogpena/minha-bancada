"""API do SAPL (sistema do Interlegis, igual em todas as Casas que o usam): chamada, paginação e formato das matérias."""

from collections.abc import Iterator

TRABALHADORES = 4
RENOVAR_ANO_ANTIGO_DIAS = 7   # projetos de anos anteriores são consultados de novo só de vez em quando
CABECALHOS = {"Accept": "application/json"}


def get(coletor, host: str, caminho: str, **params) -> dict:
    return coletor.json(f"https://{host}/api/{caminho.strip('/')}/", params=params or None, headers=CABECALHOS, timeout=60)


def paginar(coletor, host: str, caminho: str, **params) -> Iterator[dict]:
    """Percorre todas as páginas de uma listagem do SAPL."""
    pagina = 1
    while pagina:
        d = get(coletor, host, caminho, page=pagina, page_size=100, **params)
        yield from d["results"]
        pagina = d["pagination"]["next_page"]


def https(url: str | None) -> str | None:
    return url.replace("http://", "https://", 1) if url else None


def tipos_materia(coletor, host: str) -> dict:
    return {t["id"]: {"sigla": t["sigla"], "descricao": t["descricao"]}
            for t in paginar(coletor, host, "materia/tipomaterialegislativa")}


def situacao(m: dict) -> str:
    if m.get("em_tramitacao"):
        return "Em tramitação"
    return (m.get("resultado") or "").strip() or "Tramitação encerrada"


def compactar_materia(m: dict, tipos: dict) -> dict:
    t = tipos.get(m["tipo"], {"sigla": "?", "descricao": "?"})
    return {"tipo": t["sigla"], "tipoDescricao": t["descricao"], "numero": m["numero"], "ano": m["ano"],
            "dataApresentacao": m.get("data_apresentacao"), "ementa": (m.get("ementa") or "").strip(),
            "situacao": situacao(m), "emTramitacao": bool(m.get("em_tramitacao")),
            "linkTexto": https(m.get("texto_original")) or None, "idsAutores": m.get("autores") or []}
