import csv
import io
import json
import zipfile
from datetime import date
from types import SimpleNamespace

import pytest
import requests

from coleta import contratos, legado
from coleta.base import PrazoEsgotado
from coleta.federal import receita as pacote
from coleta.federal.receita import legado as modulo
from nucleo.armazem import Armazem
from nucleo.esquemas.fontes import Coletor as Cadastro

HOJE = date(2026, 12, 7)
REGISTRO = {"receita": Cadastro(chave="receita", grupo="tse", frequencia="evento")}
TIM = "02421421"
VIVO = "02558157"


def zip_csv(linhas):
    buf = io.StringIO()
    csv.writer(buf, delimiter=";", quoting=csv.QUOTE_ALL, lineterminator="\n").writerows(linhas)
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        z.writestr("K3241.K03200Y0.D60913.ESTABELE", buf.getvalue().encode("latin-1"))
    return saida.getvalue()


def estab(raiz, ordem, matriz, situacao, abertura, cnae, sec="", uf="SP", mun="7107"):
    c = [""] * 30
    c[:4] = [raiz, ordem, "00", matriz]
    c[5], c[6], c[10], c[11], c[12], c[19], c[20] = situacao, "20200101", abertura, cnae, sec, uf, mun
    return c


def arquivos_do_mes():
    cont = {}
    for i in pacote.PARTES:
        cont[f"Empresas{i}.zip"] = zip_csv([[TIM, "TIM S A", "2046", "10", "1.000.000,50", "05", ""], ["99999999", "Outra", "2062", "49", "0,00", "01", ""]]
                                           if i == 0 else [])
        cont[f"Estabelecimentos{i}.zip"] = zip_csv([estab(TIM, "0001", "1", "02", "19981101", "6190601", "6110801,6190699"),
                                                    estab(TIM, "0002", "2", "02", "20100101", "6190601"),
                                                    estab(VIVO, "0001", "1", "08", "00000000", "6110801"),
                                                    estab("99999999", "0001", "1", "02", "20200101", "4711302")] if i == 0 else [])
        cont[f"Socios{i}.zip"] = zip_csv([[TIM, "1", "TELECOM ITALIA", "***000000**", "22", "19981101", "", "", "", "", "0"],
                                          [TIM, "2", "Ana  Souza", "***123456**", "49", "20200101", "", "", "", "", "5"],
                                          ["99999999", "2", "Fora", "", "49", "", "", "", "", "", "0"]] if i == 0 else [])
    cont["Cnaes.zip"] = zip_csv([["6190601", "Provedores de acesso"], ["6110801", "Telefonia"], ["6190699", "Outras"], ["4711302", "Supermercados"]])
    cont["Naturezas.zip"] = zip_csv([["2046", "Sociedade Anônima Aberta"], ["2062", "Sociedade Limitada"]])
    cont["Qualificacoes.zip"] = zip_csv([["22", "Sócio"], ["49", "Sócio-Administrador"]])
    cont["Municipios.zip"] = zip_csv([["7107", "SAO PAULO"], ["1", "Outro"]])
    return cont


class Corpo:
    def __init__(self, corpo, status=200):
        self.corpo, self.status_code = corpo, status
        self.headers = {"Content-Length": str(len(corpo))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def close(self):
        pass

    def iter_content(self, n):
        yield self.corpo[:4]
        yield self.corpo[4:]


class Servidor:
    """`get` do coletor: consulta do tamanho (sem Range), download com Range, queda de conexão e servidor que ignora Range."""

    def __init__(self, conteudo, meses=("2026-11",), ignora_range=False, falhas=0):
        self.conteudo, self.meses, self.ignora_range, self.falhas = conteudo, meses, ignora_range, falhas
        self.pedidos, self.ranges, self.auth = [], [], []

    def __call__(self, url, headers=None, auth=None, **kw):
        mes, nome = url.rsplit("/", 2)[-2:]
        self.pedidos.append((mes, nome))
        self.auth.append(auth)
        if mes not in self.meses or nome not in self.conteudo:
            raise requests.HTTPError("404", response=SimpleNamespace(status_code=404))
        dados = self.conteudo[nome]
        if headers:
            self.ranges.append(headers["Range"])
            if self.falhas:
                self.falhas -= 1
                raise requests.exceptions.ConnectionError("caiu")
            inicio = int(headers["Range"][6:-1] or 0)
            if inicio and not self.ignora_range:
                return Corpo(dados[inicio:], 206)
        return Corpo(dados, 200)


def coletor(tmp_path, servidor, **kw):
    fornecedores = tmp_path / "fornecedores.json"
    fornecedores.write_text(json.dumps([{"id": f"for_{TIM}", "tipo": "PJ"}, {"id": f"for_{VIVO}", "tipo": "PJ"}, {"id": "for_pf_abc", "tipo": "PF"}, {"id": "for_n_x"}]),
                            encoding="utf-8")
    c = pacote.Coletor(base=tmp_path / "base", hoje=HOJE, registro=REGISTRO, cache=tmp_path / "cache", fornecedores=fornecedores, **kw)
    c.get = servidor
    return c


@pytest.fixture(autouse=True)
def sem_pausa(monkeypatch):
    pausas = []
    monkeypatch.setattr(pacote.time, "sleep", pausas.append)
    monkeypatch.setattr(pacote, "TENTATIVAS", 3)
    return pausas


def test_data_receita_so_aceita_data_que_existe():
    assert pacote.data_receita("20190315") == "2019-03-15"
    assert all(pacote.data_receita(t) is None for t in ("0", "00000000", "20190230", "", None, "2019-03-15"))


def test_montar_guarda_so_fornecedores_matriz_socios_e_tabelas(tmp_path):
    pasta = tmp_path / "mes"
    for nome, dados in arquivos_do_mes().items():
        (pasta / nome).parent.mkdir(parents=True, exist_ok=True)
        (pasta / nome).write_bytes(dados)
    saida, tabelas = pacote.montar(pasta, {TIM, VIVO})
    assert set(saida) == {TIM, VIVO}
    t = saida[TIM]
    assert t["razaoSocial"] == "TIM S A" and t["capitalSocial"] == 1000000.5 and t["porte"] == "05" and t["natureza"] == "2046"
    assert t["abertura"] == "1998-11-01" and t["situacao"] == "02" and t["cnaePrincipal"] == "6190601" and t["cnaesSecundarios"] == ["6110801", "6190699"]
    assert t["estabelecimentos"] == 2 and t["uf"] == "SP" and t["municipio"] == "7107"
    assert t["socios"] == [["TELECOM ITALIA", "22", "1998-11-01", "1"], ["Ana Souza", "49", "2020-01-01", "2"]]
    assert "***" not in json.dumps(saida) and "123456" not in json.dumps(saida)
    assert "abertura" not in saida[VIVO] and saida[VIVO]["situacao"] == "08"
    assert "4711302" not in tabelas["cnae"]
    assert tabelas["cnae"]["6110801"] == "Telefonia" and tabelas["natureza"] == {"2046": "Sociedade Anônima Aberta"}
    assert tabelas["municipio"] == {"7107": "SAO PAULO"} and tabelas["qualificacao"] == {"22": "Sócio", "49": "Sócio-Administrador"}


def test_fornecedores_so_pj(tmp_path):
    arq = tmp_path / "forn.json"
    arq.write_text(json.dumps([{"id": f"for_{TIM}", "tipo": "PJ"}, {"id": "for_pf_abc", "tipo": "PF"}, {"id": "for_n_x"}]), encoding="utf-8")
    assert pacote.raizes_dos_fornecedores(arq) == {TIM}
    with pytest.raises(RuntimeError, match="falta"):
        pacote.raizes_dos_fornecedores(tmp_path / "nao_existe.json")
    assert pacote.arquivos()[0] == "Empresas0.zip" and len(pacote.arquivos()) == 34


# ================================================================ competência e download

def test_competencia_e_a_mais_recente_publicada(tmp_path):
    srv = Servidor(arquivos_do_mes(), meses=("2026-10",))
    assert coletor(tmp_path, srv).competencia() == "2026-10"
    assert [m for m, _ in srv.pedidos] == ["2026-12", "2026-11", "2026-10"]
    assert coletor(tmp_path, srv, mes="2025-01").competencia() == "2025-01"


def test_competencia_sem_arquivo_nos_ultimos_meses_levanta(tmp_path):
    with pytest.raises(RuntimeError, match="nenhuma competência"):
        coletor(tmp_path, Servidor(arquivos_do_mes(), meses=())).competencia()


def pequeno(tmp_path, **kw):
    srv = Servidor({"Cnaes.zip": b"0123456789", "Socios0.zip": b"abcdef"}, **kw)
    return srv, coletor(tmp_path, srv, mes="2026-11")


def test_baixar_grava_arquivos_com_credencial(tmp_path):
    srv, c = pequeno(tmp_path)
    c.baixar_arquivo("2026-11", "Cnaes.zip")
    c.baixar_arquivo("2026-11", "Socios0.zip")
    pasta = tmp_path / "cache" / "receita" / "2026-11"
    assert (pasta / "Cnaes.zip").read_bytes() == b"0123456789" and (pasta / "Socios0.zip").read_bytes() == b"abcdef"
    assert not list(pasta.glob("*.tmp"))
    assert set(srv.auth) == {(pacote.TOKEN, "")}


def test_baixar_pula_http_diferente_de_200(tmp_path):
    srv, c = pequeno(tmp_path)
    c.baixar_arquivo("2026-11", "Naturezas.zip")
    assert any("Naturezas.zip: HTTP 404" in a for a in c.avisos)
    assert not (tmp_path / "cache" / "receita" / "2026-11" / "Naturezas.zip").exists()


def test_baixar_ja_baixado_nao_baixa_de_novo(tmp_path):
    srv, c = pequeno(tmp_path)
    pasta = tmp_path / "cache" / "receita" / "2026-11"
    pasta.mkdir(parents=True)
    (pasta / "Cnaes.zip").write_bytes(b"0123456789")
    c.baixar_arquivo("2026-11", "Cnaes.zip")
    assert srv.ranges == []


def test_baixar_retoma_download_parcial(tmp_path):
    srv, c = pequeno(tmp_path)
    pasta = tmp_path / "cache" / "receita" / "2026-11"
    pasta.mkdir(parents=True)
    (pasta / "Cnaes.tmp").write_bytes(b"0123")
    c.baixar_arquivo("2026-11", "Cnaes.zip")
    assert srv.ranges == ["bytes=4-"]
    assert (pasta / "Cnaes.zip").read_bytes() == b"0123456789" and not (pasta / "Cnaes.tmp").exists()


def test_baixar_servidor_ignora_range_recomeca(tmp_path):
    srv, c = pequeno(tmp_path, ignora_range=True)
    pasta = tmp_path / "cache" / "receita" / "2026-11"
    pasta.mkdir(parents=True)
    (pasta / "Cnaes.tmp").write_bytes(b"0123")
    c.baixar_arquivo("2026-11", "Cnaes.zip")
    assert (pasta / "Cnaes.zip").read_bytes() == b"0123456789"


def test_baixar_parcial_maior_que_esperado_e_descartado(tmp_path):
    srv, c = pequeno(tmp_path)
    pasta = tmp_path / "cache" / "receita" / "2026-11"
    pasta.mkdir(parents=True)
    (pasta / "Cnaes.tmp").write_bytes(b"x" * 50)
    c.baixar_arquivo("2026-11", "Cnaes.zip")
    assert srv.ranges == []
    assert (pasta / "Cnaes.zip").read_bytes() == b"0123456789"


def test_baixar_parcial_completo_so_renomeia(tmp_path):
    srv, c = pequeno(tmp_path)
    pasta = tmp_path / "cache" / "receita" / "2026-11"
    pasta.mkdir(parents=True)
    (pasta / "Cnaes.tmp").write_bytes(b"0123456789")
    c.baixar_arquivo("2026-11", "Cnaes.zip")
    assert srv.ranges == [] and (pasta / "Cnaes.zip").read_bytes() == b"0123456789"


def test_baixar_conexao_cai_e_tenta_de_novo(tmp_path, sem_pausa, capsys):
    srv, c = pequeno(tmp_path, falhas=2)
    pasta = tmp_path / "cache" / "receita" / "2026-11"
    pasta.mkdir(parents=True)
    (pasta / "Cnaes.tmp").write_bytes(b"0123")
    c.baixar_arquivo("2026-11", "Cnaes.zip")
    assert (pasta / "Cnaes.zip").read_bytes() == b"0123456789"
    assert sem_pausa == [5, 10]
    out = capsys.readouterr().out
    assert "conexão caiu (ConnectionError), tentativa 1/3" in out and "tentativa 2/3" in out


def test_baixar_esgota_tentativas(tmp_path, sem_pausa):
    srv, c = pequeno(tmp_path, falhas=99)
    pasta = tmp_path / "cache" / "receita" / "2026-11"
    pasta.mkdir(parents=True)
    (pasta / "Cnaes.tmp").write_bytes(b"0123")
    with pytest.raises(OSError, match="Cnaes.zip: não baixou após 3 tentativas"):
        c.baixar_arquivo("2026-11", "Cnaes.zip")
    assert sem_pausa == [5, 10, 15]
    assert not (pasta / "Cnaes.zip").exists()


def test_baixar_tamanho_diferente_apaga_e_levanta(tmp_path):
    srv, c = pequeno(tmp_path)
    pasta = tmp_path / "cache" / "receita" / "2026-11"
    pasta.mkdir(parents=True)
    (pasta / "Cnaes.tmp").write_bytes(b"01234")
    srv.conteudo["Cnaes.zip"] = b"0123456789"
    original = srv.__call__

    def cortado(url, headers=None, **kw):
        r = original(url, headers=headers, **kw)
        if headers:
            r.corpo = r.corpo[:-3]
        return r

    c.get = cortado
    with pytest.raises(OSError, match="tamanho diferente do esperado \\(10\\)"):
        c.baixar_arquivo("2026-11", "Cnaes.zip")
    assert not (pasta / "Cnaes.zip").exists() and not (pasta / "Cnaes.tmp").exists()


def test_prazo_esgotado_nao_vira_nova_tentativa(tmp_path):
    srv, c = pequeno(tmp_path)
    c.get = lambda *a, **k: (_ for _ in ()).throw(PrazoEsgotado("fim"))
    with pytest.raises(PrazoEsgotado):
        c.baixar_arquivo("2026-11", "Cnaes.zip")


# ================================================================ coleta completa, incremental e legado

def completo(tmp_path):
    srv = Servidor(arquivos_do_mes())
    return srv, coletor(tmp_path, srv)


def test_rodar_grava_empresas_tabelas_e_marca_e_limpa_o_cache(tmp_path):
    srv, c = completo(tmp_path)
    assert c.rodar() == 0 and c.estado["etapas_falhas"] == []
    armazem = Armazem(tmp_path / "base")
    empresas = {r["id_fonte"]: r for r in armazem.ler("receita", "empresa")}
    assert set(empresas) == {TIM, VIVO}
    assert empresas[TIM]["nome"] == "TIM S A" and empresas[TIM]["uf"] == "SP" and empresas[TIM]["detalhes"]["estabelecimentos"] == 2
    assert {r["id_fonte"] for r in armazem.ler("receita", "tabela")} == set(pacote.modelos.NOMES_DE_TABELA)
    marca = next(armazem.ler("receita", "marca"))
    assert marca["detalhes"]["competencia"] == "2026-11" and marca["detalhes"]["empresas"] == 2
    assert not list((tmp_path / "cache" / "receita" / "2026-11").glob("*"))


def test_incremental_mesma_competencia_e_fornecedores_nao_baixa_de_novo(tmp_path):
    srv, c = completo(tmp_path)
    c.rodar()
    srv2 = Servidor(arquivos_do_mes())
    c2 = coletor(tmp_path, srv2)
    c2.rodar()
    assert not any(n != "Cnaes.zip" for _, n in srv2.pedidos)
    assert c2.contagem == {}


def test_nova_competencia_ou_novos_fornecedores_refazem(tmp_path):
    srv, c = completo(tmp_path)
    c.rodar()
    srv2 = Servidor(arquivos_do_mes(), meses=("2026-11", "2026-12"))
    coletor(tmp_path, srv2).rodar()
    assert ("2026-12", "Socios9.zip") in srv2.pedidos
    srv3 = Servidor(arquivos_do_mes(), meses=("2026-12",))
    c3 = coletor(tmp_path, srv3)
    c3.fornecedores.write_text(json.dumps([{"id": f"for_{TIM}", "tipo": "PJ"}]), encoding="utf-8")
    c3.rodar()
    assert ("2026-12", "Socios9.zip") in srv3.pedidos
    assert {r["id_fonte"] for r in Armazem(tmp_path / "base").ler("receita", "empresa")} == {TIM}


def test_sem_fornecedores_avisa_e_nao_baixa(tmp_path):
    srv = Servidor(arquivos_do_mes())
    c = pacote.Coletor(base=tmp_path / "base", hoje=HOJE, registro=REGISTRO, cache=tmp_path / "cache", fornecedores=tmp_path / "nao_existe.json")
    c.get = srv
    c.rodar()
    assert srv.pedidos == [] and c.estado["etapas_falhas"] == ["baixar", "empresas"]


def amostra(raiz):
    cnpj = raiz / "receita" / "cnpj"
    cnpj.mkdir(parents=True)
    (cnpj / "02.json").write_text(json.dumps({TIM: {"razaoSocial": "TIM S A", "natureza": "2046", "capitalSocial": 1000000.5, "porte": "05",
                                                    "estabelecimentos": 2, "situacao": "02", "situacaoData": "2020-01-01", "abertura": "1998-11-01",
                                                    "cnaePrincipal": "6190601", "cnaesSecundarios": ["6110801"], "uf": "SP", "municipio": "7107",
                                                    "socios": [["TELECOM ITALIA", "22", "1998-11-01", "1"]]},
                                              VIVO: {"estabelecimentos": 1, "situacao": "08"}}, ensure_ascii=False), encoding="utf-8")
    (raiz / "receita" / "tabelas.json").write_text(json.dumps({"cnae": {"6190601": "Provedores"}, "natureza": {}, "qualificacao": {"22": "Sócio"},
                                                               "municipio": {"7107": "SAO PAULO"}}), encoding="utf-8")
    (raiz / "receita" / "_coleta.json").write_text(json.dumps({"competencia": "2026-09", "coletadoEm": "2026-10-01T10:00:00+00:00", "empresas": 2,
                                                               "fonte": pacote.BASE, "versao": 1}), encoding="utf-8")


def lidos(raiz):
    return {str(p.relative_to(raiz)).replace("\\", "/"): json.loads(p.read_text(encoding="utf-8")) for p in sorted((raiz / "receita").rglob("*.json"))}


def test_ida_e_volta(tmp_path):
    dados = tmp_path / "dados"
    amostra(dados)
    armazem = Armazem(tmp_path / "base")
    assert legado.migrar_tudo(dados, armazem, REGISTRO)["receita"] == 2 + 4 + 1
    saida = tmp_path / "saida"
    legado.exportar_tudo(tmp_path / "base", saida, REGISTRO)
    assert lidos(saida) == lidos(dados)


def test_registros_migrados_tem_fonte_e_url(tmp_path):
    amostra(tmp_path / "dados")
    registros = {(r.ENTIDADE, r.id_fonte): r for r in modulo.migrar(tmp_path / "dados")}
    e = registros[("empresa", TIM)]
    assert e.fonte_id == "receita.receita_cnpj" and e.nome == "TIM S A" and e.url.startswith("https://arquivos.receitafederal.gov.br")
    assert "razaoSocial" not in e.detalhes and e.detalhes["socios"] == [["TELECOM ITALIA", "22", "1998-11-01", "1"]]


def test_contrato_e_etapas(tmp_path):
    assert "receita_cnpj" in [d["nome"] for d in contratos.descobrir_contratos(REGISTRO)]
    assert [n for n, _ in coletor(tmp_path, Servidor({})).etapas()] == ["baixar", "empresas"]
