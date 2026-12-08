import json

from coleta import legado
from coleta.estaduais.ms import comum, legado_gastos, legado_legislativo
from nucleo import ids as ids_
from nucleo.armazem import Armazem

TSE = "https://divulgacandcontas.tse.jus.br/divulga/#/candidato/2022/2040602022/MS/10"
PDF = "https://www.transparencia.al.ms.gov.br/uploads/abc.pdf"


def ctr(tipo, id_fonte):
    return ids_.gerar_id("ctr", f"{comum.FONTE_ID}_{tipo}", id_fonte)


def processo(numero, **extra):
    return {"tipo": "Projeto de Lei", "numero": numero, "ano": 2026, "processo": f"{numero}/2026", "fase": None, "autor": "Deputado X", "ementa": None,
            "fonte": comum.PAUTA_PAGINA, "idsDeputados": ["10"], **extra}


def verba(n, **extra):
    return {"idDeputado": "10", "mes": 1, "categoria": "Software", "fornecedor": "Provedor Ltda", "cnpj": "16551514000175", "valor": 99.9, "documento": f"BOL-{n}",
            "emissao": "2026-01-10", "fonte": "http://x/a.pdf", **extra}


def contrato_orgao(modalidade, pasta):
    titulo = f"{modalidade} 001/2026"
    return ctr("contrato", pasta), {
        "tipo": "contrato", "idFonte": pasta, "numero": "001/2026", "fornecedor": None, "nomeChave": "", "cnpj": None, "objeto": titulo, "inicio": None, "fim": None,
        "valor": None, "arquivos": [{"nome": "CONTRATO", "url": "https://x/uploads/c.pdf", "data": None}], "fonte": comum.PORTAL.format(pasta), "ano": 2026,
        "modalidade": modalidade, "titulo": titulo}


ANTIGOS = {
    "deputados.json": {"fonte": comum.TSE_PAGINA, "host": None, "legislatura": "2023-2027", "deputados": [
        {"id": "10", "nome": "Antonio Vaz", "nomeCivil": "Antonio Vaz Neto", "foto": None, "email": None, "titular": True, "partido": "PT", "fonte": TSE},
        {"id": "11", "nome": "Caravina", "nomeCivil": "Pedro Caravina", "foto": None, "email": "c@x.com", "titular": True, "partido": None, "fonte": TSE}]},
    "pautas_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.ORDEM_PAGINA, "atasEm": "2026-12-07", "atasMeses": {"2026-09": "2026-12-07"}, "itens": {
        "ordem-do-dia|2026-10-28": {"id": "2026-10-28", "tipo": "ordem-do-dia", "titulo": "Sessão ordinária", "data": "2026-10-28", "prazoEmendas": None, "arquivos": [],
                                    "processos": [processo("354", fase="2ª Discussão", ementa="Dispõe")], "idsDeputados": ["10"], "fonte": comum.ORDEM_PAGINA},
        "pauta|Período|2026-10-29": {"id": "Período|2026-10-29", "tipo": "pauta", "titulo": "Período", "data": None, "prazoEmendas": "2026-10-29", "arquivos": [],
                                     "processos": [processo("151")], "idsDeputados": ["10"], "fonte": comum.PAUTA_PAGINA},
        "atas|aaa": {"id": "aaa", "tipo": "atas", "titulo": "ATA 15-09-2026", "data": "2026-09-15", "arquivos": [{"nome": "ATA 15-09-2026", "url": PDF}],
                     "fonte": comum.PORTAL.format(comum.ATAS_SESSAO)}}},
    "pautas_2025.json": {"coletadoEm": "2026-01-02", "fonte": comum.ORDEM_PAGINA, "atasEm": "2026-01-02", "atasMeses": {}, "itens": {
        "atas|bbb": {"id": "bbb", "tipo": "atas", "titulo": "ATA", "data": None, "arquivos": [{"nome": "ATA", "url": PDF}], "fonte": comum.PORTAL.format(comum.ATAS_SESSAO)}}},
    "verbas_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.CEAP_PAGINA, "itens": [
        verba(1), verba(1), verba(2, mes=None, categoria=None, fornecedor=None, cnpj=None, documento=None, emissao=None, valor=None, fonte=comum.CEAP_PAGINA),
        verba(3, cnpj="12345678909")]},
    "verbas_2024.json": {"coletadoEm": "2025-01-02", "fonte": comum.CEAP_PAGINA, "itens": []},
    "remuneracao_2026.json": {"coletadoEm": "2026-12-07", "completaEm": None, "fonte": comum.PORTAL.format(comum.REMUNERACAO), "pdfs": {"abc": 9, "def": 10}, "itens": [
        {"idDeputado": "10", "mes": 9, "bruto": 100.0, "liquido": 80.0, "componentes": {"Subsídio": 100.0, "descontos": 20.0}, "matricula": "01-000150", "pdf": "abc",
         "fonte": PDF},
        {"idDeputado": "10", "mes": 10, "bruto": 100.0, "liquido": 80.0, "componentes": {"Subsídio": 100.0, "descontos": 20.0}, "matricula": "01-000150", "pdf": "def",
         "fonte": PDF}]},
    "orgao_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.PORTAL.format(52), "vistos": {"5293": "2026-12-07"}, "itens": dict([
        contrato_orgao("Dispensa", "5293"),
        (ctr("ata_adesao", "022f"), {"tipo": "ata_adesao", "idFonte": "022f", "numero": None, "fornecedor": None, "nomeChave": "", "cnpj": None, "objeto": "Atas de Adesão",
                                     "inicio": None, "fim": None, "valor": None, "arquivos": [{"nome": "Atas de Adesão", "url": PDF, "data": None}],
                                     "fonte": comum.PORTAL.format(5325), "ano": 2026, "titulo": "Atas de Adesão"})])},
    "regras_ressarcimento.json": {"url": PDF, "ano": None, "titulo": "ATO 52-2019", "fonte": comum.PORTAL.format(5477), "documentos": [
        {"titulo": "CEAP", "url": comum.CEAP_PAGINA, "ano": None, "atualizadoEm": None}, {"titulo": "ATO 52-2019", "url": PDF, "ano": None, "atualizadoEm": None}]},
}


def gravar_antigos(dados):
    pasta = dados / "estaduais" / "MS"
    pasta.mkdir(parents=True)
    for nome, conteudo in ANTIGOS.items():
        (pasta / nome).write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def migrar_todos(dados):
    return [r for modulo in (legado_legislativo, legado_gastos) for r in modulo.migrar(dados)]


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    gravar_antigos(tmp_path / "dados")
    Armazem(tmp_path / "base").gravar(comum.CHAVE, migrar_todos(tmp_path / "dados"))
    for modulo in (legado_legislativo, legado_gastos):
        modulo.exportar(tmp_path / "base", tmp_path / "saida")
    saida = tmp_path / "saida" / "estaduais" / "MS"
    assert sorted(p.name for p in saida.iterdir()) == sorted(ANTIGOS)
    for nome, esperado in ANTIGOS.items():
        assert json.loads((saida / nome).read_text(encoding="utf-8")) == esperado, nome


def test_migrar_grava_entidades_e_ids(tmp_path):
    gravar_antigos(tmp_path / "dados")
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, migrar_todos(tmp_path / "dados"))
    verbas = [r for r in armazem.ler(comum.CHAVE, "despesa", 2026) if r["tipo"] == "verba"]
    assert sorted(r["id_fonte"] for r in verbas if r["detalhes"]["ordem"] < 2) == [verbas[0]["id_fonte"], verbas[0]["id_fonte"] + "#2"]
    assert {r["documento"] for r in verbas if r.get("documento")} == {"16551514000175", "12345678909"}
    assert sorted(r["tipo"] for r in armazem.ler(comum.CHAVE, "despesa", 2026)).count("remuneracao") == 2
    assert sorted((r["tipo"], r["fonte_id"]) for r in armazem.ler(comum.CHAVE, "sessao", 2026)) == [
        ("ata", comum.F_ANTIGO), ("pauta", comum.F_PAUTA), ("sessao", comum.F_PAUTA)]
    assert sorted((r["tipo"], r["fonte_id"]) for r in armazem.ler(comum.CHAVE, "contrato", 2026)) == [("ata", comum.F_ANTIGO), ("contrato", comum.F_ANTIGO)]
    assert sorted((a["arquivo"], a["ano"]) for a in armazem.ler(comum.CHAVE, "coleta_arquivo")) == [
        ("orgao", 2026), ("pautas", 2025), ("pautas", 2026), ("remuneracao", 2026), ("verbas", 2024), ("verbas", 2026)]
    assert [r["id_fonte"] for r in armazem.ler(comum.CHAVE, "parlamentar")] == ["10", "11"]
    assert [r["id_fonte"] for r in armazem.ler(comum.CHAVE, "regra_ressarcimento")] == ["ceap"]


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
    assert cobertos == {f"estaduais/MS/{nome}" for nome in ANTIGOS}
