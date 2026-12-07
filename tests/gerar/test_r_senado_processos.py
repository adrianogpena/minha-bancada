import json
from pathlib import Path

import coletar_congresso
from gerar import proposicoes as gerar_proposicoes
from gerar.principal import TIPOS_PROJETO, destino_projeto

RAIZ = Path(__file__).resolve().parents[2]



def amostra(nome):
    return json.loads((RAIZ / "tests" / "fixtures" / "contratos" / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def registro():
    return coletar_congresso.processo_senado(amostra("senado_processo_detalhe"), amostra("senado_relatoria_materia"), amostra("senado_emendas"))


def test_gerar_ficha_do_senado_com_detalhe_tramitacao_e_ligacao_com_a_camara(tmp_path):
    proc = {**registro(), "camara": "2655570", "camaraNumero": "PLP 299/2026", "processo": 9127383}
    proc["autores"] = proc["autores"] + [["123", "Ana Deputada", "DEPUTADO", "PL", "SP"]]
    sens = [{"id": "581", "nome": "Jaques Wagner", "partido": "PT", "uf": "BA"}, {"id": "4994", "nome": "Eduardo Braga", "partido": "MDB", "uf": "AM"}]
    aut_sen = {"581": [{"id": "176328", "tipo": "PLP", "numero": "299", "ano": 2026, "ementa": "Altera a Lei Complementar nº 200, de 30 de agosto de 2023, para x.",
                        "principal": True, "situacao": "REMETIDA À CÂMARA DOS DEPUTADOS", "dataSituacao": "2026-11-19", "dataApresentacao": "2026-11-11"}]}
    detalhes = {"2655570": {"tipo": "PLP", "numero": 299, "ano": 2026, "ementa": "Altera", "situacao": "Aguardando Despacho"}}
    autorias = {"2655570": {"idPrincipal": None, "autores": [[None, "Senado Federal", "Órgão do Poder Legislativo"]]}}
    gerar_proposicoes.gerar(tmp_path, {}, detalhes, autorias, {}, {}, sens, aut_sen, [], TIPOS_PROJETO, destino_projeto, {},
                            processos_senado={"176328": proc})
    lido = lambda n: json.loads((tmp_path / n).read_text(encoding="utf-8"))
    f = lido("proposicao/s-2026.json")["176328"]
    assert f["au"] == [{"id": "581", "p": 1}, {"nome": "Ana Deputada", "pt": "PL", "uf": "SP", "tp": "DEPUTADO", "id": "sem-nome"}]
    assert f["ds"] == "2026-11-19" and f["rl"] == "4994" and f["apl"] == "Ajuste fiscal"
    assert f["tx"] == gerar_proposicoes.DOC_SENADO + "38df22dd-1022-46cf-ac9d-d24f038d1d0d"
    assert f["cd"] == "2655570" and f["cn"] == "PLP 299/2026"
    assert f["dl"] == {"d": "2026-11-18", "t": "Aprovada pelo Plenário", "p": "À Câmara dos Deputados"}
    assert "Tributos: Administração Tributária" in f["tm"] and "LEI KANDIR" in f["pc"] and f["ls"]
    t = lido("tramitacao_senado/176328.json")
    assert t["processo"] == 9127383 and t["relatorias"] and t["emendas"] and t["informes"]
    indice = {i["k"]: i for i in lido("proposicoes.json")}
    assert indice["s-176328"]["l"] == "Ajuste fiscal"
    c = lido("proposicao/c-2026.json")["2655570"]
    assert c["sf"] == "176328" and c["au"] == [{"nome": "Senado Federal"}]


def test_gerar_senado_sem_detalhe_mantem_os_senadores_das_autorias(tmp_path):
    sens = [{"id": "7", "nome": "Bia", "partido": "PL", "uf": "RJ"}]
    aut_sen = {"7": [{"id": "88", "tipo": "PL", "numero": "10", "ano": 2024, "ementa": "Algo", "principal": True, "situacao": "Aprovada", "dataSituacao": "2025-01-02"}]}
    gerar_proposicoes.gerar(tmp_path, {}, {}, {}, {}, {}, sens, aut_sen, [], TIPOS_PROJETO, destino_projeto, {})
    f = json.loads((tmp_path / "proposicao/s-2024.json").read_text(encoding="utf-8"))["88"]
    assert f == {"au": [{"id": "7", "p": 1}], "ds": "2025-01-02"}
    assert not (tmp_path / "tramitacao_senado").exists()
