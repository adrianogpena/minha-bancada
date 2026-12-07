import json
from datetime import date

from coleta.federal import siconfi_municipios as mun
from coleta.federal.siconfi_municipios import legado
from nucleo.armazem import Armazem
from nucleo.esquemas import Despesa
from test_r_federal_siconfi import DCA

HOJE = date(2026, 10, 29)


def coletor(tmp_path):
    return mun.Coletor(base=tmp_path / "base", hoje=HOJE, registro={})


class Api:
    """Só os municípios de `com_dca` entregaram a DCA de 2024."""

    def __init__(self, com_dca):
        self.com_dca = com_dca
        self.chamadas = []

    def __call__(self, endereco, **kw):
        self.chamadas.append(endereco)
        entregue = "an_exercicio=2024" in endereco and any(f"id_ente={c}&" in endereco + "&" for c in self.com_dca)
        itens = [{**i, "populacao": 5000} for i in DCA] if entregue else []
        return {"items": itens, "hasMore": False}


def test_despesa_camara_pega_a_acao_legislativa_e_a_populacao(tmp_path):
    c = coletor(tmp_path)
    c.json = Api(["1600105"])
    reg = c.despesa_camara("1600105", 2024)
    assert reg["liquidada"] == 1159495141.52 and reg["empenhada"] == 1208171751.48 and reg["populacao"] == 5000
    assert "id_ente=1600105" in reg["fonte"] and "an_exercicio=2024" in reg["fonte"]


def test_despesa_camara_sem_dca_devolve_vazio(tmp_path):
    c = coletor(tmp_path)
    c.json = Api([])
    assert c.despesa_camara("1600105", 2024) == {}


def test_ultimo_ano_cai_para_o_ano_com_dca(tmp_path):
    c = coletor(tmp_path)
    c.json = Api([str(mun.SAO_PAULO)])
    assert c.ultimo_ano() == 2024
    c.json = Api([])
    assert c.ultimo_ano() is None


def test_a_consultar_pula_o_guardado_e_retenta_sem_dca_antigo():
    def reg(ibge, **d):
        return Despesa(fonte_id=mun.FONTE_ID, id_fonte=ibge, casa="c", tipo="outro", detalhes=d)

    guardados = {"1": reg("1", liquidada=1.0), "2": reg("2", semDca="2026-10-20"), "3": reg("3", semDca="2026-09-01")}
    assert mun.a_consultar(["1", "2", "3", "4"], guardados, HOJE) == ["3", "4"]


def test_coletar_uf_guarda_o_lido_e_nao_refaz(tmp_path):
    c = coletor(tmp_path)
    c.json = Api(["1600105"])
    c.coletar_uf("AP", ["1600105", "1600204"], 2024)
    por_id = {d["id_fonte"]: d for d in c.armazem.ler(c.CHAVE, "despesa", 2024)}
    assert por_id["1600105"]["valor"] == 1159495141.52 and por_id["1600204"]["detalhes"] == {"uf": "AP", "semDca": "2026-10-29", "coletadoEm": "2026-10-29"}
    api = Api(["1600105"])
    c.json = api
    c.coletar_uf("AP", ["1600105", "1600204"], 2024)
    assert api.chamadas == []


def test_coletar_uf_de_outra_uf_nao_apaga_a_primeira(tmp_path):
    c = coletor(tmp_path)
    c.json = Api(["1600105", "3550308"])
    c.coletar_uf("AP", ["1600105"], 2024)
    c.coletar_uf("SP", ["3550308"], 2024)
    assert sorted(d["id_fonte"] for d in c.armazem.ler(c.CHAVE, "despesa", 2024)) == ["1600105", "3550308"]


def test_coletar_uf_de_outro_ano_recomeca(tmp_path):
    c = coletor(tmp_path)
    c.gravar([mun.registro("1600105", 2023, "AP", {"liquidada": 1.0}, "2025-10-01")])
    c.json = Api(["1600105"])
    c.coletar_uf("AP", ["1600105"], 2024)
    assert [d["valor"] for d in c.armazem.ler(c.CHAVE, "despesa", 2024)] == [1159495141.52]


def test_prazo_esgotado_guarda_o_lido_e_encerra(tmp_path):
    c = mun.Coletor(base=tmp_path / "base", hoje=HOJE, registro={}, prazo_min=0)
    c.json = Api(["1600105"])
    try:
        c.coletar_uf("AP", ["1600105"], 2024)
    except Exception as e:  # noqa: BLE001
        assert "prazo" in str(e)
    assert not list(c.armazem.ler(c.CHAVE, "despesa", 2024))


def test_etapa_por_uf_usa_o_arquivo_de_municipios(tmp_path):
    arq = tmp_path / "municipios.json"
    arq.write_text(json.dumps({"A": "1600105", "B": "1600204", "C": "3550308"}), encoding="utf-8")
    c = coletor(tmp_path)
    c.municipios_ibge = arq
    c.ufs = ["AP"]
    c.json = Api(["1600105", str(mun.SAO_PAULO)])
    assert c.rodar() == 0 and not c.avisos
    assert sorted(d["id_fonte"] for d in c.armazem.ler(c.CHAVE, "despesa", 2024)) == ["1600105", "1600204"]


def test_legado_ida_e_volta(tmp_path):
    antigo = {"coletadoEm": "2026-10-29", "uf": "AP", "ano": 2024, "municipios": {
        "1600105": {"empenhada": 2.0, "liquidada": 1.0, "paga": 0.5, "populacao": 5000, "fonte": "https://x/1"},
        "1600204": {"semDca": "2026-10-29"}}}
    (tmp_path / "dados" / "siconfi_municipios").mkdir(parents=True)
    (tmp_path / "dados" / "siconfi_municipios" / "AP.json").write_text(json.dumps(antigo), encoding="utf-8")
    assert Armazem(tmp_path / "base").gravar(legado.PASTA, legado.migrar(tmp_path / "dados")) == 2
    legado.exportar(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "siconfi_municipios" / "AP.json").read_text(encoding="utf-8")) == antigo
