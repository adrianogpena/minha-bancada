"""Gastos da Assembleia de Mato Grosso (ALMT): remuneração, diárias, gabinete, contratos e atas de registro de preço do órgão e regras das diárias.

Porte de `scripts/coletar_estadual_mt.py`. Fonte: a API JSON do Portal da Transparência da ALMT (Elotech), lida pelo adaptador `coleta.adaptadores.eloweb`
(host só responde a IP do Brasil: `brasil: true` no registro de fontes). Sem dado: verbas (/servidores/verbas/{evento}/{mês}) e emendas parlamentares
(/emendas-parlamentares) respondem lista vazia; a tela /cotas-parlamentares não chama nenhuma API de dados.

Etapas (cada uma falha sozinha; a base grava o estado depois de cada uma). Todas leem os deputados gravados pela etapa `deputados`:

- `remuneração`: /servidores/{matrícula} de cada deputado, `dadosFinanceiros` do ano. Cada ano ainda aberto é relido por inteiro; ano anterior ao passado já lido não.
- `diárias`: /diarias do ano; só as linhas cujo nome é o de um deputado (as de assessores "solicitado: gab deputado" ficam de fora). Mesma regra de anos.
- `gabinete`: /servidores?lotacao=GAB, ativos lotados em "GAB DEP <nome>", ligados ao deputado pelo texto da lotação; id `srv_` da matrícula. Troca a lista toda.
- `contratos do órgão`: /contratos (tipoAto 2 = ata) por ano desde 2023; PDFs em /contratos/arquivos e /files/arquivo/{id} (só o link). /contratos/ultimas-atualizacoes
  diz se o ano corrente mudou: sem mudança e fora da completa o ano corrente não é relido; o ano passado é sempre relido; anos mais velhos já lidos, nunca. Os
  links de arquivo já guardados não são buscados de novo.
- `regras das diárias`: /publicacoes, grupo "Legislações de Diárias" (resolução e tabela, só links).
- `concluir`: fecha a leitura completa (`marcar_completa`) se nenhuma etapa avisou falha.
"""

import re

from coleta.adaptadores import eloweb
from coleta.base import PrazoEsgotado
from coleta.estaduais.mt import comum
from coleta.estaduais.mt.comum import CONTRATOS_PAGINA, DIARIAS_PAGINA, PUBLICACOES_PAGINA, SERVIDORES_PAGINA, UF, compactar, titulo
from coleta.estaduais.mt.legislativo import LOTACAO_DEPUTADO, deputados_ativos, nome_do_gabinete
from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.esquemas import Despesa

GRUPO_DIARIAS = r"legislac\w* de diarias"


# ---------------------------------------------------------------- remuneração e diárias

def itens_remuneracao(detalhe: dict, id_deputado: str, ano: int) -> list[dict]:
    itens = []
    for f in detalhe.get("dadosFinanceiros") or []:
        if f.get("anoCompetencia") != ano:
            continue
        bruto, descontos = f.get("vencimentos"), f.get("descontos")
        itens.append({"idDeputado": id_deputado, "mes": normalizar.mes_numero(f["mesCompetencia"]), "bruto": bruto,
                      "liquido": round(bruto - descontos, 2) if bruto is not None and descontos is not None else None,
                      "componentes": {"salarioBase": f.get("salarioBase"), "outrosProventos": f.get("outrosProventos"), "descontos": descontos},
                      "folha": f.get("descricaoTipoFolha"), "fonte": SERVIDORES_PAGINA})
    return sorted(itens, key=lambda i: (i["mes"], i["folha"] or ""))


def itens_diarias(c, registros: list[dict], deputados: list[dict]) -> list[dict]:
    ligados = c.ligar(sorted({r["nome"] for r in registros if r.get("nome")}), deputados, uf=UF)
    itens = []
    for r in registros:
        if r.get("nome") not in ligados:
            continue
        itens.append({"idDeputado": ligados[r["nome"]], "data": normalizar.data_iso(r.get("dataSaida")), "dataFim": normalizar.data_iso(r.get("dataRetorno")),
                      "destino": r.get("destino"), "motivo": " ".join((r.get("motivo") or "").split()) or None, "valor": r.get("valorDiarias"),
                      "passagem": r.get("valorPassagem"), "quantidade": r.get("quantidadeDiarias"), "anulado": r.get("valorAnulado"),
                      "situacao": r.get("situacaoCancelamento"), "empenho": r.get("displayEmpenho"), "fonte": DIARIAS_PAGINA})
    return sorted(itens, key=lambda i: (i["data"] or "", i["idDeputado"]))


def _trocar_despesas(c, ano: int, tipo: str, novas: list[Despesa]) -> None:
    """Troca as despesas `tipo` do ano e mantém as dos outros tipos, que dividem o arquivo."""
    mantidas = [Despesa.model_validate(d) for d in c.armazem.ler(c.CHAVE, "despesa", ano) if d["tipo"] != tipo]
    c.substituir("despesa", ano, mantidas + novas)
    c.contagem["despesa"] -= len(mantidas)


def _com_deputados(c, rotulo: str) -> list[dict] | None:
    deputados = comum.deputados(c)
    if not deputados:
        c.avisar(f"MT: {rotulo}: sem deputados gravados (etapa deputados)")
        return None
    return deputados


def remuneracao(c) -> None:
    deputados = _com_deputados(c, "remuneração")
    if deputados is None:
        return
    for ano in range(comum.PRIMEIRO_ANO, c.hoje.year + 1):
        if comum.encerrado(c, ("remuneracao",), ano):
            continue
        itens = []
        for d in deputados:
            itens += itens_remuneracao(eloweb.consulta(c, f"/servidores/{d['id']}", ano, ignorar_404=True), d["id"], ano)
        _trocar_despesas(c, ano, "remuneracao", comum.remuneracoes(itens, ano))
        c.gravar([comum.coleta_arquivo("remuneracao", ano, c.hoje)])
        print(f"MT: {ano}: remuneração {len(itens)} folhas")


def diarias(c) -> None:
    deputados = _com_deputados(c, "diárias")
    if deputados is None:
        return
    for ano in range(comum.PRIMEIRO_ANO, c.hoje.year + 1):
        if comum.encerrado(c, ("diarias",), ano):
            continue
        itens = itens_diarias(c, eloweb.diarias(c, ano), deputados)
        _trocar_despesas(c, ano, "diaria", comum.diarias(itens, ano))
        c.gravar([comum.coleta_arquivo("diarias", ano, c.hoje)])
        print(f"MT: {ano}: diárias {len(itens)} registros")


# ---------------------------------------------------------------- gabinete

def servidores_do_gabinete(c, registros: list[dict], deputados: list[dict]) -> list[dict]:
    """Servidores ativos lotados em "GAB DEP <nome>". O filtro `lotacao=GAB` do portal casa por trecho (traz gabinete de presidência e
    unidades) e `situacao` não filtra: ficam só os ativos cuja lotação liga a um único deputado. Sem valores nem datas; o id sai da matrícula
    que a fonte publica."""
    gabinete = {}
    for r in registros:
        lotacao = r.get("descricaoLotacao") or ""
        if LOTACAO_DEPUTADO.match(lotacao) and nome_do_gabinete(lotacao):
            gabinete[lotacao] = nome_do_gabinete(lotacao)
    ligados = c.ligar(sorted(set(gabinete.values())), deputados, uf=UF)
    itens = {}
    for r in registros:
        id_dep = ligados.get(gabinete.get(r.get("descricaoLotacao") or ""))
        if not id_dep or not r.get("matricula") or not r.get("nome") or (r.get("situacao") or "").upper() != "ATIVO":
            continue
        iid = ids_.gerar_id("srv", comum.FONTE_ID, r["matricula"])
        itens[iid] = {"id": iid, "idDeputado": id_dep, "matricula": r["matricula"], "nome": titulo(r["nome"]),
                      "cargo": compactar(r.get("descricaoCargo")), "simbolo": compactar(r.get("faixa"))}
    return sorted(itens.values(), key=comum.ordem_gabinete)


def gabinete(c) -> None:
    deputados = _com_deputados(c, "gabinete")
    if deputados is None:
        return
    itens = servidores_do_gabinete(c, eloweb.servidores(c, c.hoje.year, lotacao="GAB"), deputados)
    if not itens:
        raise RuntimeError("nenhum servidor ligado a gabinete de deputado; mantém o arquivo anterior")
    c.substituir("servidor", None, [comum.servidor(i) for i in itens])
    c.gravar([comum.coleta_arquivo("gabinete", None, c.hoje)])
    print(f"MT: gabinetes {len(itens)} servidores de {len({i['idDeputado'] for i in itens})} deputados")


# ---------------------------------------------------------------- contratos e atas de registro de preço do órgão

def tipo_do_ato(registro: dict) -> str:
    return "ata_registro" if registro.get("tipoAto") == 2 or "registro" in normalizar.sem_acento(registro.get("descricaoTipoAto") or "") else "contrato"


def id_fonte_contrato(registro: dict, ano: int) -> str:
    return f"{ano}|{registro['contrato']}"


def chave_do_contrato(registro: dict, ano: int) -> str:
    """`id_fonte` do registro novo: contrato e ata podem ter o mesmo número, então o tipo entra na chave."""
    return f"{tipo_do_ato(registro)}|{id_fonte_contrato(registro, ano)}"


def arquivos_do_contrato(lista: list[dict], ano: int) -> list[dict]:
    return [{"url": eloweb.link_arquivo(a["idArquivo"], ano), "nome": compactar(a.get("nomeArquivo")), "data": normalizar.data_iso(a.get("dataPublicacao"))}
            for a in lista or [] if a.get("idArquivo") is not None]


def itens_contratos(registros: list[dict], ano: int, arquivos: dict | None = None) -> list[dict]:
    """Contratos e atas de registro do ano (`descricaoTipoAto`; `tipoAto=2` são as atas), no formato do `orgao_<ano>.json` antigo.
    `arquivos`: {chave_do_contrato: [links]} já lidos. Valor contratado como a fonte publica; CPF de contratado não é gravado."""
    itens = []
    for r in sorted(registros, key=lambda x: str(x.get("contrato"))):
        if r.get("contrato") in (None, "") or not compactar(r.get("nome")):
            continue
        tipo, nome = tipo_do_ato(r), compactar(r["nome"])
        doc = normalizar.documento(r.get("cnpjCpf")) if r.get("cnpjCpf") else None
        itens.append({"tipo": tipo, "idFonte": id_fonte_contrato(r, ano), "numero": compactar(r.get("displayContrato")), "fornecedor": nome,
                      "nomeChave": normalizar.nome_chave(nome), "cnpj": doc[1] if doc and doc[0] == "cnpj" else None, "objeto": compactar(r.get("objeto")),
                      "inicio": normalizar.data_iso(r.get("inicioVigencia")), "fim": normalizar.data_iso(r.get("terminoVigencia")),
                      "valor": normalizar.valor_br(r.get("valorContratado")), "arquivos": [a for a in (arquivos or {}).get(chave_do_contrato(r, ano), ()) if a.get("url")],
                      "fonte": CONTRATOS_PAGINA, "modalidade": compactar(r.get("descricaoTipoLicitacao")), "numeroModalidade": compactar(r.get("displayLicitacao")),
                      "situacao": compactar(r.get("situacao")), "valorAditivo": r.get("valorAditivo"), "protocolo": None, "diretoria": None})
    return itens


def ultima_atualizacao(c, ano: int) -> str | None:
    """`ultimoAcesso` do módulo de contratos (10); muda quando algo do portal de contratos foi alterado."""
    r = eloweb.consulta(c, "/contratos/ultimas-atualizacoes", ano)
    return next((m.get("ultimoAcesso") for m in r if str(m.get("modulo")) == "10"), None) if isinstance(r, list) else None


def contratos_do_ano(c, ano: int, atualizacao: str | None) -> None:
    if comum.encerrado(c, ("orgao",), ano):
        return
    anterior = comum.coleta_lida(c, "orgao", ano) or {}
    existentes = list(c.armazem.ler(c.CHAVE, "contrato", ano))
    if existentes and anterior and not c.completa and atualizacao and anterior.get("atualizacao") == atualizacao:
        return
    registros = eloweb.contratos(c, ano)
    if not registros and existentes:
        raise RuntimeError(f"/contratos devolveu lista vazia para {ano}; mantém o arquivo anterior")
    antigos = {r["id_fonte"]: (r.get("detalhes") or {})["arquivos"] for r in existentes if (r.get("detalhes") or {}).get("arquivos")}
    arquivos = dict(antigos)
    falhas = 0
    for r in registros:
        chave = chave_do_contrato(r, ano) if r.get("contrato") not in (None, "") else None
        if chave is None or chave in antigos:
            continue
        try:
            achados = arquivos_do_contrato(eloweb.arquivos_do_contrato(c, ano, r["contrato"], tipo_do_ato(r)), ano)
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            falhas += 1
            c.avisar(f"MT: arquivos do contrato {id_fonte_contrato(r, ano)}: {e}")
            continue
        if achados:
            arquivos[chave] = achados
    itens = itens_contratos(registros, ano, arquivos)
    c.substituir("contrato", ano, [comum.contrato(i, ano) for i in itens])
    completa_em = c.hoje if c.completa else anterior.get("completa_em")
    c.gravar([comum.coleta_arquivo("orgao", ano, c.hoje, completa_em, atualizacao)])
    n_atas = sum(i["tipo"] == "ata_registro" for i in itens)
    print(f"MT: {ano} contratos {len(itens) - n_atas} e atas de registro {n_atas} do órgão ({falhas} sem link de arquivo)")


def contratos(c) -> None:
    atualizacao = ultima_atualizacao(c, c.hoje.year)
    for ano in range(comum.PRIMEIRO_ANO, c.hoje.year + 1):
        try:
            contratos_do_ano(c, ano, atualizacao if ano == c.hoje.year else None)
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            c.avisar(f"MT: contratos {ano}: {e}")


# ---------------------------------------------------------------- regras das diárias (publicações)

def grupos_por_nome(no, padrao: str) -> list[dict]:
    """Grupos da árvore de /publicacoes (dict com `valor`) cujo nome, sem acento e em minúsculas, casa com `padrao`. Procura pelo nome, não pelo id."""
    achados = []
    if isinstance(no, dict):
        if isinstance(no.get("valor"), str) and re.search(padrao, normalizar.sem_acento(no["valor"])):
            achados.append(no)
        for v in no.values():
            achados += grupos_por_nome(v, padrao)
    elif isinstance(no, list):
        for v in no:
            achados += grupos_por_nome(v, padrao)
    return achados


def arquivos_do_grupo(no) -> list[dict]:
    """Arquivos (dict com `idArquivo`) em qualquer nível abaixo do grupo."""
    if isinstance(no, dict):
        achados = [no] if no.get("idArquivo") is not None else []
        for v in no.values():
            achados += arquivos_do_grupo(v)
        return achados
    return [a for v in no for a in arquivos_do_grupo(v)] if isinstance(no, list) else []


def regras_das_diarias(publicacoes, ano: int) -> dict | None:
    """Resolução e tabela das diárias (grupo "Legislações de Diárias") como links; a resolução vem primeiro. None se o grupo sumir."""
    docs = {}
    for g in grupos_por_nome(publicacoes, GRUPO_DIARIAS):
        for a in arquivos_do_grupo(g):
            docs[a["idArquivo"]] = {"titulo": compactar(a.get("nomeArquivo")), "url": eloweb.link_arquivo(a["idArquivo"], ano),
                                    "ano": int(str(a.get("dataArquivo") or "0000")[:4]) or None, "atualizadoEm": normalizar.data_iso(a.get("dataArquivo"))}
    if not docs:
        return None
    lista = sorted(docs.values(), key=lambda d: (not re.search(r"resolu", normalizar.sem_acento(d["titulo"] or "")), -(d["ano"] or 0), d["titulo"] or ""))
    return {"url": lista[0]["url"], "ano": lista[0]["ano"], "titulo": lista[0]["titulo"], "fonte": PUBLICACOES_PAGINA, "documentos": lista}


def regras(c) -> None:
    ano = c.hoje.year
    regra = regras_das_diarias(eloweb.consulta(c, "/publicacoes", ano, entidade=1, exercicio=ano), ano)
    if not regra:
        raise RuntimeError('grupo "Legislações de Diárias" não achado em /publicacoes; mantém o arquivo anterior')
    c.substituir("regra_ressarcimento", None, [comum.regra(regra)])
    print(f"MT: regras das diárias {len(regra['documentos'])} documentos")


def etapas(c) -> list:
    return [("remuneração", lambda: remuneracao(c)), ("diárias", lambda: diarias(c)), ("gabinete", lambda: gabinete(c)),
            ("contratos do órgão", lambda: contratos(c)), ("regras das diárias", lambda: regras(c))]


# ---------------------------------------------------------------- contratos das APIs

def _coletor_de_contrato():
    from coleta.estaduais.mt import Coletor

    return Coletor()


def _buscar_gabinete(ctx):
    c = _coletor_de_contrato()
    ano = c.hoje.year
    r = eloweb.consulta(c, "/servidores", ano, entidade=1, exercicio=ano, lotacao="GAB", size=eloweb.PAGINA)
    return {"content": [x for x in r["content"] if LOTACAO_DEPUTADO.match(x.get("descricaoLotacao") or "")][:3], "totalElements": r["totalElements"]}


def conferir_gabinete(registro):
    falhas = []
    if not registro["content"]:
        falhas.append("/servidores?lotacao=GAB sem lotação de deputado")
    for r in registro["content"]:
        falhas += comum.campos_vazios(r, ("matricula", "nome", "descricaoCargo", "descricaoLotacao", "situacao", "faixa"), "servidor de gabinete")
    return falhas, []


def _buscar_contratos(ctx):
    c = _coletor_de_contrato()
    ano = c.hoje.year
    r = eloweb.consulta(c, "/contratos", ano, entidade=1, exercicio=ano, size=eloweb.CONTRATOS_POR_PAGINA)
    atas = [x for x in r["content"] if tipo_do_ato(x) == "ata_registro"][:1]
    contratos_ = [x for x in r["content"] if tipo_do_ato(x) == "contrato"][:2]
    arquivos = eloweb.arquivos_do_contrato(c, ano, atas[0]["contrato"], "ata_registro") if atas else []
    return {"ano": ano, "content": contratos_ + atas, "totalElements": r["totalElements"], "arquivos": arquivos,
            "atualizacoes": eloweb.consulta(c, "/contratos/ultimas-atualizacoes", ano)}


def conferir_contratos(registro):
    falhas = []
    itens = itens_contratos(registro["content"], registro["ano"])
    if not itens:
        falhas.append("/contratos sem contrato nem ata no ano")
    if not any(i["tipo"] == "ata_registro" for i in itens):
        falhas.append("/contratos sem ata de registro de preço (descricaoTipoAto)")
    for r in registro["content"]:
        falhas += comum.campos_vazios(r, ("contrato", "nome", "inicioVigencia", "terminoVigencia", "valorContratado", "objeto", "descricaoTipoAto"), "contrato", vazios=(None, ""))
    if not arquivos_do_contrato(registro["arquivos"], registro["ano"]):
        falhas.append("/contratos/arquivos sem idArquivo")
    if not any(str(m.get("modulo")) == "10" for m in registro["atualizacoes"]):
        falhas.append("/contratos/ultimas-atualizacoes sem o módulo 10")
    return falhas, []


def _buscar_publicacoes(ctx):
    c = _coletor_de_contrato()
    ano = c.hoje.year
    p = eloweb.consulta(c, "/publicacoes", ano, entidade=1, exercicio=ano)
    return {"ano": ano, "grupos": grupos_por_nome(p, GRUPO_DIARIAS)[:1]}


def conferir_publicacoes(registro):
    if not regras_das_diarias(registro["grupos"], registro["ano"]):
        return ['/publicacoes sem o grupo "Legislações de Diárias" com arquivos'], []
    return [], []


def _buscar_remuneracao(ctx):
    c = _coletor_de_contrato()
    ano = c.hoje.year
    r = eloweb.consulta(c, "/servidores", ano, entidade=1, exercicio=ano, cargo="DEPUTADO", size=eloweb.PAGINA)
    matricula = deputados_ativos(r["content"])[0]["matricula"]
    d = eloweb.consulta(c, f"/servidores/{matricula}", ano)
    return {"matricula": matricula, "ano": ano, "dadosFinanceiros": (d.get("dadosFinanceiros") or [])[:3]}


def conferir_remuneracao(registro):
    falhas = []
    itens = itens_remuneracao({"dadosFinanceiros": registro["dadosFinanceiros"]}, str(registro["matricula"]), registro["ano"])
    if not itens:
        falhas.append("/servidores/{matrícula} sem dadosFinanceiros do ano")
    falhas += ["folha sem vencimentos ou descontos" for i in itens if i["bruto"] is None or i["liquido"] is None]
    return falhas, []


def _buscar_diarias(ctx):
    c = _coletor_de_contrato()
    ano = c.hoje.year
    r = eloweb.consulta(c, "/diarias", ano, entidade=1, exercicio=ano, dataInicial=f"{ano}-01-01", dataFinal=f"{ano}-12-31", size=3)
    return {"content": r["content"], "totalElements": r["totalElements"]}


def conferir_diarias(registro):
    falhas = []
    if not registro["content"]:
        falhas.append("/diarias sem registros no ano")
    for r in registro["content"]:
        falhas += comum.campos_vazios(r, ("nome", "dataSaida", "dataRetorno", "destino", "valorDiarias", "motivo"), "diária", vazios=(None, ""))
    return falhas, []


CONTRATOS_GASTOS = [
    {"nome": "estadual_mt_gabinete", "fonte": SERVIDORES_PAGINA, "buscar": _buscar_gabinete, "html": conferir_gabinete},
    {"nome": "estadual_mt_contratos", "fonte": CONTRATOS_PAGINA, "buscar": _buscar_contratos, "html": conferir_contratos},
    {"nome": "estadual_mt_publicacoes", "fonte": PUBLICACOES_PAGINA, "buscar": _buscar_publicacoes, "html": conferir_publicacoes},
    {"nome": "estadual_mt_remuneracao", "fonte": SERVIDORES_PAGINA, "buscar": _buscar_remuneracao, "html": conferir_remuneracao},
    {"nome": "estadual_mt_diarias", "fonte": DIARIAS_PAGINA, "buscar": _buscar_diarias, "html": conferir_diarias},
]
