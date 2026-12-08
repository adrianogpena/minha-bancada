"""Cota parlamentar e diárias da Assembleia do Espírito Santo, do CSV anual "Despesas-<ano>.csv" do Portal da Transparência do Estado (CKAN).

Cada linha do CSV é um documento (empenho NE, liquidação NL, pagamento OB): só o valor pago (`ValorPago`, das OB) entra, para não somar o mesmo
gasto três vezes. Estornos vêm como linha negativa e entram no total. Cota: `SubelementoDespesa` "Reembolso de Despesas - Cotas Parlamentares..."
(ATO 3879/2024); `mes` é o do pagamento e `referencia` o mês citado no histórico. Diárias: `ElementoDespesa` "DIÁRIAS - CIVIL"; destino e motivo só
no texto do histórico (guardado em `motivo`).

Os arquivos têm 1,2 a 1,5 GB e saem da fonte a ~0,65 MB/s por conexão: são lidos em streaming, sem guardar o CSV, do ano mais novo para o mais velho, em
CONEXOES fatias paralelas com `Range` (cada fatia lê as linhas que começam nela). Um ano só é baixado de novo quando o `last_modified` do recurso no CKAN
muda (`recurso_modificado_em` do `ColetaArquivo`). Mudou: se o ano já foi lido por completo há menos de RENOVAR_COMPLETA_DIAS, lê só o trecho novo
depois do `tamanho` anterior e acrescenta aos itens guardados; senão (ou se o arquivo encolheu) lê tudo e troca o ano, pois estorno pode alterar linha
antiga. Se o prazo do job acabar no meio, o que já foi lido fica em `estado["parcial"][ano]` (uma posição e as linhas úteis por fatia) e a coleta
seguinte continua dali. Anos anteriores ao passado com arquivo não são baixados de novo; o ano passado é lido de novo até março (pagamentos atrasados).

Não coletado: folha, presença, proposições e votações (não estão no portal do Estado; `www.al.es.gov.br` não responde).
"""

import csv
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from coleta.adaptadores import ckan
from coleta.base import PrazoEsgotado
from coleta.estaduais.es import comum
from coleta.estaduais.es.comum import CHAVE, UF
from nucleo import normalizar

PRIMEIRO_ANO = 2026  # anos anteriores ficam de fora: cada CSV tem 1,2 a 1,5 GB e a carga deles levaria dias de job
MES_FECHA_ANO_ANTERIOR = 3  # a partir deste mês o arquivo do ano passado, se já lido no ano corrente, não é baixado de novo
BLOCO = 1 << 20
CONEXOES = 3  # leituras simultâneas do mesmo CSV (host S3: medido ~0,65 MB/s numa conexão e ~1,8 MB/s em três)
FATIA_MIN = 8 << 20  # trecho menor que isto não vale outra conexão
TAMANHO_CABECALHO = 1 << 16
RENOVAR_COMPLETA_DIAS = 14  # entre duas leituras completas, só o trecho novo do fim do CSV é lido
_MARCA = b"ASSEMBLEIA LEGISLATIVA"
CAMPOS = ("Data", "ValorPago", "Favorecido", "Documento", "HistoricoDocumento", "UnidadeGestora", "ElementoDespesa", "SubelementoDespesa")


def arquivos_por_ano(pacote: dict) -> dict:
    """{ano: {url, modificadoEm}} dos recursos "Despesas-<ano>.csv" do pacote (os semestrais e repetidos ficam de fora); aceita o `result` ou a resposta inteira."""
    achados = {}
    for r in pacote.get("result", pacote)["resources"]:
        m = re.fullmatch(r"despesas-(\d{4})\.csv", (r.get("name") or "").strip(), re.I)
        if m and r.get("url"):
            achados.setdefault(int(m.group(1)), {"url": r["url"], "modificadoEm": r.get("last_modified")})
    return achados


def cabecalho_csv(linha: bytes) -> list[str]:
    return next(csv.reader([linha.decode("utf-8-sig")], delimiter=";"))


def linha_da_assembleia(bruta: bytes, cabecalho: list[str]) -> dict | None:
    """A linha como dict se a unidade gestora é a Assembleia Legislativa; senão None."""
    if _MARCA not in bruta:
        return None
    campos = next(csv.reader([bruta.decode("utf-8", errors="replace")], delimiter=";"), [])
    if len(campos) != len(cabecalho):
        return None
    lin = dict(zip(cabecalho, campos, strict=False))
    return lin if (lin.get("UnidadeGestora") or "").strip().upper().startswith("ASSEMBLEIA LEGISLATIVA") else None


def linhas_da_assembleia(linhas) -> list[dict]:
    """Linhas (bytes ou str, a primeira é o cabeçalho) cuja unidade gestora é a Assembleia Legislativa."""
    cabecalho, achadas = None, []
    for linha in linhas:
        bruta = linha if isinstance(linha, bytes) else linha.encode("utf-8")
        if cabecalho is None:
            cabecalho = cabecalho_csv(bruta)
        elif (lin := linha_da_assembleia(bruta, cabecalho)) is not None:
            achadas.append(lin)
    return achadas


def e_cota(lin: dict) -> bool:
    return "cotas parlamentares" in normalizar.sem_acento(lin.get("SubelementoDespesa") or "")


def e_diaria(lin: dict) -> bool:
    return normalizar.sem_acento(lin.get("ElementoDespesa") or "").startswith("diaria")


def referencia(historico: str, pago_em: str | None) -> str | None:
    """"AAAA-MM" do mês citado no histórico; mês depois do pagamento é do ano anterior (cota de dezembro paga em janeiro)."""
    m = re.search(r"\bmes de ([a-z]+)", normalizar.sem_acento(historico or ""))
    mes = normalizar.mes_numero(m.group(1)) if m else None
    if not mes or not pago_em:
        return None
    ano = int(pago_em[:4]) - (1 if mes > int(pago_em[5:7]) else 0)
    return f"{ano}-{mes:02d}"


def periodo(historico: str) -> tuple:
    """(início, fim) em AAAA-MM-DD do trecho "PERÍODO DE 02/07/2026 a 03/07/2026" do histórico."""
    m = re.search(r"(\d\d/\d\d/\d{4})\s*(?:a|à|ate|até)\s*(\d\d/\d\d/\d{4})", historico or "", re.I)
    return (normalizar.data_br_iso(m.group(1)), normalizar.data_br_iso(m.group(2))) if m else (None, None)


def _pagas(coletor, linhas: list[dict], deputados: list[dict], filtro) -> list:
    escolhidas = [lin for lin in linhas if filtro(lin) and normalizar.valor_br(lin.get("ValorPago"))]

    def limpo(nome):  # a fonte traz "COUTINHO_SANTOS"
        return (nome or "").replace("_", " ")

    ligados = coletor.ligar(sorted({limpo(lin["Favorecido"]) for lin in escolhidas}), deputados, uf=UF)
    return [(ligados[limpo(lin["Favorecido"])], lin) for lin in escolhidas if limpo(lin["Favorecido"]) in ligados]


def itens_cota(coletor, linhas: list[dict], deputados: list[dict]) -> list[dict]:
    itens = []
    for pid, lin in _pagas(coletor, linhas, deputados, e_cota):
        pago_em = normalizar.data_br_iso(lin.get("Data"))
        itens.append({"idDeputado": pid, "mes": int(pago_em[5:7]) if pago_em else None, "data": pago_em,
                      "referencia": referencia(lin.get("HistoricoDocumento"), pago_em), "categoria": comum.CATEGORIA_COTA,
                      "fornecedor": None, "cnpj": None, "documento": (lin.get("Documento") or "").strip() or None,
                      "valor": normalizar.valor_br(lin.get("ValorPago")), "fonte": comum.PAGINA})
    itens.sort(key=lambda i: (i["data"] or "", i["idDeputado"], i["documento"] or ""))
    return itens


def itens_diarias(coletor, linhas: list[dict], deputados: list[dict]) -> list[dict]:
    itens = []
    for pid, lin in _pagas(coletor, linhas, deputados, e_diaria):
        pago_em = normalizar.data_br_iso(lin.get("Data"))
        inicio, fim = periodo(lin.get("HistoricoDocumento"))
        itens.append({"idDeputado": pid, "data": inicio or pago_em, "dataFim": fim, "pagoEm": pago_em,
                      "mes": int(pago_em[5:7]) if pago_em else None, "destino": None,
                      "motivo": " ".join((lin.get("HistoricoDocumento") or "").split()) or None,
                      "documento": (lin.get("Documento") or "").strip() or None, "valor": normalizar.valor_br(lin.get("ValorPago")), "fonte": comum.PAGINA})
    itens.sort(key=lambda i: (i["data"] or "", i["idDeputado"], i["documento"] or ""))
    return itens


def ano_fechado(coletor, ano: int) -> bool:
    """Não baixar de novo: ano encerrado com arquivo, ou o ano passado já lido a partir de março deste ano."""
    hoje = coletor.hoje
    if coletor.ano_encerrado("coleta_arquivo", ano):
        return True
    if ano == hoje.year - 1 and hoje.month >= MES_FECHA_ANO_ANTERIOR:
        lido = comum.metadados(coletor, ano).get("coletadoEm") or ""
        return lido >= f"{hoje.year}-{MES_FECHA_ANO_ANTERIOR:02d}-01"
    return False


def _guardar(linha: bytes, cabecalho: list[str], linhas: list) -> None:
    lin = linha_da_assembleia(linha, cabecalho)
    if lin is not None and (e_cota(lin) or e_diaria(lin)) and normalizar.valor_br(lin.get("ValorPago")):
        linhas.append({c: lin.get(c) for c in CAMPOS})


def cabecalho_e_tamanho(coletor, url: str) -> tuple:
    """(colunas, bytes do cabeçalho com a quebra de linha, tamanho total do arquivo) por uma leitura curta com Range."""
    with coletor.get(url, stream=True, timeout=60, headers={"Range": f"bytes=0-{TAMANHO_CABECALHO - 1}"}) as resp:
        if resp.status_code != 206:
            raise RuntimeError("a fonte não aceita Range")
        total = int(resp.headers["Content-Range"].rsplit("/", 1)[1])
        inicio = b""
        for bloco in resp.iter_content(BLOCO):
            inicio += bloco
            if b"\n" in inicio:
                break
    fim = inicio.index(b"\n") + 1
    return cabecalho_csv(inicio[:fim].rstrip(b"\r\n")), fim, total


def planejar_fatias(inicio: int, total: int, conexoes: int = CONEXOES) -> list[dict]:
    """Divide [inicio, total) em até `conexoes` fatias de pelo menos FATIA_MIN bytes. `offset` é onde a leitura continua; só a
    primeira fatia começa numa linha inteira (`alinhada`), as outras descartam o trecho até a primeira quebra de linha."""
    n = max(1, min(conexoes, (total - inicio) // FATIA_MIN))
    passo = -(-(total - inicio) // n)
    return [{"inicio": a, "fim": min(a + passo, total), "offset": a, "alinhada": i == 0, "linhas": []}
            for i, a in enumerate(range(inicio, total, passo))]


def ler_fatia(coletor, url: str, f: dict, cabecalho: list[str]) -> None:
    """Lê as linhas que COMEÇAM em [f.inicio, f.fim) (a que cruza o fim é desta fatia; a que cruza o início é da anterior) e as
    acrescenta a `f["linhas"]`. Em erro ou prazo esgotado, `f["offset"]` fica no começo da próxima linha a ler."""
    if f["alinhada"] and f["offset"] >= f["fim"]:
        return
    pos = f["offset"] if f["alinhada"] else f["offset"] - 1
    with coletor.get(url, stream=True, timeout=300, headers={"Range": f"bytes={pos}-"}) as resp:
        if resp.status_code != 206:
            raise RuntimeError("a fonte ignorou o Range")
        pular, resto = not f["alinhada"], b""
        for bloco in resp.iter_content(BLOCO):
            partes = (resto + bloco).split(b"\n")
            resto = partes.pop()
            for linha in partes:
                if pular:
                    pular, f["alinhada"] = False, True
                elif pos >= f["fim"]:
                    return
                else:
                    _guardar(linha.rstrip(b"\r"), cabecalho, f["linhas"])
                pos += len(linha) + 1
                f["offset"] = pos
            coletor.checar_prazo()
        if resto and not pular and pos < f["fim"]:
            _guardar(resto.rstrip(b"\r"), cabecalho, f["linhas"])
            f["offset"] = pos + len(resto)
    if f["offset"] < f["fim"]:
        raise RuntimeError(f"leitura incompleta da fatia {f['inicio']}-{f['fim']}")


def ler_fatias(coletor, url: str, parcial: dict) -> None:
    """Lê as fatias do `parcial` em paralelo. Todas terminam (ou param no prazo) antes do erro de alguma ser levantado, para o
    `parcial` guardar o avanço de cada uma; prazo esgotado tem prioridade sobre os outros erros."""
    pendentes = [f for f in parcial["fatias"] if not (f["alinhada"] and f["offset"] >= f["fim"])]
    if not pendentes:
        return
    erros = []
    with ThreadPoolExecutor(max_workers=len(pendentes)) as pool:
        futuros = [pool.submit(ler_fatia, coletor, url, f, parcial["cabecalho"]) for f in pendentes]
    for fut in futuros:
        if fut.exception() is not None:
            erros.append(fut.exception())
    if erros:
        raise next((e for e in erros if isinstance(e, PrazoEsgotado)), erros[0])


def parcial_novo(coletor, url: str, modificado_em, antigo: dict, hoje: date) -> dict:
    """Plano de leitura de um ano. `antigo` é o topo do `verbas_<ano>.json` anterior: se tem `tamanho` e foi lido por completo há menos
    de RENOVAR_COMPLETA_DIAS, só o trecho novo do fim do CSV é lido (`incremental`); estorno de linha antiga só entra na completa."""
    cabecalho, fim_cab, total = cabecalho_e_tamanho(coletor, url)
    completa_em = antigo.get("completaEm")
    incremental = bool(antigo.get("tamanho") and completa_em and antigo["tamanho"] <= total
                       and (hoje - date.fromisoformat(completa_em)).days < RENOVAR_COMPLETA_DIAS)
    inicio = antigo["tamanho"] if incremental else fim_cab
    return {"recursoModificadoEm": modificado_em, "tamanho": total, "cabecalho": cabecalho, "incremental": incremental,
            "completaEm": completa_em if incremental else hoje.isoformat(), "inicio": inicio, "fatias": planejar_fatias(inicio, total)}


def gravar_ano(coletor, ano: int, parcial: dict, deputados: list[dict]) -> tuple[int, int]:
    """Converte as linhas lidas e grava o ano: troca tudo na leitura completa, acrescenta na incremental. Devolve (cotas, diárias) gravadas."""
    linhas = [lin for f in parcial["fatias"] for lin in f["linhas"]]
    cota, diarias = itens_cota(coletor, linhas, deputados), itens_diarias(coletor, linhas, deputados)
    usados = {r["id_fonte"] for r in coletor.armazem.ler(CHAVE, "despesa", ano)} if parcial["incremental"] else set()
    novos = comum.registros(cota, "cota", ano, usados) + comum.registros(diarias, "diaria", ano, usados)
    if parcial["incremental"]:
        coletor.gravar(novos)
    else:
        coletor.substituir("despesa", ano, novos)
    topo = {"coletadoEm": coletor.hoje.isoformat(), "recursoModificadoEm": parcial["recursoModificadoEm"], "tamanho": parcial["tamanho"],
            "completaEm": parcial["completaEm"]}
    coletor.gravar([comum.coleta_arquivo("verbas", ano, topo), comum.coleta_arquivo("diarias", ano, topo)])
    return len(cota), len(diarias)


def parcial_guardado(coletor, ano: int, modificado_em) -> dict | None:
    parcial = (coletor.estado.get("parcial") or {}).get(str(ano))
    return parcial if parcial and modificado_em and parcial.get("recursoModificadoEm") == modificado_em else None


def despesas(c) -> None:
    deputados = comum.deputados(c)
    if not deputados:
        return
    pacote = ckan.package_show(c, comum.CKAN_BASE, comum.PACOTE)
    for ano, recurso in sorted(arquivos_por_ano(pacote).items(), reverse=True):
        if ano < PRIMEIRO_ANO or ano_fechado(c, ano):
            continue
        modificado = recurso["modificadoEm"]
        antigo = comum.metadados(c, ano)
        if modificado and antigo.get("recursoModificadoEm") == modificado:
            print(f"ES: {ano} sem mudança na fonte desde {modificado}")
            continue
        parcial = parcial_guardado(c, ano, modificado)
        try:
            if not parcial:
                parcial = parcial_novo(c, recurso["url"], modificado, antigo, c.hoje)
            ler_fatias(c, recurso["url"], parcial)
        except Exception as e:  # noqa: BLE001 - guarda o que leu; um ano que falha não derruba os outros
            if parcial:
                c.estado.setdefault("parcial", {})[str(ano)] = parcial
                c.salvar_estado()
            c.avisar(f"ES: despesas {ano} não lidas por inteiro ({e}); a próxima coleta continua do que já foi lido")
            if isinstance(e, PrazoEsgotado):
                break
            continue
        n_cota, n_diarias = gravar_ano(c, ano, parcial, deputados)
        (c.estado.get("parcial") or {}).pop(str(ano), None)
        c.salvar_estado()
        modo = "incremental" if parcial["incremental"] else "completa"
        print(f"ES: {ano} cota {n_cota}, diárias {n_diarias} (leitura {modo}, {(parcial['tamanho'] - parcial['inicio']) / 1e6:.0f} MB)")


def parlamentares(c) -> None:
    deputados = comum.deputados(c)
    if not deputados:
        c.avisar("ES: sem eleitos de 2022 do TSE na base (coletor tse-eleitos)")
        return
    c.substituir("parlamentar", None, [comum.parlamentar(d, n) for n, d in enumerate(deputados)])
    print(f"ES: {len(deputados)} deputados")


def etapas(c) -> list:
    return [("deputados", lambda: parlamentares(c)), ("despesas", lambda: despesas(c))]


# ---------------------------------------------------------------- contratos das APIs

def _coletor_de_contrato():
    from coleta.estaduais.es import Coletor

    return Coletor()


def _buscar_ckan(ctx):
    return _coletor_de_contrato().json(comum.CKAN, timeout=30)


def _buscar_despesas(ctx):
    """Cabeçalho e algumas linhas pagas da ALES (cota e diárias) do CSV mais recente; para de ler quando já tem a amostra."""
    c = _coletor_de_contrato()
    ano, recurso = max(arquivos_por_ano(c.json(comum.CKAN, timeout=30)).items())
    cabecalho, colunas, cota, diarias = None, None, [], []
    with c.get(recurso["url"], stream=True, timeout=300) as resp:
        for linha in resp.iter_lines(chunk_size=BLOCO):
            if cabecalho is None:
                cabecalho = linha.decode("utf-8-sig")
                colunas = cabecalho_csv(linha)
                continue
            lin = linha_da_assembleia(linha, colunas)
            if lin is None or not normalizar.valor_br(lin.get("ValorPago")):
                continue
            if e_cota(lin) and len(cota) < 4:
                cota.append(linha.decode("utf-8", errors="replace"))
            elif e_diaria(lin) and len(diarias) < 4:
                diarias.append(linha.decode("utf-8", errors="replace"))
            if len(cota) >= 4 and len(diarias) >= 4:
                break
    return {"ano": ano, "csv": "\n".join([cabecalho, *cota, *diarias])}


def conferir_despesas(registro):
    falhas = []
    colunas = next(csv.reader([registro["csv"].split("\n", 1)[0]], delimiter=";"))
    falhas += [f"CSV de despesas sem a coluna {c}" for c in CAMPOS if c not in colunas]
    linhas = linhas_da_assembleia(registro["csv"].split("\n"))
    if not any(e_cota(lin) for lin in linhas):
        falhas.append("nenhuma linha de cota parlamentar da Assembleia no CSV")
    if not any(e_diaria(lin) for lin in linhas):
        falhas.append("nenhuma linha de diárias da Assembleia no CSV")
    for lin in linhas:
        if not normalizar.data_br_iso(lin.get("Data")) or normalizar.valor_br(lin.get("ValorPago")) is None:
            falhas.append("linha sem data ou valor pago legível")
    return falhas, []


CONTRATOS = [
    {"nome": "estadual_es_ckan", "fonte": comum.CKAN, "buscar": _buscar_ckan,
     "usados": ["result.resources[].name", "result.resources[].url", "result.resources[].last_modified"]},
    {"nome": "estadual_es_despesas", "fonte": comum.PAGINA, "buscar": _buscar_despesas, "html": conferir_despesas},
]
