"""Migra a tabela do ENDPOINTS.md para fontes/<chave>.yaml (um arquivo por coletor).

Uso: python scripts/migrar_registro.py   (rodar uma vez; o g63 apaga este script)
"""
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

import yaml

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "scripts"))

from nucleo.esquemas.fontes import Coletor, Fonte  # noqa: E402

UFS_ESTADUAIS = "ba ce df es go mg ms mt pa pe pr rj rn rr rs sc se sp".split()
UFS_BRASIL = {"ba", "es", "go", "mt", "rr", "rs", "se"}

# script -> (chave, módulo, grupo)
SCRIPTS: dict[str, tuple[str, str, str]] = {
    "coletar_congresso": ("camara-deputados", "coleta.camara.deputados", "camara"),
    "coletar_legislaturas": ("senado", "coleta.senado", "senado"),
    "coletar_tse_eleitos": ("tse-eleitos", "coleta.tse.eleitos", "tse"),
    "coletar_tse_titulos": ("tse-eleitos", "coleta.tse.eleitos", "tse"),
    "baixar_tse": ("tse-eleitos", "coleta.tse.eleitos", "tse"),
    "coletar_receita": ("receita", "coleta.federal.receita", "tse"),
    "coletar_prefeituras": ("prefeituras", "coleta.municipal.prefeituras", "prefeituras"),
    "coletar_prefeitura_sp": ("prefeituras", "coleta.municipal.prefeituras", "prefeituras"),
    "coletar_prefeitura_ba": ("prefeituras", "coleta.municipal.prefeituras", "prefeituras"),
    "coletar_prefeitura_go": ("prefeituras", "coleta.municipal.prefeituras", "prefeituras"),
    "coletar_vereadores": ("vereadores", "coleta.municipal.vereadores", "vereadores"),
    "coletar_vereadores_sapl": ("vereadores-sapl", "coleta.municipal.vereadores_sapl", "vereadores"),
    "sapl": ("estaduais-sapl", "coleta.estaduais.sapl", "estaduais"),
    "coletar_estaduais": ("estaduais-sapl", "coleta.estaduais.sapl", "estaduais"),
}
for _n in "coligacoes partidos eleitorado disputa secoes contas".split():
    SCRIPTS[f"coletar_tse_{_n}"] = ("tse-consultas", "coleta.tse.consultas", "tse")
for _n, _g in [("emendas", "emendas"), ("orcamento_ministerios", "ministros"), ("viagens_ministros", "ministros"),
               ("transferegov_especiais", "emendas"), ("tcu", "tcu"), ("siconfi", "siconfi"),
               ("siconfi_municipios", "siconfi"), ("obras", "obras"), ("leis", "leis")]:
    SCRIPTS[f"coletar_{_n}"] = (_n.replace("_", "-").replace("transferegov-especiais", "transferegov"), f"coleta.federal.{_n}", _g)
for _n in "ministros agendas executivo governadores tribunais relatorias".split():
    SCRIPTS[f"coletar_{_n}"] = (_n, f"coleta.executivo.{_n}", _n if _n in ("ministros", "governadores", "executivo") else "executivo")
for _u in UFS_ESTADUAIS:
    SCRIPTS[f"coletar_estadual_{_u}"] = (f"estaduais-{_u}", f"coleta.estaduais.{_u}", "estaduais")

CAMARA = {
    "camara-deputados": ("coleta.camara.deputados", "camara"),
    "camara-proposicoes": ("coleta.camara.proposicoes", "camara"),
    "senado": ("coleta.senado", "senado"),
}

# (conexoes, pausa) lidos das constantes dos coletores antigos
RITMO: dict[str, tuple[int, float]] = {
    "camara-deputados": (10, 0), "camara-proposicoes": (10, 0), "senado": (2, 0),
    "emendas": (2, 0.7), "orcamento-ministerios": (2, 0.7), "transferegov": (2, 0.3), "leis": (2, 0.5), "obras": (2, 0.3),
    "executivo": (6, 0), "ministros": (6, 0), "vereadores-sapl": (2, 0),
    "estaduais-ba": (2, 0), "estaduais-ce": (2, 0), "estaduais-rn": (2, 0), "estaduais-es": (3, 0),
    "estaduais-df": (2, 0.4), "estaduais-mg": (2, 1.0), "estaduais-ms": (2, 0.7), "estaduais-pa": (2, 1.0),
    "estaduais-pr": (2, 1.2), "estaduais-rj": (2, 2.0), "estaduais-se": (2, 1.0), "estaduais-sp": (2, 0.1),
}

# hosts de coleta_comum.HOSTS_SO_BRASIL por UF; os sem coletor próprio ficam em brasil-outros
HOSTS_BRASIL_UF = {
    "rs": ["ww4.al.rs.gov.br", "www.al.rs.gov.br"], "es": ["www.al.es.gov.br", "www3.al.es.gov.br"],
    "se": ["aleselegis.al.se.leg.br"], "go": ["alegodigital.al.go.leg.br", "portal.al.go.leg.br"],
    "mt": ["www.al.mt.gov.br"], "ba": ["albalegis.nopapercloud.com.br"], "rr": ["sapl.al.rr.leg.br"],
}


def hosts_so_brasil() -> frozenset:
    import coleta_comum
    return coleta_comum.HOSTS_SO_BRASIL


def classificar(nome: str, url: str, detalhe: str) -> str:
    host, caminho = urlparse(url).netloc.lower(), urlparse(url).path.lower()
    d = detalhe.lower()
    if "sapl" in host or "/api/parlamentar" in caminho or "/api/materia" in caminho:
        return "SAPL"
    if "pncp" in host:
        return "PNCP"
    if "/api/3/action" in caminho or "ckan" in host or "ckan" in nome:
        return "CKAN"
    if "suap" in host:
        return "SUAP"
    if "eloweb" in host or "eloweb" in caminho:
        return "eloweb"
    if "scriptcase" in caminho or "/sc/" in caminho or caminho.endswith(".php") and "sc_" in url:
        return "Scriptcase"
    if caminho.endswith(".zip") or "application/zip" in d:
        return "ZIP"
    if caminho.endswith(".csv") or "text/csv" in d:
        return "CSV"
    if caminho.endswith(".pdf") or "application/pdf" in d:
        return "PDF"
    if "json" in d or "xml" in d or "/api" in caminho or "dadosabertos" in caminho or "ws/" in caminho:
        return "REST"
    return "HTML"


def situacao(status: str, detalhe: str) -> str:
    if "❌" in status:
        return "bloqueada" if re.search(r"\b(403|401|bloque)", detalhe, re.I) else "instavel"
    return "ativa"


def escolher_coletor(nome: str, grupo: str, url: str, usado: str) -> str | None:
    """Chave do coletor da linha, ou None se nenhum script de coleta aparece em 'Usado em'."""
    scripts = re.findall(r"scripts/([a-z_0-9]+)\.py", usado)
    candidatos = [s for s in scripts if s in SCRIPTS]
    primeiro = next((s for s in candidatos if s.startswith("coletar")), None) or (candidatos[0] if candidatos else None)
    if primeiro is None:
        return None
    if primeiro == "coletar_congresso":
        host, caminho = urlparse(url).netloc, urlparse(url).path.lower()
        if "senado" in host:
            return "senado"
        if re.search(r"proposic|votac|tramit", caminho):
            return "camara-proposicoes"
        return "camara-deputados"
    return SCRIPTS[primeiro][0]


def info_coletor(chave: str) -> tuple[str, str]:
    if chave in CAMARA:
        return CAMARA[chave]
    for c, m, g in SCRIPTS.values():
        if c == chave:
            return m, g
    raise KeyError(chave)


def novo_coletor(chave: str) -> Coletor:
    modulo, grupo = info_coletor(chave)
    uf = chave.split("-")[1].upper() if chave.startswith("estaduais-") and chave != "estaduais-sapl" else None
    return Coletor(chave=chave, coletor=modulo, uf=uf, grupo=grupo,
                   frequencia="evento" if chave == "receita" else "diaria",
                   brasil=chave.startswith("estaduais-") and chave[10:] in UFS_BRASIL)


def main() -> None:
    texto = (RAIZ / "ENDPOINTS.md").read_text(encoding="utf-8")
    coletores: dict[str, Coletor] = {}
    for chave in list(CAMARA) + sorted({v[0] for v in SCRIPTS.values()}):
        if chave not in coletores:
            coletores[chave] = novo_coletor(chave)
    coletores["outros"] = Coletor(chave="outros", coletor="", grupo="outros")
    coletores["brasil-outros"] = Coletor(chave="brasil-outros", coletor="", grupo="outros", brasil=True)

    for linha in texto.splitlines():
        if not linha.startswith("|") or linha.startswith("| Nome") or linha.startswith("|---"):
            continue
        celulas = [c.strip() for c in linha.strip().strip("|").split("|")]
        if len(celulas) != 7:
            continue
        nome, grupo, url, usado, status, _, detalhe = celulas
        chave = escolher_coletor(nome, grupo, url, usado) or "outros"
        host = urlparse(url).netloc.lower()
        conex, pausa = RITMO.get(chave, (2, 0))
        coletores[chave].fontes.append(Fonte(
            id=f"{chave}.{nome}", nome=nome, host=host, tipo=classificar(nome, url, detalhe), endpoints=[url],
            conexoes=conex, pausa=pausa, situacao=situacao(status, detalhe), detalhe=detalhe))

    for uf, hosts in HOSTS_BRASIL_UF.items():
        coletor = coletores[f"estaduais-{uf}"]
        existentes = {f.host for f in coletor.fontes}
        conex, pausa = RITMO.get(coletor.chave, (2, 0))
        for host in hosts:
            if host not in existentes:
                coletor.fontes.append(Fonte(id=f"{coletor.chave}.{host}", nome=host, host=host, tipo="HTML",
                                            conexoes=conex, pausa=pausa, detalhe="só responde a IP do Brasil (HOSTS_SO_BRASIL)"))
    ja = {f.host for c in coletores.values() if c.brasil for f in c.fontes}
    for host in sorted(hosts_so_brasil() - ja):
        coletores["brasil-outros"].fontes.append(Fonte(id=f"brasil-outros.{host}", nome=host, host=host, tipo="HTML",
                                                       detalhe="só responde a IP do Brasil (HOSTS_SO_BRASIL)"))

    pasta = RAIZ / "fontes"
    pasta.mkdir(exist_ok=True)
    for chave, coletor in coletores.items():
        if chave in ("outros", "brasil-outros") and not coletor.fontes:
            continue
        dados = coletor.model_dump(exclude_none=True)
        (pasta / f"{chave}.yaml").write_text(yaml.safe_dump(dados, allow_unicode=True, sort_keys=False, width=200), encoding="utf-8")
    print(f"{len(coletores)} coletores, {sum(len(c.fontes) for c in coletores.values())} fontes")


if __name__ == "__main__":
    main()
