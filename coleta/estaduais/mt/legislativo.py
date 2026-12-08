"""Deputados da Assembleia de Mato Grosso (ALMT), fora do SAPL.

Porte da parte de deputados de `scripts/coletar_estadual_mt.py`. Fonte: a API JSON do Portal da Transparência da ALMT (Elotech), lida pelo adaptador
`coleta.adaptadores.eloweb`: /servidores?cargo=DEPUTADO, cargo "DEPUTADO ESTADUAL" e situação ATIVO (nome civil e matrícula). Nome parlamentar,
partido e e-mail vêm dos eleitos de 2022 do TSE (`coletor.deputados_do_tse`) quando o nome civil casa, senão do nome do gabinete.
Não acessado: https://www.al.mt.gov.br (projetos, votações, presença, ficha) não respondeu (timeout) em duas tentativas.

Etapa `deputados`: relê a lista inteira e troca a anterior.
"""

import re

from coleta.adaptadores import eloweb
from coleta.estaduais.mt import comum
from coleta.estaduais.mt.comum import UF, titulo
from nucleo import normalizar

LOTACAO_DEPUTADO = re.compile(r"^\s*GAB(INETE)?\.?\s+DEP", re.I)


def nome_do_gabinete(lotacao: str) -> str | None:
    """"GAB DEP FABIO TARDIN "FABINHO"" -> "Fabio Tardin Fabinho"; lotação sem nome de gabinete (ex.: "WILSON SANTOS") vale como está."""
    n = re.sub(r"^(GAB(INETE)?\s+)?(DEP(UTAD[OA])?\.?\s+)?", "", (lotacao or "").upper().replace('"', "")).strip()
    return titulo(n) if n else None


def deputados_ativos(servidores: list[dict]) -> list[dict]:
    """Servidores com cargo "DEPUTADO ESTADUAL" e situação ATIVO, um por matrícula."""
    achados = {}
    for s in servidores:
        if (s.get("descricaoCargo") or "").upper() == "DEPUTADO ESTADUAL" and (s.get("situacao") or "").upper() == "ATIVO":
            achados[s["matricula"]] = s
    return list(achados.values())


def montar_deputados(servidores: list[dict], eleitos: list[dict]) -> list[dict]:
    """`deputados.json` antigo. `eleitos`: os do TSE no formato de `coletor.deputados_do_tse` (id = sequencial). A comparação de nomes é do núcleo;
    `registrar=False` a deixa fora de `ligacoes.json`, que só aponta para deputados da Assembleia."""
    from nucleo import identidades   # aqui dentro: o módulo é carregado só quando o coletor liga nomes

    ligados = identidades.ligar_nomes([s["nome"] for s in servidores], eleitos, UF, registrar=False)
    por_id = {str(e["id"]): e for e in eleitos}
    lista = []
    for s in servidores:
        e = por_id.get(str(ligados.get(s["nome"])))
        nome = e["nome"] if e else (nome_do_gabinete(s.get("descricaoLotacao")) or titulo(s["nome"]))
        lista.append({"id": str(s["matricula"]), "nome": nome, "nomeCivil": titulo(s["nome"]), "foto": None, "email": comum.email(e.get("email")) if e else None,
                      "titular": True, "partido": comum.sigla_partido(e.get("partido")) if e else None, "fonte": e["fonte"] if e else comum.SERVIDORES_PAGINA})
    return sorted(lista, key=lambda d: normalizar.sem_acento(d["nome"]))


def deputados(c) -> None:
    servidores = deputados_ativos(eloweb.servidores(c, c.hoje.year, cargo="DEPUTADO"))
    if not servidores:
        c.avisar("MT: nenhum deputado ativo na API do portal")
        return
    lista = montar_deputados(servidores, c.deputados_do_tse(UF))
    c.substituir("parlamentar", None, [comum.parlamentar(d, n) for n, d in enumerate(lista)])
    print(f"MT: {len(lista)} deputados")


def etapas(c) -> list:
    return [("deputados", lambda: deputados(c))]


# ---------------------------------------------------------------- contrato da API

def _buscar_servidores(ctx):
    from coleta.estaduais.mt import Coletor

    c = Coletor()
    ano = c.hoje.year
    r = eloweb.consulta(c, "/servidores", ano, entidade=1, exercicio=ano, cargo="DEPUTADO", size=eloweb.PAGINA)
    return {"content": deputados_ativos(r["content"])[:2], "totalElements": r["totalElements"]}


def conferir_servidores(registro):
    falhas = []
    if not registro["content"]:
        falhas.append("nenhum deputado ativo em /servidores?cargo=DEPUTADO")
    for s in registro["content"]:
        falhas += comum.campos_vazios(s, ("matricula", "nome", "descricaoCargo", "descricaoLotacao", "situacao"), "servidor")
    return falhas, []


CONTRATOS_LEGISLATIVO = [
    {"nome": "estadual_mt_servidores", "fonte": comum.SERVIDORES_PAGINA, "buscar": _buscar_servidores, "html": conferir_servidores},
]
