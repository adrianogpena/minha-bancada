"""
Obras e projetos de investimento por UF (ObrasGov, cadastro federal de investimentos), da API pública sem chave.

Fonte: https://api-publica.obrasgov.gestao.gov.br/obras/ (OpenAPI em /obras/openapi.json). `projeto-investimento?uf_principal=XX&situacao=Paralisada`,
até 200 por página. Para cada UF: o total de cada situação (consulta com `tamanho_da_pagina=1`, só o `total_items`) e os itens completos só das
situações Paralisada e Inacabada. A fonte não tem autor nem parlamentar: a obra não é ligada a político.

Grava dados/obras/<UF>.json: {coletadoEm, fonte, totais: {situação: n}, itens: [{id, nome, situacao, inicioPrevisto?, fimPrevisto?,
inicioEfetivo?, orgao?, cnpjOrgao?, executores: [{nome, cnpj?}], valorPrevisto?}]}. CNPJ só dígitos e com dígito verificador
(nucleo_fornecedores.documento; CPF não se grava); datas ISO; valor = soma de vl_investimento_previsto.

Uma UF cujo arquivo foi coletado há menos de `DIAS_RELER` dias não é lida de novo. Prazo total pela variável OBRAS_PRAZO_MIN (minutos; vazio =
sem prazo). UF incompleta (falha, filtro que não confere, prazo) mantém o arquivo anterior.

Uso:
    python scripts/coletar_obras.py [UF ...]
"""

import datetime as dt
import os
import sys
import time

import coleta_comum as comum
import nucleo_fornecedores

DADOS = comum.RAIZ / "dados" / "obras"
BASE = "https://api-publica.obrasgov.gestao.gov.br/obras/"
URL = BASE + "projeto-investimento"
UFS = ["AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR",
       "RS", "SC", "SE", "SP", "TO"]
SITUACOES = ["Cadastrada", "Cancelada", "Concluída", "Em execução", "Inacabada", "Paralisada"]
SITUACOES_LISTADAS = ["Paralisada", "Inacabada"]
TAMANHO = 200   # máximo da API (201 dá 422)
PAUSA = 0.3
DIAS_RELER = 7
LIMITE_BYTES = 15 * 1024 * 1024


class Incompleta(RuntimeError):
    pass


class Prazo:
    def __init__(self, minutos: float | None):
        self.fim = time.monotonic() + minutos * 60 if minutos else None

    def checar(self) -> None:
        if self.fim is not None and time.monotonic() > self.fim:
            raise Incompleta("prazo de coleta esgotado")


def consultar(s, uf: str, situacao: str, pagina: int, tamanho: int) -> dict:
    r = s.get(URL, params={"uf_principal": uf, "situacao": situacao, "pagina": pagina, "tamanho_da_pagina": tamanho}, timeout=60)
    r.raise_for_status()
    time.sleep(PAUSA)
    return r.json()


def _data(valor) -> str | None:
    return comum.data_iso(valor)


def _cnpj(bruto) -> str | None:
    doc = nucleo_fornecedores.documento(bruto)
    return doc[1] if doc and doc[0] == "cnpj" else None


def compactar(obra: dict) -> dict | None:
    """Item gravado de uma obra da API, ou None sem id ou nome."""
    ident, nome = (obra.get("id_projeto_investimento") or "").strip(), " ".join((obra.get("desc_nome") or "").split())
    if not ident or not nome:
        return None
    valores = [v["vl_investimento_previsto"] for v in obra.get("investimentos_previstos") or [] if isinstance(v.get("vl_investimento_previsto"), (int, float))]
    executores = []
    for e in obra.get("executores") or []:
        n = " ".join((e.get("organizacao_executor") or "").split())
        if n:
            executores.append({k: v for k, v in {"nome": n, "cnpj": _cnpj(e.get("cnpj_executor"))}.items() if v})
    item = {"id": ident, "nome": nome, "situacao": obra.get("situacao"), "inicioPrevisto": _data(obra.get("dt_inicial_prevista")),
            "fimPrevisto": _data(obra.get("dt_final_prevista")), "inicioEfetivo": _data(obra.get("dt_inicial_efetiva")),
            "orgao": " ".join((obra.get("organizacao_resp") or "").split()), "cnpjOrgao": _cnpj(obra.get("cnpj_organizacao_resp")),
            "executores": executores, "valorPrevisto": round(sum(valores), 2) if valores else None}
    return {k: v for k, v in item.items() if v not in (None, "") or k == "executores"}


def coletar_uf(s, uf: str, prazo: Prazo, hoje: dt.date) -> dict:
    totais = {}
    for situacao in SITUACOES:
        prazo.checar()
        totais[situacao] = int(consultar(s, uf, situacao, 1, 1)["total_items"])
    itens = {}
    for situacao in SITUACOES_LISTADAS:
        pagina, paginas = 1, 1
        while pagina <= paginas:
            prazo.checar()
            r = consultar(s, uf, situacao, pagina, TAMANHO)
            paginas = int(r.get("total_pages") or 0)
            for obra in r.get("data") or []:
                if obra.get("situacao") != situacao or obra.get("uf_principal") != uf:
                    raise Incompleta(f"{uf} {situacao}: o filtro da API não valeu (veio {obra.get('uf_principal')} {obra.get('situacao')})")
                item = compactar(obra)
                if item:
                    itens[item["id"]] = item
            pagina += 1
        achados = sum(1 for i in itens.values() if i["situacao"] == situacao)
        if achados != totais[situacao]:
            raise Incompleta(f"{uf} {situacao}: {achados} itens lidos, a API informou {totais[situacao]}")
    return {"coletadoEm": hoje.isoformat(), "fonte": URL, "totais": totais, "itens": sorted(itens.values(), key=lambda i: i["id"])}


def cortar_executores(saida: dict) -> None:
    for obra in saida["itens"]:
        obra["executores"] = obra["executores"][:1]


def recente(arquivo, hoje: dt.date) -> bool:
    antigo = comum.ler(arquivo, None)
    em = comum.data_iso((antigo or {}).get("coletadoEm"))
    return bool(em) and (hoje - dt.date.fromisoformat(em)).days < DIAS_RELER


def coletar(ufs=None, hoje: dt.date | None = None, s=None, prazo: Prazo | None = None) -> None:
    hoje = hoje or dt.date.today()
    s = s or comum.sessao(1)
    if prazo is None:
        minutos = os.environ.get("OBRAS_PRAZO_MIN")
        prazo = Prazo(float(minutos) if minutos else None)
    for uf in ufs or UFS:
        arquivo = DADOS / f"{uf}.json"
        if recente(arquivo, hoje):
            print(f"Obras {uf}: coletada há menos de {DIAS_RELER} dias")
            continue
        try:
            saida = coletar_uf(s, uf, prazo, hoje)
        except Exception as e:  # noqa: BLE001
            comum.avisar(f"obras {uf}: {e}; arquivo anterior mantido")
            if isinstance(e, Incompleta) and "prazo" in str(e):
                return
            continue
        comum.salvar(arquivo, saida)
        print(f"Obras {uf}: {saida['totais']}, {len(saida['itens'])} listadas")
    tamanho = sum(a.stat().st_size for a in DADOS.glob("*.json")) if DADOS.exists() else 0
    if tamanho > LIMITE_BYTES:
        for a in DADOS.glob("*.json"):
            saida = comum.ler(a)
            cortar_executores(saida)
            comum.salvar(a, saida)
        comum.avisar(f"obras: {tamanho} bytes passa de 15 MB; executores cortados ao primeiro")


def main() -> None:
    desconhecidas = [u for u in sys.argv[1:] if u not in UFS]
    if desconhecidas:
        sys.exit(__doc__)
    coletar(sys.argv[1:] or None)


if __name__ == "__main__":
    main()
