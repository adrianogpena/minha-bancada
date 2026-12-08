"""Ponte com o formato antigo: os módulos `legado*.py` dos pacotes de coletor (e `acompanhar.legado`, quando existir).

Cada módulo expõe `ARQUIVOS` (globs em `dados/`), `migrar(dados) -> Iterator[Registro]` e `exportar(base, destino)`.
"""

import importlib
import importlib.util
import json
import pkgutil
from pathlib import Path
from types import ModuleType

from coleta.base import descobrir
from nucleo import fontes
from nucleo.armazem import Armazem


def _com_pasta(registro=None) -> list[tuple[str, ModuleType]]:
    if registro is None:
        registro = fontes.carregar()
    achados: list[tuple[str, ModuleType]] = []
    for chave, classe in sorted(descobrir(registro).items()):
        pacote = importlib.import_module(classe.__module__)
        caminhos = getattr(pacote, "__path__", None)
        if caminhos is None:
            continue
        for info in sorted(pkgutil.iter_modules(caminhos), key=lambda i: i.name):
            if info.name.startswith("legado"):
                achados.append((chave, importlib.import_module(f"{pacote.__name__}.{info.name}")))
    if importlib.util.find_spec("acompanhar") and importlib.util.find_spec("acompanhar.legado"):
        achados.append(("acompanhar", importlib.import_module("acompanhar.legado")))
    return achados


def modulos_legado(registro=None) -> list[ModuleType]:
    return [m for _, m in _com_pasta(registro)]


def exportar_tudo(base: Path, destino: Path, registro=None) -> None:
    """Novo -> árvore antiga: roda `exportar(base, destino)` de cada módulo legado."""
    for modulo in modulos_legado(registro):
        if hasattr(modulo, "exportar"):
            modulo.exportar(Path(base), Path(destino))
    exportar_ligacoes(base, destino)


def _gravar_json(caminho: Path, dados: dict) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dados, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def exportar_ligacoes(base: Path, destino: Path) -> None:
    """Tabela nome -> deputado das Assembleias: base/estaduais-<uf>/ligacoes.json -> estaduais/<UF>/ligacoes.json."""
    for arq in sorted(Path(base).glob("estaduais-??/ligacoes.json")):
        tabela = json.loads(arq.read_text(encoding="utf-8"))
        if "nomes" in tabela:   # sem a chave é o formato sem método nem confiança, que o gerador não lê
            _gravar_json(Path(destino) / "estaduais" / arq.parent.name[-2:].upper() / "ligacoes.json", tabela)


def importar_ligacoes(dados: Path, base: Path) -> None:
    """O contrário de `exportar_ligacoes`; o que a coleta nova já decidiu vale sobre o antigo."""
    for arq in sorted(Path(dados).glob("estaduais/??/ligacoes.json")):
        antigo = json.loads(arq.read_text(encoding="utf-8"))
        destino = Path(base) / f"estaduais-{arq.parent.name.lower()}" / "ligacoes.json"
        novo = json.loads(destino.read_text(encoding="utf-8")) if destino.exists() else {}
        if "nomes" in novo:
            nomes = {**antigo.get("nomes", {}), **novo["nomes"]}
            ambiguos = {n: v for n, v in {**antigo.get("ambiguos", {}), **novo.get("ambiguos", {})}.items() if n not in nomes}
            sem_par = {*antigo.get("semPar", []), *novo.get("semPar", [])} - set(nomes) - set(ambiguos)
            antigo = {"nomes": nomes, "ambiguos": ambiguos, "semPar": sorted(sem_par)}
        _gravar_json(destino, antigo)


def migrar_tudo(dados: Path, armazem: Armazem, registro=None) -> dict[str, int]:
    """Antigo -> novo: grava no armazém, na pasta de cada coletor, o que `migrar(dados)` de cada módulo devolve. Devolve {pasta: registros}."""
    contagem: dict[str, int] = {}
    for pasta, modulo in _com_pasta(registro):
        if hasattr(modulo, "migrar"):
            n = armazem.gravar(pasta, list(modulo.migrar(Path(dados))))
            contagem[pasta] = contagem.get(pasta, 0) + n
    return contagem
