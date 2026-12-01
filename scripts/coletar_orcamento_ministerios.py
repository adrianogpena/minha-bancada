"""
Orçamento de cada ministério: empenhado, liquidado e pago por órgão superior e por órgão vinculado, pelo Portal da Transparência
(`/despesas/por-orgao`, com a chave de `coletar_emendas.chave_do_ambiente`). Sem chave, avisa e termina.

Grava dados/orcamento_ministerios/<ano>.json (vai para o git):
  {coletadoEm, fonte, itens: {codigoOrgaoSuperior: {nome, orgaos: [{codigo, nome, empenhado, liquidado, pago}]}}}
Só os órgãos superiores de `regras_ministerios.ORGAO_SUPERIOR`. Anos encerrados não são baixados de novo; o ano passado e o corrente são relidos.
A API não traz a dotação autorizada, só o que foi empenhado, liquidado e pago.

Uso:
    python scripts/coletar_orcamento_ministerios.py [ano ...]
    python scripts/coletar_orcamento_ministerios.py --amostra   # regrava tests/fixtures/contratos/portal_transparencia_orcamento_ministerios.json
"""

import datetime as dt
import sys
import time
from pathlib import Path

import coleta_comum as comum
import regras_ministerios
from coletar_emendas import VARIAVEL, chave_do_ambiente

DADOS = Path(__file__).resolve().parent.parent / "dados" / "orcamento_ministerios"
URL = "https://api.portaldatransparencia.gov.br/api-de-dados/despesas/por-orgao"
FONTE = "https://portaldatransparencia.gov.br/orgaos"
ANO_INICIAL = 2023   # governo atual começa em 1º de janeiro de 2023
LIMITE_PAGINAS = 20
PAUSA = 0.7   # s entre requisições: o limite é 90 por minuto de dia


def compactar(linha: dict) -> dict:
    return {"codigo": str(linha.get("codigoOrgao") or "").strip(), "nome": " ".join((linha.get("orgao") or "").split()),
            "empenhado": comum.valor_br(linha.get("empenhado")), "liquidado": comum.valor_br(linha.get("liquidado")),
            "pago": comum.valor_br(linha.get("pago"))}


def coletar_orgao_superior(ano: int, codigo: str, chave: str, s, pausa: float = PAUSA) -> dict | None:
    """{nome, orgaos} do órgão superior no ano (órgãos do maior ao menor valor pago), ou None se a API não devolveu nada."""
    orgaos, nome = {}, None
    for pagina in range(1, LIMITE_PAGINAS + 1):
        lista = comum.get(s, URL, params={"ano": ano, "orgaoSuperior": codigo, "pagina": pagina},
                          headers={"chave-api-dados": chave, "Accept": "application/json"}, timeout=60).json()
        if not lista:
            break
        for linha in lista:
            nome = nome or " ".join((linha.get("orgaoSuperior") or "").split())
            if str(linha.get("codigoOrgaoSuperior")) == codigo and linha.get("codigoOrgao"):
                orgaos[str(linha["codigoOrgao"])] = compactar(linha)
        time.sleep(pausa)
    else:
        raise RuntimeError(f"paginação do órgão {codigo} não terminou")
    if not orgaos:
        return None
    return {"nome": nome, "orgaos": sorted(orgaos.values(), key=lambda o: (-(o["pago"] or 0), o["codigo"]))}


def coletar(chave: str, anos: list[int] | None = None, hoje: dt.date | None = None, s=None, pausa: float = PAUSA) -> None:
    hoje = hoje or dt.date.today()
    s = s or comum.sessao(1)
    for ano in anos or range(ANO_INICIAL, hoje.year + 1):
        arquivo = DADOS / f"{ano}.json"
        if not anos and comum.ano_encerrado(ano, hoje, arquivo):
            continue
        itens = dict((comum.ler(arquivo) or {}).get("itens", {}))
        lidos = 0
        for codigo in sorted(set(regras_ministerios.ORGAO_SUPERIOR.values())):
            try:
                novo = coletar_orgao_superior(ano, codigo, chave, s, pausa)
            except Exception as e:  # noqa: BLE001
                comum.avisar(f"orçamento dos ministérios {ano}, órgão {codigo}: {e}; valor anterior mantido")
                continue
            if novo:
                itens[codigo] = novo
                lidos += 1
        if not lidos:
            comum.avisar(f"orçamento dos ministérios {ano}: a API não devolveu nada; arquivo anterior mantido")
            continue
        comum.salvar(arquivo, {"coletadoEm": hoje.isoformat(), "fonte": FONTE, "itens": dict(sorted(itens.items()))})
        print(f"Orçamento dos ministérios {ano}: {lidos} órgãos superiores lidos, {len(itens)} guardados")


AMOSTRA = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "contratos" / "portal_transparencia_orcamento_ministerios.json"


def gravar_amostra(chave: str, hoje: dt.date | None = None, s=None) -> None:
    """Grava a resposta crua da API para um órgão superior (os 2 primeiros órgãos) como amostra de contrato dos testes."""
    hoje = hoje or dt.date.today()
    s = s or comum.sessao(1)
    lista = comum.get(s, URL, params={"ano": hoje.year - 1, "orgaoSuperior": "26000", "pagina": 1},
                      headers={"chave-api-dados": chave, "Accept": "application/json"}, timeout=60).json()
    if not lista:
        raise RuntimeError("a API não devolveu órgãos para a amostra")
    comum.salvar(AMOSTRA, {"fonte": f"{URL}?ano={{ano}}&orgaoSuperior=26000&pagina=1", "capturadoEm": hoje.isoformat(), "amostra": lista[:2]})
    print(f"Amostra gravada em {AMOSTRA}")


def main() -> None:
    chave = chave_do_ambiente()
    if not chave:
        comum.avisar(f"orçamento dos ministérios: {VARIAVEL} não definida; coleta pulada")
        return
    if sys.argv[1:] == ["--amostra"]:
        gravar_amostra(chave)
        return
    coletar(chave, [int(a) for a in sys.argv[1:]] or None)


if __name__ == "__main__":
    main()
