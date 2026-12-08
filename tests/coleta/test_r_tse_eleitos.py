import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from apoio_r_tse_zip import zip_csv

from coleta import contratos
from coleta.tse import eleitos as pacote
from coleta.tse.eleitos import leitura as t
from coleta.tse.eleitos.legado import exportar

HOJE = date(2026, 12, 7)
CAND = t.COLUNAS
FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "contratos"


def cand(sq, cargo, sit, nr, nome, ue="71072", uf="SP", turno=1, **extra):
    base = {"SQ_CANDIDATO": sq, "NR_TURNO": turno, "DS_CARGO": cargo, "DS_SIT_TOT_TURNO": sit, "SG_UF": uf, "SG_UE": ue, "NM_UE": "SÃO PAULO",
            "NR_CANDIDATO": nr, "NM_CANDIDATO": nome, "NM_URNA_CANDIDATO": nome, "SG_PARTIDO": "ABC", "DT_NASCIMENTO": "03/02/1980",
            "DS_GENERO": "FEMININO", "DS_GRAU_INSTRUCAO": "SUPERIOR COMPLETO", "DS_OCUPACAO": "ADVOGADO",
            "DS_EMAIL": "FULANO@EXEMPLO.COM", "CD_ELEICAO": "619", "SG_FEDERACAO": "#NULO#", "NM_COLIGACAO": "UNIÃO DE TODOS"}
    base.update(extra)
    return {c: base.get(c, "#NULO#") for c in CAND}


def candidaturas():
    return [
        cand("1", "PREFEITO", "ELEITO", "10", "JOSÉ DA SILVA"),
        cand("2", "VICE-PREFEITO", "ELEITO", "10", "MARIA DE SOUZA"),
        cand("3", "PREFEITO", "NÃO ELEITO", "20", "PEDRO PERDEU"),
        cand("4", "VEREADOR", "ELEITO POR QP", "12345", "ANA DOS SANTOS"),
        cand("5", "VEREADOR", "SUPLENTE", "12999", "SUPLENTE UM"),
        cand("6", "VEREADOR", "NÃO ELEITO", "12888", "SEM VOTOS"),
        cand("7", "PREFEITO", "2º TURNO", "30", "CARLOS PRIMEIRO", ue="01392", uf="AC", turno=1),
        cand("7", "PREFEITO", "ELEITO", "30", "CARLOS PRIMEIRO", ue="01392", uf="AC", turno=2),
        cand("8", "PREFEITO", "NÃO ELEITO", "40", "DANIEL SEGUNDO", ue="01392", uf="AC", turno=2),
    ]


def votos_2024():
    return [{"DS_CARGO": c, "NR_TURNO": n, "SG_UE": ue, "SQ_CANDIDATO": sq, "QT_VOTOS_NOMINAIS_VALIDOS": q, "DT_ELEICAO": d}
            for c, n, ue, sq, q, d in [
                ("Prefeito", 1, "71072", "1", "300", "06/10/2024"), ("Prefeito", 1, "71072", "1", "100", "06/10/2024"),
                ("Prefeito", 1, "71072", "3", "600", "06/10/2024"), ("Vereador", 1, "71072", "4", "50", "06/10/2024"),
                ("Prefeito", 2, "01392", "7", "1000", "27/10/2024"), ("Prefeito", 2, "01392", "8", "3000", "27/10/2024")]]


def bens_2024():
    return [{"SQ_CANDIDATO": sq, "DS_TIPO_BEM_CANDIDATO": tipo, "DS_BEM_CANDIDATO": desc, "VR_BEM_CANDIDATO": v}
            for sq, tipo, desc, v in [("1", "CASA", "Casa na praia", "250.000,50"), ("1", "VEÍCULO", "Carro", "50.000,00"), ("6", "X", "não eleito", "1,00")]]


def redes_2024():
    return [{"SQ_CANDIDATO": sq, "DS_URL": u} for sq, u in
            [("1", "instagram.com/jose"), ("1", "instagram.com/jose"), ("1", "@so_usuario"), ("4", "https://x.com/ana")]]


class Servidor:
    """Troca `baixar` e `get` do coletor por ZIPs sintéticos: {trecho da URL: linhas do CSV}."""

    def __init__(self, tmp_path, monkeypatch, coletor):
        self.tmp_path = tmp_path
        self.arquivos: dict[str, list[dict]] = {}
        self.baixados: list[str] = []
        self.modificado = "Sun, 25 Oct 2026 15:37:01 GMT"
        monkeypatch.setattr(coletor, "baixar", self.baixar)
        monkeypatch.setattr(coletor, "get", self.cabecalho)

    def baixar(self, url, **kw):
        for chave, linhas in self.arquivos.items():
            if chave in url:
                self.baixados.append(url)
                caminho = self.tmp_path / "servidor" / f"{chave}_{len(self.baixados)}.zip"
                zip_csv(caminho, {f"{chave}_BRASIL.csv": linhas})
                return caminho.read_bytes()
        raise RuntimeError(f"404 {url}")

    def cabecalho(self, url, **kw):
        modificado = self.modificado

        class Resposta:
            headers = {"Last-Modified": modificado}

            def close(self):
                pass

        return Resposta()


def novo(tmp_path, monkeypatch, anos, **kw):
    kw.setdefault("hoje", HOJE)
    kw.setdefault("registro", {})
    c = pacote.Coletor(base=tmp_path / "base", anos=anos, cache=tmp_path / "cache", **kw)
    return c, Servidor(tmp_path, monkeypatch, c)


def ler(c, ano):
    return {r["id_fonte"]: r for r in c.armazem.ler("tse-eleitos", "eleito", ano)}


@pytest.mark.parametrize("v,esperado", [
    ("  texto ", "texto"), ("", None), (None, None), ("#NULO#", None), ("#NULO", None),
    ("-1", None), ("-3", None), ("-4", None), ("#NE", None), ("#NE#", None), ("0", "0"),
])
def test_limpo(v, esperado):
    assert t.limpo(v) == esperado


@pytest.mark.parametrize("v,esperado", [
    ("1.234,56", 1234.56), ("1234.5", 1234.5), ("0,5", 0.5), ("", 0.0), (None, 0.0), ("abc", 0.0), ("12", 12.0),
])
def test_numero(v, esperado):
    assert t.numero(v) == esperado


def test_titulo_e_frase():
    assert t.titulo("SÃO JOSÉ DOS CAMPOS") == "São José dos Campos"
    assert t.titulo("DE OLHO") == "De Olho"
    assert t.titulo("") == "" and t.titulo(None) is None
    assert t.frase("SUPERIOR COMPLETO") == "Superior completo"
    assert t.frase("") == "" and t.frase(None) is None


@pytest.mark.parametrize("v,esperado", [
    ("https://instagram.com/fulano", "https://instagram.com/fulano"),
    ("instagram.com/fulano", "https://instagram.com/fulano"),
    ("@fulano.com/x", "https://fulano.com/x"),
    ("@fulano", None),
    ("#NULO#", None),
    ("", None),
    (None, None),
    ("texto solto", None),
])
def test_url_rede(v, esperado):
    assert t.url_rede(v) == esperado


def test_linhas_csv_le_latin1_com_ponto_e_virgula(tmp_path):
    z = tmp_path / "x.zip"
    zip_csv(z, {"a_SP.csv": [{"NM": "JOSÉ", "UF": "SP"}]})
    assert list(t.linhas_csv(z)) == [{"NM": "JOSÉ", "UF": "SP"}]


def test_linhas_csv_prefere_arquivo_brasil(tmp_path):
    z = tmp_path / "x.zip"
    zip_csv(z, {"a_SP.csv": [{"NM": "x"}], "a_BRASIL.csv": [{"NM": "y"}]})
    assert list(t.linhas_csv(z)) == [{"NM": "y"}]


def test_coletar_ano_2024_completo(tmp_path, monkeypatch):
    c, s = novo(tmp_path, monkeypatch, [2024])
    s.arquivos.update({"consulta_cand_2024": candidaturas(), "votacao_candidato_munzona_2024": votos_2024(),
                       "bem_candidato_2024": bens_2024(), "rede_social_candidato_2024": redes_2024()})
    c.coletar_ano(2024)
    r = ler(c, 2024)
    assert set(r) == {"1", "2", "4", "7"}

    destino = tmp_path / "dados"
    exportar(tmp_path / "base", destino)
    por_uf = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (destino / "tse" / "2024").glob("[A-Z][A-Z].json")}
    assert set(por_uf) == {"SP", "AC"}
    sp = {e["sequencial"]: e for e in por_uf["SP"]}
    assert set(sp) == {"1", "2", "4"}

    prefeito = sp["1"]
    assert prefeito["nome"] == "José da Silva" and prefeito["cargo"] == "PREFEITO" and prefeito["situacao"] == "eleito"
    assert prefeito["municipio"] == "São Paulo" and prefeito["nascimento"] == "1980-02-03" and prefeito["email"] == "fulano@exemplo.com"
    assert prefeito["instrucao"] == "Superior completo" and prefeito["federacao"] is None
    assert prefeito["votos"] == [{"turno": 1, "data": "2024-10-06", "votos": 400, "percentual": 40.0}]
    assert prefeito["totalBens"] == 300000.5 and prefeito["bens"][0] == ["Casa", "Casa na praia", 250000.5]
    assert prefeito["redes"] == ["https://instagram.com/jose"]
    assert r["1"]["url"].endswith("/2024/619/SP/1") and r["1"]["fonte_id"] == "tse-eleitos.tse_consulta_cand"

    vice = sp["2"]
    assert vice["sequencialChapa"] == "1" and vice["titular"] == "José da Silva" and vice["situacao"] == "eleito"
    assert vice["votos"][0]["votos"] == 400

    assert sp["4"]["situacao"] == "eleito" and sp["4"]["votos"][0]["votos"] == 50 and sp["4"]["redes"] == ["https://x.com/ana"]
    ac = {e["sequencial"]: e for e in por_uf["AC"]}
    assert set(ac) == {"7"}
    assert ac["7"]["votos"] == [{"turno": 2, "data": "2024-10-27", "votos": 1000, "percentual": 25.0}]

    marca = json.loads((destino / "tse" / "2024" / "_coleta.json").read_text())
    assert marca["versao"] == pacote.VERSAO and marca["eleitos"] == 4
    assert not c.precisa_coletar(2024)


def test_zips_ficam_no_cache_e_sao_limpos(tmp_path, monkeypatch):
    c, s = novo(tmp_path, monkeypatch, [2024])
    s.arquivos["consulta_cand_2024"] = candidaturas()
    c.rodar()
    assert not (tmp_path / "cache" / "tse" / "consulta_cand_2024.zip").exists()
    assert (tmp_path / "base" / "tse-eleitos" / "eleito" / "2024.jsonl").exists()


def test_falha_nas_partes_opcionais_nao_impede_salvar(tmp_path, monkeypatch):
    c, s = novo(tmp_path, monkeypatch, [2024])
    s.arquivos["consulta_cand_2024"] = candidaturas()
    c.coletar_ano(2024)
    assert len(c.avisos) >= 3
    r = ler(c, 2024)
    assert set(r) == {"1", "2", "4", "7"} and all(not x["detalhes"]["votos"] and x["detalhes"]["totalBens"] == 0 for x in r.values())


def test_sem_eleitos_avisa_e_nao_grava(tmp_path, monkeypatch):
    c, s = novo(tmp_path, monkeypatch, [2024])
    s.arquivos["consulta_cand_2024"] = [cand("1", "PREFEITO", "NÃO ELEITO", "10", "X")]
    assert c.rodar() == 0
    assert any("Nenhum eleito" in a for a in c.avisos)
    assert not list((tmp_path / "base" / "tse-eleitos").glob("eleito/*.jsonl"))


def test_colunas_ausentes_avisam(tmp_path, monkeypatch):
    c, s = novo(tmp_path, monkeypatch, [2022])
    s.arquivos["consulta_cand_2022"] = [{"SQ_CANDIDATO": "1", "DS_CARGO": "PREFEITO"}]
    c.rodar()
    assert any("Colunas ausentes" in a for a in c.avisos)


def test_so_cargos_2018_somente_federais(tmp_path, monkeypatch):
    c, s = novo(tmp_path, monkeypatch, [2018])
    s.arquivos["consulta_cand_2018"] = [cand("1", "SENADOR", "ELEITO", "123", "SENA DOR", uf="PE", ue="PE"),
                                        cand("2", "DEPUTADO FEDERAL", "ELEITO", "1234", "DEP FED", uf="PE", ue="PE"),
                                        cand("3", "DEPUTADO ESTADUAL", "ELEITO", "12345", "DEP EST", uf="PE", ue="PE")]
    s.arquivos["votacao_candidato_munzona_2018"] = [{"DS_CARGO": "Senador", "NR_TURNO": 1, "SG_UE": "PE", "SQ_CANDIDATO": "1",
                                                     "QT_VOTOS_NOMINAIS_VALIDOS": "5000", "DT_ELEICAO": "07/10/2018"}]
    c.coletar_ano(2018)
    r = ler(c, 2018)
    assert {x["cargo"] for x in r.values()} == {"DEPUTADO FEDERAL", "SENADOR"}
    assert r["1"]["detalhes"]["votos"][0]["votos"] == 5000 and r["1"]["detalhes"]["bens"] == [] and r["1"]["detalhes"]["totalBens"] is None
    assert not any("bem_candidato" in u for u in s.baixados)


def test_vice_substituido_fica_com_o_registro_mais_recente(tmp_path, monkeypatch):
    c, s = novo(tmp_path, monkeypatch, [2024])
    s.arquivos["consulta_cand_2024"] = [cand("1", "PREFEITO", "ELEITO", "10", "TITULAR"),
                                        cand("2", "VICE-PREFEITO", "SUBSTITUÍDO", "10", "VICE ANTIGO"),
                                        cand("9", "VICE-PREFEITO", "ELEITO", "10", "VICE NOVO")]
    c.coletar_ano(2024)
    assert set(ler(c, 2024)) == {"1", "9"}


def test_2026_finalistas_sem_resultado_entram_como_segundo_turno(tmp_path, monkeypatch):
    c, s = novo(tmp_path, monkeypatch, [2026])
    s.arquivos["consulta_cand_2026"] = [cand("1", "GOVERNADOR", "#NULO#", "10", "FINALISTA UM", uf="SP", ue="SP", turno=2),
                                        cand("2", "GOVERNADOR", "#NULO#", "20", "FINALISTA DOIS", uf="SP", ue="SP", turno=2),
                                        cand("3", "GOVERNADOR", "NÃO ELEITO", "30", "ELIMINADO", uf="SP", ue="SP", turno=1)]
    c.coletar_ano(2026)
    assert {k: v["situacao"] for k, v in ler(c, 2026).items()} == {"1": "2turno", "2": "2turno"}
    assert not any("finalistas" in a for a in c.avisos)


def test_2026_numero_de_finalistas_estranho_avisa(tmp_path, monkeypatch):
    c, s = novo(tmp_path, monkeypatch, [2026])
    s.arquivos["consulta_cand_2026"] = [cand("1", "GOVERNADOR", "#NULO#", "10", "SOZINHO", uf="SP", ue="SP", turno=2)]
    c.coletar_ano(2026)
    assert any("finalistas" in a for a in c.avisos)


def rodada_completa(tmp_path, monkeypatch, anos, **kw):
    c, s = novo(tmp_path, monkeypatch, anos, **kw)
    s.arquivos["consulta_cand_2024"] = candidaturas()
    s.arquivos["consulta_cand_2026"] = candidaturas()
    c.eleitos()
    c.salvar_estado()
    return c, s


def test_incremental_ano_encerrado_nao_baixa_de_novo(tmp_path, monkeypatch):
    c, s = rodada_completa(tmp_path, monkeypatch, [2024])
    assert any("consulta_cand_2024" in u for u in s.baixados)
    c2, s2 = novo(tmp_path, monkeypatch, [2024])
    s2.arquivos["consulta_cand_2024"] = candidaturas()
    c2.eleitos()
    assert s2.baixados == []


def test_versao_antiga_refaz_o_ano(tmp_path, monkeypatch):
    rodada_completa(tmp_path, monkeypatch, [2024])
    monkeypatch.setattr(pacote, "VERSAO", pacote.VERSAO + 1)
    c2, s2 = novo(tmp_path, monkeypatch, [2024])
    assert c2.precisa_coletar(2024)


def test_ano_em_andamento_incremental_completa_e_velha(tmp_path, monkeypatch):
    c, s = rodada_completa(tmp_path, monkeypatch, [2026])
    assert not c.completa
    datas = c._marca(2026)["detalhes"]["modificados"]
    c1, _ = novo(tmp_path, monkeypatch, [2026], hoje=HOJE + timedelta(days=1))
    assert not c1.completa
    assert not c1.precisa_coletar(2026, datas)
    assert c1.precisa_coletar(2026, {**datas, "bem_candidato/bem_candidato_2026.zip": "outra"})

    c2, _ = novo(tmp_path, monkeypatch, [2026], hoje=HOJE + timedelta(days=pacote.DIAS_ENTRE_ATUALIZACOES + 1))
    assert not c2.completa
    assert c2.precisa_coletar(2026, datas)

    c3, _ = novo(tmp_path, monkeypatch, [2026], hoje=HOJE + timedelta(days=c.RENOVAR_COMPLETA_DIAS))
    assert c3.completa and c3.precisa_coletar(2026, datas)


def test_last_modified_igual_nao_baixa_o_ano_em_andamento(tmp_path, monkeypatch):
    c, s = rodada_completa(tmp_path, monkeypatch, [2026])
    c2, s2 = novo(tmp_path, monkeypatch, [2026], hoje=HOJE + timedelta(days=1))
    s2.arquivos["consulta_cand_2026"] = candidaturas()
    s2.modificado = s.modificado
    c2.eleitos()
    assert s2.baixados == []
    c3, s3 = novo(tmp_path, monkeypatch, [2026], hoje=HOJE + timedelta(days=1))
    s3.arquivos["consulta_cand_2026"] = candidaturas()
    s3.modificado = "Mon, 26 Oct 2026 20:00:00 GMT"
    c3.eleitos()
    assert any("consulta_cand_2026" in u for u in s3.baixados)


def test_modificados_none_se_a_rede_falhar(tmp_path, monkeypatch):
    c, s = novo(tmp_path, monkeypatch, [2026])

    def falha(*a, **k):
        raise ConnectionError("sem rede")

    monkeypatch.setattr(c, "get", falha)
    assert c.modificados_no_cdn(2026) is None


def test_ano_com_falha_nao_derruba_os_outros(tmp_path, monkeypatch):
    c, s = novo(tmp_path, monkeypatch, [2022, 2024])
    s.arquivos["consulta_cand_2024"] = candidaturas()
    c.rodar()
    assert any("TSE 2022" in a for a in c.avisos)
    assert ler(c, 2024) and not ler(c, 2022)


def test_prazo_esgotado_encerra_limpo(tmp_path, monkeypatch):
    c, s = novo(tmp_path, monkeypatch, [2024], prazo_min=0)
    s.arquivos["consulta_cand_2024"] = candidaturas()
    assert c.rodar() == 0
    assert s.baixados == [] and any("prazo" in a for a in c.avisos)
    assert c.armazem.estado("tse-eleitos")["etapas_falhas"] == ["eleitos"]


def test_deputados_formato_do_deputados_do_tse(tmp_path, monkeypatch):
    c, s = novo(tmp_path, monkeypatch, [2022])
    s.arquivos["consulta_cand_2022"] = [
        cand("20", "DEPUTADO ESTADUAL", "ELEITO POR QP", "12345", "ÁLVARO ZÉ", uf="SP", ue="SP", NM_URNA_CANDIDATO="ZÉ ÁLVARO",
             DS_EMAIL="ZE@X.COM"),
        cand("21", "DEPUTADO ESTADUAL", "ELEITO", "12346", "ANA BELA", uf="SP", ue="SP"),
        cand("22", "DEPUTADO ESTADUAL", "NÃO ELEITO", "12347", "FORA", uf="SP", ue="SP"),
        cand("23", "DEPUTADO FEDERAL", "ELEITO", "1234", "FEDERAL", uf="SP", ue="SP"),
        cand("24", "DEPUTADO DISTRITAL", "ELEITO", "12348", "DISTRITAL", uf="DF", ue="DF"),
    ]
    c.coletar_ano(2022)
    lista = pacote.deputados(tmp_path / "base", "SP")
    assert [d["id"] for d in lista] == ["21", "20"]
    assert lista[1] == {"id": "20", "nome": "Zé Álvaro", "nomeCivil": "Álvaro Zé", "foto": None, "email": "ze@x.com", "titular": True,
                        "partido": "ABC", "fonte": "https://divulgacandcontas.tse.jus.br/divulga/#/candidato/2022/2040602022/SP/20"}
    assert [d["id"] for d in pacote.deputados(tmp_path / "base", "DF")] == ["24"]
    assert pacote.deputados(tmp_path / "base", "RJ") == []
    assert pacote.deputados(tmp_path / "vazia", "SP") == []


def test_contratos_batem_com_as_amostras_gravadas():
    nomes = {d["nome"] for d in pacote.Coletor.CONTRATOS}
    assert nomes == {"tse_consulta_cand", "tse_bem_candidato", "tse_votacao_munzona", "tse_redes_sociais"}
    for d in pacote.Coletor.CONTRATOS:
        gravado = json.loads((FIXTURES / f"{d['nome']}.json").read_text(encoding="utf-8"))
        falhas, _ = contratos.comparar_colunas(gravado["colunas"], gravado["colunas"], d["colunas_criticas"], d["colunas_esperadas"])
        assert falhas == []
        assert callable(d["buscar"])
