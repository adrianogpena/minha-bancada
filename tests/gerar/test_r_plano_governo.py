import json

from coleta.tse.planos.modelos import FONTE_ID, PlanoGoverno
from gerar import plano_governo
from nucleo.armazem import Armazem
from nucleo.esquemas import Proposicao

SQ = "280000000001"
EIXOS = [{"numero": n, "titulo": f"Eixo {n}", "pagina": 10 + n} for n in range(1, 7)]


def plano(sq, situacao, eixos=EIXOS, nome="ANA UM", cargo="PRESIDENTE", uf="BR"):
    return PlanoGoverno(fonte_id=FONTE_ID, id_fonte=sq, ano=2026, url=f"https://tse/{sq}", cargo=cargo, uf=uf, nome=nome,
                        situacao=situacao, detalhes={"paginas": 40, "eixos": eixos})


def prop(fonte, id_, ementa, temas=None):
    return Proposicao(fonte_id=fonte, id_fonte=id_, ano=2026, tipo="MPV", numero="1", ementa=ementa, casa="camara",
                      detalhes={"temas": temas} if temas else {})


def montar(tmp_path, planos):
    base, saida = tmp_path / "base", tmp_path / "site"
    a = Armazem(base)
    a.gravar("tse-planos", planos)
    a.gravar("executivo", [prop("executivo.camara_executivo", "10", "Abre crédito extraordinário, em favor do Ministério da Saúde, no valor de R$ 1,00."),
                           prop("executivo.camara_executivo", "11", "Institui um programa.")])
    a.gravar("camara-proposicoes", [prop("camara-proposicoes.camara_proposicao", "10", "x", ["Finanças Públicas e Orçamento"]),
                                    prop("camara-proposicoes.camara_proposicao", "11", "y", ["Educação", "Saúde"]),
                                    prop("camara-proposicoes.camara_proposicao", "12", "fora do Executivo", ["Educação"])])
    (saida / "p" / "t" / "2026").mkdir(parents=True)
    (saida / "p" / "t" / "2026" / "BR.json").write_text(json.dumps({SQ: {"pessoa": "pes_abc"}}), encoding="utf-8")
    return base, saida


def test_plano_do_eleito_com_a_relacao_de_cada_proposta(tmp_path):
    base, saida = montar(tmp_path, [plano(SQ, "ELEITO"), plano("280000000002", "NÃO ELEITO")])

    assert plano_governo.salvar(base, saida) == 1

    p = json.loads((saida / "plano_governo.json").read_text(encoding="utf-8"))["pes_abc"]
    assert (p["ano"], p["sequencial"], p["paginas"], len(p["eixos"])) == (2026, SQ, 40, 6)
    assert p["relacoes"] == {
        "10": {"temas": ["Finanças Públicas e Orçamento"], "orgaos": ["Saúde"], "eixosOrgao": [5]},
        "11": {"temas": ["Educação", "Saúde"], "eixosTema": [4, 5]},
    }


def test_sem_eleito_ou_sem_pessoa_nao_gera_arquivo(tmp_path):
    base, saida = montar(tmp_path, [plano(SQ, "NÃO ELEITO")])
    assert plano_governo.salvar(base, saida) == 0
    assert not (saida / "plano_governo.json").exists()

    base, saida = montar(tmp_path / "outro", [plano("280000000009", "ELEITO")])
    assert plano_governo.salvar(base, saida) == 0


def test_plano_sem_eixos_lidos_nao_liga_propostas(tmp_path):
    base, saida = montar(tmp_path, [plano(SQ, "ELEITO", eixos=[])])
    plano_governo.salvar(base, saida)
    assert json.loads((saida / "plano_governo.json").read_text(encoding="utf-8"))["pes_abc"]["relacoes"] == {}


def test_plano_do_governador_eleito_vai_sem_relacoes(tmp_path):
    base, saida = montar(tmp_path, [plano(SQ, "ELEITO"), plano("250000000010", "ELEITO", nome="GUTO", cargo="GOVERNADOR", uf="SP"),
                                    plano("250000000011", "NÃO ELEITO", cargo="GOVERNADOR", uf="SP")])
    (saida / "p" / "t" / "2026" / "SP.json").write_text(json.dumps({"250000000010": {"pessoa": "pes_gov"}, "250000000011": {"pessoa": "pes_x"}}), encoding="utf-8")

    assert plano_governo.salvar(base, saida) == 2

    dados = json.loads((saida / "plano_governo.json").read_text(encoding="utf-8"))
    assert set(dados) == {"pes_abc", "pes_gov"}
    gov = dados["pes_gov"]
    assert (gov["cargo"], gov["uf"], gov["nome"], len(gov["eixos"])) == ("GOVERNADOR", "SP", "GUTO", 6)
    assert "relacoes" not in gov
