"""Portal da Transparência da Assembleia do MT (eloweb: https://almt.eloweb.net/portaltransparencia/1/).

A API JSON que o próprio portal consome (`portaltransparencia-api/api`) pede os cabeçalhos `entidade` e `exercicio` e pagina em
`content` / `last`. Devolve os dicts crus.
"""

HOST = "almt.eloweb.net"
PORTAL = f"https://{HOST}/portaltransparencia/1/"
API = f"https://{HOST}/portaltransparencia-api/api"
ENTIDADE = 1
PAGINA = 500
CONTRATOS_POR_PAGINA = 200
TIPO_ATO = {"contrato": 1, "ata_registro": 2}


def cabecalhos(ano: int, entidade: int = ENTIDADE) -> dict:
    return {"Accept": "application/json", "entidade": str(entidade), "exercicio": str(ano)}


def consulta(coletor, caminho: str, ano: int, ignorar_404: bool = False, **params):
    """JSON de um endpoint do eloweb no exercício; `ignorar_404`: devolve {} (módulo sem dados no ano)."""
    try:
        return coletor.json(f"{API}{caminho}", params=params or None, headers=cabecalhos(ano), timeout=60)
    except Exception as e:
        if ignorar_404 and getattr(getattr(e, "response", None), "status_code", None) == 404:
            return {}
        raise


def paginar(coletor, caminho: str, ano: int, tamanho: int = PAGINA, **params) -> list[dict]:
    """Todas as páginas (`page` a partir de 0, `size`) de uma listagem: lista de `content`."""
    pagina, tudo = 0, []
    while True:
        r = consulta(coletor, caminho, ano, entidade=ENTIDADE, exercicio=ano, page=pagina, size=tamanho, **params)
        tudo += r["content"]
        if r.get("last", True) or not r["content"]:
            return tudo
        pagina += 1


def servidores(coletor, ano: int, **filtro) -> list[dict]:
    """`cargo="DEPUTADO"` para os deputados; `lotacao="GAB"` para os gabinetes."""
    return paginar(coletor, "/servidores", ano, **filtro)


def diarias(coletor, ano: int) -> list[dict]:
    return paginar(coletor, "/diarias", ano, dataInicial=f"{ano}-01-01", dataFinal=f"{ano}-12-31")


def contratos(coletor, ano: int) -> list[dict]:
    """Contratos e atas de registro de preço (`tipoAto=2`) do ano."""
    return paginar(coletor, "/contratos", ano, tamanho=CONTRATOS_POR_PAGINA)


def link_arquivo(id_arquivo, ano: int) -> str:
    return f"{API}/files/arquivo/{id_arquivo}?entidade={ENTIDADE}&exercicio={ano}"


def arquivos_do_contrato(coletor, ano: int, contrato, tipo: str = "contrato") -> list[dict]:
    """[{idArquivo, nomeArquivo, dataPublicacao}] do contrato (`tipo`: "contrato" ou "ata_registro")."""
    r = consulta(coletor, "/contratos/arquivos", ano, entidade=ENTIDADE, exercicio=ano, contrato=contrato, tipoAto=TIPO_ATO[tipo])
    return r if isinstance(r, list) else []
