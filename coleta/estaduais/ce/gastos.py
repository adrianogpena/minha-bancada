"""Parte de gastos da Assembleia do Ceará (Alece): verba de desempenho parlamentar, remuneração, diárias, contratos e atas do órgão, regras da verba e gabinete.

Porte das funções de gastos de `scripts/coletar_estadual_ce.py`. Tudo vem do portal da transparência (`transparencia.al.ce.gov.br`). A Alece não publica
licitações nem emendas abertas (a página de emendas só traz o quadro consolidado da LOA): não há etapa para elas, como no coletor antigo. Os deputados vêm da
etapa `deputados` (`comum.deputados`), com o slug da ficha como id; as etapas de gastos rodam depois dela.

Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma), com o que o incremental relê:
- `verba`: CSV por mês (VDP) de ANO_VDP ao ano da coleta. Ano encerrado já lido não é baixado; nos outros, lê os meses que faltam e os `MESES_RECENTES`
  últimos (na releitura completa, todos). Cada mês lido troca só os itens dele; mês que falha avisa e mantém o que havia.
- `remuneração`: CSV mensal de todo o pessoal (só as linhas DEPUTADOS) de ANO_REMUNERACAO ao ano da coleta; mesma regra dos meses da verba.
- `diárias`: CSV anual. Ano encerrado já lido não é baixado; o ano da coleta é lido todo dia; o anterior só na releitura completa, se faltar ou nos
  `MESES_RECENTES` primeiros meses do ano.
- `contratos e atas`: API JSON paginada por ano (`ano_contrato`); ano encerrado já lido não é baixado; lista vazia com o ano já gravado mantém o anterior.
- `regras da VDP`: normativos listados na página da verba.
- `gabinete`: lotação "GABINETE DEPUTADO(A) <nome>" no modal de cada linha da página de pessoal (~170 páginas), relida quando sai mês novo ou a foto passa de
  GABINETE_DIAS (não depende da releitura completa).

Registros e `detalhes` (o que não tem campo no esquema, com as chaves do arquivo antigo):
- `Despesa` tipo `verba` <- `verbas_<ano>.json` (`parlamentar` = idDeputado; `categoria`, `fornecedor`, `documento` = cnpj; `url` = a página do mês, de onde sai o
  mês baixado; `id_fonte` = `verba|<idDeputado>|<mes>|<empenho>|<cnpj>|<valor>`, com `#2`... se repete; `detalhes`: ordem, empenho, descricao).
- `Despesa` tipo `remuneracao` <- `remuneracao_<ano>.json` (`valor` = bruto; `id_fonte` = `remuneracao|<idDeputado>|<mes>`; `detalhes`: ordem, liquido, componentes).
- `Despesa` tipo `diaria` <- `diarias_<ano>.json` (`data`; `id_fonte` = `diaria|<idDeputado>|<data>|<empenho>|<valor>`; `detalhes`: ordem, destino, motivo, empenho).
- `Servidor` <- `gabinete.json` (`id_fonte` = matrícula; `gabinete_de` = idDeputado; `cargo`; `ano`, `mes` da página; `detalhes`: ordem, simbolo).
- `Contrato` <- `orgao_<ano>.json` (`id_fonte` = id_contrato da API; `tipo` contrato ou ata; `documento` = CNPJ; `detalhes`: tipo (o antigo: contrato ou
  ata_registro), especie, aditivos); o id `ctr_` se refaz com `comum.FONTE_ID` + tipo antigo + id_fonte.
- `RegraRessarcimento` <- `regras_ressarcimento.json` (`url` = o PDF vigente mais novo, `ano_documento`; `detalhes`: titulo, fonte, documentos).
- `ColetaArquivo` guarda o `coletadoEm` de `verbas`, `remuneracao`, `diarias`, `orgao` (por ano) e `gabinete` (sem ano; `detalhes`: ano, mes).
"""

import base64
import csv
import io
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from coleta.base import PrazoEsgotado, meses_recentes
from coleta.estaduais.ce import comum
from coleta.estaduais.ce.comum import (
    ANO_ORGAO, ANO_REMUNERACAO, ANO_VDP, CASA, CHAVE, CONTRATOS_API, CONTRATOS_PAGINA, DIARIAS_PAGINA, EM_PARALELO, F_TRANSP, FONTE_ID, GABINETE_DIAS,
    GABINETE_LOTACAO, PESSOAL_PAGINA, TIMEOUT, TIMEOUT_CSV, VDP_PAGINA)
from coleta.estaduais.ce.legislativo import _amostra, _gravando
from nucleo import ids, normalizar
from nucleo.esquemas import Contrato, Despesa, Servidor
from nucleo.esquemas.base import Registro

MESES_RECENTES = 2   # meses relidos a cada coleta (correções da fonte); os outros só se faltarem
CSV_VDP = f"{VDP_PAGINA}/csv"
CSV_PESSOAL = f"{PESSOAL_PAGINA}/csv"
TIPO_NOVO = {"contrato": "contrato", "ata_registro": "ata"}


class RegraRessarcimento(Registro):
    """Normativo vigente mais novo da verba (`regras_ressarcimento.json`); `url` é o PDF e `detalhes` guarda título, página e a lista de documentos."""

    ENTIDADE = "regra_ressarcimento"
    ano_documento: int | None = None


# ---------------------------------------------------------------- utilidades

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


def por_ordem(registros):
    return sorted(registros, key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))


def marca_de(armazem, arquivo: str, ano: int | None) -> dict | None:
    """O `ColetaArquivo` gravado do arquivo antigo `arquivo` (do ano), ou None."""
    return next((r for r in armazem.ler(CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def coleta_arquivo(arquivo: str, ano: int | None, dia: date | str, detalhes: dict | None = None) -> comum.ColetaArquivo:
    return comum.ColetaArquivo(fonte_id=F_TRANSP, id_fonte=f"{arquivo}-{'sem-ano' if ano is None else ano}", ano=ano, arquivo=arquivo,
                               coletado_em=dia if isinstance(dia, str) else dia.isoformat(), detalhes=detalhes or {})


def encerrado(c, arquivo: str, ano: int) -> bool:
    """Ano anterior ao passado com o arquivo já gravado: não muda mais e não é baixado de novo."""
    return ano < c.hoje.year - 1 and marca_de(c.armazem, arquivo, ano) is not None


def despesas_gravadas(c, ano: int, tipo: str) -> list[dict]:
    return por_ordem(d for d in c.armazem.ler(CHAVE, "despesa", ano) if d["tipo"] == tipo)


def trocar_despesas(c, ano: int, tipo: str, novas: list[Despesa]) -> None:
    """Troca as despesas do `tipo` no ano e mantém as dos outros tipos, que dividem o arquivo."""
    mantidas = [Despesa.model_validate(d) for d in c.armazem.ler(CHAVE, "despesa", ano) if d["tipo"] != tipo]
    c.substituir("despesa", ano, mantidas + list(novas))
    c.contagem["despesa"] -= len(mantidas)


def por_ano(c, rotulo: str, anos, fn) -> None:
    """Roda `fn(ano)` para cada ano; o ano que falha só avisa, para não derrubar os outros."""
    for ano in anos:
        try:
            fn(ano)
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            c.avisar(f"CE: {rotulo} {ano}: {e}")


def deputados_gravados(c) -> list[dict]:
    deputados = comum.deputados(c)
    if not deputados:
        raise RuntimeError("sem deputados gravados")
    return deputados


# ---------------------------------------------------------------- CSVs do portal

def linhas_csv(texto: str, cabecalho_em: str) -> list[dict]:
    """Linhas do CSV com ';' como dicts de cabeçalho sem acento; ignora o que vem antes da linha com `cabecalho_em`."""
    todas = list(csv.reader(io.StringIO(texto), delimiter=";"))
    inicio = next((i for i, linha in enumerate(todas) if cabecalho_em in [normalizar.sem_acento(x).upper() for x in linha]), None)
    if inicio is None:
        return []
    cab = [normalizar.sem_acento(x).upper() for x in todas[inicio]]
    return [dict(zip(cab, linha, strict=False)) for linha in todas[inicio + 1:] if any(x.strip() for x in linha)]


def mes_do_item(item: dict) -> int | None:
    """Mês baixado de um item de verba: o da página de origem (`?mes=`), que vale também quando o PERIODO do CSV vem ilegível."""
    achado = re.search(r"[?&]mes=(\d+)", item.get("fonte") or "")
    return int(achado.group(1)) if achado else item.get("mes")


def meses_a_ler(c, arquivo: str, ano: int, tipo: str) -> list[int]:
    """Meses do ano a baixar: os que faltam, os `MESES_RECENTES` últimos; ano encerrado: nenhum; releitura completa: todos até o mês atual."""
    if ano > c.hoje.year or encerrado(c, arquivo, ano):
        return []
    todos = set(range(1, (c.hoje.month if ano == c.hoje.year else 12) + 1))
    if c.completa:
        return sorted(todos)
    lidos = {mes_do_item({"fonte": d.get("url"), "mes": d.get("mes")}) for d in c.armazem.ler(CHAVE, "despesa", ano) if d["tipo"] == tipo}
    recentes = {m for a, m in meses_recentes(c.hoje, MESES_RECENTES) if a == ano}
    return sorted(((todos - lidos) | recentes) & todos)


def etapa_mensal(c, rotulo: str, arquivo: str, tipo: str, primeiro: int, baixar_mes, montar, despesas, item_de, avisar_sem_par: str) -> None:
    """Lê os meses a baixar de cada ano, troca só os itens deles e grava o ano ao fim; `montar(ano, mes, texto)` devolve (itens, sem_par)."""
    deputados = deputados_gravados(c)
    sem_par: set = set()

    def um_ano(ano: int) -> None:
        meses = meses_a_ler(c, arquivo, ano, tipo)
        if not meses:
            return
        por_mes: dict = {}
        for d in despesas_gravadas(c, ano, tipo):
            item = item_de(d)
            por_mes.setdefault(mes_do_item(item), []).append(item)
        prazo: list = []

        def baixar(mes):
            try:
                return mes, baixar_mes(ano, mes), None
            except PrazoEsgotado as e:
                prazo.append(e)
                return mes, None, e
            except Exception as e:  # noqa: BLE001
                return mes, None, e

        with ThreadPoolExecutor(EM_PARALELO) as ex:
            baixados = list(ex.map(baixar, meses))
        lidos = 0
        for mes, texto, erro in baixados:
            if erro is None:
                try:
                    itens, sp = montar(ano, mes, texto, deputados)
                except Exception as e:  # noqa: BLE001
                    erro = e
            if erro is not None:
                if not isinstance(erro, PrazoEsgotado):
                    c.avisar(f"CE: {rotulo} {ano}-{mes:02d}: {erro}")
                continue
            por_mes[mes] = itens
            sem_par.update(sp)
            lidos += 1
        if lidos:
            todos = [i for m in sorted(por_mes, key=lambda m: (m is None, m or 0)) for i in por_mes[m]]
            if todos or ano == c.hoje.year or marca_de(c.armazem, arquivo, ano):
                trocar_despesas(c, ano, tipo, despesas(todos, ano))
                c.gravar([coleta_arquivo(arquivo, ano, c.hoje)])
                print(f"CE: {rotulo} {ano}: {len(todos)} itens")
        if prazo:
            raise prazo[0]

    try:
        por_ano(c, rotulo, range(primeiro, c.hoje.year + 1), um_ano)
    finally:
        if sem_par:
            print(f"AVISO: CE: {avisar_sem_par} ({len(sem_par)}): {sorted(sem_par)[:12]}", file=sys.stderr)


def texto_csv(c, url: str, **params) -> str:
    return comum.decodificar(c.baixar(url, params=params or None, timeout=TIMEOUT_CSV))


# ---------------------------------------------------------------- verba de desempenho parlamentar

def itens_vdp(linhas: list[dict], ligacao: dict, fonte: str) -> tuple[list[dict], set]:
    itens, sem_par = [], set()
    for linha in linhas:
        nome = linha.get("DEPUTADO", "")
        pid = ligacao.get(nome)
        if not pid:
            sem_par.add(normalizar.nome_limpo(nome))
            continue
        periodo = (linha.get("PERIODO") or "").split("/")
        achado = normalizar.documento(linha.get("CNPJ"))
        itens.append({"idDeputado": pid, "mes": int(periodo[0]) if periodo[0].isdigit() else None,
                      "categoria": comum.compactar(linha.get("DESCRICAO")), "fornecedor": comum.compactar(linha.get("CREDOR")),
                      "cnpj": achado[1] if achado else None, "valor": normalizar.valor_br(linha.get("VALOR")), "empenho": linha.get("EMPENHO") or None,
                      "descricao": " ".join((linha.get("DESCRICAO") or "").split()) or None, "fonte": fonte})
    return itens, sem_par


def verbas(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens do `verbas_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = [f"verba|{i['idDeputado']}|{i.get('mes') or ''}|{i.get('empenho') or ''}|{i.get('cnpj') or ''}|{i.get('valor')}" for i in itens]
    return [Despesa(fonte_id=F_TRANSP, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="verba", parlamentar=i["idDeputado"], ano=ano, mes=i.get("mes"),
                    valor=i.get("valor"), categoria=i.get("categoria"), fornecedor=i.get("fornecedor"), documento=i.get("cnpj"),
                    detalhes={"ordem": ordem, "empenho": i.get("empenho"), "descricao": i.get("descricao")})
            for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True))]


def item_verba(r: dict) -> dict:
    """`Despesa` de verba gravada (dict do armazém) como item do `verbas_<ano>.json`."""
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "categoria": r.get("categoria"), "fornecedor": r.get("fornecedor"), "cnpj": r.get("documento"),
            "valor": r.get("valor"), "empenho": d.get("empenho"), "descricao": d.get("descricao"), "fonte": r.get("url")}


def verba(c) -> None:
    gravada = []

    def baixar_mes(ano, mes):
        texto = texto_csv(c, CSV_VDP, mes=mes, ano=ano)
        if _gravando() and not gravada and linhas_csv(texto, "DEPUTADO"):
            gravada.append(texto)
            _amostra(c, "estadual_ce_vdp", VDP_PAGINA, {"csv": "\n".join(texto.splitlines()[:6])})
        return texto

    def montar(ano, mes, texto, deputados):
        linhas = linhas_csv(texto, "DEPUTADO")
        ligacao = c.ligar(sorted({linha["DEPUTADO"] for linha in linhas}), deputados, uf=comum.UF)
        return itens_vdp(linhas, ligacao, f"{VDP_PAGINA}?mes={mes}&ano={ano}")

    etapa_mensal(c, "verba", "verbas", "verba", ANO_VDP, baixar_mes, montar, verbas, item_verba, "VDP sem deputado atual")


# ---------------------------------------------------------------- remuneração

def itens_remuneracao(linhas: list[dict], ligacao: dict, ano: int, mes: int) -> tuple[list[dict], set]:
    itens, sem_par = [], set()
    for linha in linhas:
        if (linha.get("CATEGORIA") or "").strip().upper() != "DEPUTADOS":
            continue
        pid = ligacao.get(linha.get("NOME", ""))
        if not pid:
            sem_par.add(linha.get("NOME", ""))
            continue
        componentes = {"descontosLegais": normalizar.valor_br(linha.get("DESCONTOS LEGAIS")),
                       "abatimentoTeto": normalizar.valor_br(linha.get('ABATIMENTO EM FUNCAO DO "TETO" CONSTITUCIONAL')),
                       "decimoTerceiro": normalizar.valor_br(linha.get("13O SAL / ADTO 13O SAL")),
                       "descontosDecimoTerceiro": normalizar.valor_br(linha.get("DESCONTOS ADTO 13O SAL"))}
        itens.append({"idDeputado": pid, "mes": mes, "bruto": normalizar.valor_br(linha.get("REMUNERACAO BRUTA")),
                      "liquido": normalizar.valor_br(linha.get("REMUNERACAO LIQUIDA")),
                      "componentes": {k: v for k, v in componentes.items() if v}, "fonte": f"{PESSOAL_PAGINA}?mes={mes:02d}&ano={ano}"})
    return itens, sem_par


def remuneracoes(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens do `remuneracao_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = [f"remuneracao|{i['idDeputado']}|{i['mes']}" for i in itens]
    return [Despesa(fonte_id=F_TRANSP, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="remuneracao", parlamentar=i["idDeputado"], ano=ano, mes=i["mes"],
                    valor=i.get("bruto"), detalhes={"ordem": ordem, "liquido": i.get("liquido"), "componentes": i.get("componentes") or {}})
            for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True))]


def item_remuneracao(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "bruto": r.get("valor"), "liquido": d.get("liquido"), "componentes": d.get("componentes") or {},
            "fonte": r.get("url")}


def remuneracao(c) -> None:
    gravada = []

    def baixar_mes(ano, mes):
        texto = texto_csv(c, CSV_PESSOAL, mes=f"{mes:02d}", ano=ano)
        if _gravando() and not gravada and ";DEPUTADOS;" in texto:
            gravada.append(texto)
            linhas = texto.splitlines()
            _amostra(c, "estadual_ce_pessoal", PESSOAL_PAGINA, {"csv": "\n".join(linhas[:1] + [x for x in linhas if ";DEPUTADOS;" in x][:2])})
        return texto

    def montar(ano, mes, texto, deputados):
        linhas = linhas_csv(texto, "NOME")
        nomes = sorted({linha.get("NOME", "") for linha in linhas if (linha.get("CATEGORIA") or "").upper() == "DEPUTADOS"})
        return itens_remuneracao(linhas, c.ligar(nomes, deputados, uf=comum.UF), ano, mes)

    etapa_mensal(c, "remuneração", "remuneracao", "remuneracao", ANO_REMUNERACAO, baixar_mes, montar, remuneracoes, item_remuneracao,
                 "remuneração sem deputado atual")


# ---------------------------------------------------------------- diárias

def itens_diarias(linhas: list[dict], ligacao: dict, ano: int) -> tuple[list[dict], set]:
    itens, sem_par = [], set()
    for linha in linhas:
        nome = linha.get("BENEFICIARIO", "")
        pid = ligacao.get(nome)
        if not pid:
            sem_par.add(nome)
            continue
        itens.append({"idDeputado": pid, "data": comum.iso_data(linha.get("DATA PAGAMENTO")), "destino": None,
                      "motivo": " ".join((linha.get("DESCRICAO") or "").split()) or None, "valor": normalizar.valor_br(linha.get("VALOR")),
                      "empenho": linha.get("EMPENHO") or None, "fonte": f"{DIARIAS_PAGINA}?ano={ano}"})
    return itens, sem_par


def diarias(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens do `diarias_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = [f"diaria|{i['idDeputado']}|{i.get('data') or ''}|{i.get('empenho') or ''}|{i.get('valor')}" for i in itens]
    return [Despesa(fonte_id=F_TRANSP, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="diaria", parlamentar=i["idDeputado"], ano=ano, data=i.get("data"),
                    valor=i.get("valor"), detalhes={"ordem": ordem, "destino": i.get("destino"), "motivo": i.get("motivo"), "empenho": i.get("empenho")})
            for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True))]


def item_diaria(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "data": r.get("data"), "destino": d.get("destino"), "motivo": d.get("motivo"), "valor": r.get("valor"),
            "empenho": d.get("empenho"), "fonte": r.get("url")}


def diarias_a_ler(c, ano: int) -> bool:
    if encerrado(c, "diarias", ano):
        return False
    if c.completa or ano >= c.hoje.year or marca_de(c.armazem, "diarias", ano) is None:
        return True
    return any(a == ano for a, _ in meses_recentes(c.hoje, MESES_RECENTES))


def diarias_do_ano(c, ano: int, deputados: list[dict]) -> None:
    if not diarias_a_ler(c, ano):
        return
    texto = texto_csv(c, DIARIAS_PAGINA, ano=ano, export="csv")
    linhas = linhas_csv(texto, "BENEFICIARIO")
    if _gravando() and linhas:
        _amostra(c, "estadual_ce_diarias", DIARIAS_PAGINA, {"csv": "\n".join(texto.splitlines()[:4])})
    ligacao = c.ligar(sorted({linha.get("BENEFICIARIO", "") for linha in linhas}), deputados, uf=comum.UF)
    itens, _ = itens_diarias(linhas, ligacao, ano)
    if itens or ano == c.hoje.year or marca_de(c.armazem, "diarias", ano):
        trocar_despesas(c, ano, "diaria", diarias(itens, ano))
        c.gravar([coleta_arquivo("diarias", ano, c.hoje)])
        print(f"CE: diarias {ano}: {len(itens)} itens")


def diarias_etapa(c) -> None:
    deputados = deputados_gravados(c)
    por_ano(c, "diárias", range(ANO_REMUNERACAO, c.hoje.year + 1), lambda ano: diarias_do_ano(c, ano, deputados))


# ---------------------------------------------------------------- despesas do órgão (contratos e atas)

def tipo_orgao(especie: str | None) -> str:
    return "ata_registro" if re.search(r"ATA\s+DE\s+REGISTRO", especie or "", re.I) else "contrato"


def data_plausivel(iso: str | None) -> str | None:
    """Data ISO com ano absurdo (digitação na fonte, como 0202) vale como ausente: não se adivinha o ano certo."""
    return iso if iso and "1900" <= iso[:4] <= "2100" else None


def itens_do_orgao(linhas: list[dict]) -> dict:
    """{id: item} dos contratos da API; a API repete a linha por lote, então vale o id_contrato. Fiscal e gestor (servidores) ficam de fora."""
    itens = {}
    for lin in linhas:
        if not lin.get("id_contrato"):
            continue
        especie = comum.compactar(lin.get("especie_contrato"))
        tipo = tipo_orgao(especie)
        nome = comum.compactar(lin.get("contratado_contrato"))
        achado = normalizar.documento(lin.get("cpfcnpj_contrato")) if lin.get("cpfcnpj_contrato") else None
        valor = lin.get("valorvencedor_contrato")
        id_fonte = str(lin["id_contrato"])
        itens[ids.gerar_id("ctr", f"{FONTE_ID}_{tipo}", id_fonte)] = {
            "tipo": tipo, "idFonte": id_fonte, "numero": f"{lin.get('numero_contrato')}/{lin.get('ano_contrato')}", "fornecedor": nome,
            "nomeChave": normalizar.nome_chave(nome), "cnpj": achado[1] if achado and achado[0] == "cnpj" else None,
            "objeto": comum.compactar(lin.get("objeto_contrato")), "inicio": data_plausivel(normalizar.data_br_iso(lin.get("iniciovigencia_contrato"))),
            "fim": data_plausivel(normalizar.data_br_iso(lin.get("fimvigencia_contrato"))),
            "valor": valor if isinstance(valor, (int, float)) or valor is None else normalizar.valor_br(valor), "arquivos": [], "fonte": CONTRATOS_PAGINA,
            "especie": especie, "aditivos": len(lin.get("aditivos") or [])}
    return itens


def contratos_do_ano(c, ano: int) -> list[dict]:
    linhas, pagina = [], 1
    while True:
        r = c.json(CONTRATOS_API, params={"ano_contrato": ano, "page": pagina}, timeout=TIMEOUT)
        linhas += r.get("data") or []
        if pagina >= ((r.get("pagination") or {}).get("last_page") or 1):
            return linhas
        pagina += 1


def contrato(item: dict, ano: int) -> Contrato:
    """Item do `orgao_<ano>.json` antigo como `Contrato`."""
    detalhes = {"tipo": item["tipo"], "especie": item.get("especie"), "aditivos": item.get("aditivos")}
    return Contrato(fonte_id=F_TRANSP, id_fonte=str(item["idFonte"]), url=item.get("fonte"), orgao=CASA, tipo=TIPO_NOVO[item["tipo"]], numero=item.get("numero"),
                    objeto=item.get("objeto"), fornecedor=item.get("fornecedor"), documento=item.get("cnpj"), valor=item.get("valor"), inicio=item.get("inicio"),
                    fim=item.get("fim"), ano=ano, detalhes=detalhes)


def item_contrato(r: dict) -> tuple[str, dict]:
    """`Contrato` gravado (dict do armazém) como (id `ctr_`, item) do `orgao_<ano>.json`."""
    d = r.get("detalhes") or {}
    tipo, nome = d["tipo"], r.get("fornecedor")
    item = {"tipo": tipo, "idFonte": r["id_fonte"], "numero": r.get("numero"), "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome),
            "cnpj": r.get("documento"), "objeto": r.get("objeto"), "inicio": r.get("inicio"), "fim": r.get("fim"), "valor": r.get("valor"), "arquivos": [],
            "fonte": r.get("url"), "especie": d.get("especie"), "aditivos": d.get("aditivos")}
    return ids.gerar_id("ctr", f"{FONTE_ID}_{tipo}", r["id_fonte"]), item


def orgao(c, ano: int) -> None:
    if encerrado(c, "orgao", ano):
        return
    itens = itens_do_orgao(contratos_do_ano(c, ano))
    if not itens and next(iter(c.armazem.ler(CHAVE, "contrato", ano)), None):
        c.avisar(f"CE: contratos {ano}: API devolveu lista vazia; mantém o arquivo anterior")
        return
    c.substituir("contrato", ano, [contrato(item, ano) for item in itens.values()])
    c.gravar([coleta_arquivo("orgao", ano, c.hoje)])
    print(f"CE: {ano} contratos e atas do órgão {len(itens)}")


# ---------------------------------------------------------------- regras da verba

def regras_da_vdp(html: str) -> dict | None:
    """Normativos da VDP listados na página ("<a href=PDF>Título</a> (vigente)"); url e ano = o vigente mais novo."""
    docs = []
    for url, titulo, estado in re.findall(r'<li>\s*<a[^>]*href="([^"]+)"[^>]*>([^<]*)</a>(?:\s|&nbsp;)*\(([^)]+)\)', html, re.S):
        nome = comum.limpar(titulo)
        anos = re.findall(r"(?:19|20)\d\d", nome)
        docs.append({"titulo": nome, "url": url, "ano": int(anos[-1]) if anos else None, "vigente": "vigente" in estado.lower()})
    vigentes = [d for d in docs if d["vigente"] and d["ano"]]
    if not vigentes:
        return None
    atual = max(vigentes, key=lambda d: d["ano"])
    return {"url": atual["url"], "ano": atual["ano"], "titulo": atual["titulo"], "fonte": VDP_PAGINA, "documentos": docs}


def regra(r: dict) -> RegraRessarcimento:
    return RegraRessarcimento(fonte_id=F_TRANSP, id_fonte="regras_ressarcimento", url=r["url"], ano_documento=r.get("ano"),
                              detalhes={"titulo": r.get("titulo"), "fonte": r.get("fonte"), "documentos": r.get("documentos") or []})


def item_regra(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"url": r.get("url"), "ano": r.get("ano_documento"), "titulo": d.get("titulo"), "fonte": d.get("fonte"), "documentos": d.get("documentos") or []}


def regras(c) -> None:
    achada = regras_da_vdp(comum.decodificar(c.baixar(VDP_PAGINA, timeout=TIMEOUT), "utf-8"))
    if not achada:
        raise RuntimeError("nenhum normativo vigente na página da VDP; mantém o arquivo anterior")
    c.substituir("regra_ressarcimento", None, [regra(achada)])


# ---------------------------------------------------------------- gabinete

def registros_pessoal(html: str) -> list[list[str]]:
    """Campos do modal de cada linha (base64 em latin-1, separados por "_"): matrícula, nome, lotação, situação, cargo, nível, ..., ano, mês, ...
    O documento do servidor, que também vem ali, não é guardado."""
    saida = []
    for b in re.findall(r'data-bs-remuneracao="([^"]+)"', html):
        try:
            saida.append(base64.b64decode(b).decode("latin-1").split("_"))
        except ValueError:
            continue
    return [r for r in saida if len(r) >= 10]


def servidores_do_gabinete(c, registros: list[list[str]], deputados: list[dict]) -> list[dict]:
    """Servidores lotados em "GABINETE DEPUTADO(A) <nome>"; só com lotação ligada a um único deputado. Sem valores."""
    lotacoes = {r[2]: m.group(1).strip() for r in registros if (m := GABINETE_LOTACAO.match(r[2] or ""))}
    ligados = c.ligar(sorted(set(lotacoes.values())), deputados, uf=comum.UF)
    itens = {}
    for r in registros:
        id_dep = ligados.get(lotacoes.get(r[2]))
        if id_dep and r[0] and r[1]:
            itens[r[0]] = {"idDeputado": id_dep, "matricula": r[0], "nome": " ".join(r[1].split()),
                           "simbolo": comum.compactar(r[5].strip("- ")) or comum.compactar(r[4]), "cargo": comum.compactar(r[4])}
    return sorted(itens.values(), key=lambda i: (i["idDeputado"], i["simbolo"] or "", i["nome"], i["matricula"]))


def ultima_pagina_pessoal(html: str) -> int:
    return max([int(n) for n in re.findall(r"[?&;]page=(\d+)", html)] or [1])


def fonte_do_gabinete(ano: int, mes: int) -> str:
    return f"{PESSOAL_PAGINA}?mes={mes:02d}&ano={ano}"


def servidores(itens: list[dict], ano: int, mes: int) -> list[Servidor]:
    """Itens do `gabinete.json` antigo, na ordem do arquivo, como `Servidor`."""
    return [Servidor(fonte_id=F_TRANSP, id_fonte=str(i["matricula"]), url=fonte_do_gabinete(ano, mes), orgao=CASA, matricula=str(i["matricula"]), nome=i["nome"],
                     cargo=i.get("cargo"), gabinete_de=i["idDeputado"], ano=ano, mes=mes, detalhes={"ordem": ordem, "simbolo": i.get("simbolo")})
            for ordem, i in enumerate(itens)]


def item_servidor(r: dict) -> dict:
    return {"idDeputado": r["gabinete_de"], "matricula": r.get("matricula"), "nome": r["nome"], "simbolo": (r.get("detalhes") or {}).get("simbolo"),
            "cargo": r.get("cargo")}


def gabinete(c) -> None:
    deputados = deputados_gravados(c)
    anterior = marca_de(c.armazem, "gabinete", None)
    primeira = comum.decodificar(c.baixar(PESSOAL_PAGINA, timeout=TIMEOUT), "utf-8")
    regs = registros_pessoal(primeira)
    if not regs:
        raise RuntimeError("página de pessoal sem registros; mantém o arquivo anterior")
    ano, mes = int(regs[0][8]), int(regs[0][9])
    if anterior and (anterior.get("detalhes") or {}).get("ano") == ano and (anterior.get("detalhes") or {}).get("mes") == mes and \
            (c.hoje - date.fromisoformat(anterior["coletado_em"])).days < GABINETE_DIAS:
        return

    def pagina(n):
        return comum.decodificar(c.baixar(PESSOAL_PAGINA, params={"mes": f"{mes:02d}", "ano": ano, "page": n}, timeout=TIMEOUT), "utf-8")

    primeira = pagina(1)   # a página sem filtro não traz os links de paginação
    regs = registros_pessoal(primeira)
    with ThreadPoolExecutor(EM_PARALELO) as ex:
        for h in ex.map(pagina, range(2, ultima_pagina_pessoal(primeira) + 1)):
            regs += registros_pessoal(h)
    itens = servidores_do_gabinete(c, regs, deputados)
    if not itens:
        raise RuntimeError("nenhum servidor ligado a gabinete de deputado; mantém o arquivo anterior")
    c.substituir("servidor", None, servidores(itens, ano, mes))
    c.gravar([coleta_arquivo("gabinete", None, c.hoje, {"ano": ano, "mes": mes})])
    print(f"CE: gabinetes {len(itens)} servidores de {len({i['idDeputado'] for i in itens})} deputados ({mes:02d}/{ano})")


# ---------------------------------------------------------------- etapas

def etapas(c) -> list:
    """[(rótulo, função sem argumentos)]; leem os deputados gravados pela etapa `deputados` (da parte legislativa, que roda antes)."""
    return [
        ("verba", lambda: verba(c)),
        ("remuneração", lambda: remuneracao(c)),
        ("diárias", lambda: diarias_etapa(c)),
        ("contratos e atas", lambda: por_ano(c, "contratos e atas", range(ANO_ORGAO, c.hoje.year + 1), lambda ano: orgao(c, ano))),
        ("regras da VDP", lambda: regras(c)),
        ("gabinete", lambda: gabinete(c)),
    ]


# ---------------------------------------------------------------- contratos de API (amostras reais em tests/fixtures/contratos)

def conferir_vdp(registro):
    linhas = linhas_csv(registro["csv"], "DEPUTADO")
    if not linhas:
        return ["CSV da VDP sem cabeçalho DEPUTADO ou sem linhas"], []
    falhas = [f"CSV da VDP sem a coluna {x}" for x in ("PERIODO", "EMPENHO", "DESCRICAO", "CNPJ", "CREDOR", "VALOR") if x not in linhas[0]]
    if normalizar.valor_br(linhas[0].get("VALOR")) is None:
        falhas.append("VALOR da VDP ilegível")
    return falhas, []


def conferir_pessoal(registro):
    linhas = linhas_csv(registro["csv"], "NOME")
    if not linhas:
        return ["CSV de pessoal sem cabeçalho NOME ou sem linhas de deputados"], []
    falhas = [f"CSV de pessoal sem a coluna {x}" for x in ("CATEGORIA", "REMUNERACAO BRUTA", "REMUNERACAO LIQUIDA") if x not in linhas[0]]
    itens, _ = itens_remuneracao(linhas, {linha["NOME"]: "x" for linha in linhas}, 2026, 9)
    if not itens or itens[0]["bruto"] is None:
        falhas.append("remuneração bruta de deputado ilegível")
    return falhas, []


def conferir_diarias(registro):
    linhas = linhas_csv(registro["csv"], "BENEFICIARIO")
    if not linhas:
        return ["CSV de diárias sem cabeçalho BENEFICIÁRIO ou sem linhas"], []
    falhas = [f"CSV de diárias sem a coluna {x}" for x in ("DESCRICAO", "DATA PAGAMENTO", "VALOR") if x not in linhas[0]]
    itens, _ = itens_diarias(linhas, {linha["BENEFICIARIO"]: "x" for linha in linhas}, 2026)
    if not itens or itens[0]["data"] is None or itens[0]["valor"] is None:
        falhas.append("data ou valor de diária ilegível")
    return falhas, []


CONTRATOS_GASTOS = [
    {"nome": "estadual_ce_vdp", "fonte": VDP_PAGINA, "buscar": None, "usados": [], "html": conferir_vdp},
    {"nome": "estadual_ce_pessoal", "fonte": PESSOAL_PAGINA, "buscar": None, "usados": [], "html": conferir_pessoal},
    {"nome": "estadual_ce_diarias", "fonte": DIARIAS_PAGINA, "buscar": None, "usados": [], "html": conferir_diarias},
]
