import csv
import io
import json
import zipfile
from datetime import date

from coleta.base import RAIZ
from coleta.federal import viagens_ministros as vm
from coleta.federal.viagens_ministros import legado
from nucleo.armazem import Armazem

AMOSTRA = RAIZ / "tests" / "fixtures" / "contratos" / "portal_transparencia_viagens.json"


def amostra():
    return json.loads(AMOSTRA.read_text(encoding="utf-8"))["amostra"]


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

    def iter_content(self, tamanho):
        yield self.corpo


def test_amostra_real_so_fica_o_cargo_de_natureza_especial_sem_cpf():
    itens = [c for c in (vm.compactar(l, 2026) for l in amostra()) if c]
    assert len(itens) == len(amostra()) - 1
    assert all(len(i.data) == 10 and i.detalhes["orgao"].isdigit() and i.nome and isinstance(i.detalhes["diarias"], float) for i in itens)
    assert "cpf" not in json.dumps([i.model_dump() for i in itens]).lower()


def test_baixa_so_quando_o_zip_muda_e_ano_encerrado_nao(tmp_path):
    c = vm.Coletor(base=tmp_path / "base", hoje=date(2026, 11, 30), registro={})
    pedidas, corpo = [], zip_da_amostra()

    def get(url, **k):
        pedidas.append(url[-4:])
        return Resp(f"https://x/{url[-4:]}_20261129_Viagens.zip", corpo)

    c.get = get
    c.viagens()
    assert pedidas == ["2023", "2024", "2025", "2026"]
    antes = list(c.armazem.ler(c.CHAVE, "viagem", 2026))
    assert len(antes) == 3 and antes[0]["detalhes"]["arquivo"] == "2026_20261129_Viagens.zip"
    pedidas.clear()
    corpo = b"nao e zip"
    c.viagens()
    assert pedidas == ["2025", "2026"]
    assert list(c.armazem.ler(c.CHAVE, "viagem", 2026)) == antes


def test_zip_invalido_mantem_o_arquivo_e_avisa(tmp_path):
    c = vm.Coletor(base=tmp_path / "base", hoje=date(2026, 11, 30), registro={})
    c.get = lambda url, **k: Resp("https://x/2026_1_Viagens.zip", b"lixo")
    c.viagens([2026])
    assert c.avisos and not c.armazem.caminho(c.CHAVE, "viagem", 2026).exists()


def test_legado_ida_e_volta(tmp_path):
    antigo = {"coletadoEm": "2026-11-30", "fonte": f"{vm.URL}/2026", "arquivo": "2026_20261129_Viagens.zip", "itens": [
        {"id": "1", "nome": "ANA SOUZA", "orgao": "36000", "orgaoNome": "Ministério da Saúde", "inicio": "2026-01-02", "fim": "2026-01-03",
         "destinos": "Brasília/DF", "motivo": "Reunião", "situacao": "Realizada", "urgente": True, "diarias": 100.0, "passagens": 50.0,
         "outros": 0.0, "devolucao": 30.0},
        {"id": "2", "nome": "BETO LIMA", "orgao": "20000", "inicio": "2026-02-01", "destinos": "SP"}]}
    (tmp_path / "dados" / "viagens_ministros").mkdir(parents=True)
    (tmp_path / "dados" / "viagens_ministros" / "2026.json").write_text(json.dumps(antigo), encoding="utf-8")
    assert Armazem(tmp_path / "base").gravar(legado.PASTA, legado.migrar(tmp_path / "dados")) == 2
    legado.exportar(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "viagens_ministros" / "2026.json").read_text(encoding="utf-8")) == antigo
