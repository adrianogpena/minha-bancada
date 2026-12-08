"""Gastos da Assembleia de MS (ALEMS): CEAP, diárias, remuneração dos deputados, contratos e atas do órgão e regras da verba.

Porte de `scripts/coletar_estadual_ms.py`. Fontes:

- CEAP (cota do exercício da atividade parlamentar), CSV por ano, 2012 em diante (aqui desde 2023):
  https://transparencia2.al.ms.gov.br/ceap/notas/exportar-csv?ano=2026; o comprovante (PDF da nota) é a fonte de cada item;
- diárias: https://transparencia2.al.ms.gov.br/consulta-diarias/exportar-csv?ano=2026 (2021 a 2026: "Não houve despesa", sem itens; só conta e avisa);
- remuneração: PDF mensal "Deputado Estadual" do portal antigo (gerdocumento/1201, ano > mês), lido com pypdf em modo layout; o deputado só é gravado se créditos,
  débitos e líquido do PDF fecharem;
- contratos do órgão (gerdocumento/52, pastas de inexigibilidade, dispensa, pregão, convite, tomada de preço e concorrência por ano e processo) e atas de adesão a
  registro de preços (gerdocumento/1887): só título e link do PDF, sem fornecedor nem valor. Processo sem documento de contrato na pasta não é gravado;
- regras da verba: página da CEAP e PDF do ato da Mesa Diretora (gerdocumento/5477) como link.

Etapas (cada uma falha sozinha): `verbas`, `diárias`, `remuneração`, `órgão` e `regras da verba`. Incremental: CEAP não relê ano anterior ao corrente já lido; remuneração só
lê PDF novo (na releitura completa, a cada `RENOVAR_COMPLETA_DIAS`, relê também os dos dois últimos meses); órgão relê cada processo uma vez a cada 7 a 14 dias; anos
encerrados (anteriores ao passado, já lidos) nunca são relidos.
"""

import io
import re
import zlib
from datetime import date

from coleta.base import PrazoEsgotado, meses_recentes
from coleta.estaduais.ms import comum
from coleta.estaduais.ms.comum import (
    ANO_INICIAL, ATAS_ADESAO, CEAP_CSV, CEAP_PAGINA, CHAVE, DIARIAS_CSV, DIARIAS_PAGINA, MODALIDADES, ORGAO_PASTA, PORTAL, REGRAS_PASTA, REMUNERACAO, TIMEOUT,
    compactar, id_do_pdf, linhas_csv, pasta_do_ano, pasta_do_portal, pdf_arquivo, pdfs_sob)
from coleta.estaduais.ms.legislativo import com_deputados
from nucleo import normalizar

MESES_RECENTES = 2
RELER_PROCESSO_DIAS = 7


def baixar_csv(c, url: str) -> str:
    return c.baixar(url, timeout=TIMEOUT).decode("utf-8-sig", errors="replace")


# ---------------------------------------------------------------- CEAP

def emissao_iso(texto) -> str | None:
    return normalizar.data_br_iso(texto, inteiro=True)


def itens_ceap(linhas: list[dict], ligacao: dict, fonte: str) -> tuple[list[dict], set]:
    itens, sem_par = [], set()
    for linha in linhas:
        nome = linha.get("DEPUTADO", "")
        pid = ligacao.get(nome)
        if not pid:
            sem_par.add(normalizar.nome_limpo(nome))
            continue
        itens.append({"idDeputado": pid, "mes": normalizar.mes_numero(linha.get("MES")), "categoria": " ".join((linha.get("CATEGORIA") or "").split()) or None,
                      **comum.fornecedor(linha.get("FORNECEDOR"), linha.get("CPF/CNPJ")),
                      "valor": normalizar.valor_br(linha.get("VALOR (R$)")), "documento": linha.get("DOCUMENTO") or None,
                      "emissao": emissao_iso(linha.get("EMISSAO")), "fonte": (linha.get("COMPROVANTE") or "").strip() or fonte})
    return itens, sem_par


def verbas(c) -> None:
    deputados = com_deputados(c, "CEAP")
    if deputados is None:
        return
    hoje = c.hoje
    sem_par = set()
    for ano in range(ANO_INICIAL, hoje.year + 1):
        if ano < hoje.year and comum.coleta_lida(c.armazem, "verbas", ano):
            continue
        linhas = linhas_csv(baixar_csv(c, CEAP_CSV.format(ano=ano)), "DEPUTADO")
        ligacao = c.ligar(sorted({linha["DEPUTADO"] for linha in linhas}), deputados)
        itens, sp = itens_ceap(linhas, ligacao, CEAP_PAGINA)
        sem_par |= sp
        if itens or ano == hoje.year:
            comum.guardar(c, "verbas", ano, {"coletadoEm": hoje.isoformat(), "fonte": CEAP_PAGINA, "itens": itens})
            print(f"MS: CEAP {ano}: {len(itens)} itens de {len(linhas)} linhas")
    if sem_par:
        c.avisar(f"MS: CEAP sem deputado eleito em 2022 ({len(sem_par)}): {sorted(sem_par)[:12]}")


# ---------------------------------------------------------------- diárias

def linhas_diarias(texto: str) -> list[dict]:
    """Linhas de diárias com dados; o portal devolve uma linha "Não houve despesa" por mês quando não há."""
    return [linha for linha in linhas_csv(texto, "MES") if "nao houve" not in normalizar.sem_acento(linha.get("INFORMACAO", ""))]


def diarias(c) -> None:
    hoje = c.hoje
    for ano in range(max(ANO_INICIAL, hoje.year - 1), hoje.year + 1):  # só conta e avisa, nada é gravado: anos encerrados não precisam
        n = len(linhas_diarias(baixar_csv(c, DIARIAS_CSV.format(ano=ano))))
        print(f"MS: diárias {ano}: {n} lançamentos" + (" (portal: sem despesa)" if not n else ""))
        if n:
            c.avisar(f"MS: diárias {ano} têm {n} linhas, formato com dados ainda não tratado")


# ---------------------------------------------------------------- remuneração (PDF mensal)

NUM = r"\d{1,3}(?:\.\d{3})*,\d\d"
CABECALHO_NOME = re.compile(r"^(\S.*?\S)\s{2,}(\d\d-\d{6})\s*$")
REFERENCIA = re.compile(r"Refer\S*ncia\s*:\s*([^\W\d_]+)/(\d{4})\s+Folha\s*:\s*(.+?)\s*$")
SUBTOTAL = re.compile(r"Sub Total\s*>>>\s+(" + NUM + r")\s+(" + NUM + r")\s+(" + NUM + r")\s*$")
SUBTOTAL_PARTIDO = re.compile(r"^(?P<resto>.*?)\s*Sub Total\s*>>>\s+(?P<liq>" + NUM + r")\s*$")
DOIS_VALORES = re.compile(r"^\s*(" + NUM + r")\s+(" + NUM + r")\s*$")


def texto_do_pdf(conteudo: bytes) -> list[str]:
    from pypdf import PdfReader
    linhas = []
    for pagina in PdfReader(io.BytesIO(conteudo)).pages:
        linhas += (pagina.extract_text(extraction_mode="layout") or "").split("\n")
    return linhas


def juntar_subtotal(linhas: list[str]) -> list[str]:
    """Quando o rótulo do último evento quebra ("FAP/UNALE - 35ª CHAMADA DO" + "FAP"), o PDF põe o líquido na linha do "Sub Total >>>" e
    crédito e débito na linha seguinte; junta tudo numa linha só, com a sobra do rótulo antes dela."""
    saida, i = [], 0
    while i < len(linhas):
        m = SUBTOTAL_PARTIDO.match(linhas[i])
        dois = DOIS_VALORES.match(linhas[i + 1]) if m and i + 1 < len(linhas) else None
        if m and dois:
            if m.group("resto").strip():
                saida.append("    " + m.group("resto").strip())
            saida.append(f"Sub Total >>>  {dois.group(1)}  {dois.group(2)}  {m.group('liq')}")
            i += 2
        else:
            saida.append(linhas[i])
            i += 1
    return saida


def folha_do_pdf(linhas: list[str]) -> tuple[tuple[int, int] | None, str | None, list[dict]]:
    """((ano, mês) e folha do cabeçalho, [{nome, matricula, creditos: {evento: valor}, debitos: {evento: valor}, totalCredito, totalDebito,
    liquido, ok}]). O evento vai para crédito ou débito pela coluna do número (comparada à do cabeçalho "Evento Crédito Débito"). `ok`
    só quando créditos, débitos e líquido fecham com o subtotal do PDF; sem isso o deputado não vira dado."""
    referencia = folha = None
    deputados, atual, corte, ultimo = [], None, None, None
    for linha in juntar_subtotal(linhas):
        m = REFERENCIA.search(linha)
        if m and referencia is None:
            mes = normalizar.mes_numero(m.group(1))
            referencia, folha = ((int(m.group(2)), mes) if mes else None), m.group(3)
            continue
        cab = CABECALHO_NOME.match(linha)
        if cab and "Evento" not in linha:
            atual = {"nome": compactar(cab.group(1)), "matricula": cab.group(2), "creditos": {}, "debitos": {}, "ok": False}
            deputados.append(atual)
            corte = ultimo = None
            continue
        if atual is None:
            continue
        if re.search(r"Evento\s+Cr\S*dito\s+D\S*bito", linha):
            corte = (re.search(r"Cr\S*dito", linha).end() + re.search(r"D\S*bito", linha).end()) / 2
            ultimo = None
            continue
        st = SUBTOTAL.search(linha)
        if st:
            tc, td, liq = (normalizar.valor_br(g) for g in st.groups())
            atual.update(totalCredito=tc, totalDebito=td, liquido=liq)
            atual["ok"] = bool(atual["creditos"] and abs(round(sum(atual["creditos"].values()), 2) - tc) < 0.005
                               and abs(round(sum(atual["debitos"].values()), 2) - td) < 0.005 and abs(round(tc - td, 2) - liq) < 0.005)
            atual = None
            continue
        if corte is None:
            continue
        m_val = re.search(r"\s(" + NUM + r")\s*$", linha)
        rotulo = compactar(linha[:m_val.start()] if m_val else linha)
        if not m_val:
            if rotulo and ultimo and not re.search(r"\d", rotulo):
                coluna, antigo = ultimo
                coluna[compactar(f"{antigo} {rotulo}")] = coluna.pop(antigo)
                ultimo = (coluna, compactar(f"{antigo} {rotulo}"))
            continue
        coluna = atual["creditos"] if m_val.end(1) <= corte else atual["debitos"]
        coluna[rotulo] = normalizar.valor_br(m_val.group(1))
        ultimo = (coluna, rotulo)
    return referencia, folha, deputados


def itens_remuneracao(c, deputados_pdf: list[dict], arquivo: dict, deputados: list[dict]) -> list[dict]:
    """Um item por deputado do PDF cuja conta fecha e cujo nome liga a um deputado (só por `Coletor.ligar`)."""
    validos = [d for d in deputados_pdf if d["ok"]]
    ligados = c.ligar(sorted({d["nome"] for d in validos}), deputados)
    itens = []
    for d in validos:
        pid = ligados.get(d["nome"])
        if not pid:
            continue
        componentes = {**{rotulo.title(): v for rotulo, v in d["creditos"].items()}, "descontos": d["totalDebito"]}
        itens.append({"idDeputado": pid, "mes": arquivo["mes"], "bruto": d["totalCredito"], "liquido": d["liquido"], "componentes": componentes,
                      "matricula": d["matricula"], "pdf": arquivo["id"], "fonte": arquivo["url"]})
    return sorted(itens, key=lambda i: (i["idDeputado"], i["mes"]))


def arquivos_da_folha(c, ano: int) -> list[dict]:
    pasta = pasta_do_ano(c, REMUNERACAO, ano)
    if not pasta:
        return []
    achados = []
    for titulo, url in pasta_do_portal(c, pasta)[1]:
        mes = normalizar.mes_numero(titulo)
        if mes:
            achados.append({"ano": ano, "mes": mes, "id": id_do_pdf(url), "url": url})
    return sorted(achados, key=lambda a: (a["mes"], a["id"]))


def remuneracao(c) -> None:
    deputados = com_deputados(c, "remuneração")
    if deputados is None:
        return
    hoje = c.hoje
    for ano in range(ANO_INICIAL, hoje.year + 1):
        if comum.encerrado(c, "remuneracao", ano):
            continue
        arquivos = arquivos_da_folha(c, ano)
        if not arquivos:
            c.avisar(f"MS: remuneração {ano}: nenhum PDF mensal na pasta; mantém o arquivo anterior")
            continue
        anterior = comum.conteudo(c.armazem, "remuneracao", ano) or {}
        completa_em = anterior.get("completaEm")
        completa_velha = c.completa
        recentes = meses_recentes(hoje, MESES_RECENTES)
        lidos, itens = dict(anterior.get("pdfs") or {}), list(anterior.get("itens") or [])
        novos = falhas = 0
        interrompido = None
        for a in arquivos:
            if a["id"] in lidos and not (completa_velha and (ano, a["mes"]) in recentes):
                continue
            try:
                referencia, folha, pdf = folha_do_pdf(texto_do_pdf(c.baixar(a["url"], timeout=180)))
                if referencia != (a["ano"], a["mes"]) or "deputado" not in (folha or "").lower():
                    raise RuntimeError(f"PDF é da folha {folha!r} de {referencia}, a pasta diz {a['ano']}-{a['mes']:02d}")
                achados = itens_remuneracao(c, pdf, a, deputados)
                if len(achados) < len(pdf):
                    c.avisar(f"MS: remuneração {ano}-{a['mes']:02d}: {len(pdf) - len(achados)} de {len(pdf)} deputados do PDF ficaram de fora "
                             "(conta que não fecha ou nome sem par)")
                if not achados:
                    raise RuntimeError("nenhum deputado lido")
            except PrazoEsgotado as e:
                interrompido = e
                break
            except Exception as e:  # noqa: BLE001
                falhas += 1
                c.avisar(f"{CHAVE}: remuneração {ano}-{a['mes']:02d} (PDF {a['id']}): {e}")
                continue
            itens = [i for i in itens if i.get("pdf") != a["id"]] + achados
            lidos[a["id"]] = a["mes"]
            novos += 1
        if novos or not anterior:
            completa = hoje.isoformat() if completa_velha and not falhas and not interrompido else completa_em
            comum.guardar(c, "remuneracao", ano, {"coletadoEm": hoje.isoformat(), "completaEm": completa, "fonte": PORTAL.format(REMUNERACAO), "pdfs": lidos,
                                                   "itens": sorted(itens, key=lambda i: (i["mes"], i["idDeputado"]))})
        print(f"MS: remuneração {ano}: {novos} PDFs lidos, {len(lidos)} no arquivo ({falhas} falhas)")
        if interrompido:
            raise interrompido


# ---------------------------------------------------------------- contratos e atas de adesão do órgão (PDFs)

def tem_contrato(arquivos: list[tuple[str, str]]) -> bool:
    titulos = [normalizar.sem_acento(t) for t, _ in arquivos]
    return any("contrato" in t and "minuta" not in t for t in titulos)


def item_contrato(modalidade: str, ano: int, processo: str, pasta: str, arquivos: list[tuple[str, str]]) -> tuple[str, dict] | None:
    """Processo de contratação (pasta `processo` do ano) com documento de contrato: título e links dos PDFs, sem fornecedor nem valor (o
    portal não os traz). Id `ctr_` da pasta do processo. Sem documento de contrato na pasta: None."""
    if not tem_contrato(arquivos):
        return None
    titulo = f"{modalidade} {processo}/{ano}"
    return comum.item_orgao("contrato", pasta, objeto=titulo, numero=f"{processo}/{ano}", arquivos=[pdf_arquivo(t, u) for t, u in arquivos],
                            fonte=PORTAL.format(pasta), modalidade=modalidade, titulo=titulo, ano=ano)


def item_ata_adesao(ano: int, titulo: str, url: str, pasta: str) -> tuple[str, dict]:
    return comum.item_orgao("ata_adesao", id_do_pdf(url), objeto=titulo, arquivos=[pdf_arquivo(titulo, url)], fonte=PORTAL.format(pasta), titulo=titulo, ano=ano)


def orgao(c) -> None:
    hoje = c.hoje
    for ano in range(ANO_INICIAL, hoje.year + 1):
        if comum.encerrado(c, "orgao", ano):
            continue
        anterior = comum.conteudo(c.armazem, "orgao", ano) or {}
        itens = dict(anterior.get("itens") or {})
        vistos = dict(anterior.get("vistos") or {})
        lidos = 0
        try:
            for modalidade, raiz in MODALIDADES.items():
                pasta_ano = pasta_do_ano(c, raiz, ano)
                if not pasta_ano:
                    continue
                for pid, nome in pasta_do_portal(c, pasta_ano)[0]:
                    ultima = vistos.get(pid)
                    if ultima and (hoje - date.fromisoformat(ultima)).days < RELER_PROCESSO_DIAS + zlib.crc32(pid.encode()) % RELER_PROCESSO_DIAS:
                        continue
                    achado = item_contrato(modalidade, ano, nome, pid, pdfs_sob(c, pid, 0))
                    if achado:
                        itens[achado[0]] = achado[1]
                    vistos[pid] = hoje.isoformat()
                    lidos += 1
            pasta_adesao = pasta_do_ano(c, ATAS_ADESAO, ano)
            if pasta_adesao:
                for titulo, url in pdfs_sob(c, pasta_adesao, 1):
                    k, item = item_ata_adesao(ano, titulo, url, pasta_adesao)
                    itens[k] = item
        finally:
            if itens or anterior:
                comum.guardar(c, "orgao", ano, {"coletadoEm": hoje.isoformat(), "fonte": PORTAL.format(ORGAO_PASTA), "vistos": vistos, "itens": itens})
        contratos = sum(i["tipo"] == "contrato" for i in itens.values())
        print(f"MS: órgão {ano}: {lidos} processos lidos agora; {contratos} contratos e {len(itens) - contratos} atas de adesão no arquivo (só título e link)")


# ---------------------------------------------------------------- regras da verba

def regras(c) -> None:
    documentos = [{"titulo": "Cota para o Exercício da Atividade Parlamentar (CEAP): explicação no Portal da Transparência", "url": CEAP_PAGINA,
                   "ano": None, "atualizadoEm": None}]
    documentos += [{"titulo": titulo, "url": url, "ano": None, "atualizadoEm": None} for titulo, url in pasta_do_portal(c, REGRAS_PASTA)[1]]
    if len(documentos) < 2:
        raise RuntimeError("nenhum ato da CEAP na pasta de regulamentação; mantém o arquivo anterior")
    c.substituir("regra_ressarcimento", None, [comum.regra({"url": documentos[1]["url"], "ano": None, "titulo": documentos[1]["titulo"],
                                                            "fonte": PORTAL.format(REGRAS_PASTA), "documentos": documentos})])
    print(f"MS: regras da verba: {len(documentos)} documentos")


def etapas(c) -> list:
    return [("verbas", lambda: verbas(c)), ("diárias", lambda: diarias(c)), ("remuneração", lambda: remuneracao(c)), ("órgão", lambda: orgao(c)),
            ("regras da verba", lambda: regras(c))]


# ---------------------------------------------------------------- contratos de API (tests/fixtures/contratos)

def _coletor():
    from coleta.estaduais.ms import Coletor

    return Coletor()


def _contrato_ceap(ctx):
    texto = baixar_csv(_coletor(), CEAP_CSV.format(ano=date.today().year))
    return {"csv": "\n".join(texto.splitlines()[:12])}


def _conferir_ceap(registro):
    linhas = linhas_csv(registro["csv"], "DEPUTADO")
    if not linhas:
        return ["CSV da CEAP sem cabeçalho Deputado ou sem linhas"], []
    falhas = []
    falhas += comum.faltando(linhas[0], ("ANO", "MES", "CATEGORIA", "CPF/CNPJ", "FORNECEDOR", "DOCUMENTO", "EMISSAO", "VALOR (R$)", "COMPROVANTE"), "CSV da CEAP")
    if normalizar.valor_br(linhas[0].get("VALOR (R$)")) is None:
        falhas.append("valor da CEAP ilegível")
    if normalizar.mes_numero(linhas[0].get("MES")) is None:
        falhas.append("mês da CEAP não reconhecido")
    return falhas, []


def _contrato_diarias(ctx):
    texto = baixar_csv(_coletor(), DIARIAS_CSV.format(ano=date.today().year))
    return {"csv": "\n".join(texto.splitlines()[:8])}


def _conferir_diarias(registro):
    linhas = linhas_csv(registro["csv"], "MES")
    if not linhas:
        return ["CSV de diárias sem cabeçalho Mês ou sem linhas"], []
    return [], []


def _contrato_portal(ctx):
    c = _coletor()
    anos = comum.baixar_html(c, PORTAL.format(REMUNERACAO))
    pasta = pasta_do_ano(c, REMUNERACAO, date.today().year)
    meses = comum.baixar_html(c, PORTAL.format(pasta)) if pasta else ""
    return {"anos": anos[anos.find("<tbody>"):][:4000], "meses": meses[meses.find("<tbody>"):][:4000]}


def _conferir_portal(registro):
    anos, meses = comum.ler_pasta(registro.get("anos", "")), comum.ler_pasta(registro.get("meses", ""))
    falhas = []
    if not any(t.strip().isdigit() for _, t in anos[0]):
        falhas.append("pasta da remuneração sem subpastas por ano")
    if not any(normalizar.mes_numero(t) for t, _ in meses[1]):
        falhas.append("pasta do ano sem PDF mensal")
    return falhas, []


def _contrato_folha(ctx):
    c = _coletor()
    arquivos = arquivos_da_folha(c, date.today().year) or arquivos_da_folha(c, date.today().year - 1)
    linhas = texto_do_pdf(c.baixar(arquivos[-1]["url"], timeout=180))
    corte = [i for i, linha in enumerate(linhas) if SUBTOTAL.search(linha)][2] + 1
    return {"texto": "\n".join(linhas[:corte])}


def _conferir_folha(registro):
    referencia, folha, deputados = folha_do_pdf(registro.get("texto", "").split("\n"))
    falhas = []
    if not referencia or "deputado" not in (folha or "").lower():
        falhas.append("cabeçalho da folha sem referência ou sem a folha de deputado estadual")
    if not deputados or not all(d["ok"] for d in deputados):
        falhas.append("folha sem deputado ou com conta que não fecha")
    return falhas, []


CONTRATOS_CEAP = [
    {"nome": "estadual_ms_ceap", "fonte": CEAP_PAGINA, "buscar": _contrato_ceap, "html": _conferir_ceap},
    {"nome": "estadual_ms_diarias", "fonte": DIARIAS_PAGINA, "buscar": _contrato_diarias, "html": _conferir_diarias},
]
CONTRATOS_FOLHA = [
    {"nome": "estadual_ms_portal", "fonte": PORTAL.format(REMUNERACAO), "buscar": _contrato_portal, "html": _conferir_portal},
    {"nome": "estadual_ms_folha", "fonte": PORTAL.format(REMUNERACAO), "buscar": _contrato_folha, "html": _conferir_folha},
]
