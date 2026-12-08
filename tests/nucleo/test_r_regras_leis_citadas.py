import json
from pathlib import Path

from gerar import proposicoes as gerar_proposicoes
from gerar.principal import TIPOS_PROJETO, destino_projeto
from nucleo import regras_leis as regras_leis_citadas


def test_citacoes_com_data_completa():
    t = ("Altera a Lei nº 9.250 de 26 de dezembro de 1995, o Decreto-Lei nº 2.848, de 7 de dezembro de 1940 (Código Penal), "
         "a Medida Provisória nº 2.200-2, de 24 de agosto de 2001, a Lei nº 8.080/90 e a Constituição Federal; repete a Lei nº 9.250, de 26 de dezembro de 1995.")
    achadas = regras_leis_citadas.citacoes(t)
    assert [(l["rotulo"], l["urn"]) for l in achadas] == [
        ("Lei nº 9.250/1995", "br:federal:lei:1995-12-26;9250"),
        ("Decreto-Lei nº 2.848/1940", "br:federal:decreto.lei:1940-12-07;2848"),
        ("Medida Provisória nº 2.200-2/2001", "br:federal:medida.provisoria:2001-08-24;2200-2"),
        ("Constituição Federal de 1988", "br:federal:constituicao:1988-10-05;1988")]   # a Lei 8.080/90 não tem data: não liga
    assert achadas[0]["id"] == regras_leis_citadas.citacoes("Lei nº 9.250, de 26 de dezembro de 1995")[0]["id"]   # id só depende da URN
    assert regras_leis_citadas.url_lexml(achadas[0]["urn"]) == "https://www.lexml.gov.br/urn/urn:lex:br:federal:lei:1995-12-26;9250"
    assert regras_leis_citadas.citacoes(None) == [] and regras_leis_citadas.citacoes("Lei de 1º de maio de 2000") == []


def test_ficha_traz_ementa_inteira_e_leis(tmp_path):
    longa = "Altera a Lei nº 9.250, de 26 de dezembro de 1995, " + "para algo muito longo " * 12
    deps = {1: {"nome": "Ana", "partido": "PT", "uf": "SP", "proposicoes": [{"id": 5, "tipo": "PL", "numero": 9, "ano": 2026, "ementa": longa}]}}
    detalhes = {"5": {"regime": ".", "tramitacao": "Apresentação", "dataSituacao": "2026-10-29", "ementaDetalhada": "Detalhe",
                      "inteiroTeor": "https://www.camara.leg.br/x", "apensadoA": "7", "relator": "220645"}}
    lei = regras_leis_citadas.citacoes(longa)[0]
    gerar_proposicoes.gerar(tmp_path, deps, detalhes, {}, {}, {}, [], {}, [], TIPOS_PROJETO, destino_projeto, {},
                            {"5": ["Saúde"]}, {lei["id"]: {"ementa": "Resumo oficial", "senado": "https://s", "camara": "https://c"}})
    lido = lambda n: json.loads((tmp_path / n).read_text(encoding="utf-8"))
    ficha = lido("proposicao/c-2026.json")["5"]
    assert ficha["em"] == longa.strip() and len(lido("proposicoes.json")[0]["e"]) == gerar_proposicoes.TAMANHO_EMENTA
    assert ficha["ed"] == "Detalhe" and ficha["tm"] == ["Saúde"] and ficha["pr"] == "7" and ficha["rl"] == "220645" and ficha["tx"] == "https://www.camara.leg.br/x"
    assert "rg" not in ficha   # regime "." é vazio na Câmara
    assert ficha["ls"] == [lei["id"]]
    assert lido("leis.json") == {lei["id"]: {"r": "Lei nº 9.250/1995", "u": regras_leis_citadas.url_lexml(lei["urn"]), "e": "Resumo oficial", "s": "https://s", "c": "https://c"}}
