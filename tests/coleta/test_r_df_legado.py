import json

from coleta import legado
from coleta.estaduais.df import comum, legado_gastos, legado_legislativo
from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.armazem import Armazem

LINK = comum.PAGINA_DOCUMENTO_PLE + "7"
TSE = "https://divulgacandcontas.tse.jus.br/divulga/#/candidato/2022/2040602022/DF/10"


def ctr(tipo, id_fonte):
    return ids_.gerar_id("ctr", f"{comum.FONTE_ID}_{tipo}", id_fonte)


def lic(processo):
    return ids_.gerar_id("lic", f"{comum.FONTE_ID}_licitacao", processo)


def contrato(tipo, id_fonte, **extra):
    nome = extra.pop("fornecedor", "2A ESQUADRIAS LTDA")
    return {"tipo": tipo, "idFonte": id_fonte, "numero": id_fonte.split("|")[0], "fornecedor": nome, "nomeChave": normalizar.nome_chave(nome), "cnpj": "33520545000188",
            "objeto": "Corrimão", "inicio": "2025-10-06", "fim": "2026-04-05", "valor": 20999.77, "arquivos": [{"url": "https://x/ct.pdf", "nome": "Contrato e aditivos", "data": None}],
            "fonte": "https://x/ct.pdf", "modalidade": "Dispensa", "processo": "027422/2025-61", **extra}


def licitacao(processo, **extra):
    return {"tipo": "licitacao", "idFonte": processo, "processo": processo, "procedimento": None, "edital": "7/2025", "modalidade": "Pregão", "objeto": "Obra",
            "demandante": "DAF", "valorEstimado": 100.0, "vencedor": None, "cnpj": None, "referenciaDiario": None, "data": "2025-05-06", "valorHomologado": 90.0,
            "situacao": "Homologada", "mes": 5, "fonte": comum.PAGINA_LICITACOES, "arquivo": None, **extra}


def verba(ordem, **extra):
    return {"idDeputado": "10", "mes": 3, "data": "2026-03-04", "categoria": "Locação de veículo", "fornecedor": "ELDORADO FROTAS LTDA", "cnpj": "41685059000148",
            "documento": f"N{ordem}", "observacao": "obs", "valor": 5600.0, **extra, "fonte": comum.PAGINA_VERBAS}


ANTIGOS = {
    "deputados.json": {"fonte": comum.TSE_PAGINA, "host": None, "legislatura": "2023-2026", "deputados": [
        {"id": "10", "nome": "Chico Vigilante", "nomeCivil": "Francisco Domingos dos Santos", "foto": None, "email": "c@x.com", "titular": True, "partido": "PT", "fonte": TSE},
        {"id": "11", "nome": "Doutora Jane", "nomeCivil": "Jane Klebia", "foto": None, "email": None, "titular": True, "partido": None, "fonte": TSE}]},
    "materias_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.PLE, "materias": {
        "101": {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": 5, "ano": 2026, "dataApresentacao": "2026-03-01", "ementa": "Dispõe", "situacao": "Em análise",
                "emTramitacao": None, "linkTexto": LINK, "idsAutores": ["Deputado Chico Vigilante", "Deputada Doutora Jane"], "idsDeputados": ["10", "11"], "fonte": LINK},
        "102": {"tipo": "PR", "tipoDescricao": "Projeto de Resolução", "numero": 9, "ano": 2026, "dataApresentacao": None, "ementa": None, "situacao": None,
                "emTramitacao": None, "linkTexto": None, "idsAutores": ["Deputado Chico Vigilante"], "idsDeputados": ["10"], "fonte": comum.PLE}}},
    "materias_2025.json": {"coletadoEm": "2026-01-02", "fonte": comum.PLE, "materias": {}},
    "verbas_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.PAGINA_VERBAS, "recursoModificadoEm": "2026-11-26T10:00:00",
                         "itens": [verba(1), verba(1), verba(2, data=None, mes=None, cnpj=None, documento=None, observacao=None)]},
    "verbas_2023.json": {"coletadoEm": "2024-01-02", "fonte": comum.PAGINA_VERBAS, "recursoModificadoEm": None, "itens": []},
    "gabinete.json": {"coletadoEm": "2026-12-07", "referencia": "2026-10", "fonte": comum.PAGINA_SERVIDORES, "itens": [
        {"id": ids_.gerar_id("srv", comum.FONTE_ID, "101"), "idDeputado": "10", "matricula": "101", "nome": "Rita", "cargo": None, "simbolo": None, "vinculo": None,
         "admissao": None},
        {"id": ids_.gerar_id("srv", comum.FONTE_ID, "100"), "idDeputado": "10", "matricula": "100", "nome": "Ana Souza", "cargo": "Assessor", "simbolo": "Assessor",
         "vinculo": "Comissionado", "admissao": "2020-02-03"}]},
    "orgao_2025.json": {"coletadoEm": "2026-12-07", "fonte": comum.PAGINA_CONTRATOS, "recursoModificadoEm": "2026-11-18T09:00:00", "itens": {
        ctr("contrato", "044-25|027422/2025-61"): contrato("contrato", "044-25|027422/2025-61"),
        ctr("ata_registro", "ATA 1-25|1"): contrato("ata_registro", "ATA 1-25|1", fornecedor="Gráfica X", cnpj=None, valor=None, fim=None, arquivos=[],
                                                     fonte=comum.PAGINA_CONTRATOS, modalidade=None, processo=None)}},
    "licitacoes_2025.json": {"coletadoEm": "2026-12-07", "fonte": comum.PAGINA_LICITACOES, "recursoModificadoEm": "2026-11-11T08:00:00",
                             "itens": {lic("123/2025"): licitacao("123/2025")}},
    "licitacoes_2024.json": {"coletadoEm": "2026-12-07", "fonte": comum.PAGINA_LICITACOES, "recursoModificadoEm": None, "itens": {
        lic("9/2024"): licitacao("9/2024", edital=None, data=None, mes=None, valorHomologado=None, valorEstimado=None, situacao=None)}},
}


def gravar_antigos(dados):
    pasta = dados / "estaduais" / "DF"
    pasta.mkdir(parents=True)
    for nome, conteudo in ANTIGOS.items():
        (pasta / nome).write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def migrar_todos(dados):
    return [r for modulo in (legado_legislativo, legado_gastos) for r in modulo.migrar(dados)]


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    gravar_antigos(tmp_path / "dados")
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, migrar_todos(tmp_path / "dados"))
    for modulo in (legado_legislativo, legado_gastos):
        modulo.exportar(tmp_path / "base", tmp_path / "saida")
    saida = tmp_path / "saida" / "estaduais" / "DF"
    assert sorted(p.name for p in saida.iterdir()) == sorted(ANTIGOS)
    for nome, esperado in ANTIGOS.items():
        assert json.loads((saida / nome).read_text(encoding="utf-8")) == esperado, nome


def test_migrar_grava_entidades_e_ids(tmp_path):
    gravar_antigos(tmp_path / "dados")
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, migrar_todos(tmp_path / "dados"))
    verbas = list(armazem.ler(comum.CHAVE, "despesa", 2026))
    assert sorted(r["id_fonte"] for r in verbas if r["detalhes"]["ordem"] < 2) == [verbas[0]["id_fonte"], verbas[0]["id_fonte"] + "#2"]
    assert [r["fonte_id"] for r in armazem.ler(comum.CHAVE, "servidor")] == [comum.F_SERVIDORES] * 2
    contratos = list(armazem.ler(comum.CHAVE, "contrato", 2025))
    assert sorted((r["tipo"], r["fonte_id"]) for r in contratos) == [("ata", comum.F_CONTRATOS), ("contrato", comum.F_CONTRATOS), ("licitacao", comum.F_LICITACOES)]
    assert sorted(a["arquivo"] for a in armazem.ler(comum.CHAVE, "coleta_arquivo")) == ["gabinete", "licitacoes", "licitacoes", "materias", "materias", "orgao", "verbas", "verbas"]


def test_migrar_sem_arquivos_nao_grava_nada_e_exportar_base_vazia_nao_escreve(tmp_path):
    assert migrar_todos(tmp_path / "dados") == []
    for modulo in (legado_legislativo, legado_gastos):
        modulo.exportar(tmp_path / "base", tmp_path / "saida")
    assert not (tmp_path / "saida").exists()


def test_o_legado_descobre_os_dois_modulos_e_os_globs_cobrem_os_arquivos(tmp_path):
    modulos = {m.__name__ for m in legado.modulos_legado()}
    assert {legado_legislativo.__name__, legado_gastos.__name__} <= modulos
    gravar_antigos(tmp_path / "dados")
    cobertos = {p.relative_to(tmp_path / "dados").as_posix() for modulo in (legado_legislativo, legado_gastos) for g in modulo.ARQUIVOS
                for p in (tmp_path / "dados").glob(g)}
    assert cobertos == {f"estaduais/DF/{nome}" for nome in ANTIGOS}
