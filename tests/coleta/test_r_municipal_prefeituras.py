import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from coleta import contratos, legado
from coleta.municipal import prefeituras
from coleta.municipal.prefeituras import ba, comum, go, sapl_municipal, sp
from coleta.municipal.prefeituras import legado as ponte
from nucleo import fontes
from nucleo.armazem import Armazem

HOJE = date(2026, 12, 7)


def coletor(tmp_path, hoje=HOJE, **kw):
    return prefeituras.Coletor(base=tmp_path / "base", hoje=hoje, registro={}, **kw)


def projetos(c, ano=None, uf=None):
    return {r["id_fonte"]: r for r in c.armazem.ler(c.CHAVE, "proposicao", ano) if uf is None or r["casa"] == comum.casa(uf)}


class Resposta:
    def __init__(self, texto="", dados=None, conteudo=b""):
        self.text, self._dados, self.content = texto, dados, conteudo

    def json(self):
        return self._dados


def test_contratos_e_etapas_registrados(tmp_path):
    assert [c["nome"] for c in prefeituras.Coletor.CONTRATOS] == [
        "splegis_promoventes", "splegis_projetos", "splegis_resumo", "splegis_tramitacao", "splegis_vetos", "splegis_leis", "go_suap"]
    fixtures = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"
    for c in prefeituras.Coletor.CONTRATOS:
        assert {"nome", "fonte", "buscar", "usados"} <= set(c)
        if c["nome"].startswith("splegis"):
            assert (fixtures / f"{c['nome']}.json").exists()
    assert [nome for nome, _ in coletor(tmp_path).etapas()] == ["AC", "RR", "RN", "PB", "SP", "BA", "GO"]
    falhas, avisos = prefeituras.conferir_go({"total": 0, "itens": []})
    assert len(falhas) == 2 and avisos == []
    assert prefeituras.conferir_go({"total": 1, "itens": [{"uuid": "a"}]})[0] == []


# ================================================================ SAPL (AC, RR, RN, PB)

class SaplFalso:
    def __init__(self, **colecoes):
        self.colecoes, self.chamadas = colecoes, []

    def __call__(self, url, params=None, **kw):
        caminho = url.split("/api/", 1)[1].strip("/")
        params = params or {}
        self.chamadas.append((caminho, dict(params)))
        itens = self.colecoes[caminho]
        if caminho == "materia/materialegislativa":
            itens = [m for m in itens if m["ano"] == params["ano"] and m["tipo"] == params["tipo"]]
        return {"results": itens, "pagination": {"next_page": None}}

    def anos_lidos(self):
        return sorted({p["ano"] for c, p in self.chamadas if c == "materia/materialegislativa"})


def sapl_pb():
    mats = [
        {"id": 1, "tipo": 1, "ano": 2026, "numero": 7, "autores": [1], "em_tramitacao": False, "resultado": "Aprovado", "ementa": " Ementa ",
         "data_apresentacao": "2026-02-01", "texto_original": "http://pb.leg.br/texto/1.pdf"},
        {"id": 2, "tipo": 1, "ano": 2026, "numero": 8, "autores": [9], "em_tramitacao": True},
        {"id": 3, "tipo": 2, "ano": 2026, "numero": 9, "autores": [1], "em_tramitacao": True},
        {"id": 4, "tipo": 3, "ano": 2026, "numero": 10, "autores": [1], "em_tramitacao": True},
        {"id": 5, "tipo": 1, "ano": 2025, "numero": 1, "autores": [1, 9], "em_tramitacao": True, "data_apresentacao": "2025-03-01"}]
    return SaplFalso(**{
        "base/autor": [{"id": 1, "nome": "Prefeito de João Pessoa", "cargo": None}, {"id": 9, "nome": "Vereador X"}],
        "materia/tipomaterialegislativa": [{"id": 1, "sigla": "PL", "descricao": "Projeto de Lei Ordinária"},
                                           {"id": 2, "sigla": "PLL", "descricao": "Projeto de Lei do Legislativo"},
                                           {"id": 3, "sigla": "REQ", "descricao": "Requerimento"}],
        "materia/materialegislativa": mats})


def test_sapl_coleta_so_projetos_do_prefeito(tmp_path):
    c = coletor(tmp_path)
    c.json = sapl_pb()
    c.prefeitura("PB")
    m = projetos(c, uf="PB")
    assert sorted(m) == ["1", "5"]
    r = m["1"]
    assert (r["tipo"], r["numero"], r["ano"], r["data"], r["ementa"], r["situacao"]) == ("PL", "7", 2026, "2026-02-01", "Ementa", "Aprovado")
    assert r["url"] == "http://pb.leg.br/texto/1.pdf".replace("http", "https") and r["fonte_id"] == "prefeituras.sapl_municipal_PB"
    assert r["detalhes"]["emTramitacao"] is False and r["detalhes"]["idsAutores"] == [1] and r["detalhes"]["tipoDescricao"] == "Projeto de Lei Ordinária"
    assert m["5"]["url"] == "https://sapl.joaopessoa.pb.leg.br/materia/5"
    assert sorted(projetos(c, 2025)) == ["5"] and sorted(projetos(c, 2026)) == ["1"]
    coletas = {(r["uf"], r["ano"]): r for r in c.armazem.ler(c.CHAVE, "coleta_arquivo")}
    assert coletas[("PB", 2026)]["coletado_em"] == "2026-12-07" and coletas[("PB", 2026)]["host"] == "sapl.joaopessoa.pb.leg.br"


def test_sapl_sem_autor_do_prefeito_levanta(tmp_path):
    c = coletor(tmp_path)
    c.json = SaplFalso(**{"base/autor": [{"id": 9, "nome": "Vereador X"}]})
    with pytest.raises(RuntimeError, match="autor do prefeito"):
        sapl_municipal.coletar(c, "PB", "h")


def test_sapl_incremental_ano_anterior_so_depois_de_sete_dias(tmp_path):
    c = coletor(tmp_path)
    c.json = sapl_pb()
    c.prefeitura("PB")
    c2 = coletor(tmp_path, hoje=HOJE + timedelta(days=6))
    c2.json = falso = sapl_pb()
    c2.prefeitura("PB")
    assert falso.anos_lidos() == [2026]
    c3 = coletor(tmp_path, hoje=HOJE + timedelta(days=7))
    c3.json = falso = sapl_pb()
    c3.prefeitura("PB")
    assert falso.anos_lidos() == [2025, 2026]


def test_sapl_troca_so_a_uf_lida(tmp_path):
    c = coletor(tmp_path)
    c.json = sapl_pb()
    c.prefeitura("PB")
    c.json = SaplFalso(**{"base/autor": [{"id": 1, "nome": "Prefeito"}],
                          "materia/tipomaterialegislativa": [{"id": 1, "sigla": "PL", "descricao": "Projeto de Lei"}],
                          "materia/materialegislativa": [{"id": 1, "tipo": 1, "ano": 2026, "numero": 1, "autores": [1]}]})
    c.prefeitura("RN")
    assert sorted(projetos(c, 2026, "PB")) == ["1"] and sorted(projetos(c, 2026, "RN")) == ["1"]
    assert sorted(projetos(c, 2025, "PB")) == ["5"]
    c.hoje = HOJE + timedelta(days=30)
    c.json = SaplFalso(**{"base/autor": [{"id": 1, "nome": "Prefeito"}],
                          "materia/tipomaterialegislativa": [{"id": 1, "sigla": "PL", "descricao": "Projeto de Lei"}],
                          "materia/materialegislativa": []})
    c.prefeitura("RN")
    assert projetos(c, 2026, "RN") == {} and sorted(projetos(c, 2026, "PB")) == ["1"]


def test_prazo_esgotado_para_as_etapas_e_avisa(tmp_path):
    c = coletor(tmp_path, prazo_min=0)
    c.json = sapl_pb()
    assert c.rodar() == 0
    assert c.estado["etapas_falhas"] == ["AC"] and any("prazo esgotado" in a and "sem rodar" in a for a in c.avisos)


def test_uma_uf_que_falha_nao_derruba_as_outras(tmp_path):
    c = coletor(tmp_path)
    c.json = lambda url, params=None, **kw: (_ for _ in ()).throw(RuntimeError("fora do ar")) if "riobranco" in url else sapl_pb()(url, params)
    c.etapas = lambda: [(uf, lambda uf=uf: c.prefeitura(uf)) for uf in ("AC", "PB")]
    c.rodar()
    assert "AC" in c.estado["etapas_falhas"] and sorted(projetos(c, uf="PB")) == ["1", "5"]


# ================================================================ SP (webservice JSON)

def test_sp_link_e_promovente(tmp_path):
    assert sp.link("PL", 5, 2026, 1).endswith("tipo=1&numero=5&ano=2026")
    assert sp.link("PLO", 5, 2026, None) is None
    c = coletor(tmp_path)
    c.json = lambda url, params=None, **kw: [{"chave": 1, "nome": "Ricardo Nunes", "tipo": {"nome": "VEREADOR"}},
                                              {"chave": 2, "nome": "RICARDO NUNES", "tipo": {"nome": "EXECUTIVO"}}]
    assert sp.promovente_id(c) == 2
    c.json = lambda url, params=None, **kw: []
    with pytest.raises(RuntimeError, match="promovente"):
        sp.promovente_id(c)


def test_sp_e_do_prefeito(tmp_path):
    c = coletor(tmp_path)
    c.json = lambda url, params=None, **kw: {"Autores": [{"Chave": 7}, {"Chave": 8}]}
    assert sp.e_do_prefeito(c, "PL", 1, 2026, 8) and not sp.e_do_prefeito(c, "PL", 1, 2026, 9)
    for vazio in (None, {}, {"Autores": None}):
        c.json = lambda url, params=None, v=vazio, **kw: v
        assert not sp.e_do_prefeito(c, "PL", 1, 2026, 8)


def ws_sp(a, consultas=None):
    def proj(t, n):
        return {"tipo": t, "numero": n, "ano": a}

    dados = {
        "PromoventesCMSPJSON": [{"chave": 3, "nome": "Ricardo Nunes", "tipo": {"nome": "EXECUTIVO"}}],
        "ProjetosEmTramitacaoPorPromoventeJSON": [proj("PL", 2)],
        "ProjetosVetadosPorPromoventeJSON": [{**proj("PL", 3), "veto": {"nome": "Veto parcial"}}],
        "LeisAprovadasPorPromoventeJSON": [{"projeto": proj("PL", 1), "numero": 18000, "publicacao": "2026-03-04T00:00:00"}],
        "ProjetosPorAnoJSON": [{**proj("PL", n), "data": f"{a}-02-01T00:00:00", "ementa": f" Ementa {n} "} for n in (1, 2, 3, 4, 5)]
                             + [{**proj("PLO", 1), "data": f"{a}-02-01T00:00:00", "ementa": "Emenda"}, {**proj("REQ", 1), "data": f"{a}-02-01T00:00:00", "ementa": "x"}],
    }

    def json(url, params=None, **kw):
        op = url.rsplit("/", 1)[1]
        if op == "ProjetoResumoJSON":
            if consultas is not None:
                consultas.append((params["Tipo"], params["Numero"]))
            do_prefeito = (params["Tipo"], params["Numero"]) in {("PL", 1), ("PL", 2), ("PL", 3), ("PL", 4)}  # PL 5 e PLO 1 são de vereadores
            return {"Autores": [{"Chave": 3 if do_prefeito else 99}]}
        return dados[op]

    return json


@pytest.fixture
def so_2026(monkeypatch):
    monkeypatch.setattr(comum, "ANO_INICIAL", 2026)


def test_sp_coletar_classifica_situacao(tmp_path, so_2026):
    c = coletor(tmp_path)
    c.json = ws_sp(2026)
    c.prefeitura("SP")
    m = projetos(c, 2026, "SP")
    assert m["PL-1-2026"]["situacao"] == "Virou lei (Lei 18.000, publicada em 2026-03-04)"
    assert m["PL-2-2026"]["situacao"] == "Em tramitação" and m["PL-2-2026"]["detalhes"]["emTramitacao"] is True
    assert m["PL-3-2026"]["situacao"] == "Veto parcial"
    assert m["VET-PL-3-2026"]["tipo"] == "VET" and m["VET-PL-3-2026"]["situacao"] == "Veto parcial do prefeito"
    assert m["PL-4-2026"]["situacao"].startswith("Fora de tramitação")
    assert "PL-5-2026" not in m and "PLO-1-2026" not in m          # autoria de outro promovente
    assert not any("REQ" in k for k in m)                         # tipo não monitorado
    assert m["PL-1-2026"]["ementa"] == "Ementa 1" and m["PL-1-2026"]["data"] == "2026-02-01"
    assert m["PL-1-2026"]["url"].endswith("tipo=1&numero=1&ano=2026") and m["PL-1-2026"]["fonte_id"] == "prefeituras.splegis_consulta"
    assert len(list(c.armazem.ler(c.CHAVE, "visto", 2026))) == 6   # PL 1-5 e PLO 1 já consultados; REQ nunca


def test_sp_segunda_execucao_so_consulta_projetos_novos(tmp_path, so_2026):
    c = coletor(tmp_path)
    c.json = ws_sp(2026)
    c.prefeitura("SP")
    consultas = []
    c2 = coletor(tmp_path)
    c2.json = ws_sp(2026, consultas)
    c2.prefeitura("SP")
    assert consultas == []   # nada novo: tudo veio de "vistos"
    assert sorted(projetos(c2, 2026, "SP")) == ["PL-1-2026", "PL-2-2026", "PL-3-2026", "PL-4-2026", "VET-PL-3-2026"]


# ================================================================ BA (Scriptcase)

def linha_html(prop, ementa, sit, par="PARM123"):
    return (f'<TR  class="scGridFieldOdd"><td><span id="id_sc_field_proposicao_1">{prop}</span></td>'
            f'<td><span id="id_sc_field_pro_ementa_1">{ementa}</span></td><td><span id="id_sc_field_sit_nome_futuro_1">{sit}</span></td>'
            f"<td><a onclick=\"nm_gp_submit5('/cl/prop_interna_tram/', '/cl/prop_interna/', '{par}', 'x')\">h</a></td></TR>")


def resp_grade(*linhas):
    return {"setValue": [{"field": "sc_grid_body", "value": "".join(linhas)}]}


def test_ba_limpar_e_campo():
    assert ba.limpar("<b>A&amp;B</b>\n  c") == "A&B c"
    assert ba.campo('x id="id_sc_field_pro_ementa_9">Ementa <i>y</i></span>', "pro_ementa") == "Ementa y"
    assert ba.campo("sem campo", "x") == ""


def test_ba_linhas():
    r = ba.linhas(resp_grade(linha_html("PLE-12/2025", "Dispõe &amp; tal", "Em tramitação"), linha_html("VTO-1/2025", "Veto", "Armazenado", par="P2")))
    assert r == [{"prop": "PLE-12/2025", "ementa": "Dispõe & tal", "situacao": "Em tramitação", "parametros": "PARM123"},
                 {"prop": "VTO-1/2025", "ementa": "Veto", "situacao": "Armazenado", "parametros": "P2"}]


def test_ba_iso():
    assert ba.iso("05/03/2025") == "2025-03-05"


def movs(*itens):
    return [{"data": "01/01/2025", "situacao": s, "observacao": o, "link": None} for s, o in itens]


def test_ba_situacao():
    m = movs(("Arquivado", ""), ("Sancionado", "LEI Nº 9.800/2025 PUBLICADO NO DOM"), ("Aprovado", ""))
    assert ba.situacao("PL", m, "Armazenado") == "Sancionado (Lei 9.800/2025)"
    assert ba.situacao("PL", movs(("Sancionado", "sem número")), "Armazenado") == "Sancionado"
    assert ba.situacao("PL", movs(("Retirado pelo autor", "")), "Armazenado") == "Retirado pelo prefeito"
    assert ba.situacao("PL", movs(("Arquivado", "")), "Armazenado") == "Arquivado"
    assert ba.situacao("PL", movs(("Protocolado", "")), "Em comissão") == "Em comissão"
    assert ba.situacao("PL", movs(("Protocolado", "")), "") == "Protocolado"
    assert ba.situacao("PL", [], "") == ""
    assert ba.situacao("VET", movs(("Arquivado", "")), "Armazenado") == "Armazenado"   # veto: usa a grade


def test_ba_ajax_usa_post_com_a_sessao(tmp_path):
    c = coletor(tmp_path)
    enviado = {}
    c.post = lambda url, data=None, **kw: enviado.update(url=url, data=data) or Resposta(dados={"ok": 1})
    assert ba.ajax(c, ba.BASE, "42", "rec", "51") == {"ok": 1}
    assert enviado["url"] == ba.BASE + "index.php" and enviado["data"] == {"nmgp_opcao": "ajax_navigate", "script_case_init": "42", "opc": "rec", "parm": "51"}


def test_ba_coletar_ponta_a_ponta(tmp_path, monkeypatch):
    monkeypatch.setattr(comum, "ANO_INICIAL", 2026)
    grade = resp_grade(linha_html("PLE-10/2026", "Ementa dez", "Armazenado", "A"), linha_html("PLE-9/2021", "antigo", "x", "B"),
                       linha_html("XYZ-1/2026", "tipo desconhecido", "x", "C"))
    grade["setValue"].append({"field": "sc_grid_toobar_bot", "value": "sm_counter_total'>3<"})
    c = coletor(tmp_path)
    c.get = lambda url, **k: Resposta('name="script_case_init" value="42"')
    monkeypatch.setattr(ba, "ajax", lambda c_, url, sci, opc, parm: grade)
    chamados = []
    monkeypatch.setattr(ba, "historico", lambda c_, par: chamados.append(par) or [
        {"data": "03/02/2026", "situacao": "Anexado integra", "observacao": "", "link": "http://pdf"}, {"data": "01/02/2026", "situacao": "Protocolado", "observacao": "", "link": None},
        {"data": "01/02/2026", "situacao": "Sancionado", "observacao": "LEI Nº 100/2026 PUBLICADO", "link": None}][::-1])
    c.prefeitura("BA")
    assert chamados == ["A"]   # só projetos de ANO_INICIAL em diante e de tipos conhecidos
    r = projetos(c, 2026, "BA")["PLE-10/2026"]
    assert r["tipo"] == "PL" and r["numero"] == "10" and r["data"] == "2026-02-01" and r["detalhes"]["linkTexto"] == "http://pdf" and r["url"] == "http://pdf"
    assert r["situacao"] == "Sancionado (Lei 100/2026)" and r["detalhes"]["emTramitacao"] is False


def test_ba_coletar_total_divergente_levanta(tmp_path, monkeypatch):
    grade = resp_grade(linha_html("PLE-1/2000", "x", "x"))
    grade["setValue"].append({"field": "sc_grid_toobar_bot", "value": "sm_counter_total'>5<"})
    c = coletor(tmp_path)
    c.get = lambda url, **k: Resposta('name="script_case_init" value="42"')
    monkeypatch.setattr(ba, "ajax", lambda c_, url, sci, opc, parm: grade if opc != "rec" else resp_grade())
    with pytest.raises(RuntimeError, match="lidos 1 de 5"):
        c.prefeitura("BA")
    assert projetos(c) == {}


# ================================================================ GO (SUAP, HTML)

def bloco_go(uuid, assunto, interessados, criado, situacao):
    return (f'<div class="general-box"><a href="/processo_eletronico/visualizar_processo/{uuid}/">p</a>'
            f"<dt>Assunto:</dt><dd>{assunto}</dd><dt>Interessados:</dt><dd>{interessados}</dd>"
            f"<dt>Data de criação:</dt><dd>{criado}</dd><span class=\"status status-publico\">Público</span>"
            f'<span class="status status-ok">{situacao}</span></div>')


def pagina_go(total, *blocos):
    return f"<p>Total de {total} itens</p>" + "".join(blocos)


def coletor_go(tmp_path, monkeypatch, paginas):
    monkeypatch.setattr(go, "cadeia_confiavel", lambda: Path("cadeia.pem"))
    c = coletor(tmp_path)
    c.get = lambda url, params=None, **k: Resposta(paginas[(params["ano"], params["page"])])
    return c


def test_go_situacao():
    assert [go.situacao(s) for s in ("Finalizado", "Anexado", "", "Em análise")] == ["Processo finalizado na Câmara", "Anexado a outro processo", "Em trâmite", "Em análise"]


@pytest.mark.parametrize("assunto,esperado", [
    ("Projeto de Lei nº 463/2026 - Dispõe", ("Projeto de Lei", "463", "2026", "Dispõe")),
    ("Projeto de Lei Complementar n. 5/26 - X", ("Projeto de Lei Complementar", "5", "26", "X")),
    ("Projeto de Emenda à Lei Orgânica nº 1/2025 - Y", ("Projeto de Emenda à Lei Orgânica", "1", "2025", "Y")),
])
def test_go_regex_assunto(assunto, esperado):
    assert go.ASSUNTO.match(assunto).groups() == esperado


def test_go_coletar(tmp_path, monkeypatch):
    monkeypatch.setattr(comum, "ANO_INICIAL", 2026)
    c = coletor_go(tmp_path, monkeypatch, {
        (2026, 1): pagina_go(4,
                             bloco_go("a1", "Projeto de Lei nº 10/2026 - Ementa A", "Prefeito de Goiânia", "10/03/2026", "Finalizado"),
                             bloco_go("a2", "Projeto de Lei nº 11/2026 - de vereador", "Vereador X", "10/03/2026", "")),
        (2026, 2): pagina_go(4,
                             bloco_go("a3", "Projeto de Lei Complementar nº 2/26 - Ementa C", "Prefeito de Goiânia", "11/03/2026", ""),
                             bloco_go("a4", "Projeto de Lei nº 10/2026 - Ementa A (reapresentado)", "Prefeito de Goiânia", "01/03/2026", "Anexado")),
        (2026, 3): pagina_go(4)})
    c.prefeitura("GO")
    m = projetos(c, 2026, "GO")
    assert sorted(m) == ["PL-10-2026", "PLC-2-2026"]
    assert m["PL-10-2026"]["data"] == "2026-03-01" and m["PL-10-2026"]["situacao"] == "Anexado a outro processo"   # fica o mais antigo
    assert m["PLC-2-2026"]["detalhes"]["emTramitacao"] is True and m["PLC-2-2026"]["url"].endswith("/a3/")
    assert str(c.CADEIAS["suap.camaragyn.go.gov.br"]) == "cadeia.pem"


def test_go_leitura_incompleta_levanta(tmp_path, monkeypatch):
    monkeypatch.setattr(comum, "ANO_INICIAL", 2026)
    c = coletor_go(tmp_path, monkeypatch, {(2026, 1): pagina_go(3, bloco_go("a1", "Projeto de Lei nº 1/2026 - X", "Prefeito de Goiânia", "10/03/2026", "")),
                                           (2026, 2): pagina_go(3)})
    with pytest.raises(RuntimeError, match="lidos 1 de 3"):
        c.prefeitura("GO")


def test_go_cadeia_junta_certifi_e_letsencrypt():
    texto = go.cadeia_confiavel().read_text(encoding="ascii")
    assert go.CADEIA.read_text(encoding="ascii") in texto and texto.count("BEGIN CERTIFICATE") > 10


# ================================================================ ida e volta do legado

def antigo():
    def sapl(i, ano, tramitando=False):
        return {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": i, "ano": ano, "dataApresentacao": f"{ano}-02-01", "ementa": "E",
                "situacao": "Em tramitação" if tramitando else "Aprovado", "emTramitacao": tramitando,
                "linkTexto": "https://pb.leg.br/t.pdf" if i == 1 else None, "idsAutores": [1, 2]}

    sp_item = {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": 1, "ano": 2026, "dataApresentacao": "2026-02-01", "ementa": "Um", "situacao": "Em tramitação",
               "emTramitacao": True, "linkTexto": f"https://{sp.HOST}/Pesquisa/IndexDetalhado?tipo=1&numero=1&ano=2026"}
    base_go = {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": 3, "ano": 2025, "dataApresentacao": "2026-01-05", "ementa": "Três",
               "situacao": "Em trâmite", "emTramitacao": True, "linkTexto": "https://suap.camaragyn.go.gov.br/processo_eletronico/visualizar_processo/u1/"}
    return {
        "PB/prefeitura_2026.json": {"coletadoEm": "2026-12-06", "host": "sapl.joaopessoa.pb.leg.br", "materias": {"11": sapl(1, 2026, True), "12": sapl(2, 2026)}},
        "PB/prefeitura_2025.json": {"coletadoEm": "2026-12-01", "host": "sapl.joaopessoa.pb.leg.br", "materias": {"5": sapl(3, 2025)}},
        "RN/prefeitura_2026.json": {"coletadoEm": "2026-12-06", "host": "sapl.natal.rn.leg.br", "materias": {}},
        "SP/prefeitura_2026.json": {
            "coletadoEm": "2026-12-06", "host": sp.HOST,
            "materias": {"PL-1-2026": sp_item, "VET-PL-1-2026": {**sp_item, "tipo": "VET", "tipoDescricao": "Veto parcial", "situacao": "Veto parcial do prefeito"}},
            "vistos": [["PL", 1, 2026], ["PL", 2, 2026], ["PLO", 1, 2026]],
            "enviados": {"PL-1-2026": {k: sp_item[k] for k in ("tipo", "numero", "ano", "dataApresentacao", "ementa")}}},
        "BA/prefeitura_2026.json": {"coletadoEm": "2026-12-06", "host": ba.HOST, "materias": {
            "PLE-10/2026": {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": 10, "ano": 2026, "dataApresentacao": None, "ementa": "Dez",
                            "situacao": "", "emTramitacao": False, "linkTexto": None}}},
        "GO/prefeitura_2026.json": {"coletadoEm": "2026-12-06", "host": go.HOST, "materias": {"PL-3-2025": base_go}},
    }


def gravar_antigo(raiz, conteudo):
    for nome, dados in conteudo.items():
        arq = raiz / "municipais" / nome
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")


def test_legado_ida_e_volta(tmp_path):
    original = antigo()
    gravar_antigo(tmp_path / "dados", original)
    armazem = Armazem(tmp_path / "base")
    assert armazem.gravar("prefeituras", list(ponte.migrar(tmp_path / "dados"))) > 0
    assert sorted(armazem.anos("prefeituras", "proposicao")) == [2025, 2026]
    ponte.exportar(tmp_path / "base", tmp_path / "saida")
    for nome, dados in original.items():
        assert json.loads((tmp_path / "saida" / "municipais" / nome).read_text(encoding="utf-8")) == dados, nome


def test_legado_descoberto_pela_base(tmp_path):
    nomes = [m.__name__ for m in legado.modulos_legado(fontes.carregar())]
    assert "coleta.municipal.prefeituras.legado" in nomes
    gravar_antigo(tmp_path / "dados", antigo())
    armazem = Armazem(tmp_path / "base")
    assert legado.migrar_tudo(tmp_path / "dados", armazem, {"prefeituras": fontes.carregar()["prefeituras"]})["prefeituras"] > 0
