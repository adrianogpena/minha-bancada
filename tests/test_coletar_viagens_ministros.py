import csv
import datetime as dt
import io
import json
import zipfile

import coletar_viagens_ministros as vm
import gerar_ministros
import nucleo_identidades


def amostra():
    return json.loads(vm.AMOSTRA.read_text(encoding="utf-8"))["amostra"]


def zip_da_amostra():
    texto = io.StringIO()
    w = csv.DictWriter(texto, fieldnames=list(amostra()[0]), delimiter=";", quoting=csv.QUOTE_ALL)
    w.writeheader()
    w.writerows(amostra())
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        z.writestr("2026_Viagem.csv", texto.getvalue().encode("cp1252", errors="replace"))
    return saida.getvalue()


class Resp:
    def __init__(self, url, corpo):
        self.url, self.corpo = url, corpo

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def raise_for_status(self):
        pass

    def iter_content(self, tamanho):
        yield self.corpo


def test_amostra_real_so_fica_o_cargo_de_natureza_especial_sem_cpf():
    itens = [c for c in map(vm.compactar, amostra()) if c]
    assert len(itens) == len(amostra()) - 1
    assert all(len(i["inicio"]) == 10 and i["orgao"].isdigit() and i["nome"] and isinstance(i["diarias"], float) for i in itens)
    assert "cpf" not in json.dumps(itens).lower()


def test_baixa_so_quando_o_zip_muda_e_ano_encerrado_nao(monkeypatch, tmp_path):
    monkeypatch.setattr(vm, "DADOS", tmp_path)
    pedidas, corpo = [], zip_da_amostra()

    def get(s, url, **k):
        pedidas.append(url[-4:])
        return Resp(f"https://x/{url[-4:]}_20261129_Viagens.zip", corpo)

    monkeypatch.setattr(vm.comum, "get", get)
    hoje = dt.date(2026, 11, 30)
    vm.coletar(hoje=hoje, s=object())
    assert pedidas == ["2023", "2024", "2025", "2026"]
    arquivo = json.loads((tmp_path / "2026.json").read_text(encoding="utf-8"))
    assert arquivo["arquivo"] == "2026_20261129_Viagens.zip" and len(arquivo["itens"]) == 3
    pedidas.clear()
    corpo = b"nao e zip"
    vm.coletar(hoje=hoje, s=object())
    assert pedidas == ["2025", "2026"]
    assert json.loads((tmp_path / "2026.json").read_text(encoding="utf-8")) == arquivo


MINISTROS = [{"pasta": "saude", "nome": "Ana Souza", "pessoa": "pes_a", "inicio": "2025-03-10"},
             {"pasta": "casa_civil", "nome": "Beto Lima", "pessoa": "pes_b", "inicio": "2023-01-01", "fim": "2026-04-01"}]


def test_liga_por_nome_orgao_e_periodo():
    def v(i, nome, orgao, inicio):
        return {"id": i, "nome": nome, "orgao": orgao, "inicio": inicio}

    ligadas = nucleo_identidades.ligar_viagens_ministros([
        v("1", "ANA SOUZA", "36000", "2025-03-10"), v("2", "ANA SOUZA", "36000", "2025-03-09"), v("3", "ANA SOUZA", "20000", "2025-05-01"),
        v("4", "BETO LIMA", "20000", "2026-04-01"), v("5", "BETO LIMA", "20000", "2026-04-02"), v("6", "OUTRA PESSOA", "36000", "2025-05-01")],
        MINISTROS)
    assert ligadas == {"1": ["pes_a", "saude", "nome+cargo", "média"], "4": ["pes_b", "casa_civil", "nome+cargo", "média"]}
    homonimos = [*MINISTROS, {**MINISTROS[0], "pessoa": "pes_c"}]
    assert nucleo_identidades.ligar_viagens_ministros([v("1", "ANA SOUZA", "36000", "2025-04-01")], homonimos) == {}


def test_nome_diferente_no_planalto_liga_pela_correcao_manual(monkeypatch):
    monkeypatch.setitem(nucleo_identidades.MANUAIS, "viagens", {"saude|ana souza": "Ana Maria Souza"})
    viagens = [{"id": "1", "nome": "ANA MARIA SOUZA", "orgao": "36000", "inicio": "2025-04-01"}]
    assert nucleo_identidades.ligar_viagens_ministros(viagens, MINISTROS) == {"1": ["pes_a", "saude", "manual", "alta"]}


def test_resumo_soma_por_ano_e_desconta_devolucao():
    r = gerar_ministros.resumo_viagens([
        {"id": "1", "nome": "X", "ano": 2025, "inicio": "2025-02-01", "diarias": 100.0, "passagens": 50.0, "devolucao": 30.0},
        {"id": "2", "nome": "X", "ano": 2026, "inicio": "2026-02-01", "outros": 5.5}])
    assert [(a["ano"], a["n"], a["total"]) for a in r["anos"]] == [(2026, 1, 5.5), (2025, 1, 120.0)]
    assert [i["id"] for i in r["itens"]] == ["2", "1"] and "nome" not in r["itens"][0]
