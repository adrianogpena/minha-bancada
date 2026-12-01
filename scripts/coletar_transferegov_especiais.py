"""
Emendas Pix (Transferências Especiais) pelo Transferegov: plano de ação, beneficiário (o ente que recebe) e executores (quem
aplica a verba, com CNPJ, objeto e valores), pela API de dados abertos nova do módulo.

Fonte: https://api-publica.transferegov.gestao.gov.br/especiais (FastAPI, sem chave, esquema em /especiais/openapi.json). O host
antigo (api.transferegov.gestao.gov.br) foi desativado na migração e devolve bloqueio do Cloudflare. A API pagina com `pagina` (a
partir de 1) e `tamanho_da_pagina` (máximo 200) e responde {data, total_pages, total_items}; `/data-atualizacao` diz quando a
carga foi renovada pela última vez.

A ligação com a emenda do Portal da Transparência é pelo código: `numero_emenda_parlamentar_plano_acao` (12 dígitos, ex.
202027070006) é o `codigoEmenda` de dados/emendas/<ano>.json. O nome do parlamentar não é guardado aqui (vive em
dados/emendas/ e no núcleo); a ligação a pessoa é de nucleo_identidades.py, nunca daqui.

Grava em dados/transferegov/:
  especiais/<ano>.json  {coletadoEm, fonte, planos:[{id, codigo, emenda, ano, situacao, aceite, beneficiario, custeio, investimento,
                        areas, objeto, executores:[{id, cnpj, nome, objeto, custeio, investimento}]}]}  (ano do plano de ação)
  beneficiarios.json    {coletadoEm, fonte, itens:{<id_beneficiario>: {nome, uf, cnpj}}}
  atualizacao.json      {atualizadoEm, coletadoEm}; gravado por último. Se a data da API não mudou desde a última coleta, nada é baixado.
Valores em reais (float), datas em ISO, CNPJ só dígitos e válido (nucleo_fornecedores.documento).

Pagamentos e favorecidos finais vêm dos relatórios de gestão que o executor envia: `relatorios-gestao-novos-especiais` (um por plano e
executor) e `relatorios-gestao-documento-liquidacao-especiais` (cada documento pago, com quem recebeu). Rascunho ("Em elaboração") fica de
fora. Gravados somados por plano e favorecido em pagamentos.json:
  {coletadoEm, fonte, planos:{<id_plano_acao>: {relatorios:[id], total, n, ultimo, favorecidos:[{nome, cnpj, valor, n}],
                                                 pessoasFisicas?:{n, valor}}}}
Pessoa física não tem nome nem documento gravados, só a soma. As duas tabelas são lidas inteiras (~700 páginas, ~10 min), por isso só a
cada RENOVAR_DIAS dias.

Uso:
    python scripts/coletar_transferegov_especiais.py            # coleta (pula se a API não foi renovada)
    python scripts/coletar_transferegov_especiais.py --forcar   # coleta mesmo sem renovação (planos e pagamentos)
    python scripts/coletar_transferegov_especiais.py --amostra  # regrava tests/fixtures/contratos/transferegov_especiais.json
"""

import datetime as dt
import sys
import time
from collections import defaultdict
from pathlib import Path

import coleta_comum as comum
import nucleo_fornecedores

DADOS = comum.RAIZ / "dados" / "transferegov"
URL = "https://api-publica.transferegov.gestao.gov.br/especiais"
FONTE = "https://www.gov.br/transferegov/pt-br/ferramentas-gestao/api-de-dados-abertos-transferegov.br"
AMOSTRA = comum.RAIZ / "tests" / "fixtures" / "contratos" / "transferegov_especiais.json"
TAMANHO = 200
PAUSA = 0.3   # s entre páginas; a API não publica limite, ~300 páginas por tabela
LIMITE_PAGINAS = 2000   # ~59 mil planos / 200 = 295; mais que isso é laço na paginação
RENOVAR_DIAS = 14   # intervalo entre leituras dos pagamentos
RASCUNHO = "Em elaboração"
PAGAMENTOS = {"relatorios": "relatorios-gestao-novos-especiais", "documentos": "relatorios-gestao-documento-liquidacao-especiais"}
RECURSOS = {"planos": "planos-acao-especiais", "beneficiarios": "beneficiarios-especiais", "executores": "executores-especiais"}


def texto(v) -> str:
    return " ".join(str(v or "").split())


def limpar(item: dict) -> dict:
    return {k: v for k, v in item.items() if v not in (None, "", [])}


def cnpj(bruto) -> str | None:
    doc = nucleo_fornecedores.documento(bruto)
    return doc[1] if doc and doc[0] == "cnpj" else None


def compactar_plano(p: dict) -> dict | None:
    if p.get("id_plano_acao") is None:
        return None
    return limpar({
        "id": p["id_plano_acao"], "codigo": texto(p.get("codigo_plano_acao")), "emenda": texto(p.get("numero_emenda_parlamentar_plano_acao")),
        "ano": p.get("ano_plano_acao"), "situacao": texto(p.get("situacao_plano_acao")), "aceite": p.get("data_aceite_plano_acao"),
        "beneficiario": p.get("id_beneficiario"), "custeio": comum.valor_br(p.get("valor_custeio_plano_acao")),
        "investimento": comum.valor_br(p.get("valor_investimento_plano_acao")),
        "areas": texto(p.get("codigo_descricao_areas_politicas_publicas_plano_acao")), "objeto": texto(p.get("nome_objeto")),
    })


def compactar_executor(e: dict) -> dict | None:
    if e.get("id_executor") is None or e.get("id_plano_acao") is None:
        return None
    return limpar({
        "id": e["id_executor"], "plano": e["id_plano_acao"], "cnpj": cnpj(e.get("cnpj_executor")), "nome": texto(e.get("nome_executor")),
        "objeto": texto(e.get("objeto_executor")), "custeio": comum.valor_br(e.get("vl_custeio_executor")),
        "investimento": comum.valor_br(e.get("vl_investimento_executor")),
    })


def compactar_beneficiario(b: dict) -> dict | None:
    if b.get("id_beneficiario") is None:
        return None
    return limpar({"nome": texto(b.get("nome_beneficiario")), "uf": texto(b.get("uf_beneficiario")), "cnpj": cnpj(b.get("cnpj_beneficiario"))})


def compactar_relatorio(r: dict) -> dict | None:
    if r.get("id_relatorio_gestao_novo") is None or r.get("id_plano_acao") is None or texto(r.get("situacao_relatorio_gestao_novo")) == RASCUNHO:
        return None
    return {"id": r["id_relatorio_gestao_novo"], "plano": r["id_plano_acao"]}


def compactar_documento(d: dict) -> dict | None:
    """Um documento pago. De pessoa física só saem o valor e a data: nome e documento não são lidos."""
    valor = comum.valor_br(d.get("vl_pagamento_relatorio_gestao_dl"))
    if d.get("id_relatorio_gestao_novo") is None or valor is None:
        return None
    item = {"relatorio": d["id_relatorio_gestao_novo"], "valor": valor, "data": d.get("dt_pagamento_relatorio_gestao_dl")}
    if texto(d.get("tp_doc_recebedor_relatorio_gestao_dl")).upper() == "CPF":
        return limpar({**item, "pessoaFisica": True})
    return limpar({**item, "cnpj": cnpj(d.get("tx_identificacao_recebedor_mascarado_relatorio_gestao_dl")),
                   "nome": texto(d.get("tx_nome_recebedor_relatorio_gestao_dl"))})


def somar_pagamentos(relatorios: list[dict], documentos: list[dict]) -> dict[int, dict]:
    """{id do plano: resumo}. O favorecido é o CNPJ (sem ele, o nome padronizado); o nome é o do documento mais recente. Documento de
    relatório que ficou de fora é descartado."""
    plano_de = {r["id"]: r["plano"] for r in relatorios}
    por_plano = defaultdict(list)
    for d in documentos:
        if d["relatorio"] in plano_de:
            por_plano[plano_de[d["relatorio"]]].append(d)
    saida = {}
    for plano, docs in sorted(por_plano.items()):
        favorecidos: dict[str, dict] = {}
        for d in sorted((d for d in docs if not d.get("pessoaFisica")), key=lambda d: (d.get("data", ""), d.get("nome", ""))):
            f = favorecidos.setdefault(d.get("cnpj") or nucleo_fornecedores.nome_chave(d.get("nome", "")), {"valor": 0.0, "n": 0})
            f.update({k: d[k] for k in ("nome", "cnpj") if d.get(k)})
            f["valor"] = round(f["valor"] + d["valor"], 2)
            f["n"] += 1
        fisicas = [d["valor"] for d in docs if d.get("pessoaFisica")]
        saida[plano] = limpar({
            "relatorios": sorted({d["relatorio"] for d in docs}), "total": round(sum(d["valor"] for d in docs), 2), "n": len(docs),
            "ultimo": max(d.get("data", "") for d in docs),
            "favorecidos": sorted(favorecidos.values(), key=lambda f: (-f["valor"], f.get("nome", ""))),
            "pessoasFisicas": {"n": len(fisicas), "valor": round(sum(fisicas), 2)} if fisicas else None,
        })
    return saida


def paginas(s, recurso: str, pausa: float = PAUSA):
    """Itens crus de todas as páginas de um recurso, até `total_pages`."""
    total = 1
    for pagina in range(1, LIMITE_PAGINAS + 1):
        r = comum.get(s, f"{URL}/{recurso}", params={"pagina": pagina, "tamanho_da_pagina": TAMANHO}, timeout=60).json()
        total = r.get("total_pages") or 1
        yield from r.get("data") or []
        if pagina >= total:
            return
        time.sleep(pausa)
    raise RuntimeError(f"paginação de {recurso} não terminou")


def atualizacao_da_api(s) -> str:
    return texto(comum.get(s, f"{URL}/data-atualizacao", timeout=60).json().get("data_ultima_atualizacao"))


def montar(planos: list[dict], executores: list[dict]) -> dict[int, list[dict]]:
    """{ano: [plano com seus executores]}; plano sem ano vai para ano 0 não é gravado; executor sem plano é descartado."""
    por_plano = defaultdict(list)
    for e in executores:
        por_plano[e.pop("plano")].append(e)
    anos = defaultdict(list)
    for p in planos:
        ex = sorted(por_plano.get(p["id"], []), key=lambda e: e["id"])
        anos[p.get("ano") or 0].append({**p, **({"executores": ex} if ex else {})})
    return {a: sorted(v, key=lambda p: p["id"]) for a, v in anos.items() if a}


def coletar(forcar: bool = False, hoje: dt.date | None = None, s=None, pausa: float = PAUSA) -> bool:
    hoje = hoje or dt.date.today()
    s = s or comum.sessao(1)
    try:
        atual = atualizacao_da_api(s)
    except Exception as e:  # noqa: BLE001
        comum.avisar(f"transferegov especiais: data de atualização: {e}")
        return False
    anterior = (comum.ler(DADOS / "atualizacao.json", {}) or {}).get("atualizadoEm")
    if atual and atual == anterior and not forcar:
        print(f"Transferegov especiais: API sem renovação desde {atual}; nada a baixar")
        return False
    try:
        beneficiarios = {b["id_beneficiario"]: c for b in paginas(s, RECURSOS["beneficiarios"], pausa) if (c := compactar_beneficiario(b))}
        planos = [c for c in map(compactar_plano, paginas(s, RECURSOS["planos"], pausa)) if c]
        executores = [c for c in map(compactar_executor, paginas(s, RECURSOS["executores"], pausa)) if c]
    except Exception as e:  # noqa: BLE001
        comum.avisar(f"transferegov especiais: {e}; arquivos anteriores mantidos")
        return False
    if not planos:
        comum.avisar("transferegov especiais: a API não devolveu planos; arquivos anteriores mantidos")
        return False
    for ano, itens in montar(planos, executores).items():
        comum.salvar(DADOS / "especiais" / f"{ano}.json", {"coletadoEm": hoje.isoformat(), "fonte": f"{URL}/planos-acao-especiais", "planos": itens})
    comum.salvar(DADOS / "beneficiarios.json", {"coletadoEm": hoje.isoformat(), "fonte": f"{URL}/beneficiarios-especiais",
                                                "itens": {str(k): v for k, v in sorted(beneficiarios.items())}})
    comum.salvar(DADOS / "atualizacao.json", {"atualizadoEm": atual, "coletadoEm": hoje.isoformat()})
    print(f"Transferegov especiais: {len(planos)} planos, {len(executores)} executores, {len(beneficiarios)} beneficiários (API de {atual})")
    return True


def coletar_pagamentos(forcar: bool = False, hoje: dt.date | None = None, s=None, pausa: float = PAUSA) -> bool:
    hoje = hoje or dt.date.today()
    arquivo = DADOS / "pagamentos.json"
    antes = (comum.ler(arquivo, {}) or {}).get("coletadoEm")
    if antes and not forcar and (hoje - dt.date.fromisoformat(antes)).days < RENOVAR_DIAS:
        print(f"Transferegov pagamentos: lidos em {antes}; próxima leitura {RENOVAR_DIAS} dias depois")
        return False
    s = s or comum.sessao(1)
    try:
        relatorios = [c for c in map(compactar_relatorio, paginas(s, PAGAMENTOS["relatorios"], pausa)) if c]
        documentos = [c for c in map(compactar_documento, paginas(s, PAGAMENTOS["documentos"], pausa)) if c]
    except Exception as e:  # noqa: BLE001
        comum.avisar(f"transferegov pagamentos: {e}; arquivo anterior mantido")
        return False
    planos = somar_pagamentos(relatorios, documentos)
    if not planos:
        comum.avisar("transferegov pagamentos: a API não devolveu documentos; arquivo anterior mantido")
        return False
    comum.salvar(arquivo, {"coletadoEm": hoje.isoformat(), "fonte": f"{URL}/{PAGAMENTOS['documentos']}",
                           "planos": {str(k): v for k, v in planos.items()}})
    print(f"Transferegov pagamentos: {len(documentos)} documentos em {len(planos)} planos")
    return True


def gravar_amostra(hoje: dt.date | None = None, s=None, itens: int = 3) -> None:
    """Grava a resposta crua da API (primeiros itens de cada recurso, sem compactar) como amostra de contrato dos testes."""
    hoje = hoje or dt.date.today()
    s = s or comum.sessao(1)
    amostra = {"dataAtualizacao": atualizacao_da_api(s)}
    for nome, recurso in RECURSOS.items():
        r = comum.get(s, f"{URL}/{recurso}", params={"pagina": 1, "tamanho_da_pagina": itens}, timeout=60).json()
        if not r.get("data"):
            raise RuntimeError(f"a API não devolveu {recurso} para a amostra")
        amostra[nome] = r["data"][:itens]
    for nome, recurso in PAGAMENTOS.items():
        filtros = [{}] if nome == "relatorios" else [{}, {"tp_doc_recebedor_relatorio_gestao_dl": "CPF"}]
        amostra[nome] = []
        for filtro in filtros:
            r = comum.get(s, f"{URL}/{recurso}", params={"pagina": 1, "tamanho_da_pagina": itens, **filtro}, timeout=60).json()
            if not r.get("data"):
                raise RuntimeError(f"a API não devolveu {recurso} para a amostra")
            amostra[nome] += r["data"][:itens]
    for d in amostra["documentos"]:   # a amostra vai para o git: sem dados de pessoa física
        if d.get("tp_doc_recebedor_relatorio_gestao_dl") == "CPF":
            d.update(tx_nome_recebedor_relatorio_gestao_dl="PESSOA FÍSICA", tx_identificacao_recebedor_mascarado_relatorio_gestao_dl="***000000**",
                     tx_descricao_relatorio_gestao_dl="Pagamento")
    comum.salvar(AMOSTRA, {"fonte": f"{URL}/<recurso>?pagina=1&tamanho_da_pagina={itens}", "capturadoEm": hoje.isoformat(), "amostra": amostra})
    print(f"Amostra gravada em {AMOSTRA}")


def main() -> None:
    args = sys.argv[1:]
    if args == ["--amostra"]:
        gravar_amostra()
    else:
        coletar(forcar="--forcar" in args)
        coletar_pagamentos(forcar="--forcar" in args)


if __name__ == "__main__":
    main()
