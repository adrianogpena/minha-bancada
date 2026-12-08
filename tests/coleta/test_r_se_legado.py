import json

from coleta import legado
from coleta.adaptadores import pncp
from coleta.estaduais.se import comum, legado_gastos, legado_legislativo
from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.armazem import Armazem

FICHA = comum.FICHA.format("545")
PDF = comum.PDF.format("ressarcimento-dos-deputados-120", "186576")
LINK_PNCP = pncp.SITE + "/contratos/13170840000144/2025/44"


def ctr(tipo, id_fonte):
    return ids_.gerar_id("ctr", f"{comum.FONTE_ID}_{tipo}", id_fonte)


def ctr_pncp(id_fonte):
    return ids_.gerar_id("ctr", f"{comum.FONTE_PNCP}_contrato", id_fonte)


def portal(tipo, slug, nome, arquivos=True):
    return {"tipo": tipo, "idFonte": slug, "numero": None, "fornecedor": None, "nomeChave": normalizar.nome_chave(None), "cnpj": None, "objeto": nome, "inicio": None,
            "fim": None, "valor": None, "arquivos": [{"url": comum.PDF.format(slug, "9"), "nome": nome, "data": None}] if arquivos else [],
            "fonte": comum.PAGINAS["contratos"][1], "titulo": nome}


def do_pncp(id_fonte, link=LINK_PNCP, **extra):
    return {"tipo": "contrato", "idFonte": id_fonte, "numero": "36/2025", "fornecedor": "PORTO SEGURO", "nomeChave": normalizar.nome_chave("PORTO SEGURO"),
            "cnpj": "61198164000160", "objeto": "Seguro", "inicio": "2026-02-13", "fim": "2027-02-12", "valor": 1500.5,
            "arquivos": [{"url": link, "nome": comum.ROTULO_PNCP, "data": "2026-03-05"}] if link else [], "fonte": link or pncp.SITE,
            "tipoContrato": "Contrato (termo inicial)", "categoria": "Compras", "processo": "12/2025", "assinatura": "2026-02-13", **extra}


def verba(**extra):
    return {"idDeputado": "545", "mes": 1, "competencia": "2025-12", "categoria": "Art. 4º I - Contratação de assessoria", "valor": 27210.0, "fornecedor": None,
            "cnpj": None, "pdf": "186576", "fonte": PDF, **extra}


def remuneracao(**extra):
    return {"idDeputado": "545", "mes": 1, "bruto": 46407.03, "liquido": 34709.9, "componentes": {"descontos": 11697.13}, "matricula": "012746", "pdf": "184481",
            "fonte": comum.PDF.format("subsidios", "184481"), **extra}


ANTIGOS = {
    "deputados.json": {"fonte": comum.HOME, "host": None, "legislatura": "2023-2027", "deputados": [
        {"id": "545", "nome": "Adailton Martins", "nomeCivil": "Adailton Martins de Oliveira Filho", "foto": "https://x/f.jpg", "email": None, "titular": True,
         "partido": "PSD", "fonte": FICHA},
        {"id": "562", "nome": "Áurea Ribeiro", "nomeCivil": "Áurea Ribeiro", "foto": None, "email": None, "titular": True, "partido": None,
         "fonte": comum.FICHA.format("562")}]},
    "verbas_2026.json": {"coletadoEm": "2026-12-07", "completaEm": "2026-12-01", "fonte": comum.PAGINAS["ressarcimento"][1], "pdfs": {"186576": 1, "186680": 2},
                         "itens": [verba(), verba(), verba(mes=2, pdf="186680", categoria="Art. 4º VI - Locação", valor=9300.0, competencia=None)]},
    "verbas_2023.json": {"coletadoEm": "2024-01-02", "completaEm": None, "fonte": comum.PAGINAS["ressarcimento"][1], "pdfs": {}, "itens": []},
    "remuneracao_2026.json": {"coletadoEm": "2026-12-07", "completaEm": None, "fonte": comum.PAGINAS["folha"][1], "pdfs": {"184481": 1},
                              "itens": [remuneracao(), remuneracao(idDeputado="562", matricula="000111")]},
    "gabinete.json": {"coletadoEm": "2026-12-07", "pdf": "186255", "referencia": "2026-02", "fonte": comum.PDF.format("subsidios", "186255"), "itens": [
        {"id": ids_.gerar_id("srv", comum.FONTE_ID, "002333"), "idDeputado": "548", "matricula": "002333", "nome": "Adelson Rosendo Lima Ribeiro",
         "cargo": "COM - AUXILIAR DE GABINETE PARLAMENTAR", "simbolo": "COM - AUXILIAR DE GABINETE PARLAMENTAR", "admissao": "2020-02-03"},
        {"id": ids_.gerar_id("srv", comum.FONTE_ID, "005911"), "idDeputado": "572", "matricula": "005911", "nome": "Adeildo", "cargo": None, "simbolo": None,
         "admissao": None}]},
    "orgao_2026.json": {"coletadoEm": "2026-12-07", "modificadoEm": "2026-07-13T10:00:00", "fonte": comum.PAGINAS["contratos"][1], "itens": {
        ctr("contrato", "1-aditivo"): portal("contrato", "1-aditivo", "1 Aditivo ao Contrato"),
        ctr("ata_registro", "ata-1"): portal("ata_registro", "ata-1", "Ata Registro de Precos 1", arquivos=False)}},
    "pncp_2025.json": {"coletadoEm": "2026-12-07", "fonte": pncp.SITE + "/contratos", "itens": {
        ctr_pncp("13170840000144-2-000044/2025"): do_pncp("13170840000144-2-000044/2025"),
        ctr_pncp("13170840000144-2-000045/2025"): do_pncp("13170840000144-2-000045/2025", link=None, processo=None, assinatura=None)}},
    "pncp_2024.json": {"coletadoEm": "2026-12-07", "fonte": pncp.SITE + "/contratos", "itens": {}},
}


def gravar_antigos(dados):
    pasta = dados / "estaduais" / "SE"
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
        modulo.exportar(tmp_path / "base", tmp_path / "volta")
    pasta = tmp_path / "volta" / "estaduais" / "SE"
    assert sorted(a.name for a in pasta.iterdir()) == sorted(ANTIGOS)
    for nome, conteudo in ANTIGOS.items():
        assert json.loads((pasta / nome).read_text(encoding="utf-8")) == conteudo, nome


def test_migrar_grava_as_entidades_no_formato_novo(tmp_path):
    gravar_antigos(tmp_path / "dados")
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, migrar_todos(tmp_path / "dados"))
    assert [r["nome"] for r in comum.por_ordem(armazem.ler(comum.CHAVE, "parlamentar"))] == ["Adailton Martins", "Áurea Ribeiro"]
    verbas = [d for d in armazem.ler(comum.CHAVE, "despesa", 2026) if d["tipo"] == "verba"]
    assert len(verbas) == 3 and len({d["id_fonte"] for d in verbas}) == 3 and verbas[0]["url"] == PDF
    assert {d["tipo"] for d in armazem.ler(comum.CHAVE, "despesa", 2026)} == {"verba", "remuneracao"}
    assert {c["fonte_id"] for c in armazem.ler(comum.CHAVE, "contrato", 2025)} == {comum.F_PNCP}
    assert {c["tipo"] for c in armazem.ler(comum.CHAVE, "contrato", 2026)} == {"contrato", "ata"}
    gabinete = next(r for r in armazem.ler(comum.CHAVE, "servidor") if r["id_fonte"] == "002333")
    assert gabinete["gabinete_de"] == "548" and gabinete["detalhes"]["simbolo"] == "COM - AUXILIAR DE GABINETE PARLAMENTAR"


def test_legado_descobre_os_modulos_do_pacote():
    nomes = {m.__name__ for m in legado.modulos_legado() if m.__name__.startswith("coleta.estaduais.se.")}
    assert nomes == {"coleta.estaduais.se.legado_legislativo", "coleta.estaduais.se.legado_gastos"}
    assert legado_gastos.ARQUIVOS and legado_legislativo.ARQUIVOS
