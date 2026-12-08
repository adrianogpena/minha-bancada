import json

from coleta import legado
from coleta.estaduais.rj import comum
from coleta.estaduais.rj import legado_legislativo as ponte
from nucleo.armazem import Armazem

UNID = "a" * 32
URL_PAUTA = f"{comum.BASE}/ordemdia.nsf/x/{UNID}?OpenDocument"
URL_DOC = f"{comum.PRESENCA_BASE}/ordemdia.nsf/x/abc?OpenDocument"

ANTIGO = {
    "deputados.json": {
        "fonte": comum.DEPUTADOS_FONTE, "host": None, "legislatura": "2023-2027",
        "deputados": [
            {"id": "123", "nome": "Ana", "nomeCivil": "Ana Souza", "foto": None, "email": None, "titular": True, "partido": "PSD", "fonte": "http://f/123"},
            {"id": "45", "nome": "Bia", "nomeCivil": "Bia Lima", "foto": None, "email": "b@x", "titular": True, "partido": None, "fonte": "http://f/45"}]},
    "presenca.json": {
        "coletadoEm": "2026-11-02", "fonte": comum.PRESENCA_URL,
        "itens": [{"idDeputado": "123", "periodo": "2026-09", "presente": 13, "ausente": 1, "licenca": None, "totalSessoes": 14, "fonte": URL_DOC},
                  {"idDeputado": "45", "periodo": "2026-09", "presente": 14, "ausente": 0, "licenca": 2, "totalSessoes": 14, "fonte": URL_DOC},
                  {"idDeputado": "45", "periodo": None, "presente": None, "ausente": 3, "licenca": None, "totalSessoes": None, "fonte": "http://sem/periodo"}]},
    "normas_2026.json": {
        "coletadoEm": "2026-11-02", "fonte": f"{comum.BASE}/contlei.nsf/LeiOrdInt?OpenForm",
        "normas": {"nor_aaa": {"tipo": "Lei ordinária", "numero": 5, "ano": 2026, "data": "2026-10-14", "ementa": "Dispõe", "situacao": "Em Vigor",
                               "autoria": ["Ana", "Mesa Diretora"], "fonte": "http://n/5", "idsDeputados": ["123"]},
                   "nor_bbb": {"tipo": "Resolução", "numero": 2, "ano": 2026, "data": None, "ementa": None, "situacao": None, "autoria": [],
                               "fonte": "http://n/2", "idsDeputados": []}}},
    "materias_2026.json": {
        "coletadoEm": "2026-11-02", "fonte": comum.PROPOSICOES_URL,
        "materias": {"20260600691": {"tipo": "INDLEG", "tipoDescricao": "Indicação Legislativa", "numero": 691, "ano": 2026, "dataApresentacao": "2026-08-26",
                                     "ementa": "Indica", "situacao": None, "emTramitacao": None, "linkTexto": "http://p/691", "idsAutores": ["Ana", "Bia"],
                                     "idsDeputados": ["123", "45"], "fonte": "http://p/691"}}},
    "materias_2024.json": {"coletadoEm": "2026-11-02", "fonte": comum.PROPOSICOES_URL, "materias": {}},
    "proposicoes_estado.json": {"completaEm": "2026-11-02", "topo": ["20260308467"], "deputados": {"123": "2026-11-02", "45": "2026-10-20"}},
    "pautas_2026.json": {
        "coletadoEm": "2026-11-02", "fonte": f"{comum.BASE}/ordemdia.nsf/OrdemInt?OpenForm",
        "itens": {f"ordem-do-dia|{UNID}": {"id": UNID, "tipo": "ordem-do-dia", "data": "2026-11-05", "titulo": "Sessão Plenária 10:30", "hora": "10:30",
                                           "comissao": None, "arquivos": [{"nome": "Pauta da sessão", "url": URL_PAUTA}], "fonte": URL_PAUTA,
                                           "lidos": [URL_PAUTA], "processos": [{"tipo": "PL", "numero": 3122, "ano": 2020, "url": URL_PAUTA}]},
                  f"ata-comissao|{'b' * 32}": {"id": "b" * 32, "tipo": "ata-comissao", "data": "2026-03-01", "titulo": "1ª Reunião", "hora": None,
                                               "comissao": "Comissão de Agricultura", "arquivos": [{"nome": "Ata da comissão permanente", "url": "http://a/b"}],
                                               "fonte": "http://a/b"}}},
}


def gravar_antigo(dados, antigo=ANTIGO):
    for nome, conteudo in antigo.items():
        arquivo = dados / "estaduais" / "RJ" / nome
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def ler(raiz, nome):
    return json.loads((raiz / "estaduais" / "RJ" / nome).read_text(encoding="utf-8"))


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo)
    armazem = Armazem(tmp_path / "base")
    assert armazem.gravar("estaduais-rj", list(ponte.migrar(antigo))) > 0
    novo = tmp_path / "novo"
    ponte.exportar(tmp_path / "base", novo)
    for nome, conteudo in ANTIGO.items():
        assert ler(novo, nome) == conteudo, nome


def test_ida_e_volta_sem_estado_nem_coletado_em(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo, {"proposicoes_estado.json": {"deputados": {"123": "2026-11-02"}}, "presenca.json": {"coletadoEm": None, "fonte": comum.PRESENCA_URL, "itens": []}})
    Armazem(tmp_path / "base").gravar("estaduais-rj", list(ponte.migrar(antigo)))
    ponte.exportar(tmp_path / "base", tmp_path / "novo")
    assert ler(tmp_path / "novo", "proposicoes_estado.json") == {"deputados": {"123": "2026-11-02"}}


def test_migrar_grava_entidades_e_ids_estaveis(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo)
    a, b = list(ponte.migrar(antigo)), list(ponte.migrar(antigo))
    assert [r.chave for r in a] == [r.chave for r in b]
    por_entidade = {}
    for r in a:
        por_entidade.setdefault(r.ENTIDADE, []).append(r)
    assert {e: len(v) for e, v in por_entidade.items()} == {"parlamentar": 2, "presenca": 3, "norma": 2, "proposicao": 1, "sessao": 2, "estado_proposicoes": 1,
                                                            "vista_deputado": 2, "coleta_arquivo": 5}
    proposicao = por_entidade["proposicao"][0]
    assert [x.nome for x in proposicao.autores] == ["Ana", "Bia"] and proposicao.numero == "691" and proposicao.id_fonte == "20260600691"


def test_exportar_vazio_nao_cria_arquivos(tmp_path):
    ponte.exportar(tmp_path / "base", tmp_path / "novo")
    assert not (tmp_path / "novo").exists()


def test_legado_junta_o_modulo_do_rj():
    assert ponte in legado.modulos_legado() and ponte.ARQUIVOS[0] == "estaduais/RJ/deputados.json"
