"""Ponte com o formato antigo de `dados/estaduais/<UF>/` das Assembleias com SAPL (as UFs das fontes `sapl_estadual_<UF>` do YAML).

Arquivos por UF: `deputados.json` ({host, legislatura, deputados}), `materias_<ano>.json` ({coletadoEm, materias, vistas}), `votacoes.json`
({votacoes}) e `materias_votadas.json` ({id da matéria: {tipo, tipoDescricao, numero, ano, ementa}}).

Mapa (entidade do novo armazém <- arquivo antigo; as chaves de `detalhes` estão em `legislativo.py`):
- `parlamentar` <- `deputados` (`id` = `id_fonte`; `detalhes.titular`, `detalhes.ordem`; `legislatura` do arquivo; `host` sai da `url`).
- `proposicao` <- `materias` de `materias_<ano>.json` (`idsDeputados` = `autores`; `idsAutores`, `tipoDescricao`, `emTramitacao`, `linkTexto` em `detalhes`),
  `tramitacao` <- `movimentos`, `visto` <- `vistas`, `coleta_arquivo` <- `coletadoEm`.
- `votacao` e `voto` <- `votacoes.json` (`aprovada`, `sim`, `nao`, `abstencoes` em `detalhes`; `detalhes.ordem` do voto é a posição em `votos`).
- `materia_votada` <- `materias_votadas.json`.

O que o arquivo antigo não guardava (`url` e `casa` dos registros) sai do host do YAML e da UF.
`ligacoes.json` não existe para estas UFs: o SAPL já traz o id do deputado em cada registro.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.sapl import comum, legislativo
from coleta.estaduais.sapl.comum import CHAVE, UFS, escrever, ler
from nucleo.armazem import Armazem

ARQUIVOS = [f"estaduais/{uf}/{nome}" for uf in UFS for nome in ("deputados.json", "materias_[0-9]*.json", "votacoes.json", "materias_votadas.json")]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def migrar(dados: Path) -> Iterator:
    hosts = comum.assembleias()
    for uf in UFS:
        pasta = Path(dados) / "estaduais" / uf
        antigo = ler(pasta / "deputados.json", {}) or {}
        host = antigo.get("host") or hosts[uf]
        for i, d in enumerate(antigo.get("deputados") or []):
            yield legislativo.parlamentar(uf, host, d, i, antigo.get("legislatura"))
        nomes = {str(d["id"]): d["nome"] for d in antigo.get("deputados") or [] if d.get("nome")}

        for arquivo in sorted(a for a in pasta.glob("materias_*.json") if _ano(a) is not None):
            ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
            for mid, m in (conteudo.get("materias") or {}).items():
                yield legislativo.proposicao(uf, host, ano, mid, m, nomes)
                yield from legislativo.tramitacoes(uf, host, ano, mid, m.get("movimentos") or [])
            for mid, dia in (conteudo.get("vistas") or {}).items():
                yield comum.visto(uf, ano, mid, dia)
            if conteudo.get("coletadoEm"):
                yield comum.coleta_arquivo(uf, ano, conteudo["coletadoEm"])

        for vid, v in ((ler(pasta / "votacoes.json", {}) or {}).get("votacoes") or {}).items():
            yield from legislativo.registros_da_votacao(uf, host, vid, v)

        for mid, m in (ler(pasta / "materias_votadas.json", {}) or {}).items():
            yield comum.MateriaVotada(fonte_id=comum.fonte_id(uf), id_fonte=str(mid), url=comum.link_materia(host, mid), ano=m.get("ano"), tipo=m.get("tipo"),
                                      tipo_descricao=m.get("tipoDescricao"), numero=m.get("numero"), ementa=m.get("ementa"))


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos das Assembleias com SAPL em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    for uf in UFS:
        pasta = Path(destino) / "estaduais" / uf

        deputados = sorted(comum.da_uf(armazem, uf, "parlamentar"), key=lambda r: (r.get("detalhes") or {}).get("ordem", 0))
        if deputados:
            host = deputados[0]["url"].split("/")[2]
            escrever(pasta / "deputados.json", {
                "host": host, "legislatura": legislativo._numero(deputados[0].get("legislatura")),
                "deputados": [{"id": legislativo._numero(r["id_fonte"]), "nome": r["nome"], "nomeCivil": r.get("nome_civil"), "foto": r.get("foto"),
                               "email": r.get("email"), "titular": (r.get("detalhes") or {}).get("titular")} for r in deputados]})

        anos = set(armazem.anos(CHAVE, "proposicao")) | set(armazem.anos(CHAVE, "coleta_arquivo"))
        for ano in sorted(anos):
            conteudo = legislativo.arquivo_materias(armazem, uf, ano)
            if conteudo:
                escrever(pasta / f"materias_{ano}.json", conteudo)

        votacoes = legislativo.arquivo_votacoes(armazem, uf)
        if votacoes:
            escrever(pasta / "votacoes.json", {"votacoes": votacoes})

        votadas = comum.da_uf(armazem, uf, "materia_votada")
        if votadas:
            escrever(pasta / "materias_votadas.json", {r["id_fonte"]: {
                "tipo": r.get("tipo"), "tipoDescricao": r.get("tipo_descricao"), "numero": r.get("numero"), "ano": r.get("ano"), "ementa": r.get("ementa")}
                for r in votadas})
