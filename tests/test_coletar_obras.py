import datetime as dt

import pytest

import coleta_comum as comum
import coletar_obras as ob
import gerar_obras

HOJE = dt.date(2026, 12, 1)


def obra(ident, situacao, uf="AP", **extra):
    base = {"id_projeto_investimento": ident, "desc_nome": f"  URBANIZAÇÃO {ident} ", "situacao": situacao, "uf_principal": uf,
            "dt_inicial_prevista": "2021-08-24", "dt_final_prevista": "2027-06-26", "dt_inicial_efetiva": None,
            "organizacao_resp": "MINISTERIO DA ECONOMIA", "cnpj_organizacao_resp": None,
            "executores": [{"organizacao_executor": "MUNICIPIO DE LARANJAL DO JARI", "cnpj_executor": "23066905000160"},
                           {"organizacao_executor": "PESSOA FISICA", "cnpj_executor": "52998224725"}],
            "investimentos_previstos": [{"vl_investimento_previsto": 100.5, "desc_nome_fonte_recurso": "Federal"},
                                        {"vl_investimento_previsto": 50, "desc_nome_fonte_recurso": "Estadual"}]}
    base.update(extra)
    return base


class Resposta:
    def __init__(self, dados):
        self.dados = dados

    def raise_for_status(self):
        pass

    def json(self):
        return self.dados


class Sessao:
    def __init__(self, obras, totais=None):
        self.obras = obras
        self.totais = totais or {}
        self.chamadas = []

    def get(self, url, params=None, timeout=None):
        self.chamadas.append(params)
        itens = [o for o in self.obras if o["situacao"] == params["situacao"]]
        if params["tamanho_da_pagina"] == 1:
            return Resposta({"data": itens[:1], "total_items": self.totais.get(params["situacao"], len(itens)), "total_pages": 1})
        de = (params["pagina"] - 1) * params["tamanho_da_pagina"]
        pagina = itens[de:de + params["tamanho_da_pagina"]]
        return Resposta({"data": pagina, "total_items": len(itens), "total_pages": max(1, -(-len(itens) // params["tamanho_da_pagina"]))})


@pytest.fixture(autouse=True)
def sem_pausa(monkeypatch, tmp_path):
    monkeypatch.setattr(ob, "PAUSA", 0)
    monkeypatch.setattr(ob, "DADOS", tmp_path / "obras")


def test_compacta_obra_com_cnpj_valido_sem_cpf_e_valor_somado():
    item = ob.compactar(obra("1-1", "Paralisada"))
    assert item == {"id": "1-1", "nome": "URBANIZAÇÃO 1-1", "situacao": "Paralisada", "inicioPrevisto": "2021-08-24", "fimPrevisto": "2027-06-26",
                    "orgao": "MINISTERIO DA ECONOMIA", "executores": [{"nome": "MUNICIPIO DE LARANJAL DO JARI", "cnpj": "23066905000160"},
                                                                       {"nome": "PESSOA FISICA"}], "valorPrevisto": 150.5}
    assert ob.compactar(obra("", "Paralisada")) is None


def test_coleta_totais_de_todas_as_situacoes_e_itens_so_de_paralisada_e_inacabada(tmp_path):
    s = Sessao([obra("1", "Paralisada"), obra("2", "Inacabada"), obra("3", "Concluída"), obra("4", "Paralisada")])
    ob.coletar(["AP"], HOJE, s, ob.Prazo(None))
    dados = comum.ler(ob.DADOS / "AP.json")
    assert dados["coletadoEm"] == "2026-12-01" and dados["totais"]["Paralisada"] == 2 and dados["totais"]["Concluída"] == 1
    assert [i["id"] for i in dados["itens"]] == ["1", "2", "4"]
    assert all(c["uf_principal"] == "AP" and c["tamanho_da_pagina"] in (1, 200) for c in s.chamadas)
    assert not any(c["situacao"] == "Concluída" and c["tamanho_da_pagina"] == 200 for c in s.chamadas)


def test_filtro_que_nao_valeu_mantem_o_arquivo_anterior():
    comum.salvar(ob.DADOS / "AP.json", {"coletadoEm": "2026-01-01", "totais": {"Paralisada": 9}, "itens": []})
    s = Sessao([obra("1", "Paralisada", uf="SP")])
    ob.coletar(["AP"], HOJE, s, ob.Prazo(None))
    assert comum.ler(ob.DADOS / "AP.json")["totais"] == {"Paralisada": 9}


def test_total_diferente_dos_itens_lidos_mantem_o_arquivo_anterior():
    comum.salvar(ob.DADOS / "AP.json", {"coletadoEm": "2026-01-01", "totais": {"Paralisada": 9}, "itens": []})
    s = Sessao([obra("1", "Paralisada")], totais={"Paralisada": 5})
    ob.coletar(["AP"], HOJE, s, ob.Prazo(None))
    assert comum.ler(ob.DADOS / "AP.json")["totais"] == {"Paralisada": 9}


def test_coleta_recente_nao_e_lida_de_novo():
    comum.salvar(ob.DADOS / "AP.json", {"coletadoEm": "2026-11-28", "totais": {"Paralisada": 9}, "itens": []})
    s = Sessao([])
    ob.coletar(["AP"], HOJE, s, ob.Prazo(None))
    assert s.chamadas == []


def test_gerar_escreve_uf_e_indice_e_sem_dados_nao_falha(tmp_path):
    bruto, saida = tmp_path / "dados", tmp_path / "site"
    assert gerar_obras.salvar_obras(gerar_obras.construir(bruto), saida) == 0
    comum.salvar(bruto / "obras" / "AP.json", {"coletadoEm": "2026-12-01", "fonte": "u", "totais": {"Paralisada": 1},
                                               "itens": [ob.compactar(obra("1", "Paralisada"))]})
    assert gerar_obras.salvar_obras(gerar_obras.construir(bruto), saida) == 1
    assert comum.ler(saida / "obras" / "indice.json") == [{"uf": "AP", "coletadoEm": "2026-12-01", "totais": {"Paralisada": 1}}]
    assert comum.ler(saida / "obras" / "AP.json")["itens"][0]["id"] == "1"
