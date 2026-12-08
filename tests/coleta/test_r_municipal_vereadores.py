import json
import zipfile
from datetime import date
from io import BytesIO
from types import SimpleNamespace

import pytest

from coleta import legado
from coleta.base import PrazoEsgotado
from coleta.municipal import vereadores
from coleta.municipal.vereadores import comum, tce
from coleta.municipal.vereadores import legado as ponte
from nucleo import fontes
from nucleo.armazem import Armazem

HOJE = date(2026, 12, 7)

PE = [
    {"UnidadeJurisdicionadaTCE": "100", "NomeUJ": "Câmara Municipal de Afogados da Ingazeira", "CPFServidor": "***.212.314-**", "NomeServidor": "JOSE LIMA",
     "Matricula": "1", "NomeCargo": "VEREADOR", "NomeTipoVinculo": "Eletivo", "DataIngresso": "2025-01-01"},
    {"UnidadeJurisdicionadaTCE": "100", "NomeUJ": "Câmara Municipal de Afogados da Ingazeira", "CPFServidor": "***.111.222-**", "NomeServidor": "ANA SUPLENTE",
     "Matricula": "9", "NomeCargo": "VEREADOR(A)", "NomeTipoVinculo": "Eletivo", "DataIngresso": "2025-06-10", "DataAfastamento": "2026-03-01"},
    {"UnidadeJurisdicionadaTCE": "100", "NomeUJ": "Câmara Municipal de Afogados da Ingazeira", "CPFServidor": "***.212.314-**", "NomeServidor": "JOSE LIMA",
     "Matricula": "1", "NomeCargo": "VEREADOR", "NomeTipoVinculo": "Eletivo", "DataIngresso": "2021-01-01", "DataAfastamento": "2024-12-31"},
    {"UnidadeJurisdicionadaTCE": "100", "NomeUJ": "Câmara Municipal de Afogados da Ingazeira", "NomeServidor": "FULANO", "NomeCargo": "ASSESSOR DE VEREADOR",
     "NomeTipoVinculo": "Comissionado", "DataIngresso": "2025-02-01"},
]

CSV_PB = ("nome_municipio;codigo_unidade_gestora;descricao_unidade_gestora;cpf_cnpj;nome_servidor;tipo_cargo;descricao_cargo;valor_vantagem;data_admissao;matricula;ano_mes\n"
          "Agua Branca;101001;Câmara Municipal de Água Branca;12345678909;MARIA A;Eletivos;00000001 - VEREADOR;6.000;01/01/2025;56;202601\n"
          "Agua Branca;101001;Câmara Municipal de Água Branca;12345678909;MARIA A;Eletivos;00000001 - VEREADOR;6.000;01/01/2025;56;202602\n"
          "Agua Branca;101001;Câmara Municipal de Água Branca;98765432100;JOAO B;Eletivos;00000002 - VEREADOR PRESIDENTE;6.000;01/01/2025;57;202601\n"
          "Agua Branca;101001;Câmara Municipal de Água Branca;11111111111;SECRETARIA C;Comissionado;ASSESSOR;1.000;01/03/2025;58;202601\n")

LISTAGEM = ('<?xml version="1.0"?><ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><IsTruncated>false</IsTruncated>'
            "<CommonPrefixes><Prefix>dados-por-municipio/001/</Prefix></CommonPrefixes>"
            "<CommonPrefixes><Prefix>dados-por-municipio/002/</Prefix></CommonPrefixes></ListBucketResult>")


def zip_csv(texto: str) -> bytes:
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("servidores.csv", "﻿" + texto)
    return buf.getvalue()


def coletor(tmp_path, hoje=HOJE, **kw):
    return vereadores.Coletor(base=tmp_path / "base", hoje=hoje, registro={}, **kw)


def sem_arquivo():
    return type("Sem404", (Exception,), {"response": SimpleNamespace(status_code=404)})()


class Tce:
    """PE e PB simulados: `baixar` registra o (município, ano) pedido; o município 002 não tem arquivo."""

    def __init__(self, pe=PE, limite=1000):
        self.pe, self.limite, self.baixados = pe, limite, []

    def json(self, url, **kw):
        assert url == comum.PE_URL
        return {"resposta": {"conteudo": self.pe, "tamanhoResultado": len(self.pe), "limiteResultado": self.limite}}

    def get(self, url, **kw):
        assert url == comum.PB_BASE and kw["params"]["prefix"] == "dados-por-municipio/"
        return SimpleNamespace(text=LISTAGEM)

    def baixar(self, url, **kw):
        cod, ano = url.split("/")[-3], int(url[-8:-4])
        self.baixados.append((cod, ano))
        if cod == "002":
            raise sem_arquivo()
        return zip_csv(CSV_PB)


def ligar(c, falso):
    c.json, c.get, c.baixar = falso.json, falso.get, falso.baixar


def parlamentares(c, uf, ano=None):
    return [r for r in c.armazem.ler(c.CHAVE, "parlamentar", ano) if r["uf"] == uf]


# ------------------------------------------------------------------ funções puras

def test_itens_pe_filtra_eletivos_e_legislatura_atual():
    itens = tce.itens_pe(PE)
    assert [(i["nome"], i["ingresso"], i["afastamento"]) for i in itens] == [("JOSE LIMA", "2025-01-01", None), ("ANA SUPLENTE", "2025-06-10", "2026-03-01")]
    assert {i["municipio"] for i in itens} == {"Afogados da Ingazeira"}
    assert {i["cargo"] for i in itens} == {"VEREADOR"}


def test_cpf_mascarado_nunca_guarda_cpf_inteiro():
    assert comum.cpf_mascarado("123.456.789-09") == "***.456.789-**"
    assert comum.cpf_mascarado("12345678909") == "***.456.789-**"
    assert comum.cpf_mascarado("***.212.314-**") == "***.212.314-**"
    assert comum.cpf_mascarado("123") is None


def test_iso_aceita_iso_e_br():
    assert comum.iso("2025-01-01T00:00:00") == "2025-01-01"
    assert comum.iso("01/01/2025") == "2025-01-01"
    assert comum.iso("") is None


def test_pb_so_vereadores_e_agrega_por_matricula():
    linhas = tce.linhas_vereador_pb(zip_csv(CSV_PB))
    assert len(linhas) == 3
    por_nome = {i["nome"]: i for i in tce.itens_pb(linhas)}
    assert set(por_nome) == {"MARIA A", "JOAO B"}
    assert (por_nome["MARIA A"]["primeiroMes"], por_nome["MARIA A"]["ultimoMes"], por_nome["MARIA A"]["ingresso"]) == ("2026-01", "2026-02", "2025-01-01")
    assert por_nome["MARIA A"]["cpf"] == "***.456.789-**"


def test_mandatos_pb_deriva_afastamento_de_quem_sumiu_da_folha():
    itens = tce.itens_pb(tce.linhas_vereador_pb(zip_csv(CSV_PB)))
    ms = {m["nome"]: m for m in tce.mandatos_pb([itens])}
    assert ms["MARIA A"]["afastamento"] is None
    assert ms["JOAO B"]["afastamento"] == "2026-01-31"


def test_mandatos_pb_junta_anos():
    a = [{"municipio": "X", "unidade": "1", "nome": "N", "cpf": None, "cargo": "VEREADOR", "matricula": "5", "ingresso": "2025-01-01",
          "primeiroMes": "2025-01", "ultimoMes": "2025-12"}]
    b = [{**a[0], "ingresso": "2025-01-01", "primeiroMes": "2026-01", "ultimoMes": "2026-10"}]
    m = tce.mandatos_pb([a, b])
    assert len(m) == 1 and (m[0]["primeiroMes"], m[0]["ultimoMes"], m[0]["afastamento"]) == ("2025-01", "2026-10", None)


def test_codigos_pb_le_listagem_s3():
    xml = ('<?xml version="1.0"?><ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><IsTruncated>true</IsTruncated>'
           "<NextContinuationToken>abc</NextContinuationToken><CommonPrefixes><Prefix>dados-por-municipio/001/</Prefix></CommonPrefixes>"
           "<CommonPrefixes><Prefix>dados-por-municipio/002/</Prefix></CommonPrefixes></ListBucketResult>")
    assert tce.codigos_pb(xml) == (["001", "002"], "abc")


def test_municipio_da_camara_formas_do_tce():
    assert comum.municipio_da_camara("Câmara Municipal de Afogados da Ingazeira") == "Afogados da Ingazeira"
    assert comum.municipio_da_camara("Vereadores de Custódia") == "Custódia"
    assert comum.municipio_da_camara("Vereadores dos Palmares") == "Palmares"
    assert comum.municipio_da_camara("Câmara de Vereadores da Cidade do Paulista") == "Paulista"


# ------------------------------------------------------------------ coleta

def test_etapas_e_contratos(tmp_path):
    assert [n for n, _ in coletor(tmp_path).etapas()] == ["PE", "PB"] and vereadores.Coletor.CONTRATOS == []


def test_pe_grava_mandatos_sem_cpf_inteiro(tmp_path):
    c = coletor(tmp_path)
    ligar(c, Tce())
    tce.coletar_pe(c)
    registros = parlamentares(c, "PE")
    assert sorted(r["nome"] for r in registros) == ["ANA SUPLENTE", "JOSE LIMA"]
    ana = next(r for r in registros if r["nome"] == "ANA SUPLENTE")
    assert ana["url"] == comum.PE_URL and ana["fonte_id"] == "vereadores.tce_pe_vereadores" and ana["legislatura"] == "2025-2028"
    assert ana["detalhes"]["afastamento"] == "2026-03-01" and ana["detalhes"]["cpf"] == "***.111.222-**" and ana["detalhes"]["municipio"] == "Afogados da Ingazeira"
    assert [r["coletado_em"] for r in c.armazem.ler(c.CHAVE, "coleta_arquivo")] == ["2026-12-07"]


def test_pe_avisa_quando_bate_no_limite(tmp_path):
    c = coletor(tmp_path)
    ligar(c, Tce(limite=4))
    tce.coletar_pe(c)
    assert any("limite da API" in a for a in c.avisos)


def test_pb_le_cada_ano_e_pula_municipio_sem_arquivo(tmp_path):
    c = coletor(tmp_path)
    falso = Tce()
    ligar(c, falso)
    tce.coletar_pb(c)
    assert falso.baixados == [("001", 2025), ("002", 2025), ("001", 2026), ("002", 2026)]
    assert sorted(r["nome"] for r in parlamentares(c, "PB", 2026)) == ["JOAO B", "MARIA A"]
    maria = next(r for r in parlamentares(c, "PB", 2026) if r["nome"] == "MARIA A")
    assert maria["detalhes"]["primeiroMes"] == "2026-01" and maria["detalhes"]["cpf"] == "***.456.789-**" and maria["ano"] == 2026


def test_pb_ano_encerrado_nao_e_baixado_de_novo(tmp_path):
    c = coletor(tmp_path)
    ligar(c, Tce())
    tce.coletar_pb(c)
    depois = coletor(tmp_path, hoje=date(2027, 12, 7))
    falso = Tce()
    ligar(depois, falso)
    tce.coletar_pb(depois)
    assert sorted({a for _, a in falso.baixados}) == [2026, 2027]


def test_pb_erro_diferente_de_404_propaga(tmp_path):
    c = coletor(tmp_path)
    falso = Tce()
    ligar(c, falso)
    c.baixar = lambda url, **kw: (_ for _ in ()).throw(RuntimeError("fora do ar"))
    with pytest.raises(RuntimeError, match="fora do ar"):
        tce.coletar_pb(c)
    assert parlamentares(c, "PB") == []


def test_pe_que_falha_nao_derruba_pb(tmp_path):
    c = coletor(tmp_path)
    falso = Tce()
    ligar(c, falso)
    c.json = lambda url, **kw: (_ for _ in ()).throw(RuntimeError("fora do ar"))
    c.rodar()
    assert c.estado["etapas_falhas"] == ["PE"] and parlamentares(c, "PB", 2026)


def test_prazo_esgotado_no_meio_da_pb_nao_grava_o_ano(tmp_path):
    c = coletor(tmp_path)
    falso = Tce()
    ligar(c, falso)

    def baixar(url, **kw):
        raise PrazoEsgotado("prazo de coleta esgotado")

    c.baixar = baixar
    with pytest.raises(PrazoEsgotado):
        tce.coletar_pb(c)
    assert parlamentares(c, "PB") == []


# ------------------------------------------------------------------ ida e volta do legado

def antigo():
    pe = tce.itens_pe(PE)
    pb = tce.itens_pb(tce.linhas_vereador_pb(zip_csv(CSV_PB)))
    return {
        "PE/vereadores.json": {"coletadoEm": "2026-12-06", "fonte": comum.PE_URL, "itens": pe},
        "PB/vereadores_2026.json": {"coletadoEm": "2026-12-06", "fonte": comum.PB_PORTAL, "itens": pb},
        "PB/vereadores_2025.json": {"coletadoEm": "2026-01-02", "fonte": comum.PB_PORTAL, "itens": []},
    }


def test_legado_ida_e_volta(tmp_path):
    original = antigo()
    for nome, dados in original.items():
        arq = tmp_path / "dados" / "municipais" / nome
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    armazem = Armazem(tmp_path / "base")
    assert armazem.gravar("vereadores", list(ponte.migrar(tmp_path / "dados"))) > 0
    assert sorted(r["nome"] for r in armazem.ler("vereadores", "parlamentar", 2026)) == ["JOAO B", "MARIA A"]
    ponte.exportar(tmp_path / "base", tmp_path / "saida")
    for nome, dados in original.items():
        assert json.loads((tmp_path / "saida" / "municipais" / nome).read_text(encoding="utf-8")) == dados, nome


def test_legado_descoberto_pela_base(tmp_path):
    assert "coleta.municipal.vereadores.legado" in [m.__name__ for m in legado.modulos_legado(fontes.carregar())]
    assert ponte.ARQUIVOS == ["municipais/PE/vereadores.json", "municipais/PB/vereadores_[0-9]*.json"]
