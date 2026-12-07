import json
from datetime import date

import pytest

from coleta.federal import emendas, orcamento_ministerios as oc
from coleta.federal.orcamento_ministerios import legado
from nucleo import regras_ministerios
from nucleo.armazem import Armazem
from nucleo.esquemas import OrcamentoOrgao

LINHA = {"ano": 2025, "orgao": "Fundo Nacional", "codigoOrgao": "26298", "orgaoSuperior": "Ministério da Educação",
         "codigoOrgaoSuperior": "26000", "empenhado": "108.009.379.079,09", "liquidado": "89.827.582.494,87", "pago": "89.780.195.466,00"}
HOJE = date(2026, 11, 28)


@pytest.fixture(autouse=True)
def chave(monkeypatch):
    monkeypatch.setenv(emendas.VARIAVEL, "k")


def coletor(tmp_path):
    return oc.Coletor(base=tmp_path / "base", hoje=HOJE, registro={})


def servidor(respostas):
    return lambda url, params=None, **kw: respostas.get((params["orgaoSuperior"], params["pagina"]), [])


def test_orgaos_superiores_sem_repeticao_e_pastas_conhecidas():
    codigos = list(regras_ministerios.ORGAO_SUPERIOR.values())
    assert len(codigos) == len(set(codigos)) and set(regras_ministerios.ORGAO_SUPERIOR) <= set(regras_ministerios.PASTAS)


def test_coletar_orgao_superior_junta_paginas(tmp_path):
    c = coletor(tmp_path)
    outro = {**LINHA, "orgao": "Empresa", "codigoOrgao": "26443", "pago": "1,00"}
    c.json = servidor({("26000", 1): [outro, LINHA], ("26000", 2): [{**LINHA, "codigoOrgao": "26001", "pago": "5,00"}]})
    r = {o.detalhes["codigo"]: o for o in c.coletar_orgao_superior(2025, "26000", "k")}
    assert set(r) == {"26298", "26001", "26443"}
    assert r["26298"].valor == 89780195466.0 and r["26298"].detalhes["empenhado"] == 108009379079.09
    assert r["26298"].detalhes["superiorNome"] == "Ministério da Educação"


def test_coletar_orgao_superior_sem_dados_devolve_none(tmp_path):
    c = coletor(tmp_path)
    c.json = servidor({})
    assert c.coletar_orgao_superior(2025, "26000", "k") is None


def test_coletar_grava_ano_e_mantem_o_anterior_quando_um_orgao_falha(tmp_path, monkeypatch):
    monkeypatch.setattr(regras_ministerios, "ORGAO_SUPERIOR", {"educacao": "26000", "saude": "36000"})
    c = coletor(tmp_path)
    c.substituir("orcamento_orgao", 2026, [OrcamentoOrgao(fonte_id=oc.FONTE_ID, id_fonte="36000|1|2026", orgao="Saúde", ano=2026, valor=1.0,
                                                          detalhes={"superior": "36000", "codigo": "1"})])

    def json_(url, params=None, **kw):
        if params["orgaoSuperior"] == "36000":
            raise OSError("fora do ar")
        return [LINHA] if params["pagina"] == 1 else []

    c.json = json_
    c.orcamento([2026])
    por_superior = {d["detalhes"]["superior"]: d for d in c.armazem.ler(c.CHAVE, "orcamento_orgao", 2026)}
    assert por_superior["26000"]["detalhes"]["codigo"] == "26298" and por_superior["36000"]["valor"] == 1.0
    assert len(c.avisos) == 1


def test_coletar_nao_baixa_ano_encerrado(tmp_path, monkeypatch):
    monkeypatch.setattr(regras_ministerios, "ORGAO_SUPERIOR", {"educacao": "26000"})
    monkeypatch.setattr(oc, "ANO_INICIAL", 2023)
    c = coletor(tmp_path)
    c.armazem.caminho(c.CHAVE, "orcamento_orgao", 2023).parent.mkdir(parents=True)
    c.armazem.caminho(c.CHAVE, "orcamento_orgao", 2023).write_text("")
    pedidos = []
    c.json = lambda url, params=None, **kw: pedidos.append(params["ano"]) or []
    c.orcamento()
    assert set(pedidos) == {2024, 2025, 2026}


def test_amostra_de_contrato_vira_registros():
    amostra = json.loads((emendas.RAIZ / "tests" / "fixtures" / "contratos" / "portal_transparencia_orcamento_ministerios.json").read_text(encoding="utf-8"))["amostra"]
    regs = [oc.compactar(l, 2025, HOJE, l["codigoOrgaoSuperior"], l["orgaoSuperior"]) for l in amostra]
    assert all(r.valor and r.orgao and r.detalhes["superior"] == "26000" for r in regs)


def test_legado_ida_e_volta(tmp_path):
    antigo = {"coletadoEm": "2026-11-28", "fonte": oc.FONTE, "itens": {
        "26000": {"nome": "Ministério da Educação", "orgaos": [
            {"codigo": "26298", "nome": "Fundo Nacional", "empenhado": 10.5, "liquidado": 5.0, "pago": 4.0},
            {"codigo": "26001", "nome": "Outro", "empenhado": 1.0, "liquidado": None, "pago": None}]}}}
    (tmp_path / "dados" / "orcamento_ministerios").mkdir(parents=True)
    (tmp_path / "dados" / "orcamento_ministerios" / "2025.json").write_text(json.dumps(antigo), encoding="utf-8")
    assert Armazem(tmp_path / "base").gravar(legado.PASTA, legado.migrar(tmp_path / "dados")) == 2
    legado.exportar(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "orcamento_ministerios" / "2025.json").read_text(encoding="utf-8")) == antigo
