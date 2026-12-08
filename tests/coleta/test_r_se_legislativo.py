import json
from datetime import date
from pathlib import Path

from coleta import contratos
from coleta.estaduais import se
from coleta.estaduais.se import comum, legislativo

HOJE = date(2026, 6, 1)
FIX = Path(contratos.SCRIPTS).parent / "tests" / "fixtures" / "contratos"


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path):
    return se.Coletor(base=tmp_path / "base", hoje=HOJE, registro={})


class Resposta:
    def __init__(self, text):
        self.text = text


def test_deputados_da_pagina_do_contrato():
    lista = legislativo.deputados_da_pagina(amostra("estadual_se_deputados")["trecho"])
    assert len(lista) == 3
    d = lista[0]
    assert d["id"].isdigit() and d["nome"] and d["partido"] and d["foto"].startswith("https://")
    assert d["fonte"] == comum.FICHA.format(d["id"]) and d["titular"] is True and d["email"] is None


def test_conferir_contrato_deputados():
    assert legislativo._conferir_deputados(amostra("estadual_se_deputados")) == ([], [])
    falhas, _ = legislativo._conferir_deputados({"trecho": "<html></html>"})
    assert falhas
    sem_dados = ('<article class="qodef-portfolio-item"><a href="https://aleselegis.al.se.leg.br/spl/parlamentar.aspx?id=7"></a>'
                 '<h4 class="qodef-item-title">Fulano</h4></article>')
    assert legislativo._conferir_deputados({"trecho": sem_dados}) == (["cartão sem partido: Fulano", "cartão sem foto: Fulano"], [])


def test_cartao_repetido_conta_uma_vez():
    cartao = ('<article class="qodef-portfolio-item mix"><a href="https://aleselegis.al.se.leg.br/spl/parlamentar.aspx?id=7"><img src="https://x/f.jpg"></a>'
              '<h4 class="qodef-item-title"><a href="x"> Fulano </a></h4><div class="qodef-ptf-category-holder"><span>PT</span></div></article>')
    lista = legislativo.deputados_da_pagina(cartao + cartao)
    assert [d["id"] for d in lista] == ["7"] and lista[0]["nome"] == "Fulano" and lista[0]["partido"] == "PT"
    assert legislativo.deputados_da_pagina("<html></html>") == []


def test_completar_com_tse_preenche_nome_civil_quando_um_so_casa():
    lista = [{"nome": "Carminha Paiva", "nomeCivil": "Carminha Paiva"}, {"nome": "Luizão Donatrampi", "nomeCivil": "Luizão Donatrampi"},
             {"nome": "Paulo Júnior", "nomeCivil": "Paulo Júnior"}, {"nome": "Kitty Lima", "nomeCivil": "Kitty Lima"},
             {"nome": "Luciano Silva", "nomeCivil": "Luciano Silva"}]
    eleitos = [{"urna": "Carminha", "nome": "Maria do Carmo Paiva da Silva"}, {"urna": "Luizao Dona Trampi", "nome": "Jose Luiz da Mota Cruz"},
               {"urna": "Paulo Jr", "nome": "Paulo Roberto de Santana Junior"}, {"urna": "Luciano Bispo", "nome": "Luciano Bispo de Lima"},
               {"urna": "Luciano Pimentel", "nome": "Luciano Azevedo Pimentel"}]
    legislativo.completar_com_tse(lista, eleitos)
    assert [d["nomeCivil"] for d in lista] == ["Maria do Carmo Paiva da Silva", "Jose Luiz da Mota Cruz", "Paulo Roberto de Santana Junior", "Kitty Lima", "Luciano Silva"]


def test_etapa_deputados_grava_com_nome_civil_do_tse(tmp_path, monkeypatch):
    c = coletor(tmp_path)
    monkeypatch.setattr(c, "get", lambda url, **kw: Resposta(amostra("estadual_se_deputados")["trecho"]))
    monkeypatch.setattr(c, "deputados_do_tse", lambda uf: [{"id": "1", "nome": "Adailton Martins", "nomeCivil": "Adailton Martins de Oliveira Filho"}])
    legislativo.deputados(c)
    gravados = list(c.armazem.ler(c.CHAVE, "parlamentar"))
    assert len(gravados) == 3 and all(r["casa"] == "alese" and r["uf"] == "SE" and r["fonte_id"] == comum.F_SITE for r in gravados)
    adailton = next(r for r in gravados if r["nome"] == "Adailton Martins")
    assert adailton["nome_civil"] == "Adailton Martins de Oliveira Filho" and adailton["url"] == comum.FICHA.format(adailton["id_fonte"])
    assert sorted(r["detalhes"]["ordem"] for r in gravados) == [0, 1, 2]
    assert [d["nome"] for d in comum.deputados(c)] == [r["nome"] for r in comum.por_ordem(gravados)]


def test_etapa_deputados_sem_cartoes_avisa_e_mantem_a_lista(tmp_path, monkeypatch, capsys):
    c = coletor(tmp_path)
    c.gravar([comum.parlamentar({"id": "9", "nome": "Antigo"}, 0)])
    monkeypatch.setattr(c, "get", lambda url, **kw: Resposta("<html></html>"))
    legislativo.deputados(c)
    assert "nenhum deputado na página inicial" in capsys.readouterr().err
    assert [r["nome"] for r in c.armazem.ler(c.CHAVE, "parlamentar")] == ["Antigo"]


def test_coletor_declara_etapas_e_contratos():
    c = se.Coletor(registro={})
    nomes = [n for n, _ in c.etapas()]
    assert nomes == ["deputados", "ressarcimento", "remuneração e gabinete", "contratos do órgão", "contratos no PNCP", "concluir"]
    assert [x["nome"] for x in se.Coletor.CONTRATOS] == [f"estadual_se_{x}" for x in ("deputados", "ressarcimento", "folha", "contratos", "pncp")]
    for x in se.Coletor.CONTRATOS:
        assert callable(x["buscar"]) and callable(x["html"]) and (FIX / f"{x['nome']}.json").exists()


def test_concluir_so_marca_completa_sem_avisos(tmp_path):
    c = coletor(tmp_path)
    assert c.completa
    c.avisar("falha")
    c.concluir()
    assert c.completa and "completaEm" not in c.estado
    c.avisos.clear()
    c.concluir()
    assert not c.completa and c.estado["completaEm"] == HOJE.isoformat()
