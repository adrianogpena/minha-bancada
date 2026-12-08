import json
from datetime import date
from pathlib import Path

import pytest
import requests

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais import pe
from coleta.estaduais.pe import comum

HOJE = date(2026, 3, 10)
FIX = Path(contratos.SCRIPTS).parent / "tests" / "fixtures" / "contratos"

LISTA = [
    {"id": "4508", "nome": "Abimael Santos", "partido": "PL", "email": "abimael.santos@alepe.pe.gov.br", "foto": ""},
    {"id": "4496", "nome": "João Paulo", "partido": "PT", "email": "joao.paulo@alepe.pe.gov.br", "foto": "/imagens/deputados/joaopaulo.jpg"},
    {"id": "4497", "nome": "João Paulo Costa", "partido": "PC Do B", "email": None, "foto": ""},
    {"id": "4514", "nome": "Gilmar Junior", "partido": "PV", "email": "gilmar.junior@alepe.pe.gov.br", "foto": ""},
    {"id": "5", "nome": "Adelmo Duarte", "partido": "DEM", "email": None, "foto": ""},
]
PARLAMENTARES = [
    {"nomeParlamentar": "Abimael Santos", "partido": "PL"},
    {"nomeParlamentar": "João Paulo do PT", "partido": "PT"},
    {"nomeParlamentar": "Gilmar Júnior", "partido": "PV"},
    {"nomeParlamentar": "Cayo Albino", "partido": "PSB"},
]
PROJETOS = ("<projetos><projeto docid='16370' numero='33' ano='2026' tipo='PROPOSTA DE EMENDA A CONSTITUIÇÃO' subtipo='' "
            "ementa='&lt;p&gt;Altera &amp;aacute; Constituição.&lt;/p&gt;' dataPublicacao='31/03/2026'>"
            "<autores><autor nome='João Paulo do PT' tipo='DEPUTADO'/><autor nome='Comissão' tipo='COMISSAO'/></autores></projeto>"
            "<projeto docid='1' numero='1' ano='2026' tipo='X' subtipo='' ementa='a' dataPublicacao='01/01/2026'>"
            "<autores><autor nome='Outro' tipo='DEPUTADO'/></autores></projeto></projetos>")
SERVIDORES = [
    {"NOME_LOTACAO": "GAB.DEP. Abimael Santos", "NOME": "  Maria   Silva ", "CARGO_NIVEL": "DAS-1", "VINCULO": "Comissionado"},
    {"NOME_LOTACAO": "GAB. DEP Abimael Santos", "NOME": "Ana", "CARGO_NIVEL": None, "CARGO_EFETIVO": "Analista", "VINCULO": "Efetivo"},
    {"NOME_LOTACAO": "LIDERANCA DO PSB", "NOME": "Zé"},
    {"NOME_LOTACAO": None, "NOME": "Sem lotação"},
    {"NOME_LOTACAO": "GAB.DEP. Abimael Santos", "NOME": None},
    {"NOME_LOTACAO": "GAB.DEP. Desconhecido Fulano", "NOME": "Beto"},
]


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def linha_contrato(**extra):
    base = {"ano": "2024.00", "cpfCnpj": "47006999000140", "numeroLicitacao": "12.00", "anoLicitacao": "2023.00",
            "vigenciaInicio": {"date": "2024-02-01 00:00:00.000000"}, "vigenciaFim": {"date": "2025-02-01 00:00:00.000000"},
            "contratada": "Empresa  X", "valor": "1000,50", "objeto": "Obj", "modalidade": "Pregão"}
    return {**base, **extra}


class Resposta:
    def __init__(self, dados):
        self.content = dados if isinstance(dados, bytes) else json.dumps(dados, ensure_ascii=False).encode("utf-8")


class Api:
    """Troca `Coletor.get`: `rotas` mapeia a URL a uma lista, bytes, exceção ou função dos parâmetros; URL sem rota devolve lista vazia."""

    def __init__(self, rotas=None):
        self.rotas, self.chamadas = rotas or {}, []

    def __call__(self, url, params=None, timeout=None, **kw):
        self.chamadas.append((url, dict(params or {})))
        rota = self.rotas.get(url, [])
        rota = rota(params or {}) if callable(rota) else rota
        if isinstance(rota, Exception):
            raise rota
        return Resposta(rota)

    def de(self, url):
        return [p for u, p in self.chamadas if u == url]


def coletor(tmp_path, api=None, hoje=HOJE, deputados=True, completa=False, lidos=()):
    c = pe.Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    if deputados:
        c.gravar([comum.parlamentar(d, n) for n, d in enumerate(comum.montar_deputados(LISTA, PARLAMENTARES, c.ligar))])
    if not completa:
        c.estado["completaEm"] = hoje.replace(day=1).isoformat()
        c.completa = False
    for arquivo, ano in lidos:
        c.gravar([comum.coleta_arquivo(arquivo, ano, "2026-01-01")])
    if api is not None:
        c.get = api
    return c


def registros(c, entidade, ano=None):
    return list(c.armazem.ler(c.CHAVE, entidade, ano))


# ---------------------------------------------------------------- contratos e conversões

def test_contratos_registrados_e_amostras_conferem():
    assert [c["nome"] for c in pe.Coletor.CONTRATOS] == ["estadual_pe_deputados", "estadual_pe_verba", "estadual_pe_projetos", "estadual_pe_indicacoes",
                                                         "estadual_pe_requerimentos"]
    for c in pe.Coletor.CONTRATOS:
        assert c["html"](amostra(c["nome"])) == ([], []), c["nome"]


def test_montar_deputados_so_em_exercicio_e_sem_id_para_quem_nao_esta_na_lista(tmp_path):
    c = coletor(tmp_path, deputados=False)
    deputados = comum.montar_deputados(LISTA, PARLAMENTARES, c.ligar)
    assert [d["id"] for d in deputados] == ["4508", "4496", "4514", "sem-cayo-albino"]
    joao = deputados[1]
    assert joao["nome"] == "João Paulo do PT" and joao["foto"] == "https://www.alepe.pe.gov.br/imagens/deputados/joaopaulo.jpg"
    assert deputados[0]["foto"] is None and deputados[0]["email"] == "abimael.santos@alepe.pe.gov.br"
    assert deputados[3]["fonte"] == comum.PARLAMENTARES_URL
    assert comum.montar_deputados(LISTA, [], c.ligar) == []


def test_ligar_tira_o_partido_do_nome_do_autor(tmp_path):
    c = coletor(tmp_path)
    assert c.ligar(["João Paulo do PT", "João Paulo Costa", "Fulano do PT"], comum.deputados(c)) == {"João Paulo do PT": "4496"}


def test_itens_verba_com_fornecedor_e_tipo():
    lancamento = {"docid": "7561", "numero": "77", "tipo": "P", "total": "44880"}
    notas = [{"rubrica": 3, "data": "30/01/2026", "cnpj": "47006999000140", "empresa": "Alysson Advocacia", "valor": "21880"}]
    assert comum.itens_verba(lancamento, notas, "4508", 2026, 1, {3: "ASSESSORIA JURÍDICA"}) == [
        {"idDeputado": "4508", "mes": 1, "categoria": "ASSESSORIA JURÍDICA", "fornecedor": "Alysson Advocacia", "cnpj": "47006999000140", "valor": 21880.0,
         "data": "2026-01-30", "tipo": "Pedido", "numero": "77", "docid": "7561", "fonte": comum.VERBA_PAGINA}]


def test_itens_verba_sem_notas_usa_o_total():
    itens = comum.itens_verba({"docid": "1", "numero": "2", "tipo": "C", "total": "15000"}, [], "4508", 2026, 1, {})
    assert itens[0]["valor"] == 15000.0 and itens[0]["tipo"] == "Complemento" and itens[0]["fornecedor"] is None


def test_verba_da_amostra():
    a = amostra("estadual_pe_verba")
    itens = comum.itens_verba(a["lancamentos"][0], a["notas"], "4508", a["ano"], 1, {r["numero_categoria"]: r["nome_categoria"] for r in a["rubricas"]})
    assert itens[0]["categoria"] == "ASSESSORIA JURÍDICA" and itens[0]["data"] == "2025-01-31" and itens[0]["cnpj"] == "47006999000140"


def test_proposicoes_das_amostras():
    for tipo in comum.TIPOS_PROPOSICAO:
        assert pe._conferir_proposicoes(tipo)(amostra(f"estadual_pe_{tipo}")) == ([], [])


def test_materias_liga_autor_e_corta_ementa():
    props = comum.parse_proposicoes(PROJETOS.encode("utf-8"), "projetos")
    assert props[0]["ementa"] == "Altera á Constituição." and props[0]["autores"] == ["João Paulo do PT"]
    achadas = comum.materias(props, {"João Paulo do PT": "4496"}, "projetos")
    assert list(achadas) == ["projetos-16370"]
    m = achadas["projetos-16370"]
    assert m["idsDeputados"] == ["4496"] and m["dataApresentacao"] == "2026-03-31" and m["numero"] == 33 and m["tipo"] == "PROJ"
    assert m["fonte"] == comum.PROPOSICOES_PAGINA
    assert comum.materias([{**props[0], "ementa": "palavra " * 100}], {"João Paulo do PT": "4496"}, "projetos")["projetos-16370"]["ementa"].endswith("...")
    assert comum.parse_proposicoes(b"<projetos></projetos>", "projetos") == []


def test_servidores_do_gabinete_so_lotacao_ligada_a_deputado(tmp_path):
    c = coletor(tmp_path)
    assert comum.servidores_do_gabinete(SERVIDORES, comum.deputados(c), c.ligar) == [
        {"idDeputado": "4508", "nome": "Ana", "simbolo": "Analista", "vinculo": "Efetivo"},
        {"idDeputado": "4508", "nome": "Maria Silva", "simbolo": "DAS-1", "vinculo": "Comissionado"}]


def test_inteiro_converte_texto_decimal():
    assert comum.inteiro("18.00") == "18" and comum.inteiro(7) == "7"
    assert comum.inteiro(None) is None and comum.inteiro("abc") is None and comum.inteiro("") is None


def test_contratos_por_ano_agrupa_filtra_anos_antigos_e_monta_licitacao():
    por_ano = comum.contratos_por_ano([linha_contrato(), linha_contrato(numeroLicitacao=None, anoLicitacao=None), linha_contrato(ano="2020.00"), linha_contrato(ano=None)])
    assert list(por_ano) == [2024] and len(por_ano[2024]) == 2
    com = next(i for i in por_ano[2024].values() if i["licitacao"])
    sem = next(i for i in por_ano[2024].values() if not i["licitacao"])
    assert com["licitacao"] == "12/2023" and sem["licitacao"] is None
    assert com["tipo"] == "contrato" and com["cnpj"] == "47006999000140" and com["fornecedor"] == "Empresa X"
    assert com["inicio"] == "2024-02-01" and com["fim"] == "2025-02-01" and com["valor"] == 1000.5 and com["fonte"] == comum.CONTRATOS_PAGINA
    assert len(comum.contratos_por_ano([linha_contrato(), linha_contrato()])[2024]) == 1


def test_conferir_com_falhas():
    falhas, _ = pe._conferir_deputados({"lista": [{"id": "1"}], "parlamentares": [{"nomeParlamentar": "A", "partido": ""}]})
    assert "deputados.php sem nome" in falhas and "deputados.php sem email" in falhas and "parlamentares sem partido" in falhas
    assert pe._conferir_deputados({"lista": [], "parlamentares": []}) == (["lista vazia"], [])
    registro = {"meses": [], "lancamentos": [{"docid": "1", "numero": "", "tipo": "X", "total": None}],
                "notas": [{"rubrica": None, "data": "", "cnpj": "1", "empresa": "e", "valor": "1"}], "rubricas": [{"numero_categoria": None, "nome_categoria": "N"}]}
    falhas, _ = pe._conferir_verba(registro)
    assert "dep-meses sem mes" in falhas and "lançamento sem numero" in falhas and "tipo de lançamento novo: X" in falhas and "nota sem rubrica" in falhas
    assert "nenhum lançamento" in pe._conferir_verba({"meses": [{"mes": "1"}], "lancamentos": [], "notas": [], "rubricas": []})[0]
    xml = ("<projetos><projeto docid='1' numero='1' ano='2026' tipo='X' subtipo='' ementa='' dataPublicacao='01/01/2026'>"
           "<autores><autor nome='Comissão' tipo='COMISSAO'/></autores></projeto></projetos>")
    falhas, _ = pe._conferir_proposicoes("projetos")({"xml": xml})
    assert "proposição sem ementa" in falhas and "proposição sem autor deputado" in falhas
    assert pe._conferir_proposicoes("projetos")({"xml": "<projetos></projetos>"}) == (["nenhuma proposição"], [])


# ---------------------------------------------------------------- etapas

def test_etapas_na_ordem_com_concluir_por_ultimo(tmp_path):
    assert [n for n, _ in coletor(tmp_path).etapas()] == ["deputados", "verbas", "proposições", "gabinete", "contratos do órgão", "concluir"]


def test_deputados_grava_a_lista_e_avisa_quem_nao_tem_id(tmp_path, capsys):
    c = coletor(tmp_path, Api({comum.DEPUTADOS_URL: LISTA, comum.PARLAMENTARES_URL: PARLAMENTARES}), deputados=False)
    c.deputados()
    assert [d["id"] for d in comum.deputados(c)] == ["4508", "4496", "4514", "sem-cayo-albino"]
    assert "PE: sem id na lista da legislatura (sem verba): Cayo Albino" in capsys.readouterr().err
    fontes = {r["id_fonte"]: r["fonte_id"] for r in registros(c, "parlamentar")}
    assert fontes["4508"] == comum.F_DEPUTADOS and fontes["sem-cayo-albino"] == comum.F_DADOS


def test_deputados_lista_vazia_sem_anterior_avisa_e_nao_grava(tmp_path):
    c = coletor(tmp_path, Api({comum.DEPUTADOS_URL: [], comum.PARLAMENTARES_URL: []}), deputados=False)
    c.deputados()
    assert registros(c, "parlamentar") == [] and any("lista de deputados vazia" in a for a in c.avisos)


def test_portal_fora_do_ar_usa_lista_anterior_e_pula_verba(tmp_path):
    api = Api({comum.DEPUTADOS_URL: requests.ConnectionError("sem conexão")})
    c = coletor(tmp_path, api)
    c.deputados()
    assert c.portal_no_ar is False and "PE: usando a lista de deputados da coleta anterior" in c.avisos
    api.rotas = {}
    c.verbas()
    assert api.de(comum.RUBRICAS_URL) == [] and any("portal fora do ar" in a for a in c.avisos)


def test_falha_inesperada_na_lista_nao_derruba_a_verba(tmp_path):
    c = coletor(tmp_path, Api({comum.DEPUTADOS_URL: ValueError("html inesperado")}), lidos=[("verbas", 2023), ("verbas", 2024)])
    c.deputados()
    assert c.portal_no_ar is True and any("lista de deputados: ValueError: html inesperado" in a for a in c.avisos)
    c.verbas()
    assert [p["ano"] for p in c.get.de(comum.RUBRICAS_URL)] == [2025, 2026]


def rotas_verba(meses_do_ano=2026):
    return {comum.RUBRICAS_URL: [{"numero_categoria": 3, "nome_categoria": "ASSESSORIA"}],
            comum.MESES_URL: lambda p: [{"mes": "1"}, {"mes": "2"}, {"mes": "3"}] if p["dep"] == "4508" and p["ano"] == meses_do_ano else [],
            comum.LANCAMENTOS_URL: lambda p: [{"docid": f"n{p['mes']}", "numero": "1", "tipo": "P", "total": "10"}],
            comum.NOTAS_URL: []}


def verba_antiga(c):
    antigos = [{"idDeputado": "4508", "mes": m, "categoria": "X", "fornecedor": None, "cnpj": None, "valor": 1.0, "data": None, "tipo": "Pedido", "numero": "1",
                "docid": f"antigo{m}", "fonte": comum.VERBA_PAGINA} for m in (1, 2)]
    c.gravar(comum.despesas(antigos, 2026))


def test_verba_rele_so_meses_recentes_e_ignora_deputado_sem_id(tmp_path):
    api = Api(rotas_verba())
    c = coletor(tmp_path, api, lidos=[("verbas", 2023), ("verbas", 2024)])
    verba_antiga(c)
    c.verbas()
    assert sorted(p["mes"] for p in api.de(comum.LANCAMENTOS_URL)) == [2, 3]
    assert {p["dep"] for p in api.de(comum.MESES_URL)} == {"4508", "4496", "4514"}
    itens = [comum.item_verba(r) for r in sorted(registros(c, "despesa", 2026), key=lambda r: r["detalhes"]["ordem"])]
    assert [(i["mes"], i["docid"]) for i in itens] == [(1, "antigo1"), (2, "n2"), (3, "n3")]
    assert comum.coleta_lida(c, "verbas", 2026)["coletado_em"] == HOJE.isoformat()
    assert comum.coleta_lida(c, "verbas", 2025) is not None and not registros(c, "despesa", 2025)


def test_verba_completa_rele_todos_os_meses(tmp_path):
    api = Api(rotas_verba())
    c = coletor(tmp_path, api, completa=True, lidos=[("verbas", 2023), ("verbas", 2024)])
    verba_antiga(c)
    c.verbas()
    assert sorted(p["mes"] for p in api.de(comum.LANCAMENTOS_URL)) == [1, 2, 3]
    assert [r["detalhes"]["docid"] for r in sorted(registros(c, "despesa", 2026), key=lambda r: r["detalhes"]["ordem"])] == ["n1", "n2", "n3"]


def test_verba_ano_encerrado_nao_e_lido_de_novo_e_erro_de_um_ano_nao_derruba_os_outros(tmp_path):
    rotas = rotas_verba()
    rotas[comum.RUBRICAS_URL] = lambda p: RuntimeError("verba quebrada") if p["ano"] == 2025 else [{"numero_categoria": 3, "nome_categoria": "A"}]
    api = Api(rotas)
    c = coletor(tmp_path, api, lidos=[("verbas", 2023)])
    c.verbas()
    assert [p["ano"] for p in api.de(comum.RUBRICAS_URL)] == [2024, 2025, 2026]
    assert any(a == "estaduais-pe: verba 2025: RuntimeError: verba quebrada" for a in c.avisos)
    assert registros(c, "despesa", 2026) and comum.coleta_lida(c, "verbas", 2025) is None and comum.coleta_lida(c, "verbas", 2024) is not None


def test_prazo_esgotado_sobe_da_verba(tmp_path):
    c = coletor(tmp_path, Api({comum.RUBRICAS_URL: PrazoEsgotado("fim")}), lidos=[("verbas", 2023), ("verbas", 2024)])
    with pytest.raises(PrazoEsgotado):
        c.verbas()


def test_proposicoes_liga_autores_grava_o_ano_e_pula_encerrado(tmp_path):
    xml = {2026: PROJETOS.encode("utf-8"), 2025: RuntimeError("xml quebrado")}
    rotas = {f"{comum.API}/proposicoes/projetos/": lambda p: xml[p["ano"]],
             f"{comum.API}/proposicoes/indicacoes/": lambda p: b"<indicacoes></indicacoes>", f"{comum.API}/proposicoes/requerimentos/": lambda p: b"<requerimentos></requerimentos>"}
    api = Api(rotas)
    c = coletor(tmp_path, api, lidos=[("materias", 2023), ("materias", 2024)])
    c.proposicoes()
    assert {p["ano"] for u, p in api.chamadas} == {2025, 2026}
    assert any(a.startswith("estaduais-pe: proposições 2025: RuntimeError") for a in c.avisos)
    [r] = registros(c, "proposicao", 2026)
    assert r["id_fonte"] == "projetos-16370" and r["autores"] == [{"nome": "João Paulo do PT", "id_fonte": "4496"}] and r["data"] == "2026-03-31"
    assert comum.coleta_lida(c, "materias", 2026) is not None and comum.coleta_lida(c, "materias", 2025) is None


def test_gabinete_grava_servidores_ligados_e_sem_servidor_levanta(tmp_path):
    c = coletor(tmp_path, Api({comum.SERVIDORES_URL: SERVIDORES}))
    c.gabinete()
    assert sorted(r["nome"] for r in registros(c, "servidor")) == ["Ana", "Maria Silva"]
    assert comum.coleta_lida(c, "gabinete", None)["coletado_em"] == HOJE.isoformat()
    vazio = coletor(tmp_path / "outro", Api({comum.SERVIDORES_URL: [{"NOME_LOTACAO": "LIDERANCA", "NOME": "Zé"}]}))
    with pytest.raises(RuntimeError, match="nenhum servidor"):
        vazio.gabinete()
    assert registros(vazio, "servidor") == []


def test_orgao_grava_um_arquivo_por_ano_e_lista_vazia_levanta(tmp_path):
    c = coletor(tmp_path, Api({comum.CONTRATOS_URL: [linha_contrato(), linha_contrato(ano="2025.00")]}))
    c.orgao()
    assert len(registros(c, "contrato", 2024)) == 1 and len(registros(c, "contrato", 2025)) == 1
    assert registros(c, "contrato", 2024)[0]["id_fonte"] == "47006999000140|12|2023|2024-02-01"
    vazio = coletor(tmp_path / "outro", Api({comum.CONTRATOS_URL: [linha_contrato(ano="2020.00")]}))
    with pytest.raises(RuntimeError, match="lista vazia"):
        vazio.orgao()
    assert registros(vazio, "contrato") == []


def test_concluir_marca_a_completa_so_sem_falha(tmp_path):
    c = coletor(tmp_path, completa=True)
    c.avisar("PE: sem id na lista da legislatura (sem verba): X")
    c.concluir()
    assert c.completa is False and c.estado["completaEm"] == HOJE.isoformat()
    falho = coletor(tmp_path / "outro", completa=True)
    falho.avisar("estaduais-pe: verba 2026: RuntimeError: x")
    falho.concluir()
    assert falho.completa is True and "completaEm" not in falho.estado
