"""Gastos da Câmara Legislativa do DF (CLDF): verbas indenizatórias, gabinete, contratos e atas do órgão e licitações.

Porte de `scripts/coletar_estadual_df.py`. Fonte: CKAN `https://dados.cl.df.gov.br`; a URL de cada recurso sai sempre da lista do `package_show`, nunca fixa.
O CPF do deputado e o do contratado pessoa física nunca são gravados.

Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma). Verbas e gabinete leem os deputados gravados pela etapa `deputados`:

- `verbas` (`verbas-indenizatorias`): um recurso por ano (2023 em diante), CSV `;` ou XLSX, que mudam de colunas e de formato de data entre os anos (o tipo vem do
  conteúdo e as colunas do cabeçalho). Ano encerrado já lido não é relido; o recurso só é baixado de novo quando o `last_modified` dele muda (ou na leitura completa).
  As verbas de uma planilha valem pelo ano da data do comprovante (o recurso de um ano traz lançamentos de dezembro do anterior). Troca o ano inteiro.
- `gabinete` (`relacao-nominal-de-deputados-e-servidores`): CSV mensal da Câmara, o mais novo; entram os servidores lotados em "GABINETE DO DEPUTADO <nome>" que não foram
  desligados (a folha não traz remuneração). Troca a lista toda; recurso que não mudou não é baixado.
- `contratos do órgão` (`contratos-atas-de-registro-de-preco-acordos-e-convenios`): planilha XLSX única, aba CKAN, com o link do PDF; um arquivo por ano da contratação.
- `licitações` (`licitacoes`): CSV cp1252 único; um arquivo por ano.
"""

import csv
import io
import re
from datetime import date, timedelta

from coleta.base import PrazoEsgotado
from coleta.estaduais.df import comum
from coleta.estaduais.df.comum import (
    CKAN_CONTRATOS, CKAN_LICITACOES, CKAN_SERVIDORES, CKAN_VERBAS, FONTE_ID, PAGINA_CONTRATOS, PAGINA_LICITACOES, PAGINA_SERVIDORES, PAGINA_VERBAS, PRIMEIRO_ANO,
    UF, compactar, decodificar, sem_acento)
from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.esquemas import Contrato

_GABINETE = re.compile(r"^GABINETE D[OA] DEPUTAD[OA]\s+(.+)$", re.I)


def pacote(c, url: str) -> list[dict]:
    """Recursos do `package_show` do CKAN."""
    return c.json(url, timeout=60)["result"]["resources"]


def recurso_baixado(c, recurso: dict) -> bytes:
    return c.baixar(recurso["url"], timeout=120)


def sem_mudanca(c, chave: str, versao) -> bool:
    """O recurso `chave` está na versão (`last_modified`) já lida e a leitura não é a completa: não precisa baixar de novo."""
    return bool(versao) and not c.completa and (c.estado.get("recursos") or {}).get(chave) == versao


def marcar_lido(c, chave: str, versao) -> None:
    c.estado.setdefault("recursos", {})[chave] = versao


def com_deputados(c, rotulo: str) -> list[dict] | None:
    deputados = comum.deputados(c)
    if not deputados:
        c.avisar(f"DF: {rotulo}: sem deputados gravados (etapa deputados)")
        return None
    return deputados


# ---------------------------------------------------------------- verbas

def serial_iso(valor) -> str | None:
    """Número de dias do Excel ("45301" ou "45301.0") -> "AAAA-MM-DD"; outro texto vira None."""
    try:
        dias = int(float(str(valor).strip()))
    except ValueError:
        return None
    return (date(1899, 12, 30) + timedelta(days=dias)).isoformat() if 20000 < dias < 80000 else None


def data_plausivel(iso: str | None) -> str | None:
    """Data ISO com ano absurdo (digitação na fonte, como 0202) vale como ausente: não se adivinha o ano certo."""
    return iso if iso and "1900" <= iso[:4] <= "2100" else None


def data_da_celula(texto, dia_primeiro: bool = False) -> str | None:
    """Data de uma célula de verba: serial do Excel, "AAAA-MM-DD hh:mm:ss", "dd/mm/aaaa" ou "m/d/aaaa". `dia_primeiro`: o CSV publica sempre dd/mm/aaaa.
    Nas planilhas, data com os dois números até 12 e diferentes não diz se o mês vem primeiro: fica None, não se adivinha."""
    t = str(texto or "").strip()
    if re.fullmatch(r"\d+(\.0+)?", t):
        return serial_iso(t)
    if (iso := normalizar.data_iso(t)):
        return data_plausivel(iso)
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
    if not m:
        return None
    a, b, ano = int(m[1]), int(m[2]), m[3]
    if dia_primeiro or a > 12 or a == b:
        return data_plausivel(normalizar.data_br_iso(f"{a:02d}/{b:02d}/{ano}"))
    if b > 12:
        return data_plausivel(normalizar.data_br_iso(f"{b:02d}/{a:02d}/{ano}"))
    return None


def valor_da_celula(texto) -> float | None:
    """"R$ 5.600,00" (valor BR) ou "219.95" / "500" (número puro das planilhas)."""
    t = str(texto if texto is not None else "").strip()
    if not t:
        return None
    if "R$" in t or "," in t:
        return normalizar.valor_br(t)
    try:
        return float(t)
    except ValueError:
        return normalizar.valor_br(t)


def campo_da_coluna(cabecalho: str) -> str | None:
    """Campo da verba que a coluna traz, pelo texto do cabeçalho; CPF e colunas desconhecidas vêm None (CPF nunca é lido)."""
    h = sem_acento(cabecalho)
    if "data" in h:
        return "data"
    if "cpf" in h:
        return None
    if "cnpj" in h:
        return "cnpj"
    if "nome" in h and ("parlamentar" in h or "deputad" in h):
        return "deputado"
    if "nome" in h:
        return "fornecedor"
    if "valor" in h:
        return "valor"
    if "classifica" in h:
        return "categoria"
    if "observa" in h:
        return "observacao"
    if "comprovante" in h or "recibo" in h or "nota" in h:
        return "documento"
    return None


def _alinhar_linha(lin: dict, letras: list[str], campos: dict) -> dict:
    """Linha de XLSX {letra: texto} com as células da coluna do CPF do prestador em diante uma coluna à esquerda do cabeçalho (a célula do CPF ficou de fora):
    se o valor não está na coluna dele, mas está na anterior, desloca esses campos uma coluna à direita."""
    valor, doc = (next((c for c in letras if campos.get(c) == campo), None) for campo in ("valor", "documento"))
    if not valor or not doc or valor_da_celula(lin.get(valor)) is not None or letras.index(doc) < 1:
        return lin
    corte = letras.index(doc) - 1
    deslocada = {(letras[letras.index(c) + 1] if letras.index(c) >= corte and letras.index(c) + 1 < len(letras) else c): v
                 for c, v in lin.items() if c in letras}
    return deslocada if valor_da_celula(deslocada.get(valor)) is not None else lin


def linhas_verbas(conteudo: bytes) -> list[dict]:
    """Linhas de uma planilha de verbas (XLSX se o conteúdo começa com `PK`, senão CSV) como {campo: texto}, sem o CPF e com a `data` já em ISO (ou None)."""
    xlsx = conteudo[:2] == b"PK"
    if xlsx:
        linhas = comum.xlsx_linhas(conteudo)
        if not linhas:
            return []
        letras = sorted(linhas[0], key=lambda c: (len(c), c))
        campos = {letra: campo_da_coluna(texto) for letra, texto in linhas[0].items()}
        brutas = [{campos[c]: v for c, v in _alinhar_linha(lin, letras, campos).items() if campos.get(c)} for lin in linhas[1:]]
    else:
        texto = decodificar(conteudo)
        primeira = texto.splitlines()[0] if texto else ""
        delimitador = ";" if primeira.count(";") >= primeira.count(",") else ","
        leitor = csv.reader(io.StringIO(texto), delimiter=delimitador)
        cabecalho = [campo_da_coluna(c) for c in next(leitor, [])]
        brutas = [{c: v.strip() for c, v in zip(cabecalho, lin, strict=False) if c} for lin in leitor]
    saida = []
    for lin in brutas:
        if lin.get("deputado") and valor_da_celula(lin.get("valor")) is not None:
            saida.append({**lin, "data": data_da_celula(lin.get("data"), dia_primeiro=not xlsx)})
    return saida


def itens_verba(c, linhas: list[dict], ano_recurso: int, deputados: list[dict]) -> tuple[list[dict], int]:
    """(itens, quantos ficaram fora) das linhas do recurso de um ano. A planilha de um ano repete lançamentos do vizinho (a de 2023 traz janeiro de 2024, que a de
    2024 também traz): só vale a data do próprio ano, e sem data legível a linha fica sem mês."""
    ligados = c.ligar(sorted({lin["deputado"] for lin in linhas}), deputados, uf=UF)
    itens, fora = [], 0
    for lin in linhas:
        pid, data = ligados.get(lin["deputado"]), lin.get("data")
        if not pid:
            continue
        if data and int(data[:4]) != ano_recurso:
            fora += 1
            continue
        doc = (lin.get("cnpj") or "").strip()
        doc = doc[:-2] if re.fullmatch(r"\d+\.0", doc) else doc
        itens.append({"idDeputado": pid, "mes": int(data[5:7]) if data else None, "data": data, "categoria": compactar(lin.get("categoria")),
                      **comum.fornecedor(lin.get("fornecedor"), doc), "documento": compactar(lin.get("documento")),
                      "observacao": compactar(lin.get("observacao")), "valor": valor_da_celula(lin.get("valor")), "fonte": PAGINA_VERBAS})
    itens.sort(key=lambda i: (i["data"] or "", i["idDeputado"], i["documento"] or "", i["valor"]))
    return itens, fora


def recursos_por_ano(recursos: list[dict]) -> dict[int, dict]:
    """{ano: recurso mais recentemente modificado} dos recursos de verbas com o ano no nome (o mesmo ano pode ter CSV e XLSX)."""
    achados: dict[int, dict] = {}
    for r in recursos:
        m = re.search(r"\b(20\d\d)\b", r.get("name") or "")
        if m and r.get("url") and (int(m[1]) not in achados or (r.get("last_modified") or "") > (achados[int(m[1])].get("last_modified") or "")):
            achados[int(m[1])] = r
    return achados


def verbas_do_ano(c, recurso: dict, ano: int, deputados: list[dict]) -> None:
    itens, fora = itens_verba(c, linhas_verbas(recurso_baixado(c, recurso)), ano, deputados)
    if not itens:
        raise RuntimeError(f"{ano} sem lançamento ligado a deputado; mantém o arquivo anterior")
    c.substituir("despesa", ano, comum.despesas_verba(itens, ano))
    c.gravar([comum.coleta_arquivo("verbas", ano, c.hoje, recurso.get("last_modified"))])
    print(f"DF: verbas {ano} {len(itens)} lançamentos ({fora} com data de outro ano ficam de fora)")


def verbas(c) -> None:
    deputados = com_deputados(c, "verbas")
    if deputados is None:
        return
    for ano, recurso in sorted(recursos_por_ano(pacote(c, CKAN_VERBAS)).items(), reverse=True):
        if ano < PRIMEIRO_ANO or comum.encerrado(c, "verbas", ano):
            continue
        modificado = recurso.get("last_modified")
        lida = comum.coleta_lida(c, "verbas", ano)
        if not c.completa and modificado and lida and lida.get("recurso_modificado_em") == modificado:
            print(f"DF: verbas {ano} sem mudança na fonte desde {modificado}")
            continue
        try:
            verbas_do_ano(c, recurso, ano, deputados)
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001 - um ano que falha não derruba os outros
            c.avisar(f"DF: verbas {ano}: {e}")


# ---------------------------------------------------------------- gabinete

def servidores_do_gabinete(c, linhas: list[dict], deputados: list[dict]) -> list[dict]:
    """Servidores sem desligamento lotados em "GABINETE DO(A) DEPUTADO(A) <nome>"; o gabinete só vale se o nome liga a um único deputado. O deputado (cargo
    DEPUTADO DISTRITAL), a Mesa e as lideranças ficam de fora. O cargo vai também em `simbolo`: o DF não tem símbolo."""
    registros = []
    for lin in linhas:
        cargo = sem_acento(lin.get("CargoFuncao"))
        if _GABINETE.match(lin.get("Lotacao", "").strip()) and not lin.get("Desligamento", "").strip() and cargo != "deputado distrital":
            registros.append(lin)
    nomes = {lin["Lotacao"]: _GABINETE.match(lin["Lotacao"].strip())[1].strip() for lin in registros}
    ligados = c.ligar(sorted(set(nomes.values())), deputados, uf=UF)
    itens = {}
    for lin in registros:
        id_dep, matricula, nome = ligados.get(nomes[lin["Lotacao"]]), lin.get("Matricula", "").strip(), lin.get("Nome", "").strip()
        if not id_dep or not matricula or not nome:
            continue
        cargo = comum.titulo(lin.get("CargoFuncao") or lin.get("CargoEfetivo") or "") or None
        iid = ids_.gerar_id("srv", FONTE_ID, matricula)
        itens[iid] = {"id": iid, "idDeputado": id_dep, "matricula": matricula, "nome": comum.titulo(nome), "cargo": cargo, "simbolo": cargo,
                      "vinculo": comum.titulo(lin.get("CategoriaEfetivo") or "") or None, "admissao": normalizar.data_iso(lin.get("Admissao"))}
    return sorted(itens.values(), key=lambda i: (i["idDeputado"], i["cargo"] or "", i["nome"], i["matricula"]))


def recurso_mais_novo(recursos: list[dict]) -> tuple[str, dict]:
    """(AAAA-MM, recurso) do CSV mensal mais novo, pelo nome "2026-10"."""
    meses = [(m[0], r) for r in recursos if r.get("url") and (m := re.fullmatch(r"\s*(\d{4}-\d{2})\s*", r.get("name") or ""))]
    if not meses:
        raise RuntimeError("relação nominal sem recurso mensal")
    return max(meses, key=lambda x: x[0])


def gabinete(c) -> None:
    deputados = com_deputados(c, "gabinete")
    if deputados is None:
        return
    mes, recurso = recurso_mais_novo(pacote(c, CKAN_SERVIDORES))
    versao = f"{mes}|{recurso.get('last_modified')}"
    if recurso.get("last_modified") and sem_mudanca(c, "gabinete", versao):
        print(f"DF: gabinete {mes} sem mudança na fonte")
        return
    linhas = list(csv.DictReader(io.StringIO(decodificar(recurso_baixado(c, recurso)))))
    itens = servidores_do_gabinete(c, linhas, deputados)
    if not itens:
        raise RuntimeError("nenhum servidor ligado a gabinete de deputado; mantém o arquivo anterior")
    c.substituir("servidor", None, [comum.servidor(i) for i in itens])
    c.gravar([comum.coleta_arquivo("gabinete", None, c.hoje, referencia=mes)])
    marcar_lido(c, "gabinete", versao)
    print(f"DF: gabinetes {len(itens)} servidores de {len({i['idDeputado'] for i in itens})} deputados ({mes})")


# ---------------------------------------------------------------- contratos do órgão

def linhas_contratos(conteudo: bytes) -> list[dict]:
    """Linhas da aba CKAN como {coluna sem acento: texto}, pelo cabeçalho."""
    linhas = comum.xlsx_abas(conteudo).get("CKAN") or []
    if not linhas:
        return []
    colunas = {letra: sem_acento(texto) for letra, texto in linhas[0].items()}
    return [{colunas[c]: v.strip() for c, v in lin.items() if c in colunas} for lin in linhas[1:]]


def _coluna(lin: dict, prefixo: str) -> str:
    return next((v for c, v in lin.items() if c.startswith(prefixo)), "")


def _numero(lin: dict) -> str:
    """Coluna do número ("N°Contrato", "Nº  da licitacao"): a que começa com "n" e não é a do nome."""
    return next((v for c, v in lin.items() if c.startswith("n") and not c.startswith("nome")), "")


def itens_contratos(linhas: list[dict]) -> dict[int, dict]:
    """{ano: {id `ctr_`: item}} dos contratos, atas de registro de preço, acordos e convênios da planilha. O ano é o da contratação."""
    por_ano: dict[int, dict] = {}
    vistos: set = set()
    for lin in linhas:
        numero, processo, empresa = _numero(lin), lin.get("processosei", ""), _coluna(lin, "nomedaempresa")
        if not (numero or processo) or not empresa:
            continue
        inicio = serial_iso(_coluna(lin, "data inicio"))
        ano = int((serial_iso(_coluna(lin, "ano da contrata")) or inicio or "0000")[:4])
        if ano < 1990:
            continue
        base = f"{numero}|{processo}"
        id_fonte = base if base not in vistos else f"{base}|{sem_acento(empresa)}"
        vistos.add(base)
        modalidade = compactar(_coluna(lin, "modalidade"))
        tipo = "ata_registro" if "ata" in sem_acento(modalidade).split() else "contrato"
        pdf = lin.get("arquivo (contrato e aditivos)", "")
        valor = normalizar.valor_br(_coluna(lin, "valordocontrato"))
        nome = compactar(empresa)
        achado = normalizar.documento(_coluna(lin, "cnpj") or None)
        item = {"tipo": tipo, "idFonte": id_fonte, "numero": numero or None, "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome),
                "cnpj": achado[1] if achado and achado[0] == "cnpj" else None, "objeto": compactar(_coluna(lin, "objetodocontrato")), "inicio": inicio,
                "fim": serial_iso(_coluna(lin, "data termino")), "valor": valor or None,
                "arquivos": [{"url": pdf, "nome": "Contrato e aditivos", "data": None}] if pdf.startswith("http") else [],
                "fonte": pdf if pdf.startswith("http") else PAGINA_CONTRATOS, "modalidade": modalidade, "processo": processo or None}
        por_ano.setdefault(ano, {})[ids_.gerar_id("ctr", f"{FONTE_ID}_{tipo}", id_fonte)] = item
    return por_ano


def trocar_contratos(c, ano: int, licitacoes: bool, novos: list[Contrato]) -> None:
    """Troca os contratos do ano (as licitações, se `licitacoes`) e mantém os do outro grupo, que dividem o arquivo."""
    mantidos = [Contrato.model_validate(d) for d in c.armazem.ler(c.CHAVE, "contrato", ano) if (d["tipo"] == "licitacao") != licitacoes]
    c.substituir("contrato", ano, mantidos + novos)
    c.contagem["contrato"] -= len(mantidos)


def contratos(c) -> None:
    recursos = [r for r in pacote(c, CKAN_CONTRATOS) if (r.get("url") or "").lower().endswith(".xlsx")]
    if not recursos:
        raise RuntimeError("contratos sem planilha XLSX no CKAN")
    recurso = max(recursos, key=lambda r: r.get("last_modified") or "")
    modificado = recurso.get("last_modified")
    if sem_mudanca(c, "contratos", modificado):
        print(f"DF: contratos sem mudança na fonte desde {modificado}")
        return
    por_ano = itens_contratos(linhas_contratos(recurso_baixado(c, recurso)))
    if not por_ano:
        raise RuntimeError("planilha de contratos sem item; mantém os arquivos anteriores")
    for ano, itens in sorted(por_ano.items()):
        if comum.encerrado(c, "orgao", ano):
            continue
        trocar_contratos(c, ano, False, [comum.contrato(i, ano) for i in itens.values()])
        c.gravar([comum.coleta_arquivo("orgao", ano, c.hoje, modificado)])
        print(f"DF: {ano} contratos e atas do órgão {len(itens)}")
    marcar_lido(c, "contratos", modificado)


# ---------------------------------------------------------------- licitações

def itens_licitacoes(texto: str) -> dict[int, dict]:
    """{ano: {id `lic_`: item}} das licitações do CSV `;` (id do processo)."""
    por_ano: dict[int, dict] = {}
    for lin in csv.DictReader(io.StringIO(texto), delimiter=";"):
        lin = {sem_acento(c): (v or "").strip() for c, v in lin.items() if c}
        processo = lin.get("processo", "")
        ano = lin.get("ano", "")
        if not processo or not ano.isdigit():
            continue
        data = normalizar.data_br_iso(lin.get("data da sessao publica"))
        numero = _numero(lin)
        iid = ids_.gerar_id("lic", f"{FONTE_ID}_licitacao", processo)
        por_ano.setdefault(int(ano), {})[iid] = {
            "tipo": "licitacao", "idFonte": processo, "processo": processo, "procedimento": None,
            "edital": f"{numero}/{ano}" if numero else None, "modalidade": compactar(lin.get("modalidade")),
            "objeto": compactar(lin.get("objeto")), "demandante": compactar(lin.get("demandante")),
            "valorEstimado": normalizar.valor_br(lin.get("estimado r$")), "vencedor": None, "cnpj": None, "referenciaDiario": None, "data": data,
            "valorHomologado": normalizar.valor_br(lin.get("licitado r$")), "situacao": compactar(lin.get("situacao")),
            "mes": int(data[5:7]) if data else None, "fonte": PAGINA_LICITACOES, "arquivo": None}
    return por_ano


def licitacoes(c) -> None:
    recursos = [r for r in pacote(c, CKAN_LICITACOES) if (r.get("url") or "").lower().endswith(".csv")]
    if not recursos:
        raise RuntimeError("licitações sem CSV no CKAN")
    recurso = max(recursos, key=lambda r: r.get("last_modified") or "")
    modificado = recurso.get("last_modified")
    if sem_mudanca(c, "licitacoes", modificado):
        print(f"DF: licitações sem mudança na fonte desde {modificado}")
        return
    por_ano = itens_licitacoes(decodificar(recurso_baixado(c, recurso)))
    if not por_ano:
        raise RuntimeError("CSV de licitações sem item; mantém os arquivos anteriores")
    for ano, itens in sorted(por_ano.items()):
        if comum.encerrado(c, "licitacoes", ano):
            continue
        trocar_contratos(c, ano, True, [comum.licitacao(i, ano) for i in itens.values()])
        c.gravar([comum.coleta_arquivo("licitacoes", ano, c.hoje, modificado)])
        print(f"DF: {ano} licitações {len(itens)}")
    marcar_lido(c, "licitacoes", modificado)


def etapas(c) -> list:
    return [("verbas", lambda: verbas(c)), ("gabinete", lambda: gabinete(c)), ("contratos do órgão", lambda: contratos(c)), ("licitações", lambda: licitacoes(c))]


# ---------------------------------------------------------------- contratos de API (tests/fixtures/contratos)

_CKAN_USADOS = ["result.resources[].name", "result.resources[].url", "result.resources[].last_modified"]


def _coletor():
    from coleta.estaduais.df import Coletor

    return Coletor()


def _mais_novo(c, url: str, aceita) -> dict:
    return max((r for r in pacote(c, url) if aceita(r)), key=lambda r: r.get("last_modified") or "")


def _buscar_verbas(ctx):
    c = _coletor()
    recurso = recursos_por_ano(pacote(c, CKAN_VERBAS))[date.today().year]
    leitor = list(csv.reader(io.StringIO(decodificar(recurso_baixado(c, recurso))), delimiter=";"))[:6]
    manter = [i for i, col in enumerate(leitor[0]) if "cpf" not in col.lower()]
    return {"linhas": [";".join(lin[i] for i in manter if i < len(lin)) for lin in leitor]}


def conferir_verbas(registro):
    linhas = linhas_verbas("\n".join(registro["linhas"]).encode("utf-8"))
    falhas = [] if linhas else ["nenhuma linha de verba legível"]
    for lin in linhas:
        if not data_da_celula(lin.get("data")) or valor_da_celula(lin.get("valor")) is None or not lin.get("categoria"):
            falhas.append("linha de verba sem data, valor ou classificação")
    return falhas, []


def _buscar_servidores(ctx):
    c = _coletor()
    _, recurso = recurso_mais_novo(pacote(c, CKAN_SERVIDORES))
    linhas = decodificar(recurso_baixado(c, recurso)).split("\n")
    gab = [lin for lin in linhas[1:] if "GABINETE DO DEPUTADO" in lin.upper()]
    return {"linhas": [linhas[0], *gab[:3], *[lin for lin in gab if "DEPUTADO DISTRITAL" not in lin][:3]]}


def conferir_servidores(registro):
    colunas = next(csv.reader([registro["linhas"][0]]))
    falhas = comum.faltando(colunas, ("Matricula", "Nome", "CargoFuncao", "Lotacao", "Admissao", "Desligamento"), "relação nominal")
    leitor = list(csv.DictReader(io.StringIO("\n".join(registro["linhas"]))))
    if not any(_GABINETE.match(lin["Lotacao"]) for lin in leitor):
        falhas.append("nenhuma lotação 'GABINETE DO DEPUTADO ...'")
    return falhas, []


def _buscar_contratos(ctx):
    c = _coletor()
    recurso = _mais_novo(c, CKAN_CONTRATOS, lambda r: (r.get("url") or "").lower().endswith(".xlsx"))
    return {"linhas": (comum.xlsx_abas(recurso_baixado(c, recurso)).get("CKAN") or [])[:6]}


def conferir_contratos(registro):
    colunas = list(registro["linhas"][0].values())
    esperadas = ("ProcessoSEI", "Arquivo (Contrato e aditivos)", "NomeDaEmpresa", "ObjetoDoContrato", "CNPJ", "ValorDoContrato")
    return comum.faltando([sem_acento(col) for col in colunas], [sem_acento(e) for e in esperadas], "planilha de contratos"), []


def _buscar_licitacoes(ctx):
    c = _coletor()
    recurso = _mais_novo(c, CKAN_LICITACOES, lambda r: (r.get("url") or "").lower().endswith(".csv"))
    return {"linhas": decodificar(recurso_baixado(c, recurso)).split("\n")[:6]}


def conferir_licitacoes(registro):
    cabecalho = next(csv.reader([registro["linhas"][0]], delimiter=";"))
    falhas = comum.faltando([sem_acento(col) for col in cabecalho], ("processo", "objeto", "modalidade", "ano", "data da sessao publica", "estimado r$",
                                                                      "licitado r$", "situacao"), "CSV de licitações")
    if not itens_licitacoes("\n".join(registro["linhas"])):
        falhas.append("nenhuma licitação legível")
    return falhas, []


def _ckan(url: str):
    return lambda ctx: _coletor().json(url, timeout=30)


CONTRATOS_GASTOS = [
    {"nome": "estadual_df_ckan_verbas", "fonte": CKAN_VERBAS, "buscar": _ckan(CKAN_VERBAS), "usados": _CKAN_USADOS},
    {"nome": "estadual_df_ckan_servidores", "fonte": CKAN_SERVIDORES, "buscar": _ckan(CKAN_SERVIDORES), "usados": _CKAN_USADOS},
    {"nome": "estadual_df_ckan_contratos", "fonte": CKAN_CONTRATOS, "buscar": _ckan(CKAN_CONTRATOS), "usados": _CKAN_USADOS},
    {"nome": "estadual_df_ckan_licitacoes", "fonte": CKAN_LICITACOES, "buscar": _ckan(CKAN_LICITACOES), "usados": _CKAN_USADOS},
    {"nome": "estadual_df_verbas", "fonte": PAGINA_VERBAS, "buscar": _buscar_verbas, "html": conferir_verbas},
    {"nome": "estadual_df_servidores", "fonte": PAGINA_SERVIDORES, "buscar": _buscar_servidores, "html": conferir_servidores},
    {"nome": "estadual_df_contratos", "fonte": PAGINA_CONTRATOS, "buscar": _buscar_contratos, "html": conferir_contratos},
    {"nome": "estadual_df_licitacoes", "fonte": PAGINA_LICITACOES, "buscar": _buscar_licitacoes, "html": conferir_licitacoes},
]
