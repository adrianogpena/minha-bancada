import json
from datetime import date
from pathlib import Path

import pytest

from coleta.estaduais import ms
from coleta.estaduais.ms import comum, legislativo

HOJE = date(2026, 11, 3)
FIX = Path(__file__).resolve().parent.parent / "fixtures" / "contratos"
DEPUTADOS = [
    {"id": "1", "nome": "Roberto Hashioka", "nomeCivil": "Roberto Hashioka Soler"},
    {"id": "2", "nome": "Coronel David", "nomeCivil": "Carlos Alberto David dos Santos"},
    {"id": "3", "nome": "Pedrossian Neto", "nomeCivil": "Pedro Pedrossian Neto"},
    {"id": "4", "nome": "Zeca do Pt", "nomeCivil": "José Orcírio Miranda dos Santos"},
]
DEPUTADOS_PAUTA = [
    {"id": "10", "nome": "Antonio Vaz", "nomeCivil": "Antonio Vaz"},
    {"id": "11", "nome": "Caravina", "nomeCivil": "Carlos Caravina"},
    {"id": "12", "nome": "Roberto Hashioka", "nomeCivil": "Roberto Hashioka Soler"},
    {"id": "13", "nome": "Londres Machado", "nomeCivil": "Londres Machado"},
]
ELEITOS = [{"id": "2", "nome": "Coronel David", "nomeCivil": "Carlos Alberto David dos Santos", "foto": None, "email": "d@x.com", "titular": True, "partido": "PL",
            "fonte": "https://divulgacandcontas.tse.jus.br/divulga/#/candidato/2022/2040602022/MS/2"}]


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, hoje=HOJE, deputados=DEPUTADOS_PAUTA):
    c = ms.Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    if deputados:
        c.gravar([comum.parlamentar(d, n) for n, d in enumerate(deputados)])
    return c


def registros(c, entidade, ano=None):
    return list(c.armazem.ler(c.CHAVE, entidade, ano))


def portal(monkeypatch, modulo, paginas):
    chamadas = []

    def pasta_do_portal(c, pasta):
        chamadas.append(str(pasta))
        valor = paginas[str(pasta)]
        if isinstance(valor, Exception):
            raise valor
        pastas, arquivos = valor
        return list(pastas), list(arquivos)

    monkeypatch.setattr(modulo, "pasta_do_portal", pasta_do_portal)
    return chamadas


def test_contratos_registrados_legislativo():
    assert [d["nome"] for d in legislativo.CONTRATOS_LEGISLATIVO] == ["estadual_ms_pauta", "estadual_ms_ordem_do_dia"]
    for d in legislativo.CONTRATOS_LEGISLATIVO:
        falhas, _ = d["html"](amostra(d["nome"]))
        assert falhas == [], d["nome"]


def test_ligar_apelidos_e_prefixo_sem_espaco(tmp_path):
    nomes = ["DEP. HASHIOKA", "Dep. Cel. David", "Dep.Pedrossian Neto", "Dep. Zeca do PT", "Dep. Fulano"]
    assert coletor(tmp_path).ligar(nomes, DEPUTADOS, uf="MS") == {"DEP. HASHIOKA": "1", "Dep. Cel. David": "2", "Dep.Pedrossian Neto": "3", "Dep. Zeca do PT": "4"}


def test_deputados_do_tse_viram_parlamentares(tmp_path):
    c = coletor(tmp_path, deputados=None)
    c.deputados_do_tse = lambda uf: ELEITOS if uf == "MS" else []
    legislativo.deputados(c)
    (r,) = registros(c, "parlamentar")
    assert (r["id_fonte"], r["nome"], r["nome_civil"], r["partido"], r["email"], r["casa"], r["uf"], r["legislatura"]) == (
        "2", "Coronel David", "Carlos Alberto David dos Santos", "PL", "d@x.com", "alems", "MS", "2023-2027")
    assert r["url"].endswith("/MS/2") and r["detalhes"] == {"titular": True, "ordem": 0} and r["fonte_id"] == "estaduais-ms.ms_tse"


def test_sem_eleitos_avisa_e_mantem_a_lista_anterior(tmp_path):
    c = coletor(tmp_path)
    c.deputados_do_tse = lambda uf: []
    legislativo.deputados(c)
    assert len(registros(c, "parlamentar")) == 4 and any("sem eleitos de 2022" in a for a in c.avisos)


def test_pauta_com_prazo_de_emendas_e_autores():
    blocos = legislativo.ler_pagina(amostra("estadual_ms_pauta")["html"])
    primeiro = blocos[0]
    assert primeiro["prazoEmendas"] == "2026-10-29" and "ART. 206" in primeiro["titulo"]
    assert [(p["tipo"], p["numero"], p["processo"], p["autor"]) for p in primeiro["processos"]] == [
        ("Projeto de Lei", "151", "289/2026", "Deputado ANTONIO VAZ"), ("Projeto de Resolução", "119", "285/2026", "Deputado CARAVINA")]
    assert primeiro["processos"][0]["ementa"].startswith("Declara de Utilidade Pública")
    assert any(p["autor"] == "PODER EXECUTIVO" for b in blocos for p in b["processos"])


def test_ordem_do_dia_com_fase_e_link_do_projeto():
    blocos = legislativo.ler_pagina(amostra("estadual_ms_ordem_do_dia")["html"])
    assert len(blocos) == 1 and blocos[0]["sessao"] == "2026-10-28"
    assert [(p["numero"], p["fase"]) for p in blocos[0]["processos"]] == [("354", "2ª Discussão"), ("047", "2ª Discussão"), ("268", "1ª Discussão")]
    assert blocos[0]["processos"][0]["fonte"].endswith("idProposicao=319861")


def test_itens_da_pagina_ligam_so_deputado(tmp_path):
    c = coletor(tmp_path)
    itens = legislativo.itens_da_pagina(c, legislativo.ler_pagina(amostra("estadual_ms_pauta")["html"]), comum.PAUTA_PAGINA, DEPUTADOS_PAUTA)
    chave = "pauta|Período de pauta em discussão única (ART. 206 DO RIAL)|2026-10-29"
    assert itens[chave]["idsDeputados"] == ["10", "11"] and itens[chave]["data"] is None and itens[chave]["tipo"] == "pauta"
    executivo = [p for i in itens.values() for p in i["processos"] if p["autor"] == "PODER EXECUTIVO"]
    assert executivo and all(p["idsDeputados"] == [] for p in executivo)
    ordem = legislativo.itens_da_pagina(c, legislativo.ler_pagina(amostra("estadual_ms_ordem_do_dia")["html"]), comum.ORDEM_PAGINA, DEPUTADOS_PAUTA)
    assert ordem["ordem-do-dia|2026-10-28"]["idsDeputados"] == ["12"] and ordem["ordem-do-dia|2026-10-28"]["data"] == "2026-10-28"


def test_autor_e_ementa_e_nomes_do_autor():
    assert legislativo.autor_e_ementa("Deputado X") == ("Deputado X", None)
    assert legislativo.autor_e_ementa("Deputado X - Dispõe sobre Y - Z") == ("Deputado X", "Dispõe sobre Y - Z")
    assert legislativo.nomes_do_autor("Deputadas Ana Souza e Bia Lima, Cida Reis") == ["Ana Souza", "Bia Lima", "Cida Reis"]
    assert legislativo.nomes_do_autor("PODER EXECUTIVO") == [] and legislativo.nomes_do_autor("Comissão de Saúde") == []


def test_ler_pagina_sem_linhas_e_linhas_da_pagina_vazia():
    assert legislativo.linhas_da_pagina("<html><body></body></html>") == []
    assert legislativo.ler_pagina("<html><body></body></html>") == []


def test_pautas_juntam_com_o_que_ja_foi_guardado_e_gravam_sessoes(tmp_path):
    c = coletor(tmp_path)
    paginas = {comum.PAUTA_PAGINA: amostra("estadual_ms_pauta")["html"], comum.ORDEM_PAGINA: amostra("estadual_ms_ordem_do_dia")["html"]}
    c.baixar = lambda url, **kw: paginas[url].encode("utf-8")
    antigo = {"id": "2026-10-27", "tipo": "ordem-do-dia", "titulo": "Sessão ordinária", "data": "2026-10-27", "prazoEmendas": None, "arquivos": [], "processos": [],
              "idsDeputados": [], "fonte": comum.ORDEM_PAGINA}
    comum.guardar(c, "pautas", 2026, {"coletadoEm": "2026-10-28", "fonte": comum.ORDEM_PAGINA, "itens": {"ordem-do-dia|2026-10-27": antigo}})
    legislativo.pautas(c)
    arquivo = comum.conteudo(c.armazem, "pautas", 2026)
    assert "ordem-do-dia|2026-10-27" in arquivo["itens"] and "ordem-do-dia|2026-10-28" in arquivo["itens"] and len(arquivo["itens"]) == 6
    assert arquivo["coletadoEm"] == "2026-11-03"
    sessoes = {r["id_fonte"]: r for r in registros(c, "sessao", 2026)}
    assert sessoes["ordem-do-dia|2026-10-28"]["tipo"] == "sessao" and sessoes["ordem-do-dia|2026-10-28"]["fonte_id"] == "estaduais-ms.ms_pauta"
    assert {r["tipo"] for r in sessoes.values()} == {"sessao", "pauta"}


def test_pautas_pagina_sem_projeto_levanta_e_nao_grava(tmp_path):
    c = coletor(tmp_path)
    c.baixar = lambda url, **kw: b"<html></html>"
    with pytest.raises(RuntimeError, match="sem nenhum projeto lido"):
        legislativo.pautas(c)
    assert c.armazem.anos(c.CHAVE, "sessao") == [] and c.armazem.anos(c.CHAVE, "coleta_arquivo") == []


def test_pautas_falha_de_download_propaga(tmp_path):
    c = coletor(tmp_path)

    def baixar(url, **kw):
        raise OSError("fora do ar")

    c.baixar = baixar
    with pytest.raises(OSError):
        legislativo.pautas(c)


def test_pautas_sem_deputados_gravados_avisa_e_nao_baixa(tmp_path):
    c = coletor(tmp_path, deputados=None)
    c.baixar = lambda url, **kw: pytest.fail("não deveria baixar")
    legislativo.pautas(c)
    assert any("sem deputados gravados" in a for a in c.avisos)


def test_ata_de_sessao():
    chave, ata = legislativo.item_ata("ATA ORDINÁRIA 19-08-2026", "https://x/uploads/44ae.pdf", 2026)
    assert chave == "atas|44ae" and ata["data"] == "2026-08-19" and ata["arquivos"][0]["url"] == "https://x/uploads/44ae.pdf"
    assert legislativo.item_ata("ATA ORDINÁRIA 19-08-2025", "https://x/uploads/44af.pdf", 2026)[1]["data"] is None


def test_atas_pulam_ano_encerrado_avisam_pasta_ausente_e_releem_so_recentes(monkeypatch, tmp_path):
    c = coletor(tmp_path)
    antigo = {"id": "x", "tipo": "pauta", "titulo": "Pauta", "data": None, "fonte": "f", "prazoEmendas": "2026-10-01", "arquivos": [], "processos": [], "idsDeputados": []}
    comum.guardar(c, "pautas", 2024, {"coletadoEm": "2025-01-01", "atasEm": "2025-01-01", "itens": {}})
    comum.guardar(c, "pautas", 2026, {"coletadoEm": "2026-10-20", "fonte": "f", "itens": {"k": antigo}, "atasMeses": {"2026-08": "2026-09-01", "2026-10": "2026-10-20"}})
    monkeypatch.setattr(legislativo, "ANO_INICIAL", 2024)
    monkeypatch.setattr(legislativo, "pasta_do_ano", lambda c_, raiz, ano: {2026: "P26"}.get(ano))
    chamadas = portal(monkeypatch, legislativo, {
        "P26": ([("m08", "Agosto"), ("m09", "Setembro"), ("m10", "Outubro"), ("doc", "Documentos")], []),
        "m09": ([], [("ATA ORDINARIA 15-09-2026", "https://x/uploads/aaa.pdf")]),
        "m10": ([], [("ATA ORDINARIA 07-10-2026", "https://x/uploads/bbb.pdf")])})
    legislativo.atas(c)
    assert chamadas == ["P26", "m09", "m10"]
    gravado = comum.conteudo(c.armazem, "pautas", 2026)
    assert gravado["itens"]["k"] == antigo and gravado["itens"]["atas|aaa"]["data"] == "2026-09-15" and gravado["itens"]["atas|bbb"]["data"] == "2026-10-07"
    assert gravado["atasMeses"] == {"2026-08": "2026-09-01", "2026-09": "2026-11-03", "2026-10": "2026-11-03"}
    assert gravado["atasEm"] == "2026-11-03" and gravado["fonte"] == "f"
    assert comum.conteudo(c.armazem, "pautas", 2024) == {"coletadoEm": "2025-01-01", "atasEm": "2025-01-01", "itens": {}}
    assert any("pasta de atas 2025 não achada" in a for a in c.avisos)
    atas = [r for r in registros(c, "sessao", 2026) if r["tipo"] == "ata"]
    assert sorted(r["id_fonte"] for r in atas) == ["atas|aaa", "atas|bbb"] and {r["fonte_id"] for r in atas} == {"estaduais-ms.ms_transparencia_antigo"}


def test_atas_erro_no_meio_grava_o_que_leu_e_propaga(monkeypatch, tmp_path):
    c = coletor(tmp_path)
    monkeypatch.setattr(legislativo, "ANO_INICIAL", 2026)
    monkeypatch.setattr(legislativo, "pasta_do_ano", lambda c_, raiz, ano: "P26")
    portal(monkeypatch, legislativo, {
        "P26": ([("m09", "Setembro"), ("m10", "Outubro")], []),
        "m09": ([], [("ATA 15-09-2026", "https://x/uploads/aaa.pdf")]),
        "m10": RuntimeError("portal caiu")})
    with pytest.raises(RuntimeError, match="portal caiu"):
        legislativo.atas(c)
    gravado = comum.conteudo(c.armazem, "pautas", 2026)
    assert set(gravado["itens"]) == {"atas|aaa"} and list(gravado["atasMeses"]) == ["2026-09"]
