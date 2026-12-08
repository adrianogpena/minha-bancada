"""Ponte com o formato antigo de `dados/estaduais/SP/` para a parte legislativa da Alesp.

Arquivos: `deputados.json`, `materias_<ano>.json`, `presenca.json`, `normas_<ano>.json`, `normas_vistas.json` e `pautas_<ano>.json`.

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `legislativo.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição na lista; `detalhes.idAutor` não vai para o arquivo antigo, que não o tem).
- `proposicao` <- `materias` de `materias_<ano>.json` (`url` = `fonte`; `data` = dataApresentacao).
- `presenca` <- `itens` de `presenca.json` (mês: `AAAA-MM`; total do ano: `AAAA`, sem `mes`; `sessoes` = totalSessoes; `detalhes.licenca`).
- `norma` <- `normas` de `normas_<ano>.json`; `norma_vista` <- `processos` de `normas_vistas.json`.
- `sessao` <- `itens` de `pautas_<ano>.json`; `sessao_lida` <- `lidas` e `falhas` do mesmo arquivo.
- `coleta_arquivo` <- o `coletadoEm` de cada arquivo (`deputados.json` não tem).

`fonte`, `host` e `legislatura` de `deputados.json` e a `fonte` dos demais arquivos são constantes do coletor. `ligacoes.json` não passa por aqui:
a base o guarda em `base/estaduais-sp/ligacoes.json` e quem monta `nucleo/ligacoes.json` é o `gerar`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.sp import comum, legislativo
from coleta.estaduais.sp.comum import CHAVE, F_API, F_NORMAS, F_PROCESSO, F_PROPOSITURAS, F_SESSOES, UF, escrever, ler

ARQUIVOS = ["estaduais/SP/deputados.json", "estaduais/SP/materias_*.json", "estaduais/SP/presenca.json", "estaduais/SP/normas_*.json",
            "estaduais/SP/pautas_*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    deputados = ler(pasta / "deputados.json", {}) or {}
    for ordem, d in enumerate(deputados.get("deputados") or []):
        yield legislativo.parlamentar(str(d["id"]), d.get("fonte"), d["nome"], d.get("nomeCivil"), d.get("partido"), d.get("foto"), d.get("email"), ordem)

    for arquivo in sorted(pasta.glob("materias_*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for doc, m in (conteudo.get("materias") or {}).items():
            yield legislativo.proposicao(ano, doc, m)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_PROPOSITURAS, "materias", ano, conteudo["coletadoEm"])

    conteudo = ler(pasta / "presenca.json", {}) or {}
    for i in conteudo.get("itens") or []:
        yield legislativo.presenca(str(i["idDeputado"]), i["periodo"], i.get("presente"), i.get("ausente"), i.get("licenca"), i.get("totalSessoes"))
    if conteudo.get("coletadoEm"):
        yield comum.coleta_arquivo(F_API, "presenca", None, conteudo["coletadoEm"])

    for arquivo in sorted(pasta.glob("normas_*.json")):
        if arquivo.stem == "normas_vistas":
            continue
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for nid, n in (conteudo.get("normas") or {}).items():
            yield legislativo.norma(ano, nid, n)
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_PROCESSO, "normas", ano, conteudo["coletadoEm"])
    conteudo = ler(pasta / "normas_vistas.json", {}) or {}
    for pid, dia in (conteudo.get("processos") or {}).items():
        yield legislativo.NormaVista(fonte_id=F_NORMAS, id_fonte=str(pid), url=f"{comum.API}/processo", dia=dia)
    if conteudo.get("coletadoEm"):
        yield comum.coleta_arquivo(F_NORMAS, "normas_vistas", None, conteudo["coletadoEm"])

    for arquivo in sorted(pasta.glob("pautas_*.json")):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for i in (conteudo.get("itens") or {}).values():
            yield legislativo.sessao(ano, i)
        for rid in sorted(set(conteudo.get("lidas") or {}) | set(conteudo.get("falhas") or {})):
            yield legislativo.sessao_lida(ano, rid, (conteudo.get("lidas") or {}).get(rid), (conteudo.get("falhas") or {}).get(rid))
        if conteudo.get("coletadoEm"):
            yield comum.coleta_arquivo(F_SESSOES, "pautas", ano, conteudo["coletadoEm"])


def _coletado(armazem, arquivo: str, ano: int | None) -> str | None:
    return next((r["coletado_em"] for r in armazem.ler(CHAVE, "coleta_arquivo", ano) if r["arquivo"] == arquivo), None)


def _anos_da_coleta(armazem, arquivo: str) -> set[int]:
    return {r["ano"] for r in armazem.ler(CHAVE, "coleta_arquivo") if r["arquivo"] == arquivo and r.get("ano") is not None}


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos da parte legislativa da Alesp em `destino` (a árvore `dados/`)."""
    from nucleo.armazem import Armazem

    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF

    parlamentares = sorted(armazem.ler(CHAVE, "parlamentar"), key=lambda r: (r.get("detalhes") or {}).get("ordem", 0))
    if parlamentares:
        escrever(pasta / "deputados.json", {
            "fonte": comum.DEPUTADOS_PAGINA, "host": None, "legislatura": comum.LEGISLATURA,
            "deputados": [{"id": r["id_fonte"], "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"), "email": r.get("email"),
                           "titular": True, "partido": r.get("partido"), "fonte": r.get("url")} for r in parlamentares]})

    for ano in sorted(set(armazem.anos(CHAVE, "proposicao")) | _anos_da_coleta(armazem, "materias")):
        escrever(pasta / f"materias_{ano}.json", {
            "coletadoEm": _coletado(armazem, "materias", ano), "fonte": comum.DADOS_ABERTOS,
            "materias": {r["id_fonte"]: legislativo.materia_antiga(r) for r in sorted(armazem.ler(CHAVE, "proposicao", ano), key=lambda r: r["id_fonte"])}})

    contagens = list(armazem.ler(CHAVE, "presenca"))
    if contagens:
        contagens.sort(key=lambda r: (r["ano"], r.get("mes") is None, r["parlamentar"], r.get("mes") or 0))
        escrever(pasta / "presenca.json", {
            "coletadoEm": _coletado(armazem, "presenca", None), "fonte": comum.PRESENCA_PAGINA,
            "itens": [{"idDeputado": r["parlamentar"], "periodo": f"{r['ano']}-{r['mes']:02d}" if r.get("mes") else str(r["ano"]), "presente": r.get("presencas"),
                       "ausente": r.get("ausencias"), "licenca": (r.get("detalhes") or {}).get("licenca"), "totalSessoes": r.get("sessoes"),
                       "fonte": comum.PRESENCA_PAGINA} for r in contagens]})

    for ano in sorted(set(armazem.anos(CHAVE, "norma")) | _anos_da_coleta(armazem, "normas")):
        escrever(pasta / f"normas_{ano}.json", {
            "coletadoEm": _coletado(armazem, "normas", ano), "fonte": comum.NORMAS_PAGINA,
            "normas": {r["id_fonte"]: legislativo.norma_antiga(r) for r in sorted(armazem.ler(CHAVE, "norma", ano), key=lambda r: r["id_fonte"])}})
    vistas = {r["id_fonte"]: r["dia"] for r in armazem.ler(CHAVE, "norma_vista")}
    if vistas:
        escrever(pasta / "normas_vistas.json", {"coletadoEm": _coletado(armazem, "normas_vistas", None), "processos": vistas})

    for ano in sorted(set(armazem.anos(CHAVE, "sessao")) | set(armazem.anos(CHAVE, "sessao_lida")) | _anos_da_coleta(armazem, "pautas")):
        lidas = {r["id_fonte"]: r["lida_em"] for r in armazem.ler(CHAVE, "sessao_lida", ano) if r.get("lida_em")}
        falhas = {r["id_fonte"]: r["falha_em"] for r in armazem.ler(CHAVE, "sessao_lida", ano) if r.get("falha_em")}
        escrever(pasta / f"pautas_{ano}.json", {
            "coletadoEm": _coletado(armazem, "pautas", ano), "fonte": comum.PAUTAS_PAGINA, "lidas": lidas, "falhas": falhas,
            "itens": {r["id_fonte"]: legislativo.item_antigo(r) for r in sorted(armazem.ler(CHAVE, "sessao", ano), key=lambda r: r["id_fonte"])}})
