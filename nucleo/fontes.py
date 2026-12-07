from pathlib import Path

import yaml

from nucleo.esquemas.fontes import Coletor, Fonte


def carregar(pasta: Path = Path("fontes")) -> dict[str, Coletor]:
    """Lê e valida todos os fontes/*.yaml; devolve {chave: Coletor}."""
    registro: dict[str, Coletor] = {}
    for caminho in sorted(Path(pasta).glob("*.yaml")):
        coletor = Coletor.model_validate(yaml.safe_load(caminho.read_text(encoding="utf-8")))
        if coletor.chave in registro:
            raise ValueError(f"chave repetida: {coletor.chave} ({caminho})")
        registro[coletor.chave] = coletor
    return registro


def por_host(registro: dict[str, Coletor]) -> dict[str, Fonte]:
    """Primeira fonte de cada host."""
    hosts: dict[str, Fonte] = {}
    for coletor in registro.values():
        for fonte in coletor.fontes:
            hosts.setdefault(fonte.host, fonte)
    return hosts


def hosts_brasil(registro: dict[str, Coletor]) -> set[str]:
    """Hosts que só respondem a IP brasileiro (fontes de coletor com brasil: true)."""
    return {fonte.host for coletor in registro.values() if coletor.brasil for fonte in coletor.fontes}
