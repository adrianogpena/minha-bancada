import json

from coleta import legado
from coleta.estaduais.ba import legado_legislativo as ponte
from nucleo.armazem import Armazem

SESSOES = "https://www.al.ba.gov.br/atividade-legislativa/sessoes-plenarias"
EMENDAS = "https://dados.ba.gov.br/dataset/emendas-parlamentares"

ANTIGO = {
    "deputados.json": {
        "fonte": "https://www.al.ba.gov.br/deputados/deputados-estaduais", "host": None, "legislatura": "20ª (2023-2027)",
        "deputados": [
            {"id": "921263", "nome": "Alex da Piatã", "nomeCivil": None, "foto": None, "email": None, "titular": True, "partido": "PSD",
             "fonte": "https://www.al.ba.gov.br/deputados/deputado-estadual/921263"},
            {"id": "910629", "nome": "Adolfo Menezes", "nomeCivil": "ADOLFO EMANUEL", "foto": "https://x/f.jpg", "email": "a@alba.ba.gov.br", "titular": True,
             "partido": "PSD", "fonte": "https://www.al.ba.gov.br/deputados/deputado-estadual/910629"}]},
    "materias_2025.json": {
        "coletadoEm": "2026-12-04", "fonte": "https://www.al.ba.gov.br/atividade-legislativa-nova/proposicoes",
        "materias": {
            "PL-1-2025": {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": 1, "ano": 2025, "dataApresentacao": "2025-02-10", "ementa": "Ementa um",
                          "situacao": "11/02/2025 - Aprovado", "movimentos": [{"data": "2025-02-10", "texto": "Recebido"}, {"data": None, "texto": "sem data"}],
                          "emTramitacao": None, "linkTexto": "https://x/t.pdf", "idsAutores": ["910629", "921263"], "idsDeputados": ["910629", "921263"],
                          "fonte": "https://www.al.ba.gov.br/atividade-legislativa-nova/proposicao/PL.-1-2025"},
            "PEC-2-2025": {"tipo": "PEC", "tipoDescricao": "Proposta de Emenda à Constituição", "numero": 2, "ano": 2025, "dataApresentacao": None, "ementa": None,
                           "situacao": None, "emTramitacao": None, "linkTexto": None, "idsAutores": ["910629"], "idsDeputados": ["910629"],
                           "fonte": "https://www.al.ba.gov.br/atividade-legislativa-nova/proposicao/PEC-2-2025"}},
        "vistas": {"PL-1-2025": "2026-12-04", "PEC-2-2025": "2026-11-20", "PL-3-2025": "2026-12-01"}},
    "materias_2024.json": {"coletadoEm": "2026-12-04", "fonte": "https://www.al.ba.gov.br/atividade-legislativa-nova/proposicoes", "materias": {},
                           "vistas": {"PL-9-2024": "2026-10-01"}},
    "presenca.json": {
        "coletadoEm": "2026-11-02", "fonte": SESSOES, "lidas": {"5768": "2021-01-06", "6420": "2025-06-18"},
        "itens": [{"idDeputado": "910629", "periodo": "2021", "presente": 1, "ausente": 1, "licenca": 0, "totalSessoes": 2, "fonte": SESSOES},
                  {"idDeputado": "910629", "periodo": "2021-01", "presente": 1, "ausente": 0, "licenca": 0, "totalSessoes": 1, "fonte": SESSOES},
                  {"idDeputado": "921263", "periodo": "2025", "presente": 0, "ausente": 3, "licenca": 0, "totalSessoes": 3, "fonte": SESSOES}]},
    "emendas_2026.json": {
        "coletadoEm": "2026-12-04", "fonte": EMENDAS,
        "itens": [{"idDeputado": "921263", "ano": 2026, "objeto": "Apoio", "orgao": "SPM", "unidade": "ASPLAN", "numero": "2026.3.34", "orcado": 20000.0,
                   "empenhado": 20000.0, "liquidado": 0.0, "pago": 5.5, "fonte": EMENDAS},
                  {"idDeputado": "910629", "ano": 2026, "objeto": None, "orgao": None, "unidade": None, "numero": None, "orcado": None,
                   "empenhado": 0.0, "liquidado": None, "pago": None, "fonte": EMENDAS}]},
    "pagamentos_2026.json": {
        "coletadoEm": "2026-12-04", "fonte": EMENDAS,
        "itens": [{"numero": "2025.3.19", "data": "2026-01-19", "credor": "ASSOCIACAO X", "valor": 200000.0, "objeto": "EMENDA 5824", "empenho": "19601", "efetivado": True},
                  {"numero": "2025.3.19", "data": "2026-01-19", "credor": "ASSOCIACAO X", "valor": 200000.0, "objeto": "EMENDA 5824", "empenho": "19601", "efetivado": False},
                  {"numero": "2025.3.20", "data": "2026-01-18", "credor": None, "valor": None, "objeto": None, "empenho": None, "efetivado": None}]},
}


def gravar_antigo(dados):
    for nome, conteudo in ANTIGO.items():
        arquivo = dados / "estaduais" / "BA" / nome
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def ler(raiz, nome):
    return json.loads((raiz / "estaduais" / "BA" / nome).read_text(encoding="utf-8"))


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo)
    armazem = Armazem(tmp_path / "base")
    assert armazem.gravar("estaduais-ba", list(ponte.migrar(antigo))) > 0
    novo = tmp_path / "novo"
    ponte.exportar(tmp_path / "base", novo)
    for nome, conteudo in ANTIGO.items():
        assert ler(novo, nome) == conteudo, nome


def test_migrar_grava_entidades_e_ids_estaveis(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo)
    a, b = list(ponte.migrar(antigo)), list(ponte.migrar(antigo))
    assert [r.chave for r in a] == [r.chave for r in b]
    por_entidade = {}
    for r in a:
        por_entidade.setdefault(r.ENTIDADE, []).append(r)
    assert {e: len(v) for e, v in por_entidade.items()} == {"parlamentar": 2, "proposicao": 2, "tramitacao": 2, "vista_proposicao": 4, "coleta_arquivo": 5,
                                                            "sessao": 2, "presenca": 3, "emenda": 2, "transferencia": 3}
    pagamentos = por_entidade["transferencia"]
    assert len({r.id_fonte for r in pagamentos}) == 3 and all(r.id_fonte.startswith("pag_") for r in pagamentos)
    primeira = por_entidade["proposicao"][0]
    assert [x.nome for x in primeira.autores] == ["Adolfo Menezes", "Alex da Piatã"] and primeira.numero == "1"


def test_exportar_vazio_nao_cria_arquivos(tmp_path):
    ponte.exportar(tmp_path / "base", tmp_path / "novo")
    assert not (tmp_path / "novo").exists()


def test_legado_junta_o_modulo_da_ba():
    assert ponte in legado.modulos_legado() and ponte.ARQUIVOS[0] == "estaduais/BA/deputados.json"
