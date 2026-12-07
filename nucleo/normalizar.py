"""Normalização na entrada (documentos, nomes, datas, valores). Cópia fiel de scripts/nucleo_fornecedores.py e scripts/coleta_comum.py."""

import re
import unicodedata
from datetime import date

FORMAS_JURIDICAS = {"SA", "LTDA", "ME", "EPP", "EIRELI", "MEI", "SS", "CIA", "COMERCIO", "DE"}   # tirados do fim e do meio só na chave de comparação
MESES = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7, "agosto": 8,
         "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}
_PREFIXO_DEP = re.compile(r"^\s*(deputad[oa]\s*\(a\)|deputad[oa]|dep\.?)\s+", re.I)


def _digito(base: list[int], pesos: list[int]) -> int:
    resto = sum(a * b for a, b in zip(base, pesos, strict=False)) % 11
    return 0 if resto < 2 else 11 - resto


def cpf_valido(d: str) -> bool:
    n = [int(c) for c in d]
    return len(d) == 11 and len(set(d)) > 1 and _digito(n[:9], list(range(10, 1, -1))) == n[9] and _digito(n[:10], list(range(11, 1, -1))) == n[10]


def cnpj_valido(d: str) -> bool:
    n = [int(c) for c in d]
    p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    return (len(d) == 14 and len(set(d)) > 1 and _digito(n[:12], p1) == n[12]
            and _digito(n[:13], [6, *p1]) == n[13])


def documento(bruto) -> tuple[str, str] | None:
    """("cnpj", 14 dígitos) ou ("cpf", 11 dígitos) para o que a fonte trouxe (com ou sem pontuação, com zeros perdidos);
    None se vazio, mascarado ou com dígito verificador inválido."""
    texto = str(bruto or "")
    if "*" in texto:
        return None
    d = re.sub(r"\D", "", texto)
    if not d or len(d) > 14:
        return None
    if len(d) <= 11 and cpf_valido(d.zfill(11)):
        return "cpf", d.zfill(11)
    return ("cnpj", d.zfill(14)) if cnpj_valido(d.zfill(14)) else None


def sem_acento_maiusculo(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def nome_chave(nome: str | None) -> str:
    """Nome para comparar: maiúsculo, sem acento, pontuação nem forma jurídica ("TIM S/A", "tim s.a." -> "TIM")."""
    t = " ".join(re.sub(r"[^A-Z0-9 ]", " ", sem_acento_maiusculo(nome or "").upper().replace("&", " E ")).split())
    t = re.sub(r"\bS A\b", "SA", t)
    return " ".join(x for x in t.split() if x not in FORMAS_JURIDICAS)


def sem_acento(s: str) -> str:
    n = unicodedata.normalize("NFD", (s or "").lower())
    return " ".join("".join(c for c in n if unicodedata.category(c) != "Mn").split())


def nome_limpo(nome: str) -> str:
    """Tira o prefixo "DEP ", "DEP. " ou "DEPUTADO(A) " do nome."""
    return " ".join(_PREFIXO_DEP.sub("", nome or "").split())


def _iso_valida(ano: str, mes: str, dia: str) -> str | None:
    try:
        return date(int(ano), int(mes), int(dia)).isoformat()
    except ValueError:
        return None


def data_br_iso(texto: str | None, inteiro: bool = False) -> str | None:
    """"31/12/2024" (com espaços nas pontas) -> "2024-12-31". `inteiro`: recusa texto depois da data (hora)."""
    padrao = r"\s*(\d\d)/(\d\d)/(\d{4})" + (r"\s*" if inteiro else "")
    m = (re.fullmatch if inteiro else re.match)(padrao, texto or "")
    return _iso_valida(m.group(3), m.group(2), m.group(1)) if m else None


def data_iso(valor) -> str | None:
    """"2026-01-31", "2026-01-31T10:00:00" ou {"$": "2026-01-31"} -> "2026-01-31"; vazio ou data que não existe vira None."""
    if isinstance(valor, dict):
        valor = valor.get("$")
    m = re.match(r"\s*(\d{4})-(\d{2})-(\d{2})", valor if isinstance(valor, str) else "")
    return _iso_valida(*m.groups()) if m else None


def valor_br(texto) -> float | None:
    """"4.000,00", "R$ 99,90" e "31310.41" viram float; vazio ou ilegível vira None."""
    if texto is None:
        return None
    if isinstance(texto, (int, float)):
        return float(texto)
    t = re.sub(r"[^\d,.\-]", "", str(texto))
    if not re.search(r"\d", t):
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") > 1:
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


def mes_numero(nome) -> int | None:
    """"janeiro" (ou "Março", "mar") -> 1; já numérico devolve o número."""
    t = sem_acento(str(nome)).strip(" ./")
    if t.isdigit():
        n = int(t)
        return n if 1 <= n <= 12 else None
    if len(t) < 3:
        return None
    for m, n in MESES.items():
        if m == t or (len(t) == 3 and m.startswith(t)):
            return n
    return None
