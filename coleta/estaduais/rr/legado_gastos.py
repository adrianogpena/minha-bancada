"""Ponte com o formato antigo de `dados/estaduais/RR/` para os gastos da Assembleia de Roraima.

Arquivos: `verbas_<ano>.json`, `diarias_<ano>.json`, `gabinete.json`, `orgao_<ano>.json`, `licitacoes_<ano>.json` e `pncp_<ano>.json`.

Mapa (as chaves de `detalhes` estão em `gastos.py`):
- `despesa` `tipo` "verba" <- `itens` de `verbas_<ano>.json` e `tipo` "diaria" <- `itens` de `diarias_<ano>.json` (`detalhes.ordem` guarda a posição; os dois tipos
  dividem o arquivo `despesa` do ano).
- `servidor` <- `itens` de `gabinete.json` (o `id` `srv_` se refaz com `FONTE_ID` e a matrícula).
- `contrato` <- `itens` de `orgao_<ano>.json` (`ctr_` de `FONTE_ID_contrato` e o `idFonte`), de `licitacoes_<ano>.json` (`lic_` de `FONTE_ID_<tipo>` e o `idFonte`) e
  de `pncp_<ano>.json` (`FONTE_PNCP`); os três dividem o arquivo `contrato` do ano e se distinguem pelo `fonte_id`.
- `coleta_arquivo` <- `coletadoEm` de cada arquivo (e `mesesColetados`, `referencia`); `ligacoes.json` não passa por aqui: a base o guarda em
  `base/estaduais-rr/ligacoes.json` e quem monta `nucleo/ligacoes.json` é o `gerar`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.rr import comum, gastos
from coleta.estaduais.rr.comum import CHAVE, F_CONTRATOS, F_LICITACOES, F_PNCP, UF
from coleta.estaduais.rr.gastos import ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/RR/verbas_[0-9]*.json", "estaduais/RR/diarias_[0-9]*.json", "estaduais/RR/gabinete.json", "estaduais/RR/orgao_[0-9]*.json",
            "estaduais/RR/licitacoes_[0-9]*.json", "estaduais/RR/pncp_[0-9]*.json"]


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _arquivos(pasta: Path, padrao: str) -> list[Path]:
    return sorted(a for a in pasta.glob(padrao) if _ano(a) is not None)


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for arquivo in _arquivos(pasta, "verbas_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        itens = conteudo.get("itens") or []
        yield from gastos.despesas_verba(itens, ano)
        yield gastos.coleta_arquivo("verbas", ano, conteudo.get("coletadoEm"), meses=conteudo.get("mesesColetados") or [])
    for arquivo in _arquivos(pasta, "diarias_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        itens = conteudo.get("itens") or []
        yield from gastos.despesas_diaria(itens, ano)
        yield gastos.coleta_arquivo("diarias", ano, conteudo.get("coletadoEm"), pastas=sorted({gastos.pasta_da_diaria(i) for i in itens} - {""}))
    gabinete = ler(pasta / "gabinete.json", None)
    if gabinete is not None:
        for item in gabinete.get("itens") or []:
            yield gastos.servidor(item)
        yield gastos.coleta_arquivo("gabinete", None, gabinete.get("coletadoEm"), referencia=gabinete.get("referencia"))
    for arquivo in _arquivos(pasta, "orgao_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield gastos.contrato(item, ano)
        yield gastos.coleta_arquivo("orgao", ano, conteudo.get("coletadoEm"))
    for arquivo in _arquivos(pasta, "licitacoes_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield gastos.licitacao(item, ano)
        yield gastos.coleta_arquivo("licitacoes", ano, conteudo.get("coletadoEm"), referencia=conteudo.get("referencia") or {})
    for arquivo in _arquivos(pasta, "pncp_*.json"):
        ano, conteudo = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (conteudo.get("itens") or {}).values():
            yield gastos.contrato_pncp(item, ano)
        yield gastos.coleta_arquivo("pncp", ano, conteudo.get("coletadoEm"))


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de gastos da Assembleia de Roraima em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF
    coletas = {(r["arquivo"], r.get("ano")): r for r in armazem.ler(CHAVE, "coleta_arquivo")}

    def anos(arquivo: str, anos_dos_registros) -> list[int]:
        return sorted({a for (n, a) in coletas if n == arquivo and a is not None} | set(anos_dos_registros))

    def detalhes(arquivo: str, ano: int | None) -> dict:
        return (coletas.get((arquivo, ano), {}).get("detalhes")) or {}

    despesas = {a: list(armazem.ler(CHAVE, "despesa", a)) for a in armazem.anos(CHAVE, "despesa")}
    for nome, tipo, pagina in (("verbas", "verba", comum.VERBAS_PAGINA), ("diarias", "diaria", comum.DIARIAS_PAGINA)):
        do_tipo = {a: [d for d in rs if d["tipo"] == tipo] for a, rs in despesas.items()}
        for ano in anos(nome, (a for a, rs in do_tipo.items() if rs)):
            envelope = {"coletadoEm": coletas.get((nome, ano), {}).get("coletado_em"), "fonte": pagina,
                        "itens": gastos.itens_gravados_de(do_tipo.get(ano, []), tipo)}
            if nome == "verbas":
                envelope["mesesColetados"] = detalhes(nome, ano).get("meses") or []
            gastos.escrever(pasta / f"{nome}_{ano}.json", envelope)

    servidores = list(armazem.ler(CHAVE, "servidor"))
    if servidores or ("gabinete", None) in coletas:
        gastos.escrever(pasta / "gabinete.json", {"coletadoEm": coletas.get(("gabinete", None), {}).get("coletado_em"),
                                                  "referencia": detalhes("gabinete", None).get("referencia"), "fonte": comum.GESTAO_PAGINA,
                                                  "itens": sorted((gastos.item_servidor(r) for r in servidores), key=gastos.ordem_gabinete)})

    contratos_do_ano = {a: list(armazem.ler(CHAVE, "contrato", a)) for a in armazem.anos(CHAVE, "contrato")}
    for nome, fonte_id, pagina, item in (("orgao", F_CONTRATOS, comum.CONTRATOS_PAGINA, gastos.item_contrato),
                                         ("licitacoes", F_LICITACOES, comum.LICITACOES_PAGINA, gastos.item_licitacao),
                                         ("pncp", F_PNCP, gastos.PAGINA_PNCP, gastos.item_contrato_pncp)):
        existentes = {a: [r for r in rs if r["fonte_id"] == fonte_id] for a, rs in contratos_do_ano.items()}
        for ano in anos(nome, (a for a, rs in existentes.items() if rs)):
            envelope = {"coletadoEm": coletas.get((nome, ano), {}).get("coletado_em"), "fonte": pagina,
                        "itens": dict(item(r) for r in sorted(existentes.get(ano, []), key=lambda r: r["id_fonte"]))}
            if nome == "licitacoes":
                envelope["referencia"] = detalhes(nome, ano).get("referencia") or {}
            gastos.escrever(pasta / f"{nome}_{ano}.json", envelope)
