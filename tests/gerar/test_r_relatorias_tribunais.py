"""O que o gerar/tribunais.py faz com as relatorias do TCU e do STJ."""
from gerar import tribunais as g
from nucleo import identidades as nucleo_identidades



def test_casar_relator_pelas_palavras_do_nome():
    ministros = [{"nome": "Antonio Herman de Vasconcellos e Benjamin"}, {"nome": "Marco Aurélio Gastaldi Buzzi"}, {"nome": "Marco Aurélio Bellizze Oliveira"}]
    assert g.casar_relator("HERMAN BENJAMIN", ministros) is ministros[0]
    assert g.casar_relator("MARCO BUZZI", ministros) is ministros[1]
    assert g.casar_relator("MARCO AURÉLIO", ministros) is None
    assert g.casar_relator("FULANO", ministros) is None


def test_juntar_relatorias_confirma_e_separa_outros():
    ministros = [{"nome": "Vital do Rêgo Filho"}, {"nome": "Walton Alencar Rodrigues"}]
    por_relator = {"VITAL DO RÊGO": {"2026": 2, "2025": 5}, "WEDER DE OLIVEIRA": {"2026": 57}, "ANTIGO RELATOR": {"2023": 4}}
    fora = g.juntar_relatorias("TCU", ministros, por_relator, {}, 2026)
    assert ministros[0]["relatorias"] == {"2026": 2, "2025": 5} and ministros[0]["confirmado"] is True
    assert ministros[1]["confirmado"] is False
    assert [o["nome"] for o in fora] == ["Weder De Oliveira", "Antigo Relator"]


def test_juntar_relatorias_soma_grafias_do_mesmo_ministro():
    ministros = [{"nome": "Rogerio Schietti Machado Cruz"}]
    por_relator = {"ROGERIO SCHIETTI CRUZ": {"2024": 1288, "2025": 1013, "2026": 524, "2023": 1153}, "ROGERIO SCHIETTI": {"2026": 1515, "2025": 1}}
    recentes = {"ROGERIO SCHIETTI CRUZ": [{"numero": "1", "data": "2026-03-01"}, {"numero": "2", "data": "2025-01-01"}],
                "ROGERIO SCHIETTI": [{"numero": "3", "data": "2026-02-01"}]}
    assert g.juntar_relatorias("STJ", ministros, por_relator, recentes, 2026) == []
    assert ministros[0]["relatorias"] == {"2026": 2039, "2025": 1014, "2024": 1288}
    assert [x["numero"] for x in ministros[0]["recentes"]] == ["1", "3", "2"]


def test_id_do_ministro_estavel_e_sem_wikipedia():
    com = nucleo_identidades.id_ministro_tribunal("STF", {"nome": "Gilmar Mendes", "wiki": "Gilmar_Mendes"})
    sem = nucleo_identidades.id_ministro_tribunal("TST", {"nome": "Lélio Bentes Corrêa", "wiki": None})
    assert com.startswith("mtr_") and sem.startswith("mtr_") and com != sem
    assert sem == nucleo_identidades.id_ministro_tribunal("TST", {"nome": "Lelio Bentes Correa", "wiki": None})
