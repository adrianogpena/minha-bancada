"""D6: as pastas "um arquivo por id" viram `<pasta>/<fatia>.json` = {id: conteúdo}, e `fatias.json` diz quantas fatias cada pasta tem.

Contrato com o front: chave de `fatias.json` = caminho da pasta relativo a `dados/`; valor = N; fatia = `nucleo.ids.fatia(id, N)`
(hex minúsculo, dois dígitos) e id = nome do arquivo sem `.json`.
"""
import json
from pathlib import Path

from nucleo.ids import fatia

PASTAS = ("tramitacao", "tramitacao_senado", "votacao", "votacao_senado", "emendas")
FATIA_MAX = 1_000_000          # tamanho médio máximo de uma fatia, em bytes
ARQUIVOS_MAX = 15_000
ARQUIVO_MAX = 20 * 1024 * 1024


def escolher_n(total_bytes: int) -> int:
    """Menor potência de 2 que deixa a fatia média em até 1 MB (mínimo 1)."""
    n = 1
    while total_bytes / n > FATIA_MAX:
        n *= 2
    return n


def _pastas(saida: Path) -> list[str]:
    achadas = [p for p in PASTAS if (saida / p).is_dir()]
    estadual = saida / "estadual"
    if estadual.is_dir():
        achadas += [f"estadual/{d.name}" for d in sorted(estadual.iterdir()) if d.is_dir()]
    return achadas


def _fatiar_pasta(pasta: Path) -> int:
    arquivos = [a for a in sorted(pasta.glob("*.json"))]
    n = escolher_n(sum(a.stat().st_size for a in arquivos))
    grupos: dict[str, dict] = {}
    for a in arquivos:
        grupos.setdefault(fatia(a.stem, n), {})[a.stem] = json.loads(a.read_text(encoding="utf-8"))
    for a in arquivos:
        a.unlink()
    for nome, conteudo in grupos.items():
        (pasta / f"{nome}.json").write_text(
            json.dumps(conteudo, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    return n


def fatiar(saida: Path) -> dict[str, int]:
    """Agrega as pastas por id em fatias, grava `saida/fatias.json` e devolve {pasta: N}."""
    saida = Path(saida)
    manifesto = {}
    for pasta in _pastas(saida):
        if any((saida / pasta).glob("*.json")):
            manifesto[pasta] = _fatiar_pasta(saida / pasta)
    (saida / "fatias.json").write_text(json.dumps(manifesto, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    return manifesto


def ler_fatia(saida: Path, pasta: str, id_: str):
    """Conteúdo do `id_` na pasta fatiada, ou None; o mesmo caminho que o front segue."""
    n = json.loads((Path(saida) / "fatias.json").read_text(encoding="utf-8"))[pasta]
    arq = Path(saida) / pasta / f"{fatia(id_, n)}.json"
    if not arq.exists():
        return None
    return json.loads(arq.read_text(encoding="utf-8")).get(id_)


def orcamento(saida: Path) -> list[str]:
    """Problemas de tamanho: arquivos demais no site (`site/` + `site/dados/`) ou arquivo acima de 20 MB."""
    saida = Path(saida)
    raiz = saida.parent if saida.name == "dados" else saida
    arquivos = [a for a in raiz.rglob("*") if a.is_file()]
    problemas = []
    if len(arquivos) >= ARQUIVOS_MAX:
        problemas.append(f"{len(arquivos)} arquivos em {raiz} (limite {ARQUIVOS_MAX})")
    for a in arquivos:
        if a.stat().st_size > ARQUIVO_MAX:
            problemas.append(f"{a} tem {a.stat().st_size / 1024 / 1024:.1f} MB (limite 20 MB)")
    return problemas
