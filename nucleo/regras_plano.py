"""Relação entre um ato do Executivo e os eixos do plano de governo, só por dados oficiais (nunca por leitura do texto do plano).

Grau 1: o tema oficial da proposição na Câmara (`TEMAS_EIXOS`). Grau 2: o ministério ou órgão beneficiado, nos créditos extraordinários
("Abre crédito extraordinário, em favor do Ministério da Saúde"): `PASTAS_EIXOS`. Os dois são tabelas fixas, escritas à mão para o plano de
2026 (13 eixos, numerados como no sumário do PDF). Elas dizem "este tema trata do assunto deste eixo", e não se o ato cumpre ou contraria o plano.
Tema ou órgão fora da tabela não liga a eixo nenhum. Para outro plano, outra tabela: os números dos eixos mudam de plano para plano.
"""

import re

from nucleo import regras_ministerios
from nucleo.normalizar import sem_acento

# tema oficial da Câmara (o texto exato que a API devolve) -> números dos eixos do plano de 2026
TEMAS_EIXOS_2026 = {
    "Administração Pública": [1],
    "Política, Partidos e Eleições": [1],
    "Processo Legislativo e Atuação Parlamentar": [1],
    "Direitos Humanos e Minorias": [2],
    "Previdência e Assistência Social": [2, 12],
    "Defesa e Segurança": [3, 13],
    "Direito Penal e Processual Penal": [3],
    "Educação": [4],
    "Saúde": [5],
    "Arte, Cultura e Religião": [6],
    "Esporte e Lazer": [6],
    "Cidades e Desenvolvimento Urbano": [7],
    "Viação, Transporte e Mobilidade": [7, 8],
    "Economia": [8],
    "Indústria, Comércio e Serviços": [8],
    "Ciência, Tecnologia e Inovação": [8],
    "Comunicações": [8],
    "Turismo": [8],
    "Agricultura, Pecuária, Pesca e Extrativismo": [9],
    "Estrutura Fundiária": [9],
    "Energia, Recursos Hídricos e Minerais": [10],
    "Meio Ambiente e Desenvolvimento Sustentável": [11],
    "Trabalho e Emprego": [12],
    "Relações Internacionais e Comércio Exterior": [13],
}
# Sem eixo: Finanças Públicas e Orçamento, Direito Civil e Processual Civil, Direito e Justiça, Direito e Defesa do Consumidor,
# Homenagens e Datas Comemorativas.

# pasta de `regras_ministerios.PASTAS` -> eixos do plano de 2026. Pasta fora da tabela (Casa Civil, Integração, Planejamento...) aparece
# como beneficiada, sem eixo.
PASTAS_EIXOS_2026 = {
    "gestao": [1], "desenvolvimento_social": [2], "direitos_humanos": [2], "igualdade_racial": [2], "mulheres": [2], "povos_indigenas": [2],
    "previdencia": [2], "justica": [3], "educacao": [4], "saude": [5], "cultura": [6], "esporte": [6], "cidades": [7], "transportes": [7],
    "portos": [7], "mdic": [8], "fazenda": [8], "ciencia": [8], "comunicacoes": [8], "empreendedorismo": [8], "turismo": [8],
    "agricultura": [9], "mda": [9], "pesca": [9], "minas_energia": [10], "meio_ambiente": [11], "trabalho": [12],
    "relacoes_exteriores": [13], "defesa": [3, 13],
}

_FAVOR = re.compile(r"em favor d(?:e|[oa]s?)\s+(.+?)(?:,?\s+no valor|,?\s+para o[s]? fim|\.|$)", re.I | re.S)
_NAO_PASTA = re.compile(r"justica (?:eleitoral|federal|do trabalho)")


def eixos_dos_temas(temas: list[str] | None, tabela: dict[str, list[int]] = TEMAS_EIXOS_2026) -> list[int]:
    """Eixos ligados aos temas oficiais, sem repetir, em ordem crescente."""
    return sorted({e for t in temas or [] for e in tabela.get(t, [])})


def beneficiados(ementa: str | None) -> list[str]:
    """Chaves das pastas que um crédito extraordinário beneficia ("em favor dos Ministérios da Saúde e da Educação"). Só vale quando a
    ementa abre crédito e cita ministério; "Justiça Eleitoral", "Encargos Financeiros" e afins não são pasta."""
    if not re.search(r"abre\s+cr[eé]dito", ementa or "", re.I):
        return []
    achado = _FAVOR.search(ementa or "")
    if not achado:
        return []
    trecho = sem_acento(achado.group(1)).lower()
    if "ministeri" not in trecho:
        return []
    trecho = _NAO_PASTA.sub("", trecho)
    ordem = {k: m.start() for k, p in regras_ministerios._PADROES.items() if (m := p.search(trecho))}
    return sorted(ordem, key=ordem.get)


def eixos_das_pastas(pastas: list[str], tabela: dict[str, list[int]] = PASTAS_EIXOS_2026) -> list[int]:
    return sorted({e for p in pastas for e in tabela.get(p, [])})
