"""Diárias da Assembleia do Rio Grande do Sul, do CSV (ZIP) por ano do pacote "Diárias do Estado" do portal de dados abertos do Estado (CAGE),
https://dados.rs.gov.br/dataset/diarias-do-estado. O arquivo traz todos os órgãos; aqui só `Orgao` = Assembleia e favorecido que casa com o nome de um
deputado (as diárias de assessores "a serviço de deputado" ficam de fora). O `Exercicio` do arquivo é o ano do pagamento: o ano grava por esse ano.

Cada ano é lido por inteiro e troca o anterior; anos anteriores ao passado com arquivo não são baixados de novo.

A lista de deputados vem dos eleitos de 2022 do TSE; `www.al.rs.gov.br` (hoje `ww4.al.rs.gov.br`, só responde a IP do Brasil) não é lido.
Não coletado: a tela "Diárias Assembleia" do transparencia.rs.gov.br é um painel Power BI sem dado na página; os CSV acima são os mesmos dados.
"""

import csv
import re
import zipfile
from io import BytesIO, StringIO

from coleta.adaptadores import ckan
from coleta.estaduais.rs import comum
from coleta.estaduais.rs.comum import UF
from nucleo import normalizar


def arquivos_por_ano(pacote: dict) -> dict:
    """{ano: url do ZIP} dos recursos "Diárias <ano>" do pacote CKAN; aceita o `result` ou a resposta inteira."""
    achados = {}
    for r in pacote.get("result", pacote)["resources"]:
        m = re.search(r"di.rias\s+(\d{4})", r.get("name") or "", re.I)
        if m and (r.get("url") or "").lower().endswith(".zip"):
            achados[int(m.group(1))] = r["url"]
    return achados


def linhas_da_assembleia(texto_csv: str) -> list[dict]:
    """Linhas do CSV cujo órgão é a Assembleia Legislativa."""
    leitor = csv.DictReader(StringIO(texto_csv), delimiter=";")
    return [linha for linha in leitor if (linha.get("Orgao") or "").upper().startswith("ASSEMBLEIA")]


def itens_diarias(coletor, linhas: list[dict], deputados: list[dict]) -> list[dict]:
    ligados = coletor.ligar(sorted({linha["Favorecido"] for linha in linhas}), deputados, uf=UF)
    itens = []
    for linha in linhas:
        if linha["Favorecido"] not in ligados:
            continue
        itens.append({"idDeputado": ligados[linha["Favorecido"]], "data": normalizar.data_br_iso(linha.get("DataInicio"), inteiro=True),
                      "dataFim": normalizar.data_br_iso(linha.get("DataFim"), inteiro=True),
                      "destino": (linha.get("Destino") or "").strip() or None, "motivo": (linha.get("Motivo") or "").strip() or None,
                      "tipo": (linha.get("Tipo") or "").strip() or None, "origem": (linha.get("Origem") or "").strip() or None,
                      "empenho": (linha.get("Empenho") or "").strip() or None, "valor": normalizar.valor_br(linha.get("Valor")), "fonte": comum.PAGINA_DIARIAS})
    itens.sort(key=lambda i: (i["data"] or "", i["idDeputado"]))
    return itens


def ler_zip_csv(conteudo: bytes) -> str:
    z = zipfile.ZipFile(BytesIO(conteudo))
    nome = next(n for n in z.namelist() if n.lower().endswith(".csv"))
    return z.read(nome).decode("cp1252", errors="replace")


def parlamentares(c) -> None:
    deputados = comum.deputados(c)
    if not deputados:
        c.avisar("RS: sem eleitos de 2022 do TSE na base (coletor tse-eleitos)")
        return
    c.substituir("parlamentar", None, [comum.parlamentar(d, n) for n, d in enumerate(deputados)])
    print(f"RS: {len(deputados)} deputados")


def diarias(c) -> None:
    deputados = comum.deputados(c)
    if not deputados:
        return
    pacote = ckan.package_show(c, comum.CKAN_BASE, comum.DATASET)
    for ano, url in sorted(arquivos_por_ano(pacote).items()):
        if ano < comum.PRIMEIRO_ANO or c.ano_encerrado("coleta_arquivo", ano):
            continue
        itens = itens_diarias(c, linhas_da_assembleia(ler_zip_csv(c.baixar(url, timeout=300))), deputados)
        c.substituir("despesa", ano, comum.registros(itens, ano))
        c.gravar([comum.coleta_arquivo(ano, {"coletadoEm": c.hoje.isoformat()})])
        print(f"RS: diárias {ano} {len(itens)} registros")


def etapas(c) -> list:
    return [("deputados", lambda: parlamentares(c)), ("diarias", lambda: diarias(c))]


# ---------------------------------------------------------------- contratos das APIs

def _coletor_de_contrato():
    from coleta.estaduais.rs import Coletor

    return Coletor()


def _buscar_ckan(ctx):
    return _coletor_de_contrato().json(comum.CKAN, timeout=30)


def _buscar_diarias(ctx):
    c = _coletor_de_contrato()
    pacote = c.json(comum.CKAN, timeout=30)
    ano = max(arquivos_por_ano(pacote))
    texto_csv = ler_zip_csv(c.baixar(arquivos_por_ano(pacote)[ano], timeout=300))
    linhas = linhas_da_assembleia(texto_csv)
    cabecalho = texto_csv.split("\n", 1)[0].strip()
    amostra = [";".join(linha.values()) for linha in linhas[:6]]
    return {"ano": ano, "csv": "\n".join([cabecalho, *amostra])}


def conferir_diarias(registro):
    colunas = registro["csv"].split("\n", 1)[0].split(";")
    esperadas = ("Exercicio", "Orgao", "Favorecido", "DataInicio", "DataFim", "Destino", "Tipo", "Motivo", "Valor")
    falhas = [f"CSV de diárias sem a coluna {c}" for c in esperadas if c not in colunas]
    linhas = linhas_da_assembleia(registro["csv"])
    if not linhas:
        falhas.append("nenhuma linha da Assembleia no CSV de diárias")
    for linha in linhas:
        if not normalizar.data_br_iso(linha.get("DataInicio"), inteiro=True) or normalizar.valor_br(linha.get("Valor")) is None:
            falhas.append("diária sem data ou valor legível")
    return falhas, []


CONTRATOS = [
    {"nome": "estadual_rs_ckan", "fonte": comum.CKAN, "buscar": _buscar_ckan, "usados": ["result.resources[].name", "result.resources[].url"]},
    {"nome": "estadual_rs_diarias", "fonte": comum.PAGINA_DIARIAS, "buscar": _buscar_diarias, "html": conferir_diarias},
]
