"""Ponte com dados/estaduais/<UF>/governo_<ano>.json das Assembleias do SAPL (`ASSEMBLEIAS`): {coletadoEm, materias:{id: {tipo, tipoDescricao, numero,
ano, dataApresentacao, ementa, situacao, emTramitacao, linkTexto, idsAutores}}}. Arquivo sem matéria não volta (não há registro que o guarde)."""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.executivo.governadores import ASSEMBLEIAS, CHAVE, fonte_id, materia, registro, ufs_por_casa
from nucleo.armazem import Armazem
from nucleo.esquemas import Proposicao

ARQUIVOS = [f"estaduais/{uf}/governo_*.json" for uf in ASSEMBLEIAS]
PASTA = CHAVE


def migrar(dados: Path) -> Iterator[Proposicao]:
    for uf, host in ASSEMBLEIAS.items():
        for arq in sorted((Path(dados) / "estaduais" / uf).glob("governo_*.json")):
            corpo, ano = json.loads(arq.read_text(encoding="utf-8")), int(arq.stem.rsplit("_", 1)[1])
            for id_, m in (corpo.get("materias") or {}).items():
                yield registro(uf, host, id_, m, ano, corpo.get("coletadoEm"))


def exportar(base: Path, destino: Path) -> None:
    armazem, ufs = Armazem(Path(base)), ufs_por_casa()
    for ano in armazem.anos(PASTA, "proposicao"):
        for uf in ASSEMBLEIAS:
            registros = [r for r in armazem.ler_modelos(PASTA, Proposicao, ano) if r.fonte_id == fonte_id(uf) and ufs.get(r.casa) == uf]
            if not registros:
                continue
            saida = Path(destino) / "estaduais" / uf / f"governo_{ano}.json"
            saida.parent.mkdir(parents=True, exist_ok=True)
            corpo = {"coletadoEm": max(r.detalhes.get("coletadoEm", "") for r in registros) or None,
                     "materias": {r.id_fonte: materia(r) for r in sorted(registros, key=lambda r: r.id_fonte)}}
            saida.write_text(json.dumps({k: v for k, v in corpo.items() if v is not None}, ensure_ascii=False, separators=(",", ":"), sort_keys=True),
                             encoding="utf-8")
