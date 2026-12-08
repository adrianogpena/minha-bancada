import json

from coleta import legado
from coleta.estaduais.ba import legado_gastos as ponte
from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.armazem import Armazem

VERBA = "https://www.al.ba.gov.br/transparencia/verbas-idenizatorias"
CONTRATOS = "https://www.al.ba.gov.br/transparencia/contratos-convenios"
REGRAS = "https://www.al.ba.gov.br/transparencia/verbas-regula"


def contrato(id_fonte, numero, fornecedor, inicio, valor, **extra):
    return {"tipo": "contrato", "idFonte": id_fonte, "numero": numero, "fornecedor": fornecedor, "nomeChave": normalizar.nome_chave(fornecedor), "cnpj": None,
            "objeto": None, "inicio": inicio, "fim": None, "valor": valor, "arquivos": extra.pop("arquivos", []), "fonte": f"{CONTRATOS}/detalhar/{id_fonte}",
            "modalidade": extra.pop("modalidade", None), "situacao": extra.pop("situacao", None)}


def item(pid, mes, categoria, valor, processo, nf):
    return {"idDeputado": pid, "mes": mes, "categoria": categoria, "fornecedor": None, "cnpj": None, "valor": valor, "processo": processo, "notaFiscal": nf,
            "fonte": f"{VERBA}?ano=2026&deputado={pid}" + (f"&mes={mes}" if mes else "")}


c1 = contrato("1100", "037/2026", "LUCAS LAVANDERIA ME", "2026-11-01", 37859.49, modalidade="Pregão Eletrônico", situacao="Ativo",
              arquivos=[{"url": "https://www.al.ba.gov.br/fserver/a.pdf", "nome": "Anexo", "data": None}])
c2 = contrato("1200", "002/2024", "OUTRA EMPRESA", "2024-03-05", None)

ANTIGO = {
    "verbas_2026.json": {"coletadoEm": "2026-12-04", "fonte": f"{VERBA}?ano=2026",
                         "itens": [item("910629", 8, "Consultorias", 10500.0, "215437", "63"), item("921263", None, None, None, None, None),
                                   item("910629", 8, "Consultorias", 10500.0, "215437", "63")]},
    "verbas_2024.json": {"coletadoEm": "2025-01-10", "fonte": f"{VERBA}?ano=2024", "itens": []},
    "orgao_2026.json": {"coletadoEm": "2026-12-04", "fonte": CONTRATOS, "itens": {ids_.gerar_id("ctr", "alba_ba_contrato", "1100"): c1}},
    "orgao_2024.json": {"coletadoEm": "2024-12-30", "fonte": CONTRATOS, "itens": {ids_.gerar_id("ctr", "alba_ba_contrato", "1200"): c2}},
    "regras_ressarcimento.json": {"url": "https://www.al.ba.gov.br/fserver/b.pdf", "ano": 2023, "titulo": "2023 - VERBAS", "fonte": REGRAS,
                                  "documentos": [{"titulo": "2023 - VERBAS", "url": "https://www.al.ba.gov.br/fserver/b.pdf", "ano": 2023, "atualizadoEm": None},
                                                 {"titulo": "2020 - ATO", "url": "https://www.al.ba.gov.br/fserver/c.pdf", "ano": 2020, "atualizadoEm": None}]},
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
    assert {e: len(v) for e, v in por_entidade.items()} == {"despesa": 3, "coleta_arquivo": 4, "contrato": 2, "regra_ressarcimento": 1}
    assert len({r.id_fonte for r in por_entidade["despesa"]}) == 3
    assert [r.id_fonte for r in por_entidade["contrato"]] == ["1200", "1100"]


def test_exportar_vazio_nao_cria_arquivos(tmp_path):
    ponte.exportar(tmp_path / "base", tmp_path / "novo")
    assert not (tmp_path / "novo").exists()


def test_legado_junta_o_modulo_da_ba():
    assert ponte in legado.modulos_legado() and ponte.ARQUIVOS[0] == "estaduais/BA/verbas_[0-9]*.json"
