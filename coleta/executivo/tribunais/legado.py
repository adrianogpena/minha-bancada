"""Ponte com dados/tribunais/tribunais.json:
{coletadoEm, tribunais: {sigla: {nome, fonte, wikipedia, composicaoOficial?, atuais: [...], anteriores: [...]}}}.
`nome`, `fonte`, `wikipedia` e `composicaoOficial` vêm das constantes do coletor; a ordem das listas é a de `detalhes.ordem`."""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.executivo.tribunais import OFICIAIS, TRIBUNAIS, WIKI_PAGINA, composicao, fonte_id, para_registros
from nucleo.armazem import Armazem
from nucleo.esquemas import MinistroTribunal

ARQUIVOS = ["tribunais/tribunais.json"]
PASTA = "tribunais"


def migrar(dados: Path) -> Iterator[MinistroTribunal]:
    arq = Path(dados) / "tribunais" / "tribunais.json"
    if not arq.exists():
        return
    corpo = json.loads(arq.read_text(encoding="utf-8"))
    for sigla, t in corpo.get("tribunais", {}).items():
        if sigla in TRIBUNAIS:
            yield from para_registros(sigla, t, corpo.get("coletadoEm"))


def exportar(base: Path, destino: Path) -> None:
    todos = list(Armazem(Path(base)).ler_modelos(PASTA, MinistroTribunal))
    tribunais, coletado = {}, ""
    for sigla, (nome, pagina, oficial, _) in TRIBUNAIS.items():
        registros = [r for r in todos if r.fonte_id == fonte_id(sigla)]
        if not registros:
            continue
        coletado = max([coletado] + [r.detalhes.get("coletadoEm", "") for r in registros])
        extra = {"composicaoOficial": True} if sigla in OFICIAIS else {}
        tribunais[sigla] = {"nome": nome, "fonte": OFICIAIS[sigla][0] if sigla in OFICIAIS else oficial, "wikipedia": WIKI_PAGINA + pagina,
                            **extra, **composicao(registros)}
    if not tribunais:
        return
    saida = Path(destino) / "tribunais" / "tribunais.json"
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(json.dumps({"coletadoEm": coletado, "tribunais": tribunais}, ensure_ascii=False, separators=(",", ":"), sort_keys=True),
                     encoding="utf-8")
