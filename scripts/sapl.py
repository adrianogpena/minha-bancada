"""
Acesso à API do SAPL (sistema do Interlegis, igual em todas as Casas que o usam): sessão, paginação e formato das matérias.
Biblioteca, sem execução direta: usada por coletar_estaduais.py, coletar_governadores.py e coletar_prefeituras.py
(os coletores de Câmaras com sistema próprio reaproveitam a sessão).
"""

from pathlib import Path

import requests

import coleta_comum as comum

DADOS = Path(__file__).resolve().parent.parent / "dados" / "estaduais"
TRABALHADORES = 4
RENOVAR_ANO_ANTIGO_DIAS = 7   # projetos de anos anteriores são consultados de novo só de vez em quando


def sessao() -> requests.Session:
    # sessão de coleta_comum: host que para de aceitar conexão sai da coleta em vez de gastar o prazo do job em tentativas
    s = comum.sessao(TRABALHADORES * 2, tentativas=5, bloquear=False)
    s.headers.update({"Accept": "application/json",
                      "User-Agent": "Mozilla/5.0 (compatible; minha-bancada; projeto de transparencia)"})
    return s


S = sessao()


def get(host: str, caminho: str, **params) -> dict:
    comum.checar_prazo()
    r = S.get(f"https://{host}/api/{caminho.strip('/')}/", params=params or None, timeout=60)
    if not r.ok:
        raise RuntimeError(f"HTTP {r.status_code} em {r.url}")
    return r.json()


def paginar(host: str, caminho: str, **params):
    """Percorre todas as páginas de uma listagem do SAPL."""
    pagina = 1
    while pagina:
        d = get(host, caminho, page=pagina, page_size=100, **params)
        yield from d["results"]
        pagina = d["pagination"]["next_page"]


def https(url: str | None) -> str | None:
    return url.replace("http://", "https://", 1) if url else None


def tipos_materia(host: str) -> dict:
    return {t["id"]: {"sigla": t["sigla"], "descricao": t["descricao"]} for t in paginar(host, "materia/tipomaterialegislativa")}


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
