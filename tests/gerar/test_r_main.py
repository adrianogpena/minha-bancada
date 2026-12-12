import json
from pathlib import Path

import apoio_r_minimos as minimos
from coleta import legado as coleta_legado
from gerar import __main__ as cli
from gerar import legado
from nucleo.armazem import Armazem


def test_montar_arvore_chama_a_ponte_e_copia_estaticos(tmp_path, monkeypatch):
    chamadas = []
    monkeypatch.setattr(coleta_legado, "exportar_tudo", lambda base, destino: chamadas.append((base, destino)))

    arvore = legado.montar_arvore(tmp_path / "base", tmp_path / "dados")

    assert chamadas == [(tmp_path / "base", tmp_path / "dados")]
    assert (arvore / "municipios_ibge.json").exists()
    assert (arvore / "historico").is_dir()


def test_python_m_gerar_com_a_base_minima(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(coleta_legado, "exportar_tudo", lambda base, destino: minimos.montar_bruto(Path(destino)))
    saida = tmp_path / "site" / "dados"
    armazem = Armazem(tmp_path / "base")
    armazem.salvar_estado("senado", {"ultima_leitura": "2026-10-01"})
    armazem.salvar_estado("camara-deputados", {"ultima_leitura": "2026-10-02"})

    assert cli.main(["--base", str(tmp_path / "base"), "--saida", str(saida)]) == 0

    assert json.loads((saida / "meta.json").read_text(encoding="utf-8"))["atualizadoEm"] == "2026-10-02"
    fatiado = json.loads((saida / "fatias.json").read_text(encoding="utf-8"))
    assert fatiado["tramitacao"] == 1
    assert (saida / "deputados.json").exists()
    assert not (saida / "tramitacao" / "900.json").exists()
    assert (saida / "tramitacao" / "00.json").exists()
    assert "900" in json.loads((saida / "tramitacao" / "00.json").read_text(encoding="utf-8"))
    assert "AVISO" not in capsys.readouterr().err


def test_com_arvore_pronta_nao_usa_a_base(tmp_path, monkeypatch):
    def falha(*a):
        raise AssertionError("não devia montar a árvore")

    monkeypatch.setattr(coleta_legado, "exportar_tudo", falha)
    arvore = tmp_path / "dados"
    minimos.montar_bruto(arvore)
    saida = tmp_path / "site" / "dados"

    assert cli.main(["--arvore", str(arvore), "--saida", str(saida)]) == 0
    assert (saida / "fatias.json").exists()
