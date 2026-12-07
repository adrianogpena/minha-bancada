import json

from coleta import legado
from coleta.tse.consultas import legado as modulo
from nucleo.armazem import Armazem
from nucleo.esquemas.fontes import Coletor as Cadastro

REGISTRO = {"tse-consultas": Cadastro(chave="tse-consultas", grupo="tse")}
DATA = "2026-12-01T10:00:00+00:00"


def escrever(raiz, caminho, dado):
    arq = raiz / caminho
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(dado, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def amostra(raiz):
    escrever(raiz, "tse/coligacoes/2024/SP.json", {"PREFEITO|71072": {"coligacoes": [["C", "UNIÃO", "AAA / BBB", "Deferido"]], "coligacaoDoPartido": {"AAA": 0}}})
    escrever(raiz, "tse/coligacoes/2024/RJ.json", {})
    escrever(raiz, "tse/coligacoes/2024/_coleta.json", {"coletadoEm": DATA, "versao": 1})
    escrever(raiz, "tse/partidos/2024/SP.json", {"VEREADOR|71072": {"totalVotos": 150, "partidos": {"AAA": [15, 95, "FED"], "BBB": [0, 40, ""]}}})
    escrever(raiz, "tse/partidos/2024/_coleta.json", {"coletadoEm": DATA, "versao": 1})
    escrever(raiz, "tse/disputa/2022/DF.json", {"GOVERNADOR|DF": {"turnos": {"1": {"aptos": 10, "comparecimento": 8, "abstencoes": 2, "brancos": 1, "nulos": 1,
                                                                                  "validos": 6}}, "vagas": 1}})
    escrever(raiz, "tse/disputa/2022/_coleta.json", {"coletadoEm": DATA, "versao": 1})
    escrever(raiz, "tse/eleitorado/2024/SP.json", {"1": {"total": 15, "porGenero": [5, 10], "porFaixaEtaria": [0, 0, 10, 0, 0, 0, 0, 5],
                                                         "porEscolaridade": [10, 0, 0, 0, 0, 0, 0, 5]},
                                                   "_uf": {"total": 15, "porGenero": [5, 10], "porFaixaEtaria": [0] * 8, "porEscolaridade": [0] * 8}})
    escrever(raiz, "tse/eleitorado/2024/_coleta.json", {"coletadoEm": DATA, "versao": 1})
    escrever(raiz, "tse/contas/2024/SP.json", {"10": {"receitas": 1590.0, "despesasContratadas": 500.0, "despesasPagas": 250.0,
                                                      "origensReceita": [["Recursos de partido político", 1000.0]], "principaisDoadores": [["Maria", "PF", 500.0]],
                                                      "doadoresOriginarios": [["Empresa X", 700.0]],
                                                      "doadoresPJ": [["02421421000111", "TIM S A", "PJ", 40.0]], "originariosPJ": [],
                                                      "gastosPorCategoria": [["Publicidade", 400.0]]}})
    escrever(raiz, "tse/contas/2024/_coleta.json", {"coletadoEm": DATA, "prestacoes": 1, "versao": 4})
    escrever(raiz, "tse/secoes/2022/SP.json", {"1": {"turno": 2, "totalVotos": 130, "locaisDeVotacao": [["Escola A", -23.5, -46.6, 60], ["Escola B", None, None, 40]],
                                                     "municipios": [["Santos", 100]], "votosPorMunicipio": [[1, 100], [2, 30]]},
                                               "3": {"turno": 1, "totalVotos": 7, "municipios": [["Santos", 7]]}})
    escrever(raiz, "tse/secoes/2022/_coleta.json", {"coletadoEm": DATA, "eleitos": 2, "versao": 2})


def lidos(raiz):
    return {str(p.relative_to(raiz)).replace("\\", "/"): json.loads(p.read_text(encoding="utf-8")) for p in sorted((raiz / "tse").rglob("*.json"))}


def test_ida_e_volta(tmp_path):
    dados = tmp_path / "dados"
    amostra(dados)
    armazem = Armazem(tmp_path / "base")
    assert legado.migrar_tudo(dados, armazem, REGISTRO)["tse-consultas"] == 14
    saida = tmp_path / "saida"
    legado.exportar_tudo(tmp_path / "base", saida, REGISTRO)
    assert lidos(saida) == lidos(dados)
    assert (saida / "tse" / "coligacoes" / "2024" / "RJ.json").read_text(encoding="utf-8") == "{}"


def test_registros_migrados_tem_fonte_ano_e_url(tmp_path):
    amostra(tmp_path / "dados")
    registros = {(r.ENTIDADE, r.id_fonte): r for r in modulo.migrar(tmp_path / "dados")}
    r = registros[("contas", "2024|SP|10")]
    assert r.fonte_id == "tse-consultas.tse_prestacao_contas" and r.ano == 2024 and r.uf == "SP" and r.local == "10"
    assert r.url == "https://dadosabertos.tse.jus.br/dataset/prestacao-de-contas-eleitorais-2024"
    assert r.detalhes["doadoresPJ"] == [["02421421000111", "TIM S A", "PJ", 40.0]]
    assert registros[("marca", "contas:2024")].detalhes == {"coletadoEm": DATA, "prestacoes": 1, "versao": 4, "ufs": ["SP"]}
    assert ("eleitorado", "2024|SP|_uf") in registros


def test_arquivos_cobrem_todos_os_conjuntos():
    assert len(modulo.ARQUIVOS) == 12 and all(a.startswith("tse/") for a in modulo.ARQUIVOS)
