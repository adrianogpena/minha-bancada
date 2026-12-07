import json

from coleta import legado
from coleta.camara.proposicoes import legado as ponte
from nucleo.armazem import Armazem

ANTIGO = {
    "proposicoes_cadastro/2024.json": {"1": ["PL", 10, "Ementa um"], "2": ["REQ", 3, ""]},
    "proposicoes_cadastro/2025.json": {"3": ["PEC", 5, "Ementa três"]},
    "proposicoes/7.json": {"ate": "2026-12-07", "ids": [3, 1]},
    "proposicoes/8.json": {"ate": None, "ids": [2, 1]},
    "proposicoes_detalhe.json": {
        "1": {"dataApresentacao": "2024-01-02", "situacao": "Arquivada", "codSituacao": 923, "tramitacao": "Arquivamento", "codTipoTramitacao": "502",
              "despacho": "Arquive-se", "orgao": "MESA", "dataSituacao": "2024-02-03", "regime": "Ordinário", "relator": "220645", "inteiroTeor": "http://pdf",
              "ementaDetalhada": None, "palavrasChave": "a, b", "apensadoA": "900", "anterior": None, "posterior": None, "consultadoEm": "2026-12-01",
              "finalizada": True},
        "3": {"dataApresentacao": None, "situacao": "Em tramitação", "consultadoEm": "2026-11-01", "finalizada": False},
        "900": {"tipo": "PL", "numero": 580, "ano": 2007, "ementa": "Principal", "dataApresentacao": "2007-05-01", "situacao": "Aguardando Parecer",
                "codSituacao": 930, "consultadoEm": "2026-12-01", "finalizada": False},
    },
    "proposicoes_autores.json": {
        "1": {"idPrincipal": 7, "autores": [[7, "Fulano"], [None, "Poder Executivo", "Órgão do Poder Executivo"], [None, "Sem tipo", None]]},
        "3": {"idPrincipal": None, "autores": []},
    },
    "partidos_ex_deputados.json": {"9": {"partido": "XYZ", "historico": [{"data": "2019-01-01", "partido": "ABC"}]}},
    "proposicoes_tramitacoes.json": {
        "1": {"eventos": [["2024-01-02", "MESA", "Apresentação", "Novo", None], ["2024-02-03", "CCJC", "Designação de Relator", "Aguardando", "Designado"]],
              "relator": "Fulano (ABC-SP)", "relacionadas": [["3", "PEC 5/2025"]], "consultadoEm": "2026-12-01"},
        "3": {"eventos": [], "relator": None, "relacionadas": [], "consultadoEm": "2026-12-02"},
    },
    "proposicoes_temas.json": {"1": ["Saúde", "Educação"], "777": ["Economia"]},
    "proposicoes_votacoes.json": {"1": [{"id": "a-1", "data": "2024-05-02", "descricao": "primeira"}]},
    "orientacoes.json": {"2236186-60": {"PT": "Sim", "Governo": "Não"}, "0-0": {"PL": "Sim"}},
    "votacoes/2025.json": {
        "2236186-60": {"id": "2236186-60", "data": "2025-04-01", "hora": "15:30", "orgao": "PLEN", "descricao": "Aprovado", "proposicao": "PL 3/2025",
                       "propId": 99, "ementa": "Ementa", "aprovada": 1, "votos": [[5, "Sim"], [4, "Não"], [5, "Sim"]]},
        "111-1": {"id": "111-1", "data": "2025-04-02", "hora": "10:00", "orgao": "PLEN", "descricao": "Simbólica", "proposicao": None, "aprovada": None,
                  "votos": []},
    },
}


def gravar(caminho, obj):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def ler(caminho):
    return json.loads(caminho.read_text(encoding="utf-8"))


def montar(dados, antigo=ANTIGO):
    for nome, obj in antigo.items():
        gravar(dados / nome, obj)


def ida_e_volta(tmp_path, antigo=ANTIGO):
    montar(tmp_path / "dados", antigo)
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(ponte.CHAVE, list(ponte.migrar(tmp_path / "dados")))
    ponte.exportar(tmp_path / "base", tmp_path / "saida")
    return armazem


def test_ida_e_volta_devolve_exatamente_os_arquivos_antigos(tmp_path):
    ida_e_volta(tmp_path)
    for nome, esperado in ANTIGO.items():
        if nome == "orientacoes.json":
            continue
        assert ler(tmp_path / "saida" / nome) == esperado, nome
    assert ler(tmp_path / "saida" / "orientacoes.json") == ANTIGO["orientacoes.json"]
    assert not (tmp_path / "saida" / "votacoes" / "0-0.json").exists()


def test_migrar_grava_as_entidades_com_os_campos_do_esquema(tmp_path):
    armazem = ida_e_volta(tmp_path)
    p = {r["id_fonte"]: r for r in armazem.ler(ponte.CHAVE, "proposicao")}
    assert (p["1"]["tipo"], p["1"]["numero"], p["1"]["ano"], p["1"]["ementa"], p["1"]["situacao"], p["1"]["data"]) == (
        "PL", "10", 2024, "Ementa um", "Arquivada", "2024-01-02")
    assert p["1"]["detalhes"]["deputadosLista"] == [7, 8] and p["1"]["detalhes"]["noCadastro"] is True
    assert [a.get("id_fonte") for a in p["1"]["autores"]] == ["7", None, None]
    assert p["900"]["tipo"] == "PL" and p["900"]["detalhes"]["detalheIdentifica"] is True and "noCadastro" not in p["900"]["detalhes"]
    assert set(p) == {"1", "2", "3", "900", "777"}
    assert [t["id_fonte"] for t in armazem.ler(ponte.CHAVE, "tramitacao")] == ["1|0000", "1|0001"]
    assert len(list(armazem.ler(ponte.CHAVE, "voto"))) == 3
    assert {v["id_fonte"] for v in armazem.ler(ponte.CHAVE, "votacao")} == {"2236186-60", "111-1", "0-0"}


def test_migrar_arquivo_de_deputado_no_formato_antigo_leva_a_ementa_ao_cadastro(tmp_path):
    antigo = {"proposicoes/7.json": {"ate": "2026-01-01", "itens": [{"id": 1, "siglaTipo": "PL", "numero": 1, "ano": 2024, "ementa": "coletiva"}]}}
    ida_e_volta(tmp_path, antigo)
    assert ler(tmp_path / "saida" / "proposicoes" / "7.json") == {"ate": "2026-01-01", "ids": [1]}
    assert ler(tmp_path / "saida" / "proposicoes_cadastro" / "2024.json") == {"1": ["PL", 1, "coletiva"]}


def test_exportar_sem_dados_nao_cria_arquivos(tmp_path):
    Armazem(tmp_path / "base")
    ponte.exportar(tmp_path / "base", tmp_path / "saida")
    assert not (tmp_path / "saida").exists() or not any((tmp_path / "saida").rglob("*.json"))


def test_o_legado_entra_na_migracao_e_exportacao_gerais(tmp_path):
    montar(tmp_path / "dados")
    legado.migrar_tudo(tmp_path / "dados", Armazem(tmp_path / "base"))
    legado.exportar_tudo(tmp_path / "base", tmp_path / "saida")
    assert ler(tmp_path / "saida" / "proposicoes_temas.json") == ANTIGO["proposicoes_temas.json"]
