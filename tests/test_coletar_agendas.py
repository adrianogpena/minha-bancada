import csv
import datetime as dt
import io
import json
import zipfile

import coletar_agendas as ag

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


def zip_pequeno():
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        for nome, linhas in LINHAS.items():
            texto = io.StringIO()
            w = csv.DictWriter(texto, fieldnames=CABECALHO, quoting=csv.QUOTE_ALL)
            w.writeheader()
            w.writerows(linhas)
            z.writestr(nome, texto.getvalue().encode("utf-8"))
    return saida.getvalue()


def test_so_cargo_de_ministro_e_nao_grava_dados_de_particulares():
    itens = ag.itens_do_zip(io.BytesIO(zip_pequeno()))
    assert sorted(itens) == [2025, 2026]
    assert sorted(itens[2025]) == ["10", "12"] and sorted(itens[2026]) == ["20"]
    assert itens[2025]["12"] == {"nome": "ANA SOUZA", "cargo": "MINISTRA DE ESTADO DA SAÚDE", "orgao": "Ministério da Saúde", "tipo": "Reunião",
                                 "data": "2025-12-04", "horaInicio": "09:30", "assunto": "Visita", "local": "Brasília", "forma": "Presencial"}
    assert "local" not in itens[2026]["20"]
    texto = json.dumps(itens)
    assert "dado de particular" not in texto and "FULANO" not in texto


def test_janela_de_meses_deixa_de_fora_o_antigo():
    assert ag.corte(dt.date(2026, 12, 1)) == "2025-12-01"
    assert ag.corte(dt.date(2026, 3, 15)) == "2025-03-01"
    itens = ag.itens_do_zip(io.BytesIO(zip_pequeno()), None, "2025-12-01")
    assert sorted(itens[2025]) == ["12"] and sorted(itens[2026]) == ["20"]


class Resp:
    def __init__(self, corpo=b"", cabecalhos=None):
        self.corpo, self.headers = corpo, cabecalhos or {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def raise_for_status(self):
        pass

    def iter_content(self, tamanho):
        yield self.corpo


class Sessao:
    def __init__(self, modificado, corpo):
        self.modificado, self.corpo, self.baixados = modificado, corpo, 0

    def head(self, url, **k):
        return Resp(cabecalhos={"Last-Modified": self.modificado})

    def get(self, url, **k):
        self.baixados += 1
        return Resp(self.corpo)


def test_baixa_so_quando_o_zip_muda(monkeypatch, tmp_path):
    monkeypatch.setattr(ag, "DADOS", tmp_path)
    hoje = dt.date(2026, 12, 1)
    s = Sessao("Sun, 01 Nov 2026 17:27:10 GMT", zip_pequeno())
    ag.coletar(hoje, s)
    assert s.baixados == 1
    arquivo = json.loads((tmp_path / "2026.json").read_text(encoding="utf-8"))
    assert arquivo["modificadoEm"] == s.modificado and sorted(arquivo["itens"]) == ["20"]
    assert sorted(json.loads((tmp_path / "2025.json").read_text(encoding="utf-8"))["itens"]) == ["12"]
    ag.coletar(hoje, s)
    assert s.baixados == 1
    s.modificado = "Tue, 01 Dec 2026 10:00:00 GMT"
    ag.coletar(hoje, s)
    assert s.baixados == 2
    assert json.loads((tmp_path / "2026.json").read_text(encoding="utf-8"))["modificadoEm"] == s.modificado


def test_download_com_falha_mantem_o_arquivo_anterior(monkeypatch, tmp_path):
    monkeypatch.setattr(ag, "DADOS", tmp_path)
    s = Sessao("Sun, 01 Nov 2026 17:27:10 GMT", zip_pequeno())
    ag.coletar(dt.date(2026, 12, 1), s)
    antes = (tmp_path / "2026.json").read_text(encoding="utf-8")
    s.modificado, s.corpo = "Tue, 01 Dec 2026 10:00:00 GMT", b"nao e zip"
    ag.coletar(dt.date(2026, 12, 1), s)
    assert (tmp_path / "2026.json").read_text(encoding="utf-8") == antes
