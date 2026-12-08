import json

from coleta import legado
from coleta.adaptadores import pncp
from coleta.estaduais.rr import comum, legado_gastos, legado_legislativo
from nucleo import ids as ids_
from nucleo import normalizar
from nucleo.armazem import Armazem

LINK_PNCP = pncp.SITE + "/contratos/34808220000168/2025/44"


def ctr(id_fonte):
    return ids_.gerar_id("ctr", f"{comum.FONTE_ID}_contrato", id_fonte)


def lic(tipo, id_fonte):
    return ids_.gerar_id("lic", f"{comum.FONTE_ID}_{tipo}", id_fonte)


def verba(**extra):
    return {"idDeputado": "joilma", "mes": 2, "categoria": "Serviços gráficos", "fornecedor": None, "cnpj": None, "valor": 5000.0, "item": "1.1",
            "grupo": "Apoio à atividade parlamentar", "fonte": comum.VERBAS_PAGINA, "arquivo": "Ano 2026/02 - Fevereiro/Dep. Joilma - Fevereiro 2026.pdf", **extra}


def diaria(**extra):
    return {"idDeputado": "marcos", "data": "2026-02-05", "dataFim": "2026-02-06", "destino": "BRASÍLIA- DF", "motivo": "REUNIAO", "valor": 1250.0,
            "fonte": comum.DIARIAS_PAGINA, "arquivo": "Ano 2026/02 - Fevereiro/DIARIAS.pdf", **extra}


def orgao(numero, processo="5/2025"):
    return {"tipo": "contrato", "idFonte": numero, "numero": numero, "fornecedor": None, "nomeChave": normalizar.nome_chave(None), "cnpj": None, "objeto": None,
            "inicio": None, "fim": None, "valor": None, "fonte": comum.CONTRATOS_PAGINA, "processo": processo,
            "arquivos": [{"url": comum.CONTRATOS_PAGINA, "arquivo": f"Contratos/P5/CONTRATO {numero.replace('/', '-')}.pdf", "nome": "Contrato", "data": None}]}


def licitacao(tipo, id_fonte, **extra):
    return {"tipo": tipo, "idFonte": id_fonte, "processo": "18/2025", "procedimento": "001/2025" if tipo == "contratacao_direta" else None, "edital": "90014/2025",
            "modalidade": "PREGÃO ELETRÔNICO", "objeto": "Conexão de dados", "valorEstimado": 10.5, "vencedor": "GRZ LTDA", "cnpj": "07872397000150",
            "referenciaDiario": None, "data": "2026-01-22", "valorHomologado": 9.5, "situacao": "HOMOLOGADO", "mes": 9, "fonte": comum.LICITACOES_PAGINA,
            "arquivo": "Ano 2026/09-Setembro/LICITAÇÕES.pdf", **extra}


def do_pncp(id_fonte, link=LINK_PNCP, **extra):
    return {"tipo": "contrato", "idFonte": id_fonte, "numero": "36/2025", "fornecedor": "PORTO SEGURO", "nomeChave": normalizar.nome_chave("PORTO SEGURO"),
            "cnpj": "33257856000104", "objeto": "Seguro", "inicio": "2026-02-13", "fim": "2027-02-12", "valor": 1500.5,
            "arquivos": [{"url": link, "nome": "Contrato no PNCP", "data": "2026-03-05"}] if link else [], "fonte": link or pncp.SITE,
            "tipoContrato": "Contrato (termo inicial)", "categoria": "Compras", "processo": "12/2025", "assinatura": "2026-02-13", **extra}


def ctr_pncp(id_fonte):
    return ids_.gerar_id("ctr", f"{comum.FONTE_PNCP}_contrato", id_fonte)


ANTIGOS = {
    "deputados.json": {"fonte": comum.LISTA_DEPUTADOS, "host": None, "legislatura": "2023-2027", "deputados": [
        {"id": "joilma", "nome": "Joilma", "nomeCivil": "Joilma Teodora", "foto": "https://al.rr.leg.br/j.jpg", "email": None, "titular": True, "partido": "PP",
         "fonte": f"{comum.SITE}/deputados/joilma/"}]},
    "verbas_2026.json": {"coletadoEm": "2026-12-05", "fonte": comum.VERBAS_PAGINA, "mesesColetados": [1, 2],
                         "itens": [verba(), verba(item="1.2", valor=7.0), verba(mes=3, fonte="https://x/?wpdf_download=true&wpdf_id=1", fornecedor="ACME", cnpj="07872397000150")]},
    "diarias_2026.json": {"coletadoEm": "2026-12-05", "fonte": comum.DIARIAS_PAGINA, "itens": [diaria(), diaria(data=None, dataFim=None, destino=None, motivo=None)]},
    "diarias_2025.json": {"coletadoEm": "2026-12-05", "fonte": comum.DIARIAS_PAGINA, "itens": []},
    "gabinete.json": {"coletadoEm": "2026-12-05", "referencia": "2026-11", "fonte": comum.GESTAO_PAGINA, "itens": [
        {"id": ids_.gerar_id("srv", comum.FONTE_ID, "36499"), "idDeputado": "joilma", "matricula": "36499", "nome": "Abadi Jonathan", "cargo": "Secretario Parlamentar",
         "simbolo": "FS-11", "vinculo": "COMISSIONADOS", "admissao": "2026-04-01"},
        {"id": ids_.gerar_id("srv", comum.FONTE_ID, "3416252"), "idDeputado": "marcos", "matricula": "3416252", "nome": "Abraao", "cargo": "MOTORISTA",
         "simbolo": None, "vinculo": None, "admissao": None}]},
    "orgao_2026.json": {"coletadoEm": "2026-12-05", "fonte": comum.CONTRATOS_PAGINA, "itens": {ctr("16/2026"): orgao("16/2026"), ctr("17/2026"): orgao("17/2026", None)}},
    "licitacoes_2026.json": {"coletadoEm": "2026-12-05", "referencia": {"licitacao": "2026-09", "contratacao_direta": "2026-09"}, "fonte": comum.LICITACOES_PAGINA,
                             "itens": {lic("licitacao", "18/2025"): licitacao("licitacao", "18/2025"),
                                       lic("contratacao_direta", "001/2025|18/2025"): licitacao("contratacao_direta", "001/2025|18/2025", vencedor=None, cnpj=None,
                                                                                                 referenciaDiario="DOALE ED 1", data=None, valorHomologado=None)}},
    "pncp_2025.json": {"coletadoEm": "2026-12-05", "fonte": pncp.SITE + "/contratos", "itens": {
        ctr_pncp("34808220000168-2-000044/2025"): do_pncp("34808220000168-2-000044/2025"),
        ctr_pncp("34808220000168-2-000045/2025"): do_pncp("34808220000168-2-000045/2025", link=None, processo=None, assinatura=None)}},
    "pncp_2024.json": {"coletadoEm": "2026-12-05", "fonte": pncp.SITE + "/contratos", "itens": {}},
}


def gravar_antigos(dados):
    pasta = dados / "estaduais" / "RR"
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
    pasta = tmp_path / "volta" / "estaduais" / "RR"
    assert sorted(a.name for a in pasta.iterdir()) == sorted(ANTIGOS)
    for nome, conteudo in ANTIGOS.items():
        assert json.loads((pasta / nome).read_text(encoding="utf-8")) == conteudo, nome


def test_migrar_grava_as_entidades_no_formato_novo(tmp_path):
    gravar_antigos(tmp_path / "dados")
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, migrar_todos(tmp_path / "dados"))
    despesas = list(armazem.ler(comum.CHAVE, "despesa", 2026))
    assert {d["tipo"] for d in despesas} == {"verba", "diaria"} and len({d["id_fonte"] for d in despesas}) == len(despesas) == 5
    verba_3 = next(d for d in despesas if d["tipo"] == "verba" and d["mes"] == 3)
    assert verba_3["fornecedor"] == "ACME" and verba_3["documento"] == "07872397000150" and verba_3["detalhes"]["item"] == "1.1"
    assert verba_3["parlamentar"] == "joilma" and verba_3["fonte_id"] == comum.F_TRANSPARENCIA and verba_3["casa"] == "al-rr"
    sem_data = next(d for d in despesas if d["tipo"] == "diaria" and "data" not in d)
    assert sem_data["ano"] == 2026
    servidor = next(r for r in armazem.ler(comum.CHAVE, "servidor") if r["id_fonte"] == "36499")
    assert servidor["gabinete_de"] == "joilma" and servidor["detalhes"] == {"simbolo": "FS-11", "vinculo": "COMISSIONADOS", "admissao": "2026-04-01"}
    assert {c["fonte_id"] for c in armazem.ler(comum.CHAVE, "contrato", 2026)} == {comum.F_CONTRATOS, comum.F_LICITACOES}
    assert {c["fonte_id"] for c in armazem.ler(comum.CHAVE, "contrato", 2025)} == {comum.F_PNCP}
    assert {c["tipo"] for c in armazem.ler(comum.CHAVE, "contrato", 2026)} == {"contrato", "licitacao", "dispensa"}
    coletas = {(r["arquivo"], r.get("ano")): r for r in armazem.ler(comum.CHAVE, "coleta_arquivo")}
    assert coletas[("verbas", 2026)]["detalhes"]["meses"] == [1, 2] and coletas[("gabinete", None)]["detalhes"]["referencia"] == "2026-11"
    assert coletas[("diarias", 2026)]["detalhes"]["pastas"] == ["Ano 2026/02 - Fevereiro"] and ("pncp", 2024) in coletas


def test_migrar_sem_arquivo_e_exportar_sem_base_nao_fazem_nada(tmp_path):
    assert list(legado_gastos.migrar(tmp_path)) == []
    legado_gastos.exportar(tmp_path / "base", tmp_path / "saida")
    assert not (tmp_path / "saida").exists()


def test_legado_descobre_os_modulos_do_pacote():
    nomes = {m.__name__ for m in legado.modulos_legado() if m.__name__.startswith("coleta.estaduais.rr.")}
    assert nomes == {"coleta.estaduais.rr.legado_legislativo", "coleta.estaduais.rr.legado_gastos"}
    assert legado_gastos.ARQUIVOS and legado_legislativo.ARQUIVOS
