"""Ponte com dados/transferegov/:
  especiais/<ano>.json  {coletadoEm, fonte, planos:[{id, codigo, emenda, ano, situacao, aceite, beneficiario, custeio, investimento, areas, objeto,
                        executores:[{id, cnpj, nome, objeto, custeio, investimento}]}]}
  beneficiarios.json    {coletadoEm, fonte, itens:{<id>: {nome, uf, cnpj}}}
  pagamentos.json       {coletadoEm, fonte, planos:{<id plano>: {relatorios, total, n, ultimo, favorecidos, pessoasFisicas}}}
  atualizacao.json      {atualizadoEm, coletadoEm}: só sai (vem do estado do coletor); não é migrado, então a primeira coleta depois da
                        migração relê os planos uma vez."""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.federal.transferegov import FONTE_ID, FONTE_ID_PAGAMENTOS, PAGAMENTOS, RECURSOS, URL, beneficiario_registro, pagamento_registro, plano_registro
from nucleo.armazem import Armazem
from nucleo.esquemas import Fornecedor, Transferencia

ARQUIVOS = ["transferegov/especiais/*.json", "transferegov/beneficiarios.json", "transferegov/pagamentos.json", "transferegov/atualizacao.json"]
PASTA = "transferegov"


def _ler(arq: Path) -> dict:
    return json.loads(arq.read_text(encoding="utf-8"))


def migrar(dados: Path) -> Iterator[Transferencia | Fornecedor]:
    raiz = Path(dados) / "transferegov"
    for arq in sorted((raiz / "especiais").glob("*.json")):
        corpo = _ler(arq)
        for p in corpo.get("planos", []):
            yield plano_registro(p, corpo.get("coletadoEm"))
    if (raiz / "beneficiarios.json").exists():
        corpo = _ler(raiz / "beneficiarios.json")
        for ident, b in (corpo.get("itens") or {}).items():
            yield beneficiario_registro(ident, b, corpo.get("coletadoEm"))
    if (raiz / "pagamentos.json").exists():
        corpo = _ler(raiz / "pagamentos.json")
        for plano, r in (corpo.get("planos") or {}).items():
            yield pagamento_registro(plano, r, corpo.get("coletadoEm"))


def _gravar(caminho: Path, corpo: dict) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(corpo, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def _limpo(d: dict) -> dict:
    return {k: v for k, v in d.items() if v not in (None, "", [])}


def exportar(base: Path, destino: Path) -> None:
    armazem = Armazem(Path(base))
    raiz = Path(destino) / "transferegov"
    for ano in armazem.anos(PASTA, "transferencia"):
        registros = [r for r in armazem.ler_modelos(PASTA, Transferencia, ano) if r.fonte_id == FONTE_ID]
        if not registros:
            continue
        planos = []
        for r in registros:
            d = r.detalhes
            planos.append(_limpo({"id": int(r.id_fonte), "codigo": d.get("codigo"), "emenda": r.origem, "ano": r.ano, "situacao": d.get("situacao"),
                                  "aceite": r.data, "beneficiario": d.get("beneficiario"), "custeio": d.get("custeio"),
                                  "investimento": d.get("investimento"), "areas": d.get("areas"), "objeto": r.finalidade,
                                  "executores": d.get("executores")}))
        planos.sort(key=lambda p: p["id"])
        _gravar(raiz / "especiais" / f"{ano}.json", {"coletadoEm": max(r.detalhes.get("coletadoEm", "") for r in registros),
                                                      "fonte": f"{URL}/{RECURSOS['planos']}", "planos": planos})
    bens = list(armazem.ler_modelos(PASTA, Fornecedor))
    if bens:
        itens = {r.id_fonte: _limpo({"nome": r.nome, "uf": r.detalhes.get("uf"), "cnpj": r.documento}) for r in bens}
        _gravar(raiz / "beneficiarios.json", {"coletadoEm": max(r.detalhes.get("coletadoEm", "") for r in bens),
                                              "fonte": f"{URL}/{RECURSOS['beneficiarios']}", "itens": dict(sorted(itens.items()))})
    pagos = [r for r in armazem.ler_modelos(PASTA, Transferencia) if r.fonte_id == FONTE_ID_PAGAMENTOS]
    if pagos:
        planos = {r.id_fonte: _limpo({**{k: v for k, v in r.detalhes.items() if k != "coletadoEm"}, "total": r.valor}) for r in pagos}
        _gravar(raiz / "pagamentos.json", {"coletadoEm": max(r.detalhes.get("coletadoEm", "") for r in pagos),
                                           "fonte": f"{URL}/{PAGAMENTOS['documentos']}", "planos": dict(sorted(planos.items()))})
    estado = armazem.estado(PASTA)
    if estado.get("atualizadoEm"):
        _gravar(raiz / "atualizacao.json", {"atualizadoEm": estado["atualizadoEm"], "coletadoEm": estado.get("coletadoEm")})
