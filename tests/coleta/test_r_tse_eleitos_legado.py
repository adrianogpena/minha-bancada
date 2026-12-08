import json

from coleta import legado
from coleta.tse import eleitos as pacote
from coleta.tse.eleitos import legado as modulo
from nucleo.armazem import Armazem
from nucleo.esquemas.fontes import Coletor as Cadastro

REGISTRO = {"tse-eleitos": Cadastro(chave="tse-eleitos", grupo="tse")}


def eleito(sq, nome, **extra):
    base = {"sequencial": sq, "nome": nome, "urna": nome, "cargo": "DEPUTADO ESTADUAL", "situacao": "eleito", "partido": "ABC",
            "federacao": None, "numero": "12345", "uf": "SP", "unidadeEleitoral": "SP", "municipio": None, "nascimento": "1980-02-03",
            "genero": "Feminino", "instrucao": "Superior completo", "ocupacao": None, "corRaca": None, "coligacao": None,
            "composicaoColigacao": None, "estadoCivil": None, "ufNascimento": None, "nomeSocial": None, "email": "a@b.com",
            "eleicao": "545", "resultado": "Eleito por qp", "sequencialChapa": None, "titular": None,
            "votos": [{"turno": 1, "data": "2022-10-02", "votos": 100, "percentual": None}],
            "bens": [["Casa", "Casa na praia", 250000.5]], "totalBens": 250000.5, "redes": ["https://x.com/a"], "foto": "fotos/2022/%s.jpg" % sq}
    base.update(extra)
    return base


def escrever(raiz, caminho, dado):
    arq = raiz / caminho
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(dado, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def amostra(raiz):
    escrever(raiz, "tse/2022/SP.json", [eleito("10", "Ana", municipio=None), eleito("11", "Bia", totalBens=None, bens=[], votos=[], redes=[], foto=None)])
    escrever(raiz, "tse/2022/AC.json", [eleito("12", "Caio", uf="AC", unidadeEleitoral="AC", ocupacao="Advogado")])
    escrever(raiz, "tse/2022/_coleta.json", {"coletadoEm": "2026-10-25T10:00:00+00:00", "eleitos": 3, "versao": 9})
    escrever(raiz, "tse/2026/SP.json", [eleito("20", "Duda")])
    escrever(raiz, "tse/2026/_coleta.json", {"coletadoEm": "2026-12-01T10:00:00+00:00", "eleitos": 1, "versao": 9,
                                              "modificados": {"consulta_cand/consulta_cand_2026.zip": "Sun, 25 Oct 2026 15:37:01 GMT"}})
    escrever(raiz, "tse/mesma_pessoa.json", {"assinatura": 123456, "grupos": [["2014:7", "2022:10"], ["2022:11", "2026:20"]]})


def lidos(raiz):
    return {str(p.relative_to(raiz)).replace("\\", "/"): json.loads(p.read_text(encoding="utf-8")) for p in sorted((raiz / "tse").rglob("*.json"))}


def test_ida_e_volta(tmp_path):
    dados = tmp_path / "dados"
    amostra(dados)
    armazem = Armazem(tmp_path / "base")
    assert legado.migrar_tudo(dados, armazem, REGISTRO) == {"tse-eleitos": 4 + 2 + 1 + 2, "acompanhar": 0}
    saida = tmp_path / "saida"
    legado.exportar_tudo(tmp_path / "base", saida, REGISTRO)
    assert lidos(saida) == lidos(dados)


def test_registros_migrados_tem_fonte_ano_e_url(tmp_path):
    amostra(tmp_path / "dados")
    registros = {r.id_fonte: r for r in modulo.migrar(tmp_path / "dados") if r.ENTIDADE == "eleito"}
    assert registros["10"].ano == 2022 and registros["10"].fonte_id == "tse-eleitos.tse_consulta_cand"
    assert registros["10"].url == "https://divulgacandcontas.tse.jus.br/divulga/#/candidato/2022/545/SP/10"
    assert registros["10"].detalhes["bens"] == [["Casa", "Casa na praia", 250000.5]]


def test_exportar_troca_a_pasta_do_ano(tmp_path):
    dados = tmp_path / "dados"
    amostra(dados)
    armazem = Armazem(tmp_path / "base")
    legado.migrar_tudo(dados, armazem, REGISTRO)
    saida = tmp_path / "saida"
    escrever(saida, "tse/2022/RJ.json", [eleito("99", "Velho")])
    modulo.exportar(tmp_path / "base", saida)
    assert not (saida / "tse" / "2022" / "RJ.json").exists()


def test_arquivos_do_legado_cobrem_os_caminhos_antigos(tmp_path):
    amostra(tmp_path / "dados")
    achados = {p.relative_to(tmp_path / "dados").as_posix() for g in modulo.ARQUIVOS for p in (tmp_path / "dados").glob(g)}
    assert achados == set(lidos(tmp_path / "dados"))
    assert pacote.Coletor.CHAVE == "tse-eleitos"
