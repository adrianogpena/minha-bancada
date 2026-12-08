"""
Emendas parlamentares de cada deputado e senador: site/dados/emendas/<pessoa>.json, a partir de `nucleo["emendas"]`
(nucleo_identidades.ligar_emendas, que lê dados/emendas/<ano>.json do coletar_emendas.py). Sem internet.

Arquivo da pessoa: {anos:[{ano, n, empenhado, liquidado, pago}] (mais recente primeiro),
funcoes:[{nome, n, empenhado, pago}] (totais por área, a função orçamentária como o Portal publica; do maior empenhado ao menor),
municipios:[{nome, uf, ibge, empenhado, pago, n, pixEmpenhado, pixPago, pixN}] (todos os destinos, do maior valor empenhado ao menor; `ibge` só
quando o nome casa com o município, e é o que o mapa do site usa; os campos pix* só nas emendas Pix), itens:[{codigo, ano, tipo, numero, local,
funcao, subfuncao, empenhado, liquidado, pago}]}. Valores em reais; o link da fonte de cada ano é montado no site.

Emenda Pix é a emenda individual de "Transferências Especiais" (a verba vai direto ao caixa do município, sem convênio).
O código IBGE vem de dados/municipios_nomes.json (atualizar_municipios_ibge.py --nomes).

Cada emenda Pix ganha `planos` quando o Transferegov tem plano de ação com o código dela (dados/transferegov/, coletar_transferegov_especiais.py):
[{situacao, objeto, beneficiario, executores:[{nome, cnpj}], pagamentos?}]. A ligação é pelo código de 12 dígitos (`emenda` do plano = `codigo` da emenda), sem nome.
`pagamentos` (do relatório de gestão, ligado pelo id do plano): {relatorios, total, n, ultimo, nFavorecidos, favorecidos (os
FAVORECIDOS_EXIBIDOS maiores), pessoasFisicas?}.
"""

from collections import defaultdict
from pathlib import Path

from gerar import apoio as coletar_emendas
from gerar import apoio as comum
from gerar import municipios_ibge as ibge_nomes

NOMES = comum.RAIZ / "dados" / "municipios_nomes.json"
TRANSFEREGOV = comum.RAIZ / "dados" / "transferegov"
FAVORECIDOS_EXIBIDOS = 5
CAMPOS_ITEM = ("codigo", "ano", "tipo", "numero", "local", "funcao", "subfuncao", "empenhado", "liquidado", "pago", "planos")


# (UF, nome como o Portal da Transparência escreve, sem acento) -> nome do TSE (sem acento), para o que o IBGE e o TSE grafam diferente
GRAFIAS_PORTAL = {
    ("SP", "embu"): "embu das artes", ("RJ", "trajano de morais"): "trajano de moraes", ("RS", "santana do livramento"): "sant ana do livramento",
    ("PE", "iguaraci"): "iguaracy", ("BA", "muquem de sao francisco"): "muquem do sao francisco", ("MT", "poxoreo"): "poxoreu",
    ("BA", "santa teresinha"): "santa terezinha", ("CE", "itapage"): "itapaje", ("RN", "ares"): "arez", ("RN", "acu"): "assu",
    ("SE", "gracho cardoso"): "graccho cardoso", ("SP", "florinia"): "florinea", ("RN", "presidente juscelino"): "serra caiada",
    ("RN", "augusto severo"): "campo grande", ("TO", "fortaleza do tabocao"): "tabocao",
}


def indice_municipios(nomes: dict) -> dict:
    """{(UF, nome sem acento): código IBGE}, com as grafias do TSE, as do IBGE (ibge_nomes.AJUSTES) e as do Portal (GRAFIAS_PORTAL)."""
    indice = {(uf, ibge_nomes.chave(nome)): cod for cod, (uf, nome) in nomes.items()}
    for (uf, tse), ibge in ibge_nomes.AJUSTES.items():
        if (uf, tse) in indice:
            indice.setdefault((uf, ibge), indice[(uf, tse)])
    for (uf, portal), tse in GRAFIAS_PORTAL.items():
        if (uf, tse) in indice:
            indice.setdefault((uf, portal), indice[(uf, tse)])
    return indice


def por_funcao(itens: list[dict]) -> list[dict]:
    """Totais por função orçamentária (Saúde, Educação...). Sem função, o rótulo é "Sem área informada"."""
    grupos = defaultdict(list)
    for i in itens:
        grupos[i.get("funcao") or "Sem área informada"].append(i)
    return sorted(({"nome": f, "n": len(x), "empenhado": soma(x, "empenhado"), "pago": soma(x, "pago")} for f, x in grupos.items()),
                  key=lambda f: (-f["empenhado"], f["nome"]))


def eh_pix(tipo: str) -> bool:
    return "transferencias especiais" in ibge_nomes.chave(tipo or "")


def soma(itens: list[dict], campo: str) -> float:
    return round(sum(i.get(campo) or 0 for i in itens), 2)


def planos_por_emenda(pasta: Path | None = None) -> dict[str, list[dict]]:
    """{código da emenda: [plano resumido]} dos planos de ação das transferências especiais; vazio sem a coleta."""
    pasta = pasta or TRANSFEREGOV
    benef = (comum.ler(pasta / "beneficiarios.json", {}) or {}).get("itens", {})
    pagos = (comum.ler(pasta / "pagamentos.json", {}) or {}).get("planos", {})
    saida = defaultdict(list)
    for arq in sorted((pasta / "especiais").glob("[0-9]*.json")):
        for p in (comum.ler(arq, {}) or {}).get("planos", []):
            if not p.get("emenda"):
                continue
            plano = {"situacao": p.get("situacao"), "objeto": p.get("objeto"), "beneficiario": (benef.get(str(p.get("beneficiario"))) or {}).get("nome"),
                     "executores": [{k: e[k] for k in ("nome", "cnpj") if e.get(k)} for e in p.get("executores", [])]}
            pg = pagos.get(str(p.get("id")))
            if pg:
                plano["pagamentos"] = {**pg, "nFavorecidos": len(pg.get("favorecidos", [])),
                                       "favorecidos": pg.get("favorecidos", [])[:FAVORECIDOS_EXIBIDOS]}
            saida[p["emenda"]].append({k: v for k, v in plano.items() if v})
    return dict(saida)


def construir(emendas: list[dict], nomes: dict | None = None, planos: dict | None = None) -> dict[str, dict]:
    """{pessoa: arquivo}. `emendas`: itens ligados, cada um com `pessoa`; `nomes`: {código IBGE: [UF, nome]}; `planos`: planos_por_emenda()."""
    indice = indice_municipios(nomes or {})
    planos = planos or {}
    por_pessoa = defaultdict(list)
    for e in emendas:
        # o município sai do `local` aqui, não do que o coletor gravou: os anos encerrados não são baixados de novo
        # e os arquivos antigos têm "SANTOS - SP" sem município e "SÃO PAULO (UF)" como se fosse município
        e = {**e, **dict(zip(("municipio", "uf"), coletar_emendas.destino(e.get("local"))))} if "local" in e else e
        if eh_pix(e.get("tipo")) and planos.get(e["codigo"]):
            e = {**e, "planos": planos[e["codigo"]]}
        por_pessoa[e["pessoa"]].append(e)
    saida = {}
    for pid, itens in por_pessoa.items():
        por_ano, por_local = defaultdict(list), defaultdict(list)
        for i in itens:
            por_ano[i["ano"]].append(i)
            if i.get("municipio"):
                por_local[(i["municipio"], i["uf"])].append(i)
        municipios = sorted((municipio(m, uf, x, indice) for (m, uf), x in por_local.items()), key=lambda m: (-m["empenhado"], m["nome"], m["uf"]))
        saida[pid] = {
            "anos": [{"ano": a, "n": len(x), "empenhado": soma(x, "empenhado"), "liquidado": soma(x, "liquidado"), "pago": soma(x, "pago")}
                     for a, x in sorted(por_ano.items(), reverse=True)],
            "funcoes": por_funcao(itens),
            "municipios": municipios,
            "itens": [{k: i[k] for k in CAMPOS_ITEM if k in i}
                      for i in sorted(itens, key=lambda i: (-i["ano"], -(i.get("empenhado") or 0), i["codigo"]))],
        }
    return saida


def totais(emendas: list[dict]) -> dict[str, dict]:
    """{pessoa: {n, empenhado, pago}} somando todos os anos coletados, para as listas de deputados e senadores."""
    saida: dict[str, dict] = {}
    for e in emendas:
        t = saida.setdefault(e["pessoa"], {"n": 0, "empenhado": 0.0, "pago": 0.0})
        t["n"] += 1
        t["empenhado"] += e.get("empenhado") or 0
        t["pago"] += e.get("pago") or 0
    return {p: {"n": t["n"], "empenhado": round(t["empenhado"], 2), "pago": round(t["pago"], 2)} for p, t in saida.items()}


def municipio(nome: str, uf: str, itens: list[dict], indice: dict) -> dict:
    m = {"nome": nome, "uf": uf, "empenhado": soma(itens, "empenhado"), "pago": soma(itens, "pago"), "n": len(itens)}
    if (uf, ibge_nomes.chave(nome)) in indice:
        m["ibge"] = indice[(uf, ibge_nomes.chave(nome))]
    pix = [i for i in itens if eh_pix(i.get("tipo"))]
    if pix:
        m.update(pixEmpenhado=soma(pix, "empenhado"), pixPago=soma(pix, "pago"), pixN=len(pix))
    return m


def salvar(emendas: list[dict], saida: Path, nomes: dict | None = None) -> int:
    nomes = comum.ler(NOMES, {}) if nomes is None else nomes
    arquivos = construir(emendas, nomes, planos_por_emenda())
    for pid, arq in arquivos.items():
        comum.salvar(saida / "emendas" / f"{pid}.json", arq)
    return len(arquivos)
