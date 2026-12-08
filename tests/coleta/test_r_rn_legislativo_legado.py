import json

from coleta import legado
from coleta.adaptadores import pncp
from coleta.estaduais.rn import comum, legado_legislativo as ponte
from nucleo import ids, normalizar
from nucleo.armazem import Armazem

SITE = comum.SITE
LINK_CONTRATO = f"{pncp.SITE}/contratos/08493371000164/2026/1"
LINK_ATA = f"{pncp.SITE}/atas/08493371000164/2026/9/1"
CNPJ = "11222333000181"
EMPRESA = "Empresa X LTDA"


def _ctr(tipo_antigo, id_fonte):
    return ids.gerar_id("ctr", f"{comum.FONTE_ID}_{tipo_antigo}", id_fonte)


ANTIGO = {
    "deputados.json": {
        "fonte": f"{SITE}/parlamentares", "host": None, "legislatura": "63ª (2023-2027)",
        "deputados": [
            {"id": "9", "nome": "Outro Deputado", "nomeCivil": "", "foto": f"{comum.API}/parlamentar/fotografia/9", "email": None, "titular": True, "partido": "PT",
             "fonte": f"{SITE}/parlamentar/9"},
            {"id": "8", "nome": "Cristiane Dantas", "nomeCivil": "Cristiane Bezerra", "foto": f"{comum.API}/parlamentar/fotografia/8", "email": None,
             "titular": True, "partido": "PSDB", "fonte": f"{SITE}/parlamentar/8"}]},
    "materias_2026.json": {
        "coletadoEm": "2026-12-06", "completaEm": "2026-12-01", "fonte": f"{SITE}/projetos",
        "materias": {
            "PL-1-2026": {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": 1, "ano": 2026, "dataApresentacao": "2026-02-10", "ementa": "Ementa um",
                          "situacao": None, "emTramitacao": True, "linkTexto": None, "idsAutores": ["8", "9"], "idsDeputados": ["8", "9"],
                          "fonte": f"{SITE}/projeto/11",
                          "movimentos": [{"data": "2026-02-11", "texto": "Recebido", "orgao": "Mesa Diretora", "observacao": "ok"}, {"data": None, "texto": "Sem data"}]},
            "PEC-2-2026": {"tipo": "PEC", "tipoDescricao": "Proposta de Emenda", "numero": 2, "ano": 2026, "dataApresentacao": "2026-03-01", "ementa": "Dois",
                           "situacao": "Arquivado", "emTramitacao": False, "linkTexto": None, "idsAutores": ["8"], "idsDeputados": ["8"],
                           "fonte": f"{SITE}/projeto/12"}}},
    "materias_2023.json": {
        "coletadoEm": "2026-12-06", "completaEm": "2026-12-01", "fonte": f"{SITE}/projetos",
        "materias": {"PL-3-2023": {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": 3, "ano": 2023, "dataApresentacao": "2023-02-10", "ementa": "Três",
                                   "situacao": None, "emTramitacao": True, "linkTexto": None, "idsAutores": ["9"], "idsDeputados": ["9"],
                                   "fonte": f"{SITE}/projeto/13"}}},
    "tramitacao_vistas.json": {"coletadoEm": "2026-12-06", "processos": {"11": "2026-12-06", "12": "2026-11-01"}},
    "presenca.json": {
        "coletadoEm": "2026-12-06", "fonte": f"{SITE}/eventos-legislativos",
        "itens": [{"idDeputado": "8", "periodo": "2026", "presente": 3, "ausente": 1, "licenca": 1, "totalSessoes": 5, "fonte": f"{SITE}/parlamentar/8"},
                  {"idDeputado": "9", "periodo": "2025", "presente": 0, "ausente": 2, "licenca": 0, "totalSessoes": 2, "fonte": f"{SITE}/parlamentar/9"}]},
    "presenca_sessoes.json": {
        "sessoes": {"10": {"data": "2026-03-01T13:00:00.000Z", "registros": [{"id": 8, "evento": {"chave": "presenca"}}, {"id": 9, "evento": {"chave": None}}]}},
        "falhas": {"11": "2026-12-01"}},
    "votacoes.json": {
        "fonte": f"{SITE}/ultimas-votacoes",
        "votacoes": {"5-3029": {"data": "2026-10-20", "idMateria": "PL-394-2026", "aprovada": True, "resultado": "Aprovado", "sim": 2, "nao": 1, "abstencoes": 0,
                                "votos": [["9", "Não"], ["8", "Sim"]], "fonte": f"{SITE}/evento-legislativo/3029"},
                     "6-3029": {"data": "2026-10-20", "idMateria": "PL-395-2026", "aprovada": False, "resultado": None, "sim": None, "nao": None,
                                "abstencoes": None, "votos": [["8", "Abstenção"]], "fonte": f"{SITE}/evento-legislativo/3029"}}},
    "materias_votadas.json": {
        "PL-394-2026": {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": 394, "ano": 2026, "ementa": "Votada"},
        "PL-395-2026": {"tipo": "PL", "tipoDescricao": "Projeto de Lei", "numero": 395, "ano": 2026, "ementa": "Votada dois"}},
    "orgao_2026.json": {
        "coletadoEm": "2026-12-06", "fonte": f"{pncp.SITE}/contratos",
        "itens": {
            _ctr("contrato", "08493371000164-2-000001/2026"): {
                "tipo": "contrato", "idFonte": "08493371000164-2-000001/2026", "numero": "1/2026", "fornecedor": EMPRESA, "nomeChave": normalizar.nome_chave(EMPRESA),
                "cnpj": CNPJ, "objeto": "Serviços", "inicio": "2026-01-01", "fim": "2026-12-31", "valor": 1000.5,
                "arquivos": [{"url": LINK_CONTRATO, "nome": "Contrato no PNCP", "data": "2026-01-03"}], "fonte": LINK_CONTRATO, "tipoContrato": "Contrato",
                "categoria": "Compras", "processo": "12/2026", "assinatura": "2026-01-02"},
            _ctr("ata_registro", "08493371000164-1-000009/2026-000001"): {
                "tipo": "ata_registro", "idFonte": "08493371000164-1-000009/2026-000001", "numero": "5", "fornecedor": None, "nomeChave": "", "cnpj": None,
                "objeto": "Registro de preços", "inicio": "2026-02-01", "fim": "2027-02-01", "valor": None,
                "arquivos": [{"url": LINK_ATA, "nome": "Ata de registro de preços no PNCP", "data": "2026-02-02"}], "fonte": LINK_ATA, "situacao": "Cancelada",
                "assinatura": "2026-02-01"}}},
    "pautas_2026.json": {
        "coletadoEm": "2026-12-06", "fonte": f"{SITE}/eventos-legislativos",
        "itens": {
            "ordem-do-dia|3048": {"id": "3048", "reuniao": 3048, "tipo": "ordem-do-dia", "titulo": "Sessão 98", "data": "2026-10-28",
                                  "arquivos": [{"nome": "Sessão 98", "url": f"{SITE}/evento-legislativo/3048"}],
                                  "processos": [{"id": 1, "tipo": "PL", "numero": 1, "ano": 2026, "fase": 1, "ementa": "E", "idDeputado": "8"},
                                                {"id": 2, "tipo": "PL", "numero": 2, "ano": 2026, "fase": 2, "ementa": "F", "idDeputado": None}],
                                  "idsDeputados": ["8"], "fonte": f"{SITE}/evento-legislativo/3048"},
            "atas|4346": {"id": "4346", "reuniao": 3048, "tipo": "atas", "titulo": "Ata", "data": "2026-10-28",
                          "arquivos": [{"nome": "Ata", "url": f"{comum.ATAS_SITE}/video/ata/abc"}], "fonte": f"{SITE}/evento-legislativo/3048"}},
        "lidas": {"3048": "2026-12-06"}, "falhas": {"3050": "2026-12-01"}},
    "normas_2026.json": {
        "coletadoEm": "2026-12-06", "fonte": f"{SITE}/projetos",
        "normas": {"PL-7-2025": {"tipo": "Projeto De Lei sancionado", "numero": 7, "ano": 2025, "data": "2026-05-01", "ementa": "Lei", "situacao": "Lei Sancionada",
                                 "idsDeputados": ["8"], "fonte": "https://doe/x", "idProcesso": 77}}},
    "normas_vistas.json": {
        "coletadoEm": "2026-12-06", "completaEm": "2026-12-01",
        "processos": {"77": {"visto": "2026-12-06", "arquivado": False, "norma": True}, "78": {"visto": "2026-12-01", "arquivado": True}}},
}


def gravar_antigo(dados):
    for nome, conteudo in ANTIGO.items():
        arquivo = dados / "estaduais" / "RN" / nome
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def ler(raiz, nome):
    return json.loads((raiz / "estaduais" / "RN" / nome).read_text(encoding="utf-8"))


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo)
    armazem = Armazem(tmp_path / "base")
    assert armazem.gravar("estaduais-rn", list(ponte.migrar(antigo))) > 0
    novo = tmp_path / "novo"
    ponte.exportar(tmp_path / "base", novo)
    for nome, conteudo in ANTIGO.items():
        assert ler(novo, nome) == conteudo, nome
    assert sorted(p.name for p in (novo / "estaduais" / "RN").iterdir()) == sorted(ANTIGO)


def test_migrar_grava_entidades_e_ids_estaveis(tmp_path):
    antigo = tmp_path / "dados"
    gravar_antigo(antigo)
    a, b = list(ponte.migrar(antigo)), list(ponte.migrar(antigo))
    assert [r.chave for r in a] == [r.chave for r in b]
    por_entidade = {}
    for r in a:
        por_entidade.setdefault(r.ENTIDADE, []).append(r)
    assert {e: len(v) for e, v in por_entidade.items()} == {
        "parlamentar": 2, "proposicao": 3, "tramitacao": 2, "coleta_arquivo": 8, "visto": 5, "presenca": 2, "presenca_sessao": 1, "falha": 2, "votacao": 2,
        "voto": 3, "materia_votada": 2, "contrato": 2, "sessao": 2, "norma": 1}
    primeira = next(r for r in por_entidade["proposicao"] if r.id_fonte == "PL-1-2026")
    assert [x.nome for x in primeira.autores] == ["Cristiane Dantas", "Outro Deputado"] and primeira.numero == "1"
    assert {r.id_fonte for r in por_entidade["contrato"]} == {"08493371000164-2-000001/2026", "08493371000164-1-000009/2026-000001"}
    assert {r.tipo for r in por_entidade["contrato"]} == {"contrato", "ata"} and all(r.fonte_id == comum.F_PNCP for r in por_entidade["contrato"])


def test_exportar_vazio_nao_cria_arquivos(tmp_path):
    ponte.exportar(tmp_path / "base", tmp_path / "novo")
    assert not (tmp_path / "novo").exists()


def test_legado_junta_o_modulo_do_rn():
    assert ponte in legado.modulos_legado() and ponte.ARQUIVOS[0] == "estaduais/RN/deputados.json"
