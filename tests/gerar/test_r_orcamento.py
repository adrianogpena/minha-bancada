from pathlib import Path

import apoio_r_minimos as minimos
from coleta import legado as coleta_legado
from gerar import __main__ as cli
from gerar import fatias
from gerar import politicos as gerar_politicos


def test_orcamento_da_base_minima(tmp_path, monkeypatch):
    monkeypatch.setattr(coleta_legado, "exportar_tudo", lambda base, destino: minimos.montar_bruto_completo(Path(destino)))
    gerar_politicos._RESUMOS.clear()
    gerar_politicos._CUSTOS.clear()
    saida = tmp_path / "site" / "dados"
    cli.main(["--base", str(tmp_path / "base"), "--saida", str(saida)])

    arquivos = [a for a in (tmp_path / "site").rglob("*") if a.is_file()]
    assert 0 < len(arquivos) < 15_000
    assert max(a.stat().st_size for a in arquivos) < 20 * 1024 * 1024
    assert fatias.orcamento(saida) == []


def test_orcamento_aponta_os_problemas(tmp_path, monkeypatch):
    monkeypatch.setattr(fatias, "ARQUIVOS_MAX", 3)
    monkeypatch.setattr(fatias, "ARQUIVO_MAX", 10)
    saida = tmp_path / "site" / "dados"
    saida.mkdir(parents=True)
    for i in range(4):
        (saida / f"{i}.json").write_text("x" * 20)

    problemas = fatias.orcamento(saida)

    assert len(problemas) == 5
    assert "4 arquivos" in problemas[0]
