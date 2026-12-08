import json

from gerar import saude
from nucleo.armazem import Armazem
from nucleo.esquemas.fontes import Coletor, Fonte


def test_saude_junta_registro_e_estado(tmp_path):
    registro = {
        "estaduais-mg": Coletor(chave="estaduais-mg", coletor="coleta.estaduais.mg", uf="MG", grupo="estaduais", brasil=True, fontes=[
            Fonte(id="estaduais-mg.site", nome="site", host="www.almg.gov.br", tipo="HTML", situacao="instavel",
                  endpoints=["http://www.almg.gov.br/transparencia/"])]),
        "outros": Coletor(chave="outros", grupo="outros", fontes=[Fonte(id="outros.a", nome="a", host="exemplo.gov.br", tipo="REST")]),
    }
    Armazem(tmp_path / "base").salvar_estado("estaduais-mg", {
        "ultima_leitura": "2026-12-01", "duracao_s": 12.5, "registros": {"despesas": 3}, "avisos": ["aviso"],
        "etapas_falhas": ["verbas"], "completaEm": "2026-11-30",
    })

    saude.gerar(tmp_path / "base", registro, tmp_path / "dados")

    mg, outros = json.loads((tmp_path / "dados" / "saude.json").read_text(encoding="utf-8"))["coletores"]
    assert mg == {
        "chave": "estaduais-mg", "uf": "MG", "grupo": "estaduais", "brasil": True, "frequencia": "diaria", "coletor": True,
        "ultima_leitura": "2026-12-01", "duracao_s": 12.5, "registros": {"despesas": 3}, "avisos": ["aviso"], "etapas_falhas": ["verbas"],
        "fontes": [{"id": "estaduais-mg.site", "host": "www.almg.gov.br", "tipo": "HTML", "situacao": "instavel",
                    "link": "http://www.almg.gov.br/"}],
    }
    assert (outros["coletor"], outros["ultima_leitura"], outros["registros"], outros["etapas_falhas"]) == (False, None, {}, [])
    assert outros["fontes"][0]["link"] == "https://exemplo.gov.br/"
