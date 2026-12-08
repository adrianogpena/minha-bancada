"""Conversão única de `dados/` (formato antigo) para a base nova: `python -m coleta.migrar --dados dados --base <pasta> [--conferir]`.

Com `--conferir`, a base é exportada de volta para uma pasta temporária e comparada com `dados/` arquivo a arquivo, pelos `ARQUIVOS` de cada
módulo `legado*.py` (JSON igual, sem olhar a ordem das chaves). O relatório diz, por módulo, os arquivos iguais, os diferentes (com o primeiro
caminho JSON que difere), os ausentes e os que sobram na exportação; no fim, o que há em `dados/` e nenhum módulo cobre.
"""

import argparse
import importlib
import json
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

# ponytail: `nucleo.identidades` ainda importa módulos de `scripts/`; some quando a pasta antiga sair.
sys.path.append(str(Path(__file__).resolve().parent.parent / "scripts"))

from coleta import legado  # noqa: E402
from coleta.base import descobrir  # noqa: E402
from nucleo import fontes  # noqa: E402
from nucleo.armazem import Armazem  # noqa: E402

MAX_LISTADOS = 5


def diferenca(antigo, novo, caminho: str = "$") -> str | None:
    """Primeiro caminho JSON em que os dois valores diferem, com o que há de cada lado; None quando são iguais."""
    if isinstance(antigo, dict) and isinstance(novo, dict):
        for k in sorted(set(antigo) | set(novo)):
            if k not in novo:
                return f"{caminho}.{k}: sumiu (era {_curto(antigo[k])})"
            if k not in antigo:
                return f"{caminho}.{k}: surgiu ({_curto(novo[k])})"
            d = diferenca(antigo[k], novo[k], f"{caminho}.{k}")
            if d:
                return d
        return None
    if isinstance(antigo, list) and isinstance(novo, list):
        for i, (a, n) in enumerate(zip(antigo, novo)):
            d = diferenca(a, n, f"{caminho}[{i}]")
            if d:
                return d
        return None if len(antigo) == len(novo) else f"{caminho}: {len(antigo)} itens viraram {len(novo)}"
    if antigo == novo and isinstance(antigo, bool) == isinstance(novo, bool):
        return None
    return f"{caminho}: {_curto(antigo)} virou {_curto(novo)}"


def _curto(valor) -> str:
    texto = json.dumps(valor, ensure_ascii=False)
    return texto if len(texto) <= 80 else texto[:77] + "..."


def _arquivos(raiz: Path, globs: list[str]) -> set[str]:
    achados = set()
    for padrao in globs:
        if padrao.endswith("**"):
            padrao += "/*"
        achados.update(p.relative_to(raiz).as_posix() for p in raiz.glob(padrao) if p.is_file())
    return achados


def _comparar_arquivo(antigo: Path, novo: Path) -> str | None:
    if antigo.suffix != ".json":
        return None if antigo.read_bytes() == novo.read_bytes() else "bytes diferentes"
    try:
        return diferenca(json.loads(antigo.read_text(encoding="utf-8")), json.loads(novo.read_text(encoding="utf-8")))
    except ValueError as e:
        return f"JSON ilegível: {e}"


def conferir(dados: Path, exportado: Path, registro=None) -> tuple[list[dict], list[str]]:
    """([{modulo, iguais, diferentes, ausentes, sobrando}], arquivos de `dados/` que nenhum módulo cobre)."""
    dados, exportado = Path(dados), Path(exportado)
    relatorio, cobertos = [], set()
    for modulo in legado.modulos_legado(registro):
        antigos = _arquivos(dados, modulo.ARQUIVOS)
        cobertos |= antigos
        linha = {"modulo": modulo.__name__, "iguais": 0, "diferentes": [], "ausentes": [],
                 "sobrando": sorted(_arquivos(exportado, modulo.ARQUIVOS) - antigos)}
        for rel in sorted(antigos):
            if not (exportado / rel).is_file():
                linha["ausentes"].append(rel)
                continue
            d = _comparar_arquivo(dados / rel, exportado / rel)
            if d:
                linha["diferentes"].append((rel, d))
            else:
                linha["iguais"] += 1
        relatorio.append(linha)
    sem_modulo = sorted(_arquivos(dados, ["**"]) - cobertos)
    return relatorio, sem_modulo


def imprimir(relatorio: list[dict], sem_modulo: list[str], listar: int = MAX_LISTADOS) -> None:
    for r in relatorio:
        print(f"{r['modulo']}: {r['iguais']} iguais, {len(r['diferentes'])} diferentes, {len(r['ausentes'])} ausentes, {len(r['sobrando'])} sobrando")
        for rel, d in r["diferentes"][:listar]:
            print(f"  diferente {rel} {d}")
        for tipo in ("ausentes", "sobrando"):
            for rel in r[tipo][:listar]:
                print(f"  {tipo[:-1]} {rel}")
    grupos = Counter(rel if rel.count("/") == 0 else rel.rsplit("/", 1)[0] + "/" + rel.rsplit("/", 1)[1].rstrip("0123456789_.json") + "*" for rel in sem_modulo)
    print(f"sem módulo: {len(sem_modulo)} arquivos")
    for nome, n in sorted(grupos.items()):
        print(f"  {nome} ({n})")


def main(argv: list[str] | None = None, registro=None) -> int:
    p = argparse.ArgumentParser(prog="python -m coleta.migrar")
    p.add_argument("--dados", type=Path, default=Path("dados"))
    p.add_argument("--base", type=Path, required=True)
    p.add_argument("--conferir", action="store_true", help="exporta a base de volta e compara com --dados")
    p.add_argument("--listar", type=int, default=MAX_LISTADOS, help="arquivos mostrados por módulo e tipo")
    a = p.parse_args(argv)
    for fluxo in (sys.stdout, sys.stderr):
        fluxo.reconfigure(encoding="utf-8")

    if registro is None:
        registro = fontes.carregar()
    faltam = sorted({k for k, c in registro.items() if c.coletor} - set(descobrir(registro)))
    if faltam:
        print(f"aviso: sem pacote carregado, não migradas: {', '.join(faltam)}", file=sys.stderr)

    armazem = Armazem(a.base)
    contagem = legado.migrar_tudo(a.dados, armazem, registro)
    armazem.salvar_versao_esquema()
    # O histórico é lido de `base/eventos/` (`acompanhar.eventos`), não do formato do armazém que `migrar_tudo` grava.
    historico = importlib.import_module("acompanhar.legado")
    historico.importar(a.dados, a.base)
    for entidade in ("evento", "dia_eventos"):
        shutil.rmtree(a.base / "acompanhar" / entidade, ignore_errors=True)
    if (a.base / "acompanhar").is_dir() and not any((a.base / "acompanhar").iterdir()):
        (a.base / "acompanhar").rmdir()
    for pasta, n in sorted(contagem.items()):
        print(f"migrado {pasta}: {n} registros")
    if not a.conferir:
        return 0

    with tempfile.TemporaryDirectory() as tmp:
        legado.exportar_tudo(a.base, Path(tmp), registro)
        relatorio, sem_modulo = conferir(a.dados, Path(tmp), registro)
        imprimir(relatorio, sem_modulo, a.listar)
    return 1 if any(r["diferentes"] or r["ausentes"] for r in relatorio) else 0


if __name__ == "__main__":
    sys.exit(main())
