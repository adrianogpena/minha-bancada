import json
from datetime import date

from coleta.base import RAIZ
from coleta.federal import leis
from coleta.federal.leis import legado
from nucleo.armazem import Armazem
from nucleo.esquemas import Proposicao

PAGINA = (RAIZ / "tests" / "fixtures" / "leis" / "lexml_lei_9250.html").read_text(encoding="utf-8")
HOJE = date(2026, 12, 2)
TEXTO = "Altera a Lei nº 9.250, de 26 de dezembro de 1995, e a Lei nº 8.112, de 11 de dezembro de 1990."


def preparar(tmp_path):
    Armazem(tmp_path / "base").gravar("camara-proposicoes", [Proposicao(fonte_id="camara-proposicoes.teste", id_fonte="1", url="https://x", casa="camara", ementa=TEXTO)])
    return leis.Coletor(base=tmp_path / "base", hoje=HOJE, registro={})


class Resp:
    def __init__(self, texto):
        self.text = texto


def test_ler_pagina_pega_ementa_e_links():
    r = leis.ler_pagina(PAGINA)
    assert r["ementa"].startswith("Altera a legislação do imposto de renda") and "senado" in r and "camara" in r


def test_coleta_so_as_leis_novas_e_grava_ementa_e_links(tmp_path):
    c = preparar(tmp_path)
    pedidas = []
    c.get = lambda url, **k: pedidas.append(url) or Resp(PAGINA)
    cache = c.leis()
    assert len(pedidas) == 2 and len(cache) == 2
    r = next(iter(c.armazem.ler(c.CHAVE, "lei")))
    assert r["detalhes"]["links"] is True and r["detalhes"]["consultadoEm"] == "2026-12-02" and r["url"].startswith("https://www.lexml.gov.br/urn/")
    pedidas.clear()
    c.leis()
    assert pedidas == []


def test_lei_sem_ementa_so_volta_depois_do_intervalo(tmp_path):
    c = preparar(tmp_path)
    c.get = lambda url, **k: Resp("<html></html>")
    c.leis()
    pedidas = []
    c.get = lambda url, **k: pedidas.append(url) or Resp(PAGINA)
    c.leis()
    assert pedidas == []
    c.hoje = date(2026, 12, 20)
    c.leis()
    assert len(pedidas) == 2


def test_falhas_seguidas_encerram_a_coleta_do_dia_e_o_lido_e_gravado(tmp_path):
    c = preparar(tmp_path)
    c.orcamento = 5
    ok = iter([Resp(PAGINA)])

    def get(url, **k):
        try:
            return next(ok)
        except StopIteration:
            raise OSError("fora do ar") from None

    c.get = get
    c.leis()
    assert len(list(c.armazem.ler(c.CHAVE, "lei"))) == 1
    assert len(c.avisos) == 1 and "fora do ar" in c.avisos[0]


def test_orcamento_limita_as_consultas(tmp_path):
    c = preparar(tmp_path)
    c.orcamento = 1
    pedidas = []
    c.get = lambda url, **k: pedidas.append(url) or Resp(PAGINA)
    c.leis()
    assert len(pedidas) == 1


def test_legado_ida_e_volta(tmp_path):
    antigo = {"lei_aaaaaaaaaaaa": {"rotulo": "Lei nº 9.250/1995", "urn": "br:federal:lei:1995-12-26;9250", "ementa": "Altera.", "senado": "https://s", "camara": "https://c",
                                   "links": True, "consultadoEm": "2026-12-02"},
              "lei_bbbbbbbbbbbb": {"rotulo": "Lei nº 1/2000", "urn": "br:federal:lei:2000-01-01;1", "consultadoEm": "2026-01-01"}}
    (tmp_path / "dados").mkdir()
    (tmp_path / "dados" / "leis.json").write_text(json.dumps(antigo), encoding="utf-8")
    assert Armazem(tmp_path / "base").gravar(legado.PASTA, legado.migrar(tmp_path / "dados")) == 2
    legado.exportar(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "leis.json").read_text(encoding="utf-8")) == antigo
