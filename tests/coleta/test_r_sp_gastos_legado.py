import json

from coleta import legado
from coleta.estaduais.sp import comum, gastos, legado_gastos, legado_legislativo
from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.armazem import Armazem

H1, H2 = "a" * 32, "b" * 32


def ctr(tipo, hash_):
    return ids_.gerar_id("ctr", f"{comum.FONTE_ID}_{tipo}", hash_)


def verba(**extra):
    return {"idDeputado": "300607", "mes": 1, "categoria": "A - COMBUSTÍVEIS E LUBRIFICANTES", "fornecedor": "AUTO POSTO JARDIM ITALIA LTDA", "cnpj": "04079097000120",
            "valor": 148.01, "fonte": comum.DESPESAS_PAGINA, **extra}


def folha(mes, **extra):
    return {"idDeputado": "300607", "mes": mes, "bruto": 34774.64, "liquido": 25774.64, "componentes": {"Tributos": 9000.0},
            "fonte": comum.FOLHA.format(ano=2026, mes=mes), **extra}


def orgao(tipo, hash_, **extra):
    return {"tipo": tipo, "idFonte": hash_, "numero": "144/2026", "fornecedor": "MADARP LTDA.", "nomeChave": normalizar.nome_chave("MADARP LTDA."), "cnpj": "54456948000185",
            "objeto": "Locação de contêineres", "inicio": "2026-08-17", "fim": "2027-06-30", "valor": 67200.0,
            "arquivos": [{"url": "https://www.al.sp.gov.br/repositorio/contratos/144-2026%20Contrato.pdf", "nome": "Contrato (PDF)", "data": None}],
            "fonte": comum.DETALHE_CONTRATO.format(hash=hash_), "processo": "144/2026", "modalidade": "Pregão", "assinatura": "2026-08-14", "empenho": "2026NE00712",
            "encerrado": False, "aditamentos": 1, **extra}


ANTIGOS = {
    "verbas_2025.json": {"coletadoEm": "2026-12-05", "fonte": comum.DESPESAS_PAGINA, "itens": []},
    "verbas_2026.json": {"coletadoEm": "2026-12-05", "fonte": comum.DESPESAS_PAGINA,
                         "itens": [verba(), verba(), verba(mes=2, fornecedor=None, cnpj=None, valor=None, categoria=None)]},
    "remuneracao_2026.json": {"coletadoEm": "2026-12-05", "fonte": comum.FOLHA_INDICE, "itens": [folha(7), folha(8)]},
    "orgao_2026.json": {"coletadoEm": "2026-12-05", "fonte": comum.CONTRATOS_PAGINA, "lidos": {H1: "2026-11-02", H2: "2026-12-05"},
                        "itens": {ctr("contrato", H1): orgao("contrato", H1),
                                  ctr("ata_registro", H2): orgao("ata_registro", H2, fornecedor=None, nomeChave="", cnpj=None, valor=None, inicio=None, fim=None,
                                                                 assinatura=None, empenho=None, encerrado=True, aditamentos=0, arquivos=[])}},
    "regras_ressarcimento.json": {"ano": 2002, "fonte": comum.DESPESAS_PAGINA, "documentos": [
        {"ano": 2002, "titulo": "Ato 1/2002", "url": "https://www.al.sp.gov.br/norma/?id=234"}, {"ano": None, "titulo": "Resolução", "url": "https://www.al.sp.gov.br/norma/?id=9"}]},
}


def gravar_antigos(dados):
    pasta = dados / "estaduais" / "SP"
    pasta.mkdir(parents=True)
    for nome, conteudo in ANTIGOS.items():
        (pasta / nome).write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    gravar_antigos(tmp_path / "dados")
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, list(legado_gastos.migrar(tmp_path / "dados")))
    legado_gastos.exportar(tmp_path / "base", tmp_path / "volta")
    pasta = tmp_path / "volta" / "estaduais" / "SP"
    assert sorted(a.name for a in pasta.iterdir()) == sorted(ANTIGOS)
    for nome, conteudo in ANTIGOS.items():
        assert json.loads((pasta / nome).read_text(encoding="utf-8")) == conteudo, nome


def test_migrar_grava_as_entidades_no_formato_novo(tmp_path):
    gravar_antigos(tmp_path / "dados")
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, list(legado_gastos.migrar(tmp_path / "dados")))
    despesas = list(armazem.ler(comum.CHAVE, "despesa", 2026))
    assert {d["tipo"] for d in despesas} == {"verba", "remuneracao"} and len({d["id_fonte"] for d in despesas}) == len(despesas) == 5
    repetida = [d for d in despesas if d["tipo"] == "verba" and d["id_fonte"].endswith("#2")]
    assert len(repetida) == 1 and repetida[0]["documento"] == "04079097000120" and repetida[0]["fonte_id"] == gastos.F_VERBA
    remuneracao = next(d for d in despesas if d["tipo"] == "remuneracao" and d["mes"] == 8)
    assert remuneracao["id_fonte"] == "2026-08|300607" and remuneracao["valor"] == 34774.64 and remuneracao["detalhes"]["componentes"] == {"Tributos": 9000.0}
    contratos = {c["id_fonte"]: c for c in armazem.ler(comum.CHAVE, "contrato", 2026)}
    assert set(contratos) == {f"contrato|{H1}", f"ata_registro|{H2}"} and contratos[f"ata_registro|{H2}"]["tipo"] == "ata"
    assert contratos[f"contrato|{H1}"]["documento"] == "54456948000185" and contratos[f"contrato|{H1}"]["url"].endswith(f"detContrato={H1}")
    coletas = {(r["arquivo"], r.get("ano")): r for r in armazem.ler(comum.CHAVE, "coleta_arquivo")}
    assert coletas[("orgao", 2026)]["detalhes"]["lidos"] == {H1: "2026-11-02", H2: "2026-12-05"} and ("verbas", 2025) in coletas
    assert next(iter(armazem.ler(comum.CHAVE, "regra_ressarcimento")))["ano_documento"] == 2002


def test_migrar_sem_arquivo_e_exportar_sem_base_nao_fazem_nada(tmp_path):
    assert list(legado_gastos.migrar(tmp_path)) == []
    legado_gastos.exportar(tmp_path / "base", tmp_path / "saida")
    assert not (tmp_path / "saida").exists()


def test_legado_descobre_os_modulos_do_pacote():
    nomes = {m.__name__ for m in legado.modulos_legado() if m.__name__.startswith("coleta.estaduais.sp.")}
    assert nomes == {"coleta.estaduais.sp.legado_legislativo", "coleta.estaduais.sp.legado_gastos"}
    assert legado_gastos.ARQUIVOS and legado_legislativo.ARQUIVOS
