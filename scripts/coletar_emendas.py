"""
Emendas parlamentares federais (individuais, de bancada, de comissão e Pix) pela API do Portal da Transparência.

Fonte: https://api.portaldatransparencia.gov.br/api-de-dados/emendas, com chave gratuita (conta gov.br) no cabeçalho
`chave-api-dados`, lida da variável de ambiente PORTAL_TRANSPARENCIA_CHAVE (secret do Actions). Sem a chave, avisa e termina
sem erro. A API pagina de 15 em 15 (`pagina` a partir de 1) e filtra por `ano`; página vazia encerra.

Cada item vem com autor (nome, ou "BANCADA DO CEARÁ" etc.), número, tipo, local do gasto ("MUNICÍPIO (UF)", UF ou
"MÚLTIPLO"), função, subfunção e valores empenhado, liquidado e pago em texto brasileiro. O coletor grava o nome do autor
como veio: a ligação a deputado ou senador é de nucleo_identidades.py, nunca daqui.

Grava dados/emendas/<ano>.json: {coletadoEm, fonte, itens:[{codigo, ano, tipo, numero, autor, local, municipio, uf, funcao,
subfuncao, empenhado, liquidado, pago}]}. Valores em reais (float).

Anos encerrados (anterior ao passado, com arquivo) não são baixados de novo; o ano passado e o corrente são relidos inteiros
(o pago cresce). O arquivo de cada ano é gravado ao terminar o ano, então o prazo (ESTADUAIS_PRAZO_MIN) só perde o ano em curso.

Uso:
    PORTAL_TRANSPARENCIA_CHAVE=... python scripts/coletar_emendas.py [ano ...]
    PORTAL_TRANSPARENCIA_CHAVE=... python scripts/coletar_emendas.py --amostra   # regrava tests/fixtures/contratos/portal_transparencia_emendas.json
"""

import datetime as dt
import os
import re
import sys
import time
from pathlib import Path

import coleta_comum as comum

DADOS = Path(__file__).resolve().parent.parent / "dados" / "emendas"
URL = "https://api.portaldatransparencia.gov.br/api-de-dados/emendas"
FONTE = "https://portaldatransparencia.gov.br/emendas/consulta"
VARIAVEL = "PORTAL_TRANSPARENCIA_CHAVE"


def chave_do_ambiente() -> str:
    """A chave da variável de ambiente (Actions) ou, sem ela, da linha `VARIAVEL=...` do `.env` na raiz do repositório (local, fora do git)."""
    if os.environ.get(VARIAVEL, "").strip():
        return os.environ[VARIAVEL].strip()
    arq = Path(__file__).resolve().parent.parent / ".env"
    if arq.exists():
        for linha in arq.read_text(encoding="utf-8").splitlines():
            nome, _, valor = linha.partition("=")
            if nome.strip() == VARIAVEL:
                return valor.strip().strip("\"'")
    return ""
ANO_INICIAL = 2019   # legislatura 2019-2022 em diante
LIMITE_PAGINAS = 5000   # ~75 mil emendas por ano; mais que isso é laço na paginação
PAUSA = 0.7   # s entre páginas: o limite é 90 requisições/min de dia e mais alto na madrugada
# O Portal publica o município como "SANTOS - SP" (também "SANTOS (SP)"); o estado inteiro vem como "SÃO PAULO (UF)", sem município.
LOCAL = re.compile(r"^(?P<municipio>.+?)\s*(?:-\s*(?P<uf>[A-Z]{2})|\((?P<uf2>[A-Z]{2})\))$")


def destino(local: str | None) -> tuple[str | None, str | None]:
    """(município, UF) do local do gasto; (None, None) para estado inteiro, região, "Nacional" e "MÚLTIPLO"."""
    m = LOCAL.match(" ".join((local or "").split()))
    uf = m and (m.group("uf") or m.group("uf2"))
    return (m.group("municipio"), uf) if m and uf != "UF" else (None, None)


def compactar(i: dict) -> dict | None:
    codigo = str(i.get("codigoEmenda") or "").strip()
    autor = " ".join((i.get("autor") or i.get("nomeAutor") or "").split())
    if not codigo or not autor:
        return None
    local = " ".join((i.get("localidadeDoGasto") or "").split())
    municipio, uf = destino(local)
    item = {
        "codigo": codigo, "ano": i.get("ano"), "tipo": (i.get("tipoEmenda") or "").strip(), "numero": str(i.get("numeroEmenda") or "").strip(),
        "autor": autor, "local": local, "municipio": municipio, "uf": uf,
        "funcao": (i.get("funcao") or "").strip(), "subfuncao": (i.get("subfuncao") or "").strip(),
        "empenhado": comum.valor_br(i.get("valorEmpenhado")), "liquidado": comum.valor_br(i.get("valorLiquidado")),
        "pago": comum.valor_br(i.get("valorPago")),
    }
    return {k: v for k, v in item.items() if v not in (None, "")}


def chave_item(i: dict) -> tuple:
    return (i["codigo"], i.get("local"), i.get("funcao"), i.get("subfuncao"))


def coletar_ano(ano: int, chave: str, s=None, pausa: float = PAUSA) -> list[dict]:
    """Todas as páginas de um ano; linhas repetidas (mesma emenda, local e função) valem uma vez."""
    s = s or comum.sessao(1)
    itens: dict[tuple, dict] = {}
    for pagina in range(1, LIMITE_PAGINAS + 1):
        lista = comum.get(s, URL, params={"ano": ano, "pagina": pagina}, headers={"chave-api-dados": chave, "Accept": "application/json"}, timeout=60).json()
        if not lista:
            break
        for c in filter(None, map(compactar, lista)):
            itens[chave_item(c)] = c
        time.sleep(pausa)
    else:
        raise RuntimeError(f"paginação das emendas de {ano} não terminou")
    return sorted(itens.values(), key=lambda c: (c["codigo"], c.get("local", ""), c.get("funcao", ""), c.get("subfuncao", "")))


def coletar(chave: str, anos: list[int] | None = None, hoje: dt.date | None = None, s=None, pausa: float = PAUSA) -> None:
    hoje = hoje or dt.date.today()
    for ano in anos or range(ANO_INICIAL, hoje.year + 1):
        arquivo = DADOS / f"{ano}.json"
        if not anos and comum.ano_encerrado(ano, hoje, arquivo):
            continue
        try:
            itens = coletar_ano(ano, chave, s, pausa)
        except Exception as e:  # noqa: BLE001
            comum.avisar(f"emendas {ano}: {e}")
            continue
        if not itens:
            comum.avisar(f"emendas {ano}: a API não devolveu nada; arquivo anterior mantido")
            continue
        comum.salvar(arquivo, {"coletadoEm": hoje.isoformat(), "fonte": f"{FONTE}?ano={ano}", "itens": itens})
        print(f"Emendas {ano}: {len(itens)}")


AMOSTRA = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "contratos" / "portal_transparencia_emendas.json"
AMOSTRA_PAGINAS = 30   # páginas lidas atrás de um exemplo de cada forma


def _formas(i: dict) -> set[str]:
    """Formas do item que a amostra precisa cobrir: município, estado inteiro, "Nacional", Pix e bancada."""
    local, tipo = i.get("localidadeDoGasto") or "", i.get("tipoEmenda") or ""
    formas = {"municipio" if destino(local)[0] else "estado" if local.endswith("(UF)") else "outro"}
    if "Especiais" in tipo:
        formas.add("pix")
    if "Bancada" in tipo:
        formas.add("bancada")
    return formas


def gravar_amostra(chave: str, hoje: dt.date | None = None, s=None) -> None:
    """Grava a resposta crua da API (sem compactar) como amostra de contrato dos testes: um item de cada forma de `_formas`."""
    hoje = hoje or dt.date.today()
    s = s or comum.sessao(1)
    escolhidos: dict[str, dict] = {}
    for pagina in range(1, AMOSTRA_PAGINAS + 1):
        lista = comum.get(s, URL, params={"ano": hoje.year - 1, "pagina": pagina}, headers={"chave-api-dados": chave, "Accept": "application/json"}, timeout=60).json()
        if not lista:
            break
        for i in lista:
            for forma in _formas(i):
                escolhidos.setdefault(forma, i)
        if {"municipio", "estado", "outro", "pix", "bancada"} <= escolhidos.keys():
            break
        time.sleep(PAUSA)
    itens = list({i["codigoEmenda"]: i for i in escolhidos.values()}.values())
    if not itens:
        raise RuntimeError("a API não devolveu emendas para a amostra")
    comum.salvar(AMOSTRA, {"fonte": f"{URL}?ano={{ano}}&pagina={{pagina}}", "capturadoEm": hoje.isoformat(), "amostra": itens})
    print(f"Amostra gravada em {AMOSTRA} ({len(itens)} itens; formas: {', '.join(sorted(escolhidos))})")


def main() -> None:
    chave = chave_do_ambiente()
    if not chave:
        comum.avisar(f"emendas: {VARIAVEL} não definida; coleta pulada")
        return
    if sys.argv[1:] == ["--amostra"]:
        gravar_amostra(chave)
        return
    coletar(chave, [int(a) for a in sys.argv[1:]] or None)


if __name__ == "__main__":
    main()
