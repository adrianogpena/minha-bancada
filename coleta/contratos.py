"""Contratos das APIs dos coletores novos: junta o `CONTRATOS` de cada pacote `coleta/<area>/<nome>/`.

    python -m coleta.contratos --verificar [nome ...]    # confere as fontes agora (usa a internet)
    python -m coleta.contratos --gravar [nome ...]       # regrava as amostras
    python -m coleta.contratos --listar

Formato igual ao de `scripts/contrato_apis.py`: cada entrada é um dict que vira `Endpoint(**d)`. `comparar` e `comparar_colunas`
vêm de lá (importados, não copiados), assim como os endpoints conferidos que ele próprio declara; os `CONTRATOS` sem `buscar`
só descrevem os campos usados e não são consultados.
"""

import sys
from pathlib import Path

from coleta.base import descobrir

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _contrato_apis():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import contrato_apis

    return contrato_apis


def comparar(gravada: dict, viva: dict, usados: list[str]):
    return _contrato_apis().comparar(gravada, viva, usados)


def comparar_colunas(gravadas: list[str], vivas: list[str], criticas: list[str], esperadas: list[str]):
    return _contrato_apis().comparar_colunas(gravadas, vivas, criticas, esperadas)


def descobrir_contratos(registro=None) -> list[dict]:
    """CONTRATOS de todas as subclasses de `Coletor` (do registro, se dado), em ordem de CHAVE."""
    return [d for chave, classe in sorted(descobrir(registro).items()) for d in classe.CONTRATOS]


def endpoints(registro=None) -> list:
    """Os `Endpoint` dos contratos descobertos, todos independentes (como os de `registrar_estaduais`)."""
    Endpoint = _contrato_apis().Endpoint
    return [Endpoint(**{**d, "independente": True}) for d in descobrir_contratos(registro)]


def main() -> int:
    verificador = _contrato_apis()
    ja = {e.nome for e in verificador.ENDPOINTS}
    verificador.ENDPOINTS.extend(e for e in endpoints() if e.buscar and e.nome not in ja)
    return verificador.main()


if __name__ == "__main__":
    sys.exit(main())
