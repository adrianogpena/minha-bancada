import datetime as dt

import coletar_legislaturas as col


class Resposta:
    def __init__(self, dados):
        self.dados = dados

    def json(self):
        return self.dados


def fontes(monkeypatch, pedidos, nomes_senado=("5",)):
    def get(s, url, **kw):
        params = kw.get("params") or {}
        pedidos.append((url, params.get("idLegislatura")))
        if url == col.CAMARA_TODOS:
            return Resposta({"dados": [{"uri": f"{col.CAMARA_API}/deputados/7", "nome": "ANA SOUZA", "nomeCivil": "Ana Maria Souza",
                                        "dataNascimento": "1970-01-02"}]})
        if url == f"{col.CAMARA_API}/deputados":
            linha = {"id": 7, "nome": "Ana Souza", "siglaUf": "SP"}
            return Resposta({"dados": [linha, linha]})
        if "/lista/legislatura/" in url:
            mandato = {"UfParlamentar": "BA", "PrimeiraLegislaturaDoMandato": {"NumeroLegislatura": "55"},
                       "SegundaLegislaturaDoMandato": {"NumeroLegislatura": "56"}}
            return Resposta({"ListaParlamentarLegislatura": {"Parlamentares": {"Parlamentar": [
                {"IdentificacaoParlamentar": {"CodigoParlamentar": c, "NomeParlamentar": "Beto", "NomeCompletoParlamentar": "Beto Lima"},
                 "Mandatos": {"Mandato": mandato}} for c in nomes_senado]}}})
        return Resposta({"DetalheParlamentar": {"Parlamentar": {"DadosBasicosParlamentar": {"DataNascimento": "1956-09-04"}}}})

    monkeypatch.setattr(col.comum, "get", get)


def test_coleta_junta_as_casas_e_depois_le_so_o_novo(tmp_path, monkeypatch):
    arquivo = tmp_path / "legislaturas.json"
    pedidos = []
    fontes(monkeypatch, pedidos)
    saida = col.coletar(object(), dt.date(2026, 12, 1), arquivo)
    assert saida["camara"] == [{"id": "7", "nomeCivil": "Ana Maria Souza", "nascimento": "1970-01-02", "nomes": ["ANA SOUZA", "Ana Souza"],
                                "vinculos": [["SP", 55], ["SP", 56], ["SP", 57]]}]
    assert saida["encerradas"] == [55, 56]
    assert saida["senado"] == [{"id": "5", "nomeCivil": "Beto Lima", "nascimento": "1956-09-04", "nomes": ["Beto"],
                                "vinculos": [["BA", 55], ["BA", 56]]}]

    pedidos.clear()
    fontes(monkeypatch, pedidos, ("5", "6"))
    outra = col.coletar(object(), dt.date(2026, 12, 2), arquivo)
    assert outra["camara"] == saida["camara"]
    assert [leg for url, leg in pedidos if url == f"{col.CAMARA_API}/deputados"] == [57]
    assert [url for url, _ in pedidos if url == col.CAMARA_TODOS] == []
    assert [url for url, _ in pedidos if url in (f"{col.SENADO_API}/5", f"{col.SENADO_API}/6")] == [f"{col.SENADO_API}/6"]
