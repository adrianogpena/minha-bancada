"""Ponte com o formato antigo de `dados/estaduais/PA/` para a parte legislativa da ALEPA.

Arquivos: `deputados.json`, `presenca.json`, `votacoes.json`, `materias_votadas.json`, `pautas_<ano>.json` e `leis_<ano>.json`.

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `legislativo.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição na lista; `titular`).
- `presenca` <- `itens` de `presenca.json` (`sessoes` = totalSessoes; `detalhes.licenca`).
- `votacao` <- `votacoes` de `votacoes.json` (`url` = `fonte`; resto em `detalhes`), `voto` <- `votos` de cada votação (`detalhes.ordem` = posição na
  lista), `mes_votacoes` <- `meses`, `proposicao` <- `materias_votadas.json` (a matéria de cada votação, mesmo id).
- `sessao` <- `itens` de `pautas_<ano>.json` e `mes_pautas` <- `meses`; `norma` <- `normas` de `leis_<ano>.json`.
- `coleta_arquivo` <- o `coletadoEm` de cada arquivo (`deputados.json` e `materias_votadas.json` não têm).

`fonte`, `host` e `legislatura` dos arquivos são constantes do coletor. `ligacoes.json` (nome -> deputado) não passa por aqui: a base o guarda em
`base/estaduais-pa/ligacoes.json` e quem monta `nucleo/ligacoes.json` é o `gerar`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.pa import comum, legislativo
from coleta.estaduais.pa.comum import CHAVE, F_ALEPA, F_NORMAS, F_PAUTAS, F_VOTACOES, UF, ler, escrever

ARQUIVOS = ["estaduais/PA/deputados.json", "estaduais/PA/presenca.json", "estaduais/PA/votacoes.json", "estaduais/PA/materias_votadas.json",
            "estaduais/PA/pautas_*.json", "estaduais/PA/leis_*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    deputados = ler(pasta / "deputados.json", {}) or {}
    for ordem, d in enumerate(deputados.get("deputados") or []):
        yield legislativo.parlamentar(str(d["id"]), d.get("fonte"), d["nome"], d.get("nomeCivil"), d.get("partido"), d.get("foto"), d.get("email"), ordem)

    conteudo = ler(pasta / "presenca.json", {}) or {}
    for i in conteudo.get("itens") or []:
        yield legislativo.presenca(str(i["idDeputado"]), i["periodo"], i.get("presente"), i.get("ausente"), i.get("licenca"), i.get("totalSessoes"))
    if conteudo.get("coletadoEm"):
        yield comum.coleta_arquivo(F_ALEPA, "presenca", None, conteudo["coletadoEm"])

    conteudo = ler(pasta / "votacoes.json", {}) or {}
    votacoes = conteudo.get("votacoes") or {}
    for vid, v in votacoes.items():
        yield legislativo.votacao(vid, v)
        yield from legislativo.votos_da_votacao(vid, v)
    for periodo, mes in (conteudo.get("meses") or {}).items():
        yield legislativo.mes_votacoes(periodo, mes.get("lidoEm"), mes.get("lidas") or [])
    if conteudo.get("coletadoEm"):
        yield comum.coleta_arquivo(F_VOTACOES, "votacoes", None, conteudo["coletadoEm"])
    for vid, m in (ler(pasta / "materias_votadas.json", {}) or {}).items():
        yield legislativo.materia(vid, m, (votacoes.get(vid) or {}).get("fonte"))

    for arquivo in sorted(pasta.glob("pautas_*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for i in (conteudo.get("itens") or {}).values():
            yield legislativo.sessao(ano, i)
        for chave, dia in (conteudo.get("meses") or {}).items():
            tipo, periodo = chave.rsplit("|", 1)
            yield legislativo.mes_pautas(tipo, ano, int(periodo[5:7]), dia)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_PAUTAS, "pautas", ano, conteudo["coletadoEm"])

    for arquivo in sorted(pasta.glob("leis_*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for nid, n in (conteudo.get("normas") or {}).items():
            yield legislativo.norma(ano, nid, n)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_NORMAS, "leis", ano, conteudo["coletadoEm"])


def _coletado(armazem, arquivo: str, ano: int | None) -> str | None:
    return next((r["coletado_em"] for r in armazem.ler(CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos da parte legislativa da ALEPA em `destino` (a árvore `dados/`)."""
    from nucleo.armazem import Armazem

    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF

    parlamentares = sorted(armazem.ler(CHAVE, "parlamentar"), key=lambda r: (r.get("detalhes") or {}).get("ordem", 0))
    if parlamentares:
        escrever(pasta / "deputados.json", {
            "fonte": comum.FREQUENCIA_URL, "host": None, "legislatura": comum.LEGISLATURA,
            "deputados": [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
                           "titular": (r.get("detalhes") or {}).get("titular", True), "partido": r.get("partido"), "fonte": r.get("url")}
                          for r in parlamentares]})

    contagens = sorted(armazem.ler(CHAVE, "presenca"), key=lambda r: (f"{r['ano']}-{r['mes']:02d}", r["parlamentar"]))
    if contagens:
        escrever(pasta / "presenca.json", {
            "coletadoEm": _coletado(armazem, "presenca", None), "fonte": comum.FREQUENCIA_URL,
            "itens": [{"idDeputado": r["parlamentar"], "periodo": f"{r['ano']}-{r['mes']:02d}", "presente": r.get("presencas"), "ausente": r.get("ausencias"),
                       "licenca": (r.get("detalhes") or {}).get("licenca"), "totalSessoes": r.get("sessoes"), "fonte": comum.FREQUENCIA_URL}
                      for r in contagens]})

    votos: dict[str, list] = {}
    for r in sorted(armazem.ler(CHAVE, "voto"), key=lambda r: (str(r["parlamentar"]), (r.get("detalhes") or {}).get("ordem", 0))):
        votos.setdefault(r["votacao"], []).append([r["parlamentar"], r.get("voto")])
    registros = {}
    for r in armazem.ler(CHAVE, "votacao"):
        d = r.get("detalhes") or {}
        registros[r["id_fonte"]] = {
            "data": r.get("data"), "idMateria": r["id_fonte"], "aprovada": d.get("aprovada"), "resultado": r.get("resultado"), "sim": d.get("sim"),
            "nao": d.get("nao"), "abstencoes": d.get("abstencoes"), "votos": votos.get(r["id_fonte"], []), "fonte": r.get("url"),
            "idProposicao": d.get("idProposicao"), "idVotacao": d.get("idVotacao"), "turno": d.get("turno"), "autor": d.get("autor"), "sessao": d.get("sessao")}
    meses = {r["id_fonte"]: {"lidoEm": r["lido_em"], "lidas": sorted(r.get("lidas") or [])} for r in armazem.ler(CHAVE, "mes_votacoes")}
    if registros or meses:
        escrever(pasta / "votacoes.json", {"coletadoEm": _coletado(armazem, "votacoes", None), "fonte": comum.VOTACOES_PAGINA, "meses": meses,
                                           "votacoes": registros})
    materias = {r["id_fonte"]: {"tipo": r.get("tipo"), "tipoDescricao": (r.get("detalhes") or {}).get("tipoDescricao"),
                                "numero": int(r["numero"]) if r.get("numero") is not None else None, "ano": r.get("ano"), "ementa": r.get("ementa")}
                for r in armazem.ler(CHAVE, "proposicao")}
    if materias or registros:
        escrever(pasta / "materias_votadas.json", materias)

    for ano in armazem.anos(CHAVE, "sessao"):
        itens = sorted(armazem.ler(CHAVE, "sessao", ano), key=lambda r: (r.get("data") or "", r["id_fonte"]))
        mes = {r["id_fonte"]: r["dia"] for r in armazem.ler(CHAVE, "mes_pautas", ano)}
        escrever(pasta / f"pautas_{ano}.json", {
            "coletadoEm": _coletado(armazem, "pautas", ano), "fonte": comum.PAUTAS_PAGINA, "meses": mes,
            "itens": {r["id_fonte"]: {"id": (r.get("detalhes") or {}).get("id"), "tipo": (r.get("detalhes") or {}).get("tipo"), "titulo": r.get("titulo"),
                                      "data": r.get("data"), "arquivos": (r.get("detalhes") or {}).get("arquivos") or []} for r in itens}})

    for ano in armazem.anos(CHAVE, "norma"):
        escrever(pasta / f"leis_{ano}.json", {
            "coletadoEm": _coletado(armazem, "leis", ano), "fonte": comum.NORMAS_PAGINA,
            "normas": {r["id_fonte"]: {"tipo": r.get("tipo"), "numero": r.get("numero"), "ano": (r.get("detalhes") or {}).get("ano"), "ementa": r.get("ementa"),
                                       "link": (r.get("detalhes") or {}).get("link"), "fonte": (r.get("detalhes") or {}).get("fonte")}
                       for r in sorted(armazem.ler(CHAVE, "norma", ano), key=lambda r: r["id_fonte"])}})
