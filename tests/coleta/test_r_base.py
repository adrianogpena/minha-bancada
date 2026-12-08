from datetime import date

import pytest
import requests

from coleta import base as modulo
from coleta.base import Coletor, PrazoEsgotado
from nucleo.esquemas import Despesa
from nucleo.esquemas.fontes import Coletor as Cadastro
from nucleo.esquemas.fontes import Fonte

HOJE = date(2026, 12, 7)


def cadastro(chave="brinquedo", brasil=False, prazo_min=25, pausa=0.0):
    fontes = [Fonte(id="f", nome="F", host="api.exemplo.br", tipo="REST", pausa=pausa)]
    return {chave: Cadastro(chave=chave, grupo="g", brasil=brasil, prazo_min=prazo_min, fontes=fontes)}


def desp(id_fonte, ano=2026, mes=1):
    return Despesa(fonte_id="brinquedo", id_fonte=id_fonte, casa="x", tipo="cota", ano=ano, mes=mes, valor=1.0)


class Brinquedo(Coletor):
    CHAVE = "brinquedo"

    def __init__(self, *a, falhar=(), **kw):
        super().__init__(*a, **kw)
        self.falhar = falhar
        self.rodadas = []

    def etapas(self):
        return [("a", lambda: self.passo("a")), ("b", lambda: self.passo("b")), ("c", lambda: self.passo("c"))]

    def passo(self, nome):
        self.rodadas.append(nome)
        if nome in self.falhar:
            raise ValueError("quebrou " + nome)
        self.gravar([desp(nome)])


def novo(tmp_path, **kw):
    kw.setdefault("registro", cadastro())
    return Brinquedo(base=tmp_path, hoje=HOJE, **kw)


def test_falha_de_etapa_nao_derruba_as_outras(tmp_path):
    c = novo(tmp_path, falhar=("b",))
    assert c.rodar() == 0
    assert c.rodadas == ["a", "b", "c"]
    estado = c.armazem.estado("brinquedo")
    assert estado["etapas_falhas"] == ["b"]
    assert estado["registros"] == {"despesa": 2}
    assert estado["ultima_leitura"] == "2026-12-07"
    assert "duracao_s" in estado
    assert any("quebrou b" in a for a in estado["avisos"])
    assert [d["id_fonte"] for d in c.armazem.ler("brinquedo", "despesa")] == ["a", "c"]


def test_prazo_encerra_limpo(tmp_path):
    c = novo(tmp_path, prazo_min=0)
    with pytest.raises(PrazoEsgotado):
        c.checar_prazo()
    c.etapas = lambda: [("a", lambda: c.get("https://api.exemplo.br/x")), ("b", lambda: c.gravar([desp("b")]))]
    assert c.rodar() == 0
    estado = c.armazem.estado("brinquedo")
    assert estado["etapas_falhas"] == ["a"]
    assert "prazo esgotado" in estado["avisos"][0]
    assert list(c.armazem.ler("brinquedo", "despesa")) == []


def test_prazo_vem_do_registro_e_do_ambiente(tmp_path, monkeypatch):
    assert novo(tmp_path, registro=cadastro(prazo_min=7)).prazo_min == 7
    monkeypatch.setenv("ESTADUAIS_PRAZO_MIN", "3")
    assert novo(tmp_path).prazo_min == 3


def test_completa_vencida_e_incremental(tmp_path):
    c = novo(tmp_path)
    assert c.completa
    c.marcar_completa()
    c.salvar_estado()
    assert not c.completa
    assert not novo(tmp_path).completa
    assert not Brinquedo(base=tmp_path, hoje=date(2026, 12, 20), registro=cadastro()).completa
    assert Brinquedo(base=tmp_path, hoje=date(2026, 12, 21), registro=cadastro()).completa


def test_anos_faltando_e_ano_encerrado(tmp_path):
    c = novo(tmp_path)
    c.gravar([desp("1", 2023), desp("2", 2025)])
    assert c.anos_faltando("despesa", [2023, 2024, 2025]) == [2024]
    assert c.ano_encerrado("despesa", 2023)
    assert not c.ano_encerrado("despesa", 2024)
    assert not c.ano_encerrado("despesa", 2025)


def test_meses_a_ler_incremental(tmp_path):
    c = novo(tmp_path)
    c.gravar([desp(str(m), 2026, m) for m in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10)])
    c.gravar([desp("a", 2023, 1)])
    assert c.meses_a_ler("despesa", 2026, 2) == list(range(1, 13))
    c.marcar_completa()
    assert c.meses_a_ler("despesa", 2026, 2) == [11, 12]
    assert c.meses_a_ler("despesa", 2026, 4) == [9, 10, 11, 12]
    assert c.meses_a_ler("despesa", 2023, 2) == []
    assert c.meses_a_ler("despesa", 2027, 2) == []


def test_escalonar_cai_uma_vez_por_ciclo(tmp_path):
    chaves = [f"k{i}" for i in range(30)]
    dias = [date.fromordinal(HOJE.toordinal() + d) for d in range(5)]
    for chave in chaves:
        caiu = [Brinquedo(base=tmp_path, hoje=d, registro=cadastro()).escalonar(chave, 5) for d in dias]
        assert sum(caiu) == 1


def test_ritmo_do_proprio_coletor_vale_sobre_o_dos_outros(tmp_path):
    registro = cadastro(pausa=0.5)
    registro["outro"] = Cadastro(chave="outro", grupo="g", fontes=[Fonte(id="o", nome="O", host="api.exemplo.br", tipo="REST", pausa=3.0)])
    assert novo(tmp_path, registro=registro)._ritmo["api.exemplo.br"][1] == 0.5


def test_proxy_so_para_host_brasil(tmp_path, monkeypatch):
    monkeypatch.setenv("PROXY_BR", "socks5h://127.0.0.1:1080")
    pedidos = []

    def falso(self, url, **kw):
        pedidos.append(kw.get("proxies"))
        r = requests.Response()
        r.status_code = 200
        r._content = b"{}"
        return r

    monkeypatch.setattr(requests.Session, "get", falso)
    registro = cadastro(brasil=True)
    registro["outro"] = Cadastro(chave="outro", grupo="g", fontes=[Fonte(id="o", nome="O", host="aberto.exemplo.org", tipo="REST")])
    c = novo(tmp_path, registro=registro)
    assert c.json("https://api.exemplo.br/a") == {}
    c.baixar("https://aberto.exemplo.org/b")
    assert pedidos[0] == {"http": "socks5h://127.0.0.1:1080", "https": "socks5h://127.0.0.1:1080"}
    assert pedidos[1] is None


def test_cadeia_de_certificados_por_host(tmp_path, monkeypatch):
    vistos = []

    def falso(self, url, **kw):
        vistos.append(kw.get("verify"))
        r = requests.Response()
        r.status_code = 200
        return r

    class ComCadeia(Brinquedo):
        CADEIAS = {"api.exemplo.br": tmp_path / "cadeia.pem"}

    monkeypatch.setattr(requests.Session, "get", falso)
    ComCadeia(base=tmp_path, hoje=HOJE, registro=cadastro()).get("https://api.exemplo.br/")
    assert vistos == [str(tmp_path / "cadeia.pem")]


def test_post_usa_proxy_cadeia_prazo_e_levanta_em_erro(tmp_path, monkeypatch):
    monkeypatch.setenv("PROXY_BR", "socks5h://127.0.0.1:1080")
    vistos, status = [], [200, 500]

    def falso(self, url, **kw):
        vistos.append(kw)
        r = requests.Response()
        r.status_code = status.pop(0)
        r._content = b'{"ok": 1}'
        return r

    class ComCadeia(Brinquedo):
        CADEIAS = {"api.exemplo.br": tmp_path / "cadeia.pem"}

    monkeypatch.setattr(requests.Session, "post", falso)
    c = ComCadeia(base=tmp_path, hoje=HOJE, registro=cadastro(brasil=True))
    assert c.post("https://api.exemplo.br/x", data={"ano": 2026}).json() == {"ok": 1}
    assert vistos[0]["data"] == {"ano": 2026}
    assert vistos[0]["verify"] == str(tmp_path / "cadeia.pem")
    assert vistos[0]["proxies"]["https"] == "socks5h://127.0.0.1:1080"
    with pytest.raises(requests.HTTPError):
        c.post("https://api.exemplo.br/x")
    with pytest.raises(PrazoEsgotado):
        novo(tmp_path, prazo_min=0).post("https://api.exemplo.br/x")


def test_gravar_amostra_so_com_a_variavel(tmp_path, monkeypatch):
    monkeypatch.setattr(modulo, "RAIZ", tmp_path)
    c = novo(tmp_path)
    c.gravar_amostra("x", {"a": 1})
    assert not (tmp_path / "tests").exists()
    monkeypatch.setenv("MB_GRAVAR_AMOSTRAS", "1")
    c.gravar_amostra("x", {"a": 1})
    assert (tmp_path / "tests" / "fixtures" / "contratos" / "x.json").exists()


def test_ligar_acumula_em_ligacoes_json(tmp_path):
    import json

    c = novo(tmp_path)
    c.ligar(["Ana"], [{"id": "d1", "nome": "Ana"}], uf="XX")
    c.ligar(["Bia", "Caio"], [{"id": "d2", "nome": "Bia"}], uf="XX")
    assert json.loads((tmp_path / "brinquedo" / "ligacoes.json").read_text(encoding="utf-8")) == {
        "nomes": {"Ana": ["d1", "nome", "média"], "Bia": ["d2", "nome", "média"]}, "ambiguos": {}, "semPar": ["Caio"]}
