import sys
import textwrap

import pytest

from coleta import base, contratos, legado
from nucleo.armazem import Armazem
from nucleo.esquemas.fontes import Coletor as Cadastro


@pytest.fixture
def pacote(tmp_path, monkeypatch):
    import coleta

    pasta = tmp_path / "area" / "toy"
    pasta.mkdir(parents=True)
    (tmp_path / "area" / "__init__.py").write_text("")
    (pasta / "__init__.py").write_text(textwrap.dedent("""
        from coleta.base import Coletor as Base

        class Coletor(Base):
            CHAVE = "toy"
            CONTRATOS = [{"nome": "toy_api", "fonte": "https://x", "buscar": None, "usados": ["a.b"]}]
    """))
    (pasta / "legado_x.py").write_text(textwrap.dedent("""
        from nucleo.esquemas import Parlamentar

        ARQUIVOS = ["toy/*.json"]
        EXPORTADO = []

        def migrar(dados):
            yield Parlamentar(fonte_id="toy", id_fonte="1", casa="c", nome="Ana")

        def exportar(base, destino):
            EXPORTADO.append((base, destino))
    """))
    monkeypatch.setattr(coleta, "__path__", list(coleta.__path__) + [str(tmp_path)])
    yield
    for nome in [n for n in sys.modules if n.startswith("coleta.area")]:
        del sys.modules[nome]


REGISTRO = {"toy": Cadastro(chave="toy", grupo="g")}


def test_descobre_pacote_e_contratos(pacote):
    assert set(base.descobrir(REGISTRO)) == {"toy"}
    assert contratos.descobrir_contratos(REGISTRO)[0]["nome"] == "toy_api"
    assert contratos.endpoints(REGISTRO)[0].independente


def test_migrar_e_exportar(pacote, tmp_path):
    modulos = legado.modulos_legado(REGISTRO)
    assert [m.__name__ for m in modulos] == ["coleta.area.toy.legado_x", "acompanhar.legado"]
    armazem = Armazem(tmp_path / "base")
    assert legado.migrar_tudo(tmp_path / "dados", armazem, REGISTRO) == {"toy": 1, "acompanhar": 0}
    assert [d["nome"] for d in armazem.ler("toy", "parlamentar")] == ["Ana"]
    legado.exportar_tudo(tmp_path / "base", tmp_path / "saida", REGISTRO)
    assert modulos[0].EXPORTADO == [(tmp_path / "base", tmp_path / "saida")]


def test_ligacoes_das_assembleias_vao_para_a_base_e_voltam(tmp_path):
    import json

    from coleta import legado

    antiga = {"nomes": {"Ana": ["1", "nome", "média"]}, "ambiguos": {}, "semPar": ["Bia"]}
    (tmp_path / "dados" / "estaduais" / "BA").mkdir(parents=True)
    (tmp_path / "dados" / "estaduais" / "BA" / "ligacoes.json").write_text(json.dumps(antiga), encoding="utf-8")
    (tmp_path / "base" / "estaduais-ba").mkdir(parents=True)
    (tmp_path / "base" / "estaduais-ba" / "ligacoes.json").write_text(
        json.dumps({"nomes": {"Bia": ["2", "nome", "média"]}, "ambiguos": {}, "semPar": []}), encoding="utf-8")
    (tmp_path / "base" / "estaduais-ce").mkdir(parents=True)
    (tmp_path / "base" / "estaduais-ce" / "ligacoes.json").write_text(json.dumps({"Caio": "3"}), encoding="utf-8")
    legado.importar_ligacoes(tmp_path / "dados", tmp_path / "base")
    legado.exportar_ligacoes(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "estaduais" / "BA" / "ligacoes.json").read_text(encoding="utf-8")) == {
        "nomes": {"Ana": ["1", "nome", "média"], "Bia": ["2", "nome", "média"]}, "ambiguos": {}, "semPar": []}
    assert not (tmp_path / "saida" / "estaduais" / "CE").exists()
