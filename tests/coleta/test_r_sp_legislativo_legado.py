import json

from coleta.estaduais.sp import comum, legado_legislativo
from nucleo.armazem import Armazem

PRESENCA = comum.PRESENCA_PAGINA
DOC = "https://www.al.sp.gov.br/legis/docs/2026/10/13/310000006985.html"

ANTIGOS = {
    "deputados.json": {"fonte": comum.DEPUTADOS_PAGINA, "host": None, "legislatura": "2023-2027", "deputados": [
        {"id": "300607", "nome": "Agente Federal Danilo Balas", "nomeCivil": "DANILO MASCARENHAS DE BALAS", "foto": "https://x/a.jpeg",
         "email": "balas@al.sp.gov.br", "titular": True, "partido": "PL", "fonte": "https://www.al.sp.gov.br/deputado/?matricula=300607"},
        {"id": "300001", "nome": "Letícia Aguiar", "nomeCivil": None, "foto": None, "email": None, "titular": True, "partido": "PP",
         "fonte": "https://www.al.sp.gov.br/deputado/?matricula=300001"}]},
    "materias_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.DADOS_ABERTOS, "materias": {
        "100": {"tipo": "PL", "tipoDescricao": "Projeto de lei", "numero": 12, "ano": 2026, "dataApresentacao": "2026-02-03", "ementa": "Institui a política.",
                "situacao": None, "emTramitacao": None, "linkTexto": "https://www.al.sp.gov.br/propositura/?id=100", "idsAutores": ["300607"],
                "idsDeputados": ["300607"], "fonte": "https://www.al.sp.gov.br/propositura/?id=100"},
        "103": {"tipo": "PEC", "tipoDescricao": "Proposta de emenda à Constituição", "numero": None, "ano": 2026, "dataApresentacao": None, "ementa": "",
                "situacao": None, "emTramitacao": None, "linkTexto": "https://www.al.sp.gov.br/propositura/?id=103", "idsAutores": ["300001"],
                "idsDeputados": ["300001"], "fonte": "https://www.al.sp.gov.br/propositura/?id=103"}}},
    "materias_2025.json": {"coletadoEm": "2026-12-06", "fonte": comum.DADOS_ABERTOS, "materias": {}},
    "presenca.json": {"coletadoEm": "2026-12-07", "fonte": PRESENCA, "itens": [
        {"idDeputado": "300001", "periodo": "2025", "presente": 4, "ausente": 0, "licenca": 0, "totalSessoes": 4, "fonte": PRESENCA},
        {"idDeputado": "300001", "periodo": "2026-01", "presente": 3, "ausente": 1, "licenca": 0, "totalSessoes": 4, "fonte": PRESENCA},
        {"idDeputado": "300607", "periodo": "2026-01", "presente": 3, "ausente": 0, "licenca": 1, "totalSessoes": 4, "fonte": PRESENCA},
        {"idDeputado": "300607", "periodo": "2026-02", "presente": 2, "ausente": 1, "licenca": 0, "totalSessoes": 3, "fonte": PRESENCA},
        {"idDeputado": "300001", "periodo": "2026", "presente": 3, "ausente": 1, "licenca": 0, "totalSessoes": 4, "fonte": PRESENCA},
        {"idDeputado": "300607", "periodo": "2026", "presente": 5, "ausente": 1, "licenca": 1, "totalSessoes": 7, "fonte": PRESENCA}]},
    "normas_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.NORMAS_PAGINA, "normas": {
        "212580": {"tipo": "Lei", "numero": 18462, "ano": 2026, "data": "2026-05-11", "ementa": "Declara de utilidade pública.", "situacao": None,
                   "idsDeputados": ["300396"], "fonte": "https://www.al.sp.gov.br/norma/212580", "projeto": "Projeto de Lei 1.332/2025",
                   "linkProjeto": "https://www.al.sp.gov.br/propositura/?id=1000671453"}}},
    "normas_vistas.json": {"coletadoEm": "2026-12-07", "processos": {"1000671453": "2026-12-07", "5": "2026-12-06"}},
    "pautas_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.PAUTAS_PAGINA, "lidas": {"24176": "2026-12-07"}, "falhas": {"24176": "2026-12-06", "9": "2026-12-01"},
                         "itens": {
                             "ordem-do-dia|24176": {"id": "24176", "reuniao": "s24176", "origem": "plenario", "tipo": "ordem-do-dia", "titulo": "151ª Sessão Ordinária",
                                                    "data": "2026-10-14", "arquivos": [{"nome": "Ordem do dia", "url": DOC}], "fonte": DOC, "lidos": [DOC],
                                                    "processos": [{"tipo": "PL", "numero": 912, "ano": 2026, "url": DOC}]},
                             "atas|24176": {"id": "24176", "reuniao": "s24176", "origem": "plenario", "tipo": "atas", "titulo": "151ª Sessão Ordinária", "data": "2026-10-14",
                                            "arquivos": [{"nome": "Íntegra", "url": "https://x/ata.html"}, {"nome": "Íntegra no Diário Oficial", "url": "https://doe/x"}],
                                            "fonte": "https://x/ata.html"},
                             "ordem-do-dia|11": {"id": "11", "reuniao": "c5", "origem": "comissao", "tipo": "ordem-do-dia", "titulo": "CCJR - Reunião de Pauta nº 7",
                                                 "data": "2026-11-04", "arquivos": [{"nome": "Pauta nº 8/2026", "url": "https://x/p.html"}], "fonte": "https://x/p.html",
                                                 "situacao": None}}},
}


def gravar_antigos(dados):
    pasta = dados / "estaduais" / "SP"
    pasta.mkdir(parents=True)
    for nome, conteudo in ANTIGOS.items():
        (pasta / nome).write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    gravar_antigos(tmp_path / "dados")
    Armazem(tmp_path / "base").gravar(comum.CHAVE, legado_legislativo.migrar(tmp_path / "dados"))
    legado_legislativo.exportar(tmp_path / "base", tmp_path / "saida")
    for nome, esperado in ANTIGOS.items():
        assert json.loads((tmp_path / "saida" / "estaduais" / "SP" / nome).read_text(encoding="utf-8")) == esperado, nome


def test_migrar_grava_entidades(tmp_path):
    gravar_antigos(tmp_path / "dados")
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, legado_legislativo.migrar(tmp_path / "dados"))
    ler = lambda entidade, ano=None: list(armazem.ler(comum.CHAVE, entidade, ano))  # noqa: E731
    assert [r["id_fonte"] for r in ler("parlamentar")] == ["300001", "300607"]
    total = next(r for r in ler("presenca", 2026) if r["id_fonte"] == "300607|2026")
    assert total.get("mes") is None and total["sessoes"] == 7 and total["detalhes"]["licenca"] == 1
    mensal = next(r for r in ler("presenca", 2026) if r["id_fonte"] == "300607|2026-02")
    assert mensal["mes"] == 2 and mensal["ausencias"] == 1
    assert {r["id_fonte"]: r["tipo"] for r in ler("sessao", 2026)} == {"ordem-do-dia|24176": "pauta", "atas|24176": "ata", "ordem-do-dia|11": "pauta"}
    assert {r["id_fonte"]: (r.get("lida_em"), r.get("falha_em")) for r in ler("sessao_lida", 2026)} == {
        "24176": ("2026-12-07", "2026-12-06"), "9": (None, "2026-12-01")}
    assert [r["id_fonte"] for r in ler("norma_vista")] == ["1000671453", "5"] and ler("norma", 2026)[0]["numero"] == "18462"
    assert {r["arquivo"] for r in ler("coleta_arquivo")} == {"materias", "presenca", "normas", "normas_vistas", "pautas"}


def test_arquivos_do_modulo_cobrem_o_que_exporta():
    assert "estaduais/SP/pautas_*.json" in legado_legislativo.ARQUIVOS and "estaduais/SP/presenca.json" in legado_legislativo.ARQUIVOS
