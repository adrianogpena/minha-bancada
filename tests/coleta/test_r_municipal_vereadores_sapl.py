import json
from datetime import date
from types import SimpleNamespace

import pytest

from coleta import contratos, legado
from coleta.base import PrazoEsgotado
from coleta.municipal import vereadores_sapl
from coleta.municipal.vereadores_sapl import camaras, comum
from coleta.municipal.vereadores_sapl import legado as ponte
from nucleo import fontes
from nucleo.armazem import Armazem

HOJE = date(2026, 11, 28)
FIX = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"
API = json.loads((FIX / "sapl_camara_vereadores.json").read_text(encoding="utf-8"))
HTML = (FIX / "interlegis_sapl_cm.html").read_text(encoding="utf-8")
CAMARA = {"nome": "Câmara Municipal de Alfenas", "cnpj": "1", "municipio": "Alfenas", "url": "https://sapl.alfenas.mg.leg.br"}
OUTRA = {"nome": "Câmara Municipal de Outra", "cnpj": "2", "municipio": "Outra", "url": "https://sapl.outra.mg.leg.br"}


def coletor(tmp_path, hoje=HOJE, **kw):
    return vereadores_sapl.Coletor(base=tmp_path / "base", hoje=hoje, registro={}, **kw)


class Sapl:
    """Interlegis e SAPL das Câmaras simulados: registra as URLs pedidas; as de `falhar` dão erro."""

    def __init__(self, camaras=(CAMARA, OUTRA), falhar=()):
        self.camaras, self.falhar, self.chamadas = list(camaras), falhar, []

    def get(self, url, params=None, **kw):
        if url == comum.INTERLEGIS:
            return SimpleNamespace(text=HTML if params["p"] == 1 else "")
        raise AssertionError(url)

    def json(self, url, params=None, **kw):
        self.chamadas.append(url)
        if any(f in url for f in self.falhar):
            raise RuntimeError("fora do ar")
        caminho = url.rsplit("/api/parlamentares/", 1)[1].strip("/")
        lista = {"legislatura": API["legislatura"], "mandato": API["mandato"], "parlamentar": API["parlamentar"]}[caminho]
        return {"results": lista, "pagination": {"next_page": None}}


def com_cadastro(c, falso, camaras_=(CAMARA, OUTRA)):
    c.armazem.gravar(c.CHAVE, [
        *[comum.Camara(fonte_id=comum.F_INTERLEGIS, id_fonte=x["cnpj"], url=x["url"], uf="MG", nome=x["nome"], cnpj=x["cnpj"], municipio=x["municipio"])
          for x in camaras_],
        camaras.ColetaArquivo(fonte_id=comum.F_INTERLEGIS, id_fonte="camaras_sapl-MG", arquivo="camaras_sapl", uf="MG", coletado_em=c.hoje.isoformat())])
    c.json, c.get = falso.json, falso.get


def mandatos(c, uf="MG"):
    return [r for r in c.armazem.ler(c.CHAVE, "parlamentar") if r["uf"] == uf]


def test_camaras_da_pagina_le_cards_com_sapl():
    achadas, total = camaras.camaras_da_pagina(HTML)
    assert total == 3
    assert achadas and all(c["url"].startswith("https://sapl.") and not c["url"].endswith("/") for c in achadas)
    abre = next(c for c in achadas if c["municipio"] == "Abre Campo")
    assert abre["cnpj"] == "00.492.087/0001-61" and abre["url"] == "https://sapl.abrecampo.mg.leg.br"


def test_legislatura_atual_escolhe_a_que_contem_2025():
    assert camaras.legislatura_atual(API["legislatura"])["data_inicio"] == "2025-01-01"
    assert camaras.legislatura_atual([x for x in API["legislatura"] if x["data_inicio"] < "2025"]) is None


def test_itens_camara_titular_suplente_e_afastamento():
    leg = camaras.legislatura_atual(API["legislatura"])
    itens = camaras.itens_camara(CAMARA, leg, API["mandato"], API["parlamentar"])
    assert len(itens) == 4 and {i["cargo"] for i in itens} == {"VEREADOR"}
    assert {i["municipio"] for i in itens} == {"Alfenas"} and {i["camara"] for i in itens} == {CAMARA["url"]}
    assert [i["afastamento"] for i in itens].count(None) == 3
    assert any(i["afastamento"] == "2025-08-10" for i in itens)
    assert all("cpf" not in i and i["nome"] for i in itens)


def test_itens_camara_descarta_mandato_de_outra_legislatura():
    leg = camaras.legislatura_atual(API["legislatura"])
    antigo = {"parlamentar": API["mandato"][0]["parlamentar"], "titular": True, "data_inicio_mandato": "2009-01-01", "data_fim_mandato": "2012-12-31"}
    itens = camaras.itens_camara(CAMARA, leg, API["mandato"] + [antigo], API["parlamentar"])
    assert len(itens) == 4 and all(i["ingresso"] >= "2025-01-01" for i in itens)


def test_vencida_respeita_revisita_e_escalonamento():
    hoje = date(2026, 11, 28)
    assert camaras.vencida(None, "u", hoje)
    assert camaras.vencida({"lidoEm": "2026-11-01", "itens": [1]}, "u", hoje)
    assert not camaras.vencida({"lidoEm": "2026-11-28", "itens": [1]}, "u", hoje)
    assert not camaras.vencida({"lidoEm": "2026-11-28", "itens": []}, "u", hoje)
    assert camaras.vencida({"lidoEm": "2026-10-01", "itens": []}, "u", hoje)
    assert not camaras.vencida({"lidoEm": "2026-11-28", "erro": "x"}, "u", hoje)
    assert camaras.vencida({"lidoEm": "2026-11-27", "erro": "x"}, "u", hoje)


def test_etapas_e_contratos(tmp_path):
    assert [n for n, _ in coletor(tmp_path).etapas()] == comum.UFS_PADRAO
    assert vereadores_sapl.Coletor.CONTRATOS[0]["nome"] == "sapl_camara_vereadores" and (FIX / "sapl_camara_vereadores.json").exists()


def test_descobre_as_camaras_do_interlegis_quando_nao_ha_cadastro(tmp_path):
    c = coletor(tmp_path)
    falso = Sapl()
    c.get, c.json = falso.get, falso.json
    camaras.coletar_uf(c, "MG")
    cadastro = {r["id_fonte"]: r for r in c.armazem.ler(c.CHAVE, "camara")}
    assert cadastro["00.492.087/0001-61"]["url"] == "https://sapl.abrecampo.mg.leg.br" and all(r["uf"] == "MG" for r in cadastro.values())
    assert {r["lido_em"] for r in c.armazem.ler(c.CHAVE, "leitura")} == {"2026-11-28"} and set(cadastro) == {x["cnpj"] for x in camaras.camaras_da_pagina(HTML)[0]}


def test_coletar_uf_cache_e_falha_isolada(tmp_path):
    c = coletor(tmp_path)
    falso = Sapl(falhar=("outra",))
    com_cadastro(c, falso)
    camaras.coletar_uf(c, "MG")
    lidos = {r["url"]: r for r in c.armazem.ler(c.CHAVE, "leitura")}
    assert len([m for m in mandatos(c) if m["detalhes"]["camara"] == CAMARA["url"]]) == 4
    assert "erro" not in lidos[CAMARA["url"]] and "erro" in lidos[OUTRA["url"]] and not [m for m in mandatos(c) if m["detalhes"]["camara"] == OUTRA["url"]]
    antes = len(falso.chamadas)
    camaras.coletar_uf(c, "MG")
    assert len(falso.chamadas) == antes
    c.hoje = date(2026, 11, 29)
    camaras.coletar_uf(c, "MG")
    assert falso.chamadas[antes:] == ["https://sapl.outra.mg.leg.br/api/parlamentares/legislatura/"]


def test_erro_mantem_os_itens_anteriores(tmp_path):
    c = coletor(tmp_path)
    com_cadastro(c, Sapl(), (CAMARA,))
    camaras.coletar_uf(c, "MG")
    c.hoje = date(2026, 12, 20)
    falso = Sapl(falhar=("alfenas",))
    c.json = falso.json
    camaras.coletar_uf(c, "MG")
    assert len(mandatos(c)) == 4
    assert next(iter(c.armazem.ler(c.CHAVE, "leitura")))["erro"].startswith("RuntimeError")


def test_descoberta_so_depois_de_trinta_dias(tmp_path):
    c = coletor(tmp_path)
    falso = Sapl()
    com_cadastro(c, falso)
    camaras.coletar_uf(c, "MG")
    c.hoje = date(2026, 12, 20)
    c.get = lambda url, **kw: (_ for _ in ()).throw(AssertionError("não devia redescobrir"))
    camaras.coletar_uf(c, "MG")
    c.hoje = date(2026, 12, 28)
    c.get = falso.get
    camaras.coletar_uf(c, "MG")
    assert {r["id_fonte"] for r in c.armazem.ler(c.CHAVE, "camara")} == {x["cnpj"] for x in camaras.camaras_da_pagina(HTML)[0]}


def test_so_a_uf_lida_e_trocada(tmp_path):
    c = coletor(tmp_path)
    com_cadastro(c, Sapl(), (CAMARA,))
    camaras.coletar_uf(c, "MG")
    c.armazem.gravar(c.CHAVE, [comum.mandato("PR", {"municipio": "X", "camara": "https://sapl.x.pr.leg.br", "nome": "Fulano", "idParlamentar": 1,
                                                   "titular": True, "ingresso": "2025-01-01"})])
    c.hoje = date(2026, 12, 20)
    camaras.coletar_uf(c, "MG")
    assert len(mandatos(c, "MG")) == 4 and [m["nome"] for m in mandatos(c, "PR")] == ["Fulano"]


def test_prazo_esgotado_guarda_o_que_foi_lido(tmp_path):
    c = coletor(tmp_path)
    falso = Sapl()
    com_cadastro(c, falso, (CAMARA,))

    def json(url, params=None, **kw):
        raise PrazoEsgotado("prazo de coleta esgotado")

    c.json = json
    camaras.coletar_uf(c, "MG")
    assert any("prazo esgotado" in a for a in c.avisos) and mandatos(c) == []


# ------------------------------------------------------------------ ida e volta do legado

def antigo():
    leg = camaras.legislatura_atual(API["legislatura"])
    itens = camaras.itens_camara(CAMARA, leg, API["mandato"], API["parlamentar"])
    return {
        "MG/camaras_sapl.json": {"coletadoEm": "2026-11-28", "fonte": comum.INTERLEGIS, "camaras": [{**OUTRA, "cnpj": "3", "municipio": None, "url": "https://sapl.z.mg.leg.br"}, CAMARA, OUTRA]},
        "MG/vereadores_sapl.json": {"coletadoEm": "2026-11-28", "fonte": comum.INTERLEGIS, "camaras": {
            CAMARA["url"]: {"municipio": "Alfenas", "nome": CAMARA["nome"], "cnpj": "1", "lidoEm": "2026-11-28", "itens": itens},
            OUTRA["url"]: {"municipio": "Outra", "nome": OUTRA["nome"], "cnpj": "2", "lidoEm": "2026-11-28", "itens": [], "erro": "RuntimeError: fora do ar"}}},
        "PR/camaras_sapl.json": {"coletadoEm": "2026-11-20", "fonte": comum.INTERLEGIS, "camaras": []},
        "PR/vereadores_sapl.json": {"coletadoEm": "2026-11-20", "fonte": comum.INTERLEGIS, "camaras": {}},
    }


def test_legado_ida_e_volta(tmp_path):
    original = antigo()
    for nome, dados in original.items():
        arq = tmp_path / "dados" / "municipais" / nome
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    armazem = Armazem(tmp_path / "base")
    assert armazem.gravar("vereadores-sapl", list(ponte.migrar(tmp_path / "dados"))) > 0
    assert len([r for r in armazem.ler("vereadores-sapl", "parlamentar")]) == 4
    ponte.exportar(tmp_path / "base", tmp_path / "saida")
    for nome, dados in original.items():
        assert json.loads((tmp_path / "saida" / "municipais" / nome).read_text(encoding="utf-8")) == dados, nome


def test_legado_descoberto_pela_base():
    assert "coleta.municipal.vereadores_sapl.legado" in [m.__name__ for m in legado.modulos_legado(fontes.carregar())]
