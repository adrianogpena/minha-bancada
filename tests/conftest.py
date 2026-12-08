from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _log_de_ligacoes_isolado():
    from nucleo import identidades
    identidades._LOG.clear()
    yield
    identidades._LOG.clear()
