"""Constantes, registros e funções puras dos coletores de vereadores (`vereadores` e `vereadores_sapl`).

Cada mandato é um `Parlamentar` (pasta do coletor, `casa` = `camara_municipal`, `legislatura` = 2025-2028); o que não tem campo no esquema vai em
`detalhes` com o mesmo nome de chave do arquivo antigo (municipio, unidade, cpf (sempre mascarado), cargo, matricula, ingresso, afastamento,
primeiroMes, ultimoMes; no SAPL: camara, nomeParlamentar, idParlamentar, titular). `ColetaArquivo` guarda o `coletadoEm` de cada arquivo antigo.
Ligação com a pessoa (TSE) e partido: `nucleo.identidades`, não aqui.
"""

import json
import re
from pathlib import Path

from nucleo.esquemas.base import Registro

CHAVE = "vereadores"
CASA = "camara_municipal"
PE_URL = "https://sistemas.tce.pe.gov.br/DadosAbertos/ListaServidores!json?NomeCargo=VEREADOR"
PB_BASE = "https://download.tce.pb.gov.br/dados-abertos/"
PB_PORTAL = "https://dados-abertos.tce.pb.gov.br/"
PRIMEIRO_ANO = 2025       # legislatura 2025-2028
INICIO_LEGISLATURA = "2025-01-01"
LEGISLATURA = "2025-2028"

# `fonte_id` dos registros: `<CHAVE>.<nome>` do registro de fontes (fontes/vereadores.yaml)
F_PE = f"{CHAVE}.tce_pe_vereadores"
F_PB = f"{CHAVE}.tce_pb_servidores"


class ColetaArquivo(Registro):
    """`coletadoEm` de um arquivo antigo (`vereadores.json` de PE, `vereadores_<ano>.json` de PB, `camaras_sapl.json` e `vereadores_sapl.json`)."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    uf: str
    coletado_em: str


def cpf_mascarado(valor) -> str | None:
    """`***.ddd.ddd-**` com os 6 dígitos centrais; já mascarado fica como veio; inválido, None."""
    texto = str(valor or "").strip()
    if "*" in texto:
        return texto
    d = re.sub(r"\D", "", texto)
    return f"***.{d[3:6]}.{d[6:9]}-**" if len(d) == 11 else None


def iso(texto) -> str | None:
    """Data AAAA-MM-DD a partir de ISO (com ou sem hora) ou DD/MM/AAAA."""
    t = str(texto or "").strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", t) or None
    if m:
        return f"{m[1]}-{m[2]}-{m[3]}"
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", t)
    return f"{m[3]}-{m[2]}-{m[1]}" if m else None


def municipio_da_camara(nome_uj: str | None) -> str | None:
    """"Câmara Municipal de Afogados da Ingazeira" -> "Afogados da Ingazeira"; também "Vereadores de X" e "Câmara de Vereadores da Cidade do X"."""
    nome = (nome_uj or "").strip()
    m = re.match(r"^(?:c[âa]mara\s+(?:municipal|de\s+vereadores)\s+d[aeo]s?\s+(?:cidade\s+d[aeo]s?\s+)?|vereadores\s+d[aeo]s?\s+)(.+)$", nome, re.I)
    return m[1].strip() if m else (nome or None)


def ler(caminho: Path, padrao=None):
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else padrao


def escrever(caminho: Path, obj) -> None:
    """Arquivo no formato antigo de `dados/`: JSON compacto com as chaves ordenadas."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
