import json

from coleta.estaduais.pa import comum, legado_legislativo
from nucleo.armazem import Armazem

VID = "vot_aaaaaaaaaaaa"
VID2 = "vot_bbbbbbbbbbbb"
URL = comum.VOTACAO_URL.format("1", "10")

ANTIGOS = {
    "deputados.json": {"fonte": comum.FREQUENCIA_URL, "host": None, "legislatura": "2023-2027", "deputados": [
        {"id": "1024", "nome": "Adriano Coelho", "nomeCivil": "Marco Adriano", "foto": "https://x/a.png", "email": "a@b.c", "titular": True,
         "partido": "MDB", "fonte": comum.FICHA_URL.format(1024)},
        {"id": "sem-fulano", "nome": "Fulano", "nomeCivil": None, "foto": None, "email": None, "titular": True, "partido": None,
         "fonte": comum.FREQUENCIA_URL}]},
    "presenca.json": {"coletadoEm": "2026-12-07", "fonte": comum.FREQUENCIA_URL, "itens": [
        {"idDeputado": "1011", "periodo": "2026-09", "presente": 2, "ausente": 2, "licenca": 0, "totalSessoes": 4, "fonte": comum.FREQUENCIA_URL},
        {"idDeputado": "1024", "periodo": "2026-09", "presente": 3, "ausente": None, "licenca": None, "totalSessoes": 4, "fonte": comum.FREQUENCIA_URL},
        {"idDeputado": "1024", "periodo": "2026-10", "presente": 3, "ausente": 0, "licenca": 1, "totalSessoes": 4, "fonte": comum.FREQUENCIA_URL}]},
    "votacoes.json": {"coletadoEm": "2026-12-07", "fonte": comum.VOTACOES_PAGINA,
                      "meses": {"2026-10": {"lidoEm": "2026-12-07", "lidas": ["1|10", "2|20"]}, "2026-11": {"lidoEm": "2026-12-07", "lidas": []}},
                      "votacoes": {
                          VID: {"data": "2026-10-27", "idMateria": VID, "aprovada": True, "resultado": "APROVADA", "sim": 25, "nao": 0, "abstencoes": 0,
                                "votos": [["1011", "não votou"], ["1024", "sim"], ["sem-nome", "sim"], ["sem-nome", "não"], ["sem-nome", "sim"]],
                                "fonte": URL, "idProposicao": "1", "idVotacao": "10", "turno": "1º TURNO", "autor": "EXECUTIVO", "sessao": "SESSÃO 29"},
                          VID2: {"data": None, "idMateria": VID2, "aprovada": None, "resultado": None, "sim": 0, "nao": 0, "abstencoes": 0, "votos": [],
                                 "fonte": comum.VOTACAO_URL.format("2", "20"), "idProposicao": "2", "idVotacao": "20", "turno": None, "autor": None,
                                 "sessao": None}}},
    "materias_votadas.json": {
        VID: {"tipo": "PLC", "tipoDescricao": "Projeto de lei complementar (1º turno)", "numero": 10, "ano": 2026, "ementa": None},
        VID2: {"tipo": "VOT", "tipoDescricao": "", "numero": None, "ano": None, "ementa": None}},
    "pautas_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.PAUTAS_PAGINA,
                         "meses": {"atas|2026-10": "2026-12-07", "ordem-do-dia|2026-10": "2026-12-06"},
                         "itens": {"atas|3": {"id": "3", "tipo": "atas", "titulo": "ATA DA 3 SESSÃO", "data": "2026-10-06",
                                              "arquivos": [{"nome": "ATA DA 3 SESSÃO", "url": "https://downloads.alepa.pa.gov.br/Ata/3.PDF"}]},
                                   "ordem-do-dia|7": {"id": "7", "tipo": "ordem-do-dia", "titulo": "PAUTA", "data": None,
                                                      "arquivos": [{"nome": "PAUTA", "url": "https://alepa.pa.gov.br/Legislativo/DetalhesPauta?Id=7"}]}}},
    "leis_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.NORMAS_PAGINA, "normas": {
        "32818": {"tipo": "Lei Complementar", "numero": "209", "ano": 2026, "ementa": "Altera", "link": "https://x/209.pdf", "fonte": comum.NORMAS_PAGINA},
        "32819": {"tipo": "Lei", "numero": "1", "ano": None, "ementa": None, "link": None, "fonte": comum.NORMAS_PAGINA}}},
}


def gravar_antigos(dados):
    pasta = dados / "estaduais" / "PA"
    pasta.mkdir(parents=True)
    for nome, conteudo in ANTIGOS.items():
        (pasta / nome).write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    gravar_antigos(tmp_path / "dados")
    Armazem(tmp_path / "base").gravar(comum.CHAVE, legado_legislativo.migrar(tmp_path / "dados"))
    legado_legislativo.exportar(tmp_path / "base", tmp_path / "saida")
    for nome, esperado in ANTIGOS.items():
        assert json.loads((tmp_path / "saida" / "estaduais" / "PA" / nome).read_text(encoding="utf-8")) == esperado, nome


def test_migrar_grava_entidades_e_ids_de_voto_repetido(tmp_path):
    gravar_antigos(tmp_path / "dados")
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, legado_legislativo.migrar(tmp_path / "dados"))
    assert sorted(r["id_fonte"] for r in armazem.ler(comum.CHAVE, "voto")) == sorted(
        [f"{VID}|1011", f"{VID}|1024", f"{VID}|sem-nome", f"{VID}|sem-nome|2", f"{VID}|sem-nome|3"])
    assert [r["id_fonte"] for r in armazem.ler(comum.CHAVE, "votacao", None) if r["id_fonte"] == VID2] == [VID2]
    assert {r["tipo"] for r in armazem.ler(comum.CHAVE, "sessao", 2026)} == {"ata", "pauta"}


def test_migrar_sem_arquivos_e_exportar_sem_base_nao_fazem_nada(tmp_path):
    assert list(legado_legislativo.migrar(tmp_path)) == []
    legado_legislativo.exportar(tmp_path / "base", tmp_path / "saida")
    assert not (tmp_path / "saida").exists()
