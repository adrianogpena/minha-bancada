import json

from coleta import legado
from coleta.estaduais.rj import comum
from coleta.estaduais.rj import legado_gastos as ponte
from nucleo import ids, normalizar
from nucleo.armazem import Armazem

URL_PDF = f"{comum.TRANSPARENCIA}/download-spic?file=x"
CNPJ = "10479861000158"


def contrato(tipo, id_fonte, numero, fornecedor, valor, fonte, **extra):
    return {"tipo": tipo, "idFonte": id_fonte, "numero": numero, "fornecedor": fornecedor, "nomeChave": normalizar.nome_chave(fornecedor),
            "cnpj": CNPJ if fornecedor else None, "objeto": "OBJETO", "inicio": None, "fim": None, "valor": valor,
            "arquivos": [{"url": URL_PDF, "nome": "PDF", "data": None}], "fonte": fonte, **extra}


def emenda(deputado, numero, valor, **extra):
    return {"idDeputado": deputado, "ano": 2026, "numero": numero, "objeto": "Obra", "orgao": "SEOBRAS", "beneficiario": None, "municipio": "Niterói",
            "valor": valor, "empenhado": None, "pago": None, "fonte": comum.EMENDAS_URL, **extra}


c1 = contrato("contrato", f"01/2026|{CNPJ}", "01/2026", "SERV-RIO SERVICOS LTDA", 1000.5, comum.CONTRATOS_URL, modalidade="Pregão Presencial", situacao="Em Vigor")
c2 = contrato("contrato", "relatorio-2024", None, None, None, comum.CONTRATOS_URL)
a1 = contrato("ata_registro", "05/2023", "05/2023", None, None, comum.ATAS_REGISTRO_URL)


def chave(tipo, id_fonte):
    return ids.gerar_id("ctr", f"alerj_rj_{tipo}", id_fonte)


ANTIGO = {
    "emendas_2026.json": {"coletadoEm": "2026-11-02", "fonte": comum.EMENDAS_URL,
                          "itens": [emenda("1", "1", 1000.0), emenda("2", "2", None), emenda("1", "1", 1000.0)]},
    "emendas_2023.json": {"coletadoEm": "2024-01-10", "fonte": comum.EMENDAS_URL, "itens": []},
    "orgao_2026.json": {"coletadoEm": "2026-11-02", "fonte": comum.CONTRATOS_URL, "relatorioLido": True,
                        "itens": {chave("contrato", c1["idFonte"]): c1, chave("ata_registro", a1["idFonte"]): a1}},
    "orgao_2024.json": {"coletadoEm": "2026-10-01", "fonte": comum.CONTRATOS_URL, "itens": {chave("contrato", c2["idFonte"]): c2}},
    "orgao_2022.json": {"coletadoEm": "2023-01-10", "fonte": comum.CONTRATOS_URL, "relatorioLido": True, "itens": {}},
}


def gravar_antigo(dados):
    for nome, conteudo in ANTIGO.items():
        arquivo = dados / "estaduais" / "RJ" / nome
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def ler(raiz, nome):
    return json.loads((raiz / "estaduais" / "RJ" / nome).read_text(encoding="utf-8"))


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo)
    assert Armazem(tmp_path / "base").gravar("estaduais-rj", list(ponte.migrar(antigo))) > 0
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
    assert {e: len(v) for e, v in por_entidade.items()} == {"emenda": 3, "contrato": 3, "coleta_arquivo": 7}
    assert len({r.id_fonte for r in por_entidade["emenda"]}) == 3
    assert sorted(r.tipo for r in por_entidade["contrato"]) == ["ata", "contrato", "contrato"]
    assert {r.fonte_id for r in por_entidade["contrato"] if r.tipo == "ata"} == {comum.F_ATAS_REGISTRO}


def test_exportar_vazio_nao_cria_arquivos(tmp_path):
    ponte.exportar(tmp_path / "base", tmp_path / "novo")
    assert not (tmp_path / "novo").exists()


def test_legado_junta_o_modulo_de_gastos_do_rj():
    assert ponte in legado.modulos_legado() and ponte.ARQUIVOS == ["estaduais/RJ/emendas_[0-9]*.json", "estaduais/RJ/orgao_[0-9]*.json"]
