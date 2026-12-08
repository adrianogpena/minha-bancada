"""Vereadores em exercício (inclui suplentes que assumiram), a partir da folha de pessoal que o Tribunal de Contas publica.

Fontes abertas e lidas aqui (levantamento em docs/levantamento_vereadores_tce.md):
  - PE: TCE-PE, Dados Abertos (Sagres Pessoal), `ListaServidores` filtrada por cargo VEREADOR
    Uma linha por mandato, com ingresso e afastamento (o afastamento falta enquanto o mandato corre). Sem partido.
  - PB: TCE-PB, arquivos de servidores no bucket público https://download.tce.pb.gov.br/dados-abertos/
    `dados-por-municipio/<código>/servidores/servidores-<ano>.zip` (CSV de folha: uma linha por mês e matrícula). Só as linhas
    de cargo eletivo VEREADOR entram; ingresso = menor data de admissão, primeiro e último mês em que aparece na folha.
    Sem partido nem data de afastamento: quem some da folha tem `ultimoMes` anterior ao mês mais recente coletado.

O nome e o cargo ficam como a fonte publica (cargo normalizado para VEREADOR); o CPF só entra mascarado (`***.ddd.ddd-**`).
"""

import csv
import re
import xml.etree.ElementTree as ET
import zipfile
from calendar import monthrange
from io import BytesIO, StringIO

from coleta.municipal.vereadores import comum
from coleta.municipal.vereadores.comum import cpf_mascarado, iso, municipio_da_camara
from nucleo.esquemas import Parlamentar


# ------------------------------------------------------------------ registros

def registro_pe(item: dict) -> Parlamentar:
    detalhes = {k: item.get(k) for k in ("municipio", "unidade", "cpf", "cargo", "matricula", "ingresso", "afastamento")}
    return Parlamentar(fonte_id=comum.F_PE, id_fonte=f"{item.get('unidade') or ''}|{item.get('cpf') or ''}|{item['nome']}|{item.get('ingresso') or ''}",
                       url=comum.PE_URL, casa=comum.CASA, uf="PE", nome=item["nome"], legislatura=comum.LEGISLATURA, detalhes=detalhes)


def registro_pb(item: dict, ano: int) -> Parlamentar:
    detalhes = {k: item.get(k) for k in ("municipio", "unidade", "cpf", "cargo", "matricula", "ingresso", "primeiroMes", "ultimoMes")}
    return Parlamentar(fonte_id=comum.F_PB, id_fonte=f"{item.get('unidade') or ''}|{item.get('matricula') or ''}|{item['nome']}", url=comum.PB_PORTAL,
                       casa=comum.CASA, uf="PB", nome=item["nome"], legislatura=comum.LEGISLATURA, ano=ano, detalhes=detalhes)


# ------------------------------------------------------------------ PE

def itens_pe(linhas: list[dict]) -> list[dict]:
    """Mandatos de vereador (vínculo eletivo) que tocam a legislatura atual, sem repetir (câmara, pessoa, ingresso)."""
    achados = {}
    for lin in linhas:
        cargo = str(lin.get("NomeCargo") or "").upper()
        if "VEREADOR" not in cargo or "ASSESSOR" in cargo or str(lin.get("NomeTipoVinculo") or "").strip().lower() != "eletivo":
            continue
        ingresso = iso(lin.get("DataIngresso")) or iso(lin.get("DataAdmissao"))
        afastamento = iso(lin.get("DataAfastamento"))
        if not ingresso or (afastamento and afastamento <= comum.INICIO_LEGISLATURA and ingresso < comum.INICIO_LEGISLATURA):
            continue
        item = {"municipio": municipio_da_camara(lin.get("NomeUJ")), "unidade": str(lin.get("UnidadeJurisdicionadaTCE") or "").strip() or None,
                "nome": str(lin.get("NomeServidor") or "").strip(), "cpf": cpf_mascarado(lin.get("CPFServidor")), "cargo": "VEREADOR",
                "matricula": str(lin.get("Matricula") or "").strip() or None, "ingresso": ingresso, "afastamento": afastamento}
        if item["nome"] and item["municipio"]:
            achados[(item["unidade"], item["cpf"], item["nome"], ingresso)] = item
    return sorted(achados.values(), key=lambda i: (i["municipio"], i["ingresso"], i["nome"]))


def coletar_pe(c) -> None:
    resposta = c.json(comum.PE_URL, timeout=120)["resposta"]
    if int(resposta.get("tamanhoResultado") or 0) >= int(resposta.get("limiteResultado") or 10**9):
        c.avisar("PE: a resposta bateu no limite da API; podem faltar vereadores")
    itens = itens_pe(resposta["conteudo"])
    c.substituir("parlamentar", None, [registro_pe(i) for i in itens])
    c.gravar([comum.ColetaArquivo(fonte_id=comum.F_PE, id_fonte="pe-vereadores", arquivo="vereadores", uf="PE", coletado_em=c.hoje.isoformat())])


# ------------------------------------------------------------------ PB

def codigos_pb(xml_texto: str) -> tuple[list[str], str | None]:
    """(códigos de município, token da próxima página) de uma listagem S3 ListObjectsV2 de `dados-por-municipio/`."""
    raiz = ET.fromstring(xml_texto)
    ns = {"s": raiz.tag.split("}")[0][1:]} if raiz.tag.startswith("{") else None
    achar = (lambda tag: raiz.findall(f".//s:{tag}", ns)) if ns else (lambda tag: raiz.findall(f".//{tag}"))
    codigos = [m[1] for p in achar("Prefix") if (m := re.search(r"dados-por-municipio/(\d+)/$", p.text or ""))]
    token = next((t.text for t in achar("NextContinuationToken")), None)
    return codigos, token


def listar_municipios_pb(c) -> list[str]:
    codigos, token = [], None
    while True:
        params = {"list-type": "2", "delimiter": "/", "prefix": "dados-por-municipio/", **({"continuation-token": token} if token else {})}
        novos, token = codigos_pb(c.get(comum.PB_BASE, params=params, timeout=60).text)
        codigos += novos
        if not token:
            return sorted(set(codigos))


def linhas_vereador_pb(conteudo_zip: bytes) -> list[dict]:
    """Linhas do CSV de servidores que são vereadores (cargo eletivo)."""
    z = zipfile.ZipFile(BytesIO(conteudo_zip))
    nome = next(n for n in z.namelist() if n.lower().endswith(".csv"))
    texto = z.read(nome).decode("utf-8-sig", errors="replace")
    leitor = csv.DictReader(StringIO(texto), delimiter=";")
    return [lin for lin in leitor
            if (lin.get("tipo_cargo") or "").strip().lower().startswith("eletivo") and "VEREADOR" in (lin.get("descricao_cargo") or "").upper()]


def itens_pb(linhas: list[dict]) -> list[dict]:
    """Uma entrada por (unidade gestora, matrícula, nome) com ingresso e primeiro/último mês na folha."""
    grupos: dict = {}
    for lin in linhas:
        mes = re.sub(r"\D", "", lin.get("ano_mes") or "")
        if len(mes) != 6:
            continue
        nome = (lin.get("nome_servidor") or "").strip()
        chave = (str(lin.get("codigo_unidade_gestora") or "").strip(), (lin.get("matricula") or "").strip(), nome)
        g = grupos.setdefault(chave, {"municipio": (lin.get("nome_municipio") or "").strip() or municipio_da_camara(lin.get("descricao_unidade_gestora")),
                                      "unidade": chave[0] or None, "nome": nome, "cpf": cpf_mascarado(lin.get("cpf_cnpj")), "cargo": "VEREADOR",
                                      "matricula": chave[1] or None, "ingresso": None, "primeiroMes": mes, "ultimoMes": mes})
        adm = iso(lin.get("data_admissao"))
        if adm and (not g["ingresso"] or adm < g["ingresso"]):
            g["ingresso"] = adm
        g["primeiroMes"], g["ultimoMes"] = min(g["primeiroMes"], mes), max(g["ultimoMes"], mes)
    for g in grupos.values():
        g["primeiroMes"], g["ultimoMes"] = f"{g['primeiroMes'][:4]}-{g['primeiroMes'][4:]}", f"{g['ultimoMes'][:4]}-{g['ultimoMes'][4:]}"
    return sorted((g for g in grupos.values() if g["nome"] and g["municipio"]), key=lambda g: (g["municipio"], g["nome"]))


def mandatos_pb(anos: list[list[dict]]) -> list[dict]:
    """Junta os itens de vários anos (mesma unidade, matrícula e nome) e deriva o afastamento: quem não aparece no mês mais recente
    da folha daquela câmara saiu no último dia do `ultimoMes`. Mês mais recente = o maior `ultimoMes` entre todos da mesma unidade."""
    juntos: dict = {}
    for itens in anos:
        for it in itens:
            chave = (it["unidade"], it["matricula"], it["nome"])
            if chave in juntos:
                g = juntos[chave]
                g["primeiroMes"], g["ultimoMes"] = min(g["primeiroMes"], it["primeiroMes"]), max(g["ultimoMes"], it["ultimoMes"])
                g["ingresso"] = min(filter(None, [g["ingresso"], it["ingresso"]]), default=None)
            else:
                juntos[chave] = dict(it)
    mais_recente: dict = {}
    for g in juntos.values():
        mais_recente[g["unidade"]] = max(mais_recente.get(g["unidade"], ""), g["ultimoMes"])
    for g in juntos.values():
        ano, mes = map(int, g["ultimoMes"].split("-"))
        g["afastamento"] = None if g["ultimoMes"] == mais_recente[g["unidade"]] else f"{ano:04d}-{mes:02d}-{monthrange(ano, mes)[1]:02d}"
    return sorted(juntos.values(), key=lambda g: (g["municipio"], g["ingresso"] or "", g["nome"]))


def zip_do_municipio(c, cod: str, ano: int) -> bytes | None:
    """Folha do município no ano; município sem arquivo (404) devolve None."""
    try:
        return c.baixar(f"{comum.PB_BASE}dados-por-municipio/{cod}/servidores/servidores-{ano}.zip", timeout=120)
    except Exception as e:  # noqa: BLE001  (o `requests` só entra na base: o status vem da resposta do erro)
        if getattr(getattr(e, "response", None), "status_code", None) == 404:
            return None
        raise


def coletar_pb(c) -> None:
    municipios = listar_municipios_pb(c)
    for ano in range(comum.PRIMEIRO_ANO, c.hoje.year + 1):
        if c.ano_encerrado("parlamentar", ano):
            continue
        linhas = []
        for cod in municipios:
            c.checar_prazo()
            conteudo = zip_do_municipio(c, cod, ano)
            if conteudo is not None:
                linhas += linhas_vereador_pb(conteudo)
        c.substituir("parlamentar", ano, [registro_pb(i, ano) for i in itens_pb(linhas)])
        c.gravar([comum.ColetaArquivo(fonte_id=comum.F_PB, id_fonte=f"pb-vereadores-{ano}", ano=ano, arquivo="vereadores", uf="PB",
                                      coletado_em=c.hoje.isoformat())])
