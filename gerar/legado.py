"""Ponte entre a base nova e o gerador: monta a árvore `dados/` que `gerar.principal` lê."""
import shutil
from pathlib import Path

from coleta import legado as coleta_legado

ESTATICOS = Path(__file__).resolve().parent / "estaticos"


def montar_arvore(base: Path, destino: Path) -> Path:
    """Exporta a base para a árvore antiga em `destino` (coletores) e copia os estáticos que nenhum coletor produz."""
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    coleta_legado.exportar_tudo(Path(base), destino)
    if ESTATICOS.is_dir():
        for item in sorted(ESTATICOS.iterdir()):
            alvo = destino / item.name
            if alvo.exists():
                continue
            if item.is_dir():
                shutil.copytree(item, alvo)
            else:
                shutil.copy(item, alvo)
    return destino
