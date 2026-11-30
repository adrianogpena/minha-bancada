"""O conferir_dados.py não acusa o site gerado dos dados mínimos e acusa quando um dado é perdido, alterado, inventado ou religado."""
import json

import pytest

import conferir_dados
import dados_minimos


@pytest.fixture
def pastas(tmp_path):
    site = dados_minimos.gerar_tudo_completo(tmp_path)
    return tmp_path / "dados", site


def mudar(caminho, fn):
    obj = json.loads(caminho.read_text(encoding="utf-8"))
    fn(obj)
    caminho.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def achados(r):
    return {(v, t) for (v, t), itens in r.problemas.items() if itens}


def test_site_recem_gerado_nao_tem_problema(pastas):
    r = conferir_dados.conferir(*pastas)
    assert r.total_problemas() == 0, r.markdown()
    assert r.conferidos["câmara: total de despesas"] == 1 and r.conferidos["senado: votos por votação"] == 1


@pytest.mark.parametrize("arquivo,estrago,esperado", [
    ("deputado/101.json", lambda f: f["despesas"].update(total=999.0), ("câmara: total de despesas", "alterado")),
    ("deputado/101.json", lambda f: f["votos"].clear(), ("câmara: votos da ficha", "perdido")),
    ("votacao/1-1.json", lambda f: f["votos"][0].update(voto="abstencao"), ("câmara: votos por votação", "inventado")),
    ("senador/7.json", lambda f: f["proposicoes"].append({"id": "404"}), ("senado: proposições da ficha", "inventado")),
    ("deputado/101.json", lambda f: f.update(pessoa="pes_000000000000"), ("núcleo: referências a pessoas", "ligacao")),
    ("nucleo/pessoas.json", lambda f: f.append(dict(f[0])), ("núcleo: ids sem repetição", "ligacao")),
    ("proposicoes.json", lambda f: f.clear(), ("proposições: todas no índice", "perdido")),
])
def test_acusa_o_estrago(pastas, arquivo, estrago, esperado):
    mudar(pastas[1] / arquivo, estrago)
    assert esperado in achados(conferir_dados.conferir(*pastas))


def test_acusa_deputado_sem_arquivo(pastas):
    mudar(pastas[0] / "deputados.json", lambda ids: ids.append(999))
    assert ("câmara: deputados", "perdido") in achados(conferir_dados.conferir(*pastas))


@pytest.mark.parametrize("casa,arquivo,zerar", [
    ("câmara", "deputados/101.json", lambda f: f["despesas"].update(itens=[])),
    ("senado", "senado_ceaps.json", lambda f: f.update(itens={})),
])
def test_acusa_casa_sem_nenhum_gasto(pastas, casa, arquivo, zerar):
    if not (pastas[0] / arquivo).exists():
        (pastas[0] / arquivo).write_text('{"ano": 2026, "itens": {"7": [{"valor": 1}]}}', encoding="utf-8")
    mudar(pastas[0] / arquivo, zerar)
    assert (f"{casa}: gastos da Casa não zerados", "perdido") in achados(conferir_dados.conferir(*pastas))


def test_retrato_acusa_ligacao_que_mudou_ou_sumiu(pastas, tmp_path):
    retrato = tmp_path / "conferencia" / "ligacoes.json"
    assert conferir_dados.conferir(*pastas, retrato).total_problemas() == 0
    assert conferir_dados.conferir(*pastas, retrato).total_problemas() == 0
    mudar(retrato, lambda a: a.update({"camara|101": "pes_111111111111", "senado|999": "pes_222222222222"}))
    r = conferir_dados.conferir(*pastas, retrato)
    assert len(r.problemas[("ligações: mudanças desde a conferência anterior", "mudou")]) == 2


def test_so_termina_com_erro_no_modo_estrito(pastas, tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    mudar(pastas[1] / "proposicoes.json", lambda f: f.clear())
    args = ["--bruto", str(pastas[0]), "--site", str(pastas[1]), "--saida", str(tmp_path / "rel.json")]
    assert conferir_dados.main(args) == 0 and conferir_dados.main([*args, "--estrito"]) == 1
    assert json.loads((tmp_path / "rel.json").read_text(encoding="utf-8"))["problemas"] > 0
