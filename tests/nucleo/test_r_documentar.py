"""A documentação commitada precisa bater com a gerada do registro (python -m nucleo.documentar)."""
import pytest

from nucleo import documentar

GERADOS = documentar.gerar()


@pytest.mark.parametrize("caminho", sorted(GERADOS))
def test_arquivo_commitado_bate_com_o_gerado(caminho):
    atual = (documentar.RAIZ / caminho).read_text(encoding="utf-8")
    assert atual == GERADOS[caminho], f"{caminho} desatualizado: rode python -m nucleo.documentar"


def test_marcadores_ausentes_falham():
    with pytest.raises(ValueError):
        documentar.entre_marcadores("sem marcadores", "x")
