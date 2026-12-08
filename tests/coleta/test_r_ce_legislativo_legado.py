import json

from coleta.estaduais.ce import comum, legado_legislativo
from nucleo.armazem import Armazem

URL_PDF = "https://transparencia.al.ce.gov.br/votacao_nominal_materia/a.pdf"

ANTIGOS = {
    "deputados.json": {"fonte": comum.LISTA_URL, "host": None, "legislatura": comum.LEGISLATURA, "deputados": [
        {"id": "agenor-neto", "nome": "Agenor Neto", "nomeCivil": "Agenor Gomes", "foto": "https://x/1", "email": "a@b.c", "titular": True,
         "partido": "MDB", "fonte": f"{comum.SITE}/deputados/agenor-neto"},
        {"id": "dra-silvana", "nome": "Dra. Silvana", "nomeCivil": None, "foto": None, "email": None, "titular": False, "partido": None,
         "fonte": f"{comum.SITE}/deputados/dra-silvana"}]},
    "votacoes.json": {"fonte": comum.VOTACOES_URL, "votacoes": {
        "a": {"data": "2026-07-14", "idMateria": "a", "aprovada": True, "resultado": "Aprovado", "sim": 2, "nao": 1, "abstencoes": 0,
              "votos": [["agenor-neto", "sim"], ["sem-nome", "não"], ["sem-nome", "sim"]], "fonte": URL_PDF},
        "b": {"data": None, "idMateria": "b", "aprovada": None, "resultado": None, "sim": 0, "nao": 0, "abstencoes": 0, "votos": [], "fonte": "https://x/b.pdf"}}},
    "materias_votadas.json": {
        "a": {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": "69", "ano": 2026, "ementa": "Dispõe"},
        "b": {"tipo": "MAT", "tipoDescricao": None, "numero": None, "ano": None, "ementa": ""}},
    "materias_2025.json": {"coletadoEm": "2026-12-07", "fonte": comum.PROPOSICOES, "materias": {
        "PL-10-2025": {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": 10, "ano": 2025, "dataApresentacao": "2025-02-02", "ementa": "Ementa",
                       "situacao": "EM 07.06.25 - Plenário", "emTramitacao": False, "linkTexto": "http://x/10_2025.htm",
                       "movimentos": [{"data": "2025-02-02", "texto": "Leitura"}, {"data": None, "texto": "sem data"}, {"data": "2025-06-07", "texto": "Plenário"}],
                       "idsAutores": ["agenor-neto", "dra-silvana"], "idsDeputados": ["agenor-neto", "dra-silvana"],
                       "fonte": f"{comum.PROPOSICOES}?nome=31_legislatura&tabela=projeto_lei&opcao=D"},
        "IND-2-2025": {"tipo": "IND", "tipoDescricao": "Projeto de Indicação", "numero": 2, "ano": 2025, "dataApresentacao": None, "ementa": "",
                       "situacao": None, "emTramitacao": True, "linkTexto": None, "idsAutores": ["agenor-neto"], "idsDeputados": ["agenor-neto"],
                       "fonte": f"{comum.PROPOSICOES}?nome=31_legislatura&tabela=projeto_indi&opcao=T"}}},
    "governo_2025.json": {"coletadoEm": "2026-12-06", "fonte": comum.PROPOSICOES, "materias": {
        "MSG-3-2025": {"tipo": "MSG", "tipoDescricao": "Mensagem do Poder Executivo", "numero": 3, "ano": 2025, "dataApresentacao": "2025-03-01",
                       "ementa": "Mensagem", "situacao": "Em 01.03.25 - Leitura", "linkTexto": "http://x/m3.htm",
                       "fonte": f"{comum.PROPOSICOES}?nome=31_legislatura&tabela=projeto_mens&opcao=T"}}},
}


def gravar_antigos(dados):
    pasta = dados / "estaduais" / "CE"
    pasta.mkdir(parents=True)
    for nome, conteudo in ANTIGOS.items():
        (pasta / nome).write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    gravar_antigos(tmp_path / "dados")
    Armazem(tmp_path / "base").gravar(comum.CHAVE, legado_legislativo.migrar(tmp_path / "dados"))
    legado_legislativo.exportar(tmp_path / "base", tmp_path / "saida")
    for nome, esperado in ANTIGOS.items():
        assert json.loads((tmp_path / "saida" / "estaduais" / "CE" / nome).read_text(encoding="utf-8")) == esperado, nome


def test_migrar_grava_entidades_e_ids_de_voto_repetido(tmp_path):
    gravar_antigos(tmp_path / "dados")
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, legado_legislativo.migrar(tmp_path / "dados"))
    assert [r["id_fonte"] for r in armazem.ler(comum.CHAVE, "voto") if r["votacao"] == "a"] == ["a|agenor-neto", "a|sem-nome", "a|sem-nome|2"]
    assert {r["id_fonte"] for r in armazem.ler(comum.CHAVE, "proposicao", 2025)} == {"PL-10-2025", "IND-2-2025", "MSG-3-2025"}
    pl = next(r for r in armazem.ler(comum.CHAVE, "proposicao", 2025) if r["id_fonte"] == "PL-10-2025")
    assert [(a["nome"], a["id_fonte"]) for a in pl["autores"]] == [("Agenor Neto", "agenor-neto"), ("Dra. Silvana", "dra-silvana")]
    assert len([r for r in armazem.ler(comum.CHAVE, "tramitacao", 2025)]) == 3
    assert {r["arquivo"] for r in armazem.ler(comum.CHAVE, "coleta_arquivo", 2025)} == {"materias", "governo"}


def test_arquivos_nao_pegam_materias_votadas_como_ano():
    assert not any(glob == "estaduais/CE/materias_*.json" for glob in legado_legislativo.ARQUIVOS)
