import json

from coleta import legado
from coleta.camara.deputados import legado as ponte
from nucleo.armazem import Armazem
from nucleo.esquemas import Autor, Proposicao

ITEM = {"mes": 1, "tipo": "Passagens", "valor": 100.5, "fornecedor": "Cia A", "cnpj": "02964380000100", "data": "2026-01-05", "documento": "http://nf1"}
VAZIO = {"mes": None, "tipo": "Outros", "valor": 0, "fornecedor": None, "cnpj": None, "data": None, "documento": None}

FICHA = {
    "id": 7, "nome": "Fulano", "nomeCivil": "FULANO DA SILVA", "partido": "ABC", "uf": "PE", "foto": "http://foto", "email": "dep@camara.leg.br",
    "situacao": "Exercício", "condicaoEleitoral": "Titular", "gabinete": {"predio": "4"}, "nascimento": "1980-02-03", "municipioNascimento": "Recife",
    "ufNascimento": "PE", "escolaridade": "Superior", "redesSociais": ["https://x.com/fulano"],
    "proposicoes": [{"id": 9, "tipo": "PL", "numero": 1, "ano": 2024, "ementa": "e"}],
    "despesas": {"ano": 2026, "itens": [ITEM, VAZIO, dict(ITEM)]},
    "frentes": [{"id": 1, "titulo": "Frente A"}],
    "profissoes": [{"titulo": "Empresário", "desde": "2019-02-06"}], "ocupacoes": [], "mandatosExternos": [], "historico": [], "discursos": [],
    "discursosResumo": {"total": 1, "porAno": {"2026": 1}, "porTipo": {"Pela Ordem": 1}, "temas": []},
    "eventos": {"total": 0, "porAno": {}, "recentes": []},
    "leituraIncremental": {"eventos": {"corte": "2026-11-30", "completaEm": "2026-12-07", "base": {"porAno": {}}}},
    "complementosEm": "2026-12-07", "coletadoEm": "2026-12-07T10:00:00+00:00",
}
EX_DEPUTADO = {"id": 8, "nome": "Ex", "nomeCivil": None, "partido": None, "uf": "SP", "foto": None, "email": None, "situacao": "Fim de Mandato",
               "condicaoEleitoral": None, "gabinete": {}, "nascimento": None, "municipioNascimento": None, "ufNascimento": None, "escolaridade": None,
               "redesSociais": [], "proposicoes": [], "despesas": {"ano": 2026, "itens": []}, "coletadoEm": "2026-11-01T00:00:00+00:00"}

ANTIGO = {
    "deputados.json": [7],
    "orgaos_deputados.json": {"7": [{"sigla": "CSAUDE", "nome": "Saúde", "cargo": "Titular", "inicio": "2025-03-01", "fim": None},
                                    {"sigla": "CCJC", "nome": "CCJ", "cargo": None, "inicio": "2023-02-01", "fim": "2024-01-01"}]},
    "blocos.json": [{"nome": "PL", "federacao": False, "partidos": []}, {"nome": "A, B", "federacao": True, "partidos": ["A", "B"]}],
    "blocos_historico.json": [{"desde": "2026-11-01", "legislatura": 57, "blocos": [{"nome": "PL", "federacao": False, "partidos": []}]},
                              {"desde": "2026-12-07", "legislatura": 57, "blocos": [{"nome": "PL", "federacao": False, "partidos": []},
                                                                                   {"nome": "A, B", "federacao": True, "partidos": ["A", "B"]}]}],
    "presenca_eventos.json": {"2025": {"sessoesDeliberativas": 3, "deputados": {}},
                              "2026": {"sessoesDeliberativas": 1, "deputados": {"7": {"sessoes": 1, "comissoes": 1, "outros": 0}, "8": {"sessoes": 0, "comissoes": 0, "outros": 2}}}},
    "camara_recursos.json": {"recursos": {"7": {"ano": 2026, "beneficios": [["Imóvel funcional", "Faz uso"]], "verbaAnos": {"2025": [[1, 10.0, 5.0]]},
                                               "presenca": {"2026": {}}, "presencaComissoes": {"2026": {"titular": 0}}}}},
}


def gravar(caminho, obj):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def montar_antigo(dados):
    gravar(dados / "deputados" / "7.json", FICHA)
    gravar(dados / "deputados" / "8.json", EX_DEPUTADO)
    for nome, obj in ANTIGO.items():
        gravar(dados / nome, obj)


def ler(caminho):
    return json.loads(caminho.read_text(encoding="utf-8"))


def ida_e_volta(tmp_path):
    montar_antigo(tmp_path / "dados")
    armazem = Armazem(tmp_path / "base")
    armazem.gravar("camara-deputados", ponte.migrar(tmp_path / "dados"))
    ponte.exportar(tmp_path / "base", tmp_path / "saida")
    return armazem


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    ida_e_volta(tmp_path)
    saida = tmp_path / "saida"
    assert ler(saida / "deputados" / "7.json") == FICHA
    assert ler(saida / "deputados" / "8.json") == EX_DEPUTADO
    for nome, obj in ANTIGO.items():
        assert ler(saida / nome) == obj, nome


def test_cada_arquivo_antigo_vira_entidade_propria(tmp_path):
    armazem = ida_e_volta(tmp_path)
    pasta = "camara-deputados"
    assert [d["id_fonte"] for d in armazem.ler(pasta, "parlamentar")] == ["7", "8"]
    despesas = list(armazem.ler(pasta, "despesa", 2026))
    assert len(despesas) == 3 and len({d["id_fonte"] for d in despesas}) == 3 and {d["tipo"] for d in despesas} == {"cota"}
    assert sorted(armazem.anos(pasta, "presenca")) == [2025, 2026]
    assert len(list(armazem.ler(pasta, "orgao_deputado"))) == 2 and len(list(armazem.ler(pasta, "bloco"))) == 2


def test_migrar_de_novo_nao_duplica(tmp_path):
    armazem = ida_e_volta(tmp_path)
    armazem.gravar("camara-deputados", ponte.migrar(tmp_path / "dados"))
    assert len(list(armazem.ler("camara-deputados", "despesa", 2026))) == 3


def test_proposicoes_da_ficha_vem_do_coletor_de_proposicoes_quando_existem(tmp_path):
    armazem = ida_e_volta(tmp_path)
    armazem.gravar("camara-proposicoes", [
        Proposicao(fonte_id="camara-proposicoes.camara_proposicoes", id_fonte="20", casa="camara", tipo="PEC", numero="5", ano=2025, ementa=" nova ",
                   autores=[Autor(nome="Fulano", id_fonte="7")]),
        Proposicao(fonte_id="camara-proposicoes.camara_proposicoes", id_fonte="21", casa="camara", tipo="PL", numero="6", ano=2025,
                   autores=[Autor(nome="Outro", id_fonte="99")])])
    ponte.exportar(tmp_path / "base", tmp_path / "saida")
    assert ler(tmp_path / "saida" / "deputados" / "7.json")["proposicoes"] == [{"id": 20, "tipo": "PEC", "numero": 5, "ano": 2025, "ementa": "nova"}]


def test_proposicoes_da_ficha_incluem_a_lista_do_deputado_sem_autoria_lida(tmp_path):
    armazem = ida_e_volta(tmp_path)
    armazem.gravar("camara-proposicoes", [
        Proposicao(fonte_id="camara-proposicoes.camara_proposicoes", id_fonte="30", casa="camara", tipo="REQ", numero="2", ano=2025, ementa="req",
                   detalhes={"deputadosLista": [7]}),
        Proposicao(fonte_id="camara-proposicoes.camara_proposicoes", id_fonte="31", casa="camara", tipo="PL", numero="3", ano=2025, ementa="pl",
                   autores=[Autor(nome="Fulano", id_fonte="7")], detalhes={"deputadosLista": [7]})])
    ponte.exportar(tmp_path / "base", tmp_path / "saida")
    assert [p["id"] for p in ler(tmp_path / "saida" / "deputados" / "7.json")["proposicoes"]] == [31, 30]


def test_modulo_e_descoberto_pela_ponte_comum(tmp_path):
    assert "coleta.camara.deputados.legado" in [m.__name__ for m in legado.modulos_legado()]
    assert ponte.ARQUIVOS
