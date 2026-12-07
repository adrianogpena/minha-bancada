import json
from datetime import date

from coleta.federal import obras as ob
from coleta.federal.obras import legado
from nucleo.armazem import Armazem

HOJE = date(2026, 12, 1)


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


class Api:
    def __init__(self, obras, totais=None):
        self.obras = obras
        self.totais = totais or {}
        self.chamadas = []

    def __call__(self, url, params=None, **kw):
        self.chamadas.append(params)
        itens = [o for o in self.obras if o["situacao"] == params["situacao"]]
        if params["tamanho_da_pagina"] == 1:
            return {"data": itens[:1], "total_items": self.totais.get(params["situacao"], len(itens)), "total_pages": 1}
        de = (params["pagina"] - 1) * params["tamanho_da_pagina"]
        pagina = itens[de:de + params["tamanho_da_pagina"]]
        return {"data": pagina, "total_items": len(itens), "total_pages": max(1, -(-len(itens) // params["tamanho_da_pagina"]))}


def coletor(tmp_path):
    c = ob.Coletor(base=tmp_path / "base", hoje=HOJE, registro={})
    c.ufs = ["AP"]
    return c


def registros(c):
    return list(c.armazem.ler(c.CHAVE, "obra"))


def test_compacta_obra_com_cnpj_valido_sem_cpf_e_valor_somado():
    o = ob.compactar(obra("1-1", "Paralisada"))
    assert (o.id_fonte, o.nome, o.orgao, o.data, o.valor) == ("1-1", "URBANIZAÇÃO 1-1", "MINISTERIO DA ECONOMIA", "2021-08-24", 150.5)
    assert o.detalhes["executores"] == [{"nome": "MUNICIPIO DE LARANJAL DO JARI", "cnpj": "23066905000160"}, {"nome": "PESSOA FISICA"}]
    assert o.detalhes["fimPrevisto"] == "2027-06-26" and "inicioEfetivo" not in o.detalhes
    assert ob.compactar(obra("", "Paralisada")) is None


def test_coleta_totais_de_todas_as_situacoes_e_itens_so_de_paralisada_e_inacabada(tmp_path):
    c = coletor(tmp_path)
    c.json = Api([obra("1", "Paralisada"), obra("2", "Inacabada"), obra("3", "Concluída"), obra("4", "Paralisada")])
    c.coletar_uf_se_velha("AP")
    regs = registros(c)
    totais = next(r for r in regs if r["id_fonte"] == "uf|AP")
    assert totais["detalhes"]["coletadoEm"] == "2026-12-01" and totais["detalhes"]["totais"]["Paralisada"] == 2 and totais["detalhes"]["totais"]["Concluída"] == 1
    assert sorted(r["id_fonte"] for r in regs if r["id_fonte"] != "uf|AP") == ["1", "2", "4"]


def test_filtro_que_nao_valeu_mantem_o_anterior(tmp_path):
    c = coletor(tmp_path)
    c.gravar([ob.registro_totais("AP", {"Paralisada": 9}, "2026-01-01")])
    c.json = Api([obra("1", "Paralisada", uf="SP")])
    c.coletar_uf_se_velha("AP")
    assert registros(c)[0]["detalhes"]["totais"] == {"Paralisada": 9} and len(c.avisos) == 1


def test_total_diferente_dos_itens_lidos_mantem_o_anterior(tmp_path):
    c = coletor(tmp_path)
    c.gravar([ob.registro_totais("AP", {"Paralisada": 9}, "2026-01-01")])
    c.json = Api([obra("1", "Paralisada")], totais={"Paralisada": 5})
    c.coletar_uf_se_velha("AP")
    assert registros(c)[0]["detalhes"]["totais"] == {"Paralisada": 9} and "itens lidos" in c.avisos[0]


def test_coleta_recente_nao_e_lida_de_novo(tmp_path):
    c = coletor(tmp_path)
    c.gravar([ob.registro_totais("AP", {"Paralisada": 9}, "2026-11-28")])
    api = Api([])
    c.json = api
    c.coletar_uf_se_velha("AP")
    assert api.chamadas == []


def test_coleta_velha_troca_so_a_propria_uf_em_todos_os_anos(tmp_path):
    c = coletor(tmp_path)
    c.gravar([ob.registro_totais("AP", {"Paralisada": 1}, "2026-11-01"), ob.compactar(obra("velha", "Paralisada", dt_inicial_prevista="2019-01-01")),
              ob.registro_totais("SP", {"Paralisada": 1}, "2026-11-01"), ob.compactar(obra("sp", "Paralisada", uf="SP", dt_inicial_prevista=None))])
    c.json = Api([obra("nova", "Paralisada")])
    c.coletar_uf_se_velha("AP")
    assert sorted(r["id_fonte"] for r in registros(c)) == ["nova", "sp", "uf|AP", "uf|SP"]
    assert not c.armazem.caminho(c.CHAVE, "obra", 2019).exists()


def test_prazo_esgotado_nao_e_aviso_de_uf(tmp_path):
    c = ob.Coletor(base=tmp_path / "base", hoje=HOJE, registro={}, prazo_min=0)
    c.ufs = ["AP", "SP"]
    c.json = Api([])
    assert c.rodar() == 0 and "prazo esgotado" in c.avisos[0] and "sem rodar: SP" in c.avisos[0]


def test_legado_ida_e_volta(tmp_path):
    antigo = {"coletadoEm": "2026-12-01", "fonte": ob.URL, "totais": {"Paralisada": 2, "Concluída": 1}, "itens": [
        {"id": "1", "nome": "URBANIZAÇÃO 1", "situacao": "Paralisada", "inicioPrevisto": "2021-08-24", "fimPrevisto": "2027-06-26", "orgao": "MINISTERIO",
         "cnpjOrgao": "23066905000160", "executores": [{"nome": "MUNICIPIO", "cnpj": "23066905000160"}], "valorPrevisto": 150.5},
        {"id": "2", "nome": "SEM DATA", "situacao": "Inacabada", "executores": []}]}
    (tmp_path / "dados" / "obras").mkdir(parents=True)
    (tmp_path / "dados" / "obras" / "AP.json").write_text(json.dumps(antigo), encoding="utf-8")
    assert Armazem(tmp_path / "base").gravar(legado.PASTA, legado.migrar(tmp_path / "dados")) == 3
    legado.exportar(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "obras" / "AP.json").read_text(encoding="utf-8")) == antigo
