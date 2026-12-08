import json

from coleta import legado
from coleta.estaduais.es import comum as comum_es
from coleta.estaduais.es import legado_despesas as legado_es
from coleta.estaduais.rs import comum as comum_rs
from coleta.estaduais.rs import legado_diarias as legado_rs
from nucleo.armazem import Armazem

DEPUTADOS = [
    {"id": "80", "nome": "Fulano", "nomeCivil": "Fulano de Tal", "foto": None, "email": None, "titular": True, "partido": "PDT", "fonte": "https://tse/80"},
    {"id": "81", "nome": "Beltrana", "nomeCivil": "Beltrana Silva", "foto": None, "email": "b@x.br", "titular": True, "partido": None, "fonte": "https://tse/81"},
]

TOPO_ES = {"coletadoEm": "2026-10-23", "fonte": comum_es.PAGINA, "recursoModificadoEm": "2026-10-22T10:56:36", "tamanho": 1234, "completaEm": "2026-10-20"}

COTA = {"idDeputado": "80", "mes": 4, "data": "2026-04-09", "referencia": "2026-03", "categoria": comum_es.CATEGORIA_COTA, "fornecedor": None, "cnpj": None,
        "documento": "2026OB000001", "valor": 1524.0, "fonte": comum_es.PAGINA}
DIARIA = {"idDeputado": "81", "data": "2026-07-02", "dataFim": "2026-07-03", "pagoEm": "2026-07-10", "mes": 7, "destino": None,
          "motivo": "PERIODO DE 02/07/2026 a 03/07/2026", "documento": "2026OB000002", "valor": 300.0, "fonte": comum_es.PAGINA}

ANTIGOS_ES = {
    "deputados.json": {"fonte": comum_es.FICHA_TSE, "host": None, "legislatura": "2023-2027", "deputados": DEPUTADOS},
    "verbas_2026.json": {**TOPO_ES, "itens": [COTA, dict(COTA), {**COTA, "documento": "2026OB000003", "valor": -200.0, "data": "2026-05-02", "mes": 5}]},
    "diarias_2026.json": {**TOPO_ES, "itens": [DIARIA]},
    "verbas_2025.json": {**TOPO_ES, "coletadoEm": "2026-03-02", "itens": []},
    "diarias_2025.json": {**TOPO_ES, "coletadoEm": "2026-03-02", "itens": [{**DIARIA, "data": None, "dataFim": None, "mes": None, "pagoEm": None}]},
}

DIARIA_RS = {"idDeputado": "10", "data": "2025-12-12", "dataFim": "2025-12-12", "destino": "DIARIAS DE VIAGEM", "motivo": "DIARIA COMUM VENCID-CIVIL",
             "tipo": "A SERVICO DE DEPUTADO", "origem": "PORTO ALEGRE", "empenho": "26000049290", "valor": 222.38, "fonte": comum_rs.PAGINA_DIARIAS}

ANTIGOS_RS = {
    "deputados.json": {"fonte": comum_rs.FICHA_TSE, "host": None, "legislatura": "2023-2027", "deputados": DEPUTADOS},
    "diarias_2026.json": {"coletadoEm": "2026-10-23", "fonte": comum_rs.PAGINA_DIARIAS, "itens": [
        {**DIARIA_RS, "data": "2025-12-12"}, dict(DIARIA_RS), {**DIARIA_RS, "idDeputado": "11", "data": "2026-01-02", "dataFim": None, "destino": None, "motivo": None},
        {**DIARIA_RS, "idDeputado": "11", "data": "2026-01-02", "valor": 10.0, "empenho": "outro"}]},
    "diarias_2025.json": {"coletadoEm": "2026-01-05", "fonte": comum_rs.PAGINA_DIARIAS, "itens": []},
}


def gravar_antigos(dados, uf, antigos):
    pasta = dados / "estaduais" / uf
    pasta.mkdir(parents=True)
    for nome, conteudo in antigos.items():
        (pasta / nome).write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def ida_e_volta(tmp_path, modulo, chave, uf, antigos):
    gravar_antigos(tmp_path / "dados", uf, antigos)
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(chave, modulo.migrar(tmp_path / "dados"))
    modulo.exportar(tmp_path / "base", tmp_path / "saida")
    for nome, esperado in antigos.items():
        assert json.loads((tmp_path / "saida" / "estaduais" / uf / nome).read_text(encoding="utf-8")) == esperado, nome
    return armazem


def test_ida_e_volta_es(tmp_path):
    armazem = ida_e_volta(tmp_path, legado_es, comum_es.CHAVE, "ES", ANTIGOS_ES)
    despesas = list(armazem.ler(comum_es.CHAVE, "despesa", 2026))
    assert len(despesas) == 4 and len({d["id_fonte"] for d in despesas}) == 4
    assert {d["tipo"] for d in despesas} == {"cota", "diaria"} and all(d["ano"] == 2026 for d in despesas)
    assert comum_es.metadados(type("C", (), {"armazem": armazem})(), 2026)["tamanho"] == 1234


def test_ida_e_volta_rs(tmp_path):
    armazem = ida_e_volta(tmp_path, legado_rs, comum_rs.CHAVE, "RS", ANTIGOS_RS)
    despesas = list(armazem.ler(comum_rs.CHAVE, "despesa", 2026))
    assert len(despesas) == 4 and len({d["id_fonte"] for d in despesas}) == 4
    assert all(d["tipo"] == "diaria" and d["ano"] == 2026 for d in despesas)


def test_recoletar_depois_de_migrar_nao_duplica_es(tmp_path):
    gravar_antigos(tmp_path / "dados", "ES", ANTIGOS_ES)
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum_es.CHAVE, legado_es.migrar(tmp_path / "dados"))
    armazem.gravar(comum_es.CHAVE, comum_es.registros([COTA, dict(COTA)], "cota", 2026))
    assert len(list(armazem.ler(comum_es.CHAVE, "despesa", 2026))) == 4


def test_modulos_do_registro_aparecem_em_legado():
    modulos = {m.__name__ for m in legado.modulos_legado()}
    assert {legado_es.__name__, legado_rs.__name__} <= modulos
    assert legado_es.ARQUIVOS and legado_rs.ARQUIVOS
