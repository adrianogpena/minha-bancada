"""Constantes, registros e conversões que a coleta e a ponte com o formato antigo da Assembleia de Santa Catarina (Alesc) usam.

Sem rede aqui: quem baixa é o `Coletor` (`self.get/json/baixar`). Tudo o que não tem campo no esquema vai em `detalhes`, com o nome de chave que o coletor antigo gravava:

- `deputados.json` -> `Parlamentar` (`id_fonte` = id do contracheque; `detalhes`: `titular`, `ordem`, `nomeFonte`).
- `remuneracao_<ano>.json` -> `Despesa` `tipo` "remuneracao" (`valor` = bruto; `detalhes`: `liquido`, `componentes` {nome: valor}, `ordem`).
- `verbas_<ano>.json` -> `Despesa` `tipo` "verba" (cota do gabinete; `detalhes`: `trecho`, `ordem`; `url` = página dos gabinetes).
- `diarias_<ano>.json` -> `Despesa` `tipo` "diaria" (`url` = relatório de prestação de contas; `detalhes`: `quantidade`, `destino`, `motivo`, `ordem`).
- `verbas`, `diarias` e `remuneracao` dividem a entidade `despesa` do ano e se distinguem por `tipo`.
- `presenca.json` -> `Presenca` por deputado e mês (`id_fonte` "<deputado>|<AAAA-MM>"; `sessoes` = totalSessoes, `presencas` = presente, `ausencias` = ausente;
  `detalhes`: `licenca`) e `Sessao` por sessão lida (`id_fonte` = código; `detalhes.presencas` {nome da fonte: situação}).
- `materias_<ano>.json` -> `Proposicao` com `id_fonte` "deputado|<chave>" e `governo_<ano>.json` -> "governo|<chave>" (`chave` = "<TIPO>-<número>-<ano>"). O ano
  do registro é o do ARQUIVO (a janela de data de abertura), o da proposição vai em `detalhes.anoMateria`. `detalhes`: `idFonte` (código na fonte), `linkTexto`,
  `idsAutores`, `idsDeputados` (deputado) ou `tipoDescricao` (governo) e `vista` (dia da última leitura da linha do tempo). Os movimentos viram `Tramitacao`
  (`id_fonte` "<código>|<data>|<texto>", `proposicao` = `id_fonte` da proposição, `detalhes.ordem`).
- `gabinete.json` -> `Servidor` (`gabinete_de` = id do deputado; `detalhes.simbolo` = vínculo).
- `orgao_<ano>.json` -> `Contrato` (`tipo` "ata_registro" vira "ata"; `id_fonte` "<tipo antigo>|<id na fonte>"; `detalhes`: `arquivos`, `especie`, `modalidade`, `situacao`).
- `regras_ressarcimento.json` -> `Norma` por ato da seção "Gabinetes Parlamentares" (`id_fonte` = id do ato; `detalhes`: `titulo`, `ordem`); o ato "atual" do arquivo
  antigo sai de `regra_da_cota` sobre a lista.
- `ColetaArquivo`: `coletadoEm` (e `completaEm`) de `remuneracao`, `verbas`, `diarias`, `orgao`, `materias` e `governo` (por ano) e de `presenca` e `gabinete` (sem ano). É
  também o que diz que o ano foi lido.
"""

import json
import re
from collections import defaultdict
from datetime import date
from html import unescape
from pathlib import Path

from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.esquemas import Contrato, Despesa, Norma, Parlamentar, Presenca, Proposicao, Servidor, Sessao, Tramitacao
from nucleo.esquemas.base import Registro

CHAVE = "estaduais-sc"
UF = "SC"
CASA = "alesc"
LEGISLATURA = "2023-2027"
TRANSPARENCIA = "https://transparencia.alesc.sc.gov.br"
ELEGIS = "https://portalelegis.alesc.sc.gov.br"
LEIS = "https://leis.alesc.sc.gov.br"
DEPUTADOS_URL = f"{TRANSPARENCIA}/deputados"
GABINETES_PAGINA = f"{TRANSPARENCIA}/gabinetes-parlamentares"
DIARIAS_PAGINA = f"{TRANSPARENCIA}/diarias"
SESSOES_URL = f"{ELEGIS}/sessoes-plenarias"
PROPOSICOES_URL = f"{ELEGIS}/proposicoes/processo-legislativo"
SERVIDORES_URL = f"{TRANSPARENCIA}/servidores"
CONTRATOS_URL = f"{TRANSPARENCIA}/contratos"
REGRAS_URL = f"{LEIS}/alesc/regulamentacao-interna"
CABECALHO_AJAX = {"X-Requested-With": "XMLHttpRequest"}
FONTE_ID = "alesc_sc"   # string de fonte do coletor antigo: entra nos ids `ctr_`, não pode mudar
PRIMEIRO_ANO = 2023
ANOS_REMUNERACAO = 2
MESES_RECENTES = 2
TIMEOUT = 60

# `fonte_id` dos registros novos: `<CHAVE>.<nome>` do registro de fontes (fontes/estaduais-sc.yaml)
F_TRANSP = f"{CHAVE}.sc_transparencia"
F_ELEGIS = f"{CHAVE}.sc_portal_elegis"
F_LEIS = f"{CHAVE}.sc_leis"

ARQUIVOS_COLETA = {"remuneracao": (F_TRANSP, DEPUTADOS_URL), "verbas": (F_TRANSP, GABINETES_PAGINA), "diarias": (F_TRANSP, DIARIAS_PAGINA),
                   "gabinete": (F_TRANSP, SERVIDORES_URL), "orgao": (F_TRANSP, CONTRATOS_URL), "presenca": (F_ELEGIS, SESSOES_URL),
                   "materias": (F_ELEGIS, PROPOSICOES_URL), "governo": (F_ELEGIS, PROPOSICOES_URL)}


class ColetaArquivo(Registro):
    """`coletadoEm` (e `completaEm`) de um arquivo antigo; `ano` None é o arquivo sem ano (`presenca.json`, `gabinete.json`)."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str | None = None
    completa_em: str | None = None


def coleta_arquivo(arquivo: str, ano: int | None, dia, completa_em=None) -> ColetaArquivo:
    fonte, pagina = ARQUIVOS_COLETA[arquivo]
    texto = dia.isoformat() if isinstance(dia, date) else dia
    completa = completa_em.isoformat() if isinstance(completa_em, date) else completa_em
    return ColetaArquivo(fonte_id=fonte, id_fonte=f"{arquivo}-{'sem-ano' if ano is None else ano}", url=pagina, ano=ano, arquivo=arquivo, coletado_em=texto,
                         completa_em=completa)


def coleta_lida(coletor, arquivo: str, ano: int | None) -> dict | None:
    """Registro `coleta_arquivo` de `arquivo` no ano (o ano foi lido, mesmo com lista vazia) ou None."""
    return next((r for r in coletor.armazem.ler(coletor.CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def encerrado(coletor, arquivo: str, ano: int) -> bool:
    """Ano anterior ao passado em que o `arquivo` já foi lido: não muda mais e não é baixado de novo."""
    return ano < coletor.hoje.year - 1 and coleta_lida(coletor, arquivo, ano) is not None


# ---------------------------------------------------------------- textos

def limpar(html: str | None) -> str:
    """Texto de um trecho de HTML: sem tags, entidades resolvidas e espaços compactados."""
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html or "")).split())


def compactar(texto) -> str | None:
    """Espaços compactados; vazio vira None."""
    return " ".join((texto or "").split()) or None


def sigla_partido(texto) -> str | None:
    return compactar(unescape(str(texto or "")).strip(" .-"))


def email(texto) -> str | None:
    """E-mail em minúsculas, sem "mailto:", parâmetros nem espaços; None se vazio ou sem forma de e-mail."""
    t = unescape(str(texto or "")).strip().lower()
    t = re.sub(r"^mailto:", "", t).split("?")[0].strip()
    return t if re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", t) else None


def ids_unicos(chaves: list[str]) -> list[str]:
    """Um id por chave: a chave se é nova; "chave#2", "chave#3"... se já saiu."""
    vistos = set()
    saida = []
    for chave in chaves:
        id_fonte, n = chave, 1
        while id_fonte in vistos:
            n += 1
            id_fonte = f"{chave}#{n}"
        vistos.add(id_fonte)
        saida.append(id_fonte)
    return saida


# ---------------------------------------------------------------- arquivo antigo

def ler(caminho: Path, padrao=None):
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else padrao


def escrever(caminho: Path, obj) -> None:
    """Arquivo no formato antigo de `dados/`: JSON compacto com as chaves ordenadas."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def por_ordem(registros) -> list[dict]:
    return sorted(registros, key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))


def trocar(coletor, modelo, entidade: str, ano: int | None, novos, manter) -> None:
    """Troca o ano da entidade e mantém os registros que `manter(dict)` aceita (outros tipos dividem o arquivo)."""
    mantidos = [modelo.model_validate(d) for d in coletor.armazem.ler(coletor.CHAVE, entidade, ano) if manter(d)]
    coletor.substituir(entidade, ano, mantidos + list(novos))
    coletor.contagem[entidade] -= len(mantidos)


# ---------------------------------------------------------------- deputados

def parlamentar(d: dict, ordem: int) -> Parlamentar:
    """Um item do `deputados.json` antigo como `Parlamentar`."""
    return Parlamentar(fonte_id=F_TRANSP, id_fonte=str(d["id"]), url=d.get("fonte"), casa=CASA, uf=UF, nome=d["nome"], nome_civil=d.get("nomeCivil"),
                       partido=d.get("partido"), foto=d.get("foto"), legislatura=LEGISLATURA, email=d.get("email"),
                       detalhes={"titular": d.get("titular", True), "ordem": ordem, "nomeFonte": d.get("nomeFonte")})


def item_deputado(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "nomeFonte": d.get("nomeFonte"), "foto": r.get("foto"), "email": r.get("email"),
            "titular": d.get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}


def deputados(coletor) -> list[dict]:
    """Deputados gravados pela etapa `deputados`, no formato do `deputados.json` antigo."""
    return [item_deputado(r) for r in por_ordem(coletor.armazem.ler(coletor.CHAVE, "parlamentar"))]


# ---------------------------------------------------------------- remuneração, verbas do gabinete e diárias

def remuneracoes(itens: list[dict], ano: int) -> list[Despesa]:
    return [Despesa(fonte_id=F_TRANSP, id_fonte=f"{ano}-{i['mes']:02d}|{i['idDeputado']}", url=i.get("fonte"), casa=CASA, tipo="remuneracao", parlamentar=i["idDeputado"],
                    ano=ano, mes=i["mes"], valor=i.get("bruto"),
                    detalhes={"ordem": ordem, "liquido": i.get("liquido"), "componentes": i.get("componentes") or {}})
            for ordem, i in enumerate(itens)]


def item_remuneracao(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "bruto": r.get("valor"), "liquido": d.get("liquido"), "componentes": d.get("componentes") or {},
            "fonte": r.get("url")}


def verbas(itens: list[dict], ano: int) -> list[Despesa]:
    chaves = [f"{i['idDeputado']}|{i.get('data')}|{i.get('categoria')}|{i.get('fornecedor')}|{i.get('valor')}|{i.get('trecho')}" for i in itens]
    return [Despesa(fonte_id=F_TRANSP, id_fonte=f"verba|{id_fonte}", url=i.get("fonte"), casa=CASA, tipo="verba", parlamentar=i["idDeputado"], ano=ano, mes=i.get("mes"),
                    data=i.get("data"), valor=i.get("valor"), categoria=i.get("categoria"), fornecedor=i.get("fornecedor"), documento=i.get("cnpj"),
                    detalhes={"ordem": ordem, "trecho": i.get("trecho")})
            for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True))]


def item_verba(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "mes": r.get("mes"), "categoria": r.get("categoria"), "fornecedor": r.get("fornecedor"), "cnpj": r.get("documento"),
            "valor": r.get("valor"), "data": r.get("data"), "trecho": d.get("trecho"), "fonte": r.get("url")}


def diarias(itens: list[dict], ano: int) -> list[Despesa]:
    chaves = [f"{i['idDeputado']}|{i.get('data')}|{i.get('fonte')}|{i.get('valor')}|{i.get('quantidade')}" for i in itens]
    return [Despesa(fonte_id=F_TRANSP, id_fonte=f"diaria|{id_fonte}", url=i.get("fonte"), casa=CASA, tipo="diaria", parlamentar=i["idDeputado"], ano=ano,
                    data=i.get("data"), valor=i.get("valor"),
                    detalhes={"ordem": ordem, "quantidade": i.get("quantidade"), "destino": i.get("destino"), "motivo": i.get("motivo")})
            for ordem, (i, id_fonte) in enumerate(zip(itens, ids_unicos(chaves), strict=True))]


def item_diaria(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "data": r.get("data"), "destino": d.get("destino"), "motivo": d.get("motivo"), "valor": r.get("valor"),
            "quantidade": d.get("quantidade"), "fonte": r.get("url")}


ITENS = {"remuneracao": (remuneracoes, item_remuneracao), "verba": (verbas, item_verba), "diaria": (diarias, item_diaria)}


def itens_gravados_de(registros, tipo: str) -> list[dict]:
    """Despesas `tipo` de `registros` (dicts do armazém) como itens do arquivo antigo, na ordem gravada."""
    _, item = ITENS[tipo]
    return [item(r) for r in por_ordem(d for d in registros if d["tipo"] == tipo)]


def trocar_despesas(coletor, ano: int, tipo: str, itens: list[dict]) -> None:
    """Troca as despesas `tipo` do ano e mantém as dos outros tipos, que dividem o arquivo."""
    novas, _ = ITENS[tipo]
    trocar(coletor, Despesa, "despesa", ano, novas(itens, ano), lambda d: d["tipo"] != tipo)


# ---------------------------------------------------------------- presença em sessões

def presencas(itens: list[dict]) -> list[Presenca]:
    return [Presenca(fonte_id=F_ELEGIS, id_fonte=f"{i['idDeputado']}|{i['periodo']}", url=i.get("fonte"), parlamentar=i["idDeputado"], ano=int(i["periodo"][:4]),
                     mes=int(i["periodo"][5:7]), sessoes=i.get("totalSessoes"), presencas=i.get("presente"), ausencias=i.get("ausente"),
                     detalhes={"licenca": i.get("licenca")})
            for i in itens]


def item_presenca(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"idDeputado": r["parlamentar"], "periodo": f"{r['ano']}-{r['mes']:02d}", "presente": r.get("presencas"), "ausente": r.get("ausencias"),
            "licenca": d.get("licenca"), "totalSessoes": r.get("sessoes"), "fonte": r.get("url")}


def ordem_presenca(i: dict) -> tuple:
    return (i["periodo"], str(i["idDeputado"]))


def sessao(codigo: str, s: dict) -> Sessao:
    return Sessao(fonte_id=F_ELEGIS, id_fonte=codigo, url=f"{SESSOES_URL}/{codigo}/presenca", casa=CASA, data=s.get("data"), titulo=s.get("titulo"),
                  detalhes={"presencas": s.get("presencas") or {}})


def item_sessao(r: dict) -> dict:
    return {"data": r.get("data"), "titulo": r.get("titulo"), "presencas": (r.get("detalhes") or {}).get("presencas") or {}}


def sessoes_gravadas(armazem) -> dict:
    """{código: {data, titulo, presencas}} das sessões lidas, no formato do `presenca.json` antigo."""
    return {r["id_fonte"]: item_sessao(r) for r in armazem.ler(CHAVE, "sessao")}


# ---------------------------------------------------------------- proposições e movimentos

def proposicao(chave: str, m: dict, origem: str, ano_arquivo: int, vista: str | None = None) -> Proposicao:
    """Matéria do `materias_<ano>.json` (origem "deputado") ou do `governo_<ano>.json` (origem "governo") antigo como `Proposicao`."""
    detalhes = {"idFonte": m.get("idFonte"), "linkTexto": m.get("linkTexto"), "anoMateria": m.get("ano")}
    if origem == "deputado":
        detalhes |= {"idsAutores": m.get("idsAutores") or [], "idsDeputados": m.get("idsDeputados") or []}
    else:
        detalhes["tipoDescricao"] = m.get("tipoDescricao")
    if vista:
        detalhes["vista"] = vista
    numero = m.get("numero")
    return Proposicao(fonte_id=F_ELEGIS, id_fonte=f"{origem}|{chave}", url=m.get("fonte"), casa=CASA, tipo=m.get("tipo"), numero=None if numero is None else str(numero),
                      ano=ano_arquivo, ementa=m.get("ementa"), data=m.get("dataApresentacao"), situacao=m.get("situacao"), detalhes=detalhes)


def item_materia(r: dict, movimentos=None) -> dict:
    d = r.get("detalhes") or {}
    item = {"tipo": r.get("tipo"), "numero": None if r.get("numero") is None else int(r["numero"]), "ano": d.get("anoMateria"), "dataApresentacao": r.get("data"),
            "ementa": r.get("ementa"), "situacao": r.get("situacao"), "idFonte": d.get("idFonte"), "linkTexto": d.get("linkTexto"), "fonte": r.get("url")}
    if r["id_fonte"].startswith("deputado|"):
        item |= {"idsAutores": d.get("idsAutores") or [], "idsDeputados": d.get("idsDeputados") or []}
    else:
        item["tipoDescricao"] = d.get("tipoDescricao")
    if movimentos:
        item["movimentos"] = [{"data": t.get("data"), "texto": t.get("descricao"), **({"orgao": t["orgao"]} if t.get("orgao") else {})}
                              for t in sorted(movimentos, key=lambda t: ((t.get("detalhes") or {}).get("ordem", 0), t["id_fonte"]))]
    return item


def tramitacoes(chave: str, m: dict, ano_arquivo: int) -> list[Tramitacao]:
    movimentos = m.get("movimentos") or []
    ids = ids_unicos([f"{m.get('idFonte')}|{x.get('data')}|{x.get('texto')}" for x in movimentos])
    return [Tramitacao(fonte_id=F_ELEGIS, id_fonte=id_fonte, url=f"{ELEGIS}/proposicoes/{m.get('idFonte')}", proposicao=f"deputado|{chave}", casa=CASA, data=x.get("data"),
                       orgao=x.get("orgao"), descricao=x.get("texto"), ano=ano_arquivo, detalhes={"ordem": n})
            for n, (x, id_fonte) in enumerate(zip(movimentos, ids, strict=True))]


def materias_de(armazem, ano: int) -> tuple[dict, dict, dict]:
    """(materias, governo, vistas) do ano no formato de `materias_<ano>.json` e `governo_<ano>.json` antigos (materia com `movimentos` quando há)."""
    movimentos = defaultdict(list)
    for t in armazem.ler(CHAVE, "tramitacao", ano):
        movimentos[t["proposicao"]].append(t)
    materias, governo, vistas = {}, {}, {}
    for r in armazem.ler(CHAVE, "proposicao", ano):
        origem, _, chave = r["id_fonte"].partition("|")
        if origem == "deputado":
            materias[chave] = item_materia(r, movimentos.get(r["id_fonte"]))
            if (r.get("detalhes") or {}).get("vista"):
                vistas[chave] = r["detalhes"]["vista"]
        else:
            governo[chave] = item_materia(r)
    return materias, governo, vistas


def materias_do_ano(coletor, ano: int) -> tuple[dict, dict, dict]:
    return materias_de(coletor.armazem, ano)


def gravar_materias(coletor, ano: int, materias: dict, vistas: dict) -> None:
    """Troca as matérias de deputado do ano (e seus movimentos) e mantém as do governador."""
    novas = [proposicao(c, m, "deputado", ano, vistas.get(c)) for c, m in materias.items()]
    trocar(coletor, Proposicao, "proposicao", ano, novas, lambda d: not d["id_fonte"].startswith("deputado|"))
    coletor.substituir("tramitacao", ano, [t for c, m in materias.items() for t in tramitacoes(c, m, ano)])


def gravar_governo(coletor, ano: int, governo: dict) -> None:
    """Troca as matérias do governador do ano e mantém as de deputado."""
    novas = [proposicao(c, m, "governo", ano) for c, m in governo.items()]
    trocar(coletor, Proposicao, "proposicao", ano, novas, lambda d: not d["id_fonte"].startswith("governo|"))


# ---------------------------------------------------------------- gabinete

def servidores(itens: list[dict]) -> list[Servidor]:
    """Itens do `gabinete.json` antigo como `Servidor`. A mesma matrícula pode estar em dois gabinetes: o de menor id de deputado fica com a
    matrícula como `id_fonte`; os outros, com `matrícula|id do deputado`."""
    saida, vistas = [], set()
    for item in sorted(itens, key=lambda i: str(i["idDeputado"])):
        matricula = str(item["matricula"])
        id_fonte = f"{matricula}|{item['idDeputado']}" if matricula in vistas else matricula
        vistas.add(matricula)
        saida.append(Servidor(fonte_id=F_TRANSP, id_fonte=id_fonte, url=SERVIDORES_URL, matricula=matricula, nome=item["nome"],
                              gabinete_de=item["idDeputado"], detalhes={"simbolo": item.get("simbolo")}))
    return saida


def item_servidor(r: dict) -> dict:
    return {"idDeputado": r["gabinete_de"], "matricula": r["matricula"], "nome": r["nome"], "simbolo": (r.get("detalhes") or {}).get("simbolo")}


def ordem_gabinete(i: dict) -> tuple:
    return (i["idDeputado"], i["simbolo"] or "", i["nome"], i["matricula"])


# ---------------------------------------------------------------- contratos e atas do órgão

TIPO_NOVO = {"contrato": "contrato", "ata_registro": "ata"}
TIPO_ANTIGO = {v: k for k, v in TIPO_NOVO.items()}


def item_orgao(tipo: str, id_fonte: str, *, fornecedor_nome, documento=None, valor=None, inicio=None, fim=None, objeto=None, numero=None, arquivos=(), fonte=None,
               **extra) -> tuple[str, dict]:
    """(id `ctr_`, item) de contrato ou ata do órgão. Só CNPJ fica: CPF de contratado pessoa física não é gravado."""
    nome = compactar(fornecedor_nome)
    doc = normalizar.documento(documento) if documento else None
    item = {"tipo": tipo, "idFonte": id_fonte, "numero": numero, "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome),
            "cnpj": doc[1] if doc and doc[0] == "cnpj" else None, "objeto": compactar(objeto), "inicio": inicio, "fim": fim,
            "valor": valor if isinstance(valor, (int, float)) or valor is None else normalizar.valor_br(valor),
            "arquivos": [a for a in arquivos if a.get("url")], "fonte": fonte, **extra}
    return ids_.gerar_id("ctr", f"{FONTE_ID}_{tipo}", id_fonte), item


def contrato(item: dict, ano: int) -> Contrato:
    """Item do `orgao_<ano>.json` antigo como `Contrato`."""
    detalhes = {"arquivos": item.get("arquivos") or [], "especie": item.get("especie"), "modalidade": item.get("modalidade"), "situacao": item.get("situacao")}
    return Contrato(fonte_id=F_TRANSP, id_fonte=f"{item['tipo']}|{item['idFonte']}", url=item.get("fonte"), tipo=TIPO_NOVO[item["tipo"]], numero=item.get("numero"),
                    objeto=item.get("objeto"), fornecedor=item.get("fornecedor"), documento=item.get("cnpj"), valor=item.get("valor"), inicio=item.get("inicio"),
                    fim=item.get("fim"), ano=ano, detalhes=detalhes)


def item_contrato(r: dict) -> tuple[str, dict]:
    """`Contrato` gravado (dict do armazém) como (id `ctr_`, item) do `orgao_<ano>.json`."""
    d = r.get("detalhes") or {}
    tipo = TIPO_ANTIGO[r["tipo"]]
    id_fonte = r["id_fonte"].partition("|")[2]
    nome = r.get("fornecedor")
    item = {"tipo": tipo, "idFonte": id_fonte, "numero": r.get("numero"), "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome), "cnpj": r.get("documento"),
            "objeto": r.get("objeto"), "inicio": r.get("inicio"), "fim": r.get("fim"), "valor": r.get("valor"),
            "arquivos": [{"nome": a.get("nome"), "url": a.get("url")} for a in d.get("arquivos") or []], "fonte": r.get("url"),
            "especie": d.get("especie"), "modalidade": d.get("modalidade"), "situacao": d.get("situacao")}
    return ids_.gerar_id("ctr", f"{FONTE_ID}_{tipo}", id_fonte), item


# ---------------------------------------------------------------- regras da cota do gabinete

def regra_da_cota(docs: list[dict]) -> dict | None:
    """Ato "atual" (o mais novo que trata das cotas de custeio do gabinete) e a lista dos atos, como o `regras_ressarcimento.json` antigo."""
    cotas = [d for d in docs if d["ano"] and re.search(r"\bcotas?\b", d["ementa"] or "", re.I)]
    if not cotas:
        return None
    atual = max(cotas, key=lambda d: d["ano"])
    return {"url": atual["url"], "ano": atual["ano"], "titulo": atual["titulo"], "fonte": f"{REGRAS_URL}#gabinetes-parlamentares", "documentos": docs}


def norma(doc: dict, ordem: int) -> Norma:
    """Um ato de `documentos` do `regras_ressarcimento.json` antigo como `Norma`."""
    return Norma(fonte_id=F_LEIS, id_fonte=doc["url"].removeprefix(LEIS), url=doc["url"], casa=CASA, tipo="ato", ano=doc.get("ano"), ementa=doc.get("ementa"),
                 detalhes={"titulo": doc.get("titulo"), "ordem": ordem})


def item_norma(r: dict) -> dict:
    return {"titulo": (r.get("detalhes") or {}).get("titulo"), "ementa": r.get("ementa"), "url": r.get("url"), "ano": r.get("ano")}
