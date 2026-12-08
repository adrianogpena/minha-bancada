"""O conferir não acusa o site gerado dos dados mínimos e acusa quando um dado é perdido, alterado, inventado ou religado."""
import json

import pytest

import apoio_r_minimos as dados_minimos
from conferir import __main__ as cli
from conferir import verificacoes as conferir_dados
from gerar import fatias
from gerar import legado
from gerar import politicos as gerar_politicos
from nucleo import regras_ministerios


@pytest.fixture
def pastas(tmp_path):
    site = dados_minimos.gerar_tudo_completo(tmp_path)
    return tmp_path / "dados", site


def mudar(caminho, fn):
    obj = json.loads(caminho.read_text(encoding="utf-8"))
    fn(obj)
    caminho.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def achados(r):
    return {(v, t) for (v, t), itens in r.problemas.items() if itens}


def test_site_recem_gerado_nao_tem_problema(pastas):
    r = conferir_dados.conferir(*pastas)
    assert r.total_problemas() == 0, r.markdown()
    assert r.conferidos["câmara: total de despesas"] == 1 and r.conferidos["senado: votos por votação"] == 1


@pytest.mark.parametrize("arquivo,estrago,esperado", [
    ("deputado/101.json", lambda f: f["despesas"].update(total=999.0), ("câmara: total de despesas", "alterado")),
    ("deputado/101.json", lambda f: f["votos"].clear(), ("câmara: votos da ficha", "perdido")),
    ("votacao/1-1.json", lambda f: f["votos"][0].update(voto="abstencao"), ("câmara: votos por votação", "inventado")),
    ("senador/7.json", lambda f: f["proposicoes"].append({"id": "404"}), ("senado: proposições da ficha", "inventado")),
    ("deputado/101.json", lambda f: f.update(pessoa="pes_000000000000"), ("núcleo: referências a pessoas", "ligacao")),
    ("nucleo/pessoas.json", lambda f: f.append(dict(f[0])), ("núcleo: ids sem repetição", "ligacao")),
    ("proposicoes.json", lambda f: f.clear(), ("proposições: todas no índice", "perdido")),
])
def test_acusa_o_estrago(pastas, arquivo, estrago, esperado):
    mudar(pastas[1] / arquivo, estrago)
    assert esperado in achados(conferir_dados.conferir(*pastas))


def test_acusa_deputado_sem_arquivo(pastas):
    mudar(pastas[0] / "deputados.json", lambda ids: ids.append(999))
    assert ("câmara: deputados", "perdido") in achados(conferir_dados.conferir(*pastas))


@pytest.mark.parametrize("casa,arquivo,zerar", [
    ("câmara", "deputados/101.json", lambda f: f["despesas"].update(itens=[])),
    ("senado", "senado_ceaps.json", lambda f: f.update(itens={})),
])
def test_acusa_casa_sem_nenhum_gasto(pastas, casa, arquivo, zerar):
    if not (pastas[0] / arquivo).exists():
        (pastas[0] / arquivo).write_text('{"ano": 2026, "itens": {"7": [{"valor": 1}]}}', encoding="utf-8")
    mudar(pastas[0] / arquivo, zerar)
    assert (f"{casa}: gastos da Casa não zerados", "perdido") in achados(conferir_dados.conferir(*pastas))


def test_cobertura_acusa_fonte_ausente_e_verificacao_vazia(tmp_path):
    for nome, conteudo in (("deputados.json", [1]), ("senado.json", []), ("senado_ceaps.json", {"ano": 2026, "itens": {"7": []}})):
        dados_minimos.gravar(tmp_path / nome, conteudo)
    dados_minimos.gravar(tmp_path / "estaduais" / "CE" / "deputados.json", {"deputados": []})
    r = conferir_dados.Relatorio()
    for nome in ("vazia", "ligações: ambíguo não liga"):
        r.contar(nome, 0)
    r.contar("cheia")
    conferir_dados.conferir_cobertura(r, tmp_path)
    assert [t.split(":")[0] for t in r.problemas[("fontes principais", "perdido")]] == [
        "senado.json", "senado_ceaps.json", "estaduais/CE/deputados.json"]
    assert [v for v, t in achados(r) if t == "vazio"] == ["vazia"]


@pytest.mark.parametrize("nascimento,acusa", [("1970-02-02", False), ("1970-01-01", True)])
def test_unidos_pelo_titulo_ficam_com_o_nascimento_mais_recente(tmp_path, nascimento, acusa):
    bruto, site = tmp_path / "dados", tmp_path / "site"
    for ano, seq, data in ((2014, "a", "1970-01-01"), (2022, "b", "1970-02-02")):
        dados_minimos.gravar(bruto / "tse" / str(ano) / "SP.json", [{"sequencial": seq, "cargo": "GOVERNADOR", "nascimento": data}])
    dados_minimos.gravar(bruto / "tse" / "mesma_pessoa.json", {"grupos": [["2014:a", "2022:b"]]})
    dados_minimos.gravar(site / "nucleo" / "pessoas.json", [{"id": "pes_000000000001", "nascimento": nascimento, "fontes": {
        "tse": [[2014, "a", "GOVERNADOR", None], [2022, "b", "GOVERNADOR", None]]}}])
    conferir_dados.ler_uma_vez.cache_clear()
    r = conferir_dados.Relatorio()
    conferir_dados.conferir_nucleo(r, bruto, site)
    assert (("núcleo: cargo e nascimento do TSE", "alterado") in achados(r)) == acusa


def test_retrato_acusa_ligacao_que_mudou_ou_sumiu(pastas, tmp_path):
    retrato = tmp_path / "conferencia" / "ligacoes.json"
    assert conferir_dados.conferir(*pastas, retrato).total_problemas() == 0
    assert conferir_dados.conferir(*pastas, retrato).total_problemas() == 0
    mudar(retrato, lambda a: a.update({"camara|101": "pes_111111111111", "senado|999": "pes_222222222222"}))
    r = conferir_dados.conferir(*pastas, retrato)
    assert len(r.problemas[("ligações: mudanças desde a conferência anterior", "mudou")]) == 2


def test_so_termina_com_erro_no_modo_estrito(pastas, tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    mudar(pastas[1] / "proposicoes.json", lambda f: f.clear())
    args = ["--bruto", str(pastas[0]), "--site", str(pastas[1]), "--saida", str(tmp_path / "rel.json")]
    assert conferir_dados.main(args) == 0 and conferir_dados.main([*args, "--estrito"]) == 1
    assert json.loads((tmp_path / "rel.json").read_text(encoding="utf-8"))["problemas"] > 0


def test_python_m_conferir_le_o_site_em_fatias_e_nao_termina_com_erro(pastas, tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(legado, "montar_arvore", lambda base, destino: pastas[0])
    fatias.fatiar(pastas[1])
    args = ["--base", str(tmp_path / "base"), "--site", str(pastas[1]), "--saida", str(tmp_path / "conferencia.txt")]
    assert cli.main(args) == 0
    texto = (tmp_path / "conferencia.txt").read_text(encoding="utf-8")
    assert "| câmara: tramitação | 1 | ok |" in texto and "| câmara: votos por votação | 2 | ok |" in texto


def montar_resto(bruto):
    """O que os dados mínimos não têm: vereadores do SAPL, Planalto, viagens, orçamento, prefeitura, Assembleia com coautoria,
    doador que é fornecedor, Receita, coautoria e tramitação do Senado, e os cortes de coautores e de votações."""
    gravar = dados_minimos.gravar
    camara = "https://sapl.saopaulo.exemplo"
    gravar(bruto / "municipais" / "SP" / "vereadores_sapl.json", {"camaras": {camara: {"itens": [
        {"idParlamentar": 1, "nome": "Vera Eadora", "municipio": "São Paulo", "ingresso": "2025-01-01"},
        {"idParlamentar": 2, "nome": "Zeca Suplente", "municipio": "São Paulo", "ingresso": "2025-03-01"}]}}})
    gravar(bruto / "ministros" / "planalto.json", {"atuais": [
        {"cargo": "Ministra de Estado da Saúde", "nome": "Nina Ministra", "vistoDesde": "2026-01-01"}]})
    saude = regras_ministerios.ORGAO_SUPERIOR["saude"]
    gravar(bruto / "viagens_ministros" / "2026.json", {"itens": [
        {"id": "v1", "nome": "NINA MINISTRA", "orgao": saude, "inicio": "2026-02-01", "fim": "2026-02-02", "destinos": "Recife/PE",
         "motivo": "Agenda", "situacao": "Realizada", "urgente": False, "diarias": 10.0, "passagens": 20.0, "outros": 0.0, "devolucao": 1.0}]})
    gravar(bruto / "orcamento_ministerios" / "2026.json", {"fonte": "https://orcamento", "itens": {saude: {"orgaos": [
        {"codigo": "1", "nome": "Saúde", "empenhado": 10.0, "liquidado": 8.0, "pago": 7.0}]}}})
    materia = {"tipo": "MSG", "tipoDescricao": "Mensagem", "numero": "1", "ano": 2026, "dataApresentacao": "2026-02-01",
               "ementa": "Envia  algo.", "situacao": "Lei", "linkTexto": "https://texto"}
    gravar(bruto / "municipais" / "SP" / "prefeitura_2026.json", {"host": "exemplo", "materias": {"PL-1": materia}})

    ce = bruto / "estaduais" / "CE"
    gravar(ce / "deputados.json", {"host": "exemplo", "deputados": [{"id": "1", "nome": "Dora Um"}, {"id": "2", "nome": "Enzo Dois"}]})
    gravar(ce / "materias_2026.json", {"materias": {"m1": {"idsDeputados": ["1", "2"], "tipo": "PL", "numero": "3", "ano": 2026,
                                                          "dataApresentacao": "2026-03-01", "ementa": "Algo.", "situacao": "Tramitando"}}})
    gravar(ce / "votacoes.json", {"votacoes": {"v1": {"idMateria": "x", "data": "2026-05-10", "sim": 1, "nao": 0, "abstencoes": 0,
                                                     "aprovada": 1, "votos": [["1", "sim"]]}}})
    gravar(ce / "pautas_2026.json", {"coletadoEm": "2026-05-11", "fonte": "https://pautas", "itens": {"a": {
        "tipo": "ordem-do-dia", "data": "2026-05-10", "titulo": "Sessão 1", "fonte": "https://pautas/1",
        "arquivos": [{"nome": f"p{i}", "url": f"https://pautas/{i}.pdf"} for i in range(3)],
        "processos": [{"tipo": "PL", "numero": 3, "ano": 2026}]}}})
    gravar(ce / "leis_2026.json", {"fonte": "https://leis", "normas": {"9": {"tipo": "Lei", "numero": "9", "ano": 2026, "ementa": "Cria algo."}}})
    gravar(ce / "governo_2026.json", {"materias": {"MSG-1": materia}})
    gravar(ce / "licitacoes_2026.json", {"fonte": "https://licitacoes", "itens": {"lic_1": {
        "objeto": "Compra", "data": "2026-03-20", "fonte": "https://licitacoes/1", "valorHomologado": 5.0}}})

    mudar(bruto / "tse" / "contas" / "2022" / "SP.json",
          lambda c: c["s1"].update(doadoresPJ=[["12345678000195", "Cia Aérea", "Recursos de pessoas jurídicas", 50.0]]))
    gravar(bruto / "receita" / "_coleta.json", {"competencia": "2026-09"})
    gravar(bruto / "receita" / "tabelas.json", {"cnae": {"1": "Aviação"}})
    gravar(bruto / "receita" / "cnpj" / "12.json", {"12345678": {"razaoSocial": "CIA AEREA", "abertura": "2025-01-01", "cnaePrincipal": "1"}})

    gravar(bruto / "senado_autorias.json", {"7": [{"id": "55", "tipo": "PL", "numero": "5", "ano": "2025", "ementa": "Algo.",
                                                  "principal": True, "parceiros": [["Outro Senador", "PT", "SP"]]}]})
    gravar(bruto / "senado_processos" / "2025.json", {"55": {"processo": "8", "situacoes": [["2025-01-01", "a", "b", "c", "CAE"]]}})
    gravar(bruto / "proposicoes_autores.json", {"900": {"idPrincipal": "101", "autores": [[101, "Ana Souza"]] + [
        [200 + i, f"Colega {i}"] for i in range(20)]}})
    gravar(bruto / "proposicoes_votacoes.json", {"900": [{"id": f"x-{i}", "data": f"2026-08-{i:02d}", "descricao": "Votação"}
                                                        for i in range(1, 11)]})


@pytest.fixture
def completas(tmp_path):
    dados_minimos.gerar_tudo_completo(tmp_path)
    bruto, site = tmp_path / "dados", tmp_path / "site" / "dados"
    montar_resto(bruto)
    gerar_politicos._RESUMOS.clear()
    gerar_politicos._CUSTOS.clear()
    dados_minimos.gerar_site(bruto, site)
    return bruto, site


def test_site_completo_nao_tem_problema_e_conta_os_cortes(completas):
    r = conferir_dados.conferir(*completas)
    assert r.total_problemas() == 0, r.markdown()
    sem_nada = [v for v in VERIFICACOES if not r.conferidos.get(v)]
    assert not sem_nada, sem_nada
    assert r.cortes["câmara: nomes de coautores além de 15 por projeto"] == 5
    assert r.cortes["câmara: votações além de 8 por projeto"] == 2
    assert r.cortes["assembleias: documentos da sessão além de 2 por pauta ou ata"] == 1


def primeiro(lista, **campos):
    return next(x for x in lista if all(x.get(k) == v for k, v in campos.items()))


def ministro_da_saude(site):
    return next((site / "ministro").glob("*.json"))


ESTRAGOS = [
    ("tse: fichas", "alterado", "p/t/2024/71072.json", lambda f: f["500"].update(partido="XX")),
    ("tse: fichas", "perdido", "p/t/2024/71072.json", lambda f: f.pop("501")),
    ("tse: contas, custo do voto e patrimônio", "alterado", "p/t/2022/SP.json", lambda f: f["e1"]["contas"].update(receitas=1.0)),
    ("tse: disputa, partidos e coligações das fichas", "alterado", "p/t/2024/71072.json", lambda f: f["_disputas"].pop("partidos")),
    ("tse: índice de políticos", "alterado", "indice/SP.json", lambda f: primeiro(f, id="500").update(nome="Outra")),
    ("tse: fichas dos senadores", "alterado", "p/senado.json", lambda f: f["7"].update(uf="AC")),
    ("tse: eleição de deputados e senadores", "alterado", "deputado/101.json", lambda f: f["eleicao"].update(resultado="Suplente")),
    ("candidaturas: uma por registro do TSE", "perdido", "nucleo/candidaturas/2022.json", lambda f: f.pop()),
    ("candidaturas: conteúdo", "alterado", "nucleo/candidaturas/2022.json", lambda f: f[0].update(votos=999999)),
    ("disputas: todas e só as do TSE", "inventado", "nucleo/disputas/2022.json", lambda f: f.update(dsp_000000000000={})),
    ("disputas: vagas, votos por partido e coligações", "alterado", "nucleo/disputas/2022.json",
     lambda f: next(d for d in f.values() if "vagas" in d).update(vagas=1000)),
    ("mandatos: um por eleito do TSE", "alterado", "nucleo/mandatos.json", lambda f: next(m for m in f if m.get("eleicao")).update(fim="2099-01-01")),
    ("mandatos: status coerente com o período", "alterado", "nucleo/mandatos.json",
     lambda f: next(m for m in f if m["inicio"] < "2026").update(status="talvez")),
    ("mandatos: quem está em exercício", "inventado", "nucleo/mandatos.json",
     lambda f: next(m for m in f if "camara" in m.get("fontes", {}))["fontes"].update(camara=555)),
    ("mandatos: sem eleição só com fonte de exercício", "inventado", "nucleo/mandatos.json",
     lambda f: next(m for m in f if not m.get("eleicao")).update(fontes={})),
    ("vereadores: mandatos vêm da folha do TCE ou do SAPL", "inventado", "nucleo/mandatos.json",
     lambda f: next(m for m in f if "vereador_sapl" in m.get("fontes", {}))["fontes"].update(vereador_sapl="x|9|")),
    ("vereadores: todos num mandato ou com motivo", "perdido", "nucleo/mandatos.json",
     lambda f: f.remove(next(m for m in f if "|2|" in m.get("fontes", {}).get("vereador_sapl", "")))),
    ("vereadores: Câmara na ficha", "alterado", "p/t/2024/71072.json", lambda f: f["500"].pop("camara")),
    ("ministros: requerimentos", "alterado", "ministerio/saude.json", lambda f: f["requerimentos"][0].update(ementa="Outra")),
    ("ministros: totais por pasta", "alterado", "ministerios.json", lambda f: primeiro(f, pasta="saude").update(total=99)),
    ("ministros: autores de fora da lista", "perdido", "ministros_autores.json", lambda f: f.clear()),
    ("ministros: lista do Planalto", "inventado", "ministerio/saude.json", lambda f: f["ministros"].append({**f["ministros"][0], "nome": "Z"})),
    ("ministros: índice dos atuais", "perdido", "indice/MIN.json", lambda f: f.clear()),
    ("ministros: orçamento das pastas", "alterado", "ministerio/saude.json", lambda f: f["orcamento"]["anos"]["2026"].update(pago=1000.0)),
    ("tribunais: cortes", "perdido", "tribunais.json", lambda f: f.pop()),
    ("tribunais: ministros", "alterado", "tribunais.json", lambda f: primeiro(f, sigla="TCU")["ministros"][0].update(posse="2000-01-01")),
    ("tribunais: acórdãos por relator", "alterado", "tribunais.json",
     lambda f: primeiro(f, sigla="STJ")["ministros"][0]["relatorias"].update({"2026": 100})),
    ("fornecedores: cada um do ranking", "alterado", "fornecedores.json", lambda f: f["fornecedores"][0].update(notas=50)),
    ("fornecedores: cadastro", "inventado", "nucleo/fornecedores.json", lambda f: f.append({"id": "for_99999999"})),
    ("doadores: doações", "alterado", None, None),
    ("doadores: pago pelo mesmo político", "alterado", "doadores_fornecedores.json",
     lambda f: f["cruzamentos"][0]["doacoes"][0]["pagoPeloMesmoPolitico"][0].update(valor=1.0)),
    ("empresas: dados da Receita", "alterado", "nucleo/empresas.json", lambda f: f["empresas"]["for_12345678"].update(razaoSocial="OUTRA")),
    ("prefeituras: matérias do prefeito", "alterado", "prefeitura/71072.json", lambda f: f["materias"][0].update(situacao="Vetado")),
    ("prefeituras: arquivos", "inventado", "prefeitura/00000.json", None),
    ("assembleias: contratos e atas do órgão", "alterado", "orgao/PR.json", lambda f: f["itens"][0].update(valor=1.0)),
    ("assembleias: ranking de fornecedores do órgão", "alterado", "orgao/PR.json", lambda f: f["fornecedores"][0].update(valorContratado=1.0)),
    ("assembleias: licitações", "perdido", "orgao/CE.json", lambda f: f["licitacoes"].clear()),
    ("assembleias: regras da verba", "perdido", "orgao/PR.json", lambda f: f["regrasRessarcimento"]["documentos"].clear()),
    ("assembleias: leis", "alterado", "leis/CE.json", lambda f: f["normas"][0].update(ementa="Outra")),
    ("assembleias: pautas e atas", "perdido", "pautas/CE.json", lambda f: f["itens"].clear()),
    ("assembleias: mensagens do governo", "inventado", "governo/CE.json", lambda f: f["materias"].append({**f["materias"][0], "id": "MSG-9"})),
    ("assembleias: coautores", "alterado", "estadual/CE/1.json", lambda f: f["proposicoes"][0].update(coautores=["Ninguém"])),
    ("assembleias: pauta na proposição", "alterado", "estadual/CE/1.json", lambda f: f["proposicoes"][0].pop("pautas")),
    ("assembleias: documentos nas votações", "alterado", "votacoes_estadual_CE.json", lambda f: f[0].pop("documentos")),
    ("assembleias: índice de órgão, leis e pautas", "alterado", "assembleias.json", lambda f: primeiro(f, uf="CE").update(normas=7)),
    ("assembleias: páginas só de Assembleia coletada", "inventado", "leis/ZZ.json", None),
    ("câmara: coautores das proposições", "alterado", "deputado/101.json", lambda f: f["proposicoes"][0]["coautores"].pop(0)),
    ("câmara: rede de coautoria", "alterado", "coautoria.json", lambda f: f.update(projetos=5)),
    ("senado: coautoria", "alterado", "senador/7.json", lambda f: f["coautoria"].update(projetos=5)),
    ("câmara: tramitação", "alterado", "tramitacao/900.json", lambda f: f["eventos"].pop()),
    ("senado: tramitação", "alterado", "tramitacao_senado/55.json", lambda f: f.update(processo="9")),
    ("cortes: votações por projeto", "alterado", "deputado/101.json", lambda f: f["proposicoes"][0]["votacoes"].pop()),
    ("cortes: maiores notas e divergências", "alterado", "deputado/101.json", lambda f: f["despesas"]["maiores"].append({"valor": 3.0})),
    ("cortes: votações na ficha da proposição", "alterado", "proposicao/c-2026.json", lambda f: f["900"]["v"].pop()),
]
VERIFICACOES = sorted({e[0] for e in ESTRAGOS} | {"ministros: fichas", "ministros: viagens", "ministros: totais de viagens por ano"})


@pytest.mark.parametrize("verificacao,tipo,arquivo,estrago", [e for e in ESTRAGOS if e[2]])
def test_acusa_o_estrago_no_resto(completas, verificacao, tipo, arquivo, estrago):
    caminho = completas[1] / arquivo
    if estrago:
        mudar(caminho, estrago)
    else:
        dados_minimos.gravar(caminho, {})
    assert (verificacao, tipo) in achados(conferir_dados.conferir(*completas))


def test_acusa_doacao_alterada(completas):
    mudar(completas[1] / "doadores_fornecedores.json", lambda f: f["cruzamentos"][0]["doacoes"][0].update(valor=1.0))
    r = conferir_dados.conferir(*completas)
    assert {("doadores: doações", "perdido"), ("doadores: doações", "inventado")} <= achados(r)


@pytest.mark.parametrize("estrago,esperado", [
    (lambda f: f["cargos"][0]["viagens"]["itens"][0].update(diarias=500.0), ("ministros: viagens", "alterado")),
    (lambda f: f["cargos"][0]["viagens"]["anos"][0].update(total=500.0), ("ministros: totais de viagens por ano", "alterado")),
    (lambda f: f["cargos"][0].update(nome="Outro Nome"), ("ministros: fichas", "inventado")),
])
def test_acusa_o_estrago_na_ficha_do_ministro(completas, estrago, esperado):
    mudar(ministro_da_saude(completas[1]), estrago)
    assert esperado in achados(conferir_dados.conferir(*completas))


def test_siglas_do_mesmo_partido_somam_na_disputa(pastas):
    def repetir(f):
        f["VEREADOR|71072"]["partidos"]["PCDOB"] = [1, 2, "PT/PC do B/PV"]
    mudar(pastas[0] / "tse" / "partidos" / "2024" / "SP.json", repetir)
    r = conferir_dados.conferir(*pastas)
    assert ("disputas: vagas, votos por partido e coligações", "alterado") in achados(r)


def test_grafias_do_mesmo_relator_somam_no_ministro(pastas):
    mudar(pastas[0] / "tribunais" / "relatorias_stj.json",
          lambda f: f["recursos"].update(r3={"contagem": {"HERMAN": {"2026": 10}}}))
    mudar(pastas[1] / "tribunais.json", lambda f: primeiro(f, sigla="STJ")["ministros"][0].update(relatorias={"2026": 11, "2025": 6}))
    assert ("tribunais: acórdãos por relator", "alterado") not in achados(conferir_dados.conferir(*pastas))
