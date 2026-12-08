import json
import sys
import textwrap

import pytest

from coleta import legado, migrar
from nucleo.armazem import Armazem
from nucleo.esquemas.fontes import Coletor as Cadastro

REGISTRO = {"toy": Cadastro(chave="toy", grupo="g")}

MODULO = """
    import json

    from nucleo.armazem import Armazem
    from nucleo.esquemas import Parlamentar

    ARQUIVOS = ["toy/{nome}.json"]

    def migrar(dados):
        d = json.loads((dados / "toy" / "{nome}.json").read_text(encoding="utf-8"))
        yield Parlamentar(fonte_id="toy", id_fonte="{nome}", casa="c", nome=d["nome"], partido=d["partido"])

    def exportar(base, destino):
        r = next(r for r in Armazem(base).ler("toy", "parlamentar") if r["id_fonte"] == "{nome}")
        (destino / "toy").mkdir(parents=True, exist_ok=True)
        (destino / "toy" / "{nome}.json").write_text(json.dumps({{"partido": r["partido"], "nome": r["nome"]}}), encoding="utf-8")
"""


@pytest.fixture
def pacote(tmp_path, monkeypatch):
    import coleta

    pasta = tmp_path / "pacote" / "area_migrar" / "toy"
    pasta.mkdir(parents=True)
    (pasta.parent / "__init__.py").write_text("")
    (pasta / "__init__.py").write_text(textwrap.dedent("""
        from coleta.base import Coletor as Base

        class Coletor(Base):
            CHAVE = "toy"
    """))
    for nome in ("a", "b"):
        (pasta / f"legado_{nome}.py").write_text(textwrap.dedent(MODULO.format(nome=nome)))
    monkeypatch.setattr(coleta, "__path__", list(coleta.__path__) + [str(tmp_path / "pacote")])
    yield
    for nome in [n for n in sys.modules if n.startswith("coleta.area_migrar")]:
        del sys.modules[nome]


@pytest.fixture
def dados(tmp_path):
    pasta = tmp_path / "dados"
    (pasta / "toy").mkdir(parents=True)
    for nome, quem in (("a", "Ana"), ("b", "Bia")):
        (pasta / "toy" / f"{nome}.json").write_text(json.dumps({"nome": quem, "partido": "P"}), encoding="utf-8")
    return pasta


def rodar(tmp_path, dados):
    return migrar.main(["--dados", str(dados), "--base", str(tmp_path / "base"), "--conferir"], registro=REGISTRO)


def test_migra_e_confere_sem_diferenca(pacote, dados, tmp_path, capsys):
    assert rodar(tmp_path, dados) == 0
    armazem = Armazem(tmp_path / "base")
    assert armazem.versao_esquema() == 1
    assert [r["nome"] for r in armazem.ler("toy", "parlamentar")] == ["Ana", "Bia"]
    saida = capsys.readouterr().out
    assert saida.count("1 iguais, 0 diferentes, 0 ausentes") == 2
    assert "sem módulo: 0 arquivos" in saida


def test_detecta_campo_perdido_e_arquivo_sem_modulo(pacote, dados, tmp_path, capsys, monkeypatch):
    modulo = legado.modulos_legado(REGISTRO)[0]

    def perde(base, destino):
        (destino / "toy").mkdir(parents=True, exist_ok=True)
        (destino / "toy" / "a.json").write_text(json.dumps({"nome": "Ana"}), encoding="utf-8")

    monkeypatch.setattr(modulo, "exportar", perde)
    (dados / "solto.json").write_text("{}", encoding="utf-8")
    assert rodar(tmp_path, dados) == 1
    saida = capsys.readouterr().out
    assert 'diferente toy/a.json $.partido: sumiu (era "P")' in saida
    assert "solto.json (1)" in saida


def test_historico_vai_para_base_eventos(pacote, dados, tmp_path):
    dia = {"data": "2026-01-02", "locais": {}, "contagem": {}, "cobertura": {}, "eventos": []}
    (dados / "historico").mkdir()
    (dados / "historico" / "2026-01-02.json").write_text(json.dumps(dia), encoding="utf-8")
    migrar.main(["--dados", str(dados), "--base", str(tmp_path / "base")], registro=REGISTRO)
    assert (tmp_path / "base" / "eventos" / "dias.jsonl").is_file()
    assert not (tmp_path / "base" / "acompanhar").exists()
