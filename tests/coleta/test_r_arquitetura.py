import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent.parent
PACOTES_NOVOS = ["coleta", "gerar", "acompanhar", "conferir"]
TODOS = PACOTES_NOVOS + ["nucleo"]


def fontes(pastas):
    for pasta in pastas:
        for arq in sorted((RAIZ / pasta).rglob("*.py")):
            yield arq, arq.read_text(encoding="utf-8")


def rel(arq):
    return arq.relative_to(RAIZ).as_posix()


def test_requests_so_na_classe_base():
    padrao = re.compile(r"^\s*(import requests|from requests)\b", re.M)
    fora = [rel(a) for a, t in fontes(PACOTES_NOVOS) if rel(a) != "coleta/base.py" and padrao.search(t)]
    assert fora == []


def test_sem_comparacao_de_nomes_fora_do_nucleo():
    funcao = r"(nome_chave|sem_acento)\([^()]*\)"
    padrao = re.compile(rf"{funcao}\s*[=!]=|[=!]=\s*{funcao}")
    fora = [rel(a) for a, t in fontes(PACOTES_NOVOS) if padrao.search(t)]
    assert fora == []


def test_ligar_nomes_so_em_identidades():
    padrao = re.compile(r"^\s*def ligar_nomes\b", re.M)
    fora = [rel(a) for a, t in fontes(TODOS) if rel(a) != "nucleo/identidades.py" and padrao.search(t)]
    assert fora == []


def test_hashlib_so_em_ids():
    padrao = re.compile(r"^\s*(import hashlib|from hashlib)\b", re.M)
    fora = [rel(a) for a, t in fontes(TODOS) if rel(a) != "nucleo/ids.py" and padrao.search(t)]
    assert fora == []
