"""Gastos da Assembleia de Goiás (Alego): verba indenizatória, remuneração, diárias, contratos e atas do órgão e regras da CEAP.

Porte de `scripts/coletar_estadual_go.py`. Fonte: a API JSON pública da Transparência Alego, sem autenticação (`https://transparencia.al.go.leg.br/api/transparencia/`).
Host só responde a IP do Brasil (`brasil: true` no registro de fontes). Todas as etapas leem os deputados gravados pela etapa `deputados`.

Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma):
- `verbas`: /verbas_indenizatorias por mês. Lê os meses que faltam no armazém e os `MESES_RECENTES` últimos; na releitura completa, todos. Ano encerrado não é lido.
- `remuneração`: /remuneracoes (categoria 7 = Deputados) por mês, desde 2026 (a API devolve vazio antes). Mesma regra de meses.
- `diárias`: /diarias por deputado (nome civil) e ano; só o ano corrente é relido todo dia (o passado, na releitura completa).
- `contratos e atas`: /contratos-e-convenios/contratos e /atas-de-registro-de-preco lidos inteiros (poucas páginas de 100), gravados por ano de início.
- `regras da CEAP`: /legislacoes, a Resolução 1.531/2015 (CEAP, a verba) e os decretos de diárias, só links.
"""

import re

from coleta.estaduais.go import comum
from coleta.estaduais.go.comum import API, UF
from coleta.estaduais.go.legislativo import com_deputados, conferir_campos
from nucleo import normalizar

POR_PAGINA_ORGAO = 100

COMPONENTES_REMUNERACAO = {"vencimento": "Vencimento", "indenizacoes": "Indenizações", "auxilios": "Auxílios",
                           "vantagens_pessoais": "Vantagens pessoais", "vantagens_eventuais": "Vantagens eventuais",
                           "abono_permanencia": "Abono de permanência", "diferencas": "Diferenças", "ferias": "Férias",
                           "decimo_terceiro": "13º salário"}
DESCONTOS_REMUNERACAO = {"desconto_obrigatorios": "Descontos obrigatórios", "desconto_diversos": "Descontos diversos"}


# ---------------------------------------------------------------- verbas

def itens_verba(registros: list[dict], ids: set, ano: int, mes: int) -> list[dict]:
    itens = []
    for r in registros:
        dep = str((r.get("deputado") or {}).get("id"))
        if dep not in ids:
            continue
        itens.append({"idDeputado": dep, "mes": mes, "categoria": comum.CATEGORIA_VERBA, "fornecedor": None, "cnpj": None,
                      "valor": normalizar.valor_br(r.get("valor_indenizado")), "apresentado": normalizar.valor_br(r.get("valor_apresentado")),
                      "fonte": comum.VERBA_FONTE.format(id=dep, ano=ano, mes=mes)})
    return itens


def _anteriores(c, tipo: str, ano: int, ler: list[int], item) -> list[dict]:
    """Itens já gravados de meses que esta volta não relê."""
    gravados = comum.por_ordem(d for d in c.armazem.ler(c.CHAVE, "despesa", ano) if d["tipo"] == tipo)
    return [item(d) for d in gravados if d.get("mes") not in ler]


def verbas(c) -> None:
    deputados = com_deputados(c, "verbas")
    if deputados is None:
        return
    ids = {d["id"] for d in deputados}
    for ano in range(comum.PRIMEIRO_ANO, c.hoje.year + 1):
        if comum.encerrado(c, "verbas", ano):
            continue
        ler = comum.meses_a_ler(c, "verba", ano)
        itens = _anteriores(c, "verba", ano, ler, comum.item_verba)
        for m in ler:
            itens += itens_verba(comum.paginar(c, "verbas_indenizatorias", ano=ano, mes=m), ids, ano, m)
        itens.sort(key=lambda i: (i["mes"], i["idDeputado"]))
        if itens:
            comum.trocar_despesas(c, ano, "verba", comum.verbas(itens, ano))
            c.gravar([comum.coleta_arquivo("verbas", ano, c.hoje)])
        print(f"GO: verbas {ano}: {len(itens)} lançamentos ({len(ler)} meses lidos)")


# ---------------------------------------------------------------- remuneração

def item_remuneracao(r: dict, dep: str, ano: int, mes: int) -> dict:
    componentes = {rotulo: comum.float_ou_zero(r.get(k)) for k, rotulo in COMPONENTES_REMUNERACAO.items() if comum.float_ou_zero(r.get(k))}
    descontos = {rotulo: comum.float_ou_zero(r.get(k)) for k, rotulo in DESCONTOS_REMUNERACAO.items() if comum.float_ou_zero(r.get(k))}
    bruto = round(sum(componentes.values()), 2)
    status = (r.get("status") or "").strip()
    return {"idDeputado": dep, "mes": mes, "bruto": bruto or None, "liquido": normalizar.valor_br(r.get("remuneracao_liquida")),
            "componentes": componentes, "descontos": descontos, "status": None if status in ("", "-") else status,
            "fonte": comum.REMUNERACAO_FONTE.format(ano=ano, mes=mes, matricula=r.get("matricula"))}


def remuneracao(c) -> None:
    deputados = com_deputados(c, "remuneração")
    if deputados is None:
        return
    sem_par = set()
    for ano in range(comum.ANO_INICIAL_REMUNERACAO, c.hoje.year + 1):
        if comum.encerrado(c, "remuneracao", ano):
            continue
        ler = comum.meses_a_ler(c, "remuneracao", ano)
        itens = _anteriores(c, "remuneracao", ano, ler, comum.item_remuneracao_gravado)
        for mes in ler:
            regs = comum.paginar(c, "remuneracoes", ano=ano, mes=mes, categoria=7)
            ligacao = c.ligar(sorted({r["nome"] for r in regs}), deputados, uf=UF)
            for r in regs:
                if r["nome"] in ligacao:
                    itens.append(item_remuneracao(r, ligacao[r["nome"]], ano, mes))
                else:
                    sem_par.add(r["nome"])
        itens.sort(key=lambda i: (i["mes"], i["idDeputado"]))
        if itens:
            comum.trocar_despesas(c, ano, "remuneracao", comum.remuneracoes(itens, ano))
            c.gravar([comum.coleta_arquivo("remuneracao", ano, c.hoje)])
        print(f"GO: remuneração {ano}: {len(itens)} lançamentos ({len(ler)} meses lidos)")
    if sem_par:
        c.avisar(f"GO: remuneração sem deputado em exercício ({len(sem_par)}): {sorted(sem_par)[:12]}")


# ---------------------------------------------------------------- diárias

def itens_diarias(c, registros: list[dict], deputado: dict) -> list[dict]:
    """Diárias de `deputado`: a API filtra o favorecido por trecho do nome e traz também assessores, então vale só o beneficiário ligado a ele e com cargo de deputado."""
    ligados = c.ligar(sorted({r["beneficiario"] for r in registros if r.get("beneficiario")}), [deputado], uf=UF)
    itens = []
    for r in registros:
        if ligados.get(r.get("beneficiario")) != deputado["id"] or "DEPUTADO" not in (r.get("cargo") or "").upper():
            continue
        itens.append({"idDeputado": deputado["id"], "data": r.get("data_inicio"), "dataFim": r.get("data_fim"), "destino": r.get("trecho"),
                      "motivo": " ".join((r.get("motivo") or "").split()) or None, "valor": normalizar.valor_br(r.get("total")),
                      "fonte": comum.DIARIA_FONTE.format(id=r.get("id"))})
    return itens


def diarias(c) -> None:
    deputados = com_deputados(c, "diárias")
    if deputados is None:
        return
    com_nome = [d for d in deputados if d.get("nomeCivil")]
    for ano in range(comum.PRIMEIRO_ANO, c.hoje.year + 1):
        # a consulta é por deputado e ano inteiro (uma volta por todos): só o ano corrente é relido
        if comum.pular_ano(c, "diarias", ano):
            continue
        itens = []
        for d in com_nome:
            itens += itens_diarias(c, comum.paginar(c, "diarias", ano=ano, favorecido=d["nomeCivil"].upper()), d)
        itens.sort(key=lambda i: (i["data"] or "", i["idDeputado"]))
        comum.trocar_despesas(c, ano, "diaria", comum.diarias(itens, ano))
        c.gravar([comum.coleta_arquivo("diarias", ano, c.hoje)])
        print(f"GO: diárias {ano}: {len(itens)} lançamentos")


# ---------------------------------------------------------------- contratos e atas do órgão, regras da CEAP

def vigencia(inicio, fim) -> tuple[str | None, str | None]:
    """A API às vezes troca início e fim (contrato 662: início 2027, fim 2026): vale a menor como início."""
    datas = sorted(d for d in (normalizar.data_iso(inicio), normalizar.data_iso(fim)) if d)
    return (datas[0], datas[-1]) if datas else (None, None)


def itens_contratos(linhas: list[dict]) -> dict:
    itens = {}
    for c in linhas:
        if not c.get("id"):
            continue
        inicio, fim = vigencia(c.get("data_inicio"), c.get("data_fim"))
        iid, item = comum.item_orgao(
            "contrato", c["id"], fornecedor_nome=c.get("nome_favorecido"), documento=c.get("cpf_cnpj"), valor=c.get("valor_empenhado"),
            objeto=c.get("descricao"), inicio=inicio, fim=fim, numero=comum.compactar(c.get("numero")), fonte=comum.ORGAO_PAGINA,
            valorPago=c.get("valor_pago"), processo=c.get("numero_processo"), especie=comum.compactar(c.get("tipo_contrato")),
            licitacao=comum.compactar((c.get("licitacao") or {}).get("identificador")),
            arquivos=[{"nome": "Contrato (PDF)", "url": c.get("url")}] + [{"nome": "Termo aditivo", "url": a.get("url_aditivo")} for a in c.get("aditivo") or []])
        itens[iid] = item
    return itens


def itens_atas(linhas: list[dict]) -> dict:
    """Atas de registro de preço: sem CNPJ nem valor na fonte; o ano e o mês da ata viram a data de início (dia 1)."""
    itens = {}
    for a in linhas:
        if not a.get("id"):
            continue
        ano, mes = str(a.get("ano") or ""), str(a.get("mes") or "")
        inicio = f"{int(ano):04d}-{int(mes):02d}-01" if ano.isdigit() and mes.isdigit() and 1 <= int(mes) <= 12 else None
        iid, item = comum.item_orgao(
            "ata_registro", a["id"], fornecedor_nome=(a.get("fornecedor") or {}).get("nome"), objeto=a.get("objeto"), inicio=inicio,
            numero=comum.compactar(a.get("numero")), fonte=comum.ATAS_PAGINA, carona=bool(a.get("carona")),
            licitacao=comum.compactar((a.get("licitacao") or {}).get("identificador")), arquivos=[{"nome": "Ata (PDF)", "url": a.get("url_ata")}])
        itens[iid] = item
    return itens


def orgao(c) -> None:
    """Contratos e atas lidos inteiros e gravados por ano de início."""
    itens = itens_contratos(comum.paginar(c, "contratos-e-convenios/contratos", por_pagina=POR_PAGINA_ORGAO))
    itens |= itens_atas(comum.paginar(c, "contratos-e-convenios/atas-de-registro-de-preco", por_pagina=POR_PAGINA_ORGAO))
    if not itens:
        raise RuntimeError("contratos e atas vazios; mantém os arquivos anteriores")
    por_ano: dict[int, list] = {}
    for item in itens.values():
        if item["inicio"] and int(item["inicio"][:4]) >= comum.PRIMEIRO_ANO:
            por_ano.setdefault(int(item["inicio"][:4]), []).append(item)
    for ano, do_ano in por_ano.items():
        c.substituir("contrato", ano, [comum.contrato(i, ano) for i in do_ano])
        c.gravar([comum.coleta_arquivo("orgao", ano, c.hoje)])
    print(f"GO: contratos e atas do órgão {sum(len(x) for x in por_ano.values())} em {len(por_ano)} anos")


def regras_da_ceap(legislacoes: dict) -> dict | None:
    """Resolução da CEAP (a verba) e decretos de diárias da lista de legislações; o texto consolidado da CEAP vem primeiro."""
    docs = {}
    for grupo in legislacoes.get("legislacoes") or []:
        for lei in grupo.get("leis") or []:
            desc = comum.compactar(lei.get("descricao")) or ""
            if lei.get("get_arquivo_view_url") and re.search(r"Cota para o Exerc\S+cio da Atividade Parlamentar|di\S+rias", desc, re.I):
                anos = re.findall(r"(?:19|20)\d\d", desc.split(" - ")[0].split(". ")[0])
                docs[lei["id"]] = {"titulo": desc, "url": lei["get_arquivo_view_url"], "ano": int(anos[0]) if anos else None,
                                   "consolidado": grupo.get("tipo") == "Atos Normativos Consolidados", "atualizadoEm": lei.get("ultima_atualizacao")}
    ceap = sorted((d for d in docs.values() if re.search(r"Cota para o Exerc", d["titulo"], re.I)), key=lambda d: (not d["consolidado"], -(d["ano"] or 0)))
    if not ceap:
        return None
    return {"url": ceap[0]["url"], "ano": ceap[0]["ano"], "titulo": ceap[0]["titulo"], "fonte": comum.LEGISLACOES_API,
            "documentos": sorted(docs.values(), key=lambda d: (d["ano"] or 0, d["titulo"]))}


def regras(c) -> None:
    regra = regras_da_ceap(comum.pegar_json(c, "legislacoes"))
    if not regra:
        raise RuntimeError("resolução da CEAP não achada nas legislações; mantém o arquivo anterior")
    c.substituir("regra_ressarcimento", None, [comum.regra(regra)])


def etapas(c) -> list:
    return [("verbas", lambda: verbas(c)), ("remuneração", lambda: remuneracao(c)), ("diárias", lambda: diarias(c)),
            ("contratos e atas", lambda: orgao(c)), ("regras da CEAP", lambda: regras(c))]


# ---------------------------------------------------------------- contratos da API

def _ultimo_mes_publicado(caminho: str, **params) -> list:
    from coleta.estaduais.go import Coletor

    c = Coletor()
    ano, mes = c.hoje.year, c.hoje.month - 1
    for _ in range(12):
        if mes < 1:
            ano, mes = ano - 1, 12
        registros = comum.pegar_json(c, caminho, ano=ano, mes=mes, **params)
        if registros:
            return registros[:2]
        mes -= 1
    return []


CONTRATOS_GASTOS = [
    {"nome": "estadual_go_verbas", "fonte": f"{API}/verbas_indenizatorias", "html": conferir_campos("ano", "mes", "valor_indenizado", "valor_apresentado", "deputado"),
     "buscar": lambda ctx: _ultimo_mes_publicado("verbas_indenizatorias")},
    {"nome": "estadual_go_remuneracao", "fonte": f"{API}/remuneracoes", "html": conferir_campos("nome", "matricula", "vencimento", "remuneracao_liquida", "status"),
     "buscar": lambda ctx: _ultimo_mes_publicado("remuneracoes", categoria=7)},
    {"nome": "estadual_go_diarias", "fonte": f"{API}/diarias", "html": conferir_campos("id", "beneficiario", "cargo", "trecho", "data_inicio", "total"),
     "buscar": lambda ctx: _ultimo_mes_publicado("diarias")},
]
