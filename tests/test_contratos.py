"""Testes do verificador de contrato (`python -m coleta.contratos`; o núcleo está em scripts/contrato_apis.py), sem rede."""
import json
import sys
from pathlib import Path

import pytest

from coleta import contratos

RAIZ = Path(__file__).resolve().parent.parent
c = contratos._contrato_apis()

FIX = RAIZ / "tests" / "fixtures" / "contratos"


def fixture(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))


def amostra(nome):
    return fixture(nome)["amostra"]


# ================================================================ forma / comparação (sem rede)

def test_forma_tipos_caminhos_e_opcionais():
    f = c.forma({"dados": [{"id": 1, "nome": "a", "x": None}, {"id": 2, "nome": "b", "extra": {"y": 1.5}}], "ok": True})
    assert f["dados"]["tipos"] == ["list"] and f["dados[]"]["tipos"] == ["dict"]
    assert f["dados[].id"]["tipos"] == ["int"] and "opcional" not in f["dados[].id"]
    assert f["dados[].x"] == {"tipos": ["null"], "opcional": True}
    assert f["dados[].extra.y"]["tipos"] == ["float"] and f["dados[].extra"]["opcional"] is True   # só um item tem "extra"
    assert f["ok"]["tipos"] == ["bool"]


def test_forma_lista_na_raiz():
    f = c.forma([{"a": 1}])
    assert f["[].a"]["tipos"] == ["int"]


def test_reduzir_corta_listas_e_textos():
    r = c.reduzir({"l": list(range(10)), "t": "x" * 1000, "n": [{"a": [1, 2, 3, 4]}] * 5})
    assert r["l"] == [0, 1] and len(r["t"]) == c.TEXTO_MAX and len(r["n"]) == 2 and r["n"][0]["a"] == [1, 2]


def test_casa_exato_e_curinga_sem_diferenciar_caixa():
    f = c.forma({"A": {"CodigoParlamentar": 1}, "b": [{"codigoparlamentar": 2}]})
    assert c.casa("A.CodigoParlamentar", f) == ["A.CodigoParlamentar"]
    assert sorted(c.casa("**codigoParlamentar", f)) == ["A.CodigoParlamentar", "b[].codigoparlamentar"]
    assert c.casa("nao.existe", f) == [] and c.casa("**nada", f) == []


def test_sem_amostra_quando_lista_ancestral_vazia():
    f = c.forma({"dados": []})
    assert c.sem_amostra("dados[].id", f)
    assert not c.sem_amostra("dados[].id", c.forma({"dados": [{"id": 1}]}))
    assert not c.sem_amostra("outro", f)


def gravada():
    return c.forma({"dados": [{"id": 1, "nome": "a", "tel": None}, {"id": 2, "nome": "b", "opc": "x"}]})


def test_comparar_igual_nao_acusa_nada():
    assert c.comparar(gravada(), gravada(), ["dados[].id", "dados[].nome"]) == ([], [])


def test_comparar_campo_usado_que_sumiu_e_falha():
    viva = c.forma({"dados": [{"id": 1}]})
    falhas, _ = c.comparar(gravada(), viva, ["dados[].id", "dados[].nome"])
    assert falhas == ["dados[].nome: campo sumiu da resposta"]


def test_comparar_campo_usado_que_mudou_de_tipo_e_falha():
    viva = c.forma({"dados": [{"id": "1", "nome": "a"}]})
    falhas, _ = c.comparar(gravada(), viva, ["dados[].id"])
    assert "tipo mudou" in falhas[0]


def test_comparar_null_e_tolerado():
    viva = c.forma({"dados": [{"id": None, "nome": "a"}]})
    assert c.comparar(gravada(), viva, ["dados[].id"])[0] == []


def test_comparar_campo_opcional_ausente_so_avisa():
    viva = c.forma({"dados": [{"id": 1, "nome": "a"}]})
    falhas, avisos = c.comparar(gravada(), viva, ["dados[].opc"])
    assert falhas == [] and any("opcional" in a for a in avisos)


def test_comparar_resposta_vazia_nao_e_falha():
    falhas, avisos = c.comparar(gravada(), c.forma({"dados": []}), ["dados[].id"])
    assert falhas == [] and any("sem itens" in a for a in avisos)


def test_comparar_campo_usado_que_nunca_apareceu_so_avisa():
    falhas, avisos = c.comparar(gravada(), gravada(), ["dados[].nunca"])
    assert falhas == [] and any("não aparecia" in a for a in avisos)


def test_comparar_campos_novos_sao_avisos():
    viva = c.forma({"dados": [{"id": 1, "nome": "a", "novo": 1}]})
    falhas, avisos = c.comparar(gravada(), viva, ["dados[].id"])
    assert falhas == [] and any("campos novos: dados[].novo" in a for a in avisos)


def test_comparar_colunas():
    falhas, avisos = c.comparar_colunas(["A", "B"], ["A", "C"], ["A", "B"], ["A", "X"])
    assert falhas == ["coluna B sumiu do CSV"]
    assert any("X" in a for a in avisos) and any("colunas novas: C" in a for a in avisos)


def test_descontinuacao_avisa():
    resp = {"Metadados": {"Descontinuacao": {"DataDesativacaoCompleta": "2026-02-01", "UrlServicoSubstituto": "https://x/novo"}}}
    assert "2026-02-01" in c.descontinuacao(resp)[0] and "https://x/novo" in c.descontinuacao(resp)[0]
    assert c.descontinuacao({"Metadados": {"Descontinuacao": {"DataDesativacaoCompleta": None}}}) == []


def test_verificar_sai_com_1_quando_campo_usado_sumiu(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(c, "FIXTURES", tmp_path)
    e = c.Endpoint("falso", "http://x", lambda ctx: {"dados": [{"id": 1}]}, ["dados[].id", "dados[].nome"])
    antes = {"fonte": "x", "forma": c.forma({"dados": [{"id": 1, "nome": "a"}]})}
    (tmp_path / "falso.json").write_text(json.dumps(antes))
    monkeypatch.setattr(c, "ENDPOINTS", [e])
    assert c.verificar([]) == 1
    assert "❌" in capsys.readouterr().out


def test_verificar_fonte_fora_do_ar_nao_e_falha(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(c, "FIXTURES", tmp_path)
    monkeypatch.setattr(c, "ENDPOINTS", [c.Endpoint("falso", "http://x", lambda ctx: (_ for _ in ()).throw(ConnectionError("fora")), ["a"])])
    assert c.verificar([]) == 0
    assert "⚠️" in capsys.readouterr().out


def test_verificar_ok_e_resumo_em_arquivo(monkeypatch, tmp_path):
    monkeypatch.setattr(c, "FIXTURES", tmp_path)
    monkeypatch.setenv("RESUMO_ARQUIVO", str(tmp_path / "r.md"))
    e = c.Endpoint("falso", "http://x", lambda ctx: {"a": 1}, ["a"])
    (tmp_path / "falso.json").write_text(json.dumps({"forma": c.forma({"a": 2})}))
    monkeypatch.setattr(c, "ENDPOINTS", [e])
    assert c.verificar([]) == 0
    assert "✅ **falso**" in (tmp_path / "r.md").read_text(encoding="utf-8")


def test_gravar_cria_fixture(monkeypatch, tmp_path):
    monkeypatch.setattr(c, "FIXTURES", tmp_path / "f")
    monkeypatch.setattr(c, "ENDPOINTS", [c.Endpoint("falso", "http://x", lambda ctx: {"l": list(range(9))}, ["l[]"])])
    assert c.gravar([]) == 0
    reg = json.loads((tmp_path / "f" / "falso.json").read_text())
    assert reg["amostra"] == {"l": [0, 1]} and "l[]" in reg["forma"]


def test_executar_endpoint_estadual_independente_so_roda_se_selecionado(monkeypatch):
    chamados = []
    ENDPOINTS = [c.Endpoint("a", "x", lambda ctx: chamados.append("a") or {"a": 1}, independente=True),
                 c.Endpoint("b", "x", lambda ctx: chamados.append("b") or {"b": 1}, independente=True)]
    monkeypatch.setattr(c, "ENDPOINTS", ENDPOINTS)
    assert list(c.executar(["b"], "verificar")) == ["b"] and chamados == ["b"]


# ================================================================ as fixtures reais

NOMES = [e.nome for e in c.ENDPOINTS if not e.html]
SO_COM_FIXTURE = [n for n in NOMES if (FIX / f"{n}.json").exists()]


def test_ha_fixtures_gravadas():
    assert len(SO_COM_FIXTURE) >= 30


# campos que o coletor lê mas que a API real não devolve na amostra gravada. Se a API voltar a devolver o campo (ou o
# coletor mudar), remova a linha: o teste abaixo exige que a lista seja exata.
LACUNAS = {
    # só aparecem para suplentes e para exercícios já encerrados; a amostra de 2 senadores não tem
    "senado_lista": {"ListaParlamentarEmExercicio.Parlamentares.Parlamentar[].Mandato.Titular.NomeParlamentar",
                     "ListaParlamentarEmExercicio.Parlamentares.Parlamentar[].Mandato.Exercicios.Exercicio[].DataFim"},
}


@pytest.mark.parametrize("nome", SO_COM_FIXTURE)
def test_campos_que_o_coletor_usa_existem_nas_respostas_reais(nome):
    e = next(x for x in c.ENDPOINTS if x.nome == nome)
    reg = fixture(nome)
    if "colunas" in reg:
        faltam = {x for x in e.colunas_criticas if x not in reg["colunas"]}
        assert not faltam, f"colunas críticas ausentes: {faltam}"
        return
    f = reg["forma"]
    ausentes = {u for u in e.usados if not c.casa(u, f) and not c.sem_amostra(u, f)}
    assert ausentes == LACUNAS.get(nome, set()) | PRECISAM_DE_DADOS.get(nome, set()) & ausentes, f"{nome}: {ausentes}"


# respostas que podem vir vazias conforme o momento (sem despesas, sem vetos...); não é falha de contrato
PRECISAM_DE_DADOS = {
    "camara_despesas": {"dados[].mes", "dados[].tipoDespesa", "dados[].valorLiquido", "dados[].nomeFornecedor", "dados[].dataDocumento", "dados[].urlDocumento"},
}


def test_main_lista_os_endpoints_do_verificador_e_dos_coletores(monkeypatch, capsys):
    monkeypatch.setattr(c, "ENDPOINTS", list(c.ENDPOINTS))
    monkeypatch.setattr(sys, "argv", ["contratos", "--listar"])
    assert contratos.main() == 0
    nomes = [linha.split()[0] for linha in capsys.readouterr().out.splitlines()]
    assert {"camara_deputados", "go_suap", "tse_consulta_cand"} <= set(nomes) and len(nomes) == len(set(nomes))
