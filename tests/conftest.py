import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))


import pytest


@pytest.fixture(autouse=True)
def _log_de_ligacoes_isolado():
    import nucleo_identidades
    from nucleo import identidades
    nucleo_identidades._LOG.clear()
    identidades._LOG.clear()
    yield
    nucleo_identidades._LOG.clear()
    identidades._LOG.clear()
