"""Prefeito de Goiânia. A Câmara não usa SAPL: a consulta pública de processos eletrônicos do SUAP (https://suap.camaragyn.go.gov.br/camara/consulta_publica/)
lista os processos legislativos por interessado (o prefeito) e ano, e cada processo tem página pública (`coleta.adaptadores.suap`).

O servidor do SUAP não envia o certificado intermediário da Let's Encrypt (YR2), então a base recebe em `CADEIAS` um arquivo com os certificados do
certifi mais os de `scripts/certs/letsencrypt_yr.pem` (YR2 e Root YR, este assinado pela ISRG Root X1). Se a Let's Encrypt trocar de intermediário,
a coleta falha com aviso e o arquivo precisa ser atualizado.

A situação é a do processo na Câmara (em trâmite, finalizado, anexado): o SUAP não diz se o projeto virou lei. Vetos não aparecem como
processos próprios do prefeito, então ficam de fora.
"""

import re
import tempfile
from pathlib import Path

import certifi

from coleta.adaptadores import suap
from coleta.municipal.prefeituras import comum
from nucleo import normalizar

HOST = suap.HOST
UF = "GO"
INTERESSADO = "Prefeito de Goiânia"
CADEIA = Path(__file__).resolve().parents[3] / "scripts" / "certs" / "letsencrypt_yr.pem"
# "Projeto de Lei nº 463/2026 - ementa"; o mais longo primeiro
ASSUNTO = re.compile(r"^(Projeto de Lei Complementar|Projeto de Lei|Projeto de Emenda à Lei Orgânica)\s+n[ºo°.]*\s*(\d+)/(\d{2}|\d{4})\s*-\s*(.+)$", re.I | re.S)
TIPOS = {"projeto de lei complementar": ("PLC", "Projeto de Lei Complementar"), "projeto de lei": ("PL", "Projeto de Lei"),
         "projeto de emenda à lei orgânica": ("PEL", "Projeto de Emenda à Lei Orgânica")}


def cadeia_confiavel() -> Path:
    """Certificados do certifi mais a cadeia da Let's Encrypt, num arquivo temporário (o `verify=` da base)."""
    arq = Path(tempfile.gettempdir()) / "minha_bancada_ca_suap.pem"
    arq.write_text(Path(certifi.where()).read_text(encoding="ascii") + "\n" + CADEIA.read_text(encoding="ascii"), encoding="ascii")
    return arq


def situacao(s: str) -> str:
    return {"Finalizado": "Processo finalizado na Câmara", "Anexado": "Anexado a outro processo"}.get(s, s or "Em trâmite")


def coletar(c) -> None:
    c.CADEIAS = {**type(c).CADEIAS, HOST: cadeia_confiavel()}
    for ano in range(comum.ANO_INICIAL, c.hoje.year + 1):
        c.checar_prazo()
        if not comum.relida(c, UF, ano):
            continue
        itens: dict[str, dict] = {}
        for x in suap.todos(c, ano):
            m = ASSUNTO.match(x["assunto"])
            if not m or INTERESSADO not in x["interessados"] or not x["uuid"]:
                continue
            t, td = TIPOS[m.group(1).lower()]
            ano_p = int(m.group(3)) + (2000 if len(m.group(3)) == 2 else 0)
            mid = f"{t}-{int(m.group(2))}-{ano_p}"
            criado = normalizar.data_br_iso(x["criado"])
            if not criado:
                continue
            if mid in itens and itens[mid]["dataApresentacao"] <= criado:
                continue
            itens[mid] = {"tipo": t, "tipoDescricao": td, "numero": int(m.group(2)), "ano": ano_p, "dataApresentacao": criado,
                          "ementa": m.group(4).strip(), "situacao": situacao(x["situacao"]),
                          "emTramitacao": x["situacao"] != "Finalizado", "linkTexto": suap.link_processo(x["uuid"])}
        comum.gravar_ano(c, UF, ano, HOST, itens, lambda k, m: suap.CONSULTA)
