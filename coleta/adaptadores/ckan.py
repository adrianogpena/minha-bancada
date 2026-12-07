"""Portais de dados abertos CKAN (dados.ba.gov.br, dados.es.gov.br, dados.rs.gov.br, dados.df.gov.br): descrição do conjunto e CSV.

O CKAN da BA não envia o certificado intermediário (Sectigo OV R36): o coletor declara a cadeia em `CADEIAS[host]` e a base a usa
como `verify=`, então aqui basta chamar `coletor.get/baixar`.
"""

import csv
import io


def package_show(coletor, base: str, dataset: str) -> dict:
    """`result` de /api/3/action/package_show (nome, recursos com `url`, `format`, `last_modified`)."""
    d = coletor.json(f"{base.rstrip('/')}/api/3/action/package_show", params={"id": dataset}, timeout=60)
    if not d.get("success"):
        raise RuntimeError(f"CKAN {base}: package_show {dataset} sem sucesso")
    return d["result"]


def recursos(pacote: dict, formato: str = "CSV") -> list[dict]:
    return [r for r in pacote.get("resources", []) if (r.get("format") or "").upper() == formato.upper() and r.get("url")]


def decodificar(conteudo: bytes, encoding: str | None = None) -> str:
    """Texto do arquivo: o `encoding` dado; sem ele, UTF-8 (com ou sem BOM) e, se não servir, cp1252."""
    if encoding:
        return conteudo.decode(encoding, errors="replace")
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252", errors="replace")


def recurso_csv(coletor, url: str, encoding: str | None = None, delimitador: str | None = None) -> list[dict]:
    """Linhas do CSV como dicts crus (cabeçalho da fonte). Delimitador: o dado ou o detectado entre `;` `,` e tabulação."""
    texto = decodificar(coletor.baixar(url, timeout=180), encoding)
    if delimitador is None:
        cabecalho = texto.split("\n", 1)[0]
        delimitador = max(";,\t", key=cabecalho.count)
    return list(csv.DictReader(io.StringIO(texto), delimiter=delimitador))
