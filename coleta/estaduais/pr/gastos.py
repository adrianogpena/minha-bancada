"""Parte de gastos da Assembleia do Paraná (ALEP): diárias, remuneração, servidores de gabinete, contratos e atas do órgão e regras do ressarcimento.

Porte das funções de gastos de `scripts/coletar_estadual_pr.py`. Tudo vem do portal da transparência (`transparencia.assembleia.pr.leg.br`, pausa
de 1,2 s em `fontes/estaduais-pr.yaml`); o portal não publica verba (ressarcimento, passagens e estoque vêm vazios e só geram aviso quando passam
a trazer registros), licitações nem emendas. Os deputados vêm da etapa `deputados` (`comum.deputados`), com o slug da ficha como id.

Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma), com o que o incremental relê:
- `diárias`: /api/diarias por mês, de PRIMEIRO_ANO ao ano da coleta. Ano encerrado já lido não é baixado; nos outros, lê os meses que faltam e os
  `MESES_RECENTES` últimos (só as diárias do cargo de deputado, ligadas pelo nome civil); na releitura completa, todos os meses.
- `remuneração`: ano da coleta. POST do detalhe de cada deputado por mês; lê os meses que faltam e relê o último mês publicado se faz
  `RELER_ULTIMO_MES_DIAS` que foi lido (`ultimoMesLidoEm` no `ColetaArquivo`). Grava ao fim de cada mês.
- `gabinete`: /api/remuneracao/recente inteiro (lista única); só vale a lotação "GAB. DEP. <nome>" que liga a um único deputado.
- `contratos e atas`: contratos paginados e atas de registro e de adesão por ano; ano encerrado já lido não é baixado.
- `regras do ressarcimento`: PDF da resolução mais nova na página de atos próprios.
- `fontes vazias`: só avisa (ressarcimento, passagens, estoque).

Registros e `detalhes` (o que não tem campo no esquema, com as chaves do arquivo antigo):
- `Despesa` tipo `diaria` <- `diarias_<ano>.json` (`parlamentar` = idDeputado; `id_fonte` = `diaria|<protocolo>|<idDeputado>|<data>`, com `#2`... se repete;
  `mes`; `detalhes`: ordem, dataRetorno, destino, motivo, quantidade, protocolo).
- `Despesa` tipo `remuneracao` <- `remuneracao_<ano>.json` (`valor` = bruto; `id_fonte` = `remuneracao|<idDeputado>|<mes>`; `detalhes`: ordem, liquido, componentes).
- `Servidor` <- `gabinete.json` (`id_fonte` = `<idDeputado>|<matrícula>`; `gabinete_de` = idDeputado; `cargo` = símbolo; `detalhes`: ordem).
- `Contrato` <- `orgao_<ano>.json` (`id_fonte` = idFonte; `tipo` contrato ou ata; `documento` = CNPJ; `detalhes`: tipo (o antigo: contrato, ata_registro,
  ata_adesao), protocolo, diretoria, modalidade, numeroModalidade, situacao, arquivos [{nome, url}]); o id `ctr_` se refaz com `comum.FONTE_ID` + tipo antigo + idFonte.
- `RegraRessarcimento` <- `regras_ressarcimento.json` (`url` = o PDF, `ano_documento`; `detalhes.fonte` = a página).
- `ColetaArquivo` guarda o `coletadoEm` de `diarias`, `remuneracao` (com `ultimoMesLidoEm` em `detalhes`), `gabinete` (sem ano) e `orgao`.
"""

import json
import re
import time
from datetime import date
from urllib.parse import quote

from coleta.base import meses_recentes
from coleta.estaduais.pr import comum
from coleta.estaduais.pr.comum import (
    CABECALHO_AJAX, CASA, CHAVE, CONTRATOS_URL, DIARIAS_PAGINA, GABINETE_API, GABINETE_PAGINA, LOTACAO_GABINETE, MESES_RECENTES, ORGAO_APIS,
    ORGAO_PAGINAS, PORTAL, RELER_ULTIMO_MES_DIAS, REMUNERACAO_PAGINA, RESSARCIMENTO_REGRAS_PAGINA, TIPO_REMUNERACAO, TOTAIS, FONTE_ID, pegar_json)
from coleta.estaduais.pr.legislativo import encerrado, por_ano
from nucleo import ids, normalizar
from nucleo.esquemas import Contrato, Despesa, Servidor
from nucleo.esquemas.base import Registro

F_TRANSPARENCIA = f"{CHAVE}.pr_transparencia"
F_DIARIAS = f"{CHAVE}.pr_t_diarias"
F_CONTRATOS = f"{CHAVE}.pr_t_contratos"
F_ATAS_REGISTRO = f"{CHAVE}.pr_t_atas_registro_meses"
F_ATAS_ADESAO = f"{CHAVE}.pr_t_atas_adesao_meses"

TIPO_NOVO = {"contrato": "contrato", "ata_registro": "ata", "ata_adesao": "ata"}
FONTE_DO_TIPO = {"contrato": F_CONTRATOS, "ata_registro": F_ATAS_REGISTRO, "ata_adesao": F_ATAS_ADESAO}
ESPERA_429 = 5   # segundos, multiplicados pelo número da tentativa
TENTATIVAS_429 = 6


class RegraRessarcimento(Registro):
    """Resolução mais nova que regula as verbas de ressarcimento (`regras_ressarcimento.json`); `url` é o PDF e `detalhes.fonte` a página dos atos."""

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


def _status(e: Exception) -> int | None:
    return getattr(getattr(e, "response", None), "status_code", None)


def despesas_gravadas(c, ano: int, tipo: str) -> list[dict]:
    return por_ordem(d for d in c.armazem.ler(CHAVE, "despesa", ano) if d["tipo"] == tipo)


def trocar_despesas(c, ano: int, tipo: str, novas: list[Despesa]) -> None:
    """Troca as despesas do `tipo` no ano e mantém as dos outros tipos, que dividem o arquivo."""
    mantidas = [Despesa.model_validate(d) for d in c.armazem.ler(CHAVE, "despesa", ano) if d["tipo"] != tipo]
    c.substituir("despesa", ano, mantidas + list(novas))
    c.contagem["despesa"] -= len(mantidas)


def _marca(c, arquivo: str, ano: int | None) -> dict:
    return comum.arquivo(c.armazem, arquivo, ano) or {}


# ---------------------------------------------------------------- remuneração

def componentes(detalhe: dict) -> tuple[dict, float | None, float | None]:
    valores = {}
    for bloco in ("valores", "valores_eventuais"):
        tabela = detalhe.get(bloco) or []
        if len(tabela) == 2:
            for rotulo, v in zip(*tabela, strict=False):
                valores[re.sub(r"\s*\(\d+\)\s*$", "", rotulo)] = normalizar.valor_br(v)
    bruto = valores.get("Total Bruto")
    liquido = valores.get("Valor Bruto (- Descontos Obrigatórios)")
    itens = {k: v for k, v in valores.items() if k not in TOTAIS and v}
    return itens, bruto, liquido


def detalhe_remuneracao(c, r: dict, mes: int, ano: int, cabecalho: dict) -> dict:
    """POST do detalhe; o nginx do portal aceita cerca de 1 requisição por segundo (429): espera e tenta de novo."""
    for tentativa in range(TENTATIVAS_429):
        try:
            return c.post(f"{PORTAL}/api/remuneracao/{r['matricula']}", data={"t": TIPO_REMUNERACAO, "mes": mes, "ano": ano, "id": r["id"]},
                          headers=cabecalho, timeout=60).json()
        except Exception as e:  # noqa: BLE001
            if _status(e) != 429 or tentativa == TENTATIVAS_429 - 1:
                raise
            time.sleep(ESPERA_429 * (tentativa + 1))


def remuneracao_do_mes(c, ano: int, mes: int, deputados: list[dict], amostra: dict | None = None) -> list[dict]:
    pagina = c.get(REMUNERACAO_PAGINA, timeout=60).text
    token = re.search(r'name="csrf-token" content="([^"]+)"', pagina)
    cabecalho = {**CABECALHO_AJAX, "X-CSRF-TOKEN": token.group(1) if token else ""}
    lista, p = [], 1
    while True:
        j = c.get(f"{PORTAL}/api/remuneracao", params={"t": TIPO_REMUNERACAO, "mes": mes, "ano": ano, "page": p, "search": "", "searchType": "nome"},
                  headers=cabecalho, timeout=60).json()
        lista += j.get("remuneracoes") or []
        if p >= (j.get("last_page") or 0):
            break
        p += 1
    gabinete = {r["id"]: re.sub(r"^\s*GAB\.?\s*(DEP\.?)?\s*", "", r.get("lotacao") or "", flags=re.I) for r in lista}
    ligados = c.ligar(sorted(set(gabinete.values()) | {r["nome"] for r in lista}), deputados, uf=comum.UF)
    itens = []
    for r in lista:
        id_dep = ligados.get(gabinete[r["id"]]) or ligados.get(r["nome"])
        if not id_dep:
            continue
        resp = detalhe_remuneracao(c, r, mes, ano, cabecalho)
        if amostra is not None and "detalhe" not in amostra:
            amostra.update({"remuneracoes": lista[:2], "detalhe": resp})
        componentes_, bruto, liquido = componentes(resp)
        itens.append({"idDeputado": id_dep, "mes": mes, "bruto": bruto, "liquido": liquido, "componentes": componentes_, "fonte": REMUNERACAO_PAGINA})
    return itens


def remuneracao_do_ano(c, ano: int, deputados: list[dict], anterior: list[dict], lido: dict, salvar=None) -> tuple[list[dict], dict]:
    """Lê os meses que faltam; o último publicado é relido se faz RELER_ULTIMO_MES_DIAS que foi lido (`lido` = {mes, dia}).
    Devolve os itens e a marca {mes, dia} da última leitura do último mês. `salvar(itens, marca)` roda depois de cada mês."""
    meses_api = pegar_json(c, f"{PORTAL}/api/remuneracao/meses", ano=ano).get("meses") or {}
    meses = sorted(int(m) for m in meses_api)
    lido = lido or {}
    velho = meses and (lido.get("mes") != meses[-1] or (c.hoje - date.fromisoformat(lido["dia"])).days >= RELER_ULTIMO_MES_DIAS)
    refazer = {meses[-1]} if velho else set()
    itens = [i for i in anterior if i["mes"] not in refazer]
    feitos = {i["mes"] for i in itens}
    lidos = [m for m in meses if m not in feitos]
    amostra = {"meses": meses_api}
    marca = lido
    for mes in lidos:
        itens += remuneracao_do_mes(c, ano, mes, deputados, amostra)
        if meses and mes == meses[-1]:
            marca = {"mes": meses[-1], "dia": c.hoje.isoformat()}
        if salvar:
            salvar(sorted(itens, key=lambda i: (i["mes"], i["idDeputado"])), marca)
    if "detalhe" in amostra:
        c.gravar_amostra("estadual_pr_remuneracao", amostra)
    return sorted(itens, key=lambda i: (i["mes"], i["idDeputado"])), marca


def remuneracoes(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens do `remuneracao_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = [f"remuneracao|{i['idDeputado']}|{i['mes']}" for i in itens]
    saida = []
    for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True)):
        detalhes = {"ordem": ordem, "liquido": i.get("liquido"), "componentes": i.get("componentes") or {}}
        saida.append(Despesa(fonte_id=F_TRANSPARENCIA, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="remuneracao", parlamentar=i["idDeputado"],
                             ano=ano, mes=i["mes"], valor=i.get("bruto"), detalhes=detalhes))
    return saida


def item_remuneracao(r: dict) -> dict:
    """`Despesa` de remuneração gravada (dict do armazém) como item do `remuneracao_<ano>.json`."""
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "bruto": r.get("valor"), "liquido": d.get("liquido"), "componentes": d.get("componentes") or {},
            "fonte": r.get("url")}


def remuneracao(c) -> None:
    ano = c.hoje.year
    deputados = comum.deputados(c)
    if not deputados:
        raise RuntimeError("sem deputados gravados")
    anterior = [item_remuneracao(r) for r in despesas_gravadas(c, ano, "remuneracao")]
    lido = (_marca(c, "remuneracao", ano).get("detalhes") or {}).get("ultimoMesLidoEm") or {}

    def salvar(itens, marca):
        trocar_despesas(c, ano, "remuneracao", remuneracoes(itens, ano))
        c.gravar([comum.coleta_arquivo(F_TRANSPARENCIA, "remuneracao", ano, c.hoje, {"ultimoMesLidoEm": marca})])

    itens, marca = remuneracao_do_ano(c, ano, deputados, anterior, lido, salvar)
    salvar(itens, marca)
    print(f"PR: {ano} remuneração {len(itens)} linhas")


# ---------------------------------------------------------------- diárias

def itens_diarias(c, linhas: list[dict], deputados: list[dict]) -> list[dict]:
    """Diárias do cargo de deputado, ligadas pelo nome civil (o nome parlamentar não consta da fonte)."""
    do_cargo = [lin for lin in linhas if "DEPUTAD" in (lin.get("cargo_funcao") or "").upper()]
    ligados = c.ligar(sorted({lin["emitido"] for lin in do_cargo}), [{**d, "nome": d["nomeCivil"] or d["nome"]} for d in deputados], uf=comum.UF)
    itens = []
    for lin in do_cargo:
        if lin["emitido"] not in ligados:
            continue
        itens.append({"idDeputado": ligados[lin["emitido"]], "data": normalizar.data_br_iso(lin.get("data_saida"), inteiro=True),
                      "dataRetorno": normalizar.data_br_iso(lin.get("data_retorno"), inteiro=True), "destino": lin.get("destino"), "motivo": lin.get("motivo"),
                      "valor": normalizar.valor_br(lin.get("valor")), "quantidade": lin.get("quantidade_autorizada"), "protocolo": lin.get("protocolo"),
                      "fonte": DIARIAS_PAGINA})
    return itens


def diarias_do_ano(c, ano: int, deputados: list[dict], existentes: list[dict]) -> list[dict]:
    """Lê só os meses que faltam no arquivo e os MESES_RECENTES; o resto fica como estava. Na releitura completa, todos os meses."""
    meses = sorted(int(m) for m in (pegar_json(c, f"{PORTAL}/api/diarias/meses", ano=ano).get("meses") or {}))
    novos = meses_recentes(c.hoje, MESES_RECENTES)
    itens = [] if c.completa else [i for i in existentes if i.get("mes") and (ano, i["mes"]) not in novos]
    feitos = {i["mes"] for i in itens}
    amostra = []
    for mes in meses:
        if mes in feitos:
            continue
        linhas = pegar_json(c, f"{PORTAL}/api/diarias", ano=ano, mes=mes)
        amostra += [lin for lin in linhas if "DEPUTAD" in (lin.get("cargo_funcao") or "").upper()]
        itens += [{**i, "mes": mes} for i in itens_diarias(c, linhas, deputados)]
    if amostra:
        c.gravar_amostra("estadual_pr_diarias", {"meses": {str(m): None for m in meses}, "linhas": amostra[:2]})
    return sorted(itens, key=lambda i: (i["data"] or "", i["idDeputado"], i["protocolo"] or ""))


def diarias(itens: list[dict], ano: int) -> list[Despesa]:
    """Itens do `diarias_<ano>.json` antigo, na ordem do arquivo, como `Despesa`."""
    chaves = [f"diaria|{i.get('protocolo') or ''}|{i['idDeputado']}|{i.get('data') or ''}" for i in itens]
    saida = []
    for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True)):
        detalhes = {"ordem": ordem, "dataRetorno": i.get("dataRetorno"), "destino": i.get("destino"), "motivo": i.get("motivo"),
                    "quantidade": i.get("quantidade"), "protocolo": i.get("protocolo")}
        saida.append(Despesa(fonte_id=F_DIARIAS, id_fonte=id_fonte, url=i.get("fonte"), casa=CASA, tipo="diaria", parlamentar=i["idDeputado"], ano=ano,
                             mes=i.get("mes"), data=i.get("data"), valor=i.get("valor"), detalhes=detalhes))
    return saida


def item_diaria(r: dict) -> dict:
    """`Despesa` de diária gravada (dict do armazém) como item do `diarias_<ano>.json`."""
    d = r.get("detalhes") or {}
    item = {"idDeputado": r["parlamentar"], "data": r.get("data"), "dataRetorno": d.get("dataRetorno"), "destino": d.get("destino"), "motivo": d.get("motivo"),
            "valor": r.get("valor"), "quantidade": d.get("quantidade"), "protocolo": d.get("protocolo"), "fonte": r.get("url")}
    if r.get("mes") is not None:
        item["mes"] = r["mes"]
    return item


def diarias_etapa(c, ano: int) -> None:
    if encerrado(c, "diarias", ano):
        return
    deputados = comum.deputados(c)
    if not deputados:
        raise RuntimeError("sem deputados gravados")
    itens = diarias_do_ano(c, ano, deputados, [item_diaria(r) for r in despesas_gravadas(c, ano, "diaria")])
    trocar_despesas(c, ano, "diaria", diarias(itens, ano))
    c.gravar([comum.coleta_arquivo(F_DIARIAS, "diarias", ano, c.hoje)])
    print(f"PR: {ano} diárias {len(itens)}")


# ---------------------------------------------------------------- gabinete

def servidores_do_gabinete(c, linhas: list, deputados: list[dict]) -> list[dict]:
    """Servidores lotados em "GAB. DEP. <nome>" da lista `remuneracao/recente` ([cabeçalho, [matrícula, nome, símbolo, lotação]...]).
    O gabinete só vale se a lotação liga a um único deputado; lotação de liderança, comissão ou diretoria fica de fora.
    Sem valores: o salário de cada um é outro endpoint e não entra no site."""
    registros = [lin for lin in linhas[1:] if isinstance(lin, list) and len(lin) >= 4]
    gabinete = {}
    for lin in registros:
        m = LOTACAO_GABINETE.match(lin[3] or "")
        if m and m.group(1).strip():
            gabinete[lin[3]] = m.group(1).strip()
    ligados = c.ligar(sorted(set(gabinete.values())), deputados, uf=comum.UF)
    itens = []
    for matricula, nome, simbolo, lotacao in (lin[:4] for lin in registros):
        id_dep = ligados.get(gabinete.get(lotacao))
        if id_dep and matricula and nome:
            itens.append({"idDeputado": id_dep, "matricula": str(matricula), "nome": " ".join(nome.split()), "simbolo": " ".join((simbolo or "").split()) or None})
    return sorted(itens, key=lambda i: (i["idDeputado"], i["simbolo"] or "", i["nome"], i["matricula"]))


def servidores(itens: list[dict]) -> list[Servidor]:
    """Itens do `gabinete.json` antigo, na ordem do arquivo, como `Servidor`."""
    chaves = [f"{i['idDeputado']}|{i['matricula']}" for i in itens]
    return [Servidor(fonte_id=F_TRANSPARENCIA, id_fonte=id_fonte, url=GABINETE_PAGINA, orgao=CASA, matricula=i["matricula"], nome=i["nome"], cargo=i.get("simbolo"),
                     gabinete_de=i["idDeputado"], detalhes={"ordem": ordem})
            for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True))]


def item_servidor(r: dict) -> dict:
    return {"idDeputado": r["gabinete_de"], "matricula": r.get("matricula"), "nome": r["nome"], "simbolo": r.get("cargo")}


def gabinete(c) -> None:
    deputados = comum.deputados(c)
    if not deputados:
        raise RuntimeError("sem deputados gravados")
    linhas = json.loads(c.get(GABINETE_API, headers=CABECALHO_AJAX, timeout=60).content.decode("utf-8"))   # o servidor não informa o charset
    if not isinstance(linhas, list) or len(linhas) < 2:
        raise RuntimeError("lista de servidores vazia ou em formato novo")
    itens = servidores_do_gabinete(c, linhas, deputados)
    if not itens:
        raise RuntimeError("nenhum servidor ligado a gabinete de deputado; mantém o arquivo anterior")
    gab = [lin for lin in linhas[1:] if LOTACAO_GABINETE.match(lin[3] or "")]
    outras = [lin for lin in linhas[1:] if not LOTACAO_GABINETE.match(lin[3] or "")]
    c.gravar_amostra("estadual_pr_gabinete", {"linhas": linhas[:1] + gab[:4] + outras[:1]})
    c.substituir("servidor", None, servidores(itens))
    c.gravar([comum.coleta_arquivo(F_TRANSPARENCIA, "gabinete", None, c.hoje)])
    print(f"PR: gabinetes {len(itens)} servidores de {len({i['idDeputado'] for i in itens})} deputados")


# ---------------------------------------------------------------- contratos e atas do órgão

def fornecedor_do_orgao(texto) -> tuple[str, str | None]:
    """("nome", CNPJ ou None): a ata de adesão traz "NOME - 00.000.000/0001-00" no mesmo campo; o contrato só o nome."""
    nome = " ".join(str(texto or "").split())
    m = re.match(r"^(.*?)\s+-\s+([\d./-]{11,18})$", nome)
    if m and (doc := normalizar.documento(m.group(2))) and doc[0] == "cnpj":
        return m.group(1).strip(), doc[1]
    return nome, None


def dia_iso(texto) -> str | None:
    """"2026-10-01T03:00:00.000000Z" (contrato) ou "05/10/2026" (ata) -> "2026-10-05"; o contrato vem em UTC, 3 h à frente do dia local."""
    if not texto:
        return None
    if re.match(r"\d{2}/\d{2}/\d{4}$", texto):
        return normalizar.data_br_iso(texto)
    return comum.dia_local(texto)


def itens_do_orgao(tipo: str, linhas: list[dict]) -> dict:
    """{id: item}; o id sai de (tipo, id na fonte). Fiscal e gestor (servidores) ficam de fora."""
    itens = {}
    for lin in linhas:
        if not lin.get("id") or lin.get("deleted_at") or lin.get("publicado") == 0:
            continue
        nome, cnpj = fornecedor_do_orgao(lin.get("fornecedor"))
        arquivos = [{"nome": a.get("nome_documento") or a.get("descricao"), "url": a.get("url") or a.get("arquivo")} for a in (lin.get("anexos") or lin.get("arquivos") or [])]
        itens[ids.gerar_id("ctr", f"{FONTE_ID}_{tipo}", lin["id"])] = {
            "tipo": tipo, "idFonte": lin["id"], "numero": lin.get("contrato"), "protocolo": lin.get("protocolo"), "fornecedor": nome,
            "nomeChave": normalizar.nome_chave(nome), "cnpj": cnpj, "objeto": " ".join(str(lin.get("objeto") or "").split()),
            "diretoria": lin.get("diretoria"), "modalidade": lin.get("mod"), "numeroModalidade": lin.get("numero_mod"), "situacao": lin.get("status"),
            "inicio": dia_iso(lin.get("inicio_vigencia")), "fim": dia_iso(lin.get("fim_vigencia")),
            "valor": normalizar.valor_br(lin.get("valor")) if isinstance(lin.get("valor"), str) else lin.get("valor"),
            "arquivos": [a for a in arquivos if a["url"]], "fonte": ORGAO_PAGINAS[tipo]}
    return itens


def contratos_do_ano(c, ano: int) -> list[dict]:
    linhas, pagina = [], 1
    while True:
        r = pegar_json(c, CONTRATOS_URL, ano=ano, page=pagina)["contratos"]
        linhas += r.get("data") or []
        if pagina >= (r.get("last_page") or 1):
            return linhas
        pagina += 1


def contrato(item: dict, ano: int) -> Contrato:
    """Item do `orgao_<ano>.json` antigo como `Contrato`."""
    detalhes = {"tipo": item["tipo"], "protocolo": item.get("protocolo"), "diretoria": item.get("diretoria"), "modalidade": item.get("modalidade"),
                "numeroModalidade": item.get("numeroModalidade"), "situacao": item.get("situacao"),
                "arquivos": [{"nome": a.get("nome"), "url": a.get("url")} for a in item.get("arquivos") or []]}
    numero = item.get("numero")
    return Contrato(fonte_id=FONTE_DO_TIPO[item["tipo"]], id_fonte=str(item["idFonte"]), url=item.get("fonte"), orgao=CASA, tipo=TIPO_NOVO[item["tipo"]],
                    numero=None if numero is None else str(numero), objeto=item.get("objeto"), fornecedor=item.get("fornecedor"), documento=item.get("cnpj"),
                    valor=item.get("valor"), inicio=item.get("inicio"), fim=item.get("fim"), ano=ano, detalhes=detalhes)


def _id_antigo(id_fonte: str):
    return int(id_fonte) if id_fonte.isdigit() else id_fonte


def item_contrato(r: dict) -> tuple[str, dict]:
    """`Contrato` gravado (dict do armazém) como (id `ctr_`, item) do `orgao_<ano>.json`."""
    d = r.get("detalhes") or {}
    tipo = d["tipo"]
    nome = r.get("fornecedor")
    id_antigo = _id_antigo(r["id_fonte"])
    item = {"tipo": tipo, "idFonte": id_antigo, "numero": r.get("numero"), "protocolo": d.get("protocolo"), "fornecedor": nome,
            "nomeChave": normalizar.nome_chave(nome), "cnpj": r.get("documento"), "objeto": r.get("objeto"), "diretoria": d.get("diretoria"),
            "modalidade": d.get("modalidade"), "numeroModalidade": d.get("numeroModalidade"), "situacao": d.get("situacao"), "inicio": r.get("inicio"),
            "fim": r.get("fim"), "valor": r.get("valor"), "arquivos": [{"nome": a.get("nome"), "url": a.get("url")} for a in d.get("arquivos") or []],
            "fonte": r.get("url")}
    return ids.gerar_id("ctr", f"{FONTE_ID}_{tipo}", id_antigo), item


def orgao(c, ano: int) -> None:
    if encerrado(c, "orgao", ano):
        return
    bruto = {"contrato": contratos_do_ano(c, ano)}
    itens = itens_do_orgao("contrato", bruto["contrato"])
    for tipo, api in ORGAO_APIS.items():
        bruto[tipo] = pegar_json(c, api, ano=ano).get("data") or []
        itens |= itens_do_orgao(tipo, bruto[tipo])
    if not itens and next(iter(c.armazem.ler(CHAVE, "contrato", ano)), None):
        raise RuntimeError(f"portal devolveu lista vazia para {ano}; mantém o arquivo anterior")
    enxuto = lambda lin: {**lin, "objeto": (lin.get("objeto") or "")[:200], "anexos": (lin.get("anexos") or [])[:1], "arquivos": (lin.get("arquivos") or [])[:1]}  # noqa: E731
    if bruto["contrato"] and bruto["ata_registro"] and bruto["ata_adesao"]:
        c.gravar_amostra("estadual_pr_orgao", {"contratos": [enxuto(x) for x in bruto["contrato"][:3]], "atas": [enxuto(x) for x in bruto["ata_registro"][:2]],
                                                "adesoes": [enxuto(x) for x in bruto["ata_adesao"][:1]]})
    c.substituir("contrato", ano, [contrato(item, ano) for item in itens.values()])
    c.gravar([comum.coleta_arquivo(F_CONTRATOS, "orgao", ano, c.hoje)])
    print(f"PR: {ano} contratos e atas do órgão {len(itens)}")


# ---------------------------------------------------------------- regras do ressarcimento

def regras_do_ressarcimento(c) -> dict | None:
    """Resolução mais nova que regula as verbas de ressarcimento (PDF), lida da página de atos próprios; None se mudar o formato."""
    pagina = c.get(RESSARCIMENTO_REGRAS_PAGINA, timeout=60).content.decode("utf-8")
    pdfs = re.findall(r'href="([^"]*/ressarcimento_da_atividade_parlamentar/(\d{4})/[^"]+\.pdf)"', pagina)
    if not pdfs:
        return None
    url, ano = max(pdfs, key=lambda x: x[1])
    return {"url": quote(url, safe=":/%"), "ano": int(ano), "fonte": RESSARCIMENTO_REGRAS_PAGINA}


def regra(r: dict) -> RegraRessarcimento:
    return RegraRessarcimento(fonte_id=F_TRANSPARENCIA, id_fonte="regras_ressarcimento", url=r["url"], ano_documento=r.get("ano"), detalhes={"fonte": r.get("fonte")})


def item_regra(r: dict) -> dict:
    return {"url": r.get("url"), "ano": r.get("ano_documento"), "fonte": (r.get("detalhes") or {}).get("fonte")}


def regras_ressarcimento(c) -> None:
    achada = regras_do_ressarcimento(c)
    if not achada:
        raise RuntimeError("nenhum PDF de resolução do ressarcimento na página; mantém o arquivo anterior")
    c.substituir("regra_ressarcimento", None, [regra(achada)])


# ---------------------------------------------------------------- endpoints que vêm vazios

def publicados_no_ano(c) -> list[str]:
    """Fontes que a Assembleia mantinha vazias e hoje trazem registros (ressarcimento, passagens, estoque).

    Cartões ficam de fora: `/api/cartoes` tipo 2 traz só rendimentos do cartão de pagamento da Assembleia, sem deputado.
    Só avisa: o conteúdo não é coletado enquanto não houver amostra real."""
    ano = c.hoje.year

    def meses(nome):
        return sorted(int(m) for m in (pegar_json(c, f"{PORTAL}/api/{nome}/meses", ano=ano).get("meses") or {}))

    recentes = list(range(max(1, c.hoje.month - MESES_RECENTES), c.hoje.month + 1))
    achadas = []
    for mes in meses("ressarcimento"):
        if c.post(f"{PORTAL}/api/ressarcimento", data={"ano": ano, "mes": mes}, headers=CABECALHO_AJAX, timeout=60).json().get("data"):
            achadas.append("ressarcimento")
            break
    if any(pegar_json(c, f"{PORTAL}/api/passagens", ano=ano, mes=m) for m in recentes):
        achadas.append("passagens")
    if meses("estoque"):
        achadas.append("estoque")
    return achadas


def avisar_publicados(c) -> None:
    achadas = publicados_no_ano(c)
    if achadas:
        c.avisar(f"PR: {', '.join(achadas)} passaram a trazer registros; levantar o formato e coletar")


# ---------------------------------------------------------------- etapas

def etapas(c) -> list:
    """[(rótulo, função sem argumentos)]; todas leem os deputados gravados pela etapa `deputados` (da parte legislativa, que roda antes)."""
    return [
        ("diárias", lambda: por_ano(c, "diárias", lambda ano: diarias_etapa(c, ano))),
        ("contratos e atas", lambda: por_ano(c, "contratos e atas", lambda ano: orgao(c, ano))),
        ("remuneração", lambda: remuneracao(c)),
        ("gabinete", lambda: gabinete(c)),
        ("regras do ressarcimento", lambda: regras_ressarcimento(c)),
        ("fontes vazias", lambda: avisar_publicados(c)),
    ]


# ---------------------------------------------------------------- contratos de API (amostras reduzidas das respostas reais)

def conferir_remuneracao(registro):
    falhas = []
    for r in registro["remuneracoes"]:
        falhas += comum.campos_vazios(r, ("id", "matricula", "nome", "lotacao", "valor"), "remuneração", vazios=(None, ""))
    _, bruto, liquido = componentes(registro["detalhe"])
    if bruto is None or liquido is None:
        falhas.append("detalhe sem Total Bruto ou Valor Bruto (- Descontos)")
    return falhas or ([] if registro["remuneracoes"] else ["lista vazia"]), []


def conferir_diarias(registro):
    falhas = [] if registro["linhas"] else ["nenhuma diária de deputado"]
    for lin in registro["linhas"]:
        falhas += comum.campos_vazios(lin, ("emitido", "data_saida", "valor", "destino", "motivo", "cargo_funcao"), "diária", vazios=(None, ""))
    return falhas, []


def conferir_gabinete(registro):
    linhas = registro["linhas"]
    falhas = [] if linhas[0] == ["FUNCIONARIO", "NOME", "SIGLA", "LOTAÇÃO CARGO"] else [f"cabeçalho mudou: {linhas[0]}"]
    for lin in linhas[1:]:
        falhas += [] if len(lin) == 4 and lin[0] and lin[1] else ["servidor sem matrícula, nome ou colunas esperadas"]
    return falhas or ([] if any(LOTACAO_GABINETE.match(lin[3] or "") for lin in linhas[1:]) else ["nenhuma lotação GAB. DEP."]), []


def conferir_orgao(registro):
    falhas = []
    for tipo, chave in (("contrato", "contratos"), ("ata_registro", "atas"), ("ata_adesao", "adesoes")):
        itens = itens_do_orgao(tipo, registro[chave])
        if not itens:
            falhas.append(f"{chave}: nenhum item lido")
        for i in itens.values():
            falhas += [f"{chave}: faltou {campo}" for campo in ("fornecedor", "valor", "inicio") if not i[campo]]
    return falhas, []


CONTRATOS_GASTOS = [
    {"nome": "estadual_pr_remuneracao", "fonte": f"{PORTAL}/api/remuneracao", "buscar": None, "usados": [], "html": conferir_remuneracao},
    {"nome": "estadual_pr_diarias", "fonte": f"{PORTAL}/api/diarias", "buscar": None, "usados": [], "html": conferir_diarias},
    {"nome": "estadual_pr_gabinete", "fonte": GABINETE_API, "buscar": None, "usados": [], "html": conferir_gabinete},
    {"nome": "estadual_pr_orgao", "fonte": CONTRATOS_URL, "buscar": None, "usados": [], "html": conferir_orgao},
]
