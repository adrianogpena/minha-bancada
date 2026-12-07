import json
from pathlib import Path

from coleta.adaptadores import ckan, eloweb, pncp, sapl, suap

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "contratos"


def amostra(nome):
    return json.loads((FIXTURES / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


class Resposta:
    def __init__(self, dado=None, texto="", conteudo=b"", status=200):
        self.dado, self.text, self.content, self.status_code = dado, texto, conteudo, status

    def json(self):
        return self.dado


class ColetorFalso:
    def __init__(self, resposta):
        self.resposta, self.chamadas = resposta, []

    def get(self, url, **kw):
        self.chamadas.append((url, kw))
        return self.resposta(url, kw)

    def json(self, url, **kw):
        return self.get(url, **kw).json()

    def baixar(self, url, **kw):
        return self.get(url, **kw).content


def test_sapl_pagina_e_compacta_materias():
    tipos_amostra = amostra("sapl_tipomateria")
    materias = amostra("sapl_materia")
    tipos_amostra["pagination"]["next_page"] = None
    materias["pagination"]["next_page"] = None
    coletor = ColetorFalso(lambda url, kw: Resposta(tipos_amostra if "tipomateria" in url else materias))
    tipos = sapl.tipos_materia(coletor, "sapl.exemplo.leg.br")
    assert coletor.chamadas[0][0] == "https://sapl.exemplo.leg.br/api/materia/tipomaterialegislativa/"
    assert coletor.chamadas[0][1]["params"] == {"page": 1, "page_size": 100}
    assert tipos
    lidas = list(sapl.paginar(coletor, "sapl.exemplo.leg.br", "materia/materialegislativa", ano=2026))
    assert len(lidas) == len(materias["results"])
    compacta = sapl.compactar_materia(lidas[0], tipos)
    assert set(compacta) == {"tipo", "tipoDescricao", "numero", "ano", "dataApresentacao", "ementa", "situacao", "emTramitacao",
                             "linkTexto", "idsAutores"}
    assert compacta["linkTexto"] is None or compacta["linkTexto"].startswith("https://")
    assert sapl.situacao({"em_tramitacao": True}) == "Em tramitação"
    assert sapl.situacao({"resultado": " "}) == "Tramitação encerrada"


def test_pncp_registros_e_itens(monkeypatch):
    monkeypatch.setattr(pncp.time, "sleep", lambda s: None)
    contratos = amostra("estadual_se_pncp")["contratos"]
    paginas = {1: {"data": contratos, "totalPaginas": 2}, 2: {"data": [], "totalPaginas": 2}}
    coletor = ColetorFalso(lambda url, kw: Resposta(paginas[kw["params"]["pagina"]]))
    lidos = pncp.registros(coletor, "contratos", "12345678000195", 2026)
    assert lidos == contratos
    assert coletor.chamadas[0][1]["params"]["cnpjOrgao"] == "12345678000195"
    assert coletor.chamadas[0][1]["params"]["dataInicial"] == "20260101"
    itens = pncp.itens_do_orgao("alese", lidos, ano=2026)
    assert len(itens) == len([c for c in contratos if c.get("numeroControlePNCP")])
    assert itens[0].tipo == "contrato" and itens[0].fonte_id == "alese" and itens[0].ano == 2026
    assert itens[0].id_fonte == sorted(c["numeroControlePNCP"] for c in contratos)[0]
    sem_conteudo = ColetorFalso(lambda url, kw: Resposta(status=204))
    assert pncp.registros(sem_conteudo, "atas", "12345678000195", 2026) == []
    ata = pncp.itens_do_orgao("alese", [], [{"numeroControlePNCPAta": "12345678000195-1-5/2026-2", "numeroAtaRegistroPreco": "7",
                                              "objetoContratacao": "Objeto", "cancelado": True}])[0]
    assert ata.tipo == "ata" and ata.detalhes["situacao"] == "Cancelada"
    assert ata.url == "https://pncp.gov.br/app/atas/12345678000195/2026/5/2"


def test_ckan_package_show_e_csv():
    pacote = amostra("estadual_es_ckan")
    coletor = ColetorFalso(lambda url, kw: Resposta(pacote))
    resultado = ckan.package_show(coletor, "https://dados.es.gov.br/", "portal")
    assert coletor.chamadas[0][0] == "https://dados.es.gov.br/api/3/action/package_show"
    assert coletor.chamadas[0][1]["params"] == {"id": "portal"}
    assert resultado["resources"]
    texto = "ano;valor;órgão\n2026;10,5;Assembleia\n"
    csv_coletor = ColetorFalso(lambda url, kw: Resposta(conteudo=texto.encode("cp1252")))
    linhas = ckan.recurso_csv(csv_coletor, "https://dados.es.gov.br/a.csv")
    assert linhas == [{"ano": "2026", "valor": "10,5", "órgão": "Assembleia"}]
    assert ckan.recurso_csv(csv_coletor, "https://dados.es.gov.br/a.csv", encoding="latin-1")[0]["órgão"] == "Assembleia"


def test_eloweb_pagina_contratos():
    base = amostra("estadual_mt_contratos")
    paginas = {0: {"content": base["content"][:1], "last": False}, 1: {"content": base["content"][1:], "last": True}}
    coletor = ColetorFalso(lambda url, kw: Resposta(paginas[kw["params"]["page"]]))
    lidos = eloweb.contratos(coletor, 2026)
    assert lidos == base["content"]
    url, kw = coletor.chamadas[0]
    assert url == f"{eloweb.API}/contratos"
    assert kw["headers"] == {"Accept": "application/json", "entidade": "1", "exercicio": "2026"}
    assert kw["params"]["size"] == eloweb.CONTRATOS_POR_PAGINA
    assert eloweb.link_arquivo(9, 2026) == f"{eloweb.API}/files/arquivo/9?entidade=1&exercicio=2026"
    assert eloweb.arquivos_do_contrato(ColetorFalso(lambda u, k: Resposta({})), 2026, "120") == []


def test_suap_le_a_pagina_de_processos():
    corpo = ('<div class="general-box"><a href="/processo_eletronico/visualizar_processo/'
             'abc-123/">x</a><dl><dt>Assunto:</dt><dd>Projeto de Lei  n&ordm; 1/2026 - Ementa</dd>'
             '<dt>Interessados:</dt><dd>Prefeito de Goiânia</dd><dt>Data de criação:</dt><dd>02/01/2026</dd></dl>'
             '<span class="status status-ok">Finalizado</span></div>')
    html_pagina = f"<p>Total de 1 itens</p>{corpo}"
    coletor = ColetorFalso(lambda url, kw: Resposta(texto=html_pagina))
    total, itens = suap.pagina(coletor, 2026, 1)
    assert total == 1
    assert itens == [{"uuid": "abc-123", "assunto": "Projeto de Lei nº 1/2026 - Ementa", "interessados": "Prefeito de Goiânia",
                      "criado": "02/01/2026", "situacao": "Finalizado"}]
    assert suap.todos(coletor, 2026) == itens
    assert coletor.chamadas[0][1]["params"]["interessado"] == "Prefeito"
    assert suap.link_processo("abc-123") == f"{suap.PROCESSO}abc-123/"
