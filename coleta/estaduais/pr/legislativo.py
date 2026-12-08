"""Parte legislativa da Assembleia do Paraná (ALEP): deputados, presença, proposições, normas, votações nominais, pautas e atas.

Porte das funções legislativas de `scripts/coletar_estadual_pr.py`. Só 2026 em diante (`PRIMEIRO_ANO`): os arquivos de 2023 a 2025 que já
existem ficam como estão. Os deputados vêm da página da Assembleia (ids = o slug da ficha), não do TSE: `coletor.ligar` compara os nomes das
fontes com essa lista (`comum.deputados`). Rede só por `coletor.get/post/baixar`; a pausa entre requisições vem de `fontes/estaduais-pr.yaml`.

Etapas (ordem de `etapas`): `deputados`, `pautas e atas`, `proposições`, `normas`, `votações`, `presença`. Cada ano de proposições, normas,
votações e pautas falha sozinho (`por_ano` avisa e segue). Registros e `detalhes` (o que não tem campo no esquema, com as chaves do arquivo antigo):
- `Parlamentar` <- `deputados.json` (`id_fonte` = slug; `detalhes`: ordem, titular).
- `Presenca` <- `presenca.json` (`id_fonte` = `<idDeputado>|<periodo>`, periodo `AAAA` (ano todo) ou `AAAA-MM`; `parlamentar` = idDeputado,
  `sessoes` = totalSessoes, `presencas` = presente, `ausencias` = ausente; `detalhes`: ordem, licenca). `semTotais` fica no `ColetaArquivo`.
- `Proposicao` <- `materias_<ano>.json` (`id_fonte` = código; `autores` = nome da fonte e id do deputado ligado; `detalhes`: tipoDescricao,
  emTramitacao, linkTexto, idsAutores, idsDeputados e, se a matéria tem ano diferente do arquivo, anoMateria).
- `Norma` <- `normas_<ano>.json` (`id_fonte` = código; `detalhes`: situacao, idsDeputados, anoMateria).
- `Votacao` <- `votacoes.json` (`id_fonte` = `vot_...`; `proposicao` = `MateriaVotada` de mesmo id; `url` = PDF do item ou o ZIP; `detalhes`: aprovada,
  sim, nao, abstencoes, fonteZip, sessao), `Voto` (`id_fonte` = `<vot>|<idDeputado>`, `|2`... no repetido; `detalhes`: ordem),
  `EstadoSessao` <- `sessoes` (`id_fonte` = id da sessão), `MateriaVotada` <- `materias_votadas.json` (tipo, tipo_descricao, numero, ano, ementa).
- `Sessao` <- `pautas_<ano>.json` (`id_fonte` = chave da pauta; `tipo` pauta ou ata; `detalhes`: tipo, id, comissao, arquivos, lidos, processos, dataBruta).
- `ColetaArquivo` <- `coletadoEm` de cada arquivo (`presenca`, `materias`, `normas`, `votacoes`, `pautas`); `completaEm` e `semTotais` em `detalhes`.
"""

import copy
import html as html_lib
import io
import re
import time
import zipfile
from datetime import date, timedelta

from coleta.base import PrazoEsgotado
from coleta.estaduais.pr import comum
from coleta.estaduais.pr.comum import (
    ANO_COM_TOTAIS, API_PROPOSICOES, CASA, CHAVE, DEPUTADOS_URL, F_PAUTAS, F_PRESENCA, F_SITE, F_VOTACOES, F_WEBSERVICES, FONTE_ID, LEGISLATURA,
    LIMITE_EMENTA, NORMAS_PAGINA, PAUTAS_PAGINA, PORTAL, PRESENCA_PAGINA, PRIMEIRO_ANO, PROPOSICOES_PAGINA, RELER_PAUTAS_DIAS, RELER_SEM_ZIP_DIAS,
    SITE, TIPO_REMUNERACAO, UF, VOTACOES_API, pegar_json)
from nucleo import ids, normalizar
from nucleo.esquemas import Autor, Norma, Parlamentar, Presenca, Proposicao, Sessao, Votacao, Voto
from nucleo.esquemas.base import Registro

SIGLAS = {"PROJETO DE LEI": "PRO", "PROJETO DE LEI COMPLEMENTAR": "PLC", "PROJETO DECRETO LEGISLATIVO": "PDL",
          "PROJETO DE RESOLUÇÃO": "RES", "INDICAÇÃO": "IND", "PROPOSTA DE EMENDA À CONSTITUIÇÃO": "PEC", "PROPOSIÇÃO": "PRP",
          "REQUERIMENTO": "REQ", "EMENDA DE PLENÁRIO": "EPL", "VETO": "VET", "EMENDA DE DEPUTADO": "EDEP",
          "PROCESSO DISCIPLINAR": "PDISC", "SUBSTITUTIVO GERAL": "SUBG"}
PAUTAS = {"ordem-do-dia": "plenario/pautas/ordem-do-dia/ajax", "ccj": "plenario/pautas/ccj/ajax",
          "comissoes": "plenario/pautas/comissoes-tematicas/ajax", "atas": "plenario/atas-sessoes-plenarias/ajax"}
LER_PROCESSOS_DIAS = 30   # só as pautas desta idade (e as futuras) têm o PDF lido: o site mostra a pauta da semana
# sobre o texto sem acento e em minúsculas ("nº" pode virar "no"). Só o nome por extenso: "PL" aparece em nome de arquivo e em apensado
PROJETO_NA_PAUTA = re.compile(r"\b(projeto de lei complementar|projeto de lei|proposta de emenda a constituicao|projeto de resolucao|projeto de decreto legislativo)"
                              r"\s+(?:sob o\s+)?(?:n\s*\.?\s*[o°º]?\s*\.?\s*)?(\d{1,3}(?:\.\d{3})+|\d+)\s*/\s*(20\d\d)")
SIGLA_NA_PAUTA = {"projeto de lei complementar": "PLC", "projeto de lei": "PRO", "proposta de emenda a constituicao": "PEC",
                  "projeto de resolucao": "RES", "projeto de decreto legislativo": "PDL"}
TIPOS_COM_PROJETOS = ("ordem-do-dia", "ccj", "comissoes")
NAO_E_PAUTA = re.compile(r"^rf\b|(?<![a-z])ata(?![a-z])")   # redação final anexa e atas publicadas junto da pauta da comissão
ABERTURA_DE_ATA = re.compile(r"\baos\b.{0,120}\bdias? do mes\b")
ESPERA_PROPOSICOES = 15   # segundos entre as tentativas do webservice de proposições


class EstadoSessao(Registro):
    """Sessão de votação já vista (`sessoes` de `votacoes.json`): `zip` diz se a planilha existia, `sem_par` quantos nomes ficaram sem deputado."""

    ENTIDADE = "estado_sessao_votacao"
    data: str
    zip: bool
    lido_em: str
    sem_par: int | None = None


class MateriaVotada(Registro):
    """Matéria de uma votação nominal (`materias_votadas.json`); `id_fonte` é o mesmo `vot_...` da votação."""

    ENTIDADE = "materia_votada"
    tipo: str | None = None
    tipo_descricao: str | None = None
    numero: int | None = None
    ementa: str | None = None


def por_ano(c, rotulo: str, fn) -> None:
    """Roda `fn(ano)` de PRIMEIRO_ANO ao ano da coleta; o ano que falha só avisa, para não derrubar os outros."""
    for ano in range(PRIMEIRO_ANO, c.hoje.year + 1):
        try:
            fn(ano)
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            c.avisar(f"PR: {rotulo} {ano}: {e}")


def encerrado(c, arquivo: str, ano: int) -> bool:
    """Ano anterior ao passado com o arquivo já gravado: não muda mais e não é baixado de novo."""
    return ano < c.hoje.year - 1 and comum.arquivo_gravado(c, arquivo, ano)


def erro_de_rede(e: Exception) -> bool:
    return bool({c.__name__ for c in type(e).__mro__} & {"ConnectionError", "Timeout", "HTTPError"})


def _numero(texto):
    """O número como o arquivo antigo o guardava: inteiro quando só tem dígitos."""
    return int(texto) if isinstance(texto, str) and texto.isdigit() else texto


def _ordem(r: dict):
    return ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"])


def _regrava(c, entidade: str, registros: list) -> None:
    """Troca a entidade inteira, ano por ano (o ano que ficou sem registro some)."""
    grupos: dict = {}
    for r in registros:
        grupos.setdefault(r.ano, []).append(r)
    for ano in set(c.armazem.anos(CHAVE, entidade)) | set(grupos) | {None}:
        c.substituir(entidade, ano, grupos.get(ano, []))


# ---------------------------------------------------------------- deputados

def parse_deputados(texto: str) -> list[dict]:
    achados = []
    for c in re.split(r'<div class="deputado-card', texto)[1:]:
        href = re.search(r'href="[^"]*/deputados/perfil/([^"/]+)"', c)
        nome = re.search(r"<h3[^>]*>\s*(.*?)\s*</h3>", c, re.S)
        if not href or not nome:
            continue
        partido = re.search(r'italic">\s*(.*?)\s*</p>', c, re.S)
        foto = re.search(r'<img src="([^"]+)"', c)
        achados.append({"id": href.group(1), "nome": " ".join(html_lib.unescape(nome.group(1)).split()),
                        "nomeCivil": None, "foto": foto.group(1) if foto else None, "email": None, "titular": True,
                        "partido": comum.sigla_partido(partido.group(1)) if partido else None,
                        "fonte": f"{SITE}/deputados/perfil/{href.group(1)}"})
    return achados


def deputados_com_nome_civil(c, deputados: list[dict], remuneracoes: list[dict]) -> list[dict]:
    """O nome civil vem da lista de remuneração, cuja lotação é "GAB. DEP. <nome parlamentar>"."""
    gabinete = {r["nome"]: re.sub(r"^\s*GAB\.?\s*(DEP\.?)?\s*", "", r.get("lotacao") or "", flags=re.I) for r in remuneracoes}
    ligados = c.ligar(sorted(set(gabinete.values())), deputados, uf=UF)
    for r in remuneracoes:
        achado = next((d for d in deputados if d["id"] == ligados.get(gabinete[r["nome"]])), None)
        if achado and not achado["nomeCivil"]:
            achado["nomeCivil"] = " ".join(r["nome"].split())
    return deputados


def registro_parlamentar(d: dict, ordem: int) -> Parlamentar:
    return Parlamentar(fonte_id=F_SITE, id_fonte=d["id"], url=d.get("fonte"), casa=CASA, uf=UF, nome=d["nome"], nome_civil=d.get("nomeCivil"),
                       partido=d.get("partido"), foto=d.get("foto"), email=d.get("email"), legislatura=LEGISLATURA,
                       detalhes={"ordem": ordem, "titular": d.get("titular", True)})


def item_parlamentar(r: dict) -> dict:
    return {"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
            "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}


def deputados(c) -> None:
    texto = c.get(DEPUTADOS_URL, timeout=60).content.decode("utf-8")
    lista = parse_deputados(texto)
    if not lista:
        raise RuntimeError("lista de deputados vazia")
    c.gravar_amostra("estadual_pr_deputados", {"html": "".join(re.split(r'(?=<div class="deputado-card)', texto)[1:3])})
    meses = pegar_json(c, f"{PORTAL}/api/remuneracao/meses", ano=c.hoje.year).get("meses") or {}
    if meses:
        ultimo = max(int(m) for m in meses)
        lista_mes = pegar_json(c, f"{PORTAL}/api/remuneracao", t=TIPO_REMUNERACAO, mes=ultimo, ano=c.hoje.year, page=1, search="", searchType="nome")
        lista = deputados_com_nome_civil(c, lista, lista_mes.get("remuneracoes") or [])
    sem_civil = [d["nome"] for d in lista if not d["nomeCivil"]]
    if sem_civil:
        c.avisar(f"PR: sem nome civil (sem diárias): {', '.join(sem_civil)}")
    c.substituir("parlamentar", None, [registro_parlamentar(d, n) for n, d in enumerate(lista)])
    print(f"PR: {len(lista)} deputados")


# ---------------------------------------------------------------- presença

def contar_presenca(sessoes: list[dict]) -> dict:
    """{nome como veio da fonte: {periodo: [presente, licenca, ausente]}}; colunas PRESENTES, JUSTIFICADOS, AUSENTES.
    Cada sessão termina com uma linha de totais (['', '5', '1', '48']): célula sem letra não é nome."""
    contagem: dict = {}
    for s in sessoes:
        m = re.match(r"\d{2}/(\d{2})/(\d{4})$", s.get("data") or "")
        if not m:
            continue
        periodos = (m.group(2), f"{m.group(2)}-{m.group(1)}")
        for linha in (s.get("linhas") or [])[1:]:
            for coluna in range(3):
                nome = " ".join(str(linha[coluna] if len(linha) > coluna else "").split())
                if not any(ch.isalpha() for ch in nome):
                    continue
                for p in periodos:
                    contagem.setdefault(nome, {}).setdefault(p, [0, 0, 0])[coluna] += 1
    return contagem


def itens_presenca(c, contagem: dict, deputados: list[dict]) -> list[dict]:
    ligados = c.ligar(sorted(contagem), deputados, uf=UF)
    somas: dict = {}
    for nome, periodos in contagem.items():
        if nome not in ligados:
            continue
        for p, (presente, licenca, ausente) in periodos.items():
            soma = somas.setdefault((ligados[nome], p), [0, 0, 0])
            for i, v in enumerate((presente, licenca, ausente)):
                soma[i] += v
    return [{"idDeputado": i, "periodo": p, "presente": s[0], "ausente": s[2], "licenca": s[1], "totalSessoes": sum(s), "fonte": PRESENCA_PAGINA}
            for (i, p), s in sorted(somas.items())]


def presenca_atualizada(c, deputados: list[dict], arquivo: dict) -> tuple[list[dict], bool]:
    """(itens, totais corrigidos?). Anos encerrados e anteriores a PRIMEIRO_ANO vêm do arquivo. Exceção, uma vez só: arquivo sem a
    marca `semTotais` contou a linha de totais como nome, e a releitura vai desde ANO_COM_TOTAIS. Ela só vale se nenhum deputado
    sumir de nenhum ano (resposta vazia ou deputado fora da lista atual); senão fica o guardado e tenta de novo na próxima coleta."""
    antigos = arquivo.get("itens") or []
    normal = max(PRIMEIRO_ANO, c.hoje.year - 1)
    corrigido = not antigos or bool(arquivo.get("semTotais"))
    primeiro = normal if corrigido else ANO_COM_TOTAIS
    sessoes = []
    amostra = None
    for ano in range(primeiro, c.hoje.year + 1):
        lidas = pegar_json(c, f"{PORTAL}/api/presenca/ano", ano=ano).get("sessoes") or []
        amostra = amostra or lidas
        sessoes += lidas
    c.gravar_amostra("estadual_pr_presenca", {"sessoes": [{"data": x["data"], "linhas": x["linhas"][:4]} for x in (amostra or [])[:2]]})
    novos = itens_presenca(c, contar_presenca(sessoes), deputados)
    if not corrigido:
        chave = lambda i: (i["idDeputado"], i["periodo"][:4])
        somem = {chave(i) for i in antigos if int(i["periodo"][:4]) >= primeiro} - {chave(i) for i in novos}
        if somem:
            c.avisar(f"PR: presença sem a correção dos totais: a releitura perderia {len(somem)} deputado-ano ({sorted(somem)[:5]})")
            primeiro = normal
            novos = [i for i in novos if int(i["periodo"][:4]) >= primeiro]
        else:
            corrigido = True
    return [i for i in antigos if int(i["periodo"][:4]) < primeiro] + novos, corrigido


def registro_presenca(item: dict, ordem: int) -> Presenca:
    periodo = item.get("periodo")
    detalhes = {"ordem": ordem, "licenca": item.get("licenca")}
    return Presenca(fonte_id=F_PRESENCA, id_fonte=f"{item['idDeputado']}|{periodo}", url=item.get("fonte"), parlamentar=item["idDeputado"],
                    ano=int(periodo[:4]) if periodo else None, mes=int(periodo[5:7]) if periodo and len(periodo) > 4 else None,
                    sessoes=item.get("totalSessoes"), presencas=item.get("presente"), ausencias=item.get("ausente"), detalhes=detalhes)


def item_presenca(r: dict) -> dict:
    ano, mes = r.get("ano"), r.get("mes")
    periodo = None if ano is None else (str(ano) if mes is None else f"{ano}-{mes:02d}")
    return {"idDeputado": r.get("parlamentar"), "periodo": periodo, "presente": r.get("presencas"), "ausente": r.get("ausencias"),
            "licenca": (r.get("detalhes") or {}).get("licenca"), "totalSessoes": r.get("sessoes"), "fonte": r.get("url")}


def presenca(c) -> None:
    antigos = [item_presenca(r) for r in sorted(c.armazem.ler(CHAVE, "presenca"), key=_ordem)]
    meta = comum.arquivo(c.armazem, "presenca", None)
    arquivo = {"itens": antigos, "semTotais": ((meta or {}).get("detalhes") or {}).get("semTotais")}
    itens, corrigido = presenca_atualizada(c, comum.deputados(c), arquivo)
    _regrava(c, "presenca", [registro_presenca(i, n) for n, i in enumerate(itens)])
    c.gravar([comum.coleta_arquivo(F_PRESENCA, "presenca", None, c.hoje, {"semTotais": corrigido})])
    print(f"PR: presença {len(itens)} linhas")


# ---------------------------------------------------------------- proposições

def autores_deputados(autor: str) -> list[str]:
    return [a.strip() for a in (autor or "").split(",") if re.match(r"\s*DEPUTAD[OA]\b", a, re.I)]


def _ementa(texto) -> str:
    ementa = " ".join((texto or "").split())
    if len(ementa) > LIMITE_EMENTA:
        ementa = ementa[:LIMITE_EMENTA].rsplit(" ", 1)[0] + "..."
    return ementa


def _autores_ligados(c, nomes_por_item: list[list[str]], deputados: list[dict]) -> list[list[tuple[str, str]]]:
    """Para cada item, [(id do deputado, nome da fonte)] sem repetir o id, em ordem de id."""
    ligados = c.ligar(sorted({a for nomes in nomes_por_item for a in nomes}), deputados, uf=UF)
    saida = []
    for nomes in nomes_por_item:
        por_id: dict = {}
        for nome in sorted(nomes):
            if nome in ligados:
                por_id.setdefault(ligados[nome], nome)
        saida.append(sorted(por_id.items()))
    return saida


def materias(c, lista: list[dict], deputados: list[dict]) -> dict:
    """{código: dados no formato de `materias_<ano>.json`, mais `autores` = [(id, nome da fonte)]}; só as de autoria de deputado."""
    ligados = _autores_ligados(c, [autores_deputados(p.get("autor")) for p in lista], deputados)
    achadas = {}
    for p, autores in zip(lista, ligados):
        if not autores:
            continue
        tipo = (p.get("tipoProposicao") or "").strip()
        status = p.get("status")
        ids_deputados = [i for i, _ in autores]
        achadas[str(p["codigo"])] = {
            "tipo": SIGLAS.get(tipo, tipo[:4].upper()), "tipoDescricao": tipo.title(), "numero": p.get("numero"), "ano": p.get("ano"),
            "dataApresentacao": normalizar.data_iso(p.get("dataRecebimento")), "ementa": _ementa(p.get("ementa")), "situacao": status,
            "emTramitacao": status == "TRAMITANDO" if status else None, "linkTexto": None, "idsAutores": ids_deputados, "idsDeputados": ids_deputados,
            "fonte": PROPOSICOES_PAGINA, "autores": autores}
    return achadas


def _tentar_webservice(c, caminho: str, ano: int, rotulo: str) -> list[dict]:
    for tentativa in range(3):
        try:
            j = c.post(f"{API_PROPOSICOES}/{caminho}", json={"ano": ano}, timeout=180).json()
            break
        except Exception as e:  # noqa: BLE001
            if tentativa == 2 or not erro_de_rede(e):
                raise
            time.sleep(ESPERA_PROPOSICOES)
    if not j.get("sucesso"):
        raise RuntimeError(f"{rotulo} {ano}: {str(j.get('erro'))[:120]}")
    return j.get("lista") or []


def proposicoes_do_ano(c, ano: int) -> list[dict]:
    return _tentar_webservice(c, "proposicao/filtrar", ano, "proposicao/filtrar")


def registro_proposicao(codigo: str, m: dict, ano_arquivo: int) -> Proposicao:
    autores = m.get("autores") or [(i, i) for i in m.get("idsAutores") or []]
    detalhes = {"tipoDescricao": m.get("tipoDescricao"), "emTramitacao": m.get("emTramitacao"), "linkTexto": m.get("linkTexto"),
                "idsAutores": list(m.get("idsAutores") or []), "idsDeputados": list(m.get("idsDeputados") or [])}
    if m.get("ano") is not None and m["ano"] != ano_arquivo:
        detalhes["anoMateria"] = m["ano"]
    numero = m.get("numero")
    return Proposicao(fonte_id=F_WEBSERVICES, id_fonte=str(codigo), url=m.get("fonte"), casa=CASA, tipo=m.get("tipo"), ano=ano_arquivo,
                      numero=None if numero is None else str(numero), ementa=m.get("ementa"), data=m.get("dataApresentacao"), situacao=m.get("situacao"),
                      autores=[Autor(nome=nome, id_fonte=i) for i, nome in autores], detalhes=detalhes)


def item_proposicao(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"tipo": r.get("tipo"), "tipoDescricao": d.get("tipoDescricao"), "numero": _numero(r.get("numero")), "ano": d.get("anoMateria", r.get("ano")),
            "dataApresentacao": r.get("data"), "ementa": r.get("ementa"), "situacao": r.get("situacao"), "emTramitacao": d.get("emTramitacao"),
            "linkTexto": d.get("linkTexto"), "idsAutores": d.get("idsAutores") or [], "idsDeputados": d.get("idsDeputados") or [], "fonte": r.get("url")}


def proposicoes(c, ano: int) -> None:
    if encerrado(c, "materias", ano):
        return
    lista = proposicoes_do_ano(c, ano)
    if not lista and any(c.armazem.ler(CHAVE, "proposicao", ano)):
        raise RuntimeError(f"webservice devolveu lista vazia para {ano}; mantém o arquivo anterior")
    c.gravar_amostra("estadual_pr_proposicoes", {"lista": [p for p in lista if autores_deputados(p.get("autor"))][:3]})
    achadas = materias(c, lista, comum.deputados(c))
    c.substituir("proposicao", ano, [registro_proposicao(cod, m, ano) for cod, m in achadas.items()])
    c.gravar([comum.coleta_arquivo(F_WEBSERVICES, "materias", ano, c.hoje)])
    print(f"PR: {ano} proposições {len(achadas)}")


# ---------------------------------------------------------------- normas legais

def normas_do_ano(c, ano: int) -> list[dict]:
    return _tentar_webservice(c, "norma-legal/filtrar", ano, "norma-legal/filtrar")


def normas(c, lista: list[dict], deputados: list[dict]) -> dict:
    """{código da norma: dados de `normas_<ano>.json`}, só as de autoria de deputado (autor vem como texto, ligado pelo nome)."""
    ligados = _autores_ligados(c, [autores_deputados(n.get("autores")) for n in lista], deputados)
    achadas = {}
    for n, autores in zip(lista, ligados):
        if not autores:
            continue
        achadas[str(n["codigo"])] = {
            "tipo": (n.get("descricaoTipoNormaLegal") or "").strip().title(), "numero": n.get("numero"), "ano": n.get("ano"),
            "data": normalizar.data_iso(n.get("data")), "ementa": _ementa(n.get("ementa")), "situacao": n.get("tipoMovimentacao"),
            "idsDeputados": [i for i, _ in autores], "fonte": NORMAS_PAGINA}
    return achadas


def registro_norma(codigo: str, n: dict, ano_arquivo: int) -> Norma:
    detalhes = {"situacao": n.get("situacao"), "idsDeputados": list(n.get("idsDeputados") or [])}
    if n.get("ano") is not None and n["ano"] != ano_arquivo:
        detalhes["anoMateria"] = n["ano"]
    numero = n.get("numero")
    return Norma(fonte_id=F_WEBSERVICES, id_fonte=str(codigo), url=n.get("fonte"), casa=CASA, tipo=n.get("tipo"), numero=None if numero is None else str(numero),
                 ano=ano_arquivo, data=n.get("data"), ementa=n.get("ementa"), detalhes=detalhes)


def item_norma(r: dict) -> dict:
    d = r.get("detalhes") or {}
    return {"tipo": r.get("tipo"), "numero": _numero(r.get("numero")), "ano": d.get("anoMateria", r.get("ano")), "data": r.get("data"),
            "ementa": r.get("ementa"), "situacao": d.get("situacao"), "idsDeputados": d.get("idsDeputados") or [], "fonte": r.get("url")}


def normas_legais(c, ano: int) -> None:
    if encerrado(c, "normas", ano):
        return
    lista = normas_do_ano(c, ano)
    if not lista and any(c.armazem.ler(CHAVE, "norma", ano)):
        raise RuntimeError(f"webservice devolveu lista vazia para {ano}; mantém o arquivo anterior")
    c.gravar_amostra("estadual_pr_normas", {"lista": [n for n in lista if autores_deputados(n.get("autores"))][:3]})
    achadas = normas(c, lista, comum.deputados(c))
    c.substituir("norma", ano, [registro_norma(cod, n, ano) for cod, n in achadas.items()])
    c.gravar([comum.coleta_arquivo(F_WEBSERVICES, "normas", ano, c.hoje)])
    print(f"PR: {ano} normas {len(achadas)}")


# ---------------------------------------------------------------- votação nominal

def votacao_da_planilha(linhas: list[dict]) -> dict | None:
    """Uma planilha de item votado (cabeçalho em A/B, depois PARLAMENTAR/PARTIDO/VOTO); None se a votação não for nominal."""
    cab: dict = {}
    votos: list[tuple[str, str]] = []
    em_votos = False
    for i, lin in enumerate(linhas):
        a = lin.get("A", "")
        if em_votos:
            if a and lin.get("C"):
                votos.append((" ".join(a.split()), lin["C"].strip()))
        elif a.upper() == "PARLAMENTAR":
            em_votos = True
        elif i == 0 and a.upper().startswith("ITEM"):
            cab["ITEM"], cab["TITULO"] = a[4:].strip(), lin.get("B", "")
        else:
            cab[a.rstrip(":").strip().upper()] = lin.get("B", "")
    if (cab.get("TIPO VOTAÇÃO") or "").upper() != "NOMINAL" or not votos:
        return None
    return {"item": cab.get("ITEM"), "titulo": cab.get("TITULO", ""), "modelo": cab.get("MODELO"), "ementa": cab.get("EMENTA"),
            "resultado": cab.get("RESULTADO DA VOTAÇÃO"), "votos": votos,
            "apuracao": {"sim": cab.get("VOTOS SIM"), "nao": cab.get("VOTO NÃO"), "abstencao": cab.get("VOTO ABSTER")}}


def voto_normalizado(texto: str) -> str:
    return {"sim": "sim", "nao": "não", "abster": "abstenção", "abstencao": "abstenção"}.get(comum.sem_acento(texto), texto.lower())


def votacoes_do_zip(c, conteudo: bytes, sessao: str, data: str, pdfs: dict, url_zip: str, deputados: list[dict]) -> tuple[dict, dict, set]:
    """(votações, matérias votadas, nomes sem deputado ligado) de um ZIP de sessão, uma planilha por item.
    Id da votação: `ids.gerar_id("vot", "alep_pr", "<sessão>|<id do item no nome do arquivo>")`; o voto de nome sem par não é gravado."""
    from nucleo import identidades   # aqui dentro: o módulo carrega scripts/ e só a ligação de nomes precisa dele

    lidas = []
    with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
        for nome in sorted(z.namelist()):
            if not nome.lower().endswith(".xlsx"):
                continue
            v = votacao_da_planilha(comum.xlsx_linhas(z.read(nome)))
            m = re.search(r"ITEM-[^-]+-(\d+)-", nome)
            if v:
                lidas.append((m.group(1) if m else nome, v))
    nomes = sorted({n for _, v in lidas for n, _ in v["votos"]})
    ligacao = c.ligar(nomes, [{**d, "nome": d["nomeCivil"] or d["nome"]} for d in deputados], uf=UF, sem_nome=True)
    sem_par = {n for n in nomes if ligacao.get(n) == identidades.SEM_NOME}
    votacoes, materias_votadas = {}, {}
    for chave, v in sorted(lidas, key=lambda x: x[0]):
        vid = ids.gerar_id("vot", FONTE_ID, f"{sessao}|{chave}")
        votos = [[ligacao[n], voto_normalizado(x)] for n, x in v["votos"] if n in ligacao]
        numero_item = re.match(r"\d+", v["item"] or "")
        pdf = pdfs.get(numero_item.group(0)) if numero_item else None
        contagem = {k: int(v["apuracao"][k]) if str(v["apuracao"].get(k) or "").isdigit() else sum(1 for _, x in v["votos"] if voto_normalizado(x) == nome)
                    for k, nome in (("sim", "sim"), ("nao", "não"), ("abstencao", "abstenção"))}
        votacoes[vid] = {"data": data, "idMateria": vid, "aprovada": comum.aprovada(v["resultado"]), "resultado": v["resultado"],
                         "sim": contagem["sim"], "nao": contagem["nao"], "abstencoes": contagem["abstencao"], "votos": votos,
                         "fonte": pdf or url_zip, "fonteZip": url_zip, "sessao": sessao}
        t = re.match(r"(.*?)\s+(\d+)/(\d{4})$", " ".join(v["titulo"].split()))
        tipo = (t.group(1) if t else v["titulo"]).strip()
        modelo = f" ({v['modelo'].lower()})" if v.get("modelo") else ""
        materias_votadas[vid] = {"tipo": SIGLAS.get(tipo, tipo[:4].upper()), "tipoDescricao": tipo.capitalize() + modelo,
                                 "numero": int(t.group(2)) if t else None, "ano": int(t.group(3)) if t else None, "ementa": v["ementa"] or None}
    return votacoes, materias_votadas, sem_par


def precisa_ler(estado: dict | None, data: str, hoje: date, completa: bool) -> bool:
    """Sessão nova lê; com ZIP já lido só relê na coleta completa e se ficou nome sem par; sem ZIP, até RELER_SEM_ZIP_DIAS de idade."""
    if estado is None:
        return True
    if estado["zip"]:
        return completa and bool(estado.get("semPar"))
    return completa or (hoje - date.fromisoformat(data)).days <= RELER_SEM_ZIP_DIAS


def sessoes_do_ano(c, ano: int, completa: bool) -> list[tuple[str, str, int, str]]:
    """[(id da sessão, data ISO, mês, dia)]: todos os meses na coleta completa; senão só os de RELER_SEM_ZIP_DIAS atrás até agora."""
    meses = sorted(int(m) for m in (pegar_json(c, f"{VOTACOES_API}/meses", ano=ano).get("meses") or {}))
    corte = c.hoje - timedelta(days=RELER_SEM_ZIP_DIAS)
    achadas = []
    for mes in meses:
        if not completa and (ano, mes) < (corte.year, corte.month):
            continue
        for dia in pegar_json(c, f"{VOTACOES_API}/datas", ano=ano, mes=mes):
            for sid in pegar_json(c, f"{VOTACOES_API}/sessoes", ano=ano, mes=mes, data=dia):
                achadas.append((str(sid), f"{ano:04d}-{mes:02d}-{int(dia):02d}", mes, dia))
    return achadas


def zip_da_sessao(c, sid: str) -> str | None:
    try:
        r = c.get(f"{VOTACOES_API}/dados-abertos", params={"sessao": sid}, headers=comum.CABECALHO_AJAX, timeout=60)
    except Exception as e:  # noqa: BLE001
        resposta = getattr(e, "response", None)
        if resposta is not None and resposta.status_code < 500:
            return None
        raise
    try:
        return r.json().get("arquivo") or None
    except ValueError:
        return None


def pdfs_da_sessao(c, ano: int, mes: int, dia: str, sid: str) -> dict:
    """{número do item: URL do PDF}, para a fonte de cada votação."""
    itens = pegar_json(c, VOTACOES_API, ano=ano, mes=mes, data=dia, sessao=sid)
    return {m.group(1): i["arquivo"] for i in itens if i.get("arquivo") and (m := re.match(r"ITEM\s+(\d+)", i.get("item") or ""))}


def votacoes_do_ano(c, ano: int, deputados: list[dict], arquivo: dict) -> tuple[dict, dict, dict, bool]:
    """Devolve (votações, matérias votadas, estado por sessão, coleta completa?) juntando o novo ao que o arquivo já tinha."""
    completa = c.completa or not arquivo.get("sessoes")
    votacoes, estado = dict(arquivo.get("votacoes") or {}), dict(arquivo.get("sessoes") or {})
    materias_votadas = dict(arquivo.get("materiasVotadas") or {})
    sem_par: set = set()
    for sid, data, mes, dia in sessoes_do_ano(c, ano, completa):
        if not precisa_ler(estado.get(sid), data, c.hoje, completa):
            continue
        url_zip = zip_da_sessao(c, sid)
        if not url_zip:
            estado[sid] = {"data": data, "zip": False, "lidoEm": c.hoje.isoformat()}
            continue
        novas, mats, faltou = votacoes_do_zip(c, c.baixar(url_zip, timeout=120), sid, data, pdfs_da_sessao(c, ano, mes, dia, sid), url_zip, deputados)
        votacoes = {k: v for k, v in votacoes.items() if v.get("sessao") != sid} | novas
        materias_votadas = {k: v for k, v in materias_votadas.items() if k in votacoes} | mats
        estado[sid] = {"data": data, "zip": True, "lidoEm": c.hoje.isoformat(), "semPar": len(faltou)}
        sem_par |= faltou
    if sem_par:
        c.avisar(f"PR: votos de nomes sem deputado ligado (não gravados): {', '.join(sorted(sem_par))}")
    return votacoes, materias_votadas, estado, completa


def registros_votacao(vid: str, v: dict, materia: dict | None) -> list:
    """`Votacao` e um `Voto` por par [deputado, voto]; o id do voto repetido do mesmo deputado ganha `|2`, `|3`..."""
    ano = int(v["data"][:4])
    detalhes = {"aprovada": v.get("aprovada"), "sim": v.get("sim"), "nao": v.get("nao"), "abstencoes": v.get("abstencoes"),
                "fonteZip": v.get("fonteZip"), "sessao": v.get("sessao")}
    saida = [Votacao(fonte_id=F_VOTACOES, id_fonte=vid, url=v.get("fonte"), ano=ano, casa=CASA, data=v["data"], descricao=(materia or {}).get("ementa"),
                     proposicao=v.get("idMateria"), resultado=v.get("resultado"), detalhes=detalhes)]
    vistos: dict = {}
    for n, (deputado, voto) in enumerate(v.get("votos") or []):
        vistos[deputado] = vistos.get(deputado, 0) + 1
        sufixo = "" if vistos[deputado] == 1 else f"|{vistos[deputado]}"
        saida.append(Voto(fonte_id=F_VOTACOES, id_fonte=f"{vid}|{deputado}{sufixo}", url=v.get("fonte"), ano=ano, votacao=vid, parlamentar=deputado,
                          voto=voto, detalhes={"ordem": n}))
    return saida


def registro_materia_votada(vid: str, m: dict, url: str | None) -> MateriaVotada:
    return MateriaVotada(fonte_id=F_VOTACOES, id_fonte=vid, url=url, ano=m.get("ano"), tipo=m.get("tipo"), tipo_descricao=m.get("tipoDescricao"),
                         numero=m.get("numero"), ementa=m.get("ementa"))


def registro_estado_sessao(sid: str, e: dict) -> EstadoSessao:
    return EstadoSessao(fonte_id=F_VOTACOES, id_fonte=str(sid), data=e["data"], zip=bool(e["zip"]), lido_em=e["lidoEm"], sem_par=e.get("semPar"))


def item_estado_sessao(r: dict) -> dict:
    e = {"data": r["data"], "zip": r["zip"], "lidoEm": r["lido_em"]}
    if r.get("sem_par") is not None:
        e["semPar"] = r["sem_par"]
    return e


def item_materia_votada(r: dict) -> dict:
    return {"tipo": r.get("tipo"), "tipoDescricao": r.get("tipo_descricao"), "numero": r.get("numero"), "ano": r.get("ano"), "ementa": r.get("ementa")}


def item_votacao(r: dict, votos: list[dict]) -> dict:
    d = r.get("detalhes") or {}
    return {"data": r.get("data"), "idMateria": r.get("proposicao"), "aprovada": d.get("aprovada"), "resultado": r.get("resultado"), "sim": d.get("sim"),
            "nao": d.get("nao"), "abstencoes": d.get("abstencoes"), "votos": [[v.get("parlamentar"), v.get("voto")] for v in sorted(votos, key=_ordem)],
            "fonte": r.get("url"), "fonteZip": d.get("fonteZip"), "sessao": d.get("sessao")}


def arquivo_votacoes(armazem) -> dict:
    """`votacoes.json` e `materias_votadas.json` antigos (juntos) a partir do armazém."""
    votos: dict = {}
    for v in armazem.ler(CHAVE, "voto"):
        votos.setdefault(v["votacao"], []).append(v)
    meta = comum.arquivo(armazem, "votacoes", None)
    return {"coletadoEm": meta["coletado_em"] if meta else None, "completaEm": ((meta or {}).get("detalhes") or {}).get("completaEm"),
            "sessoes": {r["id_fonte"]: item_estado_sessao(r) for r in armazem.ler(CHAVE, "estado_sessao_votacao")},
            "votacoes": {r["id_fonte"]: item_votacao(r, votos.get(r["id_fonte"], [])) for r in armazem.ler(CHAVE, "votacao")},
            "materiasVotadas": {r["id_fonte"]: item_materia_votada(r) for r in armazem.ler(CHAVE, "materia_votada")}}


def gravar_votacoes(c, votacoes: dict, mats: dict, estado: dict, completa: bool, anterior: dict) -> None:
    por_votacao = [registros_votacao(vid, v, mats.get(vid)) for vid, v in votacoes.items()]
    _regrava(c, "votacao", [r[0] for r in por_votacao])
    _regrava(c, "voto", [v for r in por_votacao for v in r[1:]])
    _regrava(c, "materia_votada", [registro_materia_votada(vid, m, (votacoes.get(vid) or {}).get("fonte")) for vid, m in mats.items()])
    _regrava(c, "estado_sessao_votacao", [registro_estado_sessao(sid, e) for sid, e in estado.items()])
    completa_em = c.hoje.isoformat() if completa else anterior.get("completaEm")
    c.gravar([comum.coleta_arquivo(F_VOTACOES, "votacoes", None, c.hoje, {"completaEm": completa_em})])


def votacoes(c) -> None:
    deputados = comum.deputados(c)

    def um_ano(ano):
        anterior = arquivo_votacoes(c.armazem)
        votos, mats, estado, completa = votacoes_do_ano(c, ano, deputados, anterior)
        gravar_votacoes(c, votos, mats, estado, completa, anterior)
        print(f"PR: {ano} votações {len(votos)} em {sum(1 for e in estado.values() if e['zip'])} sessões com ZIP ({len(estado)} no total)")

    por_ano(c, "votações", um_ano)


# ---------------------------------------------------------------- pautas e atas

def arquivos_da_pauta(item: dict) -> list[dict]:
    """[{nome, url}] com o arquivo principal e os anexos (PDF e DOCX), só com URL http(s)."""
    achados = [{"nome": item.get("titulo") or item.get("reuniao") or "Arquivo", "url": item.get("url")}] if item.get("arquivo") else []
    anexos = item.get("arquivos") or []
    if isinstance(anexos, dict):
        anexos = [a for grupo in anexos.values() for a in grupo]
    achados += [{"nome": a.get("titulo") or a.get("file_name") or "Anexo", "url": a.get("url")} for a in anexos]
    vistos, saida = set(), []
    for a in achados:
        if str(a["url"] or "").startswith("http") and a["url"] not in vistos:
            vistos.add(a["url"])
            saida.append(a)
    return saida


def itens_pauta(tipo: str, dados: dict) -> list[dict]:
    """Normaliza a resposta de uma consulta mensal: [{id, tipo, titulo, data, [comissao], arquivos}]; sem arquivo não entra."""
    itens = []
    for semana in (dados or {}).values():
        if tipo == "comissoes":
            reunioes = [r for lista in semana.values() for r in lista]
            for r in reunioes:
                arquivos = arquivos_da_pauta({"arquivos": r.get("arquivos") or {}})
                if arquivos:
                    itens.append({"id": None, "tipo": tipo, "titulo": r.get("nome_reuniao") or r.get("reuniao_original"), "comissao": r.get("comissao"),
                                  "data": r.get("data"), "arquivos": arquivos})
            continue
        for i in semana:
            if not i.get("publicado", True):
                continue
            arquivos = arquivos_da_pauta(i)
            if arquivos:
                itens.append({"id": str(i["id"]), "tipo": tipo, "titulo": " ".join((i.get("titulo") or i.get("reuniao") or "").split()),
                              "data": comum.dia_local(i.get("data_sessao") or i.get("data")), "arquivos": arquivos})
    return itens


def chave_pauta(i: dict) -> str:
    return f"{i['tipo']}|{i['id']}" if i["id"] else f"{i['tipo']}|{i['comissao']}|{i['data']}|{i['titulo']}"


def pautas_do_ano(c, ano: int, anterior: dict, completa: bool) -> dict:
    """{chave: item}. O portal ignora `mes` e devolve 20 itens por `page`, do mais novo ao mais antigo, dentro de data_inicio..data_fim.
    Completa lê todas as páginas do ano e recomeça do zero; senão para na primeira página só com itens mais velhos que RELER_PAUTAS_DIAS e junta ao arquivo anterior."""
    corte = (c.hoje - timedelta(days=RELER_PAUTAS_DIAS)).isoformat()
    achados = {} if completa else dict(anterior)
    for tipo, caminho in PAUTAS.items():
        for pagina in range(1, 60):
            dados = pegar_json(c, f"{PORTAL}/{caminho}", data_inicio=f"{ano}-01-01", data_fim=f"{ano}-12-31", page=pagina).get("data")
            if not dados:
                break
            itens = itens_pauta(tipo, dados)
            for i in itens:
                achados[chave_pauta(i)] = i
            if not completa and itens and all(i["data"] and i["data"] < corte for i in itens):
                break
    return achados


def simplificar(texto) -> str:
    return " ".join(comum.sem_acento(texto or "").split())


def projetos_do_texto(texto: str) -> list[dict]:
    """[{tipo (sigla das matérias), numero, ano}] dos projetos citados no texto de uma pauta, sem repetir; ata não é pauta."""
    corrido = simplificar(texto)
    if ABERTURA_DE_ATA.search(corrido[:600]):
        return []
    achados = dict.fromkeys((SIGLA_NA_PAUTA[m[1]], int(m[2].replace(".", "")), int(m[3])) for m in PROJETO_NA_PAUTA.finditer(corrido))
    return [{"tipo": t, "numero": n, "ano": a} for t, n, a in achados]


def texto_do_pdf(conteudo: bytes) -> str:
    from pypdf import PdfReader
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(conteudo)).pages)


def pdfs_da_pauta(item: dict) -> list[dict]:
    return [a for a in item["arquivos"] if a["url"].lower().endswith(".pdf") and not NAO_E_PAUTA.search(simplificar(a["nome"]))]


def ler_processos(c, itens: dict, anterior: dict) -> int:
    """Preenche `processos` (com a `url` do PDF) e `lidos` (PDFs já lidos) dos itens de pauta do plenário, da CCJ e das comissões. O que o arquivo
    anterior já leu não é baixado de novo; PDF com erro fica fora de `lidos` e é tentado na próxima coleta. Devolve quantos falharam."""
    corte, falhas = (c.hoje - timedelta(days=LER_PROCESSOS_DIAS)).isoformat(), 0
    for chave, item in itens.items():
        arquivos = pdfs_da_pauta(item) if item["tipo"] in TIPOS_COM_PROJETOS else []
        velho = anterior.get(chave) or {}
        urls = {a["url"] for a in arquivos}
        lidos = [u for u in velho.get("lidos") or [] if u in urls]
        processos = [p for p in velho.get("processos") or [] if p["url"] in urls]
        if (item.get("data") or "") >= corte:
            for a in arquivos:
                if a["url"] in lidos:
                    continue
                try:
                    achados = projetos_do_texto(texto_do_pdf(c.baixar(a["url"], timeout=60)))
                except PrazoEsgotado:
                    raise
                except Exception:  # noqa: BLE001
                    falhas += 1
                    continue
                lidos.append(a["url"])
                processos += [{**p, "url": a["url"]} for p in achados]
        item.pop("lidos", None)
        item.pop("processos", None)
        if lidos:
            item["lidos"], item["processos"] = lidos, processos
    return falhas


def registro_sessao(chave: str, item: dict, ano: int) -> Sessao:
    arquivos = item.get("arquivos") or []
    detalhes = {"tipo": item["tipo"], "id": item.get("id"), "arquivos": arquivos}
    if item["tipo"] == "comissoes":
        detalhes["comissao"] = item.get("comissao")
    for campo in ("lidos", "processos"):
        if campo in item:
            detalhes[campo] = item[campo]
    data = item.get("data")
    if data is not None and normalizar.data_iso(data) != data:
        detalhes["dataBruta"] = data
    return Sessao(fonte_id=F_PAUTAS, id_fonte=chave, url=arquivos[0]["url"] if arquivos else PAUTAS_PAGINA, ano=ano, casa=CASA, data=data,
                  tipo="ata" if item["tipo"] == "atas" else "pauta", titulo=item.get("titulo"), detalhes=detalhes)


def item_sessao(r: dict) -> dict:
    """O item de `pautas_<ano>.json` antigo a partir do registro gravado."""
    d = r.get("detalhes") or {}
    item = {"id": d.get("id"), "tipo": d.get("tipo"), "titulo": r.get("titulo"), "data": d.get("dataBruta", r.get("data")), "arquivos": d.get("arquivos") or []}
    if d.get("tipo") == "comissoes":
        item["comissao"] = d.get("comissao")
    for campo in ("lidos", "processos"):
        if campo in d:
            item[campo] = d[campo]
    return item


def pautas(c, ano: int) -> None:
    anterior = {r["id_fonte"]: item_sessao(r) for r in c.armazem.ler(CHAVE, "sessao", ano)}
    meta = comum.arquivo(c.armazem, "pautas", ano)
    completa = c.completa or not anterior or not meta or not (meta.get("detalhes") or {}).get("completaEm")
    itens = pautas_do_ano(c, ano, anterior, completa)
    falhas = ler_processos(c, itens, copy.deepcopy(anterior))
    if falhas:
        c.avisar(f"PR: {falhas} PDFs de pauta de {ano} não puderam ser lidos")
    completa_em = c.hoje.isoformat() if completa else meta["detalhes"]["completaEm"]
    c.substituir("sessao", ano, [registro_sessao(chave, i, ano) for chave, i in itens.items()])
    c.gravar([comum.coleta_arquivo(F_PAUTAS, "pautas", ano, c.hoje, {"completaEm": completa_em})])
    print(f"PR: {ano} pautas e atas {len(itens)}")


# ---------------------------------------------------------------- etapas

def etapas(c) -> list:
    """[(rótulo, função sem argumentos)]; `deputados` vem primeiro: as demais leem os deputados gravados."""
    return [
        ("deputados", lambda: deputados(c)),
        ("pautas e atas", lambda: por_ano(c, "pautas e atas", lambda ano: pautas(c, ano))),
        ("proposições", lambda: por_ano(c, "proposições", lambda ano: proposicoes(c, ano))),
        ("normas", lambda: por_ano(c, "normas", lambda ano: normas_legais(c, ano))),
        ("votações", lambda: votacoes(c)),
        ("presença", lambda: presenca(c)),
    ]


# ---------------------------------------------------------------- contratos de API (formato antigo)

def conferir_deputados(registro):
    achados = parse_deputados(registro["html"])
    falhas = [] if achados else ["nenhum deputado na página"]
    for d in achados:
        falhas += comum.campos_vazios(d, ("id", "nome", "partido", "foto"), "deputado")
    return falhas, []


def conferir_presenca(registro):
    falhas = [] if registro["sessoes"] else ["nenhuma sessão"]
    for s in registro["sessoes"]:
        if not re.match(r"\d{2}/\d{2}/\d{4}$", s.get("data") or ""):
            falhas.append("sessão sem data")
        if [x.strip().upper() for x in s["linhas"][0][:3]] != ["PRESENTES", "JUSTIFICADOS", "AUSENTES"]:
            falhas.append("colunas da presença mudaram")
    return falhas, []


def conferir_proposicoes(registro):
    falhas = [] if registro["lista"] else ["nenhuma proposição"]
    for p in registro["lista"]:
        falhas += comum.campos_vazios(p, ("codigo", "numero", "ano", "autor", "dataRecebimento", "tipoProposicao", "ementa", "status"), "proposição", vazios=(None, ""))
        if (p.get("tipoProposicao") or "").strip() not in SIGLAS:
            falhas.append(f"tipo de proposição novo: {p.get('tipoProposicao')}")
    return falhas, []


def conferir_votacoes(registro):
    falhas = comum.campos_vazios(registro, ("zip", "arquivo", "itens"), "votação", vazios=(None, "", []))
    if not re.search(r"ITEM-[^-]+-\d+-", registro["arquivo"]):
        falhas.append("nome do arquivo sem o id do item")
    v = votacao_da_planilha(registro["linhas"])
    if not v:
        return falhas + ["planilha sem votação nominal"], []
    falhas += comum.campos_vazios(v, ("item", "titulo", "resultado", "ementa"), "votação", vazios=(None, ""))
    if not re.search(r"\d+/\d{4}$", v["titulo"]):
        falhas.append("título do item sem número/ano")
    novos = {voto_normalizado(x) for _, x in v["votos"]} - {"sim", "não", "abstenção", "não votou"}
    if novos:
        falhas.append(f"voto novo: {sorted(novos)}")
    for i in registro["itens"]:
        falhas += comum.campos_vazios(i, ("item",), "item da sessão", vazios=(None, ""))
    return falhas, []


def conferir_normas(registro):
    falhas = [] if registro["lista"] else ["nenhuma norma de deputado"]
    for n in registro["lista"]:
        falhas += comum.campos_vazios(n, ("codigo", "numero", "ano", "data", "ementa", "autores", "descricaoTipoNormaLegal"), "norma", vazios=(None, ""))
    return falhas, []


def conferir_pautas(registro):
    itens = itens_pauta("ordem-do-dia", registro["data"])
    falhas = [] if itens else ["nenhuma pauta com arquivo"]
    for i in itens:
        falhas += comum.campos_vazios(i, ("id", "titulo", "data", "arquivos"), "pauta", vazios=(None, ""))
        falhas += ["data da pauta fora do formato ISO"] if not re.match(r"\d{4}-\d\d-\d\d$", i["data"] or "") else []
    return falhas, []


CONTRATOS_LEGISLATIVO = [
    {"nome": "estadual_pr_deputados", "fonte": DEPUTADOS_URL, "buscar": None, "usados": [], "html": conferir_deputados},
    {"nome": "estadual_pr_presenca", "fonte": f"{PORTAL}/api/presenca/ano", "buscar": None, "usados": [], "html": conferir_presenca},
    {"nome": "estadual_pr_proposicoes", "fonte": f"{API_PROPOSICOES}/proposicao/filtrar", "buscar": None, "usados": [], "html": conferir_proposicoes},
    {"nome": "estadual_pr_votacoes", "fonte": f"{VOTACOES_API}/dados-abertos", "buscar": None, "usados": [], "html": conferir_votacoes},
    {"nome": "estadual_pr_pautas", "fonte": f"{PORTAL}/{PAUTAS['ordem-do-dia']}", "buscar": None, "usados": [], "html": conferir_pautas},
    {"nome": "estadual_pr_normas", "fonte": f"{API_PROPOSICOES}/norma-legal/filtrar", "buscar": None, "usados": [], "html": conferir_normas},
]
