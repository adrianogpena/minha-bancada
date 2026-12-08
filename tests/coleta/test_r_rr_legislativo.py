import json
from datetime import date

from coleta import contratos
from coleta.estaduais.rr import Coletor, comum, legado_legislativo, legislativo
from nucleo.armazem import Armazem

HOJE = date(2026, 12, 7)
AMOSTRAS = contratos.SCRIPTS.parent / "tests" / "fixtures" / "contratos"
SITE = comum.SITE

LISTA = (f'<a href="{SITE}/deputados/ana/" class="x"><img alt="" src="https://al.rr.leg.br/a.jpg?x=1&#038;y=2" /></a>'
         f'<a href="{SITE}/deputados/ana/"><img src="https://al.rr.leg.br/outra.jpg" /></a>'
         f'<a href="{SITE}/deputados/vazio/"><img src="https://al.rr.leg.br/v.jpg" /></a>'
         f'<a href="{SITE}/deputados/bia/"><img src="https://al.rr.leg.br/b.jpg" /></a><a href="{SITE}/outra/">x</a>')
FICHA_ANA = ('<title>Ana Lima | ALE-RR</title><meta property="og:description" content="Nome: Ana Lima Souza Data de Nascimento: 01 '
             'Partido: Partido Progressista Gabinete: 2 e-mail: a@al.rr.leg.br" /><a href="mailto:a@al.rr.leg.br">')
FICHA_BIA = "<h1>Bia</h1>"
PAGINAS = {comum.LISTA_DEPUTADOS: LISTA, f"{SITE}/deputados/ana/": FICHA_ANA, f"{SITE}/deputados/vazio/": "<html></html>",
           f"{SITE}/deputados/bia/": FICHA_BIA}


class Resp:
    def __init__(self, text):
        self.text = text


def coletor(tmp_path, paginas):
    c = Coletor(base=tmp_path / "base", hoje=HOJE, registro={})
    chamadas = []

    def get(url, **kw):
        chamadas.append(url)
        return Resp(paginas[url])

    c.get = get
    c.etapas = lambda: list(legislativo.etapas(c))
    c.chamadas = chamadas
    return c


def lidos(c, entidade="parlamentar"):
    return list(Armazem(c.base).ler(comum.CHAVE, entidade))


def test_cartoes_remove_duplicados_e_decodifica_foto():
    achados = legislativo.cartoes(LISTA)
    assert [c["slug"] for c in achados] == ["ana", "vazio", "bia"]
    assert achados[0]["foto"] == "https://al.rr.leg.br/a.jpg?x=1&y=2" and achados[0]["url"] == f"{SITE}/deputados/ana/"
    assert legislativo.cartoes("") == []


def test_parse_ficha_usa_titulo_sem_h1_e_aceita_ficha_vazia():
    f = legislativo.parse_ficha(FICHA_ANA)
    assert f["nome"] == "Ana Lima" and f["nomeCivil"] == "Ana Lima Souza" and f["email"] == "a@al.rr.leg.br" and f["partido"] == "Partido Progressista"
    assert legislativo.parse_ficha("<html></html>") == {"nome": None, "nomeCivil": None, "partido": None, "email": None}


def test_deputados_ignora_ficha_sem_nome_e_usa_nome_como_civil(tmp_path):
    c = coletor(tmp_path, PAGINAS)
    assert c.rodar() == 0 and not c.avisos
    ana, bia = lidos(c)
    assert (ana["id_fonte"], ana["fonte_id"], ana["url"]) == ("ana", comum.F_DEPUTADOS, f"{SITE}/deputados/ana/")
    assert ana["nome"] == "Ana Lima" and ana["nome_civil"] == "Ana Lima Souza" and ana["foto"] == "https://al.rr.leg.br/a.jpg?x=1&y=2"
    assert ana["detalhes"] == {"titular": True, "ordem": 0}
    assert bia["id_fonte"] == "bia" and bia["nome_civil"] == "Bia" and bia.get("email") is None and bia["detalhes"]["ordem"] == 1


def test_deputados_refaz_a_lista_e_lista_vazia_mantem_a_anterior(tmp_path):
    c = coletor(tmp_path, PAGINAS)
    c.rodar()
    c3 = coletor(tmp_path, {**PAGINAS, comum.LISTA_DEPUTADOS: "<html></html>"})
    c3.rodar()
    assert any("lista de deputados vazia" in a for a in c3.avisos)
    assert [r["id_fonte"] for r in lidos(c3)] == ["ana", "bia"]
    pag = {**PAGINAS, comum.LISTA_DEPUTADOS: LISTA.replace(f'<a href="{SITE}/deputados/bia/"', f'<a href="{SITE}/deputados/cida/"'),
           f"{SITE}/deputados/cida/": "<h1>Cida</h1>"}
    c4 = coletor(tmp_path, pag)
    c4.rodar()
    assert [r["id_fonte"] for r in lidos(c4)] == ["ana", "cida"]


def test_contrato_deputados_com_amostra_real():
    amostra = json.loads((AMOSTRAS / "estadual_rr_deputados.json").read_text(encoding="utf-8"))["amostra"]
    assert legislativo.conferir_deputados(amostra) == ([], [])
    assert legislativo.conferir_deputados({"lista": "", "ficha": ""})[0]
    assert {d["nome"] for d in Coletor.CONTRATOS} >= {"estadual_rr_deputados"}


def test_amostra_gravada_confere(tmp_path):
    amostra = legislativo.amostra_deputados(LISTA, FICHA_ANA)
    assert legislativo.cartoes(amostra["lista"]) and legislativo.conferir_deputados(amostra) == ([], [])


ANTIGO = {"fonte": comum.LISTA_DEPUTADOS, "host": None, "legislatura": "2023-2027", "deputados": [
    {"id": "zeca", "nome": "Zeca", "nomeCivil": "José Zeca", "foto": "https://al.rr.leg.br/z.jpg", "email": "z@al.rr.leg.br", "titular": True,
     "partido": "PP", "fonte": f"{SITE}/deputados/zeca/"},
    {"id": "ana", "nome": "Ana", "nomeCivil": "Ana", "foto": "https://al.rr.leg.br/a.jpg", "email": None, "titular": True, "partido": None,
     "fonte": f"{SITE}/deputados/ana/"}]}


def test_ida_e_volta_refaz_deputados_json(tmp_path):
    arq = tmp_path / "dados" / "estaduais" / "RR" / "deputados.json"
    arq.parent.mkdir(parents=True)
    arq.write_text(json.dumps(ANTIGO, ensure_ascii=False), encoding="utf-8")
    Armazem(tmp_path / "base").gravar(comum.CHAVE, legado_legislativo.migrar(tmp_path / "dados"))
    legado_legislativo.exportar(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "estaduais" / "RR" / "deputados.json").read_text(encoding="utf-8")) == ANTIGO


def test_migrar_sem_arquivo_e_exportar_sem_base_nao_fazem_nada(tmp_path):
    assert list(legado_legislativo.migrar(tmp_path)) == []
    legado_legislativo.exportar(tmp_path / "base", tmp_path / "saida")
    assert not (tmp_path / "saida").exists()
