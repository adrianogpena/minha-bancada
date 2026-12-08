"""Ponte com o formato antigo de `dados/estaduais/SC/` para os gastos da Alesc.

Arquivos: `remuneracao_<ano>.json`, `verbas_<ano>.json`, `diarias_<ano>.json`, `gabinete.json`, `orgao_<ano>.json` e `regras_ressarcimento.json`.

Mapa (as chaves de `detalhes` estão em `comum.py`):
- `despesa` `tipo` "remuneracao" <- `itens` de `remuneracao_<ano>.json`, "verba" <- `verbas_<ano>.json` e "diaria" <- `diarias_<ano>.json` (`detalhes.ordem` guarda a
  posição; os três tipos dividem o arquivo `despesa` do ano).
- `servidor` <- `itens` de `gabinete.json`.
- `contrato` <- `itens` de `orgao_<ano>.json` (o `id` `ctr_` se refaz com `FONTE_ID`, o tipo antigo e o `idFonte`).
- `norma` <- `documentos` de `regras_ressarcimento.json` (o ato atual é refeito por `comum.regra_da_cota`).
- `coleta_arquivo` <- `coletadoEm` de `remuneracao`, `verbas`, `diarias`, `orgao` (por ano) e `gabinete`.
"""

from collections.abc import Iterator
from pathlib import Path

from coleta.estaduais.sc import comum
from coleta.estaduais.sc.comum import CHAVE, UF, ler
from nucleo.armazem import Armazem

ARQUIVOS = ["estaduais/SC/remuneracao_[0-9]*.json", "estaduais/SC/verbas_[0-9]*.json", "estaduais/SC/diarias_[0-9]*.json", "estaduais/SC/gabinete.json",
            "estaduais/SC/orgao_[0-9]*.json", "estaduais/SC/regras_ressarcimento.json"]
DESPESAS = (("remuneracao", "remuneracao", comum.DEPUTADOS_URL), ("verbas", "verba", comum.GABINETES_PAGINA), ("diarias", "diaria", comum.DIARIAS_PAGINA))


def _ano(arquivo: Path) -> int | None:
    sufixo = arquivo.stem.rsplit("_", 1)[-1]
    return int(sufixo) if sufixo.isdigit() else None


def _arquivos(pasta: Path, padrao: str) -> list[Path]:
    return sorted(a for a in pasta.glob(padrao) if _ano(a) is not None)


def migrar(dados: Path) -> Iterator:
    pasta = Path(dados) / "estaduais" / UF
    for nome, tipo, _ in DESPESAS:
        for arquivo in _arquivos(pasta, f"{nome}_*.json"):
            ano, env = _ano(arquivo), ler(arquivo, {}) or {}
            yield from comum.ITENS[tipo][0](env.get("itens") or [], ano)
            yield comum.coleta_arquivo(nome, ano, env.get("coletadoEm"))
    gabinete = ler(pasta / "gabinete.json", None)
    if gabinete is not None:
        for item in gabinete.get("itens") or []:
            yield comum.servidor(item)
        yield comum.coleta_arquivo("gabinete", None, gabinete.get("coletadoEm"))
    for arquivo in _arquivos(pasta, "orgao_*.json"):
        ano, env = _ano(arquivo), ler(arquivo, {}) or {}
        for item in (env.get("itens") or {}).values():
            yield comum.contrato(item, ano)
        yield comum.coleta_arquivo("orgao", ano, env.get("coletadoEm"))
    regras = ler(pasta / "regras_ressarcimento.json", None)
    if regras is not None:
        for n, doc in enumerate(regras.get("documentos") or []):
            yield comum.norma(doc, n)


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de gastos da Alesc em `destino` (a árvore `dados/`)."""
    armazem = Armazem(Path(base))
    pasta = Path(destino) / "estaduais" / UF
    coletas = {(r["arquivo"], r.get("ano")): r for r in armazem.ler(CHAVE, "coleta_arquivo")}

    def anos(arquivo: str, dos_registros) -> list[int]:
        return sorted({a for (n, a) in coletas if n == arquivo and a is not None} | set(dos_registros))

    despesas = {a: list(armazem.ler(CHAVE, "despesa", a)) for a in armazem.anos(CHAVE, "despesa")}
    for nome, tipo, pagina in DESPESAS:
        for ano in anos(nome, (a for a, rs in despesas.items() if any(r["tipo"] == tipo for r in rs))):
            comum.escrever(pasta / f"{nome}_{ano}.json", {"coletadoEm": coletas.get((nome, ano), {}).get("coletado_em"), "fonte": pagina,
                                                         "itens": comum.itens_gravados_de(despesas.get(ano, []), tipo)})

    servidores = list(armazem.ler(CHAVE, "servidor"))
    if servidores or ("gabinete", None) in coletas:
        comum.escrever(pasta / "gabinete.json", {"coletadoEm": coletas.get(("gabinete", None), {}).get("coletado_em"), "fonte": comum.SERVIDORES_URL,
                                                 "itens": sorted((comum.item_servidor(r) for r in servidores), key=comum.ordem_gabinete)})

    contratos = {a: list(armazem.ler(CHAVE, "contrato", a)) for a in armazem.anos(CHAVE, "contrato")}
    for ano in anos("orgao", (a for a, rs in contratos.items() if rs)):
        comum.escrever(pasta / f"orgao_{ano}.json", {"coletadoEm": coletas.get(("orgao", ano), {}).get("coletado_em"), "fonte": f"{comum.CONTRATOS_URL}?ano_vigencia={ano}",
                                                    "itens": dict(comum.item_contrato(r) for r in sorted(contratos.get(ano, []), key=lambda r: r["id_fonte"]))})

    normas = comum.por_ordem(armazem.ler(CHAVE, "norma"))
    regra = comum.regra_da_cota([comum.item_norma(r) for r in normas]) if normas else None
    if regra:
        comum.escrever(pasta / "regras_ressarcimento.json", regra)
