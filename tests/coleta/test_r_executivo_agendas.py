import csv
import io
import json
import zipfile
from datetime import date

from coleta.executivo import agendas as ag
from coleta.executivo.agendas import legado
from nucleo.armazem import Armazem
from nucleo.esquemas import Agenda

CABECALHO = ["Nome", "Cargo/Função", "Tipo de exercício", "Órgão/Entidade", "Tipo de registro", "ID do registro", "Data de início",
             "Data de término", "Hora de início", "Hora de término", "Origem", "Destino", "Forma de realização", "Data da publicação",
             "Última modificação", "Assunto do Compromisso", "Local", "Participantes", "Vinculações", "Objetivos",
             "Informações complementares", "Detalhes"]


def linha(nome, cargo, ident, data, orgao="Ministério da Saúde", assunto="Reunião", **extra):
    base = {c: "ND" for c in CABECALHO}
    base.update({"Nome": nome, "Cargo/Função": cargo, "Tipo de exercício": "Titular", "Órgão/Entidade": orgao, "Tipo de registro": "Reunião",
                 "ID do registro": ident, "Data de início": data, "Hora de início": "09:30", "Assunto do Compromisso": assunto,
                 "Local": "Brasília", "Forma de realização": "Presencial",
                 "Participantes": "Agentes públicos participantes: FULANO", "Detalhes": "dado de particular"})
    base.update(extra)
    return base


LINHAS = {
    "2022-12.csv": [linha("VELHO MINISTRO", "MINISTRO DE ESTADO DA SAÚDE", "1", "05-12-2022")],
    "2025-11.csv": [linha("ANA SOUZA", "MINISTRA DE ESTADO DA SAÚDE", "10", "03-11-2025"),
                    linha("CHEFE DA ANA", "CHEFE DE GABINETE DA MINISTRA", "11", "03-11-2025")],
    "2025-12.csv": [linha("ANA SOUZA", "MINISTRA DE ESTADO DA SAÚDE", "12", "04-12-2025", assunto="Visita"),
                    linha("ASSESSOR DO MINISTRO", "ASSESSOR ESPECIAL DO MINISTRO", "13", "04-12-2025")],
    "2026-10.csv": [linha("BETO LIMA", "MINISTR0(A) DOS DIREITOS HUMANOS E DA CIDADANIA", "20", "05-10-2026",
                          orgao="Ministério dos Direitos Humanos e da Cidadania", Local="ND"),
                    linha("SEM DATA", "MINISTRO(A)", "21", "ND")],
}


def zip_pequeno(linhas=LINHAS):
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        for nome, itens in linhas.items():
            texto = io.StringIO()
            w = csv.DictWriter(texto, fieldnames=CABECALHO, quoting=csv.QUOTE_ALL)
            w.writeheader()
            w.writerows(itens)
            z.writestr(nome, texto.getvalue().encode("utf-8"))
    return saida.getvalue()


def test_so_cargo_de_ministro_e_nao_grava_dados_de_particulares():
    itens = ag.itens_do_zip(io.BytesIO(zip_pequeno()))
    assert sorted(itens) == [2025, 2026]
    assert sorted(itens[2025]) == ["10", "12"] and sorted(itens[2026]) == ["20"]
    a = itens[2025]["12"]
    assert (a.nome, a.cargo, a.orgao, a.data, a.descricao) == ("ANA SOUZA", "MINISTRA DE ESTADO DA SAÚDE", "Ministério da Saúde", "2025-12-04", "Visita")
    assert a.detalhes == {"tipo": "Reunião", "horaInicio": "09:30", "local": "Brasília", "forma": "Presencial"}
    assert "local" not in itens[2026]["20"].detalhes
    texto = json.dumps([x.model_dump() for ano in itens.values() for x in ano.values()])
    assert "dado de particular" not in texto and "FULANO" not in texto


def test_janela_de_meses_deixa_de_fora_o_antigo():
    assert ag.corte(date(2026, 12, 1)) == "2025-12-01"
    assert ag.corte(date(2026, 3, 15)) == "2025-03-01"
    itens = ag.itens_do_zip(io.BytesIO(zip_pequeno()), None, "2025-12-01")
    assert sorted(itens[2025]) == ["12"] and sorted(itens[2026]) == ["20"]


class Resp:
    def __init__(self, corpo=b"", cabecalhos=None):
        self.corpo, self.headers = corpo, cabecalhos or {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def iter_content(self, tamanho):
        yield self.corpo


class Servidor:
    def __init__(self, modificado, corpo):
        self.modificado, self.corpo, self.corpos_lidos = modificado, corpo, 0

    def get(self, url, **k):
        servidor = self

        class R(Resp):
            def iter_content(self, tamanho):
                servidor.corpos_lidos += 1
                yield servidor.corpo

        return R(self.corpo, {"Last-Modified": self.modificado})


def coletor(tmp_path, servidor):
    c = ag.Coletor(base=tmp_path / "base", hoje=date(2026, 12, 1), registro={})
    c.get = servidor.get
    return c


def test_baixa_so_quando_o_zip_muda(tmp_path):
    s = Servidor("Sun, 01 Nov 2026 17:27:10 GMT", zip_pequeno())
    c = coletor(tmp_path, s)
    c.agendas()
    assert s.corpos_lidos == 1
    assert [d["id_fonte"] for d in c.armazem.ler(c.CHAVE, "agenda", 2026)] == ["20"]
    assert [d["id_fonte"] for d in c.armazem.ler(c.CHAVE, "agenda", 2025)] == ["12"]
    assert c.armazem.ler(c.CHAVE, "agenda", 2026).__next__()["detalhes"]["modificadoEm"] == s.modificado
    c.agendas()
    assert s.corpos_lidos == 1
    s.modificado = "Tue, 01 Dec 2026 10:00:00 GMT"
    c.agendas()
    assert s.corpos_lidos == 2
    assert c.armazem.ler(c.CHAVE, "agenda", 2026).__next__()["detalhes"]["modificadoEm"] == s.modificado


def test_ano_encerrado_nao_e_regravado(tmp_path):
    s = Servidor("Sun, 01 Nov 2026 17:27:10 GMT", zip_pequeno({"2023-05.csv": [linha("ANA", "MINISTRA DA SAÚDE", "5", "02-05-2023")],
                                                                  "2026-10.csv": LINHAS["2026-10.csv"]}))
    c = ag.Coletor(base=tmp_path / "base", hoje=date(2026, 12, 1), registro={})
    c.get = s.get
    c.armazem.gravar(c.CHAVE, [Agenda(fonte_id=ag.FONTE_ID, id_fonte="9", nome="X", cargo="MINISTRO", data="2023-01-02")])
    c.agendas()
    assert [d["id_fonte"] for d in c.armazem.ler(c.CHAVE, "agenda", 2023)] == ["9"]


def test_download_com_falha_mantem_o_arquivo_anterior(tmp_path):
    s = Servidor("Sun, 01 Nov 2026 17:27:10 GMT", zip_pequeno())
    c = coletor(tmp_path, s)
    c.agendas()
    antes = list(c.armazem.ler(c.CHAVE, "agenda", 2026))
    s.modificado, s.corpo = "Tue, 01 Dec 2026 10:00:00 GMT", b"nao e zip"
    c.agendas()
    assert list(c.armazem.ler(c.CHAVE, "agenda", 2026)) == antes and c.avisos


def test_legado_ida_e_volta(tmp_path):
    antigo = {"coletadoEm": "2026-12-01", "fonte": ag.URL, "modificadoEm": "Sun, 01 Nov 2026 17:27:10 GMT", "itens": {
        "21113": {"nome": "GUSTAVO", "cargo": "MINISTRO DE ESTADO DO TURISMO", "orgao": "Ministério do Turismo", "tipo": "Afastamento", "data": "2026-01-12"},
        "21114": {"nome": "ANA", "cargo": "MINISTRA", "orgao": "Saúde", "tipo": "Reunião", "data": "2026-02-03", "horaInicio": "09:30", "assunto": "Visita",
                  "local": "Brasília", "forma": "Presencial"}}}
    (tmp_path / "dados" / "agendas_ministros").mkdir(parents=True)
    (tmp_path / "dados" / "agendas_ministros" / "2026.json").write_text(json.dumps(antigo), encoding="utf-8")
    assert Armazem(tmp_path / "base").gravar(legado.PASTA, legado.migrar(tmp_path / "dados")) == 2
    legado.exportar(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "agendas_ministros" / "2026.json").read_text(encoding="utf-8")) == antigo
