"""Saúde das fontes: registro (fontes/*.yaml) + última execução de cada coletor (base/<chave>/_estado.json)."""

import json
from pathlib import Path
from urllib.parse import urlsplit

from nucleo.armazem import Armazem
from nucleo.esquemas.fontes import Coletor, Fonte


def _link(fonte: Fonte) -> str:
    """Endereço do host da fonte, no esquema (http ou https) em que ela é consultada."""
    esquema = urlsplit(fonte.endpoints[0]).scheme if fonte.endpoints else ""
    return f"{esquema if esquema in ('http', 'https') else 'https'}://{fonte.host}/"


def gerar(base: Path, registro: dict[str, Coletor], saida: Path) -> dict:
    """Grava `saida/saude.json` e devolve o conteúdo; coletor sem `_estado.json` sai com a leitura vazia."""
    armazem = Armazem(Path(base))
    coletores = []
    for chave, coletor in sorted(registro.items()):
        estado = armazem.estado(chave)
        coletores.append({
            "chave": chave,
            "uf": coletor.uf,
            "grupo": coletor.grupo,
            "brasil": coletor.brasil,
            "frequencia": coletor.frequencia,
            "coletor": bool(coletor.coletor),
            "ultima_leitura": estado.get("ultima_leitura"),
            "duracao_s": estado.get("duracao_s"),
            "registros": estado.get("registros", {}),
            "avisos": estado.get("avisos", []),
            "etapas_falhas": estado.get("etapas_falhas", []),
            "fontes": [{"id": f.id, "host": f.host, "tipo": f.tipo, "situacao": f.situacao, "link": _link(f)} for f in coletor.fontes],
        })
    dados = {"coletores": coletores}
    saida = Path(saida)
    saida.mkdir(parents=True, exist_ok=True)
    (saida / "saude.json").write_text(json.dumps(dados, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return dados
