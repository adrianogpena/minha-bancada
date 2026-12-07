import json

from coleta import legado
from coleta.senado import legado as ponte
from coleta.senado import legado_legislaturas as ponte_legislaturas
from nucleo.armazem import Armazem

SENADORES = [
    {"titular": "Titular X", "exercicioDesde": "2021-05-05", "id": "5001", "nome": "Sena Dor", "nomeCivil": "Sena Dor Completo", "partido": "ABC", "uf": "PE",
     "foto": "http://f", "pagina": "http://p", "email": "s@senado.leg.br", "genero": "Feminino", "participacao": "Titular", "fimMandato": "2031-01-31"},
    {"titular": None, "exercicioDesde": None, "id": "5002", "nome": "Outro", "nomeCivil": None, "partido": None, "uf": "SP", "foto": None, "pagina": None,
     "email": None, "genero": None, "participacao": None, "fimMandato": None},
]

VOTACAO = {"id": "7106", "data": "2026-10-14", "hora": None, "descricao": "Votação nominal", "proposicao": "PEC 221/2019", "propId": 174386,
           "ementa": "Altera o art. 7º", "aprovada": 1, "resultadoTexto": "A", "secreta": False, "totais": {"sim": 40, "nao": 3},
           "sessao": {"numero": 113, "votacao": 4415}, "processo": 9056435,
           "votos": [["5001", "sim", "Sim|"], ["5002", "ausente", "P-NRV|Presente – Não registrou voto"], ["5001", "nao", "Não|Não"]],
           "orientacoes": {"PSDB": "Sim"}}
VOTACAO_SEM_ORIENTACAO = {"id": "7107", "data": "2026-10-15", "hora": None, "descricao": "", "proposicao": None, "propId": None, "ementa": None,
                          "aprovada": None, "resultadoTexto": None, "secreta": True, "totais": None, "sessao": None, "processo": None,
                          "votos": [["5001", "secreto", "Votou|Votou"]]}

ITEM = {"mes": 1, "tipo": "Aluguel", "valor": 100.5, "fornecedor": "Cia A", "cnpj": "02964380000100", "data": "2026-01-05"}
VAZIO = {"mes": 3, "tipo": "Passagem", "valor": 0, "fornecedor": None, "cnpj": None, "data": None}

AUTORIAS = {"5001": [
    {"id": "176328", "processo": 9127383, "tipo": "PLP", "numero": "299", "ano": 2026, "ementa": "Altera", "principal": True, "totalAutores": 2,
     "coautores": ["Outro"], "partidosDistintos": 2, "parceiros": [["Outro", "XYZ", "SP"]], "dataApresentacao": "2026-11-11", "situacao": "REMETIDA",
     "dataSituacao": "2026-11-19", "atualizadoEm": "2026-11-19T18:15:33.79"},
    {"id": "9", "processo": 90, "tipo": "REQ", "numero": "1", "ano": 2025, "ementa": "", "principal": False, "dataApresentacao": None, "situacao": None,
     "dataSituacao": None}],
    "5002": [{"id": "176328", "processo": 9127383, "tipo": "PLP", "numero": "299", "ano": 2026, "ementa": "Altera", "principal": False, "totalAutores": 2,
              "coautores": ["Sena Dor"], "partidosDistintos": 2, "parceiros": [["Sena Dor", "ABC", "PE"]], "dataApresentacao": "2026-11-11",
              "situacao": "REMETIDA", "dataSituacao": "2026-11-19", "atualizadoEm": "2026-11-19T18:15:33.79"}]}

ANTIGO = {
    "senado.json": SENADORES,
    "senado_votacoes/2026.json": {"7106": VOTACAO, "7107": VOTACAO_SEM_ORIENTACAO},
    "senado_votacoes/_rotulos.json": {"sim": {"Sim|": 1}, "ausente": {"P-NRV|Presente – Não registrou voto": 1}, "nao": {"Não|Não": 1}, "secreto": {"Votou|Votou": 1}},
    "senado_ceaps.json": {"ano": 2026, "itens": {"5001": [ITEM, VAZIO, dict(ITEM)]}},
    "senado_recursos.json": {"ano": 2026, "recursos": {"5001": {"foraCota": [["Correios", 10]], "totalForaCota": 10, "beneficios": [["Imóvel", "Utilizou"]],
                                                              "pessoal": [["Gabinete", 3]]}},
                             "escritorios": {"5001": [{"nome": "Escritório 1", "endereco": "Rua A"}], "5002": [{"endereco": "Rua B"}]}},
    "senado_aposentados.json": {"coletadoEm": "2026-11-20", "itens": [{"nome": "Ex Um", "tipo": "EX-SENADOR IPC", "inicio": "1983-02-01", "valor": 30416.22},
                                                                        {"nome": "Ex Um", "tipo": "EX-SENADOR IPC", "inicio": "1983-02-01", "valor": 1.0},
                                                                        {"nome": "Ex Dois", "tipo": "PSSC", "inicio": None, "valor": None}]},
    "senado_ficha.json": {"5001": {"comissoes": [{"codigo": "1", "sigla": "CAE", "nome": "Assuntos", "casa": "SF", "cargo": "Titular", "inicio": "2025-03-01", "fim": None}],
                                   "mandatos": [{"codigo": "9", "uf": "PE", "cargo": "Titular", "inicio": "2023-02-01", "fim": "2031-01-31",
                                                 "partidos": [{"sigla": "ABC", "filiacao": "2022-01-01", "desfiliacao": None}]}]}},
    "senado_autorias.json": AUTORIAS,
    "senado_materias.json": {"176328": {"situacao": "REMETIDA", "dataSituacao": "2026-11-19", "dataApresentacao": "2026-11-11", "processo": 9127383},
                             "55": {"situacao": "APROVADA", "dataSituacao": None, "dataApresentacao": "2019-01-01", "processo": 550}},
    "senado_processos/2026.json": {"176328": {"apelido": "Ajuste", "tramitando": False, "situacoes": [["2026-11-11", None, "AGDESP", "Aguardando", "PLEN"]],
                                              "outrasCasas": [["CD", "PLP", 299, 2026, True]], "processo": 9127383, "atualizadoEm": "2026-11-19T18:15:33.79",
                                              "consultadoEm": "2026-11-20", "camara": "2655570", "camaraNumero": "PLP 299/2026"}},
    "senado_atividade.json": {"5001": {"cargos": [{"sigla": "CCJ", "cargo": "Presidente", "inicio": "2025-03-01", "fim": None}],
                                       "liderancas": [{"cargo": "Líder", "casa": "SF"}]}, "5002": {}},
    "legislaturas.json": {"camara": [{"id": "7", "nomeCivil": "Ana Maria Souza", "nascimento": "1970-01-02", "nomes": ["ANA SOUZA", "Ana Souza"],
                                      "vinculos": [["SP", 55], ["SP", 56]]}, {"id": "8", "nomes": ["Sem Civil"], "vinculos": [["RJ", 57]]}],
                          "encerradas": [55, 56], "coletadoEm": "2026-12-01",
                          "senado": [{"id": "5", "nomeCivil": "Beto Lima", "nascimento": "", "nomes": ["Beto"], "vinculos": [["BA", 55]]},
                                     {"id": "6", "nomeCivil": "Ceci", "nomes": ["Ceci"], "vinculos": [["MG", 56]]}]},
}


def gravar(caminho, obj):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def ler(caminho):
    return json.loads(caminho.read_text(encoding="utf-8"))


def ida_e_volta(tmp_path, modulo):
    dados, base, saida = tmp_path / "dados", tmp_path / "base", tmp_path / "saida"
    for nome, obj in ANTIGO.items():
        gravar(dados / nome, obj)
    Armazem(base).gravar("senado", list(modulo.migrar(dados)))
    modulo.exportar(base, saida)
    return saida


def test_ida_e_volta_devolve_os_arquivos_antigos(tmp_path):
    saida = ida_e_volta(tmp_path, ponte)
    for nome in ANTIGO:
        if nome == "legislaturas.json":
            continue
        assert ler(saida / nome) == ANTIGO[nome], nome


def test_ida_e_volta_das_legislaturas(tmp_path):
    saida = ida_e_volta(tmp_path, ponte_legislaturas)
    assert ler(saida / "legislaturas.json") == ANTIGO["legislaturas.json"]


def test_migracao_nao_cria_arquivo_do_que_nao_existe(tmp_path):
    base, saida = tmp_path / "base", tmp_path / "saida"
    ponte.exportar(base, saida)
    ponte_legislaturas.exportar(base, saida)
    assert not saida.exists() or not list(saida.rglob("*.json"))


def test_materia_so_do_arquivo_de_materias_vira_proposicao_sem_tipo(tmp_path):
    dados = tmp_path / "dados"
    gravar(dados / "senado_materias.json", {"55": {"situacao": "APROVADA", "dataSituacao": None, "dataApresentacao": "2019-01-01", "processo": 550}})
    [p] = list(ponte.migrar(dados))
    assert p.id_fonte == "55" and p.tipo is None and p.detalhes["soMateria"] is True


def test_rotulos_se_refazem_dos_votos(tmp_path):
    saida = ida_e_volta(tmp_path, ponte)
    assert ler(saida / "senado_votacoes" / "_rotulos.json")["ausente"] == {"P-NRV|Presente – Não registrou voto": 1}


def test_os_modulos_entram_na_exportacao_geral(tmp_path):
    nomes = {m.__name__ for m in legado.modulos_legado()}
    assert {"coleta.senado.legado", "coleta.senado.legado_legislaturas"} <= nomes
