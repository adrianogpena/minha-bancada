import csv
import io
import json
import zipfile

import pytest

from coleta.federal import receita as R
from coleta.federal.receita import modelos
from gerar import empresas as gerar_empresas


TIM = "02421421"
VIVO = "02558157"


def zip_csv(caminho, linhas):
    """ZIP com um CSV no layout da Receita: `;`, aspas, latin-1, sem cabeçalho, arquivo de nome estranho."""
    buf = io.StringIO()
    csv.writer(buf, delimiter=";", quoting=csv.QUOTE_ALL, lineterminator="\n").writerows(linhas)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(caminho, "w") as z:
        z.writestr("K3241.K03200Y0.D60913.ESTABELE", buf.getvalue().encode("latin-1"))


def estab(raiz, ordem, matriz, situacao, abertura, cnae, sec="", uf="SP", mun="7107"):
    c = [""] * 30
    c[:4] = [raiz, ordem, "00", matriz]
    c[5], c[6], c[10], c[11], c[12], c[19], c[20] = situacao, "20200101", abertura, cnae, sec, uf, mun
    return c


@pytest.fixture
def pasta(tmp_path):
    p = tmp_path / "bruto" / "2026-09"
    for i in R.PARTES:
        zip_csv(p / f"Empresas{i}.zip", [[TIM, "TIM S A", "2046", "10", "1.000.000,50", "05", ""], ["99999999", "Outra", "2062", "49", "0,00", "01", ""]]
                if i == 0 else [])
        zip_csv(p / f"Estabelecimentos{i}.zip", [estab(TIM, "0001", "1", "02", "19981101", "6190601", "6110801,6190699"), estab(TIM, "0002", "2", "02", "20100101", "6190601"),
                                                 estab(VIVO, "0001", "1", "08", "00000000", "6110801"), estab("99999999", "0001", "1", "02", "20200101", "4711302")]
                if i == 0 else [])
        zip_csv(p / f"Socios{i}.zip", [[TIM, "1", "TELECOM ITALIA", "***000000**", "22", "19981101", "", "", "", "", "0"],
                                       [TIM, "2", "Ana  Souza", "***123456**", "49", "20200101", "", "", "", "", "5"], ["99999999", "2", "Fora", "", "49", "", "", "", "", "", "0"]]
                if i == 0 else [])
    zip_csv(p / "Cnaes.zip", [["6190601", "Provedores de acesso"], ["6110801", "Telefonia"], ["6190699", "Outras"], ["4711302", "Supermercados"]])
    zip_csv(p / "Naturezas.zip", [["2046", "Sociedade Anônima Aberta"], ["2062", "Sociedade Limitada"]])
    zip_csv(p / "Qualificacoes.zip", [["22", "Sócio"], ["49", "Sócio-Administrador"]])
    zip_csv(p / "Municipios.zip", [["7107", "SAO PAULO"], ["1", "Outro"]])
    return p


def montar_empresas(tmp_path, pasta):
    saida, tabelas = R.montar(pasta, {TIM, VIVO})
    destino = tmp_path / "bruto" / "receita"
    (destino / "cnpj").mkdir(parents=True)
    for nn in {raiz[:2] for raiz in saida}:
        (destino / "cnpj" / f"{nn}.json").write_text(json.dumps({k: v for k, v in saida.items() if k[:2] == nn}), encoding="utf-8")
    (destino / "tabelas.json").write_text(json.dumps(tabelas), encoding="utf-8")
    (destino / "_coleta.json").write_text(json.dumps({"competencia": "2026-09", "coletadoEm": "2026-10-01", "fonte": modelos.PAGINA}), encoding="utf-8")
    return tmp_path / "bruto"


def test_empresas_junta_receita_com_a_primeira_nota(tmp_path, pasta):
    bruto = montar_empresas(tmp_path, pasta)
    r = gerar_empresas.construir(bruto, {f"for_{TIM}", f"for_{VIVO}", "for_pf_x", "for_00000000"}, {f"for_{TIM}": ("1999-02-01", "1999-12-31")})
    assert set(r["empresas"]) == {f"for_{TIM}", f"for_{VIVO}"}
    e = r["empresas"][f"for_{TIM}"]
    assert e["primeiraNota"] == "1999-02-01" and e["diasAteNota"] == 92 and r["fonte"]["competencia"] == "2026-09"
    assert "primeiraNota" not in r["empresas"][f"for_{VIVO}"] and "diasAteNota" not in r["empresas"][f"for_{VIVO}"]
    assert r["tabelas"]["situacao"]["02"] == "Ativa" and r["tabelas"]["cnae"]["6190601"] == "Provedores de acesso"
    assert r["fonte"]["url"].startswith("https://")
    gerar_empresas.salvar_empresas(r, tmp_path / "site")
    assert (tmp_path / "site" / "nucleo" / "empresas.json").is_file()


def test_empresas_sem_coleta_da_receita_gera_arquivo_vazio(tmp_path):
    r = gerar_empresas.construir(tmp_path, {f"for_{TIM}"}, {})
    assert r["fonte"] is None and r["empresas"] == {}
    gerar_empresas.salvar_empresas(r, tmp_path / "site")
    assert json.loads((tmp_path / "site" / "nucleo" / "empresas.json").read_text(encoding="utf-8"))["empresas"] == {}
