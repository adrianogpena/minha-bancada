import json

from coleta import legado
from coleta.estaduais.ce import comum
from coleta.estaduais.ce import legado_gastos as ponte
from nucleo import ids, normalizar
from nucleo.armazem import Armazem

CNPJ = "47866934000174"


def verba(mes, valor, **extra):
    return {"idDeputado": "agenor-neto", "mes": mes, "categoria": "ALIMENTACAO", "fornecedor": "TICKET SERVICOS S/A", "cnpj": CNPJ, "valor": valor, "empenho": "2026NE1",
            "descricao": "ALIMENTACAO", "fonte": f"{comum.VDP_PAGINA}?mes={mes}&ano=2026", **extra}


def diaria(data, **extra):
    return {"idDeputado": "dra-silvana", "data": data, "destino": None, "motivo": "DIARIA PARA BRASILIA", "valor": 360.0, "empenho": "2026NE9",
            "fonte": f"{comum.DIARIAS_PAGINA}?ano=2026", **extra}


def orgao(tipo, id_fonte, fornecedor, cnpj, valor, **extra):
    return {"tipo": tipo, "idFonte": id_fonte, "numero": f"{id_fonte}/2026", "fornecedor": fornecedor, "nomeChave": normalizar.nome_chave(fornecedor), "cnpj": cnpj,
            "objeto": "Servico", "inicio": "2026-02-01", "fim": None, "valor": valor, "arquivos": [], "fonte": comum.CONTRATOS_PAGINA, "especie": "CONTRATO",
            "aditivos": 2, **extra}


def com_id(item):
    return ids.gerar_id("ctr", f"{comum.FONTE_ID}_{item['tipo']}", item["idFonte"]), item


ANTIGO = {
    "verbas_2026.json": {"coletadoEm": "2026-12-06", "fonte": comum.VDP_PAGINA,
                         "itens": [verba(1, 10.0), verba(1, 10.0), verba(2, None, empenho=None, descricao=None, fornecedor=None, cnpj=None, categoria=None)]},
    "verbas_2023.json": {"coletadoEm": "2024-01-10", "fonte": comum.VDP_PAGINA, "itens": [verba(5, 3.5, fonte=f"{comum.VDP_PAGINA}?mes=5&ano=2023")]},
    "remuneracao_2026.json": {"coletadoEm": "2026-12-06", "fonte": comum.PESSOAL_PAGINA,
                              "itens": [{"idDeputado": "agenor-neto", "mes": 9, "bruto": 39993.14, "liquido": 30621.93, "componentes": {"descontosLegais": 9371.21},
                                         "fonte": f"{comum.PESSOAL_PAGINA}?mes=09&ano=2026"},
                                        {"idDeputado": "dra-silvana", "mes": 9, "bruto": None, "liquido": None, "componentes": {},
                                         "fonte": f"{comum.PESSOAL_PAGINA}?mes=09&ano=2026"}]},
    "diarias_2026.json": {"coletadoEm": "2026-12-06", "fonte": comum.DIARIAS_PAGINA,
                          "itens": [diaria("2026-10-19"), diaria("2026-10-19"), diaria(None, valor=None, motivo=None, empenho=None)]},
    "gabinete.json": {"coletadoEm": "2026-11-03", "ano": 2026, "mes": 9, "fonte": f"{comum.PESSOAL_PAGINA}?mes=09&ano=2026",
                      "itens": [{"idDeputado": "agenor-neto", "matricula": "20", "nome": "MARIA SOUZA", "simbolo": "DNS-1", "cargo": "CHEFE"},
                                {"idDeputado": "dra-silvana", "matricula": "10", "nome": "JOAO LIMA", "simbolo": "ASSESSOR", "cargo": "ASSESSOR"}]},
    "orgao_2026.json": {"coletadoEm": "2026-12-06", "fonte": comum.CONTRATOS_PAGINA,
                        "itens": dict(map(com_id, [orgao("contrato", "7", "EMPRESA X LTDA", CNPJ, 1000.5),
                                                   orgao("ata_registro", "8", "BETA SA", None, None, especie="ATA DE REGISTRO DE PRECOS", aditivos=0)]))},
    "orgao_2025.json": {"coletadoEm": "2026-10-01", "fonte": comum.CONTRATOS_PAGINA, "itens": {}},
    "regras_ressarcimento.json": {"url": "/atos/343.pdf", "ano": 2024, "titulo": "Ato Normativo 343/2024", "fonte": comum.VDP_PAGINA,
                                  "documentos": [{"titulo": "Ato Normativo 343/2024", "url": "/atos/343.pdf", "ano": 2024, "vigente": True},
                                                 {"titulo": "Ato sem ano", "url": "/atos/400.pdf", "ano": None, "vigente": False}]},
}


def gravar_antigo(dados, antigo=ANTIGO):
    for nome, conteudo in antigo.items():
        arquivo = dados / "estaduais" / "CE" / nome
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def ler(raiz, nome):
    return json.loads((raiz / "estaduais" / "CE" / nome).read_text(encoding="utf-8"))


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo)
    assert Armazem(tmp_path / "base").gravar(comum.CHAVE, list(ponte.migrar(antigo))) > 0
    novo = tmp_path / "novo"
    ponte.exportar(tmp_path / "base", novo)
    for nome, conteudo in ANTIGO.items():
        assert ler(novo, nome) == conteudo, nome
    assert sorted(p.name for p in (novo / "estaduais" / "CE").iterdir()) == sorted(ANTIGO)


def test_migrar_guarda_o_dia_de_cada_arquivo_e_o_tipo_antigo_do_contrato(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo)
    base = Armazem(tmp_path / "base")
    base.gravar(comum.CHAVE, list(ponte.migrar(antigo)))
    marcas = {(r["arquivo"], r.get("ano")): r for r in base.ler(comum.CHAVE, "coleta_arquivo")}
    assert marcas[("verbas", 2023)]["coletado_em"] == "2024-01-10" and ("orgao", 2025) in marcas and ("diarias", 2026) in marcas
    assert marcas[("gabinete", None)]["detalhes"] == {"ano": 2026, "mes": 9}
    assert sorted((r["tipo"], r["detalhes"]["tipo"]) for r in base.ler(comum.CHAVE, "contrato", 2026)) == [("ata", "ata_registro"), ("contrato", "contrato")]
    assert sorted(d["tipo"] for d in base.ler(comum.CHAVE, "despesa", 2026)) == ["diaria"] * 3 + ["remuneracao"] * 2 + ["verba"] * 3


def test_migrar_sem_arquivos_nao_gera_nada(tmp_path):
    assert list(ponte.migrar(tmp_path)) == []


def test_o_modulo_entra_na_migracao_geral(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo)
    assert any(m.__name__ == ponte.__name__ for m in legado.modulos_legado())
    legado.migrar_tudo(antigo, Armazem(tmp_path / "base"))
    assert len(list(Armazem(tmp_path / "base").ler(comum.CHAVE, "servidor"))) == 2
