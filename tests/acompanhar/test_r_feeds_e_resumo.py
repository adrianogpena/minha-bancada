import xml.etree.ElementTree as ET

from acompanhar import email as r
from acompanhar import eventos, feeds

DIA = "2026-11-03"


def ev(titulo, local="BR", categoria="nova", politicos=None, ordem=0, **extra):
    return eventos.para_evento({"local": local, "categoria": categoria, "titulo": titulo, "politicos": politicos, **extra}, DIA, ordem)


def dep(n, uf="SP"):
    return {"codigo": f"dep:{n}", "nome": f"Dep {n}", "pagina": f"deputado.html?id={n}", "uf": uf}


def prop(tipo="PL", n=1, deps=(), uf=None, **extra):
    return ev(f"{tipo} {n}/2025", politicos=[dep(d, uf or "SP") for d in deps] or None, uf=uf, texto="Dispõe sobre algo", **extra)


# ---------------------------------------------------------------- resumo (e-mail)

def test_cortar():
    assert r.cortar("a  b\n c") == "a b c"
    assert r.cortar("x" * 200, 10) == "x" * 9 + "…"
    assert r.cortar(None) == ""


def test_dia_dos_fatos_e_link_historico():
    assert r.dia_dos_fatos("2026-11-03") == "2026-11-02"
    assert r.dia_dos_fatos("2026-01-01") == "2025-12-31"
    assert r.dia_da_coleta("2026-11-02") == "2026-11-03"
    url = r.link_historico("2026-11-02", ["UF:SP"], "semana")
    assert url == "https://minha-bancada.pages.dev/historico.html?dia=2026-11-03&periodo=semana&locais=UF:SP"


def test_link_historico_de_br_nao_filtra_local_e_federal_filtra_br():
    assert "locais" not in r.link_historico("2026-10-25", {"BR"})
    assert r.link_historico("2026-10-25", {"FEDERAL"}).endswith("&locais=BR")


def test_linhas_vazio():
    assert r.linhas([]) == []


def test_linhas_camara_destaca_tipos_e_resume_resto():
    lista = [prop("PL"), prop("PEC", 2), prop("REQ", 3), prop("REQ", 4), prop("INC", 5)]
    secoes = dict(r.linhas(lista))
    titulo = "Câmara dos Deputados — 5 proposições novas"
    assert titulo in secoes
    itens = secoes[titulo]
    assert itens[0].startswith("PL 1/2025")
    assert itens[-1] == "Outros: 2 REQ, 1 INC"


def test_linhas_limita_itens_listados():
    (_, itens), = r.linhas([prop("PL", i) for i in range(r.LIMITE + 5)])
    assert itens[-1] == "…e mais 5 projetos"


def test_linhas_senado_executivo_votacoes_e_tse():
    pres = [{"codigo": "pres", "nome": "Presidência da República"}]
    lista = [ev(f"Matéria {i} do Senado") for i in range(3)]
    lista += [ev("MPV 1/2025", politicos=pres, texto="x"), ev("PL 2/2025", categoria="situacao", politicos=pres, mudanca=["Aguardando", "Sancionada"])]
    lista += [ev("PL 4/2026 (votação nominal)", local="UF:SP", categoria="votacao", resumo="Aprovada")]
    lista += [ev("Fulano, Deputado (X), eleição de 2026", local="UF:SP", categoria="eleicao", resumo="Passou a constar como Eleito")]
    secoes = dict(r.linhas(lista))
    assert "Senado — 3 matérias novas" in secoes
    assert "Executivo — 1 novo, 1 com nova situação" in secoes
    assert "Votações da Assembleia SP — 1 votação" in secoes
    assert "TSE — 1 registro de eleitos" in secoes
    assert "PL 2/2025: Aguardando → Sancionada" in secoes["Executivo — 1 novo, 1 com nova situação"]
    assert [t for t, _ in r.linhas(lista)][0] == "Senado — 3 matérias novas"


def test_linhas_estaduais_governo_e_capital_por_uf():
    gov = [{"codigo": "gov:SP", "nome": "Governo estadual (SP)"}]
    lista = [ev("PL 1/2026", local="UF:SP", texto="e"), ev("PL 2/2026", local="UF:SP", politicos=gov), ev("PL 3/2026", local="MUN:RJ", politicos=[{"codigo": "pref:RJ", "nome": "Prefeitura"}]),
             ev("PL 4/2026", local="UF:SP", categoria="situacao", mudanca=["A", "B"])]
    titulos = [t for t, _ in r.linhas(lista)]
    assert titulos == ["Assembleia SP — 1 nova, 1 com nova situação", "Governo do estado SP, projetos enviados à Assembleia — 1 nova", "Câmara da capital RJ — 1 nova"]


def test_lote_conta_a_quantidade():
    lote = ev("40 registros de baixa relevância", categoria="lote", quantidade=40, titulos=["REQ 1/2026"])
    (titulo, itens), = r.linhas([lote, prop("PL", 1)])
    assert titulo == "Câmara dos Deputados — 41 proposições novas"
    assert "40 registros de baixa relevância" in itens


def test_resumo_curto_e_longo():
    lista = [prop("PL", 1), prop("PL", 2), ev("Matéria 1 do Senado")]
    assert r.resumo_curto(lista) == "Câmara 2 · Senado 1"
    assert r.resumo_longo(lista) == "Câmara dos Deputados: 2 proposições novas · Senado: 1 matéria nova"
    assert r.resumo_longo([]) == ""
    assert r.resumo_curto([ev("PL 1/2026", local="UF:SP"), ev("PL 2/2026", local="UF:SP")]) == "Assembleia SP 2"
    assert r.resumo_curto([ev("PL 1/2026", local="UF:SP"), ev("PL 2/2026", local="UF:RJ")]) == "Assembleia 2"
    muitos = [prop("PL", 1), ev("Matéria 1 do Senado"), ev("PL 1/2026", local="UF:SP"), ev("PL 1/2026", local="MUN:SP")]
    assert r.resumo_curto(muitos) == "Câmara 1 · Senado 1 · Assembleia SP 1 · +1"


def test_montar_sem_novidades():
    h, t = r.montar([], "Título")
    assert t == "Nenhum dado novo nesta execução."


def test_montar_escapa_html_e_inclui_rodape():
    h, t = r.montar([ev("PL 1/2025", texto="<script>alert(1)</script>")], "Resumo <b>", ("<p>rodape</p>", "texto-rodape"))
    assert "<script>" not in h and "&lt;script&gt;" in h
    assert "&lt;b&gt;" in h
    assert "<p>rodape</p>" in h
    assert t.endswith("texto-rodape")
    assert "https://minha-bancada.pages.dev/" in t


def test_mensagem(monkeypatch):
    monkeypatch.setenv("SMTP_USUARIO", "de@exemplo.org")
    m = r.mensagem("Assunto", "para@exemplo.org", "<p>oi</p>", "oi", {"List-Unsubscribe": "<x>"})
    assert m["Subject"] == "Assunto" and m["To"] == "para@exemplo.org" and m["From"] == "de@exemplo.org"
    assert m["List-Unsubscribe"] == "<x>"
    assert m.get_body(("plain",)).get_content().strip() == "oi"
    assert "<p>oi</p>" in m.get_body(("html",)).get_content()


def ministro(**extra):
    return ev("RIC 3/2026", categoria="ministro", resumo="Resposta recebida (Saúde)", texto="Solicita informações ao Ministro da Saúde", mudanca=["Sem resposta", "Respondido no prazo"],
              politicos=[dep(5), {"codigo": "min:saude", "nome": "Fulano", "cargo": "Ministro de Estado da Saúde"}], **extra)


def test_ministros_no_resumo():
    lista = [ministro()]
    (titulo, itens), = r.linhas(lista)
    assert titulo == "Ministros — 1 novidade"
    assert itens[0].startswith("Fulano, Ministro de Estado da Saúde — RIC 3/2026: Resposta recebida (Saúde)")
    assert "Ministros 1" in r.resumo_curto(lista)


# ---------------------------------------------------------------- feeds

def test_arquivo_troca_dois_pontos():
    assert feeds.arquivo("UF:SP") == "UF-SP.xml"
    assert feeds.arquivo("dep:123") == "dep-123.xml"


def test_vazio():
    assert feeds.vazio([])
    assert not feeds.vazio([prop()])


def test_selecionar_federal_leva_camara_senado_e_ministros():
    lista = [prop(deps=[1]), prop(n=2, deps=[2]), ev("Matéria 1 do Senado"), ev("PL 1/2026", local="UF:SP")]
    assert [e.titulo for e in feeds.selecionar(lista, {"FEDERAL"})] == ["PL 1/2025", "PL 2/2025", "Matéria 1 do Senado"]


def test_selecionar_deputado_especifico():
    lista = [prop(deps=[1]), prop(n=2, deps=[2]), ev("Matéria 1 do Senado")]
    assert [e.titulo for e in feeds.selecionar(lista, {"dep:2"})] == ["PL 2/2025"]


def test_selecionar_uf_inclui_bancada_federal_do_estado():
    lista = [prop(deps=[1], uf="SP"), prop(n=2, deps=[2], uf="RJ"), ev("PL 9/2026", local="UF:SP"), ev("PL 8/2026", local="UF:RJ")]
    assert [e.titulo for e in feeds.selecionar(lista, {"UF:SP"})] == ["PL 1/2025", "PL 9/2026"]


def test_selecionar_uf_pega_coautor_de_outro_estado():
    e = ev("PL 7/2026", politicos=[dep(1, "SP"), dep(2, "RJ")], uf="SP")
    assert feeds.selecionar([e], {"UF:RJ"}) == [e]
    assert feeds.selecionar([e], {"UF:SP"}) == [e]


def test_selecionar_br_junta_tudo_menos_eleitos():
    lista = [prop(deps=[1]), ev("PL 9/2026", local="UF:RJ"), ev("Eleito", local="UF:SP", categoria="eleicao")]
    assert [e.titulo for e in feeds.selecionar(lista, {"BR"})] == ["PL 1/2025", "PL 9/2026"]
    assert feeds.selecionar(lista, {"UF:SP"}) == lista[:1]


def test_selecionar_estado_deputado_estadual_governo_e_capital():
    est = {"codigo": "est:SP:77", "nome": "Estadual"}
    gov = {"codigo": "gov:SP", "nome": "Governo"}
    lista = [ev("PL 1/2026", local="UF:SP", politicos=[est]), ev("PL 2/2026", local="UF:SP", politicos=[gov]), ev("PL 3/2026", local="UF:RJ"),
             ev("PL 4/2026", local="MUN:SP", politicos=[{"codigo": "pref:SP", "nome": "Prefeitura"}])]
    titulos = lambda regras: [e.titulo for e in feeds.selecionar(lista, regras)]   # noqa: E731
    assert titulos({"UF:SP"}) == ["PL 1/2026", "PL 2/2026"]
    assert titulos({"est:SP:77"}) == ["PL 1/2026"]
    assert titulos({"est:SP:99"}) == []
    assert titulos({"gov:SP"}) == ["PL 2/2026"]
    assert titulos({"MUN:SP"}) == ["PL 4/2026"]
    assert titulos({"pref:SP"}) == ["PL 4/2026"]


def test_selecionar_presidencia_so_com_pres_ou_br():
    lista = [ev("PL 1/2025", politicos=[{"codigo": "pres", "nome": "Presidência"}])]
    assert len(feeds.selecionar(lista, {"pres"})) == 1
    assert feeds.selecionar(lista, {"UF:SP"}) == []


def test_item_e_feed_sao_xml_valido_e_escapam():
    it = feeds.item("A & B", "2026-01-02", "UF:SP", "corpo <x>")
    xml = feeds.feed("UF:SP", "Estado: <SP>", [it])
    raiz = ET.fromstring(xml)
    assert raiz.tag == "rss"
    assert raiz.find("channel/item/title").text == "A & B"
    assert raiz.find("channel/item/guid").text == "minha-bancada-UF:SP-2026-01-02"
    assert raiz.find("channel/item/link").text.startswith("https://minha-bancada.pages.dev/historico.html?dia=2026-01-03")
    assert raiz.find("channel/link").text == "https://minha-bancada.pages.dev/informado.html"
    assert "<SP>" in raiz.find("channel/title").text
    assert "2026" in raiz.find("channel/item/pubDate").text


def test_ministros_nos_feeds_do_ministro_e_federais():
    lista = [ministro(uf="SP")]
    assert feeds.selecionar(lista, {"FEDERAL"}) == lista
    assert feeds.selecionar(lista, {"BR"}) == lista
    assert feeds.selecionar(lista, {"min:saude"}) == lista
    assert feeds.selecionar(lista, {"min:fazenda"}) == []
    assert feeds.selecionar(lista, {"dep:5"}) == lista
