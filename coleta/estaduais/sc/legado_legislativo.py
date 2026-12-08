"""Ponte com o formato antigo de `dados/estaduais/SC/` para a parte legislativa da Alesc.

Arquivos: `deputados.json`, `presenca.json`, `materias_<ano>.json` e `governo_<ano>.json`.

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `parlamentar` <- `deputados.json` (`detalhes.ordem` guarda a posição, `detalhes.titular`, `detalhes.nomeFonte`). `fonte`, `host` e `legislatura` do arquivo são constantes
  do coletor (`comum.DEPUTADOS_URL`, `None`, `comum.LEGISLATURA`).
- `presenca` <- `itens` de `presenca.json` e `sessao` <- `sessoes` (a presença de cada sessão fica em `detalhes.presencas`).
- `proposicao` "deputado|<chave>" <- `materias` de `materias_<ano>.json` (`vistas` em `detalhes.vista`; `movimentos` em `tramitacao`); "governo|<chave>" <- `materias`
  de `governo_<ano>.json`.
- `coleta_arquivo` <- `coletadoEm` (e `completaEm`) de `presenca.json`, `materias_<ano>.json` e `governo_<ano>.json`.

`ligacoes.json` (nomes -> deputado) é gravado pela base (`Coletor.ligar`) e quem o junta em `nucleo/ligacoes.json` é o `gerar`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.sc import comum
from coleta.estaduais.sc.comum import CHAVE, UF, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/SC/deputados.json", "estaduais/SC/presenca.json", "estaduais/SC/materias_[0-9]*.json", "estaduais/SC/governo_[0-9]*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _arquivos(pasta: Path, padrao: str) -> list[Path]:
    return sorted(a for a in pasta.glob(padrao) if _ano(a) is not None)


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for n, d in enumerate((ler(pasta / "deputados.json", {}) or {}).get("deputados") or []):
        yield comum.parlamentar(d, n)
    presenca = ler(pasta / "presenca.json", None)
    if presenca is not None:
        for codigo, s in (presenca.get("sessoes") or {}).items():
            yield comum.sessao(codigo, s)
        yield from comum.presencas(presenca.get("itens") or [])
        yield comum.coleta_arquivo("presenca", None, presenca.get("coletadoEm"))
    for arquivo in _arquivos(pasta, "materias_*.json"):
        ano, env = _ano(arquivo), ler(arquivo, {}) or {}
        vistas = env.get("vistas") or {}
        for chave, m in (env.get("materias") or {}).items():
            yield comum.proposicao(chave, m, "deputado", ano, vistas.get(chave))
            yield from comum.tramitacoes(chave, m, ano)
        yield comum.coleta_arquivo("materias", ano, env.get("coletadoEm"), env.get("completaEm"))
    for arquivo in _arquivos(pasta, "governo_*.json"):
        ano, env = _ano(arquivo), ler(arquivo, {}) or {}
        for chave, m in (env.get("materias") or {}).items():
            yield comum.proposicao(chave, m, "governo", ano)
        yield comum.coleta_arquivo("governo", ano, env.get("coletadoEm"))


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos do legislativo da Alesc em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF
    coletas = {(r["arquivo"], r.get("ano")): r for r in armazem.ler(CHAVE, "coleta_arquivo")}

    parlamentares = comum.por_ordem(armazem.ler(CHAVE, "parlamentar"))
    if parlamentares:
        comum.escrever(pasta / "deputados.json", {"fonte": comum.DEPUTADOS_URL, "host": None, "legislatura": parlamentares[0].get("legislatura") or comum.LEGISLATURA,
                                                  "deputados": [comum.item_deputado(r) for r in parlamentares]})

    sessoes, presencas = comum.sessoes_gravadas(armazem), list(armazem.ler(CHAVE, "presenca"))
    if sessoes or presencas or ("presenca", None) in coletas:
        comum.escrever(pasta / "presenca.json", {"coletadoEm": coletas.get(("presenca", None), {}).get("coletado_em"), "fonte": comum.SESSOES_URL,
                                                 "itens": sorted((comum.item_presenca(r) for r in presencas), key=comum.ordem_presenca), "sessoes": sessoes})

    anos_proposicao = set(armazem.anos(CHAVE, "proposicao"))
    for arquivo, anos in (("materias", anos_proposicao | {a for (n, a) in coletas if n == "materias"}), ("governo", anos_proposicao | {a for (n, a) in coletas if n == "governo"})):
        for ano in sorted(a for a in anos if a is not None):
            materias, governo, vistas = comum.materias_de(armazem, ano)
            coleta = coletas.get((arquivo, ano), {})
            if arquivo == "materias" and (materias or coleta):
                comum.escrever(pasta / f"materias_{ano}.json", {"coletadoEm": coleta.get("coletado_em"), "completaEm": coleta.get("completa_em"),
                                                                "fonte": comum.PROPOSICOES_URL, "materias": materias, "vistas": vistas})
            elif arquivo == "governo" and (governo or coleta):
                comum.escrever(pasta / f"governo_{ano}.json", {"coletadoEm": coleta.get("coletado_em"), "fonte": comum.PROPOSICOES_URL, "materias": governo})

