import json
from datetime import date

import pytest

from coleta.base import RAIZ, PrazoEsgotado
from coleta.executivo import ministros as m
from coleta.executivo.ministros import legado
from nucleo.armazem import Armazem
from nucleo.esquemas import Ministro, Parlamentar, Proposicao

FIX = RAIZ / "tests" / "fixtures" / "contratos"
HOJE = date(2026, 10, 29)


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, hoje=HOJE, **kw):
    return m.Coletor(base=tmp_path / "base", hoje=hoje, registro={}, **kw)


def gravados(c, modelo, ano=None):
    return list(c.armazem.ler_modelos(c.CHAVE, modelo, ano))


def test_ler_planalto_amostra_real():
    lista, atualizado = m.ler_planalto(amostra("planalto_ministros")["html"])
    assert len(lista) >= m.MINIMO_PLANALTO
    assert lista[0]["cargo"].startswith("Ministr") and lista[0]["nome"]
    assert {"cargo": "Advocacia-Geral da União", "nome": "Jorge Rodrigo Araújo Messias"} in lista
    assert atualizado and atualizado[4] == "-"


def test_atualizar_planalto_mantem_entrada_e_fecha_saida():
    anterior = {"atuais": [{"cargo": "Ministro da Saúde", "nome": "A", "vistoDesde": "2026-01-01"},
                           {"cargo": "Ministro das Cidades", "nome": "B", "vistoDesde": "2026-01-01"}],
                "anteriores": [{"cargo": "Ministro da Pesca", "nome": "Z", "vistoDesde": "2025-01-01", "vistoAte": "2025-06-01"}]}
    lidos = [{"cargo": "Ministro da Saúde", "nome": "A"}, {"cargo": "Ministro das Cidades", "nome": "C"}]
    r = m.atualizar_planalto(anterior, lidos, "2026-10-29")
    assert r["atuais"] == [{"cargo": "Ministro da Saúde", "nome": "A", "vistoDesde": "2026-01-01"},
                           {"cargo": "Ministro das Cidades", "nome": "C", "vistoDesde": "2026-10-29"}]
    assert r["anteriores"][-1] == {"cargo": "Ministro das Cidades", "nome": "B", "vistoDesde": "2026-01-01", "vistoAte": "2026-10-29"}
    assert len(r["anteriores"]) == 2


def test_atualizar_planalto_primeira_coleta():
    r = m.atualizar_planalto(None, [{"cargo": "Ministro da Saúde", "nome": "A"}], "2026-10-29")
    assert r == {"atuais": [{"cargo": "Ministro da Saúde", "nome": "A", "vistoDesde": "2026-10-29"}], "anteriores": []}


def test_planalto_recusa_pagina_quebrada(tmp_path):
    c = coletor(tmp_path)
    c.get = lambda url, **k: type("R", (), {"text": "<p><strong>Ministro</strong></p><p>A</p>"})()
    with pytest.raises(RuntimeError):
        c.planalto()
    assert gravados(c, Ministro) == []


def test_planalto_incremental_guarda_quem_saiu(tmp_path):
    html = amostra("planalto_ministros")["html"]
    lidos, _ = m.ler_planalto(html)
    c = coletor(tmp_path, hoje=date(2026, 10, 1))
    c.get = lambda url, **k: type("R", (), {"text": html})()
    c.planalto()
    antes = planalto = m.planalto_de(gravados(c, Ministro))
    assert len(planalto["atuais"]) == len(lidos) and not planalto["anteriores"]
    removido = lidos[0]["nome"]
    menos = html.replace(f">{removido}<", ">Outra Pessoa<", 1)
    c2 = coletor(tmp_path, hoje=date(2026, 10, 29))
    c2.get = lambda url, **k: type("R", (), {"text": menos})()
    c2.planalto()
    depois = m.planalto_de(gravados(c2, Ministro))
    assert [x["nome"] for x in depois["anteriores"]] == [removido] and depois["anteriores"][0]["vistoAte"] == "2026-10-29"
    assert {x["nome"]: x["vistoDesde"] for x in depois["atuais"] if x["nome"] != "Outra Pessoa"} == \
        {x["nome"]: x["vistoDesde"] for x in antes["atuais"] if x["nome"] != removido}


def test_filtrar_camara_amostra_real():
    props = amostra("camara_arquivo_proposicoes")["dados"]
    outro = {**props[0], "id": 1, "siglaTipo": "PL", "ementa": "Altera a lei do Ministério"}
    autores = [{"idProposicao": props[0]["id"], "idDeputadoAutor": 2, "nomeAutor": "Segundo", "ordemAssinatura": "2"},
               {"idProposicao": props[0]["id"], "idDeputadoAutor": 1, "nomeAutor": "Primeiro", "ordemAssinatura": "1"}]
    itens = m.filtrar_camara(props + [outro], autores)
    assert set(itens) == {str(props[0]["id"]), str(props[1]["id"])}
    ric = itens[str(props[0]["id"])]
    assert ric["tipo"] == "RIC" and ric["autores"] == [[1, "Primeiro"], [2, "Segundo"]]
    assert ric["dataStatus"][4] == "-" and ric["tramitacao"] and ric["dataApresentacao"]
    assert itens[str(props[1]["id"])]["tipo"] == "REQ"


def test_leitura_tramitacao_amostra_real():
    r = m.leitura_tramitacao(amostra("camara_tramitacoes_ric")["dados"])
    assert set(r) == {"prazoFim", "resposta"} and r["prazoFim"][4] == r["resposta"][4] == "-"


def test_leitura_tramitacao_remessa_prazo_e_resposta():
    assert m.leitura_tramitacao([
        {"dataHora": "2026-02-09T10:00", "descricaoTramitacao": "Apresentação de Proposição", "despacho": "x"},
        {"dataHora": "2026-04-24T10:00", "descricaoTramitacao": "Remessa a Ministério", "despacho": "Ofício 126/2026"},
        {"dataHora": "2026-04-24T10:00", "descricaoTramitacao": "Abertura de Prazo", "despacho": "Prazo para Resposta Externas (de 25/04/2026 a 25/05/2026)"},
        {"dataHora": "2026-05-25T10:00", "descricaoTramitacao": "Recebimento de Resposta", "despacho": "ofício nº 30"}]) == \
        {"remessa": "2026-04-24", "prazoFim": "2026-05-25", "resposta": "2026-05-25"}


def test_pendente():
    ric = {"tipo": "RIC", "dataStatus": "2026-05-01"}
    assert m.pendente(ric, None)
    assert not m.pendente(ric, {"lidoEm": "2026-05-01"})
    assert m.pendente(ric, {"lidoEm": "2026-04-01"})
    assert not m.pendente(ric, {"lidoEm": "2026-04-01", "resposta": "2026-04-20"})
    assert not m.pendente({"tipo": "REQ", "dataStatus": "2026-05-01"}, None)


def prop(id_, data, tipo="RIC", ano=2026):
    return {"id": id_, "siglaTipo": tipo, "numero": id_, "ano": ano, "ementa": "Requer informações ao Ministro de Estado da Saúde",
            "dataApresentacao": f"{ano}-02-01T10:00", "urlInteiroTeor": None, "ultimoStatus": {"data": data, "descricaoTramitacao": "x"}}


def camara_em(c, ano, itens):
    c.armazem.gravar(c.CHAVE, [m.registro_camara(i, item, ano, "2026-10-01") for i, item in itens.items()])


def test_camara_incremental_le_so_tramitacao_pendente(tmp_path):
    c = coletor(tmp_path)
    camara_em(c, 2026, {"1": {"tipo": "RIC", "lidoEm": "2026-03-01", "remessa": "2026-02-20"},
                        "2": {"tipo": "RIC", "lidoEm": "2026-03-01", "resposta": "2026-03-01"},
                        "3": {"tipo": "RIC", "lidoEm": "2026-02-01"}})
    arquivos = {"proposicoes": [prop(1, "2026-03-01T00:00"), prop(2, "2026-04-01T00:00"), prop(3, "2026-04-01T00:00"), prop(4, "2026-04-01T00:00")],
                "proposicoesAutores": [],
                "proposicoesTemas": [{"uriProposicao": ".../proposicoes/4", "siglaTipo": "RIC", "tema": "Saúde", "relevancia": 1},
                                     {"uriProposicao": ".../proposicoes/4", "siglaTipo": "RIC", "tema": "Educação", "relevancia": 3}]}
    c.baixar_arquivo = lambda nome, ano: arquivos[nome]
    lidos = []
    c.ler_tramitacao = lambda id_: lidos.append(id_) or {"resposta": "2026-04-01"}
    c.camara(2026)
    assert sorted(lidos) == ["3", "4"]
    itens = {r.id_fonte: m.item_camara(r) for r in gravados(c, Proposicao, 2026)}
    assert itens["1"]["remessa"] == "2026-02-20" and itens["1"]["lidoEm"] == "2026-03-01"
    assert itens["2"]["resposta"] == "2026-03-01"
    assert itens["3"]["resposta"] == "2026-04-01" and itens["3"]["lidoEm"] == "2026-04-01"
    assert itens["4"]["temas"] == ["Educação", "Saúde"] and itens["1"]["temas"] == []


def test_temas_amostra_real():
    linhas = amostra("camara_arquivo_temas_ric")["dados"]
    temas = m.temas_dos_ric(linhas + [{**linhas[0], "siglaTipo": "PL", "uriProposicao": ".../proposicoes/9"}])
    assert list(temas) == ["2599966"] and temas["2599966"] == ["Educação", "Finanças Públicas e Orçamento"]


def test_camara_sem_temas_mantem_os_guardados(tmp_path):
    c = coletor(tmp_path)
    camara_em(c, 2026, {"1": {"tipo": "RIC", "lidoEm": "2026-03-01", "temas": ["Saúde"]}})

    def baixar(nome, ano):
        if nome == "proposicoesTemas":
            raise OSError("fora do ar")
        return [prop(1, "2026-03-01T00:00")] if nome == "proposicoes" else []

    c.baixar_arquivo = baixar
    c.camara(2026)
    assert m.item_camara(gravados(c, Proposicao, 2026)[0])["temas"] == ["Saúde"] and c.avisos


def test_camara_prazo_esgotado_deixa_para_depois(tmp_path):
    c = coletor(tmp_path)
    c.baixar_arquivo = lambda nome, ano: [prop(1, "2026-03-01T00:00")] if nome == "proposicoes" else []

    def ler(id_):
        raise PrazoEsgotado("fim")

    c.ler_tramitacao = ler
    with pytest.raises(PrazoEsgotado):
        c.camara(2026)
    assert "lidoEm" not in m.item_camara(gravados(c, Proposicao, 2026)[0])


def test_camara_ano_encerrado_nao_baixa_de_novo(tmp_path):
    c = coletor(tmp_path)
    c.ler_tramitacao = lambda id_: {}
    baixados = []
    c.baixar_arquivo = lambda nome, ano: baixados.append(nome) or ([prop(1, "2024-03-01T00:00", ano=2024)] if nome == "proposicoes" else [])
    c.camara(2024)
    assert baixados
    baixados.clear()
    c.camara(2024)
    assert baixados == []
    camara_em(c, 2024, {"1": {"tipo": "RIC"}})
    c.camara(2024)
    assert baixados


def test_filtrar_senado_amostra_real():
    processos = amostra("senado_requerimentos")
    voto = {**processos[0], "id": 1, "tipoConteudo": "Homenagem de pesar"}
    itens = m.filtrar_senado(processos + [voto])
    assert set(itens) == {str(p["id"]) for p in processos}
    i = next(iter(itens.values()))
    assert i["tipoConteudo"] in m.TIPOS_SENADO and i["autoria"] and i["dataApresentacao"][4] == "-"


def test_senado_grava_e_ano_encerrado_nao_baixa(tmp_path):
    c = coletor(tmp_path)
    processos = amostra("senado_requerimentos")
    pedidas = []
    c.json = lambda url, **k: pedidas.append(url) or processos + [{**processos[0], "id": 999999, "tipoConteudo": "Homenagem de pesar"}]
    c.senado(2023)
    c.senado(2023)
    assert pedidas == [m.fonte_senado(2023)]
    regs = gravados(c, Proposicao, 2023)
    assert {r.id_fonte for r in regs} == {str(p["id"]) for p in processos} and all(r.casa == "senado" and r.detalhes["coletadoEm"] == "2026-10-29" for r in regs)
    c.senado(2026)
    assert len(pedidas) == 2


def test_senado_ano_encerrado_vazio_nao_baixa_de_novo(tmp_path):
    c = coletor(tmp_path)
    pedidas = []
    c.json = lambda url, **k: pedidas.append(url) or []
    c.senado(2023)
    c.senado(2023)
    assert len(pedidas) == 1


def test_afastamentos_senado_amostra_real():
    r = m.afastamentos_senado(amostra("senado_afastados"))
    assert r
    a = next(iter(r.values()))
    assert a["nome"] and a["afastamentos"][0]["inicio"][4] == "-"


def test_afastamentos_senado_exercicio_unico_e_sem_exercicio():
    lista = {"Lista": {"Parlamentares": {"Parlamentar": [
        {"IdentificacaoParlamentar": {"CodigoParlamentar": "1", "NomeParlamentar": "A"},
         "Mandato": {"Exercicios": {"Exercicio": {"DataInicio": "2023-01-01", "DataFim": "2023-02-01",
                                                  "DescricaoCausaAfastamento": "Ocupação de cargo de ministro/secretário"}}}},
        {"IdentificacaoParlamentar": {"CodigoParlamentar": "2", "NomeParlamentar": "B"}, "Mandato": {}}]}}}
    assert m.afastamentos_senado(lista) == {"1": {"nome": "A", "afastamentos": [{"inicio": "2023-01-01", "fim": "2023-02-01", "cargo": None, "uf": None}]}}


def test_licencas_camara_so_fora_de_exercicio_e_ministro(tmp_path):
    c = coletor(tmp_path)
    c.todos = lambda caminho, **p: [{"id": 1, "nome": "Atual"}] + ([{"id": 2, "nome": "Min"}, {"id": 3, "nome": "Outro"}] if p else [])
    hist = {2: [{"idLegislatura": m.LEGISLATURA, "dataHora": "2025-03-10T00:00", "situacao": "Licença", "condicaoEleitoral": "Titular",
                 "descricaoStatus": "Saída - Afastamento sem prazo determinado - Ministro de Estado"}],
            3: [{"idLegislatura": m.LEGISLATURA, "dataHora": "2025-03-10T00:00", "situacao": "Fim de Mandato", "descricaoStatus": "Renúncia"}]}
    c.json = lambda url, **k: {"dados": hist[int(url.split("/")[-2])]}
    r = c.licencas_camara()
    assert list(r) == ["2"] and r["2"]["historico"][0]["data"] == "2025-03-10"


def test_licencas_junta_senado_e_camara(tmp_path):
    c = coletor(tmp_path)
    afastados = amostra("senado_afastados")
    vazia = {"ListaParlamentarEmExercicio": {"Parlamentares": {"Parlamentar": []}}}
    c.json = lambda url, **k: afastados if url.endswith("afastados.json") else vazia
    c.licencas_camara = lambda: {"2": {"nome": "Min", "historico": [{"data": "2025-03-10"}]}}
    c.licencas()
    regs = gravados(c, Parlamentar)
    esperado = m.afastamentos_senado(afastados)
    assert {r.id_fonte for r in regs if r.casa == "senado"} == set(esperado) and [r.id_fonte for r in regs if r.casa == "camara"] == ["2"]
    assert m.licencas_de(regs)["senado"] == esperado


WIKITEXTO_GABINETE = """texto
{| class="wikitable sortable"
|-
!colspan="7"|Gabinete
|-
! Ministério
! colspan="2"|Incumbente
! Partido
! Posse no dia
! Saída no dia
! Ref.
|-
| rowspan="2" | [[Ministério da Agricultura e Pecuária|Agricultura e Pecuária]]
|[[Ficheiro:A.jpg|semmoldura]]
|[[Carlos Fávaro]]
|[[PSD]]/[[Mato Grosso|MT]]
|1.º de janeiro de 2023
|31 de março de 2026
|-
|[[Ficheiro:B.jpg|semmoldura]]
|[[André de Paula]]
|[[PSD]]
|1.º de abril de 2026
|{{N/A|''Em exercício''}}
|<ref>{{Citar web|url=https://exemplo.com}}</ref>
|-
|[[Ministério das Cidades|Cidades]]
|[[Ficheiro:C.jpg|semmoldura]]
|Sônia Faustino<br><small>''(interina)''</small>
|[[Sem partido]]
|9 de abril de 2025
|24 de abril de 2025
|
|}
fim"""

GABINETE = [
    {"ministerio": "Agricultura e Pecuária", "pasta": "agricultura", "nome": "Carlos Fávaro", "posse": "2023-01-01", "saida": "2026-03-31"},
    {"ministerio": "Agricultura e Pecuária", "pasta": "agricultura", "nome": "André de Paula", "posse": "2026-04-01"},
    {"ministerio": "Cidades", "pasta": "cidades", "nome": "Sônia Faustino", "posse": "2025-04-09", "saida": "2025-04-24", "interino": True}]


def test_ler_gabinete_wikitexto():
    assert m.ler_gabinete(WIKITEXTO_GABINETE) == GABINETE


def test_gabinete_recusa_tabela_pequena_e_troca_so_a_propria_fonte(tmp_path):
    c = coletor(tmp_path)
    c.json = lambda url, **k: {"parse": {"wikitext": WIKITEXTO_GABINETE}}
    with pytest.raises(RuntimeError):
        c.gabinete()
    assert gravados(c, Ministro) == []
    c.armazem.gravar(c.CHAVE, m.registros_planalto({"atuais": [{"cargo": "Ministro", "nome": "A", "vistoDesde": "2026-01-01"}], "anteriores": []}, "2026-01-01", None))
    m.MINIMO_GABINETE, antigo = 1, m.MINIMO_GABINETE
    try:
        c.gabinete()
    finally:
        m.MINIMO_GABINETE = antigo
    assert m.gabinete_de(gravados(c, Ministro)) == GABINETE
    assert len(m.planalto_de(gravados(c, Ministro))["atuais"]) == 1


ANTIGO = {
    "planalto.json": {"coletadoEm": "2026-10-29", "fonte": m.PLANALTO, "atualizadoEm": "2026-10-20",
                      "atuais": [{"cargo": "Ministro da Saúde", "nome": "A", "vistoDesde": "2026-01-01"},
                                 {"cargo": "Ministro das Cidades", "nome": "C", "vistoDesde": "2026-10-29"}],
                      "anteriores": [{"cargo": "Ministro das Cidades", "nome": "B", "vistoDesde": "2026-01-01", "vistoAte": "2026-10-29"},
                                     {"cargo": "Ministro da Saúde", "nome": "A", "vistoDesde": "2025-01-01", "vistoAte": "2025-12-01"}]},
    "gabinete.json": {"coletadoEm": "2026-10-29", "fonte": m.GABINETE_URL, "itens": GABINETE + [
        {"ministerio": "Casa Civil", "pasta": None, "nome": "Sem Pasta", "posse": "2023-01-01"}]},
    "camara_2026.json": {"coletadoEm": "2026-10-29", "fonte": m.fonte_camara(2026), "itens": {
        "10": {"tipo": "RIC", "numero": 12, "ano": 2026, "ementa": "Requer ao Ministro", "dataApresentacao": "2026-02-01", "inteiroTeor": "http://pdf",
               "situacao": "Aguardando", "tramitacao": "Remessa", "dataStatus": "2026-03-01", "orgao": "MESA", "autores": [[1, "Ana"], [None, "Sem Id"]],
               "remessa": "2026-02-20", "prazoFim": "2026-03-20", "resposta": "2026-03-25", "lidoEm": "2026-03-01", "temas": ["Saúde"]},
        "11": {"tipo": "REQ", "numero": 3, "ano": 2026, "ementa": None, "dataApresentacao": None, "inteiroTeor": None, "situacao": None,
               "tramitacao": None, "dataStatus": None, "orgao": None, "autores": []}}},
    "senado_2026.json": {"coletadoEm": "2026-10-29", "fonte": m.fonte_senado(2026), "itens": {
        "7": {"identificacao": "RQS 7/2026", "tipoConteudo": "Informações", "ementa": "Ao ministro", "autoria": "Senador X",
              "dataApresentacao": "2026-04-01", "tramitando": True, "deliberacao": None, "dataDeliberacao": None, "documento": "http://doc"}}},
    "licencas.json": {"coletadoEm": "2026-10-29", "fonte": m.FONTE_LICENCAS,
                      "camara": {"2": {"nome": "Min", "historico": [{"data": "2025-03-10", "situacao": "Licença", "condicao": "Titular", "descricao": "Ministro"}]}},
                      "senado": {"5": {"nome": "Sen", "afastamentos": [{"inicio": "2023-01-01", "fim": None, "cargo": "Ministro", "uf": "BA"}]}}},
}


def test_legado_ida_e_volta(tmp_path):
    (tmp_path / "dados" / "ministros").mkdir(parents=True)
    for nome, corpo in ANTIGO.items():
        (tmp_path / "dados" / "ministros" / nome).write_text(json.dumps(corpo), encoding="utf-8")
    Armazem(tmp_path / "base").gravar(legado.PASTA, legado.migrar(tmp_path / "dados"))
    legado.exportar(tmp_path / "base", tmp_path / "saida")
    for nome, corpo in ANTIGO.items():
        assert json.loads((tmp_path / "saida" / "ministros" / nome).read_text(encoding="utf-8")) == corpo, nome


def test_etapas_do_mais_novo_para_tras(tmp_path):
    nomes = [n for n, _ in coletor(tmp_path).etapas()]
    assert nomes[:3] == ["planalto", "gabinete", "licencas"] and nomes[3:5] == ["camara 2026", "senado 2026"] and nomes[-1] == "senado 2023"
