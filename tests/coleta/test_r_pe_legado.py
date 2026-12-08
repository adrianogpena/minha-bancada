import json

from coleta import legado
from coleta.estaduais.pe import comum, legado as legado_pe
from nucleo import ids as ids_
from nucleo.armazem import Armazem


def deputado(id_, nome, fonte=comum.DEPUTADOS_URL, **extra):
    return {"id": id_, "nome": nome, "nomeCivil": None, "foto": None, "email": None, "titular": True, "partido": "PL", "fonte": fonte, **extra}


def linha_contrato(**extra):
    base = {"ano": "2024.00", "cpfCnpj": "47006999000140", "numeroLicitacao": "12.00", "anoLicitacao": "2023.00",
            "vigenciaInicio": {"date": "2024-02-01 00:00:00.000000"}, "vigenciaFim": {"date": "2025-02-01 00:00:00.000000"},
            "contratada": "Empresa  X", "valor": "1000,50", "objeto": "Obj", "modalidade": "Pregão"}
    return {**base, **extra}


def antigos():
    verbas = comum.ordenar_verbas(
        comum.itens_verba({"docid": "10", "numero": "1", "tipo": "P", "total": "100"},
                          [{"rubrica": 3, "data": "15/01/2026", "cnpj": "47006999000140", "empresa": "Alysson", "valor": "100"},
                           {"rubrica": 3, "data": "15/01/2026", "cnpj": "47006999000140", "empresa": "Alysson", "valor": "100"}], "4508", 2026, 1, {3: "ASSESSORIA"})
        + comum.itens_verba({"docid": "11", "numero": "2", "tipo": "C", "total": "50"}, [], "4508", 2026, 2, {}))
    proposicoes = comum.parse_proposicoes(
        ("<projetos><projeto docid='1' numero='5' ano='2026' tipo='PL' subtipo='' ementa='ementa' dataPublicacao='02/01/2026'>"
         "<autores><autor nome='Abimael Santos' tipo='DEPUTADO'/></autores></projeto></projetos>").encode("utf-8"), "projetos")
    contratos = comum.contratos_por_ano([linha_contrato(), linha_contrato(numeroLicitacao=None, anoLicitacao=None)])[2024]
    return {
        "deputados.json": {"fonte": comum.PARLAMENTARES_URL, "host": None, "legislatura": "2023-2027",
                           "deputados": [deputado("4508", "Abimael Santos"), deputado("sem-cayo-albino", "Cayo Albino", fonte=comum.PARLAMENTARES_URL)]},
        "verbas_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.VERBA_PAGINA, "itens": verbas},
        "verbas_2025.json": {"coletadoEm": "2026-12-07", "fonte": comum.VERBA_PAGINA, "itens": []},
        "materias_2026.json": {"coletadoEm": "2026-12-07", "fonte": comum.PROPOSICOES_PAGINA, "materias": comum.materias(proposicoes, {"Abimael Santos": "4508"}, "projetos")},
        "gabinete.json": {"coletadoEm": "2026-12-07", "fonte": comum.SERVIDORES_PAGINA, "itens": [
            {"idDeputado": "4508", "nome": "Ana", "simbolo": "Analista", "vinculo": "Efetivo"},
            {"idDeputado": "4508", "nome": "Maria", "simbolo": "DAS-1", "vinculo": None}]},
        "orgao_2024.json": {"coletadoEm": "2026-12-07", "fonte": comum.CONTRATOS_PAGINA,
                            "itens": {ids_.gerar_id("ctr", f"{comum.FONTE_ID}_contrato", k): v for k, v in contratos.items()}},
    }


def gravar_antigos(dados, conteudo):
    pasta = dados / "estaduais" / "PE"
    pasta.mkdir(parents=True)
    for nome, c in conteudo.items():
        (pasta / nome).write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")


def test_ida_e_volta_refaz_os_arquivos_antigos(tmp_path):
    conteudo = antigos()
    gravar_antigos(tmp_path / "dados", conteudo)
    Armazem(tmp_path / "base").gravar(comum.CHAVE, list(legado_pe.migrar(tmp_path / "dados")))
    legado_pe.exportar(tmp_path / "base", tmp_path / "saida")
    saida = tmp_path / "saida" / "estaduais" / "PE"
    for nome, esperado in conteudo.items():
        assert json.loads((saida / nome).read_text(encoding="utf-8")) == esperado, nome
    assert sorted(p.name for p in saida.iterdir()) == sorted(conteudo)


def test_migrar_grava_entidades_e_ids(tmp_path):
    gravar_antigos(tmp_path / "dados", antigos())
    armazem = Armazem(tmp_path / "base")
    armazem.gravar(comum.CHAVE, list(legado_pe.migrar(tmp_path / "dados")))
    assert sorted(r["id_fonte"] for r in armazem.ler(comum.CHAVE, "parlamentar")) == ["4508", "sem-cayo-albino"]
    assert len(list(armazem.ler(comum.CHAVE, "despesa", 2026))) == 3
    assert len(list(armazem.ler(comum.CHAVE, "contrato", 2024))) == 2 and len(list(armazem.ler(comum.CHAVE, "servidor"))) == 2
    assert [r["id_fonte"] for r in armazem.ler(comum.CHAVE, "proposicao", 2026)] == ["projetos-1"]
    assert len(antigos()["orgao_2024.json"]["itens"]) == 2


def test_migrar_sem_arquivos_nao_grava_nada_e_exportar_base_vazia_nao_escreve(tmp_path):
    assert list(legado_pe.migrar(tmp_path / "dados")) == []
    legado_pe.exportar(tmp_path / "base", tmp_path / "saida")
    assert not (tmp_path / "saida").exists()


def test_o_legado_descobre_o_modulo_e_os_globs_cobrem_os_arquivos(tmp_path):
    assert legado_pe.__name__ in {m.__name__ for m in legado.modulos_legado()}
    gravar_antigos(tmp_path / "dados", antigos())
    cobertos = {p.relative_to(tmp_path / "dados").as_posix() for g in legado_pe.ARQUIVOS for p in (tmp_path / "dados").glob(g)}
    assert cobertos == {f"estaduais/PE/{nome}" for nome in antigos()}
