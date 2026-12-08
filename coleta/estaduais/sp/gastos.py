"""Gastos da Assembleia de São Paulo (Alesp): verba de gabinete, subsídio (folha), contratos e atas de registro de preço do órgão e regras da verba.

Porte das funções de gastos de `scripts/coletar_estadual_sp.py`. A Alesp não publica diárias, servidores de gabinete (o `funcionarios_lotacoes.xml` parou em
05/2023), licitações nem emendas em dados abertos: nada disso foi perdido no porte. Fontes em `www.al.sp.gov.br`: XML anual da verba (`despesas_gabinetes_<ano>.xml`),
folha de pagamento dos deputados (HTML por mês, nome civil), página `/alesp/contratos/` com o detalhe de cada contrato e a página de prestação de contas
(`/deputado/contas/`), que cita os textos legais da verba. Leem os deputados gravados pela etapa `deputados`.

Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma):
- `remuneração`: folha de cada mês desde 2023; lê só os meses que faltam e o mais recente do índice. Liga o nome civil da folha ao deputado (`nucleo.identidades.ligar_civis`
  e, para quem sobrar, `ligar_civis_pelo_tse` com os eleitos de 2022) e grava o `nome_civil` dos deputados (`comum.atribuir_nome_civil`).
- `verba`: XML de cada ano desde 2023; ano encerrado (anterior ao passado, já lido) não é baixado de novo; o ano corrente e o anterior são lidos todo dia.
- `contratos e atas de registro de preço`: lê a página inteira e só o detalhe do que é novo, mudou (encerrado, aditamentos) ou está devido (contrato do ano
  corrente e do anterior, de 14 a 27 dias depois da última leitura, escalonado por hash). Página sem nenhum item mantém o que havia.
- `regras da verba`: links dos textos legais da página de prestação de contas; página sem link mantém o registro anterior.

Registros (o que não tem campo no esquema vai em `detalhes`, com o nome de chave do arquivo antigo):
- `verbas_<ano>.json` -> `Despesa` `tipo` "verba" (`id_fonte` "verba|<ano>|<mês>|<deputado>|<categoria>|<fornecedor>|<cnpj>|<valor>", com "#n" nas repetidas;
  `documento` = cnpj; `detalhes.ordem` = posição no arquivo; `url` = página de prestação de contas).
- `remuneracao_<ano>.json` -> `Despesa` `tipo` "remuneracao" (`id_fonte` "<ano>-<mês>|<deputado>"; `valor` = bruto; `detalhes`: ordem, liquido, componentes {nome: valor};
  `url` = folha do mês). `verbas` e `remuneracao` dividem a entidade `despesa` do ano e se distinguem por `tipo`.
- `orgao_<ano>.json` -> `Contrato` (`tipo` "ata_registro" vira "ata"; `id_fonte` "<tipo antigo>|<hash do detalhe>"; `ano` = ano do processo; `detalhes`: arquivos,
  processo, modalidade, assinatura, empenho, encerrado, aditamentos). O `lidos` (hash -> dia da última leitura do detalhe) fica no `ColetaArquivo` "orgao" do ano.
- `regras_ressarcimento.json` -> `RegraRessarcimento` (um registro, `id_fonte` "verba").
- `ColetaArquivo` <- `coletadoEm` de `verbas`, `remuneracao` e `orgao` (por ano); é também o que diz que o ano foi lido.
"""

import json
import os
import re
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from html import unescape
from urllib.parse import quote

from defusedxml import ElementTree as ET

from coleta.base import PrazoEsgotado
from coleta.estaduais.sp import comum
from coleta.estaduais.sp.comum import (
    CASA, CHAVE, CONTRATOS_PAGINA, DESPESAS_PAGINA, DETALHE_CONTRATO, FOLHA, FOLHA_INDICE, FONTE_ID, PRIMEIRO_ANO, RELER_CONTRATO_DIAS, REPOSITORIO, SITE, UF,
    ColetaArquivo)
from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.esquemas import Contrato, Despesa
from nucleo.esquemas.base import Registro

F_VERBA = f"{CHAVE}.sp_verba"
F_FOLHA = f"{CHAVE}.sp_folha"
F_CONTRATOS = f"{CHAVE}.sp_contratos"
F_CONTRATO_DETALHE = f"{CHAVE}.sp_contratos_detalhe"
F_REGRAS = f"{CHAVE}.sp_regras"
VERBA_XML = f"{REPOSITORIO}/deputados/despesas_gabinetes_{{ano}}.xml"
TIMEOUT = 60
TIMEOUT_ARQUIVO = 300
ARQUIVOS_COLETA = {"verbas": F_VERBA, "remuneracao": F_FOLHA, "orgao": F_CONTRATOS}
PAGINAS_COLETA = {"verbas": DESPESAS_PAGINA, "remuneracao": FOLHA_INDICE, "orgao": CONTRATOS_PAGINA}


class RegraRessarcimento(Registro):
    """`regras_ressarcimento.json`: textos legais que a página de prestação de contas cita como regra da verba (links). `ano_documento` = o do arquivo."""

    ENTIDADE = "regra_ressarcimento"
    ano_documento: int | None = None
    documentos: list[dict] = []


# ---------------------------------------------------------------- base

def coleta_arquivo(arquivo: str, ano: int | None, dia: date | str, **detalhes) -> ColetaArquivo:
    return ColetaArquivo(fonte_id=ARQUIVOS_COLETA[arquivo], id_fonte=f"{arquivo}-{'sem-ano' if ano is None else ano}", url=PAGINAS_COLETA[arquivo], ano=ano, arquivo=arquivo,
                         coletado_em=dia if isinstance(dia, str) else dia.isoformat(), detalhes=detalhes)


def coleta_lida(coletor, arquivo: str, ano: int | None) -> dict | None:
    """Registro `coleta_arquivo` de `arquivo` no ano (o ano foi lido, mesmo com lista vazia) ou None."""
    return next((r for r in coletor.armazem.ler(coletor.CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def encerrado(coletor, arquivo: str, ano: int) -> bool:
    """Ano anterior ao passado em que o `arquivo` já foi lido: não muda mais e não é baixado de novo."""
    return ano < coletor.hoje.year - 1 and coleta_lida(coletor, arquivo, ano) is not None


def por_ordem(registros) -> list[dict]:
    return sorted(registros, key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))


def ids_unicos(chaves: list[str]) -> list[str]:
    """Um id por chave: a chave se é nova; "chave#2", "chave#3"... se já saiu."""
    vistos, saida = set(), []
    for chave in chaves:
        id_fonte, n = chave, 1
        while id_fonte in vistos:
            n += 1
            id_fonte = f"{chave}#{n}"
        vistos.add(id_fonte)
        saida.append(id_fonte)
    return saida


def trocar(coletor, modelo, entidade: str, ano: int | None, novos, manter) -> None:
    """Troca o ano da entidade e mantém os registros que `manter(dict)` aceita (outros tipos dividem o arquivo)."""
    mantidos = [modelo.model_validate(d) for d in coletor.armazem.ler(coletor.CHAVE, entidade, ano) if manter(d)]
    coletor.substituir(entidade, ano, mantidos + list(novos))
    coletor.contagem[entidade] -= len(mantidos)


def _sem_acento_maiusculo(texto: str) -> str:
    return normalizar.sem_acento(texto).upper()


def texto_html(fragmento: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", fragmento)).split())


def url_arquivo(url: str) -> str:
    return quote(unescape(url).strip(), safe=":/%?=&")


# ---------------------------------------------------------------- verba de gabinete

def itens_verba(xml: bytes, ids_por_matricula: dict) -> list[dict]:
    itens = []
    for d in ET.fromstring(xml).iter("despesa"):
        id_dep = ids_por_matricula.get((d.findtext("Matricula") or "").strip())
        if not id_dep:
            continue
        documento = normalizar.documento(d.findtext("CNPJ"))
        itens.append({"idDeputado": id_dep, "mes": int(d.findtext("Mes")), "categoria": (d.findtext("Tipo") or "").strip() or None,
                      "fornecedor": comum.compactar(d.findtext("Fornecedor")), "cnpj": documento[1] if documento else None,
                      "valor": normalizar.valor_br(d.findtext("Valor")), "fonte": DESPESAS_PAGINA})
    return sorted(itens, key=lambda i: (i["mes"], i["idDeputado"], i["categoria"] or "", i["fornecedor"] or "", i["valor"] or 0))


def despesas_verba(itens: list[dict], ano: int) -> list[Despesa]:
    chaves = [f"verba|{ano}|{i['mes']}|{i['idDeputado']}|{i.get('categoria')}|{i.get('fornecedor')}|{i.get('cnpj')}|{i.get('valor')}" for i in itens]
    return [Despesa(fonte_id=F_VERBA, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="verba", parlamentar=i["idDeputado"], ano=ano, mes=i["mes"],
                    valor=i.get("valor"), categoria=i.get("categoria"), fornecedor=i.get("fornecedor"), documento=i.get("cnpj"), detalhes={"ordem": ordem})
            for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True))]


def item_verba(r: dict) -> dict:
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "categoria": r.get("categoria"), "fornecedor": r.get("fornecedor"), "cnpj": r.get("documento"),
            "valor": r.get("valor"), "fonte": r.get("url")}


# ---------------------------------------------------------------- subsídio (folha de pagamento)

def parse_folha(texto: str) -> list[dict]:
    achados = []
    for linha in re.findall(r"<tr>(.*?)</tr>", texto, re.S):
        celulas = [unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", linha, re.S)]
        if len(celulas) == 4 and celulas[0] and normalizar.valor_br(celulas[1]) is not None:
            achados.append({"nome": " ".join(celulas[0].split()), "bruto": normalizar.valor_br(celulas[1]), "tributos": normalizar.valor_br(celulas[2]),
                            "liquido": normalizar.valor_br(celulas[3])})
    return achados


def meses_da_folha(indice: str) -> list[tuple[int, int]]:
    return sorted({(int(a), int(m)) for a, m in re.findall(r"folha-deputados-(\d{4})-(\d{2})\.html", indice)})


def itens_folha(linhas: list[dict], ligados: dict, ano: int, mes: int) -> list[dict]:
    url = FOLHA.format(ano=ano, mes=mes)
    return [{"idDeputado": ligados[lin["nome"]], "mes": mes, "bruto": lin["bruto"], "liquido": lin["liquido"],
             "componentes": {"Tributos": lin["tributos"]}, "fonte": url} for lin in linhas if lin["nome"] in ligados]


def remuneracoes(itens: list[dict], ano: int) -> list[Despesa]:
    chaves = [f"{ano}-{i['mes']:02d}|{i['idDeputado']}" for i in itens]
    return [Despesa(fonte_id=F_FOLHA, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="remuneracao", parlamentar=i["idDeputado"], ano=ano, mes=i["mes"],
                    valor=i.get("bruto"), detalhes={"ordem": ordem, "liquido": i.get("liquido"), "componentes": i.get("componentes") or {}})
            for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True))]


def item_remuneracao(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "bruto": r.get("valor"), "liquido": d.get("liquido"), "componentes": d.get("componentes") or {},
            "fonte": r.get("url")}


ITENS = {"verba": (despesas_verba, item_verba), "remuneracao": (remuneracoes, item_remuneracao)}


def itens_gravados_de(registros, tipo: str) -> list[dict]:
    """Despesas `tipo` de `registros` (dicts do armazém) como itens do arquivo antigo, na ordem gravada."""
    _, item = ITENS[tipo]
    return [item(r) for r in por_ordem(d for d in registros if d["tipo"] == tipo)]


def trocar_despesas(coletor, ano: int, tipo: str, itens: list[dict]) -> None:
    """Troca as despesas `tipo` do ano e mantém as do outro tipo, que divide o arquivo."""
    novas, _ = ITENS[tipo]
    trocar(coletor, Despesa, "despesa", ano, novas(itens, ano), lambda d: d["tipo"] != tipo)


# ---------------------------------------------------------------- contratos e atas de registro de preço do órgão

def parse_listagem(pagina: str) -> list[dict]:
    """Contratos, atas de registro de preço e dispensas da página /alesp/contratos/ (convênios e outros ficam de fora: sem CNPJ nem valor).
    Cada item: hash do detalhe, processo (número e ano), modalidade, objeto, PDF, encerrado e aditamentos."""
    marcas = [(m.start(), m.group(1), bool(m.group(2))) for m in re.finditer(r'<div class="modulo_(contratos|atas|dispensas)(_encerrado)?"', pagina)]
    fins = [m.start() for m in re.finditer(r'<div id="(?:bloco(?:Autorizacoes|Convenio|ContratoEncerrado)|mapa)"', pagina)]
    achados = []
    for k, (ini, modulo, encerrado_) in enumerate(marcas):
        limites = fins + [m[0] for m in marcas[k + 1:k + 2]]
        fim = min([f for f in limites if f > ini] or [len(pagina)])
        for cartao in pagina[ini:fim].split('<li class="card"')[1:]:
            hashes = re.findall(r"detContrato=([0-9a-f]{32})", cartao)
            m = re.search(r"<strong>\s*Processo Digital\s+(\d+)\s*/\s*(\d{4})\s*</strong>", cartao)
            if not (hashes and m):
                continue
            badge = re.search(r'<b class="badge[^"]*">(.*?)</b>', cartao, re.S)
            objeto = re.search(r'<i style="color: #666">(.*?)</i>', cartao, re.S)
            pdfs = re.findall(r'href="([^"]+\.pdf)"', cartao, re.I)
            achados.append({"hash": hashes[0], "numero": int(m[1]), "ano": int(m[2]), "modulo": modulo, "encerrado": encerrado_,
                            "modalidade": texto_html(badge[1]) if badge else None, "objeto": texto_html(objeto[1]) if objeto else None,
                            "pdf": url_arquivo(pdfs[0]) if pdfs else None, "aditamentos": len(set(hashes[1:]))})
    return achados


def parse_detalhe(pagina: str) -> dict:
    """Campos da tabela "Contrato" do detalhe (rótulo sem acento -> texto) e links dos documentos; a tabela "Informações Financeiras" não é lida."""
    tabela = pagina.split("Informa&ccedil;&otilde;es Financeiras")[0].split("Informações Financeiras")[0]
    campos, docs = {}, []
    for linha in re.findall(r"<tr>(.*?)</tr>", tabela, re.S | re.I):
        celulas = re.findall(r"<td[^>]*>(.*?)</td>", linha, re.S | re.I)
        if len(celulas) == 2:
            rotulo = _sem_acento_maiusculo(texto_html(celulas[0]))
            campos[rotulo] = texto_html(celulas[1])
            if rotulo == "DOCUMENTOS":
                docs = [url_arquivo(u) for u in re.findall(r'href="([^"]+)"', celulas[1])]
    return {"campos": campos, "documentos": docs}


def separar_contratada(texto: str | None) -> tuple[str | None, str | None]:
    """"MADARP NEGÓCIOS E SOLUÇÕES LTDA. - 54.456.948/0001-85" -> (nome, documento)."""
    m = re.fullmatch(r"(.*?)\s+-\s+([\d./-]{11,18})", texto or "")
    return (m[1], m[2]) if m else (texto or None, None)


TIPO_NOVO = {"contrato": "contrato", "ata_registro": "ata"}
TIPO_ANTIGO = {v: k for k, v in TIPO_NOVO.items()}


def item_orgao(tipo: str, id_fonte: str, *, fornecedor_nome, documento=None, valor=None, inicio=None, fim=None, objeto=None, numero=None, arquivos=(), fonte=None,
               **extra) -> tuple[str, dict]:
    """(id `ctr_`, item) de contrato ou ata do órgão. Só CNPJ fica: CPF de contratado pessoa física não é gravado."""
    nome = comum.compactar(fornecedor_nome)
    doc = normalizar.documento(documento) if documento else None
    item = {"tipo": tipo, "idFonte": id_fonte, "numero": numero, "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome),
            "cnpj": doc[1] if doc and doc[0] == "cnpj" else None, "objeto": comum.compactar(objeto), "inicio": inicio, "fim": fim,
            "valor": valor if isinstance(valor, (int, float)) or valor is None else normalizar.valor_br(valor),
            "arquivos": [a for a in arquivos if a.get("url")], "fonte": fonte, **extra}
    return ids_.gerar_id("ctr", f"{FONTE_ID}_{tipo}", id_fonte), item


def item_contrato(lista: dict, detalhe: dict) -> tuple[str, dict]:
    """(id, item) do `orgao_<ano>.json`. Id de (fonte, tipo, hash do detalhe, que a Alesp publica na própria URL)."""
    c = detalhe["campos"]
    nome, doc = separar_contratada(c.get("CONTRATADA"))
    vigencia = re.search(r"de\s+(\d\d/\d\d/\d{4})\s+a\s+(\d\d/\d\d/\d{4})", c.get("VIGENCIA") or "")
    tipo = "ata_registro" if lista["modulo"] == "atas" else "contrato"
    pdfs = detalhe["documentos"] or ([lista["pdf"]] if lista["pdf"] else [])
    rotulo = "Ata de registro de preços (PDF)" if tipo == "ata_registro" else "Contrato (PDF)"
    return item_orgao(
        tipo, lista["hash"], fornecedor_nome=nome, documento=doc, valor=c.get("VALOR TOTAL"),
        inicio=normalizar.data_br_iso(vigencia[1]) if vigencia else None, fim=normalizar.data_br_iso(vigencia[2]) if vigencia else None,
        objeto=c.get("OBJETO") or lista["objeto"], numero=f"{lista['numero']}/{lista['ano']}",
        arquivos=[{"url": u, "nome": rotulo, "data": None} for u in pdfs], fonte=DETALHE_CONTRATO.format(hash=lista["hash"]),
        processo=f"{lista['numero']}/{lista['ano']}", modalidade=c.get("MODALIDADE") or lista["modalidade"],
        assinatura=normalizar.data_br_iso(c.get("ASSINATURA")), empenho=c.get("NO. DO EMPENHO") or None,
        encerrado=lista["encerrado"], aditamentos=lista["aditamentos"])


def contrato(item: dict, ano: int) -> Contrato:
    """Item do `orgao_<ano>.json` antigo como `Contrato`."""
    detalhes = {chave: item.get(chave) for chave in ("arquivos", "processo", "modalidade", "assinatura", "empenho", "encerrado", "aditamentos")}
    return Contrato(fonte_id=F_CONTRATO_DETALHE, id_fonte=f"{item['tipo']}|{item['idFonte']}", url=item.get("fonte"), orgao=CASA, tipo=TIPO_NOVO[item["tipo"]],
                    numero=item.get("numero"), objeto=item.get("objeto"), fornecedor=item.get("fornecedor"), documento=item.get("cnpj"), valor=item.get("valor"),
                    inicio=item.get("inicio"), fim=item.get("fim"), ano=ano, detalhes=detalhes)


def item_do_contrato(r: dict) -> tuple[str, dict]:
    """`Contrato` gravado (dict do armazém) como (id `ctr_`, item) do `orgao_<ano>.json`."""
    d = r.get("detalhes") or {}
    tipo = TIPO_ANTIGO[r["tipo"]]
    id_fonte = r["id_fonte"].partition("|")[2]
    nome = r.get("fornecedor")
    item = {"tipo": tipo, "idFonte": id_fonte, "numero": r.get("numero"), "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome), "cnpj": r.get("documento"),
            "objeto": r.get("objeto"), "inicio": r.get("inicio"), "fim": r.get("fim"), "valor": r.get("valor"), "arquivos": d.get("arquivos") or [],
            "fonte": r.get("url"), "processo": d.get("processo"), "modalidade": d.get("modalidade"), "assinatura": d.get("assinatura"), "empenho": d.get("empenho"),
            "encerrado": d.get("encerrado"), "aditamentos": d.get("aditamentos")}
    return ids_.gerar_id("ctr", f"{FONTE_ID}_{tipo}", id_fonte), item


def devido_contrato(lido: str, chave: str, hoje: date) -> bool:
    return (hoje - date.fromisoformat(lido)).days >= RELER_CONTRATO_DIAS + zlib.crc32(chave.encode()) % RELER_CONTRATO_DIAS


# ---------------------------------------------------------------- regras da verba (links dos textos legais)

def regras_da_verba(pagina: str) -> dict | None:
    """Atos e resoluções que a página de prestação de contas cita como regra da verba, como links para o texto da norma."""
    documentos = []
    for href, texto in re.findall(r'<a[^>]+href="(/norma\?id=\d+)"[^>]*>(.*?)</a>', pagina, re.S):
        titulo = texto_html(texto)
        ano = re.search(r"/(\d{4})\b", titulo)
        documentos.append({"ano": int(ano[1]) if ano else None, "titulo": titulo, "url": SITE + href.replace("/norma?id=", "/norma/?id=")})
    if not documentos:
        return None
    return {"ano": max(d["ano"] or 0 for d in documentos) or None, "fonte": DESPESAS_PAGINA, "documentos": documentos}


def regra(r: dict) -> RegraRessarcimento:
    """`regras_ressarcimento.json` antigo como `RegraRessarcimento`."""
    return RegraRessarcimento(fonte_id=F_REGRAS, id_fonte="verba", url=r.get("fonte") or DESPESAS_PAGINA, ano_documento=r.get("ano"), documentos=r.get("documentos") or [])


def item_regra(r: dict) -> dict:
    return {"ano": r.get("ano_documento"), "fonte": r.get("url"),
            "documentos": [{"ano": x.get("ano"), "titulo": x.get("titulo"), "url": x.get("url")} for x in r.get("documentos") or []]}


# ---------------------------------------------------------------- etapas

_amostrados: set = set()   # amostras de contrato já gravadas nesta execução (MB_GRAVAR_AMOSTRAS=1)


def _gravando() -> bool:
    return os.environ.get("MB_GRAVAR_AMOSTRAS") == "1"


def _amostra(coletor, nome: str, fonte: str, amostra: dict) -> None:
    if nome in _amostrados:
        return
    _amostrados.add(nome)
    coletor.gravar_amostra(f"estadual_sp_{nome}", {"fonte": fonte, "capturadoEm": coletor.hoje.isoformat(), "amostra": amostra})


def _guardar_ligacoes(coletor, ligados: dict) -> None:
    """Junta o que `identidades.ligar_civis` ligou a `base/<CHAVE>/ligacoes.json`, o mesmo arquivo de `Coletor.ligar` ({nome: id do deputado})."""
    caminho = coletor.base / coletor.CHAVE / "ligacoes.json"
    antigos = json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else {}
    antigos.update(ligados)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_name(caminho.name + ".tmp")
    tmp.write_text(json.dumps(antigos, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, caminho)


def ligar_civis(coletor, civis: set, deputados: list[dict]) -> dict:
    """{nome civil da folha: id do deputado}: palavras do nome parlamentar no nome civil e, para quem sobrar, o nome de urna e o nome civil do TSE. A comparação é do núcleo."""
    from nucleo import identidades   # aqui dentro: o módulo é carregado só quando um coletor liga nomes

    ligados = identidades.ligar_civis(sorted(civis), deputados, UF)
    if len(ligados) < len(deputados):
        restantes = [d for d in deputados if d["id"] not in set(ligados.values())]
        try:
            eleitos = [{"urna": e["nome"], "nome": e["nomeCivil"]} for e in coletor.deputados_do_tse(UF) if e.get("nomeCivil")]
        except PrazoEsgotado:
            raise
        except Exception:  # noqa: BLE001
            eleitos = []
        if eleitos:
            ligados.update(identidades.ligar_civis_pelo_tse([n for n in sorted(civis) if n not in ligados], restantes, eleitos, UF))
    _guardar_ligacoes(coletor, ligados)
    return ligados


def com_deputados(c, rotulo: str) -> list[dict] | None:
    lista = comum.deputados(c)
    if not lista:
        c.avisar(f"SP: {rotulo}: sem deputados gravados (etapa deputados)")
        return None
    return lista


def remuneracao(c) -> None:
    deputados = com_deputados(c, "remuneração")
    if deputados is None:
        return
    hoje = c.hoje
    indice = c.baixar(FOLHA_INDICE, timeout=TIMEOUT).decode("latin-1")
    meses = [m for m in meses_da_folha(indice) if m[0] >= PRIMEIRO_ANO]
    existentes = {ano: itens_gravados_de(c.armazem.ler(CHAVE, "despesa", ano), "remuneracao") for ano in {a for a, _ in meses}}
    folhas, textos = {}, {}
    for ano, mes in meses:
        if any(i["mes"] == mes for i in existentes[ano]) and (ano, mes) != meses[-1]:
            continue
        try:
            textos[(ano, mes)] = c.baixar(FOLHA.format(ano=ano, mes=mes), timeout=TIMEOUT).decode("latin-1")
            folhas[(ano, mes)] = parse_folha(textos[(ano, mes)])
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            c.avisar(f"SP: folha {ano}-{mes:02d}: {e}")
    if not folhas:
        return
    if _gravando() and meses and meses[-1] in textos:
        ano, mes = meses[-1]
        linhas = re.findall(r"<tr>.*?</tr>", textos[meses[-1]], re.S)
        _amostra(c, "folha", FOLHA_INDICE, {"indice": [f"folha-deputados-{ano}-{mes:02d}.html"], "linhas": "<table>" + "".join(linhas[:3]) + "</table>", "ano": ano, "mes": mes})
    nomes_civis = {lin["nome"] for linhas in folhas.values() for lin in linhas}
    ligados = ligar_civis(c, nomes_civis, deputados)
    com_civil = comum.atribuir_nome_civil(c, ligados)
    sem_civil = [d["nome"] for d in deputados if d["id"] not in set(ligados.values())]
    if sem_civil:
        c.avisar(f"SP: {len(sem_civil)} deputados sem nome civil ligado (sem subsídio): {', '.join(sem_civil[:12])}...")
    for ano in sorted({a for a, _ in folhas}):
        itens = [i for i in existentes[ano] if not any(i["mes"] == m for a, m in folhas if a == ano)]
        for (a, mes), linhas in sorted(folhas.items()):
            if a == ano:
                itens += itens_folha(linhas, ligados, ano, mes)
        itens.sort(key=lambda i: (i["mes"], i["idDeputado"]))
        trocar_despesas(c, ano, "remuneracao", itens)
        c.gravar([coleta_arquivo("remuneracao", ano, hoje)])
    print(f"SP: {len(deputados)} deputados, {com_civil} com nome civil; subsídio de {len(folhas)} meses")


def verba(c) -> None:
    deputados = com_deputados(c, "verba")
    if deputados is None:
        return
    hoje = c.hoje
    ids_por_matricula = {d["id"]: d["id"] for d in deputados}
    for ano in range(PRIMEIRO_ANO, hoje.year + 1):
        if encerrado(c, "verbas", ano):
            continue
        try:
            bruto = c.baixar(VERBA_XML.format(ano=ano), timeout=TIMEOUT_ARQUIVO)
            itens = itens_verba(bruto, ids_por_matricula)
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            c.avisar(f"SP: verba {ano}: {e}")
            continue
        if _gravando() and itens and ano >= hoje.year - 1:
            texto = bruto.decode("utf-8")
            _amostra(c, "verba", f"{REPOSITORIO}/deputados/despesas_gabinetes_<ano>.xml", {"xml": "<despesas>" + "".join(re.findall(r"<despesa>.*?</despesa>", texto, re.S)[:3]) + "</despesas>"})
        trocar_despesas(c, ano, "verba", itens)
        c.gravar([coleta_arquivo("verbas", ano, hoje)])
        print(f"SP: {ano} verba {len(itens)} lançamentos")


def _estado_orgao(c, ano: int) -> dict:
    itens = dict(item_do_contrato(r) for r in c.armazem.ler(CHAVE, "contrato", ano))
    lida = coleta_lida(c, "orgao", ano)
    return {"itens": itens, "lidos": dict(((lida or {}).get("detalhes") or {}).get("lidos") or {})}


def contratos(c) -> None:
    hoje = c.hoje
    agora = hoje.isoformat()
    pagina = c.baixar(CONTRATOS_PAGINA, timeout=TIMEOUT_ARQUIVO).decode("latin-1")
    lista = [x for x in parse_listagem(pagina) if x["ano"] >= PRIMEIRO_ANO]
    if not lista:
        raise RuntimeError("página de contratos sem nenhum item; mantém os arquivos anteriores")
    estado = {ano: _estado_orgao(c, ano) for ano in range(PRIMEIRO_ANO, hoje.year + 1)}
    guardados = {i["idFonte"]: i for e in estado.values() for i in e["itens"].values()}

    def pendente(x):
        antigo = guardados.get(x["hash"])
        if antigo is None:
            return True
        lido = estado[x["ano"]]["lidos"].get(x["hash"], "2000-01-01")
        if x["ano"] >= hoje.year - 1 and devido_contrato(lido, x["hash"], hoje):
            return True
        return antigo.get("encerrado") != x["encerrado"] or antigo.get("aditamentos") != x["aditamentos"]

    fila = sorted((x for x in lista if x["ano"] in estado and pendente(x)), key=lambda x: (x["ano"], x["numero"]), reverse=True)
    falhas = []
    brutos = {}

    def um(x):
        try:
            texto = c.baixar(DETALHE_CONTRATO.format(hash=x["hash"]), timeout=TIMEOUT).decode("latin-1")
            return x, parse_detalhe(texto), texto
        except PrazoEsgotado:
            raise
        except Exception:  # noqa: BLE001
            return x, None, None

    lidos = vazios = 0
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            for x, detalhe, texto in pool.map(um, fila):
                if detalhe is None:
                    falhas.append(x["hash"])
                    continue
                if not detalhe["campos"]:
                    vazios += 1
                else:
                    brutos[x["hash"]] = texto
                iid, item = item_contrato(x, detalhe)
                e = estado[x["ano"]]
                e["itens"] = {k: v for k, v in e["itens"].items() if v["idFonte"] != x["hash"]}
                e["itens"][iid] = item
                e["lidos"][x["hash"]] = agora
                lidos += 1
    finally:
        for ano, e in estado.items():
            if e["itens"] or coleta_lida(c, "orgao", ano):
                c.substituir("contrato", ano, [contrato(i, ano) for i in e["itens"].values()])
                c.gravar([coleta_arquivo("orgao", ano, hoje, lidos=e["lidos"])])
    if _gravando():
        recorte, detalhes = [], {}
        for modulo in ("contratos", "atas", "dispensas"):
            if f'<div class="modulo_{modulo}"' not in pagina:
                break
            cartoes = pagina[pagina.index(f'<div class="modulo_{modulo}"'):].split('<li class="card"')
            recorte.append(f'<div class="modulo_{modulo}" style="display: none">' + '<li class="card"'.join(cartoes[:3]))
            h = re.search(r"detContrato=([0-9a-f]{32})", cartoes[1])
            if not (h and h[1] in brutos):
                break
            tabela = re.search(r'<table width="100%" class="tabela">.*?</table>', brutos[h[1]], re.S)
            if not tabela:
                break
            detalhes[h[1]] = tabela[0]
        else:
            _amostra(c, "contratos", CONTRATOS_PAGINA, {"listagem": "".join(recorte), "detalhes": detalhes})
    todos = [i for e in estado.values() for i in e["itens"].values()]
    print(f"SP: {sum(i['tipo'] == 'contrato' for i in todos)} contratos e {sum(i['tipo'] == 'ata_registro' for i in todos)} atas de registro do órgão "
          f"({lidos} detalhes lidos de {len(lista)} na página)")
    if falhas:
        c.avisar(f"SP: {len(falhas)} detalhes de contrato sem resposta (tentados de novo na próxima coleta)")
    if vazios:
        c.avisar(f"SP: {vazios} contratos da página sem tabela no detalhe (ficam só com objeto, modalidade e PDF da listagem, sem fornecedor)")


def regras(c) -> None:
    pagina = c.baixar(DESPESAS_PAGINA, timeout=TIMEOUT_ARQUIVO).decode("latin-1")
    nova = regras_da_verba(pagina)
    if not nova:
        raise RuntimeError("nenhum ato ou resolução citado na página de prestação de contas; mantém o arquivo anterior")
    c.substituir("regra_ressarcimento", None, [regra(nova)])
    if _gravando() and "Sugerimos a leitura" in pagina:
        i = pagina.index("Sugerimos a leitura")
        _amostra(c, "regras", DESPESAS_PAGINA, {"trecho": pagina[i:pagina.index("</p>", i) + 4]})
    print(f"SP: regras da verba {len(nova['documentos'])} textos legais")


def etapas(c) -> list:
    return [("remuneração", lambda: remuneracao(c)), ("verba", lambda: verba(c)), ("contratos e atas de registro de preço", lambda: contratos(c)),
            ("regras da verba", lambda: regras(c))]


# ---------------------------------------------------------------- contratos da fonte (amostras reduzidas das respostas reais)

def conferir_verba(registro):
    raiz = ET.fromstring(registro["xml"])
    falhas = [] if len(raiz) else ["nenhuma despesa"]
    for d in raiz:
        falhas += [f"despesa sem {campo}" for campo in ("Ano", "Matricula", "Mes", "Valor", "CNPJ", "Tipo", "Fornecedor") if not (d.findtext(campo) or "").strip()]
    itens = itens_verba(registro["xml"].encode("utf-8"), {(d.findtext("Matricula") or "").strip(): "x" for d in raiz})
    if len(itens) != len(raiz):
        falhas.append("despesa não virou item")
    return falhas, []


def conferir_folha(registro):
    linhas = parse_folha(registro["linhas"])
    falhas = [] if linhas else ["nenhuma linha de subsídio"]
    falhas += ["subsídio sem valor" for lin in linhas if None in (lin["bruto"], lin["tributos"], lin["liquido"])]
    if not meses_da_folha(" ".join(registro["indice"])):
        falhas.append("índice sem mês")
    return falhas, []


def conferir_contratos(registro):
    lista = parse_listagem(registro["listagem"])
    falhas = [] if lista else ["listagem sem contrato (div modulo_*, li card, Processo Digital)"]
    por_hash = {x["hash"]: x for x in lista}
    if {x["modulo"] for x in lista} != {"contratos", "atas", "dispensas"}:
        falhas.append("listagem sem contratos, atas e dispensas")
    for x in lista:
        falhas += comum.campos_vazios(x, ("hash", "numero", "ano", "modalidade", "objeto"), "contrato da listagem")
    for h, pagina in registro["detalhes"].items():
        _, item = item_contrato(por_hash[h], parse_detalhe(pagina))
        falhas += comum.campos_vazios(item, ("fornecedor", "cnpj", "objeto", "inicio", "fim", "assinatura", "fonte"), "contrato do detalhe")
    return falhas, []


def conferir_regras(registro):
    nova = regras_da_verba(registro["trecho"])
    if not nova:
        return ["página de prestação de contas sem link /norma?id= para os textos legais"], []
    return [f"texto legal sem título ou ano: {d}" for d in nova["documentos"] if not d["titulo"] or not d["ano"]], []


CONTRATOS_GASTOS = [
    {"nome": "estadual_sp_verba", "fonte": f"{REPOSITORIO}/deputados/despesas_gabinetes_<ano>.xml", "buscar": None, "usados": [], "html": conferir_verba},
    {"nome": "estadual_sp_folha", "fonte": FOLHA_INDICE, "buscar": None, "usados": [], "html": conferir_folha},
    {"nome": "estadual_sp_contratos", "fonte": CONTRATOS_PAGINA, "buscar": None, "usados": [], "html": conferir_contratos},
    {"nome": "estadual_sp_regras", "fonte": DESPESAS_PAGINA, "buscar": None, "usados": [], "html": conferir_regras},
]
