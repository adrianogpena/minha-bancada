import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais import df
from coleta.estaduais.df import comum, legislativo
from nucleo.armazem import Armazem

HOJE = date(2026, 12, 1)
FIX = Path(contratos.SCRIPTS).parent / "tests" / "fixtures" / "contratos"
DEPUTADOS = [{"id": "1", "nome": "Chico Vigilante", "nomeCivil": "Francisco Domingos dos Santos"},
             {"id": "2", "nome": "Doutora Jane", "nomeCivil": "Jane Klebia do Nascimento Silva Reis"},
             {"id": "3", "nome": "Robério Negreiros", "nomeCivil": "Robério Bandeira de Negreiros Filho"}]
ELEITOS = [{"id": "2", "nome": "Doutora Jane", "nomeCivil": "Jane Klebia do Nascimento Silva Reis", "foto": None, "email": "j@x.com", "titular": True, "partido": "PT",
            "fonte": "https://divulgacandcontas.tse.jus.br/divulga/#/candidato/2022/2040602022/DF/2"}]


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, hoje=HOJE, deputados=DEPUTADOS):
    c = df.Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    if deputados:
        c.gravar([comum.parlamentar(d, n) for n, d in enumerate(deputados)])
    return c


def registros(c, entidade, ano=None):
    return list(c.armazem.ler(c.CHAVE, entidade, ano))


class Resposta:
    def __init__(self, corpo):
        self.corpo = corpo

    def json(self):
        return self.corpo


class Ple:
    """PLE falso: `lista` {tipo: [itens]}; `documentos` {idProposicao: [documentos]}; guarda as chamadas."""

    def __init__(self, lista, documentos=None, total=None):
        self.lista, self.documentos, self.total, self.chamadas = lista, documentos or {}, total, []

    def __call__(self, url, json=None, **kw):
        self.chamadas.append((url.split("?")[0], json))
        if url.startswith(comum.FILTRO_PLE):
            itens = self.lista.get(json["tipoProposicao"], [])
            return Resposta({"content": itens, "totalElements": len(itens) if self.total is None else self.total, "totalPages": 1 if itens else 0})
        if "idProposicao" in json:
            return Resposta({"content": self.documentos.get(json["idProposicao"], [])})
        return Resposta({"content": [], "totalElements": 0, "totalPages": 0})

    def de(self, prefixo):
        return [c for c in self.chamadas if c[0] == prefixo]


# ---------------------------------------------------------------- deputados

def test_deputados_do_tse_viram_parlamentares(tmp_path):
    c = coletor(tmp_path, deputados=None)
    c.deputados_do_tse = lambda uf: ELEITOS if uf == "DF" else []
    legislativo.deputados(c)
    (r,) = registros(c, "parlamentar")
    assert (r["id_fonte"], r["nome"], r["nome_civil"], r["partido"], r["email"], r["casa"], r["uf"], r["legislatura"]) == (
        "2", "Doutora Jane", "Jane Klebia do Nascimento Silva Reis", "PT", "j@x.com", "cldf", "DF", "2023-2026")
    assert r["url"].endswith("/DF/2") and r["detalhes"] == {"titular": True, "ordem": 0}


def test_sem_eleitos_avisa_e_mantem_a_lista_anterior(tmp_path):
    c = coletor(tmp_path)
    c.deputados_do_tse = lambda uf: []
    legislativo.deputados(c)
    assert len(registros(c, "parlamentar")) == 3 and any("sem eleitos" in a for a in c.avisos)


# ---------------------------------------------------------------- proposições

def test_autores_ple_separa_deputados_e_deixa_orgaos_de_fora():
    assert legislativo.autores_ple("Deputado Pepa, Deputada Doutora Jane, Deputado Pepa") == ["Deputado Pepa", "Deputada Doutora Jane"]
    assert legislativo.autores_ple("Deputado Martins Machado, Mesa Diretora") == ["Deputado Martins Machado"]
    assert legislativo.autores_ple("Deputado João Cardoso ") == ["Deputado João Cardoso"]
    assert legislativo.autores_ple("Poder Executivo") == []
    assert legislativo.autores_ple("Comissão de Economia, Orçamento e Finanças") == []
    assert legislativo.autores_ple(None) == []


def test_itens_proposicoes_ple_so_com_deputado_distrital(tmp_path):
    base = amostra("estadual_df_proposicoes")["content"][0]
    itens = [{**base, "id": 1, "autoria": "Deputada Doutora Jane, Deputado Robério Negreiros"},
             {**base, "id": 2, "autoria": "Poder Executivo", "siglaNumeroAno": "PL 9/2026"},
             {**base, "id": 3, "autoria": "Deputado Robério Negreiros", "siglaNumeroAno": "PL 40876"}]
    materias, ligados = legislativo.itens_proposicoes_ple(coletor(tmp_path, deputados=None), itens, DEPUTADOS, {1: comum.PAGINA_DOCUMENTO_PLE + "7"})
    assert list(materias) == ["1"]
    m = materias["1"]
    assert (m["tipo"], m["tipoDescricao"], m["numero"], m["ano"]) == ("PL", "Projeto de Lei", 2541, 2026)
    assert m["idsDeputados"] == ["2", "3"] and m["idsAutores"] == ["Deputada Doutora Jane", "Deputado Robério Negreiros"]
    assert m["linkTexto"] == m["fonte"] == "https://ple.cl.df.gov.br/#/visualizar-documento/7" and m["emTramitacao"] is None
    assert ligados == {"Deputada Doutora Jane": "2", "Deputado Robério Negreiros": "3"}


def test_proposicao_guarda_autores_ligados_e_detalhes():
    m = {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": 5, "ano": 2026, "dataApresentacao": "2026-03-01", "ementa": "E", "situacao": "Em análise",
         "emTramitacao": None, "linkTexto": "https://l", "idsAutores": ["Deputado A", "Deputado B"], "idsDeputados": ["9"], "fonte": "https://l"}
    p = comum.proposicao(5, m, {"Deputado A": "9"})
    assert p.id_fonte == "5" and p.numero == "5" and p.data == "2026-03-01"
    assert [(a.nome, a.id_fonte) for a in p.autores] == [("Deputado A", "9"), ("Deputado B", None)]
    assert p.detalhes["idsDeputados"] == ["9"] and p.detalhes["linkTexto"] == "https://l"


def test_proposicoes_confere_total_e_nao_busca_link_de_novo(tmp_path):
    base = amostra("estadual_df_proposicoes")["content"][0]
    c = coletor(tmp_path)
    ple = Ple({"Projeto de Lei": [{**base, "id": 1, "autoria": "Deputado Robério Negreiros"}]},
              {1: [{"id": 50, "idProposicao": 1, "nomeTipoDocumento": "Despacho"}, {"id": 40, "idProposicao": 1, "nomeTipoDocumento": "Projeto de Lei"}]})
    c.post = ple
    legislativo.proposicoes(c)
    assert Armazem(tmp_path / "base").anos(comum.CHAVE, "coleta_arquivo") == [2023, 2024, 2025, 2026]
    (p,) = registros(c, "proposicao", 2026)
    assert p["detalhes"]["linkTexto"].endswith("/visualizar-documento/40") and p["fonte_id"] == comum.F_PROPOSICOES and p["autores"][0]["id_fonte"] == "3"
    ple.chamadas.clear()
    legislativo.proposicoes(c)
    assert not ple.de(comum.DOCUMENTOS_PLE) and ple.de(comum.FILTRO_PLE)
    assert comum.encerrado(c, "materias", 2023) and not comum.encerrado(c, "materias", 2025)


def test_proposicoes_ano_encerrado_nao_e_lido_de_novo(tmp_path):
    c = coletor(tmp_path)
    ple = Ple({})
    c.post = ple
    legislativo.proposicoes(c)
    anos_lidos = {j["ano"] for _, j in ple.de(comum.FILTRO_PLE)}
    assert anos_lidos == {2023, 2024, 2025, 2026}
    ple.chamadas.clear()
    legislativo.proposicoes(c)
    assert {j["ano"] for _, j in ple.de(comum.FILTRO_PLE)} == {2025, 2026}
    ple.chamadas.clear()
    c.hoje = HOJE + timedelta(days=365)
    legislativo.proposicoes(c)
    assert {j["ano"] for _, j in ple.de(comum.FILTRO_PLE)} == {2026, 2027}


def test_lista_incompleta_mantem_o_arquivo_anterior(tmp_path):
    base = amostra("estadual_df_proposicoes")["content"][0]
    c = coletor(tmp_path)
    c.post = Ple({"Projeto de Lei": [{**base, "id": 1, "autoria": "Deputado Robério Negreiros"}]}, {1: [{"id": 40, "idProposicao": 1, "nomeTipoDocumento": "Projeto de Lei"}]})
    legislativo.proposicoes(c)
    antes = registros(c, "proposicao", 2026)
    assert antes
    c.post = Ple({"Projeto de Lei": []}, total=3)
    legislativo.proposicoes(c)
    assert registros(c, "proposicao", 2026) == antes and any("lista incompleta" in a for a in c.avisos)


def test_filtro_por_tipo_ignorado_vira_aviso(tmp_path):
    base = amostra("estadual_df_proposicoes")["content"][0]
    c = coletor(tmp_path)
    c.post = Ple({tipo: [{**base, "id": 1, "tipoProposicao": "Outro", "autoria": "Deputado Robério Negreiros"}] for tipo in legislativo.TIPOS_PLE})
    legislativo.proposicoes(c)
    assert not registros(c, "proposicao") and any("filtro por tipo ignorado" in a for a in c.avisos)


def test_muitos_links_faltando_leem_a_lista_de_documentos(tmp_path):
    c = coletor(tmp_path)
    faltam = [{"id": n, "tipoProposicao": "Projeto de Lei"} for n in range(legislativo.LINKS_UM_A_UM + 1)]

    def post(url, json=None, **kw):
        if url.startswith(comum.DOCUMENTOS_PLE) and "idTipoDocumento" in json:
            docs = [{"id": 900 + n, "idProposicao": n} for n in range(len(faltam))] if json["idTipoDocumento"] == legislativo.TIPOS_DOCUMENTO_PLE[0] else []
            return Resposta({"content": docs, "totalElements": len(docs), "totalPages": 1 if docs else 0})
        pytest.fail("link um a um")

    c.post = post
    links = legislativo.links_documentos_ple(c, faltam)
    assert links[0] == comum.PAGINA_DOCUMENTO_PLE + "900" and len(links) == len(faltam)


def test_post_repete_em_erro_de_rede_e_desiste_na_terceira(tmp_path, monkeypatch):
    monkeypatch.setattr(legislativo.time, "sleep", lambda s: None)
    c = coletor(tmp_path)
    tentativas = []

    def post(url, **kw):
        tentativas.append(url)
        if len(tentativas) < 3:
            raise OSError("caiu")
        return Resposta({"ok": 1})

    c.post = post
    assert legislativo._post_ple(c, "https://x", {}) == {"ok": 1} and len(tentativas) == 3
    tentativas.clear()
    c.post = lambda url, **kw: (_ for _ in ()).throw(OSError("fora"))
    with pytest.raises(OSError):
        legislativo._post_ple(c, "https://x", {})


def test_prazo_esgotado_nao_vira_aviso_de_ano(tmp_path):
    c = coletor(tmp_path)

    def post(url, **kw):
        raise PrazoEsgotado("prazo de coleta esgotado")

    c.post = post
    with pytest.raises(PrazoEsgotado):
        legislativo.proposicoes(c)
    assert not c.avisos


def test_sem_deputados_gravados_proposicoes_so_avisam(tmp_path):
    c = coletor(tmp_path, deputados=None)
    c.post = lambda url, **kw: pytest.fail("sem rede")
    legislativo.proposicoes(c)
    assert any("sem deputados" in a for a in c.avisos)
