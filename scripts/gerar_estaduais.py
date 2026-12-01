"""
Monta, a partir de dados/estaduais/<UF>/ (coletar_estaduais.py), os arquivos
que o site lê para deputados estaduais:

  site/dados/estadual/<UF>/<id>.json     votos e projetos de um deputado, mais (quando a coleta tem os
                                         arquivos) resumos de verba, remuneração, presença, diárias, emendas e gabinete
  site/dados/votacoes_estadual_<UF>.json lista das votações nominais da Assembleia
  site/dados/orgao/<UF>.json             contratos, atas e maiores fornecedores da Assembleia (despesa do órgão)
  site/dados/leis/<UF>.json              normas legais que a Assembleia publica sem autoria
  site/dados/pautas/<UF>.json            pautas e atas de sessões plenárias e de comissões
  site/dados/assembleias.json            índice das Assembleias com dados de órgão, normas ou pautas (página assembleia.html)

Devolve o mapa nome -> (UF, id), que o gerar_politicos usa para ligar a ficha
do TSE à página com votos e projetos. Não acessa a internet.
"""

import json
import re
from collections import defaultdict
from datetime import date, timedelta
from functools import partial
from pathlib import Path

import regras_categorias_despesa
import nucleo_fornecedores
from coleta_comum import data_plausivel, sem_acento

RAIZ = Path(__file__).resolve().parent.parent
BRUTO = RAIZ / "dados" / "estaduais"
SAIDA = RAIZ / "site" / "dados"

VOTOS = {"sim": "sim", "não": "nao", "nao": "nao", "abstenção": "abstencao", "abstencao": "abstencao",
         "obstrução": "obstrucao", "obstrucao": "obstrucao", "não votou": "ausente", "nao votou": "ausente"}


SITUACOES = json.loads((Path(__file__).with_name("situacoes_estaduais.json")).read_text(encoding="utf-8"))


def etapa_estadual(uf: str, situacao) -> str | None:
    """Etapa padrão da proposição (tabela situacoes_estaduais.json); situação fora da tabela ou UF sem tabela: None."""
    chave = sem_acento(situacao or "")
    if etapa := (SITUACOES.get(uf) or {}).get(chave):
        return etapa
    texto = re.sub(r"^(em )?\d{1,2}[/.]\d{1,2}[/.]\d{2,4}\s*-?\s*", "", chave.strip().lower())
    for padrao, etapa in SITUACOES["regras"].get(uf, []):
        if re.search(padrao, texto):
            return etapa
    return None


def ler(caminho: Path, padrao=None):
    if caminho.exists():
        return json.loads(caminho.read_text(encoding="utf-8"))
    return padrao


def salvar(caminho: Path, obj) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


INICIO_LEGISLATURA = 2023
TOP_FORNECEDORES = 10
UFS_LANCAMENTOS = {"CE", "MS"}   # UFs cuja verba mostra cada lançamento (empenho, descrição, nº e emissão do documento, comprovante)
ANO_LANCAMENTOS = 2026
CAMPOS_LANCAMENTO = ("mes", "categoria", "fornecedor", "cnpj", "valor", "documento", "emissao", "empenho", "descricao", "fonte")


def numero(x) -> float:
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else 0.0


def itens_por_deputado(pasta: Path, padrao: str) -> tuple:
    """{idDeputado: [(ano do arquivo, item)]} dos arquivos <padrao>[_<ano>].json; None no ano do arquivo sem ano."""
    saida, fonte = defaultdict(list), None
    for arq in sorted(pasta.glob(padrao)):
        m = re.search(r"_(\d{4})\.json$", arq.name)
        ano = int(m.group(1)) if m else None
        if ano is not None and ano < INICIO_LEGISLATURA:
            continue
        env = ler(arq, {})
        fonte = env.get("fonte") or fonte
        for it in env.get("itens", []):
            saida[str(it.get("idDeputado"))].append((ano, it))
    return saida, fonte


def arquivos_na_fonte(itens: list) -> dict:
    """{"arquivos": [caminho]} quando a fonte é uma página com lista de arquivos (RR): onde achar o documento dentro dela."""
    caminhos = sorted({it["arquivo"] for _, it in itens if it.get("arquivo")})
    return {"arquivos": caminhos} if caminhos else {}


def lancamentos_verba(itens: list) -> list:
    meus = [{k: it[k] for k in CAMPOS_LANCAMENTO if it.get(k) not in (None, "")} for _, it in itens]
    return sorted(meus, key=lambda x: (x.get("emissao") or "", numero(x.get("mes")), x.get("documento") or x.get("empenho") or ""), reverse=True)


def resumo_verba(itens: list, fonte, lancamentos: bool = False) -> dict:
    anos = {}
    for ano, it in itens:
        a = anos.setdefault(ano, {"total": 0.0, "meses": defaultdict(float), "categorias": defaultdict(float), "fornecedores": defaultdict(float)})
        v = numero(it.get("valor"))
        a["total"] += v
        a["meses"][it.get("mes")] += v
        a["categorias"][it.get("categoria")] += v
        if it.get("fornecedor"):
            a["fornecedores"][(it["fornecedor"], it.get("cnpj"))] += v
    out = []
    for ano in sorted(anos, key=lambda x: x or 0):
        a = anos[ano]
        forn = sorted(a["fornecedores"].items(), key=lambda kv: -kv[1])[:TOP_FORNECEDORES]
        extra = {"lancamentos": lancamentos_verba([x for x in itens if x[0] == ano])} if lancamentos and (ano or 0) >= ANO_LANCAMENTOS else {}
        out.append({**extra, "ano": ano, "total": round(a["total"], 2),
                    "meses": [{"mes": m, "total": round(t, 2)} for m, t in sorted(a["meses"].items(), key=lambda kv: str(kv[0]))],
                    "categorias": regras_categorias_despesa.agrupar(a["categorias"]),
                    "fornecedores": [{"fornecedor": f, "cnpj": c, "total": round(t, 2)} for (f, c), t in forn]})
    return {"fonte": fonte, "anos": out, **arquivos_na_fonte(itens)}


def resumo_remuneracao(itens: list, fonte) -> dict:
    ano, it = max(itens, key=lambda x: (x[0] or 0, numero_mes(x[1].get("mes"))))
    return {"fonte": it.get("fonte") or fonte, "ano": ano, "mes": it.get("mes"), "bruto": it.get("bruto"),
            "liquido": it.get("liquido"), "componentes": it.get("componentes")}


def numero_mes(m) -> int:
    try:
        return int(str(m).split("-")[-1])
    except ValueError:
        return 0


def resumo_diarias(itens: list, fonte) -> dict:
    anos = defaultdict(lambda: [0.0, 0])
    for ano, it in itens:
        a = anos[ano or int(str(it.get("data") or 0)[:4] or 0)]
        a[0] += numero(it.get("valor"))
        a[1] += 1
    return {"fonte": fonte, "anos": [{"ano": a, "total": round(t, 2), "quantidade": q} for a, (t, q) in sorted(anos.items())],
            **arquivos_na_fonte(itens)}


def resumo_emendas(itens: list, fonte) -> dict:
    anos = defaultdict(lambda: [0.0, 0.0, 0])
    for ano, it in itens:
        a = anos[it.get("ano") or ano]
        a[0] += numero(it.get("empenhado"))
        a[1] += numero(it.get("pago"))
        a[2] += 1
    return {"fonte": fonte, "anos": [{"ano": a, "empenhado": round(e, 2), "pago": round(p, 2), "quantidade": q} for a, (e, p, q) in sorted(anos.items())]}


def pagamentos_de_emendas(pasta: Path, emendas: dict) -> dict:
    """{idDeputado: [pagamento]} dos pagamentos_<ano>.json, ligados pelo `numero` da emenda (emendas: {idDeputado: [(ano, item)]}); do mais novo ao mais antigo."""
    dono = {it["numero"]: pid for pid, itens in emendas.items() for _, it in itens if it.get("numero")}
    saida = defaultdict(list)
    for arq in sorted(pasta.glob("pagamentos_[0-9]*.json")):
        for it in ler(arq, {}).get("itens", []):
            pid = dono.get(it.get("numero"))
            if pid:
                saida[pid].append({k: it.get(k) for k in ("data", "credor", "objeto", "valor", "empenho", "efetivado")})
    return {pid: sorted(v, key=lambda x: (x["data"] or "", x["empenho"] or ""), reverse=True) for pid, v in saida.items()}


def resumo_presenca(itens: list, fonte) -> dict:
    campos = ("periodo", "presente", "ausente", "licenca", "totalSessoes")
    return {"fonte": fonte, "periodos": sorted(({k: it.get(k) for k in campos} for _, it in itens), key=lambda x: str(x["periodo"]))}


def resumo_gabinete(itens: list, fonte, coletado_em=None) -> dict:
    """Foto do gabinete na última coleta: total, quantidade por símbolo de cargo e os servidores (nome e símbolo, sem valores)."""
    servidores = sorted(({"nome": it["nome"], "simbolo": it.get("simbolo")} for _, it in itens), key=lambda s: (s["simbolo"] or "", s["nome"]))
    simbolos = defaultdict(int)
    for s in servidores:
        simbolos[s["simbolo"]] += 1
    return {"fonte": fonte, "coletadoEm": coletado_em, "total": len(servidores),
            "simbolos": [{"simbolo": k, "quantidade": q} for k, q in sorted(simbolos.items(), key=lambda kv: kv[0] or "")], "servidores": servidores}


def resumos_novos(pasta: Path) -> dict:
    """{idDeputado: {bloco: resumo}} só com os arquivos que a coleta da UF tem."""
    verba = partial(resumo_verba, lancamentos=pasta.name in UFS_LANCAMENTOS)
    blocos = (("verba", "verbas_*.json", verba), ("remuneracao", "remuneracao_*.json", resumo_remuneracao),
              ("presenca", "presenca.json", resumo_presenca), ("diarias", "diarias_*.json", resumo_diarias),
              ("emendas", "emendas_*.json", resumo_emendas),
              ("gabinete", "gabinete.json", partial(resumo_gabinete, coletado_em=(ler(pasta / "gabinete.json", {}) or {}).get("coletadoEm"))))
    saida = defaultdict(dict)
    for nome, padrao, f in blocos:
        por_dep, fonte = itens_por_deputado(pasta, padrao)
        for pid, itens in por_dep.items():
            if itens:
                saida[pid][nome] = f(itens, fonte)
        if nome == "emendas":
            for pid, pagamentos in pagamentos_de_emendas(pasta, por_dep).items():
                saida[pid][nome]["pagamentos"] = pagamentos
    return saida


ROTULOS_PAUTA = {"ordem-do-dia": "Pauta da sessão", "atas": "Ata da sessão"}


def tipo_voto(v: str) -> str:
    return VOTOS.get((v or "").strip().lower(), "outro")


def gerar_governo(uf: str, pasta: Path, host: str) -> None:
    """site/dados/governo/<UF>.json: o que o governador enviou à Assembleia, do mais novo ao mais antigo."""
    itens = []
    for arq in sorted(pasta.glob("governo_[0-9]*.json")):
        for mid, m in ler(arq, {}).get("materias", {}).items():
            itens.append({"id": mid, "tipo": "VET" if re.search(r"veto", m["tipoDescricao"], re.I) else m["tipo"],
                          "tipoDescricao": m["tipoDescricao"], "numero": m["numero"], "ano": m["ano"], "dataApresentacao": m.get("dataApresentacao"),
                          "ementa": re.sub(r"\s+", " ", m["ementa"]).strip(), "situacao": m["situacao"], "linkTexto": m.get("linkTexto")})
    if not itens:
        return
    itens.sort(key=lambda x: (x["dataApresentacao"] or "", x["id"]), reverse=True)
    salvar(SAIDA / "governo" / f"{uf}.json", {"host": host, "materias": itens})


def regras_em_documentos(regras: dict | None) -> dict | None:
    """Regras da verba sempre como {ano, fonte, documentos: [{ano, titulo, url}]}; o PR grava um texto só ({ano, fonte, url})."""
    if not regras or "documentos" in regras:
        return regras
    doc = {"ano": regras.get("ano"), "titulo": regras.get("titulo") or "Texto da regra do ressarcimento", "url": regras.get("url")}
    return {"ano": regras.get("ano"), "fonte": regras.get("fonte"), "documentos": [doc] if doc["url"] else []}


def ler_licitacoes(pasta: Path) -> tuple[list, str | None]:
    """(licitações e contratações diretas da mais nova à mais antiga, página da fonte) de `licitacoes_<ano>.json`; o processo
    repetido entre anos vale o do arquivo mais novo. Não são contratos: ficam fora da lista de contratos e do ranking."""
    itens, fonte = {}, None
    for arq in sorted(pasta.glob("licitacoes_[0-9]*.json")):
        env = ler(arq, {})
        fonte = env.get("fonte") or fonte
        ano = int(arq.stem.rsplit("_", 1)[1])
        itens |= {iid: {"id": iid, "ano": ano, **i, "data": data_plausivel(i.get("data"))} for iid, i in env.get("itens", {}).items()}
    for i in itens.values():   # RR: o link de download gravado expira (500); vale a página da lista
        if "wpdf_download" in i["fonte"]:
            i["fonte"] = fonte
    return sorted(itens.values(), key=lambda i: (i["data"] or "", i["ano"], i["id"]), reverse=True), fonte


def numero_ano(texto) -> tuple[int, int] | None:
    """"00013/2026" -> (13, 2026)."""
    m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d{4})\s*", texto or "")
    return (int(m[1]), int(m[2])) if m else None


NAO_E_CONTRATO = re.compile(r"aditivo|apostil|rescis|distrato|ajuste")
NUMERO_NO_TITULO = re.compile(r"cont(?:ratos?)?(?![a-z])[\s_]*(?:n[^a-z0-9\s]?o?\.?[\s_]*)?0*(\d{1,3})[\s\-/._]*(20\d\d)")
PALAVRAS_COMUNS = {"ltda", "eireli", "comercio", "servicos", "industria", "empresa"}


def palavras_do_nome(texto) -> set:
    return {p for p in nucleo_fornecedores.nome_chave(texto or "").lower().split() if len(p) > 2 and p not in PALAVRAS_COMUNS}


def mesmo_contrato(uf: str, portal: dict, registro: dict) -> bool:
    """O registro do PNCP é o item do portal? SE: número e ano do título do PDF e uma palavra do fornecedor no título. RR: número e
    ano, e o mesmo processo (ou o PNCP repete o número do contrato no campo do processo). Na dúvida, não junta."""
    numero_pncp = numero_ano(registro.get("numero"))
    if not numero_pncp or portal["tipo"] != "contrato" or registro.get("tipoContrato") == "Empenho":
        return False
    if uf == "SE":
        titulo = portal.get("titulo") or ""
        simples = sem_acento(titulo).lower()
        m = None if NAO_E_CONTRATO.search(simples) else NUMERO_NO_TITULO.search(simples)
        return bool(m) and (int(m[1]), int(m[2])) == numero_pncp and bool(palavras_do_nome(registro.get("fornecedor")) & palavras_do_nome(titulo))
    return numero_ano(portal.get("numero")) == numero_pncp and numero_ano(registro.get("processo")) in (numero_pncp, numero_ano(portal.get("processo")))


CAMPOS_DO_PNCP = ("fornecedor", "nomeChave", "cnpj", "valor", "inicio", "fim", "objeto", "assinatura", "categoria", "tipoContrato")


def juntar_pncp(uf: str, itens: dict, registros: dict) -> None:
    """Junta em `itens` (do portal, sem fornecedor) os contratos do PNCP: o que é o mesmo contrato completa o item do portal (que
    guarda o id do PNCP em `pncp`); o resto entra como item próprio. Publicação repetida no PNCP (mesmo número, fornecedor, valor
    e assinatura) conta uma vez, a de menor número de controle."""
    unicos = {}
    for rid, r in sorted(registros.items(), key=lambda x: x[1]["idFonte"]):
        chave = (numero_ano(r.get("numero")) or r["idFonte"], r.get("cnpj") or r.get("nomeChave"), r.get("valor"), r.get("assinatura"))
        if chave in unicos:
            unicos[chave][1]["arquivos"] += r["arquivos"]
        else:
            unicos[chave] = (rid, {**r, "arquivos": list(r["arquivos"])})
    livres = sorted(itens, key=lambda i: (str(itens[i].get("idFonte")), i))
    for rid, r in unicos.values():
        par = next((i for i in livres if mesmo_contrato(uf, itens[i], r)), None)
        if par is None:
            itens[rid] = r
            continue
        livres.remove(par)
        portal = itens[par]
        itens[par] = {**portal, **{c: r.get(c) for c in CAMPOS_DO_PNCP}, "numero": portal.get("numero") or r.get("numero"), "pncp": rid,
                      "arquivos": r["arquivos"] + portal["arquivos"]}


def gerar_orgao(uf: str, pasta: Path) -> dict | None:
    """site/dados/orgao/<UF>.json: contratos e atas da Assembleia (despesa do órgão, não de deputado) e maiores fornecedores.

    Fornecedor liga a nucleo/fornecedores só por CNPJ (a ata de adesão traz; o contrato só o nome, então fica sem ligação).
    Valor de ata de registro é teto do registro de preços, não gasto: vai separado do valor contratado."""
    itens, fonte = {}, None
    for arq in sorted(pasta.glob("orgao_[0-9]*.json")):
        env = ler(arq, {})
        itens |= env.get("itens", {})
        fonte = env.get("fonte") or fonte
    complemento = {}
    for arq in sorted(pasta.glob("pncp_[0-9]*.json")):
        complemento |= ler(arq, {}).get("itens", {})
    juntar_pncp(uf, itens, complemento)
    regras = regras_em_documentos(ler(pasta / "regras_ressarcimento.json"))
    licitacoes, fonte_licitacoes = ler_licitacoes(pasta)
    if not itens and not regras and not licitacoes:
        return None
    for i in itens.values():   # arquivo de ano encerrado não é recoletado: o dado guardado também passa pelo filtro
        i.update({c: data_plausivel(i[c]) for c in ("inicio", "fim") if c in i})
        for a in i.get("arquivos") or []:   # RR: link de download gravado expira (500); até a coleta trocar, vale a página do item
            if "wpdf_download" in a["url"]:
                a["url"] = i["fonte"]
    nucleo = {f["id"] for f in ler(SAIDA / "nucleo" / "fornecedores.json", [])}
    grupos = {}
    for iid, i in itens.items():
        chave = i["cnpj"] or i["nomeChave"]
        if not chave:   # só os links do PDF (sem fornecedor): fica na lista, fora do ranking
            continue
        g = grupos.setdefault(chave, {"nome": i["fornecedor"], "cnpj": i["cnpj"], "contratos": 0, "valorContratado": 0.0, "atas": 0, "valorRegistrado": 0.0})
        if i["tipo"] == "ata_registro":
            g["atas"] += 1
            g["valorRegistrado"] += numero(i["valor"])
        else:
            g["contratos"] += 1
            g["valorContratado"] += numero(i["valor"])
        if i["cnpj"] and f"for_{i['cnpj'][:8]}" in nucleo:
            g["idFornecedor"] = f"for_{i['cnpj'][:8]}"
    ranking = sorted(({**g, "valorContratado": round(g["valorContratado"], 2), "valorRegistrado": round(g["valorRegistrado"], 2)} for g in grupos.values()),
                     key=lambda g: (-g["valorContratado"], -g["valorRegistrado"], g["nome"]))
    lista = sorted(({"id": iid, **i} for iid, i in itens.items()), key=lambda i: (i["inicio"] or "", i["id"]), reverse=True)
    salvar(SAIDA / "orgao" / f"{uf}.json", {"fonte": fonte, "regrasRessarcimento": regras, "fornecedores": ranking, "itens": lista,
                                              **({"complementoPncp": True} if complemento else {}),
                                              **({"fonteLicitacoes": fonte_licitacoes, "licitacoes": licitacoes} if licitacoes else {})})
    return {"contratos": sum(i["tipo"] == "contrato" for i in lista), "atas": sum(i["tipo"] != "contrato" for i in lista),
            "fornecedores": len(ranking), "regras": len((regras or {}).get("documentos") or []),
            **({"licitacoes": len(licitacoes)} if licitacoes else {})}


def gerar_leis(uf: str, pasta: Path) -> int:
    """site/dados/leis/<UF>.json: catálogo de normas legais que a Assembleia publica sem autoria (`leis_<ano>.json`), da mais nova à mais antiga."""
    normas, fonte = [], None
    for arq in sorted(pasta.glob("leis_[0-9]*.json")):
        env = ler(arq, {})
        fonte = env.get("fonte") or fonte
        normas += [{"id": nid, **n} for nid, n in env.get("normas", {}).items()]
    if not normas:
        return 0
    normas.sort(key=lambda n: (n["ano"] or 0, int(n["numero"]) if n["numero"].isdigit() else 0, n["id"]), reverse=True)
    salvar(SAIDA / "leis" / f"{uf}.json", {"fonte": fonte, "normas": normas})
    return len(normas)


# tipo gravado pelo coletor -> (espécie, âmbito); em SP o âmbito vem do campo `origem`
TIPOS_PAUTA = {"ordem-do-dia": ("pauta", "plenario"), "pauta": ("pauta", "plenario"), "atas": ("ata", "plenario"),
               "comissoes": ("pauta", "comissao"), "ccj": ("pauta", "comissao"),
               "ata-comissao": ("ata", "comissao"), "ata-comissao-temporaria": ("ata", "comissao")}
COMISSAO_DO_TIPO = {"ccj": "Comissão de Constituição e Justiça"}
CAMPOS_PROJETO_PAUTA = ("tipo", "numero", "ano", "autor", "ementa", "fonte")


def item_pauta(i: dict) -> dict:
    especie, ambito = TIPOS_PAUTA[i["tipo"]]
    arquivos = i.get("arquivos") or []
    saida = {"especie": especie, "ambito": i.get("origem") or ambito, "data": i.get("data"), "titulo": i.get("titulo"),
             "comissao": i.get("comissao") or COMISSAO_DO_TIPO.get(i["tipo"]), "hora": i.get("hora"), "situacao": i.get("situacao"),
             "prazoEmendas": i.get("prazoEmendas"), "fonte": i.get("fonte"), "arquivos": arquivos}
    if not arquivos:   # MS: a página da fonte só mostra o período atual, então os projetos listados são o conteúdo do item
        saida["projetos"] = [{k: p[k] for k in CAMPOS_PROJETO_PAUTA if p.get(k)} for p in i.get("processos") or []]
    return {k: v for k, v in saida.items() if v}


def gerar_pautas(uf: str, pasta: Path) -> int:
    """site/dados/pautas/<UF>.json: pautas e atas (plenário e comissões) dos `pautas_<ano>.json`, da mais nova à mais antiga."""
    itens, fonte = {}, None
    for arq in sorted(pasta.glob("pautas_[0-9]*.json")):
        env = ler(arq, {})
        fonte = env.get("fonte") or fonte
        itens |= env.get("itens", {})
    lista = [item_pauta(i) for _, i in sorted(itens.items()) if i["tipo"] in TIPOS_PAUTA]
    if not lista:
        return 0
    lista.sort(key=lambda i: i.get("data") or i.get("prazoEmendas") or "", reverse=True)
    salvar(SAIDA / "pautas" / f"{uf}.json", {"fonte": fonte, "itens": lista})
    return len(lista)


DIAS_NA_PAUTA = 7   # pauta até esta idade (contada da coleta) ou futura vai para a proposição; a tela filtra de novo pela data de quem lê
FASES_PAUTA = {1: "ordem do dia", 2: "expediente"}


def projetos_na_pauta(pasta: Path) -> dict:
    """{(tipo, número, ano): [{data, sessao, [fase], fonte}]} das pautas recentes com `processos` (RN: da API; PR: lidos dos PDFs; SP e RJ: dos documentos HTML),
    da mais nova à mais antiga. A ligação com a proposição é só por tipo, número e ano."""
    achados = defaultdict(dict)
    for arq in sorted(pasta.glob("pautas_[0-9]*.json")):
        env = ler(arq, {})
        if not env.get("coletadoEm"):
            continue
        corte = (date.fromisoformat(env["coletadoEm"][:10]) - timedelta(days=DIAS_NA_PAUTA)).isoformat()
        for _, i in sorted(env.get("itens", {}).items()):
            if not i.get("data") or i["data"] < corte:
                continue
            comissao = i.get("comissao") or COMISSAO_DO_TIPO.get(i["tipo"])
            sessao = " · ".join(x for x in (comissao, i.get("titulo")) if x)
            for p in i.get("processos") or []:
                if not (p.get("tipo") and p.get("numero") and p.get("ano")):
                    continue
                fase = p.get("fase") if isinstance(p.get("fase"), str) else FASES_PAUTA.get(p.get("fase"))
                if not fase and i["tipo"] == "ordem-do-dia" and i.get("origem") != "comissao":
                    fase = "ordem do dia"
                entrada = {"data": i["data"], "sessao": sessao, **({"fase": fase} if fase else {}), "fonte": p.get("url") or i.get("fonte")}
                achados[(p["tipo"], str(p["numero"]), str(p["ano"]))].setdefault((i["data"], sessao, fase or ""), entrada)
    return {k: sorted(v.values(), key=lambda e: e["data"], reverse=True) for k, v in achados.items()}


def gerar_assembleia(uf: str, pasta: Path, indice: dict | None = None) -> list[dict]:
    info = ler(pasta / "deputados.json")
    if not info:
        return []
    host = info.get("host")
    novos = resumos_novos(pasta)
    deputados = {d["id"]: d for d in info["deputados"]}
    votacoes = ler(pasta / "votacoes.json", {"votacoes": {}})["votacoes"]
    materias_votadas = ler(pasta / "materias_votadas.json", {})

    documentos_do_dia = defaultdict(list)  # data -> [[rótulo, url]]: pauta e ata da sessão, só quando a Assembleia publica (PR)
    for arq in sorted(pasta.glob("pautas_[0-9]*.json")):
        for i in ler(arq, {}).get("itens", {}).values():
            rotulo = ROTULOS_PAUTA.get(i["tipo"])
            if rotulo and i["data"]:
                documentos_do_dia[i["data"]] += [[f"{rotulo}: {a['nome']}", a["url"]] for a in i["arquivos"][:2]]

    lista = []
    for vid, v in votacoes.items():
        mat = materias_votadas.get(str(v["idMateria"])) or {}
        votos = [(p, tipo_voto(t)) for p, t in v["votos"]]
        placar = {"sim": v["sim"] or 0, "nao": v["nao"] or 0, "abstencao": v["abstencoes"] or 0}
        lista.append({
            "id": vid, "data": v["data"], "descricao": mat.get("tipoDescricao") or "Votação",
            "proposicao": f"{mat['tipo']} {mat['numero']}/{mat['ano']}" if mat else None,
            "ementa": mat.get("ementa") or None, "aprovada": v["aprovada"], "resultadoTexto": v.get("resultado"),
            "placar": placar, "_votos": votos,
            **({"fonte": v["fonte"]} if v.get("fonte") else {}),
            **({"documentos": documentos_do_dia[v["data"]]} if documentos_do_dia.get(v["data"]) else {}),
        })
    lista.sort(key=lambda v: (v["data"], v["id"]), reverse=True)

    votos_dep, primeira = defaultdict(dict), {}
    for v in lista:
        for pid, t in v["_votos"]:
            votos_dep[pid][v["id"]] = t
            if pid not in primeira or v["data"] < primeira[pid]:
                primeira[pid] = v["data"]
    resumo = [{k: x for k, x in v.items() if k != "_votos"} for v in lista]
    salvar(SAIDA / f"votacoes_estadual_{uf}.json", resumo)

    projetos, na_pauta = defaultdict(list), projetos_na_pauta(pasta)
    for arq in sorted(pasta.glob("materias_[0-9]*.json")):
        for mid, m in ler(arq, {}).get("materias", {}).items():
            for pid in m["idsDeputados"]:
                coautores = [deputados[o]["nome"] for o in m["idsDeputados"] if o != pid and o in deputados and deputados[o].get("nome")]
                projetos[pid].append({"id": mid, "tipo": m["tipo"], "tipoDescricao": m.get("tipoDescricao"), "numero": m["numero"], "ano": m["ano"],
                                      "dataApresentacao": m.get("dataApresentacao"), "ementa": m["ementa"], "situacao": m["situacao"],
                                      "emTramitacao": m.get("emTramitacao"), "linkTexto": m.get("linkTexto"),
                                      **({"etapa": etapa} if (etapa := etapa_estadual(uf, m["situacao"])) else {}),
                                      **({"movimentos": m["movimentos"]} if m.get("movimentos") else {}),
                                      **({"coautores": coautores, "totalAutores": max(len(m.get("idsAutores") or []), len(m["idsDeputados"]))} if coautores else {}),
                                      **({"pautas": dela} if (dela := na_pauta.get((m["tipo"], str(m["numero"]), str(m["ano"])))) else {}),
                                      **({"fonte": m["fonte"]} if m.get("fonte") else {})})

    normas_dep = defaultdict(list)
    for arq in sorted(pasta.glob("normas_[0-9]*.json")):
        for nid, n in ler(arq, {}).get("normas", {}).items():
            for pid in n["idsDeputados"]:
                normas_dep[pid].append({"id": nid, **{k: n.get(k) for k in ("tipo", "numero", "ano", "data", "ementa", "situacao", "fonte")}})

    for pid in deputados:
        desde = primeira.get(pid)  # antes do primeiro voto o deputado pode nem estar em exercício
        meus = sorted(projetos.get(pid, []), key=lambda p: (p["dataApresentacao"] or "", p["id"]), reverse=True)
        salvar(SAIDA / "estadual" / uf / f"{pid}.json", {
            "id": pid, "host": host, "foto": deputados[pid].get("foto"), "email": deputados[pid].get("email"),
            "titular": deputados[pid].get("titular"),
            "votos": [{"id": v["id"], "voto": votos_dep[pid].get(v["id"], "ausente")}
                      for v in resumo if desde and v["data"] >= desde],
            "proposicoes": meus,
            **({"normas": sorted(normas_dep[pid], key=lambda n: (n["data"] or "", n["id"]), reverse=True)} if normas_dep.get(pid) else {}),
            **({"fonte": deputados[pid]["fonte"]} if deputados[pid].get("fonte") else {}),
            **novos.get(str(pid), {}),
        })
    gerar_governo(uf, pasta, host)
    orgao, normas, pautas = gerar_orgao(uf, pasta), gerar_leis(uf, pasta), gerar_pautas(uf, pasta)
    if indice is not None and (orgao or normas or pautas):
        indice[uf] = {"uf": uf, **(orgao or {}), **({"normas": normas} if normas else {}), **({"pautas": pautas} if pautas else {})}
    print(f"Gerado: {uf}, {len(deputados)} deputados, {len(resumo)} votações nominais, "
          f"{sum(len(v) for v in projetos.values())} autorias de projetos")
    return list(deputados.values())


def gerar() -> dict:
    """Devolve {(nome sem acento, UF): (UF, id)} para ligar com a ficha do TSE."""
    from gerar_politicos import chave_nome
    ligacao = {}
    if not BRUTO.exists():
        return ligacao
    indice = {}
    for pasta in sorted(p for p in BRUTO.iterdir() if p.is_dir()):
        for d in gerar_assembleia(pasta.name, pasta, indice):
            civil = re.sub(r"\s*\(.*?\)", "", d.get("nomeCivil") or "")  # "Fulano da Silva (Fulaninho)" -> nome sem apelido
            for nome in (d.get("nome"), d.get("nomeCivil"), civil):
                if nome:
                    ligacao[chave_nome(nome, pasta.name)] = (pasta.name, d["id"])
    salvar(SAIDA / "assembleias.json", sorted(indice.values(), key=lambda x: x["uf"]))
    return ligacao
