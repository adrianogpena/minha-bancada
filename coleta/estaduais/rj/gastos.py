"""Parte de gastos da Assembleia do Rio de Janeiro (ALERJ): emendas impositivas, contratos e atas de registro de preços.

Porte de `scripts/coletar_estadual_rj.py`. A ALERJ não publica verba, remuneração nem servidores por deputado em formato lido pelo coletor antigo
(diárias /119, viagens /66, benefícios /33 e folha /73 só em PDF; subsídio /62 sem arquivo): nada disso foi perdido no porte. Fontes, todas no
portal da transparência (`transparencia.alerj.rj.gov.br`, pausa de 2 s em `fontes/estaduais-rj.yaml`):

- emendas impositivas: planilha XLSX por ano, aba "Impositivas", no relatório /121;
- contratos: relatório anual "Contratos de <ano>" (/118), PDF com texto em tabela, lido com `pypdf`; o mesmo contrato volta nos relatórios seguintes
  com o valor atualizado e fica só no do relatório mais novo (número original e CNPJ);
- atas de registro de preços: relatório /51, só links (boa parte escaneada).

Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma):

- `emendas` (precisa dos deputados da etapa `deputados`): cada ano da página, menos o encerrado (anterior ao passado, já lido) fora da coleta completa.
  `Emenda` com `autor` = id do deputado ligado, `ano`, `numero` (a "Emenda" da planilha), `localidade` = município, `valor_empenhado`/`valor_pago` (a fonte não os
  traz), `url` = a página /121; `detalhes`: `objeto`, `orgao`, `beneficiario`, `valor`, `ordem` (posição no arquivo). `id_fonte` = `<autor>|<número>` (com
  `#2`, `#3`... quando a planilha repete a linha).
- `contratos e atas de registro`: `Contrato` por ano do relatório (`ano`), tipo `contrato` (contratos do relatório e, enquanto o PDF não foi lido por inteiro, uma
  linha-link "relatorio-<ano>") ou `ata` (era `ata_registro`); `id_fonte` = idFonte do coletor antigo (`<número>|<CNPJ>`, `relatorio-<ano>` ou `NN/AAAA`); o id `ctr_`
  se refaz com `comum.FONTE_ID` + tipo antigo + idFonte. `documento` = CNPJ; `detalhes`: `modalidade`, `situacao`, `arquivos` [{url, nome, data}]. Relatório de ano
  encerrado já lido por inteiro não é baixado de novo (fora da coleta completa).

`ColetaArquivo` guarda o `coletadoEm` de `emendas_<ano>.json` (arquivo `emendas`) e de `orgao_<ano>.json` (arquivo `orgao`); o arquivo `orgao_lido` marca o
`relatorioLido` do arquivo antigo (PDF do ano lido por inteiro) e é também o que diz que o relatório não precisa ser baixado de novo.
"""

import io
import re
import zipfile
from html import unescape
from xml.etree import ElementTree

from coleta.base import PrazoEsgotado
from coleta.estaduais.rj import comum
from coleta.estaduais.rj.comum import (
    ATAS_REGISTRO_URL, CASA, CHAVE, CONTRATOS_URL, EMENDAS_URL, F_ATAS_REGISTRO, F_CONTRATOS, F_TRANSPARENCIA, FONTE_ID, TRANSPARENCIA, UF, limpar, texto)
from coleta.estaduais.rj.legislativo import _com_deputados
from nucleo import ids, normalizar
from nucleo.esquemas import Contrato, Emenda

NS_XLSX = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
TIPO_NOVO = {"contrato": "contrato", "ata_registro": "ata"}
TIPO_ANTIGO = {novo: antigo for antigo, novo in TIPO_NOVO.items()}
FONTE_DO_TIPO = {"contrato": F_CONTRATOS, "ata_registro": F_ATAS_REGISTRO}


# ---------------------------------------------------------------- planilhas .xlsx

def _textos_xlsx(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    raiz = ElementTree.fromstring(z.read("xl/sharedStrings.xml"))
    return ["".join(t.text or "" for t in si.iter(f"{{{NS_XLSX['m']}}}t")) for si in raiz.findall("m:si", NS_XLSX)]


def _celulas_xlsx(z: zipfile.ZipFile, caminho: str, textos: list[str]) -> list[dict]:
    linhas = []
    for row in ElementTree.fromstring(z.read(caminho)).iter(f"{{{NS_XLSX['m']}}}row"):
        celulas = {}
        for c in row.findall("m:c", NS_XLSX):
            v = c.find("m:v", NS_XLSX)
            if v is None or v.text is None:
                continue
            celulas[re.match(r"[A-Z]+", c.get("r")).group(0)] = textos[int(v.text)] if c.get("t") == "s" else v.text
        if celulas:
            linhas.append(celulas)
    return linhas


def xlsx_abas(conteudo: bytes) -> dict[str, list[dict]]:
    """{nome da aba: linhas {coluna: texto}}."""
    z = zipfile.ZipFile(io.BytesIO(conteudo))
    textos = _textos_xlsx(z)
    rels = {r.get("Id"): r.get("Target") for r in ElementTree.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    abas = {}
    for aba in ElementTree.fromstring(z.read("xl/workbook.xml")).find("m:sheets", NS_XLSX):
        alvo = rels[aba.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")].lstrip("/")
        abas[aba.get("name")] = _celulas_xlsx(z, alvo if alvo.startswith("xl/") else f"xl/{alvo}", textos)
    return abas


def ids_unicos(chaves: list[str]) -> list[str]:
    """Um id por chave: a chave se é nova; "chave#2", "chave#3"... se já saiu (a planilha repete linhas e as duas valem)."""
    vistos, saida = set(), []
    for chave in chaves:
        id_fonte, n = chave, 1
        while id_fonte in vistos:
            n += 1
            id_fonte = f"{chave}#{n}"
        vistos.add(id_fonte)
        saida.append(id_fonte)
    return saida


# ---------------------------------------------------------------- emendas impositivas (XLSX)

def links_emendas(html: str) -> dict:
    """{ano: url do XLSX} da página do relatório /121."""
    achados = {}
    for ano, bloco in re.findall(r'id="collapse-(\d{4})"(.*?)(?=id="collapse-\d{4}"|$)', html, re.S):
        for href, rotulo in re.findall(r'<a[^>]*href="(/download-spic[^"]*)"[^>]*>(.*?)</a>', bloco, re.S):
            if limpar(rotulo).lower() == "excel":
                achados[int(ano)] = TRANSPARENCIA + unescape(href)
    return achados


def emendas_da_aba(linhas: list[dict]) -> list[dict]:
    """Linhas da aba "Impositivas" viram dicts por nome de coluna (a linha de cabeçalho é a que tem "Autor")."""
    cab = next((lin for lin in linhas if "Autor" in lin.values()), None)
    if not cab:
        return []
    nomes = {col: re.sub(r"[^a-z]", "", comum.sem_acento(v)) for col, v in cab.items()}
    registros = []
    for lin in linhas[linhas.index(cab) + 1:]:
        r = {nomes[c]: v.strip() for c, v in lin.items() if c in nomes}
        if r.get("autor") and r.get("emenda"):
            registros.append(r)
    return registros


def itens_emendas(c, registros: list[dict], deputados: list[dict], url: str, ano: int) -> list[dict]:
    """Itens no formato do `emendas_<ano>.json` antigo; emenda de autor que não é deputado atual fica de fora."""
    ligados = c.ligar(sorted({r["autor"] for r in registros}), deputados, uf=UF)
    itens = []
    for r in registros:
        if r["autor"] not in ligados:
            continue
        itens.append({"idDeputado": ligados[r["autor"]], "ano": ano, "numero": r.get("emenda"), "objeto": r.get("objeto"), "orgao": r.get("orgao"),
                      "beneficiario": r.get("beneficiario"), "municipio": r.get("municipio"), "valor": normalizar.valor_br(r.get("valor")),
                      "empenhado": None, "pago": None, "fonte": url})
    return itens


def emendas(itens: list[dict]) -> list[Emenda]:
    """Itens no formato do `emendas_<ano>.json` antigo, na ordem do arquivo, como `Emenda`."""
    chaves = [f"{i['idDeputado']}|{i['numero']}" for i in itens]
    saida = []
    for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True)):
        detalhes = {"ordem": ordem, "objeto": i.get("objeto"), "orgao": i.get("orgao"), "beneficiario": i.get("beneficiario"), "valor": i.get("valor")}
        saida.append(Emenda(fonte_id=F_TRANSPARENCIA, id_fonte=id_fonte, url=i.get("fonte"), ano=i["ano"], autor=str(i["idDeputado"]), numero=i.get("numero"),
                            valor_empenhado=i.get("empenhado"), valor_pago=i.get("pago"), localidade=i.get("municipio"), detalhes=detalhes))
    return saida


def item_emenda(r: dict) -> dict:
    """`Emenda` gravada (dict do armazém) como item do `emendas_<ano>.json`."""
    d = r.get("detalhes") or {}
    return {"idDeputado": r["autor"], "ano": r["ano"], "numero": r.get("numero"), "objeto": d.get("objeto"), "orgao": d.get("orgao"),
            "beneficiario": d.get("beneficiario"), "municipio": r.get("localidade"), "valor": d.get("valor"), "empenhado": r.get("valor_empenhado"),
            "pago": r.get("valor_pago"), "fonte": r.get("url")}


# ---------------------------------------------------------------- contratos (relatório anual em PDF) e atas de registro de preços (só links)

def links_relatorio(html: str) -> list[dict]:
    """[{ano, rotulo, url}] de um relatório da transparência: um bloco `collapse-<ano>` com linhas de rótulo e link de download."""
    achados = []
    for ano, bloco in re.findall(r'id="collapse-(\d{4})"(.*?)(?=id="collapse-\d{4}"|$)', html, re.S):
        for linha in bloco.split('class="row linha-mes"')[1:]:
            rotulo = re.search(r'mes-label">(.*?)</div>', linha, re.S)
            href = re.search(r'href="(/download-spic[^"]*)"', linha)
            if rotulo and href:
                achados.append({"ano": int(ano), "rotulo": limpar(rotulo.group(1)), "url": TRANSPARENCIA + unescape(href.group(1))})
    return achados


def texto_pdf(conteudo: bytes) -> str:
    """Texto de todas as páginas, na ordem em que o PDF o desenha: coluna a coluna dentro de cada linha da tabela."""
    from pypdf import PdfReader
    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(conteudo)).pages)


# depois de "<número> Despesa": objeto, contratante, "NN - modalidade", "documento - contratado", situação e valor
LINHA_CONTRATO = re.compile(r"(.*?) ?ASSEMBLEIA LEGISLATIVA \d\d - (.*?) (\d+) - (.*?) "
                            r"(Em Vigor|Encerrado|Rescindido|Suspenso|Concluído) R\$ ([\d.]+,\d\d)")


def parse_relatorio_contratos(texto_relatorio: str) -> tuple[list[dict], list[str]]:
    """(linhas, números das linhas ilegíveis). Linha fora do formato (coluna ambígua) não é lida; o documento vem como a fonte escreveu."""
    plano = " ".join(re.sub(r"(?<=\S)-[ \t]*\n\s*", "-", texto_relatorio).split())
    inicios = list(re.finditer(r"(\S*\d\S*) (?:Despesa|Receita) ", plano))
    linhas, ilegiveis = [], []
    for i, m in enumerate(inicios):
        trecho = plano[m.end(): inicios[i + 1].start() if i + 1 < len(inicios) else len(plano)]
        r = LINHA_CONTRATO.match(trecho)   # o que sobra depois do valor é o cabeçalho da página seguinte
        if not r or "R$" in trecho[r.end():]:
            ilegiveis.append(m.group(1))
            continue
        objeto, modalidade, documento, nome, situacao, valor = r.groups()
        linhas.append({"numero": m.group(1), "objeto": objeto, "modalidade": modalidade, "documento": documento, "fornecedor": nome,
                       "situacao": situacao, "valor": normalizar.valor_br(valor)})
    if len(linhas) + len(ilegiveis) < plano.count("R$"):   # valor sem linha reconhecida (ex.: natureza nova)
        ilegiveis.append("sem número")
    return linhas, ilegiveis


def item_orgao(tipo: str, id_fonte, *, fornecedor_nome, documento=None, valor=None, objeto=None, numero=None, arquivos=(), fonte=None, **extra) -> tuple[str, dict]:
    """(id `ctr_`, item) de contrato ou ata de registro de preços no formato do `orgao_<ano>.json` antigo. Só CNPJ fica: CPF de contratado não é gravado."""
    nome = comum.compactar(fornecedor_nome)
    doc = normalizar.documento(documento) if documento else None
    item = {"tipo": tipo, "idFonte": id_fonte, "numero": numero, "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome),
            "cnpj": doc[1] if doc and doc[0] == "cnpj" else None, "objeto": comum.compactar(objeto), "inicio": None, "fim": None, "valor": valor,
            "arquivos": [a for a in arquivos if a.get("url")], "fonte": fonte, **extra}
    return ids.gerar_id("ctr", f"{FONTE_ID}_{tipo}", id_fonte), item


def contratos_do_relatorio(c, linhas: list[dict], url: str, ano: int) -> dict:
    """{id: item} das linhas com CNPJ válido (as outras ficam só no PDF). Id original: número do contrato e CNPJ."""
    itens = {}
    for linha in linhas:
        doc = normalizar.documento(linha["documento"])
        if len(linha["documento"]) != 14 or not doc or doc[0] != "cnpj":
            c.avisar(f"RJ: contrato {linha['numero']} do relatório de {ano} sem CNPJ válido, fica só no PDF")
            continue
        iid, item = item_orgao("contrato", f"{linha['numero']}|{doc[1]}", fornecedor_nome=linha["fornecedor"], documento=doc[1], valor=linha["valor"],
                               objeto=linha["objeto"], numero=linha["numero"], modalidade=linha["modalidade"], situacao=linha["situacao"],
                               arquivos=[{"url": url, "nome": f"Contratos de {ano} (PDF)", "data": None}], fonte=CONTRATOS_URL)
        if iid in itens:
            c.avisar(f"RJ: contrato {linha['numero']} repetido no relatório de {ano}")
        itens[iid] = item
    return itens


def itens_orgao(contratos: list[dict], atas: list[dict]) -> dict:
    """{ano: {id: item}}: um contrato por relatório anual de contratos e uma ata de registro por ata, só com o link do PDF."""
    por_ano = {}
    for linha in contratos:
        if comum.sem_acento(linha["rotulo"]).lower() != "contratos":
            continue
        iid, item = item_orgao("contrato", f"relatorio-{linha['ano']}", fornecedor_nome=None, objeto=f"Relatório de contratos de {linha['ano']} (PDF)",
                               arquivos=[{"url": linha["url"], "nome": f"Contratos de {linha['ano']} (PDF)", "data": None}], fonte=CONTRATOS_URL)
        por_ano.setdefault(linha["ano"], {})[iid] = item
    for linha in atas:
        m = re.match(r"Ata\s+(\d+/\d{4})\s*-\s*(.*)$", linha["rotulo"], re.I)
        if not m:
            continue
        iid, item = item_orgao("ata_registro", m.group(1), fornecedor_nome=None, numero=m.group(1), objeto=m.group(2),
                               arquivos=[{"url": linha["url"], "nome": f"Ata {m.group(1)} (PDF)", "data": None}], fonte=ATAS_REGISTRO_URL)
        por_ano.setdefault(linha["ano"], {})[iid] = item
    return por_ano


def _chave_renumerado(item: dict) -> tuple | None:
    """Mesmo contrato com o número corrigido pela fonte (02/20024 -> 02/2024): CNPJ, valor, objeto, sequência e fim do ano iguais."""
    if item.get("tipo") != "contrato" or not item.get("cnpj"):
        return None
    numero = item.get("numero") or ""
    return item["cnpj"], item["valor"], comum.sem_acento(item["objeto"] or "").lower(), numero.split("/")[0], numero[-2:]


def tirar_repetidos(anuais: dict) -> set[int]:
    """Cada contrato fica só no arquivo do relatório mais novo que o lista (mesmo id, ou número corrigido). Devolve os anos mexidos."""
    ids_novos, chaves_novas, mudados = set(), set(), set()
    for ano in sorted(anuais, reverse=True):
        itens = anuais[ano]
        for iid in [i for i, item in itens.items() if i in ids_novos or _chave_renumerado(item) in chaves_novas]:
            del itens[iid]
            mudados.add(ano)
        ids_novos |= set(itens)
        chaves_novas |= {k for k in map(_chave_renumerado, itens.values()) if k}
    return mudados


def contrato(item: dict, ano: int) -> Contrato:
    """Item do `orgao_<ano>.json` antigo como `Contrato` (`ano` = o do relatório, o do arquivo)."""
    detalhes = {k: item[k] for k in ("modalidade", "situacao") if item.get(k) is not None}
    detalhes["arquivos"] = item.get("arquivos") or []
    return Contrato(fonte_id=FONTE_DO_TIPO[item["tipo"]], id_fonte=str(item["idFonte"]), url=item.get("fonte"), orgao=CASA, tipo=TIPO_NOVO[item["tipo"]],
                    numero=item.get("numero"), objeto=item.get("objeto"), fornecedor=item.get("fornecedor"), documento=item.get("cnpj"), valor=item.get("valor"),
                    inicio=item.get("inicio"), fim=item.get("fim"), ano=ano, detalhes=detalhes)


def item_contrato(r: dict) -> tuple[str, dict]:
    """`Contrato` gravado (dict do armazém) como (id `ctr_`, item) do `orgao_<ano>.json`."""
    d = r.get("detalhes") or {}
    nome = r.get("fornecedor")
    tipo = TIPO_ANTIGO[r["tipo"]]
    item = {"tipo": tipo, "idFonte": r["id_fonte"], "numero": r.get("numero"), "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome),
            "cnpj": r.get("documento"), "objeto": r.get("objeto"), "inicio": r.get("inicio"), "fim": r.get("fim"), "valor": r.get("valor"),
            "arquivos": [{"url": a.get("url"), "nome": a.get("nome"), "data": a.get("data")} for a in d.get("arquivos") or []], "fonte": r.get("url")}
    item.update({k: d[k] for k in ("modalidade", "situacao") if k in d})
    return ids.gerar_id("ctr", f"{FONTE_ID}_{tipo}", r["id_fonte"]), item


# ---------------------------------------------------------------- etapas

def _trecho_relatorio(html: str) -> str:
    inicio = max(html.find('id="collapse-'), 0)
    fim = html.find("Voltar", inicio)
    return html[inicio: fim if fim >= 0 else len(html)]


def _completa(c, completa) -> bool:
    return c.completa if completa is None else completa


def coletar_emendas(c, completa: bool | None = None) -> None:
    """Planilha de cada ano da página /121. Ano encerrado (anterior ao passado) já lido só na coleta completa."""
    completa = _completa(c, completa)
    deputados = comum.deputados(c)
    pagina = texto(c.get(EMENDAS_URL, timeout=20))
    links = links_emendas(pagina)
    for ano, url in links.items():
        if ano < c.hoje.year - 1 and not completa and comum.arquivo_gravado(c, "emendas", ano):
            continue
        linhas = xlsx_abas(c.baixar(url, timeout=60)).get("Impositivas", [])
        registros = emendas_da_aba(linhas)
        itens = itens_emendas(c, registros, deputados, EMENDAS_URL, ano)
        if ano == max(links):
            cab = next((i for i, linha in enumerate(linhas) if "Autor" in linha.values()), 0)
            c.gravar_amostra("estadual_rj_emendas", {"ano": ano, "linhas": linhas[: cab + 3], "pagina": _trecho_relatorio(pagina)})
        c.substituir("emenda", ano, emendas(itens))
        c.gravar([comum.coleta_arquivo(F_TRANSPARENCIA, "emendas", ano, c.hoje)])
        print(f"RJ: emendas {ano} {len(itens)} de {len(registros)}")


def _itens_do_ano(c, ano: int) -> dict:
    return dict(item_contrato(r) for r in c.armazem.ler(CHAVE, "contrato", ano))


def coletar_orgao(c, completa: bool | None = None) -> None:
    """Lê os relatórios de contratos (o de ano encerrado, uma vez só). Cada contrato fica num ano: o do relatório mais novo que o lista.
    Relatório que não foi lido por inteiro continua também como link."""
    completa = _completa(c, completa)
    hoje = c.hoje
    pagina_contratos = texto(c.get(CONTRATOS_URL, timeout=30))
    pagina_atas = texto(c.get(ATAS_REGISTRO_URL, timeout=30))
    contratos = links_relatorio(pagina_contratos)
    por_ano = itens_orgao(contratos, links_relatorio(pagina_atas))
    anos = set(c.armazem.anos(CHAVE, "contrato")) | {r["ano"] for r in c.armazem.ler(CHAVE, "coleta_arquivo") if r["arquivo"] == "orgao" and r["ano"]}
    envs = {ano: _itens_do_ano(c, ano) for ano in anos}
    lidos = {ano for ano in anos if comum.arquivo_gravado(c, "orgao_lido", ano)}
    novos = {}
    relatorios = [linha for linha in contratos if comum.sem_acento(linha["rotulo"]).lower() == "contratos"]
    for linha in sorted(relatorios, key=lambda linha: linha["ano"]):
        ano = linha["ano"]
        if ano in lidos and ano < hoje.year - 1 and not completa:
            continue
        try:
            conteudo = c.baixar(linha["url"], timeout=60)
            texto_relatorio = texto_pdf(conteudo)
            linhas, ilegiveis = parse_relatorio_contratos(texto_relatorio)
        except PrazoEsgotado:
            raise
        except Exception as erro:  # noqa: BLE001
            c.avisar(f"RJ: relatório de contratos de {ano} não lido: {erro}")
            continue
        if ano == max(a["ano"] for a in relatorios):
            c.gravar_amostra("estadual_rj_orgao", {"contratos": _trecho_relatorio(pagina_contratos), "atas": _trecho_relatorio(pagina_atas),
                                                    "relatorio": texto_relatorio})
        if ilegiveis or not linhas:
            c.avisar(f"RJ: relatório de contratos de {ano} com linhas ilegíveis ({', '.join(ilegiveis) or 'nenhuma lida'})")
        else:
            lidos.add(ano)
        novos |= {iid: (ano, item) for iid, item in contratos_do_relatorio(c, linhas, linha["url"], ano).items()}
    for ano in lidos:   # lido por inteiro: sai o item que era só o link do relatório
        link = ids.gerar_id("ctr", f"{FONTE_ID}_contrato", f"relatorio-{ano}")
        por_ano.get(ano, {}).pop(link, None)
        envs.get(ano, {}).pop(link, None)
    anuais = {ano: {**envs.get(ano, {}), **por_ano.get(ano, {})} for ano in set(envs) | set(por_ano) | {a for a, _ in novos.values()}}
    for iid, (ano, item) in novos.items():
        anuais[ano][iid] = item
    mudados = set(por_ano) | {a for a, _ in novos.values()} | tirar_repetidos(anuais)
    for ano in sorted(mudados):
        c.substituir("contrato", ano, [contrato(item, ano) for item in anuais[ano].values()])
        marcas = [comum.coleta_arquivo(F_CONTRATOS, "orgao", ano, hoje)]
        if ano in lidos:
            marcas.append(comum.coleta_arquivo(F_CONTRATOS, "orgao_lido", ano, hoje))
        c.gravar(marcas)
        print(f"RJ: órgão {ano} {len(anuais[ano])}")


def etapas(coletor) -> list:
    """Etapas de gastos, na ordem. A coleta completa vale a de quando as etapas foram montadas: a leitura de proposições a marca como feita no meio da execução."""
    completa = coletor.completa
    return [("emendas", _com_deputados(coletor, lambda c: coletar_emendas(c, completa))),
            ("contratos e atas de registro", lambda: coletar_orgao(coletor, completa))]


# ---------------------------------------------------------------- contratos (amostras reduzidas das respostas reais)

def conferir_emendas(registro):
    falhas = []
    if not links_emendas(registro["pagina"]):
        falhas.append("página do relatório /121 sem link de planilha por ano")
    regs = emendas_da_aba(registro["linhas"])
    if not regs:
        falhas.append("aba Impositivas sem emendas reconhecidas")
    for r in regs:
        falhas += comum.campos_vazios(r, ("autor", "valor", "objeto"), "emenda")
    return falhas, []


def conferir_orgao(registro):
    falhas = []
    contratos, atas = links_relatorio(registro["contratos"]), links_relatorio(registro["atas"])
    if not any(comum.sem_acento(linha["rotulo"]).lower() == "contratos" for linha in contratos):
        falhas.append("relatório /118 sem linha CONTRATOS")
    if not itens_orgao(contratos, atas):
        falhas.append("nenhum contrato nem ata reconhecidos nos relatórios /118 e /51")
    if not any(re.match(r"Ata\s+\d+/\d{4}\s*-", linha["rotulo"]) for linha in atas):
        falhas.append("relatório /51 sem linha 'Ata NN/AAAA - objeto'")
    linhas, ilegiveis = parse_relatorio_contratos(registro["relatorio"])
    if not linhas or ilegiveis:
        falhas.append(f"PDF de contratos com {len(linhas)} linhas lidas e {len(ilegiveis)} ilegíveis")
    return falhas, []


CONTRATOS_GASTOS = [
    {"nome": "estadual_rj_emendas", "fonte": EMENDAS_URL, "buscar": None, "usados": [], "html": conferir_emendas},
    {"nome": "estadual_rj_orgao", "fonte": CONTRATOS_URL, "buscar": None, "usados": [], "html": conferir_orgao},
]
