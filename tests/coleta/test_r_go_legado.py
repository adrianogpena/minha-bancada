import json

from coleta import legado
from coleta.estaduais.go import comum, gastos, legado_gastos, legado_legislativo
from nucleo import ids as ids_
from nucleo.armazem import Armazem

TRANSP = comum.TRANSP


def deputado(id_, nome, **extra):
    return {"id": id_, "nome": nome, "nomeCivil": f"{nome} Civil", "foto": None, "email": None, "titular": True, "partido": "MDB", "fonte": comum.PERFIL_URL.format(id=id_), **extra}


def verba(mes):
    return {"idDeputado": "117", "mes": mes, "categoria": comum.CATEGORIA_VERBA, "fornecedor": None, "cnpj": None, "valor": 10.0, "apresentado": 12.0,
            "fonte": comum.VERBA_FONTE.format(id="117", ano=2026, mes=mes)}


CONTRATO = {"id": 5, "numero": "1/2026", "nome_favorecido": "Empresa X Ltda", "cpf_cnpj": "11222333000181", "descricao": "Objeto", "data_inicio": "2026-02-01",
            "data_fim": "2027-02-01", "valor_empenhado": "100,00", "aditivo": [], "url": "http://c.pdf"}
ATA = {"id": 7, "numero": "2", "ano": 2026, "mes": 4, "fornecedor": {"nome": "Y"}, "objeto": "Ata", "carona": False, "url_ata": "http://a.pdf"}


def antigos():
    itens = gastos.itens_contratos([CONTRATO]) | gastos.itens_atas([ATA])
    return {
        "deputados.json": {"fonte": comum.LISTA_URL, "host": None, "legislatura": comum.LEGISLATURA, "deputados": [deputado("117", "Charles Bento"), deputado("808", "Alessandro")]},
        "votacoes.json": {"fonte": f"{comum.VOTACOES_PAGINA}?tipo=detalhes", "votacoes": {"9": {
            "data": "2025-05-29", "idMateria": "9", "aprovada": True, "resultado": "APROVADO", "sim": 2, "nao": 0, "abstencoes": 0,
            "votos": [["117", "Sim"], ["808", "Sim"]], "fonte": comum.VOTACOES_PAGINA}}},
        "materias_votadas.json": {},
        "materias_2023.json": {"coletadoEm": "2026-10-22", "fonte": f"{comum.REQUERIMENTOS_PAGINA}?ano=2023", "materias": {}},
        "verbas_2026.json": {"coletadoEm": "2026-10-22", "fonte": comum.VERBA_PAGINA, "itens": [verba(1), verba(2)]},
        "orgao_2026.json": {"coletadoEm": "2026-10-22", "fonte": comum.ORGAO_PAGINA, "itens": itens},
        "regras_ressarcimento.json": {"url": "http://r1", "ano": 2015, "titulo": "Resolução", "fonte": comum.LEGISLACOES_API, "documentos": []},
    }


def gravar_antigos(dados, conteudo):
    pasta = dados / "estaduais" / "GO"
    pasta.mkdir(parents=True)
    for nome, c in conteudo.items():
        (pasta / nome).write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")


def migrar_todos(dados):
    return [r for modulo in (legado_legislativo, legado_gastos) for r in modulo.migrar(dados)]


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    conteudo = antigos()
    gravar_antigos(tmp_path / "dados", conteudo)
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, migrar_todos(tmp_path / "dados"))
    for modulo in (legado_legislativo, legado_gastos):
        modulo.exportar(tmp_path / "base", tmp_path / "saida")
    saida = tmp_path / "saida" / "estaduais" / "GO"
    for nome, esperado in conteudo.items():
        assert json.loads((saida / nome).read_text(encoding="utf-8")) == esperado, nome
    assert sorted(p.name for p in saida.iterdir()) == sorted(conteudo)


def test_migrar_grava_entidades_e_ids(tmp_path):
    gravar_antigos(tmp_path / "dados", antigos())
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, migrar_todos(tmp_path / "dados"))
    assert sorted(r["id_fonte"] for r in armazem.ler(comum.CHAVE, "parlamentar")) == ["117", "808"]
    assert len(list(armazem.ler(comum.CHAVE, "voto"))) == 2
    assert len(list(armazem.ler(comum.CHAVE, "despesa", 2026))) == 2
    ids = {ids_.gerar_id("ctr", f"{comum.FONTE_ID}_contrato", "5"), ids_.gerar_id("ctr", f"{comum.FONTE_ID}_ata_registro", "7")}
    assert set(antigos()["orgao_2026.json"]["itens"]) == ids


def test_migrar_sem_arquivos_nao_grava_nada_e_exportar_base_vazia_nao_escreve(tmp_path):
    assert migrar_todos(tmp_path / "dados") == []
    for modulo in (legado_legislativo, legado_gastos):
        modulo.exportar(tmp_path / "base", tmp_path / "saida")
    assert not (tmp_path / "saida").exists()


def test_o_legado_descobre_os_dois_modulos_e_os_globs_cobrem_os_arquivos(tmp_path):
    modulos = {m.__name__ for m in legado.modulos_legado()}
    assert {legado_legislativo.__name__, legado_gastos.__name__} <= modulos
    gravar_antigos(tmp_path / "dados", antigos())
    cobertos = {p.relative_to(tmp_path / "dados").as_posix() for modulo in (legado_legislativo, legado_gastos) for g in modulo.ARQUIVOS
                for p in (tmp_path / "dados").glob(g)}
    assert cobertos == {f"estaduais/GO/{nome}" for nome in antigos()}
