"""Ponte com o formato antigo de `dados/` para as legislaturas: `legislaturas.json`.

Mapa: `camara` e `senado` -> `legislatura_parlamentar` (`id` = `id_fonte`, `nomeCivil` = `nome_civil`, `nascimento`, `nomes`, `vinculos`;
campo ausente continua ausente, e `nascimento` vazio ("") continua vazio); `encerradas` e `coletadoEm` -> `legislaturas_meta` (um registro só).
"""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.senado.legislaturas import _registro, ler
from coleta.senado.registros import F_LEG_META, LegislaturasMeta
from nucleo.armazem import Armazem

ARQUIVOS = ["legislaturas.json"]


def migrar(dados: Path) -> Iterator:
    caminho = Path(dados) / "legislaturas.json"
    if not caminho.exists():
        return
    antigo = json.loads(caminho.read_text(encoding="utf-8")) or {}
    for casa in ("camara", "senado"):
        for x in antigo.get(casa, []):
            yield _registro(casa, x)
    if "encerradas" in antigo or "coletadoEm" in antigo:
        yield LegislaturasMeta(fonte_id=F_LEG_META, id_fonte="meta", coletado_em=antigo.get("coletadoEm"), encerradas=antigo.get("encerradas", []))


def exportar(base: Path, destino: Path) -> None:
    """Refaz `legislaturas.json` em `destino` (a árvore `dados/`)."""
    guardado = ler(Armazem(Path(base)))
    saida = {k: v for k, v in guardado.items() if v or k in ("encerradas", "coletadoEm")}
    if not any(saida.get(k) for k in ("camara", "senado")) and "coletadoEm" not in saida:
        return
    caminho = Path(destino) / "legislaturas.json"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(saida, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
