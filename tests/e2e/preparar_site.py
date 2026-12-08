"""Copia site/ para a pasta dada e gera dados mínimos em <pasta>/dados (nunca toca em site/dados do repositório).

Uso: python tests/e2e/preparar_site.py <pasta>
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RAIZ), str(RAIZ / "tests" / "gerar")]

import apoio_r_minimos as dados_minimos  # noqa: E402
from gerar import fatias  # noqa: E402


def main(destino: Path) -> None:
    shutil.copytree(RAIZ / "site", destino, ignore=shutil.ignore_patterns("dados", "fotos"), dirs_exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        saida = dados_minimos.gerar_tudo(Path(tmp))
        shutil.copytree(saida, destino / "dados", dirs_exist_ok=True)
    fatias.fatiar(destino / "dados")
    obras = {"uf": "PR", "coletadoEm": "2026-12-01", "totais": {"Cadastrada": 4, "Cancelada": 1, "Concluída": 7, "Em execução": 3, "Inacabada": 1, "Paralisada": 1},
             "itens": [{"id": "30410.53-71", "nome": "Ponte do Rio Claro", "situacao": "Paralisada", "inicioPrevisto": "2021-08-24", "fimPrevisto": "2027-06-26",
                        "orgao": "MINISTERIO DAS CIDADES", "executores": [{"nome": "MUNICIPIO DE CLARO", "cnpj": "23066905000160"}], "valorPrevisto": 1500000.5},
                       {"id": "30410.54-72", "nome": "Escola Municipal", "situacao": "Inacabada", "executores": []}]}
    pasta = destino / "dados" / "obras"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "PR.json").write_text(json.dumps(obras), encoding="utf-8")
    (pasta / "indice.json").write_text(json.dumps([{"uf": "PR", "coletadoEm": obras["coletadoEm"], "totais": obras["totais"]}]), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
