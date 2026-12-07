"""Funções que o gerador usava de scripts/ e que ainda não têm casa nova; cada bloco diz de onde veio."""
import json
import re
import sys
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


# de scripts/coleta_comum.py
def avisar(msg: str) -> None:
    print(f"AVISO: {msg}", file=sys.stderr)


# de scripts/coleta_comum.py
def ler(caminho: Path, padrao=None):
    if caminho.exists():
        return json.loads(caminho.read_text(encoding="utf-8"))
    return padrao


# de scripts/coleta_comum.py
def salvar(caminho: Path, obj) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")


# de scripts/coleta_comum.py
def sem_acento(s: str) -> str:
    n = unicodedata.normalize("NFD", (s or "").lower())
    return " ".join("".join(c for c in n if unicodedata.category(c) != "Mn").split())


# de scripts/coleta_comum.py
def data_plausivel(iso: str | None) -> str | None:
    """Data ISO com ano absurdo (digitação na fonte, como 0202) vale como ausente: não se adivinha o ano certo."""
    return iso if iso and "1900" <= iso[:4] <= "2100" else None


# de scripts/coletar_prefeituras.py (CAMARAS, OUTRAS, TODAS): UF da capital -> (código TSE do município, host da Câmara Municipal)
TODAS = {
    "AC": ("01392", "sapl.riobranco.ac.leg.br"),
    "RR": ("03018", "sapl.boavista.rr.leg.br"),
    "RN": ("17612", "sapl.natal.rn.leg.br"),
    "PB": ("20516", "sapl.joaopessoa.pb.leg.br"),
    "SP": ("71072", "splegisconsulta.saopaulo.sp.leg.br"),
    "BA": ("38490", "cmsalvador.sys.inf.br/cl/prop_interna/"),
    "GO": ("93734", "suap.camaragyn.go.gov.br"),
}

# de scripts/coletar_emendas.py (LOCAL, destino)
# O Portal publica o município como "SANTOS - SP" (também "SANTOS (SP)"); o estado inteiro vem como "SÃO PAULO (UF)", sem município.
LOCAL = re.compile(r"^(?P<municipio>.+?)\s*(?:-\s*(?P<uf>[A-Z]{2})|\((?P<uf2>[A-Z]{2})\))$")


def destino(local: str | None) -> tuple[str | None, str | None]:
    """(município, UF) do local do gasto; (None, None) para estado inteiro, região, "Nacional" e "MÚLTIPLO"."""
    m = LOCAL.match(" ".join((local or "").split()))
    uf = m and (m.group("uf") or m.group("uf2"))
    return (m.group("municipio"), uf) if m and uf != "UF" else (None, None)


# de scripts/coletar_relatorias.py (RECENTES_POR_RELATOR, ordenar)
RECENTES_POR_RELATOR = 10


def ordenar(lista: list[dict]) -> list[dict]:
    return sorted(lista, key=lambda x: (x["data"], str(x["numero"])), reverse=True)[:RECENTES_POR_RELATOR]
