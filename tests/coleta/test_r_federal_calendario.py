from datetime import date

from coleta.federal import calendario
from nucleo.armazem import Armazem

HOJE = date(2026, 12, 9)


def evento(i, dia, situacao="Agendada", tipo="Sessão Deliberativa"):
    return {"id": i, "dataHoraInicio": f"{dia}T10:00", "situacao": situacao, "descricaoTipo": tipo, "descricao": "<p>Pauta   do dia</p>",
            "orgaos": [{"sigla": "PLEN", "nome": "Plenário"}], "localCamara": {"nome": "Plenário"}}


PAUTA = [{"ordem": 2, "regime": "Urgência", "titulo": "REQ 1/2026", "proposicao_": {"id": 9, "siglaTipo": "REQ", "numero": 1, "ano": 2026},
          "relator": {"nome": "Fulano"}, "situacaoItem": "Aprovado"},
         {"ordem": 1, "regime": "Urgência", "titulo": "PL 5/2026", "proposicao_": {"id": 7, "siglaTipo": "PL", "numero": 5, "ano": 2026}, "relator": None}]

REUNIAO = {"codigo": "15133", "dataInicio": "2026-12-09T09:00:00.000", "situacao": "Realizada", "titulo": "5ª Reunião", "local": "Plenário 3",
           "colegiadoCriador": {"sigla": "CCJ", "nome": "Comissão de Constituição e Justiça"},
           "partes": {"descricaoTipo": "Deliberativa", "itens": {"ordem": "1", "nome": "PL 3630/2025", "siglaResultado": "Aprovado o relatório"}}}


def coletor(tmp_path, eventos, reunioes=None):
    c = calendario.Coletor(base=tmp_path / "base", hoje=HOJE, registro={})
    pedidos = []

    def json(url, **k):
        pedidos.append(url)
        if url.endswith("/pauta"):
            return {"dados": PAUTA}
        if "/eventos" in url:
            return {"dados": eventos if k["params"]["pagina"] == 1 else []}
        return {"AgendaReuniao": {"reunioes": {"reuniao": reunioes if reunioes is not None else []}}}

    c.json = json
    c.pedidos = pedidos
    return c


def lidos(c, casa):
    return {r["id_fonte"]: r for r in c.armazem.ler(c.CHAVE, "pauta") if r["casa"] == casa}


def test_camara_grava_evento_com_itens_em_ordem_e_so_o_id_da_proposicao(tmp_path):
    c = coletor(tmp_path, [evento(1, "2026-12-10")])
    c.camara()
    r = lidos(c, "camara")["1"]
    assert r["data"] == "2026-12-10" and r["hora"] == "10:00" and r["orgao"] == "PLEN" and r["titulo"] == "Pauta do dia"
    assert [i["rotulo"] for i in r["itens"]] == ["PL 5/2026", "REQ 1/2026"] and r["itens"][0]["prop"] == 7
    assert "ementa" not in r["itens"][0] and r["itens_em"] == "2026-12-09"


def test_camara_nao_le_pauta_de_cancelado_nem_de_evento_fora_da_janela(tmp_path):
    c = coletor(tmp_path, [evento(1, "2026-12-10", "Cancelada"), evento(2, "2026-12-12"), evento(3, "2027-01-20"), evento(4, "2026-12-01")])
    c.camara()
    assert [u for u in c.pedidos if u.endswith("/pauta")] == [f"{calendario.CAMARA_API}/eventos/2/pauta"]
    assert len(lidos(c, "camara")) == 4


def test_camara_mantem_pauta_ja_lida_quando_o_evento_sai_da_janela_de_leitura(tmp_path):
    c = coletor(tmp_path, [evento(2, "2026-12-12")])
    c.camara()
    c.hoje = date(2026, 12, 30)
    c.json = lambda url, **k: {"dados": [evento(2, "2026-12-12")] if "/eventos" in url and k["params"]["pagina"] == 1 else []}
    c.camara()
    r = lidos(c, "camara")["2"]
    assert len(r["itens"]) == 2 and r["itens_em"] == "2026-12-09"


def test_camara_falha_na_pauta_nao_perde_o_evento(tmp_path):
    c = coletor(tmp_path, [evento(1, "2026-12-10")])
    base = c.json
    c.json = lambda url, **k: (_ for _ in ()).throw(RuntimeError("fora do ar")) if url.endswith("/pauta") else base(url, **k)
    c.camara()
    assert lidos(c, "camara")["1"]["itens"] == []
    assert any("pauta do evento 1" in a for a in c.avisos)


def test_camara_orcamento_de_pautas(tmp_path):
    c = coletor(tmp_path, [evento(i, "2026-12-10") for i in range(1, 6)])
    c.orcamento = 2
    c.camara()
    assert len([u for u in c.pedidos if u.endswith("/pauta")]) == 2 and len(lidos(c, "camara")) == 5


def test_senado_aceita_parte_e_item_unicos_e_guarda_o_resultado(tmp_path):
    c = coletor(tmp_path, [], [REUNIAO])
    c.senado()
    r = lidos(c, "senado")["15133"]
    assert r["orgao"] == "CCJ" and r["tipo"] == "Deliberativa" and r["situacao"] == "Realizada" and r["hora"] == "09:00"
    assert r["itens"] == [{"ordem": 1, "rotulo": "PL 3630/2025", "resultado": "Aprovado o relatório"}]
    assert r["url"].endswith("reuniao=15133")


def test_senado_sem_reunioes_nao_quebra(tmp_path):
    c = coletor(tmp_path, [])
    c.senado()
    assert lidos(c, "senado") == {}


def test_senado_pede_um_mes_por_vez(tmp_path):
    c = coletor(tmp_path, [])
    c.completa = False
    c.senado()
    assert c.pedidos[0].endswith("/comissao/agenda/20261202/20261231") and c.pedidos[-1].endswith("/20270201/20270207")
    assert len(c.pedidos) == 3


def test_grava_no_ano_da_data(tmp_path):
    c = coletor(tmp_path, [evento(1, "2026-12-10")])
    c.camara()
    assert Armazem(tmp_path / "base").anos("calendario", "pauta") == [2026]


def test_camara_pede_uma_semana_por_vez_e_pagina_ate_a_ultima(tmp_path):
    c = calendario.Coletor(base=tmp_path / "base", hoje=HOJE, registro={})
    c.completa = False
    pedidos = []

    def json(url, **k):
        p = k["params"]
        pedidos.append((p["dataInicio"], p["dataFim"], p["pagina"]))
        if p["dataInicio"] == "2026-12-02" and p["pagina"] == 1:
            return {"dados": [evento(i, "2026-12-03", "Cancelada") for i in range(100)]}
        return {"dados": [evento(1000 + len(pedidos), p["dataInicio"], "Cancelada")]}

    c.json = json
    c.camara()
    assert pedidos[:3] == [("2026-12-02", "2026-12-08", 1), ("2026-12-02", "2026-12-08", 2), ("2026-12-09", "2026-12-15", 1)]
    assert pedidos[-1][1] == "2027-02-07" and len(lidos(c, "camara")) == 100 + len(pedidos) - 1
