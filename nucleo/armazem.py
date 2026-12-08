"""Armazém dos dados normalizados: JSON Lines por entidade e ano, ordenado pela chave do registro.

Layout: `raiz/<pasta>/<entidade>/<ano|sem-ano>.jsonl`, uma linha por registro (`model_dump(mode="json", exclude_none=True)`,
`ensure_ascii=False`, `sort_keys=True`), linhas ordenadas por `chave` (`fonte_id|id_fonte`), para o diff do git valer como auditoria.
Arquivo acima de `LIMITE_BYTES` continua em `<ano>.2.jsonl`, `<ano>.3.jsonl`..., na mesma ordem.
Estado da coleta de uma pasta: `raiz/<pasta>/_estado.json`. Versão do esquema: `raiz/versao_esquema` (inteiro).
"""

import json
import os
from collections import defaultdict
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import TypeVar

from nucleo.esquemas.base import Registro

VERSAO_ESQUEMA = 1
SEM_ANO = "sem-ano"
LIMITE_BYTES = 45 * 1024 * 1024  # o GitHub avisa acima de 50 MB e recusa acima de 100 MB

M = TypeVar("M", bound=Registro)


def _chave(d: dict) -> str:
    return f"{d['fonte_id']}|{d['id_fonte']}"


def _escrever(caminho: Path, texto: str) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_name(caminho.name + ".tmp")
    tmp.write_text(texto, encoding="utf-8", newline="\n")
    os.replace(tmp, caminho)


def _linha(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False, sort_keys=True)


class Armazem:
    def __init__(self, raiz: Path):
        self.raiz = Path(raiz)

    def caminho(self, pasta: str, entidade: str, ano: int | None = None) -> Path:
        return self.raiz / pasta / entidade / f"{SEM_ANO if ano is None else ano}.jsonl"

    def _partes(self, caminho: Path) -> list[Path]:
        """O arquivo e as continuações `<ano>.2.jsonl`, `<ano>.3.jsonl`... que existem."""
        partes = [caminho] if caminho.exists() else []
        n = 2
        while (parte := caminho.with_name(f"{caminho.stem}.{n}.jsonl")).exists():
            partes.append(parte)
            n += 1
        return partes

    def _ler_arquivo(self, caminho: Path) -> list[dict]:
        itens = []
        for parte in self._partes(caminho):
            with parte.open(encoding="utf-8") as f:
                itens.extend(json.loads(linha) for linha in f if linha.strip())
        return itens

    def _gravar_arquivo(self, caminho: Path, itens: dict[str, dict]) -> None:
        blocos: list[list[str]] = [[]]
        tamanho = 0
        for c in sorted(itens):
            linha = _linha(itens[c]) + "\n"
            bytes_ = len(linha.encode("utf-8"))
            if blocos[-1] and tamanho + bytes_ > LIMITE_BYTES:
                blocos.append([])
                tamanho = 0
            blocos[-1].append(linha)
            tamanho += bytes_
        nomes = [caminho] + [caminho.with_name(f"{caminho.stem}.{n}.jsonl") for n in range(2, len(blocos) + 1)]
        sobras = [p for p in self._partes(caminho) if p not in nomes]
        for nome, bloco in zip(nomes, blocos):
            _escrever(nome, "".join(bloco))
        for sobra in sobras:
            sobra.unlink()

    def gravar(self, pasta: str, registros: Iterable[Registro]) -> int:
        """Agrupa por entidade e ano e junta com o arquivo existente pela chave (o novo substitui). Devolve quantos gravou."""
        grupos: dict[tuple[str, int | None], dict[str, dict]] = defaultdict(dict)
        total = 0
        for r in registros:
            d = r.model_dump(mode="json", exclude_none=True)
            grupos[(r.ENTIDADE, r.ano)][_chave(d)] = d
            total += 1
        for (entidade, ano), novos in grupos.items():
            caminho = self.caminho(pasta, entidade, ano)
            itens = {_chave(d): d for d in self._ler_arquivo(caminho)}
            itens.update(novos)
            self._gravar_arquivo(caminho, itens)
        return total

    def substituir(self, pasta: str, entidade: str, ano: int | None, registros: Iterable[Registro]) -> int:
        """Troca o ano inteiro da entidade (releitura completa); sem registros, o arquivo some."""
        itens = {}
        for r in registros:
            d = r.model_dump(mode="json", exclude_none=True)
            itens[_chave(d)] = d
        caminho = self.caminho(pasta, entidade, ano)
        if itens:
            self._gravar_arquivo(caminho, itens)
        else:
            for parte in self._partes(caminho):
                parte.unlink()
        return len(itens)

    def ler(self, pasta: str, entidade: str, ano: int | None = None) -> Iterator[dict]:
        """Registros da entidade: de um ano, ou (ano=None) de todos os arquivos em ordem de ano, com `sem-ano` no fim."""
        if ano is not None:
            yield from self._ler_arquivo(self.caminho(pasta, entidade, ano))
            return
        for a in self.anos(pasta, entidade):
            yield from self._ler_arquivo(self.caminho(pasta, entidade, a))
        yield from self._ler_arquivo(self.caminho(pasta, entidade, None))

    def ler_modelos(self, pasta: str, modelo: type[M], ano: int | None = None) -> Iterator[M]:
        for d in self.ler(pasta, modelo.ENTIDADE, ano):
            yield modelo.model_validate(d)

    def anos(self, pasta: str, entidade: str) -> list[int]:
        dir_ = self.raiz / pasta / entidade
        if not dir_.is_dir():
            return []
        return sorted(int(p.stem) for p in dir_.glob("*.jsonl") if p.stem.isdigit())

    def estado(self, pasta: str) -> dict:
        caminho = self.raiz / pasta / "_estado.json"
        return json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else {}

    def salvar_estado(self, pasta: str, estado: dict) -> None:
        texto = json.dumps(estado, ensure_ascii=False, sort_keys=True, indent=1) + "\n"
        _escrever(self.raiz / pasta / "_estado.json", texto)

    def versao_esquema(self) -> int | None:
        caminho = self.raiz / "versao_esquema"
        return int(caminho.read_text(encoding="utf-8").strip()) if caminho.exists() else None

    def salvar_versao_esquema(self, versao: int = VERSAO_ESQUEMA) -> None:
        _escrever(self.raiz / "versao_esquema", f"{versao}\n")
