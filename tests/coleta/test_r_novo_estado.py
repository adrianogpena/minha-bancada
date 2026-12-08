import importlib.util
import inspect
import sys

import pytest

import coleta.estaduais
from coleta import novo_estado
from coleta.__main__ import main
from coleta.estaduais.sapl import comum
from nucleo import fontes

SAPL = """chave: estaduais-sapl
coletor: coleta.estaduais.sapl
grupo: estaduais
frequencia: diaria
brasil: false
prazo_min: 25
fontes:
- id: estaduais-sapl.sapl_estadual_PB
  nome: sapl_estadual_PB
  host: sapl.al.pb.leg.br
  tipo: SAPL
"""


@pytest.fixture
def raiz(tmp_path):
    (tmp_path / "fontes").mkdir()
    (tmp_path / "fontes" / "estaduais-sapl.yaml").write_text(SAPL, encoding="utf-8")
    return tmp_path


def arquivos(raiz):
    return sorted(p.relative_to(raiz).as_posix() for p in raiz.rglob("*") if p.is_file())


def test_sapl_so_acrescenta_a_fonte(raiz):
    assert main(["novo-estado", "ap", "--sistema", "sapl", "--raiz", str(raiz)]) == 0
    assert arquivos(raiz) == ["fontes/estaduais-sapl.yaml"]
    cadastro = fontes.carregar(raiz / "fontes")["estaduais-sapl"]
    assert comum.assembleias(cadastro) == {"PB": "sapl.al.pb.leg.br", "AP": "sapl.al.ap.leg.br"}


@pytest.mark.parametrize("sistema", sorted(set(novo_estado.SISTEMAS) - {"sapl"}))
def test_cria_o_pacote_e_o_teste_gerado_passa(raiz, sistema, monkeypatch):
    assert main(["novo-estado", "AP", "--sistema", sistema, "--raiz", str(raiz)]) == 0
    assert arquivos(raiz) == [
        "coleta/estaduais/ap/__init__.py", "coleta/estaduais/ap/legado.py", "fontes/estaduais-ap.yaml",
        "fontes/estaduais-sapl.yaml", "tests/coleta/test_r_ap.py", "tests/fixtures/contratos/ap_exemplo.json",
    ]
    cadastro = fontes.carregar(raiz / "fontes")["estaduais-ap"]
    assert (cadastro.uf, cadastro.coletor, cadastro.frequencia) == ("AP", "coleta.estaduais.ap", "evento")

    monkeypatch.setattr(coleta.estaduais, "__path__", [*coleta.estaduais.__path__, str(raiz / "coleta" / "estaduais")])
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    try:
        spec = importlib.util.spec_from_file_location("teste_gerado", raiz / "tests" / "coleta" / "test_r_ap.py")
        gerado = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gerado)
        testes = [f for n, f in vars(gerado).items() if n.startswith("test_")]
        assert len(testes) == 4
        for i, teste in enumerate(testes):
            pasta = raiz / f"execucao{i}"
            pasta.mkdir()
            with pytest.MonkeyPatch.context() as mp:
                args = {"tmp_path": pasta, "monkeypatch": mp}
                teste(**{n: args[n] for n in inspect.signature(teste).parameters})
    finally:
        sys.modules.pop("coleta.estaduais.ap", None)
        sys.modules.pop("coleta.estaduais.ap.legado", None)
        vars(coleta.estaduais).pop("ap", None)


@pytest.mark.parametrize("uf,sistema", [("PB", "html"), ("PB", "sapl"), ("XX", "html")])
def test_recusa_uf_existente_ou_desconhecida(raiz, uf, sistema):
    with pytest.raises(SystemExit):
        main(["novo-estado", uf, "--sistema", sistema, "--raiz", str(raiz)])
    assert arquivos(raiz) == ["fontes/estaduais-sapl.yaml"]


def test_recusa_criar_duas_vezes(raiz):
    novo_estado.criar("MA", "pncp", raiz)
    with pytest.raises(ValueError, match="já existe"):
        novo_estado.criar("MA", "sapl", raiz)
