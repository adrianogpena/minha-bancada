"""
Pastas do Executivo federal: de que ministério fala um texto (ementa de requerimento, cargo da lista do Planalto).

Sem internet e sem ligar nomes a pessoas (isso fica em `nucleo_identidades.py`). Cada pasta tem uma chave estável (`PASTAS`),
a mesma para o cargo do Planalto e para as formas que aparecem nas ementas ("Ministro da Saúde", "Ministra dos Povos
Indígenas", "Ministro-Chefe da Casa Civil"). Pasta extinta ou renomeada entra como chave nova; a chave é o que os
requerimentos e os ministros guardam, o nome exibido vem de `PASTAS`.
"""

import re

from nucleo.normalizar import sem_acento

# chave: (nome exibido, expressão sobre o texto sem acento e em minúsculas)
PASTAS = {
    "casa_civil": ("Casa Civil", r"casa civil"),
    "secretaria_geral": ("Secretaria-Geral da Presidência", r"secretaria[- ]geral da presid"),
    "relacoes_institucionais": ("Relações Institucionais", r"relacoes institucionais"),
    "comunicacao_social": ("Secretaria de Comunicação Social", r"comunicacao social|\bsecom\b|secretaria de comunicacao"),
    "gsi": ("Gabinete de Segurança Institucional", r"gabinete de seguranca institucional|\bgsi\b"),
    "agu": ("Advocacia-Geral da União", r"advocacia[- ]geral|advogado[- ]geral"),
    "cgu": ("Controladoria-Geral da União", r"controladoria[- ]geral|\bcgu\b"),
    "mda": ("Desenvolvimento Agrário e Agricultura Familiar", r"desenvolvimento agrario|\bmda\b"),
    "agricultura": ("Agricultura e Pecuária", r"agricultura(?! familiar)|\bmapa\b"),
    "cidades": ("Cidades", r"\bcidades\b"),
    "ciencia": ("Ciência, Tecnologia e Inovação", r"\bciencia\b"),
    "comunicacoes": ("Comunicações", r"\bcomunicacoes\b"),
    "cultura": ("Cultura", r"\bcultura\b"),
    "defesa": ("Defesa", r"\bdefesa\b"),
    "desenvolvimento_social": ("Desenvolvimento e Assistência Social, Família e Combate à Fome", r"assistencia social|desenvolvimento social"),
    "mdic": ("Desenvolvimento, Indústria, Comércio e Serviços", r"desenvolvimento,? industria|desenvolvimento,? (?:e )?comercio|\bmdic\b"),
    "direitos_humanos": ("Direitos Humanos e da Cidadania", r"direitos humanos"),
    "educacao": ("Educação", r"\beducacao\b"),
    "empreendedorismo": ("Empreendedorismo, Microempresa e Empresa de Pequeno Porte", r"empreendedorismo|microempresa"),
    "esporte": ("Esporte", r"\besportes?\b"),
    "fazenda": ("Fazenda", r"\bfazenda\b"),
    "gestao": ("Gestão e Inovação em Serviços Públicos", r"gestao e (?:da )?inovacao|\bgestao\b"),
    "igualdade_racial": ("Igualdade Racial", r"igualdade racial"),
    "integracao": ("Integração e Desenvolvimento Regional", r"integracao"),
    "justica": ("Justiça e Segurança Pública", r"\bjustica\b"),
    "meio_ambiente": ("Meio Ambiente e Mudança do Clima", r"meio ambiente"),
    "minas_energia": ("Minas e Energia", r"minas e energia|\benergia\b"),
    "mulheres": ("Mulheres", r"\bmulher(?:es)?\b"),
    "pesca": ("Pesca e Aquicultura", r"\bpesca\b"),
    "planejamento": ("Planejamento e Orçamento", r"planejamento"),
    "portos": ("Portos e Aeroportos", r"portos"),
    "povos_indigenas": ("Povos Indígenas", r"povos indigenas"),
    "previdencia": ("Previdência Social", r"previdencia"),
    "relacoes_exteriores": ("Relações Exteriores", r"relacoes exteriores|itamaraty"),
    "saude": ("Saúde", r"\bsaude\b"),
    "trabalho": ("Trabalho e Emprego", r"\btrabalho\b"),
    "transportes": ("Transportes", r"\btransportes?\b"),
    "turismo": ("Turismo", r"\bturismo\b"),
}
# Código do órgão superior no orçamento federal (SIAFI), que o Portal da Transparência usa em /despesas/por-orgao. Conferido em 2026-11-28 pelo
# nome devolvido pela API. Fora da tabela: as pastas da Presidência (Casa Civil, Secretaria-Geral, Relações Institucionais, Secom e GSI),
# que o orçamento junta no órgão 20101, sem separar cada uma.
ORGAO_SUPERIOR = {
    "agricultura": "22000", "ciencia": "24000", "fazenda": "25000", "educacao": "26000", "mdic": "28000", "justica": "30000",
    "minas_energia": "32000", "previdencia": "33000", "relacoes_exteriores": "35000", "saude": "36000", "cgu": "37000",
    "transportes": "39000", "trabalho": "40000", "comunicacoes": "41000", "cultura": "42000", "meio_ambiente": "44000",
    "gestao": "46000", "planejamento": "47000", "mda": "49000", "esporte": "51000", "defesa": "52000", "integracao": "53000",
    "turismo": "54000", "desenvolvimento_social": "55000", "cidades": "56000", "pesca": "58000", "agu": "63000", "mulheres": "65000",
    "igualdade_racial": "67000", "portos": "68000", "empreendedorismo": "69000", "direitos_humanos": "81000", "povos_indigenas": "84000",
}
# Nota sob o orçamento de uma pasta cujo valor não é gasto de funcionamento do ministério. Medido em 2026-11-28 na API do Portal
# (/despesas/por-funcional-programatica, função 28, ano de 2025): Encargos especiais R$ 2,83 tri, dos quais refinanciamento da dívida
# pública federal interna R$ 1,36 tri e serviço da dívida interna R$ 0,58 tri, mais FPM e FPE.
ORCAMENTO_NOTA = {
    "fazenda": {"texto": "Na Fazenda, a maior parte do valor são os encargos especiais do orçamento federal, não o gasto de funcionamento do ministério: "
                         "refinanciamento e serviço da dívida pública federal e transferências constitucionais a estados e municípios (FPE e FPM). "
                         "Em 2025, toda a função Encargos especiais somou R$ 2,83 tri, com R$ 1,36 tri de refinanciamento e R$ 0,58 tri de serviço da dívida interna.",
                "rotulo": "Despesa por função (Portal da Transparência)", "url": "https://portaldatransparencia.gov.br/despesas/funcao"},
}
_PADROES = {k: re.compile(v[1]) for k, v in PASTAS.items()}
_CITACAO = re.compile(r"minist(?:ro|ra)s?\b|ministerio\b")
_AUTONOMAS = ("agu", "cgu", "casa_civil")   # o chefe não leva "Ministro" no nome: vale a menção em qualquer ponto do texto
_FIM_JANELA = re.compile(r"[;.(]| a respeito| sobre | quanto | acerca| referente| relativ| solicit| informac| detalhad| o qual| que | para |"
                         r" ouvid| tendo | com base| por intermedio")


def pastas_do_texto(texto: str | None) -> list[str]:
    """Chaves das pastas citadas depois de "Ministro(a)", na ordem em que aparecem; [] se nenhuma. A janela vai até o
    fim da expressão do cargo (um ponto, "a respeito", "sobre"...), não até a vírgula: "Desenvolvimento, Indústria"."""
    t = sem_acento(texto or "").lower()
    achadas: dict[str, int] = {}
    for m in _CITACAO.finditer(t):
        janela = _FIM_JANELA.split(t[m.end():m.end() + 110], 1)[0]
        for chave, padrao in _PADROES.items():
            p = padrao.search(janela)
            if p and chave not in achadas:
                achadas[chave] = m.end() + p.start()
    for chave in _AUTONOMAS:
        p = _PADROES[chave].search(t)
        if p and chave not in achadas:
            achadas[chave] = p.start()
    return sorted(achadas, key=achadas.get)


def pasta_do_cargo(cargo: str | None) -> str | None:
    """Pasta de um cargo da lista do Planalto ("Ministro de Estado da Saúde", "Advocacia-Geral da União")."""
    t = sem_acento(cargo or "").lower()
    achadas = {c: p.search(t).start() for c, p in _PADROES.items() if p.search(t)}
    if not achadas:
        return None
    return min(achadas, key=achadas.get)


# Nome do órgão na agenda dos ministros (e-Agendas, CGU; `Órgão/Entidade`, texto sem código), sem acento e em minúsculas -> pasta.
# Conferido em 2026-12-01 nos órgãos das linhas de ministro de 2023 em diante. Órgão fora da tabela (a Secretaria Extraordinária para a
# reconstrução do Rio Grande do Sul, a Secretaria de Governo e as pastas de 2022) não liga.
ORGAOS_AGENDA = {
    "casa civil da presidencia da republica": "casa_civil",
    "secretaria-geral da presidencia da republica": "secretaria_geral",
    "secretaria de relacoes institucionais da presidencia da republica": "relacoes_institucionais",
    "secretaria de comunicacao social da presidencia da republica": "comunicacao_social",
    "gabinete de seguranca institucional da presidencia da republica": "gsi",
    "controladoria-geral da uniao": "cgu",
    "ministerio da agricultura e pecuaria": "agricultura",
    "ministerio da ciencia, tecnologia e inovacao": "ciencia",
    "ministerio da cultura": "cultura",
    "ministerio da defesa": "defesa",
    "ministerio da educacao": "educacao",
    "ministerio da fazenda": "fazenda",
    "ministerio da gestao e da inovacao em servicos publicos": "gestao",
    "ministerio da igualdade racial": "igualdade_racial",
    "ministerio da integracao e do desenvolvimento regional": "integracao",
    "ministerio da justica e seguranca publica": "justica",
    "ministerio da pesca e aquicultura": "pesca",
    "ministerio da previdencia social": "previdencia",
    "ministerio da saude": "saude",
    "ministerio das cidades": "cidades",
    "ministerio das comunicacoes": "comunicacoes",
    "ministerio das mulheres": "mulheres",
    "ministerio das relacoes exteriores": "relacoes_exteriores",
    "ministerio de minas e energia": "minas_energia",
    "ministerio de portos e aeroportos": "portos",
    "ministerio do desenvolvimento agrario e agricultura familiar": "mda",
    "ministerio do desenvolvimento e assistencia social, familia e combate a fome": "desenvolvimento_social",
    "ministerio do desenvolvimento, industria, comercio e servicos": "mdic",
    "ministerio do empreendedorismo, da microempresa e da empresa de pequeno porte": "empreendedorismo",
    "ministerio do esporte": "esporte",
    "ministerio do meio ambiente": "meio_ambiente",
    "ministerio do planejamento e orcamento": "planejamento",
    "ministerio do trabalho e emprego": "trabalho",
    "ministerio do turismo": "turismo",
    "ministerio dos direitos humanos e da cidadania": "direitos_humanos",
    "ministerio dos povos indigenas": "povos_indigenas",
    "ministerio dos transportes": "transportes",
}


def pasta_do_orgao(orgao: str | None) -> str | None:
    """Pasta de um `Órgão/Entidade` da agenda dos ministros, pela tabela `ORGAOS_AGENDA` (igualdade do nome, não busca no texto)."""
    return ORGAOS_AGENDA.get(sem_acento(orgao or ""))
