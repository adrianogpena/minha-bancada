"""Ponte com o formato antigo de `dados/estaduais/BA/` para a parte legislativa da ALBA.

Arquivos: `deputados.json`, `materias_<ano>.json`, `presenca.json`, `emendas_<ano>.json` e `pagamentos_<ano>.json`.

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `legislativo.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição na lista; `titular`).
- `proposicao` <- `materias_<ano>.json` (`materias`; `detalhes`: tipoDescricao, linkTexto, idsAutores, idsDeputados, emTramitacao), `tramitacao` <-
  `movimentos` de cada matéria, `vista_proposicao` <- `vistas` (arquivo sem `vistas`: o `coletadoEm` vale para todas as matérias).
- `presenca` <- `itens` de `presenca.json` (`detalhes.licenca`), `sessao` <- `lidas`.
- `emenda` <- `emendas_<ano>.json` e `transferencia` <- `pagamentos_<ano>.json` (`detalhes.ordem` guarda a posição no arquivo).
- `coleta_arquivo` <- o `coletadoEm` de cada arquivo (`deputados.json` não tem).

`ligacoes.json` (tabela de ligação nome -> deputado) não passa por aqui: a base a guarda em `base/estaduais-ba/ligacoes.json` e quem monta
`nucleo/ligacoes.json` é o `gerar`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.ba import comum
from coleta.estaduais.ba.comum import (
    CASA, CHAVE, EMENDAS_PAGINA, F_DEPUTADOS, F_EMENDAS, F_FREQUENCIA, F_PROPOSICOES, LEGISLATURA, LISTA_URL, PROPOSICAO, PROPOSICOES, SESSOES, UF, ler,
    escrever)
from coleta.estaduais.ba.legislativo import Vista, emenda, pagamento, periodo_de, presenca, sessao_lida
from nucleo.armazem import Armazem
from nucleo.esquemas import Autor, Parlamentar, Proposicao, Tramitacao

ARQUIVOS = ["estaduais/BA/deputados.json", "estaduais/BA/materias_*.json", "estaduais/BA/presenca.json", "estaduais/BA/emendas_*.json",
            "estaduais/BA/pagamentos_*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _proposicao(chave: str, m: dict, nomes: dict) -> tuple[Proposicao, list[Tramitacao]]:
    url = m.get("fonte")
    ids = [str(i) for i in m.get("idsAutores") or []]
    proposicao = Proposicao(
        fonte_id=F_PROPOSICOES, id_fonte=chave, url=url, casa=CASA, tipo=m.get("tipo"), numero=None if m.get("numero") is None else str(m["numero"]),
        ano=m.get("ano"), ementa=m.get("ementa"), data=m.get("dataApresentacao"), situacao=m.get("situacao"),
        autores=[Autor(nome=nomes.get(i, i), id_fonte=i) for i in ids],
        detalhes={"tipoDescricao": m.get("tipoDescricao"), "linkTexto": m.get("linkTexto"), "idsAutores": m.get("idsAutores") or [],
                  "idsDeputados": m.get("idsDeputados") or [], "emTramitacao": m.get("emTramitacao")})
    tramitacao = [Tramitacao(fonte_id=F_PROPOSICOES, id_fonte=f"{chave}#{i:04d}", url=url, proposicao=chave, casa=CASA, ano=m.get("ano"),
                             data=mov.get("data"), descricao=mov.get("texto")) for i, mov in enumerate(m.get("movimentos") or [])]
    return proposicao, tramitacao


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / "BA"
    deputados = ler(pasta / "deputados.json", {}) or {}
    for i, d in enumerate(deputados.get("deputados") or []):
        yield Parlamentar(fonte_id=F_DEPUTADOS, id_fonte=str(d["id"]), url=d.get("fonte"), casa=CASA, uf=UF, nome=d["nome"], nome_civil=d.get("nomeCivil"),
                          partido=d.get("partido"), foto=d.get("foto"), legislatura=deputados.get("legislatura"), email=d.get("email"),
                          detalhes={"titular": d.get("titular", True), "ordem": i})
    nomes = {str(d["id"]): d["nome"] for d in deputados.get("deputados") or []}

    for arquivo in sorted(pasta.glob("materias_*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        materias = conteudo.get("materias") or {}
        vistas = {c: conteudo.get("coletadoEm") for c in materias}
        vistas.update(conteudo.get("vistas") or {})
        for chave, m in materias.items():
            proposicao, tramitacao = _proposicao(chave, m, nomes)
            yield proposicao
            yield from tramitacao
        for chave, dia in vistas.items():
            if dia:
                yield Vista(fonte_id=F_PROPOSICOES, id_fonte=chave, ano=ano, dia=dia)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_PROPOSICOES, "materias", ano, conteudo["coletadoEm"])

    conteudo = ler(pasta / "presenca.json", {}) or {}
    for id_sessao, data in (conteudo.get("lidas") or {}).items():
        yield sessao_lida(id_sessao, data)
    for item in conteudo.get("itens") or []:
        yield presenca((str(item["idDeputado"]), item["periodo"]), [item.get("presente", 0), item.get("ausente", 0)], item.get("licenca", 0))
    if conteudo.get("coletadoEm"):
        yield comum.coleta_arquivo(F_FREQUENCIA, "presenca", None, conteudo["coletadoEm"])

    for arquivo in sorted(pasta.glob("emendas_*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for n, item in enumerate(conteudo.get("itens") or []):
            yield emenda(item, n)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_EMENDAS, "emendas", ano, conteudo["coletadoEm"])

    for arquivo in sorted(pasta.glob("pagamentos_*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for n, item in enumerate(conteudo.get("itens") or []):
            yield pagamento(item, n)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_EMENDAS, "pagamentos", ano, conteudo["coletadoEm"])


def _por_ordem(registros) -> list[dict]:
    return sorted(registros, key=lambda r: ((r.get("detalhes") or {}).get("ordem", 0), r["id_fonte"]))


def _coletado(armazem: Armazem, arquivo: str, ano: int | None) -> str | None:
    return next((r["coletado_em"] for r in armazem.ler(CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos da parte legislativa da ALBA em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / "BA"

    parlamentares = _por_ordem(armazem.ler(CHAVE, "parlamentar"))
    if parlamentares:
        escrever(pasta / "deputados.json", {
            "fonte": LISTA_URL, "host": None, "legislatura": parlamentares[0].get("legislatura") or LEGISLATURA,
            "deputados": [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
                           "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}
                          for r in parlamentares]})

    anos = sorted(set(armazem.anos(CHAVE, "proposicao")) | set(armazem.anos(CHAVE, "vista_proposicao")))
    for ano in anos:
        movimentos: dict[str, list] = {}
        for t in sorted(armazem.ler(CHAVE, "tramitacao", ano), key=lambda r: r["id_fonte"]):
            movimentos.setdefault(t["proposicao"], []).append({"data": t.get("data"), "texto": t.get("descricao")})
        materias = {}
        for p in armazem.ler(CHAVE, "proposicao", ano):
            d = p.get("detalhes") or {}
            materias[p["id_fonte"]] = {
                "tipo": p.get("tipo"), "tipoDescricao": d.get("tipoDescricao"), "numero": int(p["numero"]) if p.get("numero") is not None else None,
                "ano": p.get("ano"), "dataApresentacao": p.get("data"), "ementa": p.get("ementa"), "situacao": p.get("situacao"),
                **({"movimentos": movimentos[p["id_fonte"]]} if movimentos.get(p["id_fonte"]) else {}),
                "emTramitacao": d.get("emTramitacao"), "linkTexto": d.get("linkTexto"), "idsAutores": d.get("idsAutores") or [],
                "idsDeputados": d.get("idsDeputados") or [], "fonte": p.get("url")}
        escrever(pasta / f"materias_{ano}.json", {
            "coletadoEm": _coletado(armazem, "materias", ano), "fonte": PROPOSICOES, "materias": materias,
            "vistas": {v["id_fonte"]: v["dia"] for v in armazem.ler(CHAVE, "vista_proposicao", ano)}})

    contagens = sorted(armazem.ler(CHAVE, "presenca"), key=lambda r: (r["parlamentar"], periodo_de(r["ano"], r.get("mes"))))
    lidas = {r["id_fonte"]: r["data"] for r in armazem.ler(CHAVE, "sessao")}
    if contagens or lidas:
        escrever(pasta / "presenca.json", {
            "coletadoEm": _coletado(armazem, "presenca", None), "fonte": SESSOES, "lidas": dict(sorted(lidas.items())),
            "itens": [{"idDeputado": r["parlamentar"], "periodo": periodo_de(r["ano"], r.get("mes")), "presente": r.get("presencas", 0),
                       "ausente": r.get("ausencias", 0), "licenca": (r.get("detalhes") or {}).get("licenca", 0),
                       "totalSessoes": r.get("sessoes", 0), "fonte": SESSOES} for r in contagens]})

    for ano in armazem.anos(CHAVE, "emenda"):
        escrever(pasta / f"emendas_{ano}.json", {
            "coletadoEm": _coletado(armazem, "emendas", ano), "fonte": EMENDAS_PAGINA,
            "itens": [{"idDeputado": r["autor"], "ano": r.get("ano"), "objeto": (r.get("detalhes") or {}).get("objeto"),
                       "orgao": (r.get("detalhes") or {}).get("orgao"), "unidade": (r.get("detalhes") or {}).get("unidade"), "numero": r.get("numero"),
                       "orcado": (r.get("detalhes") or {}).get("orcado"), "empenhado": r.get("valor_empenhado"),
                       "liquidado": (r.get("detalhes") or {}).get("liquidado"), "pago": r.get("valor_pago"), "fonte": r.get("url")}
                      for r in _por_ordem(armazem.ler(CHAVE, "emenda", ano))]})

    for ano in armazem.anos(CHAVE, "transferencia"):
        escrever(pasta / f"pagamentos_{ano}.json", {
            "coletadoEm": _coletado(armazem, "pagamentos", ano), "fonte": EMENDAS_PAGINA,
            "itens": [{"numero": (r.get("detalhes") or {}).get("numero"), "data": r.get("data"), "credor": r.get("destino"), "valor": r.get("valor"),
                       "objeto": r.get("finalidade"), "empenho": (r.get("detalhes") or {}).get("empenho"),
                       "efetivado": (r.get("detalhes") or {}).get("efetivado")} for r in _por_ordem(armazem.ler(CHAVE, "transferencia", ano))]})
