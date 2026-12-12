import pytest

from nucleo import regras_ministerios, regras_plano

CREDITO = "Abre crédito extraordinário, em favor {}, no valor de R$ 1.000,00, para o fim que especifica."


def test_tabelas_apontam_para_eixos_de_1_a_13_e_pastas_que_existem():
    eixos = {e for lista in [*regras_plano.TEMAS_EIXOS_2026.values(), *regras_plano.PASTAS_EIXOS_2026.values()] for e in lista}
    assert eixos <= set(range(1, 14))
    assert set(regras_plano.PASTAS_EIXOS_2026) <= set(regras_ministerios.PASTAS)


def test_eixos_dos_temas_junta_sem_repetir_e_ignora_tema_sem_eixo():
    assert regras_plano.eixos_dos_temas(["Educação", "Saúde", "Educação"]) == [4, 5]
    assert regras_plano.eixos_dos_temas(["Defesa e Segurança"]) == [3, 13]
    assert regras_plano.eixos_dos_temas(["Finanças Públicas e Orçamento"]) == []
    assert regras_plano.eixos_dos_temas(None) == []


@pytest.mark.parametrize("ementa,pastas", [
    (CREDITO.format("do Ministério da Saúde"), ["saude"]),
    (CREDITO.format("dos Ministérios da Previdência Social, da Saúde"), ["previdencia", "saude"]),
    (CREDITO.format("de Ministérios da Justiça e Segurança Pública; do Meio Ambiente e Mudança do Clima; da Defesa"), ["justica", "meio_ambiente", "defesa"]),
    (CREDITO.format("da Justiça Eleitoral, do Ministério do Trabalho e Emprego, e de Operações Oficiais de Crédito"), ["trabalho"]),
    (CREDITO.format("de Encargos Financeiros da União"), []),
    (CREDITO.format("de diversos órgãos do Poder Executivo federal"), []),
    ("Altera a Lei nº 1, para o Ministério da Saúde.", []),
])
def test_beneficiados_so_em_credito_com_ministerio(ementa, pastas):
    assert regras_plano.beneficiados(ementa) == pastas


def test_eixos_das_pastas_e_pasta_sem_eixo():
    assert regras_plano.eixos_das_pastas(["saude", "educacao"]) == [4, 5]
    assert regras_plano.eixos_das_pastas(["integracao"]) == []
