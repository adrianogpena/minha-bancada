import json

from coleta import legado
from coleta.estaduais.pr import comum
from coleta.estaduais.pr import legado_legislativo as ponte
from nucleo.armazem import Armazem

VID = "vot_aaaaaaaaaaaa"
ARQ_A = "https://storage2/a.pdf"
ARQ_B = "https://storage2/b.pdf"

ANTIGO = {
    "deputados.json": {
        "fonte": comum.DEPUTADOS_URL, "host": None, "legislatura": "2023-2027",
        "deputados": [
            {"id": "ana-julia", "nome": "ANA JÚLIA", "nomeCivil": "ANA JULIA RIBEIRO", "foto": "https://f/a.jpg", "email": None, "titular": True, "partido": "PT",
             "fonte": f"{comum.SITE}/deputados/perfil/ana-julia"},
            {"id": "goura", "nome": "GOURA", "nomeCivil": None, "foto": None, "email": None, "titular": True, "partido": None, "fonte": f"{comum.SITE}/deputados/perfil/goura"}]},
    "presenca.json": {
        "coletadoEm": "2026-10-31", "fonte": comum.PRESENCA_PAGINA, "semTotais": True,
        "itens": [{"idDeputado": "goura", "periodo": "2023", "presente": 4, "ausente": 1, "licenca": 0, "totalSessoes": 5, "fonte": comum.PRESENCA_PAGINA},
                  {"idDeputado": "ana-julia", "periodo": "2026", "presente": 1, "ausente": 0, "licenca": 1, "totalSessoes": 2, "fonte": comum.PRESENCA_PAGINA},
                  {"idDeputado": "ana-julia", "periodo": "2026-10", "presente": 0, "ausente": 0, "licenca": 1, "totalSessoes": 1, "fonte": comum.PRESENCA_PAGINA}]},
    "materias_2026.json": {
        "coletadoEm": "2026-10-31", "fonte": comum.PROPOSICOES_PAGINA,
        "materias": {"121580": {"tipo": "PRO", "tipoDescricao": "Projeto De Lei", "numero": 54, "ano": 2026, "dataApresentacao": "2026-02-17", "ementa": "Concede.",
                                "situacao": "TRAMITANDO", "emTramitacao": True, "linkTexto": None, "idsAutores": ["ana-julia", "goura"],
                                "idsDeputados": ["ana-julia", "goura"], "fonte": comum.PROPOSICOES_PAGINA},
                     "121581": {"tipo": "IND", "tipoDescricao": "Indicação", "numero": 2, "ano": 2025, "dataApresentacao": None, "ementa": "x", "situacao": "ARQUIVADA",
                                "emTramitacao": False, "linkTexto": None, "idsAutores": ["goura"], "idsDeputados": ["goura"], "fonte": comum.PROPOSICOES_PAGINA}}},
    "materias_2024.json": {"coletadoEm": "2026-10-31", "fonte": comum.PROPOSICOES_PAGINA, "materias": {}},
    "normas_2026.json": {
        "coletadoEm": "2026-10-31", "fonte": comum.NORMAS_PAGINA,
        "normas": {"1": {"tipo": "Lei", "numero": 23051, "ano": 2026, "data": "2026-03-19", "ementa": "Concede.", "situacao": "SANCIONADO(A)",
                         "idsDeputados": ["ana-julia"], "fonte": comum.NORMAS_PAGINA},
                   "2": {"tipo": "Resolução", "numero": 3, "ano": 2026, "data": None, "ementa": None, "situacao": None, "idsDeputados": ["goura"],
                         "fonte": comum.NORMAS_PAGINA}}},
    "votacoes.json": {
        "coletadoEm": "2026-10-31", "completaEm": "2026-10-25", "fonte": comum.VOTACOES_PAGINA,
        "sessoes": {"1763": {"data": "2026-10-05", "zip": True, "lidoEm": "2026-10-31", "semPar": 2}, "1800": {"data": "2026-10-20", "zip": False, "lidoEm": "2026-10-31"}},
        "votacoes": {VID: {"data": "2026-10-05", "idMateria": VID, "aprovada": True, "resultado": "APROVADO", "sim": 30, "nao": 2, "abstencoes": 0,
                           "votos": [["goura", "sim"], ["ana-julia", "não"], ["sem-nome", "sim"], ["goura", "não votou"]],
                           "fonte": "https://storage2/item2.pdf", "fonteZip": "https://storage2/s.zip", "sessao": "1763"}}},
    "materias_votadas.json": {VID: {"tipo": "PRO", "tipoDescricao": "Projeto de lei (turno único)", "numero": 134, "ano": 2026, "ementa": "Concede."}},
    "pautas_2026.json": {
        "coletadoEm": "2026-10-31", "completaEm": "2026-10-25", "fonte": comum.PAUTAS_PAGINA,
        "itens": {"ordem-do-dia|7": {"id": "7", "tipo": "ordem-do-dia", "titulo": "14ª SESSÃO", "data": "2026-11-02", "arquivos": [{"nome": "PDF", "url": ARQ_A}],
                                     "lidos": [ARQ_A], "processos": [{"tipo": "PRO", "numero": 5, "ano": 2026, "url": ARQ_A}]},
                  "comissoes|Comissão X|03/11/2026|5ª Reunião": {"id": None, "tipo": "comissoes", "titulo": "5ª Reunião", "comissao": "Comissão X", "data": "03/11/2026",
                                                                 "arquivos": [{"nome": "p", "url": ARQ_B}]},
                  "atas|9": {"id": "9", "tipo": "atas", "titulo": "Ata", "data": None, "arquivos": [{"nome": "Ata", "url": ARQ_B}]}}},
}


def gravar_antigo(dados, antigo=ANTIGO):
    for nome, conteudo in antigo.items():
        arquivo = dados / "estaduais" / "PR" / nome
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def ler(raiz, nome):
    return json.loads((raiz / "estaduais" / "PR" / nome).read_text(encoding="utf-8"))


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo)
    armazem = Armazem(tmp_path / "base")
    assert armazem.gravar("estaduais-pr", list(ponte.migrar(antigo))) > 0
    novo = tmp_path / "novo"
    ponte.exportar(tmp_path / "base", novo)
    for nome, conteudo in ANTIGO.items():
        assert ler(novo, nome) == conteudo, nome
    assert sorted(p.name for p in (novo / "estaduais" / "PR").iterdir()) == sorted(ANTIGO)


def test_ida_e_volta_guarda_o_que_nao_cabe_nos_campos(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo)
    armazem = Armazem(tmp_path / "base")
    armazem.gravar("estaduais-pr", list(ponte.migrar(antigo)))
    assert [r["id_fonte"] for r in armazem.ler("estaduais-pr", "presenca", 2026)] == ["ana-julia|2026", "ana-julia|2026-10"]
    assert [r.get("mes") for r in armazem.ler("estaduais-pr", "presenca", 2026)] == [None, 10]
    assert [r["id_fonte"] for r in armazem.ler("estaduais-pr", "voto", 2026)] == [f"{VID}|ana-julia", f"{VID}|goura", f"{VID}|goura|2", f"{VID}|sem-nome"]
    assert {r["id_fonte"]: r["detalhes"].get("anoMateria") for r in armazem.ler("estaduais-pr", "proposicao", 2026)} == {"121580": None, "121581": 2025}
    assert comum.arquivo(armazem, "votacoes", None)["detalhes"] == {"completaEm": "2026-10-25"}
    assert comum.arquivo(armazem, "presenca", None)["detalhes"] == {"semTotais": True}


def test_ida_e_volta_sem_arquivo_de_estado_nem_coletado_em(tmp_path):
    antigo = tmp_path / "dados"
    minimo = {"deputados.json": ANTIGO["deputados.json"],
              "presenca.json": {"fonte": comum.PRESENCA_PAGINA, "itens": ANTIGO["presenca.json"]["itens"][:1]},
              "materias_2026.json": {"fonte": comum.PROPOSICOES_PAGINA, "materias": {}}}
    gravar_antigo(antigo, minimo)
    armazem = Armazem(tmp_path / "base")
    armazem.gravar("estaduais-pr", list(ponte.migrar(antigo)))
    novo = tmp_path / "novo"
    ponte.exportar(tmp_path / "base", novo)
    assert ler(novo, "deputados.json") == minimo["deputados.json"]
    assert ler(novo, "presenca.json")["itens"] == minimo["presenca.json"]["itens"] and "semTotais" not in ler(novo, "presenca.json")
    assert not (novo / "estaduais" / "PR" / "votacoes.json").exists() and not (novo / "estaduais" / "PR" / "materias_2026.json").exists()


def test_a_ponte_geral_encontra_os_modulos_do_pr(tmp_path):
    assert ponte.__name__ in [m.__name__ for m in legado.modulos_legado()]
    assert all(a.startswith("estaduais/PR/") for a in ponte.ARQUIVOS)
