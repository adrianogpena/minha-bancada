import json
from datetime import date

from coleta import legado
from coleta.estaduais import mt
from coleta.estaduais.mt import comum, gastos, legado_gastos, legado_legislativo
from nucleo import ids
from nucleo.armazem import Armazem

DEPUTADOS = [
    {"id": "100176", "nome": "Beto Dois A Um", "nomeCivil": "Alberto Machado", "foto": None, "email": "beto@x.com", "titular": True, "partido": "PL",
     "fonte": "https://tse/MT/1"},
    {"id": "100213", "nome": "Chico Guarnieri", "nomeCivil": "Francisco Guarnieri de Lima", "foto": None, "email": None, "titular": True, "partido": None,
     "fonte": comum.SERVIDORES_PAGINA},
]

FOLHA = {"idDeputado": "100176", "mes": 1, "bruto": 100.0, "liquido": 80.0, "componentes": {"salarioBase": 80.0, "outrosProventos": 20.0, "descontos": 20.0},
         "folha": "Folha Normal", "fonte": comum.SERVIDORES_PAGINA}
FOLHA_VAZIA = {"idDeputado": "100213", "mes": 2, "bruto": None, "liquido": None, "componentes": {"salarioBase": None, "outrosProventos": None, "descontos": None},
               "folha": None, "fonte": comum.SERVIDORES_PAGINA}

DIARIA = {"idDeputado": "100176", "data": "2026-02-01", "dataFim": "2026-02-02", "destino": "BRASILIA / DF", "motivo": "REUNIAO", "valor": 500.0, "passagem": 0.0,
          "quantidade": 2.0, "anulado": 0.0, "situacao": "Não cancelado", "empenho": "1/2026", "fonte": comum.DIARIAS_PAGINA}
DIARIA_VAZIA = {"idDeputado": "100213", "data": None, "dataFim": None, "destino": None, "motivo": None, "valor": None, "passagem": None, "quantidade": None,
                "anulado": None, "situacao": None, "empenho": None, "fonte": comum.DIARIAS_PAGINA}


def servidor(matricula, nome, simbolo, dep="100176"):
    return {"id": ids.gerar_id("srv", comum.FONTE_ID, matricula), "idDeputado": dep, "matricula": matricula, "nome": nome, "cargo": "ASSESSOR PARLAMENTAR", "simbolo": simbolo}


def contrato(tipo, id_fonte, **campos):
    item = {"tipo": tipo, "idFonte": id_fonte, "numero": "5/2026", "fornecedor": "Empresa Alfa Ltda", "nomeChave": "EMPRESA ALFA", "cnpj": "11222333000181", "objeto": "Objeto",
            "inicio": "2026-01-01", "fim": "2026-12-31", "valor": 10.0, "arquivos": [], "fonte": comum.CONTRATOS_PAGINA, "modalidade": None, "numeroModalidade": None,
            "situacao": None, "valorAditivo": None, "protocolo": None, "diretoria": None, **campos}
    return ids.gerar_id("ctr", f"{comum.FONTE_ID}_{tipo}", id_fonte), item


ARQUIVO = {"url": "https://almt.eloweb.net/portaltransparencia-api/api/files/arquivo/9?entidade=1&exercicio=2026", "nome": "ata.pdf", "data": None}

ANTIGOS = {
    "deputados.json": {"fonte": comum.SERVIDORES_PAGINA, "host": None, "legislatura": "2023-2027", "deputados": DEPUTADOS},
    "remuneracao_2026.json": {"coletadoEm": "2026-11-02", "fonte": comum.SERVIDORES_PAGINA, "itens": [FOLHA, dict(FOLHA), FOLHA_VAZIA, {**FOLHA, "mes": 2}]},
    "remuneracao_2025.json": {"coletadoEm": "2026-03-02", "fonte": comum.SERVIDORES_PAGINA, "itens": []},
    "diarias_2026.json": {"coletadoEm": "2026-11-02", "fonte": comum.DIARIAS_PAGINA, "itens": [DIARIA, dict(DIARIA), DIARIA_VAZIA, {**DIARIA, "valor": 10.0, "empenho": "2/2026"}]},
    "diarias_2025.json": {"coletadoEm": "2026-03-02", "fonte": comum.DIARIAS_PAGINA, "itens": []},
    "gabinete.json": {"coletadoEm": "2026-11-02", "fonte": comum.SERVIDORES_PAGINA, "itens": [
        servidor(50071, "Carlos Eduardo Lima", None), servidor(50063, "Abiqueila Pires França", "AP-2"), servidor(50090, "Maria Souza", "AP-1", dep="100213")]},
    "orgao_2026.json": {"coletadoEm": "2026-11-02", "completaEm": "2026-11-02", "atualizacao": "2026-10-29T16:23:58", "fonte": comum.CONTRATOS_PAGINA, "itens": dict([
        contrato("contrato", "2026|5", modalidade="Dispensa", numeroModalidade="3/2026", situacao="Vigente", valorAditivo=0.0),
        contrato("ata_registro", "2026|5", arquivos=[ARQUIVO], valor=None, cnpj=None),
        contrato("contrato", "2026|6", numero=None, objeto=None, inicio=None, fim=None, fornecedor="Outra", nomeChave="OUTRA")])},
    "orgao_2025.json": {"coletadoEm": "2026-03-02", "completaEm": None, "atualizacao": None, "fonte": comum.CONTRATOS_PAGINA, "itens": {}},
    "regras_ressarcimento.json": {"url": f"{comum.PORTAL}x", "ano": 2023, "titulo": "Resolução 1", "fonte": comum.PUBLICACOES_PAGINA, "documentos": [
        {"titulo": "Resolução 1", "url": f"{comum.PORTAL}x", "ano": 2023, "atualizadoEm": "2023-03-01"}, {"titulo": "Tabela", "url": f"{comum.PORTAL}y", "ano": None, "atualizadoEm": None}]},
}


def gravar_antigos(dados):
    pasta = dados / "estaduais" / "MT"
    pasta.mkdir(parents=True)
    for nome, conteudo in ANTIGOS.items():
        (pasta / nome).write_text(json.dumps(conteudo, ensure_ascii=False), encoding="utf-8")


def migrar_tudo(tmp_path):
    gravar_antigos(tmp_path / "dados")
    armazem = Armazem(tmp_path / "base")
    for modulo in (legado_legislativo, legado_gastos):
        armazem.gravar(comum.CHAVE, modulo.migrar(tmp_path / "dados"))
    return armazem


def test_ida_e_volta(tmp_path):
    armazem = migrar_tudo(tmp_path)
    for modulo in (legado_legislativo, legado_gastos):
        modulo.exportar(tmp_path / "base", tmp_path / "saida")
    for nome, esperado in ANTIGOS.items():
        assert json.loads((tmp_path / "saida" / "estaduais" / "MT" / nome).read_text(encoding="utf-8")) == esperado, nome
    despesas = list(armazem.ler(comum.CHAVE, "despesa", 2026))
    assert len(despesas) == 8 and len({d["id_fonte"] for d in despesas}) == 8
    assert {d["tipo"] for d in despesas} == {"remuneracao", "diaria"} and all(d["ano"] == 2026 for d in despesas)
    assert {c["tipo"] for c in armazem.ler(comum.CHAVE, "contrato", 2026)} == {"contrato", "ata"}
    assert len(list(armazem.ler(comum.CHAVE, "contrato", 2026))) == 3
    assert [s["matricula"] for s in armazem.ler(comum.CHAVE, "servidor")] == ["50063", "50071", "50090"]


def test_matricula_em_texto_volta_como_texto(tmp_path):
    antigos = {"gabinete.json": {"coletadoEm": "2026-11-02", "fonte": comum.SERVIDORES_PAGINA, "itens": [servidor("0000042580", "Ana", "AP-1")]}}
    pasta = tmp_path / "dados" / "estaduais" / "MT"
    pasta.mkdir(parents=True)
    (pasta / "gabinete.json").write_text(json.dumps(antigos["gabinete.json"], ensure_ascii=False), encoding="utf-8")
    Armazem(tmp_path / "base").gravar(comum.CHAVE, legado_gastos.migrar(tmp_path / "dados"))
    legado_gastos.exportar(tmp_path / "base", tmp_path / "saida")
    assert json.loads((tmp_path / "saida" / "estaduais" / "MT" / "gabinete.json").read_text(encoding="utf-8")) == antigos["gabinete.json"]


def test_recoletar_depois_de_migrar_nao_duplica(tmp_path):
    armazem = migrar_tudo(tmp_path)
    c = mt.Coletor(base=tmp_path / "base", hoje=date(2026, 11, 2), registro={})
    c.gravar(comum.diarias([DIARIA, dict(DIARIA), DIARIA_VAZIA, {**DIARIA, "valor": 10.0, "empenho": "2/2026"}], 2026))
    c.gravar(comum.remuneracoes([FOLHA, dict(FOLHA), FOLHA_VAZIA, {**FOLHA, "mes": 2}], 2026))
    assert len(list(armazem.ler(comum.CHAVE, "despesa", 2026))) == 8
    c.gravar([comum.contrato(i, 2026) for i in ANTIGOS["orgao_2026.json"]["itens"].values()])
    assert len(list(armazem.ler(comum.CHAVE, "contrato", 2026))) == 3


def test_coleta_gera_os_mesmos_ids_do_antigo(tmp_path):
    reg = [{"contrato": 5, "nome": "EMPRESA ALFA", "cnpjCpf": "11222333000181", "valorContratado": 10.0, "tipoAto": 1}]
    (item,) = gastos.itens_contratos(reg, 2026)
    r = comum.contrato(item, 2026).model_dump(mode="json", exclude_none=True)
    assert comum.item_contrato(r)[0] == ids.gerar_id("ctr", "almt_mt_contrato", "2026|5")


def test_modulos_do_registro_aparecem_em_legado():
    modulos = {m.__name__ for m in legado.modulos_legado()}
    assert {legado_legislativo.__name__, legado_gastos.__name__} <= modulos
    assert legado_legislativo.ARQUIVOS and legado_gastos.ARQUIVOS
