import json
import re
import zipfile
from datetime import date, timedelta
from io import BytesIO

import pytest

from coleta import contratos
from coleta.base import PrazoEsgotado
from coleta.estaduais import es as pacote_es
from coleta.estaduais import rs as pacote_rs
from coleta.estaduais.es import comum as comum_es
from coleta.estaduais.es import despesas as es
from coleta.estaduais.rs import comum as comum_rs
from coleta.estaduais.rs import diarias as rs
from nucleo.armazem import Armazem

HOJE = date(2026, 10, 23)
FIX = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"

DEPUTADOS_RS = [
    {"id": "10", "nome": "Adriano", "nomeCivil": "Adriano Marques Dornelles"},
    {"id": "11", "nome": "Outro", "nomeCivil": "Outro Deputado da Silva"},
]


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def lidos(c, entidade, ano=None):
    return list(Armazem(c.base).ler(c.CHAVE, entidade, ano))


# ---------------------------------------------------------------- ES

def linhas_do_contrato():
    return es.linhas_da_assembleia(amostra("estadual_es_despesas")["csv"].split("\n"))


def deputados_do_contrato(filtro):
    nomes = sorted({linha["Favorecido"] for linha in linhas_do_contrato() if filtro(linha)})
    return [{"id": str(i), "nome": n.title(), "nomeCivil": n} for i, n in enumerate(nomes, 1)]


def csv_bytes():
    return ("﻿" + amostra("estadual_es_despesas")["csv"].replace("\n", "\r\n") + "\r\n").encode("utf-8")


class Resp:
    def __init__(self, conteudo=b"", status=200, falhar_em=None, total=None, inicio=0):
        self.conteudo, self.status_code, self.falhar_em = conteudo, status, falhar_em
        self.headers = {"Content-Range": f"bytes {inicio}-{total - 1}/{total}"} if total else {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def iter_content(self, tamanho):
        for i in range(0, len(self.conteudo), 1000):
            if self.falhar_em is not None and i >= self.falhar_em:
                raise PrazoEsgotado("prazo de coleta esgotado")
            yield self.conteudo[i:i + 1000]


class Sessao:
    def __init__(self, pacote, falhar_em=None, conteudo=None):
        self.pacote, self.falhar_em, self.pedidos = pacote, falhar_em, []
        self.conteudo = conteudo if conteudo is not None else csv_bytes()

    def get(self, url, timeout=None, stream=False, headers=None, **kw):
        inicio, fim = re.fullmatch(r"bytes=(\d+)-(\d*)", headers["Range"]).groups()
        inicio = int(inicio)
        self.pedidos.append((url, inicio))
        corte = int(fim) + 1 if fim else None
        return Resp(conteudo=self.conteudo[inicio:corte], status=206, total=len(self.conteudo), inicio=inicio, falhar_em=None if fim else self.falhar_em)


def deputados_es():
    nome = next(linha["Favorecido"] for linha in linhas_do_contrato() if es.e_cota(linha))
    return [{"id": "80", "nome": "Fulano", "nomeCivil": nome, "partido": "PDT", "email": None, "titular": True, "foto": None, "fonte": "https://tse/80"}]


def coletor_es(tmp_path, sessao, hoje=HOJE, deputados=None):
    c = pacote_es.Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    lista = deputados_es() if deputados is None else deputados
    c.deputados_do_tse = lambda uf: lista
    c.json = lambda url, **kw: {"success": True, "result": sessao.pacote["result"]}
    c.get = sessao.get
    return c


PACOTE = {"result": {"resources": [{"name": "Despesas-2026.csv", "url": "https://dados.es.gov.br/26.csv", "last_modified": "2026-10-22T10:56:36"},
                                   {"name": "Despesas-2023.csv", "url": "https://dados.es.gov.br/23.csv", "last_modified": "2026-10-17T23:10:32"},
                                   {"name": "Despesas-2020.csv", "url": "https://dados.es.gov.br/20.csv", "last_modified": "2026-10-17T19:25:27"}]}}


def pacote_2026(modificado="2026-10-22T10:56:36"):
    return {"result": {"resources": [{"name": "Despesas-2026.csv", "url": "https://dados.es.gov.br/26.csv", "last_modified": modificado}]}}


def cab():
    return es.cabecalho_csv(csv_bytes().split(b"\n")[0].rstrip(b"\r"))


def linha_nova():
    bruta = next(b for b in csv_bytes().split(b"\n") if es.e_cota(es.linha_da_assembleia(b.rstrip(b"\r"), cab()) or {}))
    doc = es.linha_da_assembleia(bruta.rstrip(b"\r"), cab())["Documento"].encode()
    return bruta.replace(doc, b"2026OB999999") + b"\n"


def fatia(inicio, fim, offset, alinhada):
    return {"inicio": inicio, "fim": fim, "offset": offset, "alinhada": alinhada, "linhas": []}


def test_arquivos_por_ano_do_contrato_es():
    achados = es.arquivos_por_ano(amostra("estadual_es_ckan"))
    assert achados and all(2004 <= a <= 2100 for a in achados)


def test_arquivos_por_ano_ignora_semestres_e_outros():
    pacote = {"result": {"resources": [{"name": "Despesas-2024.csv", "url": "https://x/24.csv"},
                                       {"name": "Despesas-2024_1Semestre.csv", "url": "https://x/24s.csv"},
                                       {"name": "Despesas-2013.csv", "url": "https://x/13a.csv"}, {"name": "Despesas-2013.csv", "url": "https://x/13b.csv"},
                                       {"name": "RestosAPagar-2024.csv", "url": "https://x/rap.csv"}, {"name": "Dicionario de Dados", "url": "https://x/d.pdf"}]}}
    assert {a: r["url"] for a, r in es.arquivos_por_ano(pacote).items()} == {2024: "https://x/24.csv", 2013: "https://x/13a.csv"}
    assert es.arquivos_por_ano(pacote["result"]).keys() == {2024, 2013}


def test_linhas_da_assembleia_filtra_unidade_gestora():
    linhas = ["﻿UnidadeGestora;Favorecido;HistoricoDocumento",
              "ASSEMBLEIA LEGISLATIVA DO ESTADO DO ESPÍRITO SANTO;A;x".encode(),
              "SECRETARIA DA SAUDE;B;PAGO A ASSEMBLEIA LEGISLATIVA",
              "ASSEMBLEIA LEGISLATIVA;C"]
    assert [linha["Favorecido"] for linha in es.linhas_da_assembleia(linhas)] == ["A"]


def test_referencia_e_periodo():
    assert es.referencia("REFERENTE À COTA PARLAMENTAR DO MÊS DE MARÇO", "2026-04-09") == "2026-03"
    assert es.referencia("COTA PARLAMENTAR DO MÊS DE DEZEMBRO", "2026-01-15") == "2025-12"
    assert es.referencia("sem mês", "2026-01-15") is None
    assert es.periodo("REFERENTE AO PERÍODO DE 02/07/2026 a 03/07/2026, PARA") == ("2026-07-02", "2026-07-03")
    assert es.periodo("") == (None, None)


def test_itens_cota_so_pagamentos_de_deputados_do_contrato(tmp_path):
    c = coletor_es(tmp_path, Sessao(PACOTE))
    deps = deputados_do_contrato(es.e_cota)
    itens = es.itens_cota(c, linhas_do_contrato(), deps)
    assert itens and {i["idDeputado"] for i in itens} <= {d["id"] for d in deps}
    assert all(i["valor"] and i["mes"] and i["data"] and i["fonte"] == comum_es.PAGINA for i in itens)
    assert all(i["documento"][4:6] == "OB" for i in itens)
    assert es.itens_cota(c, linhas_do_contrato(), [{"id": "1", "nome": "Ninguém", "nomeCivil": "Ninguém"}]) == []


def test_itens_cota_ignora_empenho_e_liquidacao(tmp_path):
    c = coletor_es(tmp_path, Sessao(PACOTE))
    base = {"UnidadeGestora": "ASSEMBLEIA LEGISLATIVA", "SubelementoDespesa": "Reembolso de Despesas – Cotas Parlamentares", "Favorecido": "FULANO DE TAL",
            "Data": "12/02/2026 00:00:00", "HistoricoDocumento": "COTA PARLAMENTAR DO MÊS DE JANEIRO"}
    linhas = [{**base, "Documento": "2026NE1", "ValorPago": "0,0000"}, {**base, "Documento": "2026NL1", "ValorPago": "0,0000"},
              {**base, "Documento": "2026OB1", "ValorPago": "1524,0000"}, {**base, "Documento": "2026OB2", "ValorPago": "-200,0000"}]
    itens = es.itens_cota(c, linhas, [{"id": "7", "nome": "Fulano", "nomeCivil": "Fulano de Tal"}])
    assert [(i["documento"], i["valor"], i["mes"], i["referencia"]) for i in itens] == [("2026OB1", 1524.0, 2, "2026-01"), ("2026OB2", -200.0, 2, "2026-01")]


def test_itens_diarias_do_contrato(tmp_path):
    c = coletor_es(tmp_path, Sessao(PACOTE))
    deps = deputados_do_contrato(es.e_diaria)
    itens = es.itens_diarias(c, linhas_do_contrato(), deps)
    assert itens and all(i["valor"] and i["data"] and i["motivo"] for i in itens)
    assert es.itens_diarias(c, linhas_do_contrato(), [{"id": "1", "nome": "Ninguém", "nomeCivil": "Ninguém"}]) == []


def test_conferir_contrato_despesas():
    assert es.conferir_despesas(amostra("estadual_es_despesas")) == ([], [])
    falhas, _ = es.conferir_despesas({"csv": "Data;UnidadeGestora\n01/01/2026;ASSEMBLEIA LEGISLATIVA"})
    assert any("ValorPago" in f for f in falhas)


def test_conferir_despesas_sem_cota_diaria_e_linha_ilegivel():
    cabecalho = ";".join(es.CAMPOS)
    linha = "xx;abc;F;D;H;ASSEMBLEIA LEGISLATIVA;OUTRO;OUTRO"
    falhas, _ = es.conferir_despesas({"csv": f"{cabecalho}\n{linha}"})
    assert "nenhuma linha de cota parlamentar da Assembleia no CSV" in falhas
    assert "nenhuma linha de diárias da Assembleia no CSV" in falhas
    assert "linha sem data ou valor pago legível" in falhas


def test_contratos_das_duas_assembleias_estao_no_pacote():
    assert [d["nome"] for d in pacote_es.Coletor.CONTRATOS] == ["estadual_es_ckan", "estadual_es_despesas"]
    assert [d["nome"] for d in pacote_rs.Coletor.CONTRATOS] == ["estadual_rs_ckan", "estadual_rs_diarias"]
    assert all((FIX / f"{d['nome']}.json").exists() for d in [*pacote_es.Coletor.CONTRATOS, *pacote_rs.Coletor.CONTRATOS])


def test_ano_fechado(tmp_path):
    c = coletor_es(tmp_path, Sessao(PACOTE))
    assert not es.ano_fechado(c, 2024)
    c.gravar([comum_es.coleta_arquivo("verbas", 2024, {"coletadoEm": "2024-01-01"})])
    assert es.ano_fechado(c, 2024)
    c.gravar([comum_es.coleta_arquivo("verbas", 2025, {"coletadoEm": "2026-02-20"})])
    assert not es.ano_fechado(c, 2025)
    assert not es.ano_fechado(coletor_es(tmp_path, Sessao(PACOTE), hoje=date(2026, 2, 21)), 2025)
    c.gravar([comum_es.coleta_arquivo("verbas", 2025, {"coletadoEm": "2026-03-02"})])
    assert es.ano_fechado(c, 2025)
    assert not es.ano_fechado(c, 2026)


def test_coletar_grava_e_pula_anos_fechados_e_sem_mudanca(tmp_path):
    sessao = Sessao(PACOTE)
    c = coletor_es(tmp_path, sessao)
    c.gravar([comum_es.coleta_arquivo("verbas", 2023, {"coletadoEm": "2024-01-01"})])
    c.rodar()
    assert {u for u, _ in sessao.pedidos} == {"https://dados.es.gov.br/26.csv"}
    assert [(p["id_fonte"], p["uf"]) for p in lidos(c, "parlamentar")] == [("80", "ES")]
    cotas = [d for d in lidos(c, "despesa", 2026) if d["tipo"] == "cota"]
    assert cotas and all(d["parlamentar"] == "80" and d["casa"] == "ales" and d["url"] == comum_es.PAGINA for d in cotas)
    assert comum_es.metadados(c, 2026)["recursoModificadoEm"] == "2026-10-22T10:56:36"
    assert {r["arquivo"] for r in lidos(c, "coleta_arquivo", 2026)} == {"verbas", "diarias"}
    assert "2026" not in (c.estado.get("parcial") or {}) and c.estado["etapas_falhas"] == []
    sessao.pedidos.clear()
    coletor_es(tmp_path, sessao).rodar()
    assert sessao.pedidos == []


def test_coletar_prazo_guarda_parcial_e_continua_com_range(tmp_path):
    completo = coletor_es(tmp_path / "completo", Sessao(PACOTE))
    completo.rodar()
    esperado = sorted(lidos(completo, "despesa", 2026), key=lambda r: r["id_fonte"])

    cortada = coletor_es(tmp_path / "corte", Sessao(PACOTE, falhar_em=len(csv_bytes()) // 2))
    cortada.rodar()
    parcial = json.loads((tmp_path / "corte" / "base" / "estaduais-es" / "_estado.json").read_text(encoding="utf-8"))["parcial"]["2026"]
    offset = parcial["fatias"][0]["offset"]
    assert 0 < offset < len(csv_bytes()) and lidos(cortada, "despesa", 2026) == []
    assert csv_bytes()[offset - 1:offset] == b"\n"
    assert any("não lidas por inteiro" in a for a in cortada.avisos)

    retomada = Sessao(PACOTE)
    c = coletor_es(tmp_path / "corte", retomada)
    c.rodar()
    assert ("https://dados.es.gov.br/26.csv", offset) in retomada.pedidos
    assert sorted(lidos(c, "despesa", 2026), key=lambda r: r["id_fonte"]) == esperado
    assert not (c.estado.get("parcial") or {})


def test_fatias_paralelas_dao_o_mesmo_resultado(tmp_path, monkeypatch):
    sessao = Sessao(pacote_2026())
    c = coletor_es(tmp_path / "a", sessao)
    c.rodar()
    esperado = sorted(lidos(c, "despesa", 2026), key=lambda r: r["id_fonte"])
    monkeypatch.setattr(es, "FATIA_MIN", 100)
    sessao.pedidos.clear()
    outro = coletor_es(tmp_path / "b", sessao)
    outro.rodar()
    assert len(sessao.pedidos) == 1 + es.CONEXOES
    assert sorted(lidos(outro, "despesa", 2026), key=lambda r: r["id_fonte"]) == esperado


def test_mudanca_na_fonte_le_so_o_trecho_novo(tmp_path):
    sessao = Sessao(pacote_2026())
    c = coletor_es(tmp_path, sessao)
    c.rodar()
    antes = lidos(c, "despesa", 2026)
    tamanho = len(csv_bytes())
    assert comum_es.metadados(c, 2026)["tamanho"] == tamanho
    sessao.conteudo = csv_bytes() + linha_nova()
    sessao.pacote = pacote_2026("2026-10-23T10:00:00")
    sessao.pedidos.clear()
    c2 = coletor_es(tmp_path, sessao, hoje=HOJE + timedelta(days=1))
    c2.rodar()
    assert ("https://dados.es.gov.br/26.csv", tamanho) in sessao.pedidos
    assert all(o in (0, tamanho) for _, o in sessao.pedidos)
    depois = lidos(c2, "despesa", 2026)
    assert len(depois) == len(antes) + 1
    assert comum_es.metadados(c2, 2026)["completaEm"] == HOJE.isoformat()
    assert "2026OB999999" in {(d.get("detalhes") or {}).get("documento") for d in depois}


def test_completa_velha_le_tudo_e_troca_o_ano(tmp_path):
    sessao = Sessao(pacote_2026())
    c = coletor_es(tmp_path, sessao)
    c.rodar()
    antes = lidos(c, "despesa", 2026)
    sessao.pacote = pacote_2026("2026-10-23T10:00:00")
    sessao.pedidos.clear()
    depois_dos_14_dias = HOJE + timedelta(days=es.RENOVAR_COMPLETA_DIAS)
    c2 = coletor_es(tmp_path, sessao, hoje=depois_dos_14_dias)
    c2.rodar()
    assert len(lidos(c2, "despesa", 2026)) == len(antes)
    assert comum_es.metadados(c2, 2026)["completaEm"] == depois_dos_14_dias.isoformat()
    assert len(sessao.pedidos) > 1 and min(o for _, o in sessao.pedidos[1:]) > 0
    assert sessao.pedidos[-1][1] < comum_es.metadados(c, 2026)["tamanho"] + 1


def test_incremental_acrescenta_e_mantem_as_diarias_guardadas(tmp_path):
    sessao = Sessao(pacote_2026())
    c = coletor_es(tmp_path, sessao)
    c.rodar()
    guardada = {"idDeputado": "80", "data": "2026-01-01", "documento": "2026OB000001", "valor": 1.0, "fonte": comum_es.PAGINA}
    c.gravar(comum_es.registros([guardada], "diaria", 2026))
    n = len(lidos(c, "despesa", 2026))
    sessao.conteudo = csv_bytes() + linha_nova()
    sessao.pacote = pacote_2026("2026-10-23T10:00:00")
    c2 = coletor_es(tmp_path, sessao, hoje=HOJE + timedelta(days=1))
    c2.rodar()
    depois = lidos(c2, "despesa", 2026)
    assert len(depois) == n + 1 and any((d.get("detalhes") or {}).get("documento") == "2026OB000001" for d in depois)
    assert comum_es.metadados(c2, 2026)["tamanho"] == len(csv_bytes() + linha_nova())


def test_linhas_identicas_ficam_com_ids_distintos(tmp_path):
    item = {"idDeputado": "80", "data": "2026-02-12", "documento": "2026OB1", "valor": 10.0, "mes": 2, "referencia": None, "categoria": "x", "fonte": "u"}
    registros = comum_es.registros([item, dict(item), dict(item)], "cota", 2026)
    chave = "cota|2026OB1|80|2026-02-12|10.0"
    assert [r.id_fonte for r in registros] == [chave, f"{chave}#2", f"{chave}#3"]
    seguintes = comum_es.registros([item], "cota", 2026, usados={r.id_fonte for r in registros})
    assert seguintes[0].id_fonte.endswith("#4")


def test_coletar_sem_eleitos_avisa_e_nao_acessa_a_fonte(tmp_path):
    c = coletor_es(tmp_path, Sessao(PACOTE), deputados=[])
    c.get = lambda *a, **k: pytest.fail("fonte acessada sem deputados")
    c.json = lambda *a, **k: pytest.fail("fonte acessada sem deputados")
    c.rodar()
    assert any("ES: sem eleitos de 2022" in a for a in c.avisos)
    assert lidos(c, "parlamentar") == []


def test_coletar_erro_que_nao_e_prazo_avisa_sem_gravar_o_ano(tmp_path):
    class SemRange:
        pacote = pacote_2026("m1")

        def get(self, url, timeout=None, stream=False, headers=None, **kw):
            return Resp(conteudo=csv_bytes(), status=200)

    c = coletor_es(tmp_path, SemRange())
    c.rodar()
    assert any("despesas 2026 não lidas por inteiro" in a and "Range" in a for a in c.avisos)
    assert lidos(c, "despesa", 2026) == [] and not (c.estado.get("parcial") or {})
    assert len(lidos(c, "parlamentar")) == 1


def test_linha_da_assembleia_ignora_linha_curta_e_outra_unidade():
    cabecalho = ["UnidadeGestora", "Favorecido", "Documento"]
    assert es.linha_da_assembleia(b"ASSEMBLEIA LEGISLATIVA;A", cabecalho) is None
    assert es.linha_da_assembleia(b"SECRETARIA;A;2026OB1", cabecalho) is None
    assert es.linha_da_assembleia(b"SECRETARIA;PAGO A ASSEMBLEIA LEGISLATIVA;2026OB1", cabecalho) is None
    assert es.linha_da_assembleia(b"ASSEMBLEIA LEGISLATIVA;A;2026OB1", cabecalho)["Favorecido"] == "A"


def test_e_diaria_recusa_outro_elemento_e_sem_campo():
    assert es.e_diaria({"ElementoDespesa": "DIÁRIAS - CIVIL"})
    assert not es.e_diaria({"ElementoDespesa": "MATERIAL DE CONSUMO"})
    assert not es.e_diaria({})


def test_cabecalho_e_tamanho_le_cabecalho_e_content_range(tmp_path):
    sessao = Sessao(PACOTE)
    c = coletor_es(tmp_path, sessao)
    cabecalho, fim, total = es.cabecalho_e_tamanho(c, "https://x/26.csv")
    assert cabecalho == cab() and csv_bytes()[fim - 1:fim] == b"\n" and total == len(csv_bytes())
    assert sessao.pedidos == [("https://x/26.csv", 0)]


def test_cabecalho_e_tamanho_recusa_fonte_sem_range(tmp_path):
    c = coletor_es(tmp_path, Sessao(PACOTE))
    c.get = lambda url, **kw: Resp(conteudo=csv_bytes(), status=200)
    with pytest.raises(RuntimeError, match="Range"):
        es.cabecalho_e_tamanho(c, "https://x/26.csv")


def test_planejar_fatias_arquivo_pequeno_fica_numa_fatia_so():
    fatias = es.planejar_fatias(100, 200)
    assert [(f["inicio"], f["fim"], f["offset"], f["alinhada"]) for f in fatias] == [(100, 200, 100, True)]


def test_planejar_fatias_divide_em_conexoes_contiguas():
    total = 3 * es.FATIA_MIN
    fatias = es.planejar_fatias(0, total, 3)
    assert [f["alinhada"] for f in fatias] == [True, False, False]
    assert fatias[0]["inicio"] == 0 and fatias[-1]["fim"] == total
    assert all(a["fim"] == b["inicio"] for a, b in zip(fatias, fatias[1:], strict=False))


def test_ler_fatia_recusa_resposta_que_ignora_range(tmp_path):
    c = coletor_es(tmp_path, Sessao(PACOTE))
    c.get = lambda url, **kw: Resp(conteudo=csv_bytes(), status=200)
    with pytest.raises(RuntimeError, match="ignorou o Range"):
        es.ler_fatia(c, "https://x/26.csv", fatia(0, 10, 0, True), cab())


def test_ler_fatia_leitura_incompleta_levanta_e_mantem_o_que_leu(tmp_path):
    dados = csv_bytes()
    f = fatia(0, len(dados) + 50, 0, True)
    with pytest.raises(RuntimeError, match="incompleta"):
        es.ler_fatia(coletor_es(tmp_path, Sessao(PACOTE)), "https://x/26.csv", f, cab())
    assert f["linhas"] and f["offset"] == len(dados)


def test_ler_fatia_retomada_apos_prazo_completa_sem_duplicar(tmp_path):
    dados = csv_bytes()
    fim_cab = dados.index(b"\n") + 1
    inteira = fatia(fim_cab, len(dados), fim_cab, True)
    es.ler_fatia(coletor_es(tmp_path, Sessao(PACOTE)), "https://x/26.csv", inteira, cab())

    f = fatia(fim_cab, len(dados), fim_cab, True)
    with pytest.raises(PrazoEsgotado):
        es.ler_fatia(coletor_es(tmp_path, Sessao(PACOTE, falhar_em=len(dados) // 2)), "https://x/26.csv", f, cab())
    assert fim_cab < f["offset"] < len(dados)
    es.ler_fatia(coletor_es(tmp_path, Sessao(PACOTE)), "https://x/26.csv", f, cab())
    assert f["linhas"] == inteira["linhas"] and f["offset"] == len(dados)


def test_ler_fatia_linha_que_cruza_a_fronteira_fica_na_fatia_anterior(tmp_path):
    c = coletor_es(tmp_path, Sessao(PACOTE))
    dados = csv_bytes()
    fim_cab = dados.index(b"\n") + 1
    inteira = fatia(fim_cab, len(dados), fim_cab, True)
    es.ler_fatia(c, "https://x/26.csv", inteira, cab())
    inicio_util, pos = None, 0
    for bruta in dados.split(b"\n"):
        if pos >= fim_cab and es.e_cota(es.linha_da_assembleia(bruta.rstrip(b"\r"), cab()) or {}):
            inicio_util = pos
            break
        pos += len(bruta) + 1
    fronteira = inicio_util + 20
    primeira = fatia(fim_cab, fronteira, fim_cab, True)
    segunda = fatia(fronteira, len(dados), fronteira, False)
    es.ler_fatia(c, "https://x/26.csv", primeira, cab())
    es.ler_fatia(c, "https://x/26.csv", segunda, cab())
    assert primeira["linhas"] + segunda["linhas"] == inteira["linhas"]
    assert segunda["alinhada"] is True


def test_ler_fatias_sem_pendentes_nao_le_nada(monkeypatch):
    monkeypatch.setattr(es, "ler_fatia", lambda *a: pytest.fail("fatia lida sem pendência"))
    es.ler_fatias(None, "https://x", {"cabecalho": [], "fatias": [fatia(0, 10, 10, True)]})


def test_ler_fatias_termina_todas_e_prazo_tem_prioridade(monkeypatch):
    lidas = []

    def falso(c, url, f, cabecalho):
        lidas.append(f["inicio"])
        if f["inicio"] == 0:
            raise ValueError("falha")
        if f["inicio"] == 1:
            raise PrazoEsgotado("prazo")

    monkeypatch.setattr(es, "ler_fatia", falso)
    fatias = [fatia(i, 100, i, False) for i in (0, 1, 2)]
    with pytest.raises(PrazoEsgotado):
        es.ler_fatias(None, "https://x", {"cabecalho": [], "fatias": fatias})
    assert sorted(lidas) == [0, 1, 2]
    with pytest.raises(ValueError):
        es.ler_fatias(None, "https://x", {"cabecalho": [], "fatias": fatias[:1]})


def test_parcial_novo_completa_quando_nao_ha_arquivo_anterior(tmp_path):
    p = es.parcial_novo(coletor_es(tmp_path, Sessao(PACOTE)), "https://x/26.csv", "m1", {}, date(2026, 11, 3))
    assert p["incremental"] is False and p["completaEm"] == "2026-11-03" and p["tamanho"] == len(csv_bytes())
    assert p["inicio"] == csv_bytes().index(b"\n") + 1 and p["recursoModificadoEm"] == "m1" and p["cabecalho"] == cab()


def test_parcial_novo_incremental_le_do_tamanho_anterior(tmp_path):
    antigo = {"tamanho": len(csv_bytes()) - 100, "completaEm": "2026-10-30"}
    p = es.parcial_novo(coletor_es(tmp_path, Sessao(PACOTE)), "https://x/26.csv", "m1", antigo, date(2026, 11, 3))
    assert p["incremental"] is True and p["inicio"] == len(csv_bytes()) - 100 and p["completaEm"] == "2026-10-30"


def test_parcial_novo_le_tudo_se_arquivo_encolheu_ou_completa_velha(tmp_path):
    c = coletor_es(tmp_path, Sessao(PACOTE))
    hoje = date(2026, 11, 3)
    encolheu = es.parcial_novo(c, "https://x/26.csv", "m1", {"tamanho": len(csv_bytes()) + 1, "completaEm": "2026-11-01"}, hoje)
    velha = es.parcial_novo(c, "https://x/26.csv", "m1", {"tamanho": 100, "completaEm": "2026-10-01"}, hoje)
    for p in (encolheu, velha):
        assert p["incremental"] is False and p["completaEm"] == "2026-11-03" and p["inicio"] == csv_bytes().index(b"\n") + 1


# ---------------------------------------------------------------- RS

def zip_csv(texto_csv, nome="Diarias.csv"):
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(nome, texto_csv.encode("cp1252", errors="replace"))
    return buf.getvalue()


def coletor_rs(tmp_path, pacote, baixar, hoje=HOJE, deputados=None):
    c = pacote_rs.Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    lista = [{"id": "10", "nome": "Adriano", "nomeCivil": "ADRIANO MARQUES DORNELLES", "partido": "PP", "email": None, "titular": True, "foto": None,
              "fonte": "https://tse/10"}] if deputados is None else deputados
    c.deputados_do_tse = lambda uf: lista
    c.json = lambda url, **kw: {"success": True, "result": pacote["result"]}
    c.baixar = baixar
    return c


def pacote_rs_de(*recursos):
    return {"result": {"resources": [{"name": n, "url": u} for n, u in recursos]}}


def test_arquivos_por_ano_do_contrato_rs():
    achados = rs.arquivos_por_ano(amostra("estadual_rs_ckan"))
    assert achados and all(u.endswith(".zip") for u in achados.values())
    assert all(2004 <= a <= 2100 for a in achados)


def test_arquivos_por_ano_ignora_layout_pdf():
    pacote = pacote_rs_de(("Layout Diarias", "https://x/layout.pdf"), ("Diárias 2025", "https://x/diarias.zip"), ("Diarias 2024", "https://x/d.pdf"))
    assert rs.arquivos_por_ano(pacote) == {2025: "https://x/diarias.zip"}


def test_linhas_da_assembleia_filtra_orgao():
    texto = "Orgao;Favorecido\nASSEMBLEIA LEGISLATIVA;A\nSECRETARIA DA SAUDE;B\n"
    assert [linha["Favorecido"] for linha in rs.linhas_da_assembleia(texto)] == ["A"]


def test_itens_diarias_so_de_deputados_do_contrato(tmp_path):
    c = coletor_rs(tmp_path, pacote_rs_de(), None)
    linhas = rs.linhas_da_assembleia(amostra("estadual_rs_diarias")["csv"])
    itens = rs.itens_diarias(c, linhas, DEPUTADOS_RS)
    assert itens and {i["idDeputado"] for i in itens} == {"10"}
    primeiro = itens[0]
    assert primeiro["data"] == "2025-12-12" and primeiro["valor"] == 222.38
    assert primeiro["fonte"] == comum_rs.PAGINA_DIARIAS
    assert rs.itens_diarias(c, linhas, [DEPUTADOS_RS[1]]) == []


def test_conferir_contrato_diarias():
    assert rs.conferir_diarias(amostra("estadual_rs_diarias")) == ([], [])
    falhas, _ = rs.conferir_diarias({"csv": "Exercicio;Orgao\n2026;ASSEMBLEIA"})
    assert any("Favorecido" in f for f in falhas)


def test_conferir_diarias_sem_linhas_da_assembleia():
    falhas, _ = rs.conferir_diarias({"csv": "Exercicio;Orgao;Favorecido;DataInicio;DataFim;Destino;Tipo;Motivo;Valor\n2026;SAUDE;F;01/01/2026;;;;;10,00"})
    assert falhas == ["nenhuma linha da Assembleia no CSV de diárias"]


def test_conferir_diarias_linha_sem_data_ou_valor():
    cabecalho = "Exercicio;Orgao;Favorecido;DataInicio;DataFim;Destino;Tipo;Motivo;Valor"
    falhas, _ = rs.conferir_diarias({"csv": f"{cabecalho}\n2026;ASSEMBLEIA;F;xx;;;;;10,00\n2026;ASSEMBLEIA;F;01/01/2026;;;;;abc"})
    assert falhas == ["diária sem data ou valor legível"] * 2


def test_ler_zip_csv_decodifica_cp1252():
    assert "JOS\xc9" in rs.ler_zip_csv(zip_csv("Orgao;Favorecido\nASSEMBLEIA;JOS\xc9\n"))


def test_ler_zip_csv_sem_csv_levanta_stopiteration():
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("leia-me.txt", "nada")
    with pytest.raises(StopIteration):
        rs.ler_zip_csv(buf.getvalue())


def test_coletar_grava_deputados_e_diarias(tmp_path):
    conteudo = zip_csv(amostra("estadual_rs_diarias")["csv"])
    pedidos = []

    def baixar(url, **kw):
        pedidos.append(url)
        return conteudo

    c = coletor_rs(tmp_path, pacote_rs_de(("Diárias 2026", "https://dados.rs.gov.br/d.zip"), ("Diarias 2020", "https://x/20.zip")), baixar)
    c.rodar()
    assert [(p["id_fonte"], p["uf"]) for p in lidos(c, "parlamentar")] == [("10", "RS")]
    diarias = lidos(c, "despesa", 2026)
    assert diarias and all(d["parlamentar"] == "10" and d["tipo"] == "diaria" and d["casa"] == "alrs" for d in diarias)
    assert pedidos == ["https://dados.rs.gov.br/d.zip"] and lidos(c, "despesa", 2020) == []
    assert lidos(c, "coleta_arquivo", 2026)[0]["coletado_em"] == HOJE.isoformat() and c.estado["etapas_falhas"] == []
    assert [d["detalhes"]["ordem"] for d in diarias] == list(range(len(diarias)))


def test_coletar_sem_eleitos_avisa_e_nao_acessa_a_fonte(tmp_path):
    c = coletor_rs(tmp_path, pacote_rs_de(), lambda *a, **k: pytest.fail("fonte acessada sem deputados"), deputados=[])
    c.json = lambda *a, **k: pytest.fail("fonte acessada sem deputados")
    c.rodar()
    assert any("RS: sem eleitos de 2022" in a for a in c.avisos)
    assert lidos(c, "parlamentar") == []


def test_coletar_nao_baixa_de_novo_ano_encerrado_com_arquivo(tmp_path):
    conteudo = zip_csv(amostra("estadual_rs_diarias")["csv"])
    pedidos = []

    def baixar(url, **kw):
        pedidos.append(url)
        return conteudo

    c = coletor_rs(tmp_path, pacote_rs_de(("Diárias 2024", "https://x/24.zip"), ("Diárias 2026", "https://x/26.zip")), baixar)
    c.gravar([comum_rs.coleta_arquivo(2024, {"coletadoEm": "2025-01-01"})])
    c.gravar(comum_rs.registros([{"idDeputado": "10", "data": "2024-05-01", "valor": 1.0, "empenho": "1"}], 2024))
    c.rodar()
    assert "https://x/24.zip" not in pedidos and "https://x/26.zip" in pedidos
    assert [d["data"] for d in lidos(c, "despesa", 2024)] == ["2024-05-01"]
    assert lidos(c, "despesa", 2026)


def test_ano_aberto_e_lido_de_novo_por_inteiro_e_troca_o_anterior(tmp_path):
    conteudo = zip_csv(amostra("estadual_rs_diarias")["csv"])
    c = coletor_rs(tmp_path, pacote_rs_de(("Diárias 2026", "https://x/26.zip")), lambda url, **kw: conteudo)
    c.gravar(comum_rs.registros([{"idDeputado": "10", "data": "2026-01-01", "valor": 1.0, "empenho": "velho"}], 2026))
    c.rodar()
    assert "velho" not in {(d.get("detalhes") or {}).get("empenho") for d in lidos(c, "despesa", 2026)}


def test_erro_no_download_vira_aviso_e_nao_derruba_os_deputados(tmp_path):
    def baixar(url, **kw):
        raise RuntimeError("fora do ar")

    c = coletor_rs(tmp_path, pacote_rs_de(("Diárias 2026", "https://x/26.zip")), baixar)
    c.rodar()
    assert c.estado["etapas_falhas"] == ["diarias"] and any("fora do ar" in a for a in c.avisos)
    assert len(lidos(c, "parlamentar")) == 1
