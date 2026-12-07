"""Ponte com dados/tcu/inabilitados.json e inidoneos.json: {coletadoEm, itens:[{nome, processo, deliberacao, acordao, transito, fim, uf, municipio,
cnpj? (só inidôneos)}]}. A ordem dos itens na saída é por processo e nome (a da API não é guardada)."""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.federal.tcu import FONTE_ID, FONTE_ID_INIDONEOS, URL, URL_INIDONEOS, compactar
from nucleo.armazem import Armazem
from nucleo.esquemas import Fornecedor

ARQUIVOS = ["tcu/inabilitados.json", "tcu/inidoneos.json"]
PASTA = "tcu"
ARQUIVO = {FONTE_ID: "inabilitados.json", FONTE_ID_INIDONEOS: "inidoneos.json"}
URLS = {FONTE_ID: URL, FONTE_ID_INIDONEOS: URL_INIDONEOS}


def migrar(dados: Path) -> Iterator[Fornecedor]:
    for fonte_id, nome in ARQUIVO.items():
        arq = Path(dados) / "tcu" / nome
        if not arq.exists():
            continue
        corpo = json.loads(arq.read_text(encoding="utf-8"))
        for i in corpo.get("itens", []):
            bruto = {"nome": i["nome"], "processo": i["processo"], "deliberacao": i.get("deliberacao"), "data_acordao": i.get("acordao"),
                     "data_transito_julgado": i.get("transito"), "data_final": i.get("fim"), "uf": i.get("uf"), "municipio": i.get("municipio")}
            f = compactar(bruto, fonte_id, URLS[fonte_id], corpo.get("coletadoEm"))
            yield f.model_copy(update={"documento": i["cnpj"]}) if i.get("cnpj") else f


def exportar(base: Path, destino: Path) -> None:
    armazem = Armazem(Path(base))
    todos = list(armazem.ler_modelos(PASTA, Fornecedor))
    for fonte_id, nome in ARQUIVO.items():
        registros = [r for r in todos if r.fonte_id == fonte_id]
        if not registros:
            continue
        itens = []
        for r in registros:
            d = r.detalhes
            item = {"nome": r.nome, "processo": d.get("processo"), "deliberacao": d.get("deliberacao"), "acordao": d.get("acordao"),
                    "transito": d.get("transito"), "fim": d.get("fim"), "uf": d.get("uf"), "municipio": d.get("municipio"), "cnpj": r.documento}
            itens.append({k: v for k, v in item.items() if v})
        itens.sort(key=lambda i: (i["processo"], i["nome"]))
        saida = Path(destino) / "tcu" / nome
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text(json.dumps({"coletadoEm": max(r.detalhes.get("coletadoEm", "") for r in registros), "itens": itens},
                                    ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
