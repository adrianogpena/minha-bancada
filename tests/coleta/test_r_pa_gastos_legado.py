import json

from coleta import legado
from coleta.estaduais.pa import comum, gastos, legado_gastos
from nucleo import ids, normalizar
from nucleo.armazem import Armazem


def verba(deputado, mes, data, valor, descricao="AUXILIO"):
    return {"idDeputado": deputado, "mes": mes, "categoria": "INDENIZACAO DE TRANSPORTE", "fornecedor": None, "cnpj": None, "valor": valor, "data": data,
            "descricao": descricao, "fonte": comum.VERBA_PAGINA}


def gabinete_verba(deputado, mes, valor, assessores):
    return {"idDeputado": deputado, "mes": mes, "categoria": gastos.CATEGORIA_GABINETE, "fornecedor": None, "cnpj": None, "valor": valor,
            "assessores": assessores, "fonte": comum.GABINETE_PAGINA}


def contrato(tipo, id_fonte, numero, fornecedor, inicio, valor, fonte, **extra):
    return {"tipo": tipo, "idFonte": id_fonte, "numero": numero, "fornecedor": fornecedor, "nomeChave": normalizar.nome_chave(fornecedor), "cnpj": None,
            "objeto": "OBJETO", "inicio": inicio, "fim": None, "valor": valor, "arquivos": [], "fonte": fonte, "modalidade": "Pregão", "numeroModalidade": "001/2026",
            "situacao": "Em andamento", "protocolo": None, "diretoria": None, **extra}


def licitacao(tipo, id_fonte, ano, data, valor, **extra):
    return {"tipo": tipo, "idFonte": id_fonte, "ano": ano, "processo": None, "procedimento": f"001/{ano}", "modalidade": "Dispensa", "objeto": "SERVIÇO",
            "valorEstimado": valor, "valorHomologado": None, "vencedor": "CLARO S.A", "cnpj": None, "data": data, "situacao": "Homologado",
            "parRepetido": False, "fonte": comum.LICITACOES_PAGINA, **extra}


c1 = contrato("contrato", 236, "010/2026", "TRANSCIDADE SERVICOS", "2026-07-13", None, comum.CONTRATOS_PAGINA)
a1 = contrato("ata_registro", "2026|Pregão|001", None, "FAX COMUNICACAO LTDA", "2026-02-02", 663739.8, comum.LICITACOES_PAGINA)
l1 = licitacao("contratacao_direta", "2026|Dispensa|001|CLARO", 2026, "2026-03-01", None)
l2 = licitacao("licitacao", "2025|Pregão|002|VIVO", 2025, None, 10.5, parRepetido=True)

ANTIGO = {
    "verbas_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.VERBA_PAGINA, "itens": [
        verba("1011", 10, "2026-10-21", 4238.89), verba("1011", 10, "2026-10-21", 4238.89), verba("1024", 3, "2026-03-05", None, None),
        gabinete_verba("1024", 1, 122069.17, 48), gabinete_verba("1011", 1, 100.0, None), gabinete_verba("1024", 2, 122069.17, 48)]},
    "verbas_2023.json": {"coletadoEm": "2024-01-10", "fonte": comum.VERBA_PAGINA, "itens": []},
    "diarias_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.DIARIAS_PAGINA, "itens": [
        {"idDeputado": "1011", "data": "2026-10-20", "destino": None, "motivo": "BRASILIA", "valor": 5064.45, "categoria": "DIARIAS NO PAIS", "fonte": comum.DIARIAS_PAGINA},
        {"idDeputado": "1011", "data": "2026-07-13", "destino": None, "motivo": "ESTORNO", "valor": -10.0, "categoria": "DIARIAS NO PAIS", "fonte": comum.DIARIAS_PAGINA}]},
    "gabinete.json": {"coletadoEm": "2026-12-07", "fonte": gastos.PESSOAL_PAGINA, "itens": sorted([
        {"id": ids.gerar_id("srv", "alepa_pa_sigep", "24201"), "idDeputado": "1021", "matricula": "24201", "nome": "ABIAS", "simbolo": "FPAL-04"},
        {"id": ids.gerar_id("srv", "alepa_pa_sigep", "15319"), "idDeputado": "1011", "matricula": "15319", "nome": "RENATA", "simbolo": None}],
        key=gastos.ordem_gabinete)},
    "remuneracao_2026.json": {"coletadoEm": "2026-12-07", "fonte": gastos.SERVIDORES_PAGINA, "meses": {"2026-09": "2026-12-06", "2026-10": "2026-12-07"},
                              "buscas": {"1021": "GUSTAVO BEMERGUY SEFER"}, "itens": [
        {"idDeputado": "1021", "mes": 9, "bruto": 30000.0, "liquido": 20000.0, "componentes": {"Remuneração": 30000.0}, "fonte": gastos.SERVIDORES_PAGINA},
        {"idDeputado": "1021", "mes": 10, "bruto": 34774.64, "liquido": None, "componentes": {}, "fonte": gastos.SERVIDORES_PAGINA}]},
    "orgao_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.CONTRATOS_PAGINA,
                        "itens": {ids.gerar_id("ctr", "alepa_pa_contrato", 236): c1, ids.gerar_id("ctr", "alepa_pa_ata_registro", "2026|Pregão|001"): a1}},
    "orgao_2024.json": {"coletadoEm": "2026-10-01", "fonte": comum.CONTRATOS_PAGINA, "itens": {}},
    "licitacoes_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.LICITACOES_PAGINA, "itens": {ids.gerar_id("lic", "alepa_pa_licitacao", l1["idFonte"]): l1}},
    "licitacoes_2025.json": {"coletadoEm": "2026-12-07", "fonte": comum.LICITACOES_PAGINA, "itens": {ids.gerar_id("lic", "alepa_pa_licitacao", l2["idFonte"]): l2}},
}


def gravar_antigos(dados):
    pasta = dados / "estaduais" / "PA"
    pasta.mkdir(parents=True)
    for nome, conteudo in ANTIGO.items():
        (pasta / nome).write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    gravar_antigos(tmp_path / "dados")
    Armazem(tmp_path / "base").gravar(comum.CHAVE, legado_gastos.migrar(tmp_path / "dados"))
    legado_gastos.exportar(tmp_path / "base", tmp_path / "saida")
    for nome, esperado in ANTIGO.items():
        assert json.loads((tmp_path / "saida" / "estaduais" / "PA" / nome).read_text(encoding="utf-8")) == esperado, nome


def test_ida_e_volta_junto_com_a_parte_legislativa(tmp_path):
    gravar_antigos(tmp_path / "dados")
    armazem = Armazem(tmp_path / "base")
    legado.migrar_tudo(tmp_path / "dados", armazem)
    legado.exportar_tudo(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "estaduais" / "PA" / "orgao_2026.json").read_text(encoding="utf-8")) == ANTIGO["orgao_2026.json"]


def test_migrar_grava_entidades_tipos_e_ids(tmp_path):
    gravar_antigos(tmp_path / "dados")
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, legado_gastos.migrar(tmp_path / "dados"))
    despesas = list(armazem.ler(comum.CHAVE, "despesa", 2026))
    assert sorted({d["tipo"] for d in despesas}) == ["diaria", "gabinete", "remuneracao", "verba"]
    assert len({d["id_fonte"] for d in despesas}) == len(despesas)
    assert sorted(r["id_fonte"] for r in armazem.ler(comum.CHAVE, "despesa", 2026) if r["tipo"] == "verba" and r["parlamentar"] == "1011") == [
        "verba|1011|2026-10-21|INDENIZACAO DE TRANSPORTE|AUXILIO|4238.89", "verba|1011|2026-10-21|INDENIZACAO DE TRANSPORTE|AUXILIO|4238.89#2"]
    assert {r["tipo"] for r in armazem.ler(comum.CHAVE, "contrato", 2026)} == {"contrato", "ata", "dispensa"}
    assert {r["tipo"] for r in armazem.ler(comum.CHAVE, "contrato", 2025)} == {"licitacao"}
    assert [r["id_fonte"] for r in armazem.ler(comum.CHAVE, "servidor")] and all(r["orgao"] == comum.CASA for r in armazem.ler(comum.CHAVE, "servidor"))


def test_migrar_sem_arquivos_e_exportar_sem_base_nao_fazem_nada(tmp_path):
    assert list(legado_gastos.migrar(tmp_path)) == []
    legado_gastos.exportar(tmp_path / "base", tmp_path / "saida")
    assert not (tmp_path / "saida").exists()
