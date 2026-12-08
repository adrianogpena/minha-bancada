import io
import json
import zipfile
from datetime import date

import pytest

from coleta import contratos
from coleta.estaduais.sp import Coletor, comum, gastos, legislativo
from nucleo.armazem import Armazem

HOJE = date(2026, 12, 7)
AMOSTRAS = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"

XML_DEPUTADOS = (
    "<Deputados>"
    "<Deputado><IdSPL>1000000335</IdSPL><Situacao>EXE</Situacao><Email>balas@al.sp.gov.br</Email><Matricula>300607</Matricula>"
    "<NomeParlamentar>Agente Federal Danilo Balas</NomeParlamentar><Partido>PL</Partido></Deputado>"
    "<Deputado><IdSPL>1000000340</IdSPL><Situacao>EXE</Situacao><Email></Email><Matricula>300001</Matricula>"
    "<NomeParlamentar>Letícia Aguiar</NomeParlamentar><Partido>PP</Partido></Deputado>"
    "<Deputado><IdSPL>9</IdSPL><Situacao>LIC</Situacao><Matricula>300002</Matricula><NomeParlamentar>Fora</NomeParlamentar><Partido>PT</Partido></Deputado>"
    "</Deputados>"
).encode()
PARLAMENTARES = {"content": [{"nuMatricula": 300607, "txFoto": "/biografia/fotos/300607/a.jpeg"}, {"nuMatricula": 300001, "txFoto": None}]}
MATRICULAS = {"300396", "300631"}


def amostra(nome):
    return json.loads((AMOSTRAS / f"estadual_sp_{nome}.json").read_text(encoding="utf-8"))["amostra"]


def zip_de(nome, xml):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(nome, xml)
    return buf.getvalue()


class Resp:
    def __init__(self, dados=None, conteudo=b"x"):
        self._dados, self.content = dados, conteudo if isinstance(conteudo, bytes) else conteudo.encode("utf-8")

    def json(self):
        return self._dados


class Rede:
    """Respostas por URL (sem parâmetros) ou por caminho da API; cada rota recebe os parâmetros e devolve o corpo."""

    def __init__(self):
        self.rotas = {}
        self.pedidos = []

    def get(self, url, params=None, **kw):
        self.pedidos.append((url.replace(comum.API, ""), dict(params or {})))
        return self.rotas[url](params or {})

    def baixar(self, url, **kw):
        self.pedidos.append((url, {}))
        return self.rotas[url]({})

    def caminhos(self):
        return [p[0] for p in self.pedidos]


def api(caminho, fn):
    return comum.API + caminho, fn


def coletor(tmp_path, rede=None, hoje=HOJE, **kw):
    c = Coletor(base=tmp_path / "base", hoje=hoje, registro={}, **kw)
    rede = rede or Rede()
    c.get, c.baixar, c.rede = rede.get, rede.baixar, rede
    c.completa = False
    return c


@pytest.fixture(autouse=True)
def recorte(monkeypatch):
    monkeypatch.setattr(legislativo, "PRIMEIRO_ANO", 2026)
    monkeypatch.setattr(legislativo, "_amostrados", set())


def lidos(c, entidade, ano=None):
    return list(Armazem(c.base).ler(comum.CHAVE, entidade, ano))


def pagina(*itens):
    return Resp({"content": list(itens), "last": True, "totalPages": 1})


def com_deputados(c):
    c.rede.rotas[comum.DEPUTADOS_XML] = lambda p: XML_DEPUTADOS
    c.rede.rotas[comum.PARLAMENTARES_API] = lambda p: Resp(PARLAMENTARES)
    legislativo.deputados(c)


# ---------------------------------------------------------------- deputados

def test_parse_deputados_so_em_exercicio_e_fotos():
    deputados = legislativo.parse_deputados(XML_DEPUTADOS)
    assert [d["id"] for d in deputados] == ["300607", "300001"]
    assert deputados[0]["idAutor"] == "1000000335" and deputados[0]["email"] == "balas@al.sp.gov.br" and deputados[1]["email"] is None
    assert deputados[0]["fonte"] == "https://www.al.sp.gov.br/deputado/?matricula=300607"
    assert legislativo.fotos(PARLAMENTARES["content"]) == {"300607": "https://www3.al.sp.gov.br/legis/biografia/fotos/300607/a.jpeg"}


def test_etapa_deputados_grava_e_preserva_o_nome_civil(tmp_path):
    c = coletor(tmp_path)
    com_deputados(c)
    p = lidos(c, "parlamentar")
    assert [r["id_fonte"] for r in p] == ["300001", "300607"]
    balas = next(r for r in p if r["id_fonte"] == "300607")
    assert balas["foto"].endswith("a.jpeg") and balas["detalhes"] == {"titular": True, "ordem": 0, "idAutor": "1000000335"}
    assert comum.atribuir_nome_civil(c, {"DANILO MASCARENHAS DE BALAS": "300607"}) == 1
    legislativo.deputados(c)
    assert {d["id"]: d["nomeCivil"] for d in comum.deputados(c)} == {"300607": "DANILO MASCARENHAS DE BALAS", "300001": None}


def test_deputados_sem_fotos_avisa_e_lista_vazia_nao_apaga(tmp_path):
    c = coletor(tmp_path)
    com_deputados(c)

    def fora(params):
        raise RuntimeError("fora do ar")

    c.rede.rotas[comum.PARLAMENTARES_API] = fora
    legislativo.deputados(c)
    assert any("sem fotos" in a for a in c.avisos) and all("foto" not in r for r in lidos(c, "parlamentar"))
    c.rede.rotas[comum.DEPUTADOS_XML] = lambda p: b"<Deputados></Deputados>"
    legislativo.deputados(c)
    assert len(lidos(c, "parlamentar")) == 2 and any("vazia" in a for a in c.avisos)


def test_deputados_do_contrato():
    assert legislativo.conferir_deputados(amostra("deputados")) == ([], [])


# ---------------------------------------------------------------- proposições

PROPOSITURAS = (
    "<proposituras>"
    "<propositura><AnoLegislativo>2026</AnoLegislativo><Ementa>Institui  a política.</Ementa><DtPublicacao>2026-02-03T00:00:00-03:00</DtPublicacao>"
    "<IdDocumento>100</IdDocumento><IdNatureza>1</IdNatureza><NroLegislativo>12</NroLegislativo></propositura>"
    "<propositura><AnoLegislativo>2026</AnoLegislativo><Ementa>Requer.</Ementa><DtPublicacao>2026-02-03T00:00:00-03:00</DtPublicacao>"
    "<IdDocumento>101</IdDocumento><IdNatureza>7</IdNatureza><NroLegislativo>1</NroLegislativo></propositura>"
    "<propositura><AnoLegislativo>2020</AnoLegislativo><Ementa>Antiga.</Ementa><DtPublicacao>2020-02-03T00:00:00-03:00</DtPublicacao>"
    "<IdDocumento>102</IdDocumento><IdNatureza>1</IdNatureza><NroLegislativo>3</NroLegislativo></propositura>"
    "<propositura><AnoLegislativo>2026</AnoLegislativo><Ementa>Sem deputado.</Ementa><DtPublicacao>2026-03-03T00:00:00-03:00</DtPublicacao>"
    "<IdDocumento>103</IdDocumento><IdNatureza>2</IdNatureza><NroLegislativo>4</NroLegislativo></propositura>"
    "</proposituras>")
AUTORES = (
    "<documentos_autores>"
    "<DocumentoAutor><IdAutor>1000000335</IdAutor><IdDocumento>100</IdDocumento><NomeAutor>Agente Federal Danilo Balas</NomeAutor></DocumentoAutor>"
    "<DocumentoAutor><IdAutor>77</IdAutor><IdDocumento>100</IdDocumento><NomeAutor>Letícia  Aguiar</NomeAutor></DocumentoAutor>"
    "<DocumentoAutor><IdAutor>105</IdAutor><IdDocumento>103</IdDocumento><NomeAutor>Governador</NomeAutor></DocumentoAutor>"
    "<DocumentoAutor><IdAutor>1</IdAutor><IdDocumento>999</IdDocumento><NomeAutor>Outro</NomeAutor></DocumentoAutor>"
    "</documentos_autores>")


def test_proposituras_e_autores_viram_materias_por_ano():
    proposituras = legislativo.ler_proposituras(zip_de("proposituras.xml", PROPOSITURAS), 2023)
    assert sorted(proposituras) == ["100", "103"]
    autores = legislativo.ler_autores(zip_de("documento_autor.xml", AUTORES), proposituras)
    assert sorted(autores) == ["100", "103"]
    ligar = lambda nomes, deputados: {"Letícia Aguiar": "300001"}  # noqa: E731
    anos = legislativo.materias_por_ano(proposituras, autores, legislativo.parse_deputados(XML_DEPUTADOS), ligar)
    assert list(anos) == [2026] and list(anos[2026]) == ["100"]
    m = anos[2026]["100"]
    assert m["idsDeputados"] == ["300001", "300607"] and m["tipo"] == "PL" and m["numero"] == 12 and m["ementa"] == "Institui a política."
    assert m["dataApresentacao"] == "2026-02-03" and m["fonte"] == "https://www.al.sp.gov.br/propositura/?id=100"


def test_etapa_proposicoes_liga_autor_e_grava_o_ano(tmp_path):
    c = coletor(tmp_path)
    com_deputados(c)
    c.rede.rotas[comum.PROPOSITURAS_ZIP] = lambda p: zip_de("proposituras.xml", PROPOSITURAS)
    c.rede.rotas[comum.AUTORES_ZIP] = lambda p: zip_de("documento_autor.xml", AUTORES)
    c.ligar = lambda nomes, deputados, **kw: {"Letícia Aguiar": "300001"}
    legislativo.proposicoes(c)
    (r,) = lidos(c, "proposicao", 2026)
    assert r["id_fonte"] == "100" and r["tipo"] == "PL" and r["numero"] == "12" and r["data"] == "2026-02-03"
    assert r["detalhes"]["idsDeputados"] == ["300001", "300607"] and r["url"].endswith("?id=100")
    assert lidos(c, "coleta_arquivo", 2026)[0]["coletado_em"] == "2026-12-07"


def test_proposicoes_ano_encerrado_nao_baixa_de_novo(tmp_path, monkeypatch):
    monkeypatch.setattr(legislativo, "PRIMEIRO_ANO", 2023)
    c = coletor(tmp_path, hoje=date(2026, 12, 7))
    com_deputados(c)
    Armazem(c.base).gravar(comum.CHAVE, [legislativo.proposicao(a, "1", {"tipo": "PL", "fonte": "https://x"}) for a in (2023, 2024, 2025)])
    chamados = []
    c.rede.rotas[comum.PROPOSITURAS_ZIP] = lambda p: chamados.append("p") or zip_de("proposituras.xml", PROPOSITURAS)
    c.rede.rotas[comum.AUTORES_ZIP] = lambda p: zip_de("documento_autor.xml", AUTORES)
    c.ligar = lambda nomes, deputados, **kw: {}
    legislativo.proposicoes(c)
    assert chamados == ["p"] and lidos(c, "proposicao", 2023) and lidos(c, "proposicao", 2024) and len(lidos(c, "proposicao", 2026)) == 1
    assert [r["id_fonte"] for r in lidos(c, "proposicao", 2023)] == ["1"] and not lidos(c, "proposicao", 2025)


def test_proposituras_do_contrato():
    assert legislativo.conferir_proposituras(amostra("proposituras")) == ([], [])


# ---------------------------------------------------------------- presença

def test_contar_presenca_separa_presente_licenca_e_ausente():
    registros = [{"situacao": "Presente"}, {"situacao": "Justificada"}, {"situacao": "Licença-Saúde"}, {"situacao": "Não Justificada"},
                 {"situacao": "Ausência em Sessão Extraordinária"}, {"situacao": "Sessão não Deliberativa - com quórum regimental para abertura da sessão"}]
    assert legislativo.contar_presenca(registros) == [1, 2, 2]


def test_presencas_do_ano_soma_o_ano_e_ignora_mes_sem_sessao():
    registros = legislativo.presencas_do_ano({("300607", "2026-01"): [3, 1, 0], ("300607", "2026-02"): [2, 0, 1], ("300607", "2026-03"): [0, 0, 0],
                                              ("300607", "2025-12"): [9, 9, 9]}, 2026)
    por_periodo = {r.id_fonte.split("|")[1]: r for r in registros}
    assert set(por_periodo) == {"2026-01", "2026-02", "2026"}
    ano = por_periodo["2026"]
    assert (ano.presencas, ano.detalhes["licenca"], ano.ausencias, ano.sessoes, ano.mes) == (5, 1, 1, 7, None)


def rota_presenca(c, chamadas):
    for m in ("1", "300607"):
        for mes in range(1, 13):
            url = comum.PRESENCA_API.format(matricula=m, mes=mes, ano=2026)
            c.rede.rotas[url] = (lambda mes, m: lambda p: chamadas.append((m, mes)) or Resp([{"situacao": "Presente"}]))(mes, m)


def test_presenca_so_busca_o_que_falta(tmp_path):
    c = coletor(tmp_path, hoje=date(2026, 4, 10))
    chamadas = []
    rota_presenca(c, chamadas)
    Armazem(c.base).gravar(comum.CHAVE, [legislativo.parlamentar("1", None, "Um", None, None, None, None, 0)])
    Armazem(c.base).gravar(comum.CHAVE, [legislativo.presenca("1", f"2026-0{m}", 9, 0, 0, 9) for m in (1, 2, 3)])
    legislativo.presencas(c)
    assert sorted(chamadas) == [("1", 3), ("1", 4)]
    por_periodo = {r["id_fonte"].split("|")[1]: r for r in lidos(c, "presenca", 2026)}
    assert por_periodo["2026-01"]["presencas"] == 9 and por_periodo["2026-03"]["presencas"] == 1 and por_periodo["2026"]["presencas"] == 9 + 9 + 1 + 1
    assert lidos(c, "coleta_arquivo")[0]["arquivo"] == "presenca"


def test_presenca_completa_velha_le_todos_os_meses(tmp_path):
    c = coletor(tmp_path, hoje=date(2026, 4, 10))
    c.completa = True
    chamadas = []
    rota_presenca(c, chamadas)
    Armazem(c.base).gravar(comum.CHAVE, [legislativo.parlamentar("1", None, "Um", None, None, None, None, 0)])
    Armazem(c.base).gravar(comum.CHAVE, [legislativo.presenca("1", f"2026-0{m}", 9, 0, 0, 9) for m in (1, 2, 3)])
    legislativo.presencas(c)
    assert sorted(chamadas) == [("1", 1), ("1", 2), ("1", 3), ("1", 4)]


def test_presenca_do_contrato():
    assert legislativo.conferir_presenca(amostra("presenca")) == ([], [])


# ---------------------------------------------------------------- normas

def detalhe_norma(**mudancas):
    base = {"idProcesso": 1000671453, "descricao": "Projeto de Lei 1.332/2025", "resumo": "Declara de utilidade pública a Associação X.", "transformadoNorma": True,
            "urlNorma": "/norma/212580", "descricaoNorma": "Lei nº 18.462, de 11/05/2026",
            "autores": [{"matricula": 300396, "nome": "VALDOMIRO LOPES"}, {"matricula": None, "nome": "Governador"}]}
    return {**base, **mudancas}


def test_normas_do_contrato():
    assert legislativo.conferir_normas(amostra("normas")) == ([], [])


def test_norma_do_detalhe_liga_autor_pela_matricula():
    nid, norma = legislativo.norma_do_detalhe(detalhe_norma(), MATRICULAS)
    assert nid == "212580" and norma["idsDeputados"] == ["300396"]
    assert (norma["tipo"], norma["numero"], norma["ano"], norma["data"]) == ("Lei", 18462, 2026, "2026-05-11")
    assert norma["fonte"] == "https://www.al.sp.gov.br/norma/212580" and norma["linkProjeto"].endswith("?id=1000671453")


def test_norma_do_detalhe_tipos_e_casos_sem_deputado():
    _, lc = legislativo.norma_do_detalhe(detalhe_norma(descricaoNorma="Lei Complementar nº 1.418, de 26/12/2024", urlNorma="/norma/210419"), MATRICULAS)
    assert (lc["tipo"], lc["numero"], lc["ano"]) == ("Lei Complementar", 1418, 2024)
    assert legislativo.norma_do_detalhe(detalhe_norma(), {"1"}) is None
    assert legislativo.norma_do_detalhe(detalhe_norma(transformadoNorma=False), MATRICULAS) is None
    assert legislativo.norma_do_detalhe(detalhe_norma(urlNorma=None, descricaoNorma=None), MATRICULAS) is None


def test_precisa_do_detalhe_so_para_deputado_ou_varios_autores():
    assert legislativo.precisa_do_detalhe({"tipoAutorPrincipal": "Parlamentar", "numeroAutorPrincipal": 300396}, MATRICULAS)
    assert legislativo.precisa_do_detalhe({"tipoAutorPrincipal": "varios", "numeroAutorPrincipal": 1}, MATRICULAS)
    assert not legislativo.precisa_do_detalhe({"tipoAutorPrincipal": "Pessoa", "numeroAutorPrincipal": 105}, MATRICULAS)


def rotas_normas(c, candidatas):
    c.rede.rotas[comum.API + "/processo"] = lambda p: pagina(*[x for x in candidatas if p["listaIdTipoProcesso"] == 1 and p["ano"] == 2026])
    lidos_ = []
    for x in candidatas:
        c.rede.rotas[comum.API + f"/processo/detalhes/todos/PL/2026/{x['numeroTipo']}"] = (
            lambda x: lambda p: lidos_.append(x["numeroTipo"]) or Resp(detalhe_norma(idProcesso=x["idProcesso"], urlNorma=f"/norma/{x['idProcesso']}")))(x)
    return lidos_


def projeto(n):
    return {"idProcesso": n, "tipoProcesso": "PL", "anoTipo": 2026, "numeroTipo": n, "tipoAutorPrincipal": "Parlamentar", "numeroAutorPrincipal": 300396}


def test_normas_le_so_o_que_falta(tmp_path):
    c = coletor(tmp_path)
    c.rede.rotas[comum.DEPUTADOS_XML] = lambda p: XML_DEPUTADOS.replace(b"300607", b"300396")
    c.rede.rotas[comum.PARLAMENTARES_API] = lambda p: Resp({"content": []})
    legislativo.deputados(c)
    candidatas = [projeto(1)]
    lidos_ = rotas_normas(c, candidatas)
    legislativo.normas(c)
    assert lidos_ == [1] and [r["id_fonte"] for r in lidos(c, "norma", 2026)] == ["1"]
    candidatas.append(projeto(2))
    lidos_ = rotas_normas(c, candidatas)
    legislativo.normas(c)
    assert lidos_ == [2] and sorted(r["id_fonte"] for r in lidos(c, "norma", 2026)) == ["1", "2"]
    assert sorted(r["id_fonte"] for r in lidos(c, "norma_vista")) == ["1", "2"]


# ---------------------------------------------------------------- pautas e atas

def test_sessoes_do_contrato():
    assert legislativo.conferir_sessoes(amostra("sessoes")) == ([], [])


def test_pauta_doc_e_reunioes_do_contrato():
    assert legislativo.conferir_pauta_doc(amostra("pauta_doc")) == ([], [])
    assert legislativo.conferir_reunioes(amostra("reunioes")) == ([], [])


def test_ler_sessao_pede_so_o_que_existe(tmp_path):
    c = coletor(tmp_path)
    registro = amostra("sessoes")
    base = f"/sessoes-plenarias/{registro['sessao']['id']}"
    c.rede.rotas[comum.API + f"{base}/pauta"] = lambda p: Resp(registro["pauta"])
    c.rede.rotas[comum.API + f"{base}/ordem-do-dia"] = lambda p: Resp(registro["ordemDoDia"])
    c.rede.rotas[comum.API + f"{base}/integra"] = lambda p: Resp(registro["integra"])
    itens = legislativo.ler_sessao(c, {**registro["sessao"], "temOrdemDoDia": False})
    assert c.rede.caminhos() == [f"{base}/pauta", f"{base}/integra"]
    assert sorted(i["tipo"] for i in itens) == ["atas", "ordem-do-dia"]
    assert legislativo.ler_sessao(c, {**registro["sessao"], "temPauta": False, "temOrdemDoDia": False, "temIntegra": False}) == []


def test_itens_comissoes_so_documento_com_arquivo():
    reuniao = {"idReuniao": 5, "nuReuniao": 7, "tituloReuniao": "Reunião de Pauta", "dtReuniao": "2026-11-04T15:00", "status": {"txNome": "Convocada"},
               "colegiadosRelacionados": [{"sigla": "CCJR", "nome": "Comissão de Constituição"}],
               "documentosReuniao": [{"idDocumento": 11, "tipo": "Pauta de colegiado", "descricao": "Pauta nº 8/2026", "linkArquivo": "https://x/p.html", "linkArquivoPDF": None},
                                     {"idDocumento": 12, "tipo": "Ata de Reunião de Comissão", "descricao": "Ata", "linkArquivo": None, "linkArquivoPDF": None},
                                     {"idDocumento": 13, "tipo": "Comunicado de colegiado", "descricao": "Comunicado", "linkArquivo": "https://x/c.docx"}]}
    itens = legislativo.itens_comissoes([reuniao])
    assert [(i["id"], i["tipo"], i["data"], i["titulo"], i["fonte"]) for i in itens] == [("11", "ordem-do-dia", "2026-11-04", "CCJR - Reunião de Pauta nº 7", "https://x/p.html")]


def rotas_pautas(c, sessoes, lidas):
    def consulta(p):
        return pagina(*(sessoes if p["ano"] == 2026 else []))

    c.rede.rotas[comum.API + "/sessoes-plenarias/consulta"] = consulta
    c.rede.rotas[comum.API + "/colegiado/reunioes"] = lambda p: pagina()
    for s in sessoes:
        c.rede.rotas[comum.API + f"/sessoes-plenarias/{s['id']}/integra"] = (
            lambda s: lambda p: lidas.append(s["id"]) or Resp({"urlIntegra": f"https://x/{s['id']}.html", "tituloIntegra": "Íntegra"}))(s)


def sessao_api(n, dia):
    return {"id": n, "titulo": f"{n}ª Sessão", "dtInicio": f"{dia}T14:00", "temPauta": False, "temOrdemDoDia": False, "temIntegra": True}


def test_pautas_e_atas_so_relem_o_recente(tmp_path):
    sessoes = [sessao_api(1, "2026-09-01"), sessao_api(2, "2026-10-30")]
    lidas = []
    c = coletor(tmp_path, hoje=date(2026, 11, 2))
    rotas_pautas(c, sessoes, lidas)
    legislativo.pautas_e_atas(c)
    assert sorted(lidas) == [1, 2]
    lidas.clear()
    c2 = coletor(tmp_path, hoje=date(2026, 11, 3))
    rotas_pautas(c2, sessoes, lidas)
    legislativo.pautas_e_atas(c2)
    assert lidas == [2]
    assert {r["id_fonte"] for r in lidos(c2, "sessao", 2026)} == {"atas|1", "atas|2"}
    assert {r["id_fonte"]: r["lida_em"] for r in lidos(c2, "sessao_lida", 2026)} == {"1": "2026-11-02", "2": "2026-11-03"}


def test_pautas_e_atas_completa_velha_le_tudo(tmp_path):
    sessoes = [sessao_api(1, "2026-01-01")]
    lidas = []
    c = coletor(tmp_path, hoje=date(2026, 11, 2))
    rotas_pautas(c, sessoes, lidas)
    legislativo.pautas_e_atas(c)
    c.completa = True
    legislativo.pautas_e_atas(c)
    assert lidas == [1, 1]


def test_pautas_e_atas_falha_so_e_tentada_de_novo_depois_de_7_dias(tmp_path):
    sessoes = [sessao_api(1, "2026-10-30")]
    c = coletor(tmp_path, hoje=date(2026, 11, 2))
    rotas_pautas(c, sessoes, [])

    def erro(p):
        raise RuntimeError("500")

    c.rede.rotas[comum.API + "/sessoes-plenarias/1/integra"] = erro
    legislativo.pautas_e_atas(c)
    assert any("respondeu erro" in a for a in c.avisos) and lidos(c, "sessao_lida", 2026)[0]["falha_em"] == "2026-11-02"
    lidas = []
    c2 = coletor(tmp_path, hoje=date(2026, 11, 5))
    rotas_pautas(c2, sessoes, lidas)
    legislativo.pautas_e_atas(c2)
    assert lidas == []
    c3 = coletor(tmp_path, hoje=date(2026, 11, 10))
    rotas_pautas(c3, sessoes, lidas)
    legislativo.pautas_e_atas(c3)
    assert lidas == [1]


def test_pautas_e_atas_ano_encerrado_nao_e_lido(tmp_path, monkeypatch):
    monkeypatch.setattr(legislativo, "PRIMEIRO_ANO", 2023)
    c = coletor(tmp_path, hoje=date(2026, 11, 2))
    Armazem(c.base).gravar(comum.CHAVE, [legislativo.sessao(2023, {"id": "9", "reuniao": "s9", "origem": "plenario", "tipo": "atas", "arquivos": []})])
    anos = []
    c.rede.rotas[comum.API + "/sessoes-plenarias/consulta"] = lambda p: anos.append(p["ano"]) or pagina()
    c.rede.rotas[comum.API + "/colegiado/reunioes"] = lambda p: pagina()
    legislativo.pautas_e_atas(c)
    assert 2023 not in anos and set(anos) == {2024, 2025, 2026}
    assert [r["id_fonte"] for r in lidos(c, "sessao", 2023)] == ["atas|9"]


def test_pautas_leem_os_projetos_do_documento_da_ordem_do_dia(tmp_path):
    html = "<p>1 - PL 912/2026 Autoria: Fulano</p><p>2 - Votação adiada - PLC 3/2026 Autoria: Beltrano</p><p>ementa cita PL 5/2026 no texto</p>"
    assert legislativo.projetos_do_documento(html) == [{"tipo": "PL", "numero": 912, "ano": 2026}, {"tipo": "PLC", "numero": 3, "ano": 2026}]
    c = coletor(tmp_path, hoje=date(2026, 11, 2))
    sessao = {**sessao_api(1, "2026-10-30"), "temOrdemDoDia": True, "temIntegra": False}
    rotas_pautas(c, [sessao], [])
    c.rede.rotas[comum.API + "/sessoes-plenarias/1/ordem-do-dia"] = lambda p: Resp({"txTitulo": "Ordem do dia", "urlDocumento": "https://x/ordem.html"})
    c.rede.rotas["https://x/ordem.html"] = lambda p: html.encode()
    legislativo.pautas_e_atas(c)
    (r,) = lidos(c, "sessao", 2026)
    assert r["tipo"] == "pauta" and r["detalhes"]["lidos"] == ["https://x/ordem.html"] and len(r["detalhes"]["processos"]) == 2


# ---------------------------------------------------------------- execução

def test_prazo_esgotado_guarda_o_estado_e_termina(tmp_path):
    c = Coletor(base=tmp_path / "base", hoje=HOJE, registro={}, prazo_min=0)
    assert c.rodar() == 0
    assert any("prazo esgotado" in a for a in c.avisos) and c.armazem.estado(comum.CHAVE)["etapas_falhas"] == ["deputados"]
    assert "completaEm" not in c.armazem.estado(comum.CHAVE)


def test_rodar_marca_completa_so_sem_avisos(tmp_path, monkeypatch):
    for etapa in ("remuneracao", "verba", "contratos", "regras"):
        monkeypatch.setattr(gastos, etapa, lambda c: None)
    c = coletor(tmp_path)
    c.completa = True
    c.rede.rotas[comum.DEPUTADOS_XML] = lambda p: XML_DEPUTADOS
    c.rede.rotas[comum.PARLAMENTARES_API] = lambda p: Resp(PARLAMENTARES)
    c.rede.rotas[comum.PROPOSITURAS_ZIP] = lambda p: zip_de("proposituras.xml", "<proposituras></proposituras>")
    c.rede.rotas[comum.API + "/processo"] = lambda p: pagina()
    c.rede.rotas[comum.API + "/sessoes-plenarias/consulta"] = lambda p: pagina()
    c.rede.rotas[comum.API + "/colegiado/reunioes"] = lambda p: pagina()
    for m in ("300607", "300001"):
        for mes in range(1, 13):
            c.rede.rotas[comum.PRESENCA_API.format(matricula=m, mes=mes, ano=2026)] = lambda p: Resp([])
    assert c.rodar() == 0
    assert c.avisos and c.armazem.estado(comum.CHAVE)["etapas_falhas"] == ["proposições"]
    assert "completaEm" not in c.armazem.estado(comum.CHAVE)
    c.rede.rotas[comum.PROPOSITURAS_ZIP] = lambda p: zip_de("proposituras.xml", PROPOSITURAS)
    c.rede.rotas[comum.AUTORES_ZIP] = lambda p: zip_de("documento_autor.xml", AUTORES)
    c.ligar = lambda nomes, deputados, **kw: {}
    c.avisos.clear()
    c.completa = True
    assert c.rodar() == 0
    assert not c.avisos and c.armazem.estado(comum.CHAVE)["completaEm"] == "2026-12-07" and c.completa is False


def test_contratos_do_coletor_tem_amostra_e_conferem():
    nomes = {d["nome"] for d in Coletor.CONTRATOS}
    assert nomes == {"estadual_sp_deputados", "estadual_sp_presenca", "estadual_sp_proposituras", "estadual_sp_normas", "estadual_sp_sessoes",
                     "estadual_sp_pauta_doc", "estadual_sp_reunioes", "estadual_sp_verba", "estadual_sp_folha", "estadual_sp_contratos",
                     "estadual_sp_regras"}
    for d in Coletor.CONTRATOS:
        assert d["html"](amostra(d["nome"].removeprefix("estadual_sp_"))) == ([], [])


def test_etapas_juntam_legislativo_e_concluir(tmp_path):
    nomes = [n for n, _ in Coletor(base=tmp_path / "b", hoje=HOJE, registro={}).etapas()]
    assert nomes == ["deputados", "proposições", "normas com autoria", "pautas e atas", "presença", "remuneração", "verba",
                     "contratos e atas de registro de preço", "regras da verba", "concluir"]
