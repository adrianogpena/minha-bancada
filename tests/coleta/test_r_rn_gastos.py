from pathlib import Path

from coleta.estaduais.rn import Coletor, gastos, legado_gastos


def test_gastos_sem_etapas_nem_arquivos_antigos(tmp_path):
    assert gastos.Gastos().etapas_gastos() == []
    assert legado_gastos.ARQUIVOS == []
    assert list(legado_gastos.migrar(tmp_path)) == []
    legado_gastos.exportar(tmp_path / "base", tmp_path / "dados")
    assert not (tmp_path / "dados").exists()


def test_coletor_inclui_mixin_de_gastos():
    assert issubclass(Coletor, gastos.Gastos)
    assert Path(legado_gastos.__file__).name == "legado_gastos.py"
