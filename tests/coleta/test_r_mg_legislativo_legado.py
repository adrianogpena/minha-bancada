import json

from coleta import legado
from coleta.estaduais.mg import comum, legado_mg
from nucleo.armazem import Armazem

DEPUTADOS = [
    {"id": "12193", "nome": "Adalclever Lopes", "nomeCivil": "ADALCLEVER RIBEIRO LOPES", "foto": None, "email": "dep.adalclever.lopes@almg.gov.br",
     "titular": True, "partido": "PV", "fonte": "https://dadosabertos.almg.gov.br/api/v2/deputados/12193?formato=json"},
    {"id": "7", "nome": "Beltrana", "nomeCivil": None, "foto": None, "email": None, "titular": True, "partido": None,
     "fonte": "https://dadosabertos.almg.gov.br/api/v2/deputados/7?formato=json"},
]

MATERIA = {"tipo": "PL", "tipoDescricao": "PROJETO DE LEI", "numero": 5450, "ano": 2026, "dataApresentacao": "2026-04-09", "ementa": "Dispõe sobre algo.",
           "situacao": "Aguardando", "emTramitacao": True, "linkTexto": f"{comum.PROPOSICOES_PAGINA}?tipo=PL&num=5450&ano=2026",
           "movimentos": [{"data": "2026-10-14", "texto": "Proposição recebida em Plenário.", "orgao": "Plenário"}, {"data": "2026-10-16", "texto": "Comissão X"}],
           "idsAutores": ["12193", "7"], "idsDeputados": ["12193", "7"], "fonte": f"{comum.PROPOSICOES_PAGINA}?tipo=PL&num=5450&ano=2026"}
DO_ANO_ANTERIOR = {"tipo": "RQN", "tipoDescricao": None, "numero": None, "ano": 2025, "dataApresentacao": "2026-01-05", "ementa": "", "situacao": None,
                   "emTramitacao": False, "linkTexto": None, "idsAutores": ["7"], "idsDeputados": ["7"], "fonte": None}

NOTA = {"idDeputado": "12193", "mes": 8, "categoria": "Combustível e lubrificante", "fornecedor": "Auto Posto Capixaba Ltda.", "cnpj": "02783114000180",
        "valor": 200.0, "data": "2026-08-06", "documento": "9706", "fonte": comum.VERBA_PAGINA}

ANTIGOS = {
    "deputados.json": {"fonte": comum.EM_EXERCICIO_URL, "host": None, "legislatura": "2023-2027", "deputados": DEPUTADOS},
    "materias_2026.json": {"coletadoEm": "2026-10-22", "completaEm": "2026-10-15", "fonte": comum.PROPOSICOES_PAGINA,
                           "materias": {"PL-5450-2026": MATERIA, "RQN-3-2025": DO_ANO_ANTERIOR}},
    "materias_2025.json": {"coletadoEm": "2026-10-22", "completaEm": "2026-10-15", "fonte": comum.PROPOSICOES_PAGINA, "materias": {}},
    "materias_2023.json": {"coletadoEm": "2026-03-01", "fonte": comum.PROPOSICOES_PAGINA, "materias": {}},
    "verbas_2026.json": {"coletadoEm": "2026-10-22", "fonte": comum.VERBA_PAGINA, "itens": [
        {**NOTA, "mes": 3, "data": "2026-03-02", "documento": "1"}, NOTA, {**NOTA, "idDeputado": "7", "categoria": "Aluguel", "fornecedor": None, "cnpj": None,
                                                                          "data": None, "documento": None, "valor": 1500.5}]},
    "verbas_2025.json": {"coletadoEm": "2026-03-02", "fonte": comum.VERBA_PAGINA, "itens": []},
}


def gravar_antigos(dados, antigos):
    pasta = dados / "estaduais" / "MG"
    pasta.mkdir(parents=True)
    for nome, conteudo in antigos.items():
        (pasta / nome).write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def test_ida_e_volta(tmp_path):
    gravar_antigos(tmp_path / "dados", ANTIGOS)
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, legado_mg.migrar(tmp_path / "dados"))
    legado_mg.exportar(tmp_path / "base", tmp_path / "saida")
    for nome, esperado in ANTIGOS.items():
        assert json.loads((tmp_path / "saida" / "estaduais" / "MG" / nome).read_text(encoding="utf-8")) == esperado, nome
    assert {r["id_fonte"] for r in armazem.ler(comum.CHAVE, "proposicao", 2026)} == {"PL-5450-2026", "RQN-3-2025"}
    assert [r["id_fonte"] for r in armazem.ler(comum.CHAVE, "tramitacao", 2026)] == ["PL-5450-2026#0000", "PL-5450-2026#0001"]
    assert all(r["tipo"] == "verba" for r in armazem.ler(comum.CHAVE, "despesa", 2026))


def test_migrar_e_exportar_sem_arquivos_nao_gravam_nada(tmp_path):
    assert list(legado_mg.migrar(tmp_path / "dados")) == []
    legado_mg.exportar(tmp_path / "base", tmp_path / "saida")
    assert not (tmp_path / "saida").exists()


def test_legado_do_pacote_e_descoberto_e_migrar_tudo_grava_na_pasta_do_coletor(tmp_path):
    gravar_antigos(tmp_path / "dados", ANTIGOS)
    armazem = Armazem(tmp_path / "base")
    assert legado_mg in legado.modulos_legado({comum.CHAVE: None})
    contagem = legado.migrar_tudo(tmp_path / "dados", armazem, {comum.CHAVE: None})
    assert contagem[comum.CHAVE] > 0 and list(armazem.ler(comum.CHAVE, "parlamentar"))
    assert legado_mg.ARQUIVOS == ["estaduais/MG/deputados.json", "estaduais/MG/materias_[0-9]*.json", "estaduais/MG/verbas_[0-9]*.json"]
