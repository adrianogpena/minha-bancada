import fnmatch
import json

from coleta import legado
from coleta.estaduais.sapl import comum, legado_legislativo as ponte
from nucleo.armazem import Armazem

HOST_PB = "sapl.al.pb.leg.br"
HOST_AL = "sapl.al.al.leg.br"

PB = {
    "deputados.json": {"host": HOST_PB, "legislatura": 20, "deputados": [
        {"id": 7, "nome": "Zeca", "nomeCivil": "José Zeca", "foto": f"https://{HOST_PB}/z.jpg", "email": "z@al.pb.leg.br", "titular": True},
        {"id": 3, "nome": "Ana", "nomeCivil": None, "foto": None, "email": None, "titular": None}]},
    "materias_2025.json": {
        "coletadoEm": "2026-12-06",
        "materias": {
            "11": {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": 11, "ano": 2025, "dataApresentacao": "2025-03-01", "ementa": "Ementa onze",
                   "situacao": "Em tramitação", "emTramitacao": True, "linkTexto": f"https://{HOST_PB}/media/11.pdf", "idsAutores": [5, 6],
                   "idsDeputados": [3, 7],
                   "movimentos": [{"data": "2025-03-02", "texto": "Despachada - a", "orgao": "Plenário"}, {"data": "2025-04-01", "texto": "Arquivada"}]},
            "12": {"tipo": "PEC", "tipoDescricao": "Proposta de Emenda", "numero": 12, "ano": 2024, "dataApresentacao": None, "ementa": "",
                   "situacao": "Tramitação encerrada", "emTramitacao": False, "linkTexto": None, "idsAutores": [], "idsDeputados": [7]}},
        "vistas": {"11": "2026-12-06", "12": "2026-11-01"}},
    "materias_2026.json": {"coletadoEm": "2026-12-06", "materias": {}, "vistas": {}},
    "votacoes.json": {"votacoes": {
        "50": {"data": "2026-11-20", "idMateria": 100, "aprovada": 1, "resultado": "Aprovado", "sim": 30, "nao": 2, "abstencoes": 1,
               "votos": [[7, "Sim"], [3, "Não"]]},
        "51": {"data": "2025-05-02", "idMateria": None, "aprovada": None, "resultado": "", "sim": 0, "nao": 0, "abstencoes": 0, "votos": [[3, "Abstenção"]]}}},
    "materias_votadas.json": {"100": {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": 100, "ano": 2026, "ementa": "Votada"}},
}
AL = {
    "deputados.json": {"host": HOST_AL, "legislatura": 9, "deputados": [
        {"id": 7, "nome": "Outro", "nomeCivil": "Outro Silva", "foto": None, "email": None, "titular": False}]},
    "materias_2026.json": {"coletadoEm": "2026-12-06", "materias": {
        "11": {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": 1, "ano": 2026, "dataApresentacao": "2026-01-10", "ementa": "Outra",
               "situacao": "Em tramitação", "emTramitacao": True, "linkTexto": None, "idsAutores": [1], "idsDeputados": [7]}}, "vistas": {}},
}
ANTIGO = {"PB": PB, "AL": AL}


def gravar_antigo(dados, antigo=ANTIGO, extra=()):
    for uf, arquivos in antigo.items():
        for nome, conteudo in arquivos.items():
            arq = dados / "estaduais" / uf / nome
            arq.parent.mkdir(parents=True, exist_ok=True)
            arq.write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def lido(pasta, uf, nome):
    return json.loads((pasta / "estaduais" / uf / nome).read_text(encoding="utf-8"))


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    gravar_antigo(tmp_path / "dados")
    Armazem(tmp_path / "base").gravar(comum.CHAVE, ponte.migrar(tmp_path / "dados"))
    ponte.exportar(tmp_path / "base", tmp_path / "saida")
    for uf, arquivos in ANTIGO.items():
        for nome, conteudo in arquivos.items():
            assert lido(tmp_path / "saida", uf, nome) == conteudo, f"{uf}/{nome}"
    assert not (tmp_path / "saida" / "estaduais" / "AM").exists()


def test_migrar_grava_registros_com_fonte_por_uf(tmp_path):
    gravar_antigo(tmp_path / "dados")
    registros = list(ponte.migrar(tmp_path / "dados"))
    por_entidade = {}
    for r in registros:
        por_entidade.setdefault(r.ENTIDADE, []).append(r)
    assert {r.fonte_id for r in registros} == {comum.fonte_id("PB"), comum.fonte_id("AL")}
    zeca, ana = [r for r in por_entidade["parlamentar"] if r.fonte_id == comum.fonte_id("PB")]
    assert (zeca.id_fonte, zeca.nome, zeca.url, zeca.casa, zeca.detalhes) == ("7", "Zeca", f"https://{HOST_PB}/parlamentar/7", "alpb", {"titular": True, "ordem": 0})
    assert ana.nome == "Ana" and ana.nome_civil is None
    onze = next(r for r in por_entidade["proposicao"] if r.fonte_id == comum.fonte_id("PB") and r.id_fonte == "11")
    assert [a.nome for a in onze.autores] == ["Ana", "Zeca"] and onze.url == f"https://{HOST_PB}/media/11.pdf" and onze.numero == "11"
    doze = next(r for r in por_entidade["proposicao"] if r.id_fonte == "12")
    assert doze.ano == 2025 and doze.detalhes["ano"] == 2024 and doze.url == f"https://{HOST_PB}/materia/12"
    assert len(por_entidade["tramitacao"]) == 2 and len(por_entidade["voto"]) == 3 and len(por_entidade["visto"]) == 2
    assert len(por_entidade["coleta_arquivo"]) == 3


def test_migrar_sem_arquivos_e_exportar_sem_base_nao_fazem_nada(tmp_path):
    assert list(ponte.migrar(tmp_path)) == []
    ponte.exportar(tmp_path / "base", tmp_path / "saida")
    assert not (tmp_path / "saida").exists()


def test_arquivos_so_das_ufs_sapl():
    assert "estaduais/PB/deputados.json" in ponte.ARQUIVOS and "estaduais/PB/materias_[0-9]*.json" in ponte.ARQUIVOS
    assert not any(fnmatch.fnmatch("estaduais/BA/deputados.json", g) for g in ponte.ARQUIVOS)
    assert not any(fnmatch.fnmatch("estaduais/PB/materias_votadas.json", g) for g in ponte.ARQUIVOS if "[0-9]" in g)


def test_legado_descobre_o_modulo_do_pacote():
    from nucleo import fontes

    assert ponte in legado.modulos_legado({"estaduais-sapl": fontes.carregar()["estaduais-sapl"]})
