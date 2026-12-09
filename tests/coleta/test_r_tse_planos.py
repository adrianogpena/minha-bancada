import zipfile
from datetime import date

import pytest
from apoio_r_tse_zip import zip_csv

from coleta.tse import planos as pacote
from coleta.tse.planos import leitura

HOJE = date(2026, 12, 9)
SQ1, SQ2 = "280000000001", "280000000002"
SQG = "250000000010"
SUMARIO = ("ÍNDICE DIRETRIZES PARA O PROGRAMA ..... 6 1. FORTALECER A DEMOCRACIA E O ESTADO ........ 15 2. COMBATER AS DESIGUALDADES ......... 18 "
           "3. PROTEGER A VIDA COM UMA SEGURANÇA PÚBLICA ..... 26 4. GARANTIR O DIREITO À EDUCAÇÃO ...... 30 "
           "5. AMPLIAR O ACESSO À CUL TURA E AO ESPORTE ..... 40 6. DEFENDER A SOBERANIA DO BRASIL ........ 77")
COLUNAS = ["SQ_CANDIDATO", "NR_TURNO", "DS_CARGO", "NM_CANDIDATO", "SG_PARTIDO", "DS_SIT_TOT_TURNO", "CD_ELEICAO", "SG_UF"]


def cand(sq, nome, sit, turno=1, cargo="PRESIDENTE", uf="BR"):
    return dict(zip(COLUNAS, [sq, turno, cargo, nome, "ABC", sit, "6258", uf], strict=True))


def test_eixos_do_sumario_le_numero_titulo_e_pagina():
    eixos = leitura.eixos_do_sumario(SUMARIO)
    assert [e["numero"] for e in eixos] == [1, 2, 3, 4, 5, 6]
    assert eixos[0] == {"numero": 1, "titulo": "Fortalecer a democracia e o estado", "pagina": 15}
    assert eixos[4]["titulo"] == "Ampliar o acesso à cultura e ao esporte"
    assert eixos[5]["titulo"] == "Defender a soberania do Brasil"


def test_eixos_do_sumario_recusa_lista_curta_ou_fora_de_ordem():
    assert leitura.eixos_do_sumario("1. UM ..... 3 2. DOIS ..... 5 3. TRÊS ..... 7") == []
    fora = "1. A ..... 9 2. B ..... 5 3. C ..... 7 4. D ..... 8 5. E ..... 10"
    assert leitura.eixos_do_sumario(fora) == []
    assert leitura.eixos_do_sumario("sem sumário nenhum") == []


def test_planos_do_zip_ignora_leiame(tmp_path):
    caminho = tmp_path / "p.zip"
    with zipfile.ZipFile(caminho, "w") as z:
        z.writestr("BR/2026BR280002542548_01.pdf", b"pdf")
        z.writestr("AC/2026AC10002532492_01.pdf", b"pdf")
        z.writestr("BR/leiame.pdf", b"outro")
    assert [(sq, nome) for sq, nome, _ in leitura.planos_do_zip(caminho)] == [("280002542548", "BR/2026BR280002542548_01.pdf"),
                                                                              ("10002532492", "AC/2026AC10002532492_01.pdf")]


@pytest.fixture
def coletor(tmp_path, monkeypatch):
    c = pacote.Coletor(base=tmp_path / "base", anos=[2026], cache=tmp_path / "cache", hoje=HOJE, registro={})
    candidatos = [cand(SQ1, "ANA UM", "2º TURNO"), cand(SQ1, "ANA UM", "ELEITO", turno=2), cand(SQ2, "BIA DOIS", "NÃO ELEITO"),
                  cand("280000000003", "DEPUTADO", "ELEITO", cargo="DEPUTADO FEDERAL"),
                  cand(SQG, "GUTO", "ELEITO", cargo="GOVERNADOR", uf="SP")]
    chamadas = []

    def servidor(url):
        caminho = tmp_path / "servidor" / url.rsplit("/", 1)[-1]
        caminho.parent.mkdir(parents=True, exist_ok=True)
        uf = url.rsplit("_", 1)[-1][:2]
        with zipfile.ZipFile(caminho, "w") as z:
            z.writestr(f"{uf}/leiame.pdf", b"l")
            if uf == "BR":
                z.writestr("BR/2026BR280000000001_01.pdf", b"x")
                z.writestr("BR/2026BR280000000002_01.pdf", b"y")
                z.writestr("BR/2026BR280000000009_01.pdf", b"z")
            if uf == "SP":
                z.writestr(f"SP/2026SP{SQG}_02.pdf", b"anexo")
                z.writestr(f"SP/2026SP{SQG}_01.pdf", b"x")
        return caminho.read_bytes()

    def baixar(url, **kw):
        chamadas.append(url)
        caminho = tmp_path / "servidor" / url.rsplit("/", 1)[-1]
        caminho.parent.mkdir(parents=True, exist_ok=True)
        zip_csv(caminho, {"consulta_cand_2026_BRASIL.csv": candidatos})
        return caminho.read_bytes()

    def tamanho_remoto(url, **kw):
        if url not in chamadas:
            chamadas.append(url)
        return len(servidor(url))

    def faixa(url, ini, fim, **kw):
        return servidor(url)[ini:fim + 1]

    monkeypatch.setattr(c, "baixar", baixar)
    monkeypatch.setattr(c, "tamanho_remoto", tamanho_remoto)
    monkeypatch.setattr(c, "faixa", faixa)
    monkeypatch.setattr(leitura, "ler_pdf", lambda b: (10, leitura.eixos_do_sumario(SUMARIO) if b == b"x" else []))
    c.chamadas = chamadas
    return c


def ler(c):
    return {r["id_fonte"]: r for r in c.armazem.ler("tse-planos", "plano_governo", 2026)}


def test_grava_um_plano_por_candidato_com_resultado_do_ultimo_turno(coletor):
    coletor.planos()
    planos = ler(coletor)
    assert set(planos) == {SQ1, SQ2, SQG}
    ana = planos[SQ1]
    assert (ana["cargo"], ana["uf"], ana["nome"], ana["situacao"]) == ("PRESIDENTE", "BR", "ANA UM", "ELEITO")
    assert ana["url"] == "https://divulgacandcontas.tse.jus.br/divulga/#/candidato/2026/6258/BR/280000000001"
    assert ana["detalhes"]["paginas"] == 10 and len(ana["detalhes"]["eixos"]) == 6
    assert planos[SQ2]["detalhes"]["eixos"] == []
    guto = planos[SQG]
    assert (guto["cargo"], guto["uf"], guto["situacao"], guto["url"].split("/")[-2]) == ("GOVERNADOR", "SP", "ELEITO", "SP")
    assert (guto["detalhes"]["partes"], guto["detalhes"]["paginas"], len(guto["detalhes"]["eixos"])) == (2, 20, 6)
    assert guto["detalhes"]["arquivo"].endswith("_01.pdf")
    assert not list((coletor.cache).glob("*.zip"))


def test_ano_ja_gravado_nao_baixa_de_novo(coletor):
    coletor.planos()
    coletor.salvar_estado()
    seguinte = pacote.Coletor(base=coletor.base, anos=[2026], cache=coletor.cache, hoje=HOJE, registro={})
    seguinte.baixar, seguinte.tamanho_remoto, seguinte.faixa = coletor.baixar, coletor.tamanho_remoto, coletor.faixa
    coletor.chamadas.clear()
    seguinte.planos()
    assert coletor.chamadas == []


def test_versao_nova_refaz(coletor, monkeypatch):
    coletor.planos()
    coletor.chamadas.clear()
    monkeypatch.setattr(pacote, "VERSAO", pacote.VERSAO + 1)
    coletor.planos()
    assert len(coletor.chamadas) == 2 + 1   # consulta_cand, BR e SP (só as UFs com candidato)


def test_sem_candidato_a_presidente_avisa_e_nao_grava(tmp_path, monkeypatch):
    c = pacote.Coletor(base=tmp_path / "base", anos=[2026], cache=tmp_path / "cache", hoje=HOJE, registro={})
    monkeypatch.setattr(c, "baixar", lambda url, **kw: (zip_csv(tmp_path / "x.zip", {"c_BRASIL.csv": [cand("280000000003", "X", "ELEITO", cargo="DEPUTADO FEDERAL")]}),
                                                         (tmp_path / "x.zip").read_bytes())[1])
    c.planos()
    assert ler(c) == {}
    assert any("nenhum candidato a presidente" in a for a in c.avisos)


def test_arquivo_remoto_le_so_o_pedido(tmp_path):
    caminho = tmp_path / "z.zip"
    with zipfile.ZipFile(caminho, "w") as z:
        z.writestr("AC/2024AC10000000001_01.pdf", b"a" * 100000)
        z.writestr("AC/2024AC10000000002_01.pdf", b"b" * 100000)
    dados = caminho.read_bytes()
    pedidos = []

    def buscar(ini, fim):
        pedidos.append((ini, fim))
        return dados[ini:fim + 1]

    remoto = leitura.ArquivoRemoto(len(dados), buscar)
    achados = list(leitura.planos_do_zip(remoto, {"10000000002"}))
    assert [(sq, len(c)) for sq, _, c in achados] == [("10000000002", 100000)]
    assert sum(fim - ini + 1 for ini, fim in pedidos) < len(dados) * 0.6


def test_prefeito_so_do_eleito_com_o_municipio(tmp_path, monkeypatch):
    c = pacote.Coletor(base=tmp_path / "base", anos=[2024], cache=tmp_path / "cache", hoje=HOJE, registro={})
    linhas = [{**cand("10000000001", "EVA", "ELEITO", cargo="PREFEITO", uf="AC"), "SG_UE": "01023", "NM_UE": "PORTO ACRE"},
              {**cand("10000000002", "OTO", "NÃO ELEITO", cargo="PREFEITO", uf="AC"), "SG_UE": "01023", "NM_UE": "PORTO ACRE"}]
    monkeypatch.setattr(c, "baixar", lambda url, **kw: (zip_csv(tmp_path / "x.zip", {"consulta_cand_2024_BRASIL.csv": linhas}), (tmp_path / "x.zip").read_bytes())[1])
    pedidos = []
    with zipfile.ZipFile(tmp_path / "ac.zip", "w") as z:
        z.writestr("AC/2024AC10000000001_01.pdf", b"x")
        z.writestr("AC/2024AC10000000002_01.pdf", b"y")
    dados = (tmp_path / "ac.zip").read_bytes()
    monkeypatch.setattr(c, "tamanho_remoto", lambda url, **kw: len(dados))
    monkeypatch.setattr(c, "faixa", lambda url, ini, fim, **kw: (pedidos.append(url), dados[ini:fim + 1])[1])
    monkeypatch.setattr(leitura, "ler_pdf", lambda b: (30, []))
    c.planos()
    planos = list(c.armazem.ler("tse-planos", "plano_governo", 2024))
    assert [(p["id_fonte"], p["cargo"], p["uf"], p["ue"], p["municipio"], p["situacao"]) for p in planos] == [
        ("10000000001", "PREFEITO", "AC", "01023", "PORTO ACRE", "ELEITO")]
    assert all(u.endswith("proposta_governo_2024_AC.zip") for u in pedidos)
