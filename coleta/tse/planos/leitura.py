"""Leitura do ZIP de planos de governo do TSE e do sumário de cada PDF."""

import io
import logging
import re
import zipfile
from pathlib import Path

from pypdf import PdfReader

logging.getLogger("pypdf").setLevel(logging.ERROR)

PAGINAS_DO_SUMARIO = 8
MINIMO_EIXOS = 5   # menos que isso, o que parece sumário é outra lista numerada
ITEM = re.compile(r"(?<![\d.])(\d{1,2})\.\s+([A-ZÀ-Ý][^.]*?)\s*\.{3,}\s*(\d{1,3})(?!\d)")
SEQUENCIAL = re.compile(r"(\d{11,12})_\d+\.pdf$", re.I)   # 12 dígitos; 11 em alguns estados (AC)
# letras soltas que o PDF deixa no meio de uma palavra ("CUL TURA")
EMENDAS = {"CUL TURA": "CULTURA", "M ÚL TIPLAS": "MÚLTIPLAS", "MÚL TIPLAS": "MÚLTIPLAS"}


def titulo(texto: str) -> str:
    texto = re.sub(r"\s+", " ", texto).strip()
    for errado, certo in EMENDAS.items():
        texto = texto.replace(errado, certo)
    if texto.isupper():
        texto = texto[:1] + texto[1:].lower()
        texto = re.sub(r"\bbrasil\b", "Brasil", texto)
    return texto


def eixos_do_sumario(texto: str) -> list[dict]:
    """Itens numerados do sumário ("1. TÍTULO ........ 15") em ordem; só vale se a numeração for 1, 2, 3... sem buraco."""
    texto = re.sub(r"\s+", " ", texto)
    eixos = []
    for m in ITEM.finditer(texto):
        numero = int(m.group(1))
        if numero == len(eixos) + 1:
            eixos.append({"numero": numero, "titulo": titulo(m.group(2)), "pagina": int(m.group(3))})
    paginas = [e["pagina"] for e in eixos]
    return eixos if len(eixos) >= MINIMO_EIXOS and paginas == sorted(set(paginas)) else []


class ArquivoRemoto(io.RawIOBase):
    """Arquivo só de leitura que busca cada trecho pedido por `buscar(inicio, fim)` (fim inclusive); serve para o `zipfile` ler um ZIP remoto
    sem baixá-lo inteiro: o índice no fim do arquivo e só os PDFs pedidos."""

    def __init__(self, tamanho: int, buscar, janela: int = 4096):
        self.tamanho, self.buscar, self.janela = tamanho, buscar, janela
        self.posicao = 0
        self._trecho = (0, b"")

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.posicao

    def seek(self, deslocamento: int, de: int = io.SEEK_SET) -> int:
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self.posicao, io.SEEK_END: self.tamanho}[de]
        self.posicao = max(0, base + deslocamento)
        return self.posicao

    def read(self, n: int = -1) -> bytes:
        n = self.tamanho - self.posicao if n is None or n < 0 else min(n, self.tamanho - self.posicao)
        if n <= 0:
            return b""
        ini, dados = self._trecho
        if not (ini <= self.posicao and self.posicao + n <= ini + len(dados)):
            fim = min(self.tamanho, self.posicao + max(n, self.janela)) - 1
            ini, dados = self._trecho = (self.posicao, self.buscar(self.posicao, fim))
        desde = self.posicao - ini
        self.posicao += n
        return dados[desde:desde + n]

    def readinto(self, b) -> int:
        dados = self.read(len(b))
        b[:len(dados)] = dados
        return len(dados)


def planos_do_zip(origem: Path | io.RawIOBase, quais: set[str] | None = None):
    """(sequencial, nome do arquivo, bytes do PDF) de cada plano; ignora o `leiame.pdf`. `quais`: só esses sequenciais são lidos."""
    with zipfile.ZipFile(origem) as z:
        for info in z.infolist():
            m = SEQUENCIAL.search(info.filename)
            if m and (quais is None or m.group(1) in quais):
                yield m.group(1), info.filename, z.read(info)


def ler_pdf(conteudo: bytes) -> tuple[int, list[dict]]:
    """Páginas do PDF e eixos do sumário (lido nas primeiras páginas)."""
    leitor = PdfReader(io.BytesIO(conteudo))
    texto = " ".join((p.extract_text() or "") for p in leitor.pages[:PAGINAS_DO_SUMARIO])
    return len(leitor.pages), eixos_do_sumario(texto)
