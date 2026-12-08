"""Ponte com o formato antigo de `dados/estaduais/RN/` para a parte legislativa da ALRN.

Arquivos: `deputados.json`, `materias_<ano>.json`, `tramitacao_vistas.json`, `presenca.json`, `presenca_sessoes.json`, `votacoes.json`,
`materias_votadas.json`, `orgao_<ano>.json`, `pautas_<ano>.json`, `normas_<ano>.json` e `normas_vistas.json`.

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `legislativo.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição; `iniciativas` não está no arquivo público).
- `proposicao` <- `materias_<ano>.json` (`materias`; os ids de `idsAutores` e `idsDeputados`, iguais, viram `autores`), `tramitacao` <- `movimentos`.
- `visto` (arquivo `tramitacao`) <- `tramitacao_vistas.json`; (`normas`) <- `normas_vistas.json` (`detalhes`: arquivado, norma); (`pautas`) <- `lidas` de `pautas_<ano>.json`.
- `falha` (`presenca`) <- `falhas` de `presenca_sessoes.json`; (`pautas`) <- `falhas` de `pautas_<ano>.json`.
- `presenca_sessao` <- `sessoes` de `presenca_sessoes.json`; `presenca` <- `itens` de `presenca.json` (`detalhes.licenca`).
- `votacao`, `voto` (`detalhes.ordem`) <- `votacoes.json` (`aprovada` sai de `resultado`); `materia_votada` <- `materias_votadas.json`.
- `contrato` <- `orgao_<ano>.json` (contratos e atas do PNCP; `tipo` "ata_registro" vira "ata"; o id `ctr_` do arquivo se refaz com `FONTE_ID`, o tipo antigo
  e o número de controle; `nomeChave`, `arquivos` e `cnpj` saem dos campos do `Contrato`).
- `sessao` <- `itens` de `pautas_<ano>.json` (`id_fonte` = "<tipo antigo>|<id>").
- `norma` <- `normas_<ano>.json` (o arquivo é o ano da `data`; o registro fica no ano do projeto).
- `coleta_arquivo` <- `coletadoEm` e `completaEm` de cada arquivo (`deputados.json`, `presenca_sessoes.json` e `votacoes.json` não têm).
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.adaptadores import pncp
from coleta.estaduais.rn import comum
from coleta.estaduais.rn.comum import CHAVE, F_PNCP, FONTE_ID, LEGISLATURA, SITE, UF, escrever, ler
from coleta.estaduais.rn.legislativo import (
    MateriaVotada, PresencaSessao, parlamentar, presenca, proposicao, registro_da_norma, registros_da_votacao, sessao_do_item, tramitacoes)
from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.armazem import Armazem
from nucleo.esquemas import Contrato

ARQUIVOS = ["estaduais/RN/deputados.json", "estaduais/RN/materias_[0-9]*.json", "estaduais/RN/tramitacao_vistas.json", "estaduais/RN/presenca.json",
            "estaduais/RN/presenca_sessoes.json", "estaduais/RN/votacoes.json", "estaduais/RN/materias_votadas.json", "estaduais/RN/orgao_*.json",
            "estaduais/RN/pautas_*.json", "estaduais/RN/normas_[0-9]*.json", "estaduais/RN/normas_vistas.json"]

ROTULO_ARQUIVO = {"contrato": "Contrato no PNCP", "ata": "Ata de registro de preços no PNCP"}
TIPO_ANTIGO = {"contrato": "contrato", "ata": "ata_registro"}
TIPO_ORGAO = {v: k for k, v in TIPO_ANTIGO.items()}


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _arquivos(pasta: Path, padrao: str) -> list[Path]:
    return sorted(a for a in pasta.glob(padrao) if _ano(a) is not None)


def _contrato(item: dict, ano: int | None) -> Contrato:
    tipo = TIPO_ORGAO[item["tipo"]]
    arquivos = item.get("arquivos") or []
    extras = {"contrato": ("tipoContrato", "categoria", "processo", "assinatura"), "ata": ("situacao", "assinatura")}[tipo]
    detalhes = {k: item[k] for k in extras if item.get(k)}
    if arquivos and arquivos[0].get("data"):
        detalhes["publicacao"] = arquivos[0]["data"]
    return Contrato(fonte_id=F_PNCP, id_fonte=item["idFonte"], url=item.get("fonte"), tipo=tipo, numero=item.get("numero"), objeto=item.get("objeto"),
                    fornecedor=item.get("fornecedor"), documento=item.get("cnpj"), valor=item.get("valor"), inicio=item.get("inicio"), fim=item.get("fim"),
                    ano=ano, detalhes=detalhes)


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    deputados = ler(pasta / "deputados.json", {}) or {}
    for i, d in enumerate(deputados.get("deputados") or []):
        yield parlamentar(d, i)
    nomes = {str(d["id"]): d["nome"] for d in deputados.get("deputados") or []}

    for arquivo in _arquivos(pasta, "materias_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for chave, m in (conteudo.get("materias") or {}).items():
            yield proposicao(chave, m, nomes)
            yield from tramitacoes(chave, m.get("ano"), m.get("fonte"), m.get("movimentos") or [])
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo("materias", ano, conteudo["coletadoEm"], conteudo.get("completaEm"))

    conteudo = ler(pasta / "tramitacao_vistas.json", {}) or {}
    for pid, dia in (conteudo.get("processos") or {}).items():
        yield comum.visto("tramitacao", pid, dia)
    if conteudo.get("coletadoEm"):
        yield comum.coleta_arquivo("tramitacao_vistas", None, conteudo["coletadoEm"])

    conteudo = ler(pasta / "presenca.json", {}) or {}
    for item in conteudo.get("itens") or []:
        yield presenca(str(item["idDeputado"]), str(item["periodo"]), item, item.get("fonte"))
    if conteudo.get("coletadoEm"):
        yield comum.coleta_arquivo("presenca", None, conteudo["coletadoEm"])

    conteudo = ler(pasta / "presenca_sessoes.json", {}) or {}
    for sid, s in (conteudo.get("sessoes") or {}).items():
        yield PresencaSessao(fonte_id=comum.F_API, id_fonte=str(sid), url=f"{SITE}/evento-legislativo/{sid}", data=s.get("data"),
                             registros=s.get("registros") or [])
    for sid, dia in (conteudo.get("falhas") or {}).items():
        yield comum.falha("presenca", sid, dia)

    votacoes = (ler(pasta / "votacoes.json", {}) or {}).get("votacoes") or {}
    for vid, v in votacoes.items():
        yield from registros_da_votacao(vid, v)
    for idm, m in (ler(pasta / "materias_votadas.json", {}) or {}).items():
        v = next((v for v in votacoes.values() if v.get("idMateria") == idm), {})
        yield MateriaVotada(fonte_id=comum.F_API, id_fonte=idm, url=v.get("fonte"), ano=m.get("ano"), tipo=m.get("tipo"), tipo_descricao=m.get("tipoDescricao"),
                            numero=m.get("numero"), ementa=m.get("ementa"))

    for arquivo in _arquivos(pasta, "orgao_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield _contrato(item, ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo("orgao", ano, conteudo["coletadoEm"])

    for arquivo in _arquivos(pasta, "pautas_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield sessao_do_item(item, ano)
        for rid, dia in (conteudo.get("lidas") or {}).items():
            yield comum.visto("pautas", rid, dia, ano)
        for rid, dia in (conteudo.get("falhas") or {}).items():
            yield comum.falha("pautas", rid, dia, ano)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo("pautas", ano, conteudo["coletadoEm"])

    for arquivo in _arquivos(pasta, "normas_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for chave, n in (conteudo.get("normas") or {}).items():
            yield registro_da_norma(chave, n)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo("normas", ano, conteudo["coletadoEm"])

    conteudo = ler(pasta / "normas_vistas.json", {}) or {}
    for pid, v in (conteudo.get("processos") or {}).items():
        yield comum.visto("normas", pid, v["visto"], arquivado=v.get("arquivado", False), **({"norma": True} if v.get("norma") else {}))
    if conteudo.get("coletadoEm"):
        yield comum.coleta_arquivo("normas_vistas", None, conteudo["coletadoEm"], conteudo.get("completaEm"))


# ---------------------------------------------------------------- exportar

def _coleta(armazem: Armazem, arquivo: str, ano: int | None) -> dict:
    return next((r for r in armazem.ler(CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), {})


def _por_ordem(registros) -> list[dict]:
    return sorted(registros, key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))


def _item_orgao(r: dict) -> tuple[str, dict]:
    d = r.get("detalhes") or {}
    tipo = r["tipo"]
    link = r.get("url")
    arquivos = [{"url": link, "nome": ROTULO_ARQUIVO[tipo], "data": d.get("publicacao")}] if link and link != pncp.SITE else []
    nome = r.get("fornecedor")
    item = {"tipo": TIPO_ANTIGO[tipo], "idFonte": r["id_fonte"], "numero": r.get("numero"), "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome),
            "cnpj": r.get("documento"), "objeto": r.get("objeto"), "inicio": r.get("inicio"), "fim": r.get("fim"), "valor": r.get("valor"),
            "arquivos": arquivos, "fonte": link}
    if tipo == "contrato":
        item.update({k: d.get(k) for k in ("tipoContrato", "categoria", "processo", "assinatura")})
    else:
        item.update({k: d.get(k) for k in ("situacao", "assinatura")})
    return ids_.gerar_id("ctr", f"{FONTE_ID}_{TIPO_ANTIGO[tipo]}", r["id_fonte"]), item


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos da parte legislativa da ALRN em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF

    parlamentares = _por_ordem(armazem.ler(CHAVE, "parlamentar"))
    if parlamentares:
        escrever(pasta / "deputados.json", {
            "fonte": f"{SITE}/parlamentares", "host": None, "legislatura": parlamentares[0].get("legislatura") or LEGISLATURA,
            "deputados": [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
                           "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}
                          for r in parlamentares]})

    for ano in sorted(armazem.anos(CHAVE, "proposicao")):
        movimentos: dict[str, list] = {}
        for t in sorted(armazem.ler(CHAVE, "tramitacao", ano), key=lambda r: r["id_fonte"]):
            d = t.get("detalhes") or {}
            movimentos.setdefault(t["proposicao"], []).append({
                "data": t.get("data"), "texto": t.get("descricao"), **({"orgao": t["orgao"]} if t.get("orgao") else {}),
                **({"observacao": d["observacao"]} if d.get("observacao") else {})})
        materias = {}
        for p in armazem.ler(CHAVE, "proposicao", ano):
            d = p.get("detalhes") or {}
            ids = [a["id_fonte"] for a in p.get("autores") or []]
            materias[p["id_fonte"]] = {
                "tipo": p.get("tipo"), "tipoDescricao": d.get("tipoDescricao"), "numero": int(p["numero"]) if p.get("numero") is not None else None,
                "ano": p.get("ano"), "dataApresentacao": p.get("data"), "ementa": p.get("ementa"), "situacao": p.get("situacao"),
                **({"movimentos": movimentos[p["id_fonte"]]} if movimentos.get(p["id_fonte"]) else {}),
                "emTramitacao": d.get("emTramitacao"), "linkTexto": d.get("linkTexto"), "idsAutores": ids, "idsDeputados": ids, "fonte": p.get("url")}
        coleta = _coleta(armazem, "materias", ano)
        escrever(pasta / f"materias_{ano}.json", {"coletadoEm": coleta.get("coletado_em"), "completaEm": coleta.get("completa_em"),
                                                  "fonte": f"{SITE}/projetos", "materias": materias})

    vistas = [r for r in armazem.ler(CHAVE, "visto") if r["arquivo"] == "tramitacao"]
    if vistas:
        escrever(pasta / "tramitacao_vistas.json", {"coletadoEm": _coleta(armazem, "tramitacao_vistas", None).get("coletado_em"),
                                                    "processos": {r["item"]: r["dia"] for r in sorted(vistas, key=lambda r: r["item"])}})

    contagens = sorted(armazem.ler(CHAVE, "presenca"), key=lambda r: (r["parlamentar"], r["ano"]))
    if contagens:
        escrever(pasta / "presenca.json", {
            "coletadoEm": _coleta(armazem, "presenca", None).get("coletado_em"), "fonte": f"{SITE}/eventos-legislativos",
            "itens": [{"idDeputado": r["parlamentar"], "periodo": str(r["ano"]), "presente": r.get("presencas", 0), "ausente": r.get("ausencias", 0),
                       "licenca": (r.get("detalhes") or {}).get("licenca", 0), "totalSessoes": r.get("sessoes", 0), "fonte": r.get("url")} for r in contagens]})

    sessoes = list(armazem.ler(CHAVE, "presenca_sessao"))
    falhas = [r for r in armazem.ler(CHAVE, "falha") if r["arquivo"] == "presenca"]
    if sessoes or falhas:
        escrever(pasta / "presenca_sessoes.json", {
            "sessoes": {r["id_fonte"]: {"data": r.get("data"), "registros": r.get("registros") or []} for r in sessoes},
            "falhas": {r["item"]: r["dia"] for r in falhas}})

    votacoes = list(armazem.ler(CHAVE, "votacao"))
    votos: dict[str, list] = {}
    for r in _por_ordem(armazem.ler(CHAVE, "voto")):
        votos.setdefault(r["votacao"], []).append([r["parlamentar"], r["voto"]])
    if votacoes:
        escrever(pasta / "votacoes.json", {"fonte": f"{SITE}/ultimas-votacoes", "votacoes": {
            r["id_fonte"]: {"data": r.get("data"), "idMateria": r.get("proposicao"), "aprovada": r.get("resultado") == "Aprovado", "resultado": r.get("resultado"),
                            "sim": (r.get("detalhes") or {}).get("sim"), "nao": (r.get("detalhes") or {}).get("nao"),
                            "abstencoes": (r.get("detalhes") or {}).get("abstencoes"), "votos": votos.get(r["id_fonte"], []), "fonte": r.get("url")}
            for r in votacoes}})
    materias_votadas = list(armazem.ler(CHAVE, "materia_votada"))
    if materias_votadas:
        escrever(pasta / "materias_votadas.json", {r["id_fonte"]: {
            "tipo": r.get("tipo"), "tipoDescricao": r.get("tipo_descricao"), "numero": r.get("numero"), "ano": r.get("ano"), "ementa": r.get("ementa")}
            for r in materias_votadas})

    for ano in armazem.anos(CHAVE, "contrato"):
        escrever(pasta / f"orgao_{ano}.json", {
            "coletadoEm": _coleta(armazem, "orgao", ano).get("coletado_em"), "fonte": f"{pncp.SITE}/contratos",
            "itens": dict(_item_orgao(r) for r in armazem.ler(CHAVE, "contrato", ano))})

    anos_pautas = set(armazem.anos(CHAVE, "sessao")) | set(armazem.anos(CHAVE, "visto")) | set(armazem.anos(CHAVE, "falha"))
    for ano in sorted(a for a in anos_pautas if a is not None):
        itens = {}
        for r in armazem.ler(CHAVE, "sessao", ano):
            d = r.get("detalhes") or {}
            tipo, _, iid = r["id_fonte"].partition("|")
            itens[r["id_fonte"]] = {
                "id": iid, "reuniao": d.get("reuniao"), "tipo": tipo, "titulo": r.get("titulo"), "data": r.get("data"), "arquivos": d.get("arquivos") or [],
                **({"processos": d.get("processos") or [],
                    "idsDeputados": sorted({p["idDeputado"] for p in d.get("processos") or [] if p.get("idDeputado")})} if tipo == "ordem-do-dia" else {}),
                "fonte": r.get("url")}
        lidas = {r["item"]: r["dia"] for r in armazem.ler(CHAVE, "visto", ano) if r["arquivo"] == "pautas"}
        faltas = {r["item"]: r["dia"] for r in armazem.ler(CHAVE, "falha", ano) if r["arquivo"] == "pautas"}
        escrever(pasta / f"pautas_{ano}.json", {"coletadoEm": _coleta(armazem, "pautas", ano).get("coletado_em"), "fonte": f"{SITE}/eventos-legislativos",
                                                "itens": itens, "lidas": lidas, "falhas": faltas})

    por_data: dict[int, dict] = {}
    for r in armazem.ler(CHAVE, "norma"):
        d = r.get("detalhes") or {}
        ano = int(r["data"][:4]) if r.get("data") else r.get("ano")
        por_data.setdefault(ano, {})[r["id_fonte"]] = {
            "tipo": r.get("tipo"), "numero": int(r["numero"]) if r.get("numero") is not None else None, "ano": r.get("ano"), "data": r.get("data"),
            "ementa": r.get("ementa"), "situacao": d.get("situacao"), "idsDeputados": d.get("idsDeputados") or [], "fonte": r.get("url"),
            "idProcesso": d.get("idProcesso")}
    for ano, normas in sorted(por_data.items()):
        escrever(pasta / f"normas_{ano}.json", {"coletadoEm": _coleta(armazem, "normas", ano).get("coletado_em"), "fonte": f"{SITE}/projetos", "normas": normas})

    vistas_normas = [r for r in armazem.ler(CHAVE, "visto") if r["arquivo"] == "normas"]
    if vistas_normas:
        coleta = _coleta(armazem, "normas_vistas", None)
        escrever(pasta / "normas_vistas.json", {
            "coletadoEm": coleta.get("coletado_em"), "completaEm": coleta.get("completa_em"),
            "processos": {r["item"]: {"visto": r["dia"], "arquivado": (r.get("detalhes") or {}).get("arquivado", False),
                                      **({"norma": True} if (r.get("detalhes") or {}).get("norma") else {})}
                          for r in sorted(vistas_normas, key=lambda r: r["item"])}})
