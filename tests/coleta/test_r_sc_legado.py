import json

from coleta import legado
from coleta.estaduais.sc import comum, legado_gastos, legado_legislativo
from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.armazem import Armazem


def ctr(tipo, id_fonte):
    return ids_.gerar_id("ctr", f"{comum.FONTE_ID}_{tipo}", id_fonte)


def orgao(tipo, id_fonte, **extra):
    return {"tipo": tipo, "idFonte": id_fonte, "numero": "12/2026", "fornecedor": "EMPRESA ALFA LTDA", "nomeChave": normalizar.nome_chave("EMPRESA ALFA LTDA"),
            "cnpj": "11222333000181", "objeto": "Material", "inicio": "2026-01-01", "fim": None, "valor": 1000.0,
            "arquivos": [{"nome": "Contrato (PDF)", "url": f"{comum.TRANSPARENCIA}/contratos/download/{id_fonte}"}], "fonte": f"{comum.CONTRATOS_URL}/{id_fonte}",
            "especie": "Contrato", "modalidade": "Pregão", "situacao": "Vigente", **extra}


def materia(chave_codigo, numero, **extra):
    return {"tipo": "PL", "numero": numero, "ano": 2026, "dataApresentacao": "2026-02-10", "ementa": "Dispõe", "situacao": "Em tramitação", "idFonte": chave_codigo,
            "linkTexto": f"{comum.ELEGIS}/proposicoes/{chave_codigo}/documentos", "fonte": f"{comum.ELEGIS}/proposicoes/{chave_codigo}", **extra}


def verba(**extra):
    return {"idDeputado": "10", "mes": 6, "categoria": "ALMOXARIFADO / Jornais", "fornecedor": None, "cnpj": None, "valor": 733.0, "data": "2026-06-26", "trecho": None,
            "fonte": comum.GABINETES_PAGINA, **extra}


def diaria(**extra):
    return {"idDeputado": "11", "data": "2026-10-19", "destino": None, "motivo": None, "valor": 1078.0, "quantidade": 1.0,
            "fonte": "https://diarias.alesc.sc.gov.br/prestacao-contas/163969", **extra}


MOVIMENTOS = [{"data": "2026-03-01", "texto": "Lido no Expediente", "orgao": "Diretoria Legislativa"}, {"data": "2026-03-01", "texto": "Lido no Expediente"},
              {"data": "2026-03-05", "texto": "Arquivado"}]

ANTIGOS = {
    "deputados.json": {"fonte": comum.DEPUTADOS_URL, "host": None, "legislatura": "2023-2027", "deputados": [
        {"id": "10", "nome": "Alex Brasil", "nomeCivil": "Alexander Brasil Alves Pereira", "nomeFonte": "Alexander Brasil Alves Pereira", "foto": None,
         "email": "alex@alesc.sc.gov.br", "titular": True, "partido": "PL", "fonte": comum.DEPUTADOS_URL},
        {"id": "11", "nome": "Altair Silva", "nomeCivil": "Altair Silva", "nomeFonte": "Altair Silva", "foto": None, "email": None, "titular": True, "partido": None,
         "fonte": comum.DEPUTADOS_URL}]},
    "presenca.json": {"coletadoEm": "2026-11-03", "fonte": comum.SESSOES_URL, "itens": [
        {"idDeputado": "10", "periodo": "2026-09", "presente": 1, "ausente": 1, "licenca": 0, "totalSessoes": 2, "fonte": comum.SESSOES_URL},
        {"idDeputado": "11", "periodo": "2026-09", "presente": 1, "ausente": 0, "licenca": 1, "totalSessoes": 2, "fonte": comum.SESSOES_URL},
        {"idDeputado": "10", "periodo": "2026-10", "presente": 1, "ausente": 0, "licenca": 0, "totalSessoes": 1, "fonte": comum.SESSOES_URL}],
        "sessoes": {"s1": {"data": "2026-09-01", "titulo": "Sessão s1", "presencas": {"Alex Brasil": "Presente", "Altair Silva": "Ausência justificada"}},
                    "s2": {"data": "2026-09-02", "titulo": "Sessão s2", "presencas": {"Alex Brasil": "Ausente", "Altair Silva": "Presente"}},
                    "s3": {"data": "2026-10-01", "titulo": "Sessão s3", "presencas": {"Alex Brasil": "Presente"}},
                    "s4": {"data": "2026-10-02", "titulo": "Sessão s4", "presencas": {}}}},
    "materias_2026.json": {"coletadoEm": "2026-11-03", "completaEm": "2026-11-01", "fonte": comum.PROPOSICOES_URL, "vistas": {"PL-1-2026": "2026-11-02"}, "materias": {
        "PL-1-2026": materia("A1", 1, idsAutores=["10"], idsDeputados=["10"], movimentos=MOVIMENTOS),
        "PL-2-2026": materia("A2", 2, idsAutores=["10", "11"], idsDeputados=["10", "11"])}},
    "materias_2025.json": {"coletadoEm": "2026-11-03", "completaEm": None, "fonte": comum.PROPOSICOES_URL, "vistas": {}, "materias": {
        "PL-9-2024": {**materia("Z9", 9, idsAutores=["10"], idsDeputados=["10"]), "ano": 2024}}},
    "governo_2026.json": {"coletadoEm": "2026-11-03", "fonte": comum.PROPOSICOES_URL, "materias": {"MSG-3-2026": {**materia("G3", 3), "tipo": "MSG", "tipoDescricao": "MSG"}}},
    "remuneracao_2026.json": {"coletadoEm": "2026-11-03", "fonte": comum.DEPUTADOS_URL, "itens": [
        {"idDeputado": "10", "mes": 9, "bruto": 34774.64, "liquido": 23387.07, "componentes": {"Subsídio": 34774.64, "Previdência": -988.07},
         "fonte": f"{comum.DEPUTADOS_URL}?ano=2026&mes=9"},
        {"idDeputado": "11", "mes": 9, "bruto": 34774.64, "liquido": None, "componentes": {}, "fonte": f"{comum.DEPUTADOS_URL}?ano=2026&mes=9"}]},
    "verbas_2026.json": {"coletadoEm": "2026-11-03", "fonte": comum.GABINETES_PAGINA, "itens": [verba(), verba(), verba(mes=7, data="2026-07-01", fornecedor="LOJA X", trecho="A-B")]},
    "verbas_2023.json": {"coletadoEm": "2024-01-02", "fonte": comum.GABINETES_PAGINA, "itens": []},
    "diarias_2026.json": {"coletadoEm": "2026-11-03", "fonte": comum.DIARIAS_PAGINA, "itens": [diaria(), diaria(idDeputado="10", fonte=comum.DIARIAS_PAGINA)]},
    "gabinete.json": {"coletadoEm": "2026-11-03", "fonte": comum.SERVIDORES_URL, "itens": [
        {"idDeputado": "10", "matricula": "902", "nome": "Zé", "simbolo": None}, {"idDeputado": "10", "matricula": "900", "nome": "Maria", "simbolo": "CC-1"},
        {"idDeputado": "11", "matricula": "901", "nome": "João", "simbolo": "CC-2"}]},
    "orgao_2026.json": {"coletadoEm": "2026-11-03", "fonte": f"{comum.CONTRATOS_URL}?ano_vigencia=2026", "itens": {
        ctr("contrato", "77"): orgao("contrato", "77"),
        ctr("ata_registro", "78"): orgao("ata_registro", "78", fornecedor=None, nomeChave="", cnpj=None, arquivos=[], modalidade=None, valor=None)}},
    "regras_ressarcimento.json": {"url": f"{comum.LEIS}/ato-normativo/legislativo/2", "ano": 2023, "titulo": "Ato da Mesa 5/2023", "fonte": f"{comum.REGRAS_URL}#gabinetes-parlamentares",
                                  "documentos": [
        {"titulo": "Ato da Mesa 12/2019", "ementa": "Dispõe sobre as cotas de custeio", "url": f"{comum.LEIS}/ato-normativo/legislativo/1", "ano": 2019},
        {"titulo": "Ato da Mesa 5/2023", "ementa": "Regulamenta a cota do gabinete", "url": f"{comum.LEIS}/ato-normativo/legislativo/2", "ano": 2023},
        {"titulo": "Ato sem relação", "ementa": None, "url": f"{comum.LEIS}/ato-normativo/legislativo/3", "ano": None}]},
}


def gravar_antigos(dados):
    pasta = dados / "estaduais" / "SC"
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
    pasta = tmp_path / "volta" / "estaduais" / "SC"
    assert sorted(a.name for a in pasta.iterdir()) == sorted(ANTIGOS)
    for nome, conteudo in ANTIGOS.items():
        assert json.loads((pasta / nome).read_text(encoding="utf-8")) == conteudo, nome


def test_migrar_grava_as_entidades_no_formato_novo(tmp_path):
    gravar_antigos(tmp_path / "dados")
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, migrar_todos(tmp_path / "dados"))
    assert [r["nome"] for r in comum.por_ordem(armazem.ler(comum.CHAVE, "parlamentar"))] == ["Alex Brasil", "Altair Silva"]
    assert {d["tipo"] for d in armazem.ler(comum.CHAVE, "despesa", 2026)} == {"remuneracao", "verba", "diaria"}
    verbas = [d for d in armazem.ler(comum.CHAVE, "despesa", 2026) if d["tipo"] == "verba"]
    assert len(verbas) == 3 and len({d["id_fonte"] for d in verbas}) == 3
    assert {p["id_fonte"] for p in armazem.ler(comum.CHAVE, "proposicao", 2026)} == {"deputado|PL-1-2026", "deputado|PL-2-2026", "governo|MSG-3-2026"}
    assert [t["descricao"] for t in comum.por_ordem(armazem.ler(comum.CHAVE, "tramitacao", 2026))] == ["Lido no Expediente", "Lido no Expediente", "Arquivado"]
    assert len({t["id_fonte"] for t in armazem.ler(comum.CHAVE, "tramitacao", 2026)}) == 3
    assert {c["tipo"] for c in armazem.ler(comum.CHAVE, "contrato", 2026)} == {"contrato", "ata"}
    servidor = next(r for r in armazem.ler(comum.CHAVE, "servidor") if r["id_fonte"] == "900")
    assert servidor["gabinete_de"] == "10" and servidor["detalhes"]["simbolo"] == "CC-1"
    assert len(list(armazem.ler(comum.CHAVE, "sessao"))) == 4 and len(list(armazem.ler(comum.CHAVE, "norma"))) == 3


def test_legado_descobre_os_modulos_do_pacote():
    nomes = {m.__name__ for m in legado.modulos_legado() if m.__name__.startswith("coleta.estaduais.sc.")}
    assert nomes == {"coleta.estaduais.sc.legado_legislativo", "coleta.estaduais.sc.legado_gastos"}
    assert legado_gastos.ARQUIVOS and legado_legislativo.ARQUIVOS
