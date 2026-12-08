import json

from coleta import legado
from coleta.estaduais.pr import comum
from coleta.estaduais.pr import legado_gastos as ponte
from nucleo import ids, normalizar
from nucleo.armazem import Armazem

CNPJ = "23324543000160"


def diaria(protocolo, data, mes=None, **extra):
    item = {"idDeputado": "ana-julia", "data": data, "dataRetorno": data, "destino": "Brasília", "motivo": "Evento", "valor": 521.1, "quantidade": "0,5",
            "protocolo": protocolo, "fonte": comum.DIARIAS_PAGINA, **extra}
    if mes:
        item["mes"] = mes
    return item


def orgao(tipo, id_fonte, fornecedor, cnpj, valor, fonte, **extra):
    return {"tipo": tipo, "idFonte": id_fonte, "numero": "001/2026" if tipo == "contrato" else None, "protocolo": "1-1.2026", "fornecedor": fornecedor,
            "nomeChave": normalizar.nome_chave(fornecedor), "cnpj": cnpj, "objeto": "Serviço", "diretoria": "Administrativa", "modalidade": "Pregão",
            "numeroModalidade": "003/2026", "situacao": "Vigente", "inicio": "2026-10-01", "fim": None, "valor": valor,
            "arquivos": [{"nome": "Contrato.pdf", "url": "https://x/c.pdf"}, {"nome": None, "url": "https://x/d.pdf"}], "fonte": fonte, **extra}


def com_id(item):
    return ids.gerar_id("ctr", f"{comum.FONTE_ID}_{item['tipo']}", item["idFonte"]), item


O1 = orgao("contrato", 335, "ACME LTDA", None, 2438998.8, comum.CONTRATOS_URL)
O2 = orgao("ata_registro", 12, "BETA SA", CNPJ, None, comum.ORGAO_PAGINAS["ata_registro"])
O3 = orgao("ata_adesao", "A-1", "GAMA", None, 10.0, comum.ORGAO_PAGINAS["ata_adesao"], numero=None)

ANTIGO = {
    "diarias_2026.json": {"coletadoEm": "2026-11-09", "fonte": comum.DIARIAS_PAGINA,
                          "itens": [diaria("1-1.2026", "2026-02-03", 2), diaria("2-1.2026", "2026-02-03", 2), diaria("2-1.2026", "2026-02-03", 2, valor=None, quantidade=None),
                                    diaria(None, None, 3, destino=None, motivo=None)]},
    "diarias_2023.json": {"coletadoEm": "2024-01-10", "fonte": comum.DIARIAS_PAGINA, "itens": [diaria("9-1.2023", "2023-05-01")]},
    "remuneracao_2026.json": {"coletadoEm": "2026-11-09", "fonte": comum.REMUNERACAO_PAGINA, "ultimoMesLidoEm": {"mes": 10, "dia": "2026-11-06"},
                              "itens": [{"idDeputado": "ana-julia", "mes": 9, "bruto": 33458.51, "liquido": 24442.53, "componentes": {"Subsídio Deputado": 33448.48},
                                         "fonte": comum.REMUNERACAO_PAGINA},
                                        {"idDeputado": "goura", "mes": 9, "bruto": None, "liquido": None, "componentes": {}, "fonte": comum.REMUNERACAO_PAGINA}]},
    "gabinete.json": {"coletadoEm": "2026-11-09", "fonte": comum.GABINETE_PAGINA,
                      "itens": [{"idDeputado": "ana-julia", "matricula": "1", "nome": "FULANO", "simbolo": "ANL1 - 7"},
                                {"idDeputado": "ana-julia", "matricula": "2", "nome": "BELTRANO", "simbolo": None}]},
    "orgao_2026.json": {"coletadoEm": "2026-11-08", "fonte": comum.CONTRATOS_URL, "itens": dict(map(com_id, [O1, O2, O3]))},
    "orgao_2025.json": {"coletadoEm": "2026-10-01", "fonte": comum.CONTRATOS_URL, "itens": {}},
    "regras_ressarcimento.json": {"ano": 2025, "fonte": comum.RESSARCIMENTO_REGRAS_PAGINA, "url": "https://x/Resolu%C3%A7%C3%A3o%2006_2025.pdf"},
}


def gravar_antigo(dados, antigo=ANTIGO):
    for nome, conteudo in antigo.items():
        arquivo = dados / "estaduais" / "PR" / nome
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def ler(raiz, nome):
    return json.loads((raiz / "estaduais" / "PR" / nome).read_text(encoding="utf-8"))


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo)
    assert Armazem(tmp_path / "base").gravar(comum.CHAVE, list(ponte.migrar(antigo))) > 0
    novo = tmp_path / "novo"
    ponte.exportar(tmp_path / "base", novo)
    for nome, conteudo in ANTIGO.items():
        assert ler(novo, nome) == conteudo, nome
    assert sorted(p.name for p in (novo / "estaduais" / "PR").iterdir()) == sorted(ANTIGO)


def test_migrar_guarda_o_dia_de_cada_arquivo_e_o_tipo_antigo_do_contrato(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo)
    base = Armazem(tmp_path / "base")
    base.gravar(comum.CHAVE, list(ponte.migrar(antigo)))
    marcas = {(r["arquivo"], r.get("ano")): r for r in base.ler(comum.CHAVE, "coleta_arquivo")}
    assert marcas[("remuneracao", 2026)]["detalhes"]["ultimoMesLidoEm"] == {"mes": 10, "dia": "2026-11-06"}
    assert marcas[("diarias", 2023)]["coletado_em"] == "2024-01-10" and ("gabinete", None) in marcas and ("orgao", 2025) in marcas
    assert sorted((r["tipo"], r["detalhes"]["tipo"]) for r in base.ler(comum.CHAVE, "contrato", 2026)) == [
        ("ata", "ata_adesao"), ("ata", "ata_registro"), ("contrato", "contrato")]
    assert sorted(d["tipo"] for d in base.ler(comum.CHAVE, "despesa", 2026)) == ["diaria"] * 4 + ["remuneracao"] * 2


def test_migrar_sem_arquivos_nao_gera_nada(tmp_path):
    assert list(ponte.migrar(tmp_path)) == []


def test_o_modulo_entra_na_migracao_geral(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo)
    assert any(m.__name__ == ponte.__name__ for m in legado.modulos_legado())
    legado.migrar_tudo(antigo, Armazem(tmp_path / "base"))
    assert len(list(Armazem(tmp_path / "base").ler(comum.CHAVE, "servidor"))) == 2
