from gerar import tipos


def test_tipos_d_ts_commitado_bate_com_os_esquemas():
    assert tipos.SAIDA.read_text(encoding="utf-8") == tipos.gerar(), "rode `python -m gerar.tipos` e faça commit de site/assets/tipos.d.ts"


def test_campos_opcionais_levam_interrogacao():
    texto = tipos.gerar()
    assert "export interface Pessoa {\n  id: string;\n  nome: string;\n  nascimento?: string | null;" in texto
    assert "  autores?: Autor[];" in texto
