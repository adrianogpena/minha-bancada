"""Emendas Pix (Transferências Especiais) pelo Transferegov: plano de ação, beneficiário (o ente que recebe) e executores (quem aplica a verba,
com CNPJ, objeto e valores), pela API de dados abertos nova do módulo.

Fonte: https://api-publica.transferegov.gestao.gov.br/especiais (FastAPI, sem chave, esquema em /especiais/openapi.json). O host antigo
(api.transferegov.gestao.gov.br) foi desativado na migração e devolve bloqueio do Cloudflare. A API pagina com `pagina` (a partir de 1) e
`tamanho_da_pagina` (máximo 200) e responde {data, total_pages, total_items}; `/data-atualizacao` diz quando a carga foi renovada pela última vez.

A ligação com a emenda do Portal da Transparência é pelo código: `numero_emenda_parlamentar_plano_acao` (12 dígitos, ex. 202027070006) é o
`codigoEmenda` do coletor `emendas`. O nome do parlamentar não é guardado aqui; a ligação a pessoa é de `nucleo.identidades`, nunca daqui.

Grava, na pasta `transferegov` do armazém:
  - `Transferencia` do fonte `transferegov.transferegov_especiais` (um por plano de ação, no ano do plano): `origem` = código da emenda,
    `data` = aceite, `finalidade` = objeto; `detalhes`: codigo, situacao, beneficiario (id), custeio, investimento, areas, executores
    [{id, cnpj, nome, objeto, custeio, investimento}], coletadoEm;
  - `Fornecedor` do mesmo fonte (um por beneficiário, sem ano): `documento` = CNPJ, `nome`; `detalhes`: uf, coletadoEm;
  - `Transferencia` do fonte `transferegov.transferegov_pagamentos` (um por plano com pagamento, sem ano): `valor` = total pago; `detalhes`:
    relatorios [id], n, ultimo, favorecidos [{nome, cnpj, valor, n}], pessoasFisicas {n, valor}, coletadoEm.
Valores em reais, datas em ISO, CNPJ só dígitos e válido.

Pagamentos e favorecidos finais vêm dos relatórios de gestão que o executor envia: `relatorios-gestao-novos-especiais` (um por plano e executor)
e `relatorios-gestao-documento-liquidacao-especiais` (cada documento pago, com quem recebeu). Rascunho ("Em elaboração") fica de fora. Pessoa
física não tem nome nem documento gravados, só a soma. As duas tabelas são lidas inteiras (~700 páginas, ~10 min), por isso só a cada
RENOVAR_DIAS dias.

Incremental: os planos só são lidos de novo quando a data de `/data-atualizacao` muda (ou na leitura completa, a cada 14 dias); o estado guarda
`atualizadoEm`. Os pagamentos, a cada RENOVAR_DIAS dias (`pagamentosEm` no estado). `self.forcar = True` ignora os dois critérios.
"""

from collections import defaultdict
from datetime import date

from coleta.base import Coletor as Base
from nucleo import normalizar
from nucleo.esquemas import Fornecedor, Transferencia

URL = "https://api-publica.transferegov.gestao.gov.br/especiais"
FONTE_ID = "transferegov.transferegov_especiais"
FONTE_ID_PAGAMENTOS = "transferegov.transferegov_pagamentos"
TAMANHO = 200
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
    doc = normalizar.documento(bruto)
    return doc[1] if doc and doc[0] == "cnpj" else None


def compactar_plano(p: dict) -> dict | None:
    if p.get("id_plano_acao") is None:
        return None
    return limpar({
        "id": p["id_plano_acao"], "codigo": texto(p.get("codigo_plano_acao")), "emenda": texto(p.get("numero_emenda_parlamentar_plano_acao")),
        "ano": p.get("ano_plano_acao"), "situacao": texto(p.get("situacao_plano_acao")), "aceite": p.get("data_aceite_plano_acao"),
        "beneficiario": p.get("id_beneficiario"), "custeio": normalizar.valor_br(p.get("valor_custeio_plano_acao")),
        "investimento": normalizar.valor_br(p.get("valor_investimento_plano_acao")),
        "areas": texto(p.get("codigo_descricao_areas_politicas_publicas_plano_acao")), "objeto": texto(p.get("nome_objeto")),
    })


def compactar_executor(e: dict) -> dict | None:
    if e.get("id_executor") is None or e.get("id_plano_acao") is None:
        return None
    return limpar({
        "id": e["id_executor"], "plano": e["id_plano_acao"], "cnpj": cnpj(e.get("cnpj_executor")), "nome": texto(e.get("nome_executor")),
        "objeto": texto(e.get("objeto_executor")), "custeio": normalizar.valor_br(e.get("vl_custeio_executor")),
        "investimento": normalizar.valor_br(e.get("vl_investimento_executor")),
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
    valor = normalizar.valor_br(d.get("vl_pagamento_relatorio_gestao_dl"))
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
            f = favorecidos.setdefault(d.get("cnpj") or normalizar.nome_chave(d.get("nome", "")), {"valor": 0.0, "n": 0})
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


def montar(planos: list[dict], executores: list[dict]) -> dict[int, list[dict]]:
    """{ano: [plano com seus executores]}; plano sem ano não é gravado; executor sem plano é descartado."""
    por_plano = defaultdict(list)
    for e in executores:
        por_plano[e.pop("plano")].append(e)
    anos = defaultdict(list)
    for p in planos:
        ex = sorted(por_plano.get(p["id"], []), key=lambda e: e["id"])
        anos[p.get("ano") or 0].append({**p, **({"executores": ex} if ex else {})})
    return {a: sorted(v, key=lambda p: p["id"]) for a, v in anos.items() if a}


def plano_registro(p: dict, coletado_em: str | None) -> Transferencia:
    detalhes = {k: p.get(k) for k in ("codigo", "situacao", "beneficiario", "custeio", "investimento", "areas", "executores")}
    detalhes["coletadoEm"] = coletado_em
    return Transferencia(fonte_id=FONTE_ID, id_fonte=str(p["id"]), url=f"{URL}/{RECURSOS['planos']}", origem=p.get("emenda"), ano=p.get("ano"),
                         data=p.get("aceite"), finalidade=p.get("objeto"), detalhes={k: v for k, v in detalhes.items() if v not in (None, "", [])})


def beneficiario_registro(ident, b: dict, coletado_em: str | None) -> Fornecedor:
    detalhes = {"uf": b.get("uf"), "coletadoEm": coletado_em}
    return Fornecedor(fonte_id=FONTE_ID, id_fonte=str(ident), url=f"{URL}/{RECURSOS['beneficiarios']}", documento=b.get("cnpj"), nome=b.get("nome"),
                      nome_chave=b.get("nome"), detalhes={k: v for k, v in detalhes.items() if v})


def pagamento_registro(plano, r: dict, coletado_em: str | None) -> Transferencia:
    detalhes = {k: r.get(k) for k in ("relatorios", "n", "ultimo", "favorecidos", "pessoasFisicas")}
    detalhes["coletadoEm"] = coletado_em
    return Transferencia(fonte_id=FONTE_ID_PAGAMENTOS, id_fonte=str(plano), url=f"{URL}/{PAGAMENTOS['documentos']}", valor=r.get("total"),
                         detalhes={k: v for k, v in detalhes.items() if v not in (None, "", [])})


class Coletor(Base):
    CHAVE = "transferegov"
    CONTRATOS = [{"nome": "transferegov_especiais", "fonte": f"{URL}/<recurso>?pagina=1&tamanho_da_pagina=3", "buscar": None,
                  "usados": ["data[].id_plano_acao", "data[].codigo_plano_acao", "data[].numero_emenda_parlamentar_plano_acao", "data[].ano_plano_acao",
                             "data[].situacao_plano_acao", "data[].data_aceite_plano_acao", "data[].id_beneficiario", "data[].valor_custeio_plano_acao",
                             "data[].valor_investimento_plano_acao", "data[].nome_objeto", "total_pages"]}]
    forcar = False

    def etapas(self):
        return [("planos", self.planos), ("pagamentos", self.pagamentos)]

    def paginas(self, recurso: str):
        """Itens crus de todas as páginas de um recurso, até `total_pages`."""
        for pagina in range(1, LIMITE_PAGINAS + 1):
            r = self.json(f"{URL}/{recurso}", params={"pagina": pagina, "tamanho_da_pagina": TAMANHO}, timeout=60)
            if pagina == 1:
                self.gravar_amostra("transferegov_especiais", {"fonte": f"{URL}/<recurso>?pagina=1", "amostra": {recurso: (r.get("data") or [])[:3]}})
            yield from r.get("data") or []
            if pagina >= (r.get("total_pages") or 1):
                return
        raise RuntimeError(f"paginação de {recurso} não terminou")

    def atualizacao_da_api(self) -> str:
        return texto(self.json(f"{URL}/data-atualizacao", timeout=60).get("data_ultima_atualizacao"))

    def planos(self) -> bool:
        atual = self.atualizacao_da_api()
        if atual and atual == self.estado.get("atualizadoEm") and not (self.forcar or self.completa):
            return False
        beneficiarios = {b["id_beneficiario"]: c for b in self.paginas(RECURSOS["beneficiarios"]) if (c := compactar_beneficiario(b))}
        planos = [c for c in map(compactar_plano, self.paginas(RECURSOS["planos"])) if c]
        executores = [c for c in map(compactar_executor, self.paginas(RECURSOS["executores"])) if c]
        if not planos:
            self.avisar("transferegov especiais: a API não devolveu planos; arquivos anteriores mantidos")
            return False
        for ano, itens in montar(planos, executores).items():
            self.substituir("transferencia", ano, [plano_registro(p, self.hoje.isoformat()) for p in itens])
        self.substituir("fornecedor", None, [beneficiario_registro(k, v, self.hoje.isoformat()) for k, v in sorted(beneficiarios.items())])
        self.estado.update({"atualizadoEm": atual, "coletadoEm": self.hoje.isoformat()})
        self.marcar_completa()
        return True

    def _pagamentos_em(self) -> str | None:
        if self.estado.get("pagamentosEm"):
            return self.estado["pagamentosEm"]
        for d in self.armazem.ler(self.CHAVE, "transferencia", None):
            if d["fonte_id"] == FONTE_ID_PAGAMENTOS:
                return d.get("detalhes", {}).get("coletadoEm")
        return None

    def pagamentos(self) -> bool:
        antes = self._pagamentos_em()
        if antes and not self.forcar and (self.hoje - date.fromisoformat(antes)).days < RENOVAR_DIAS:
            return False
        relatorios = [c for c in map(compactar_relatorio, self.paginas(PAGAMENTOS["relatorios"])) if c]
        documentos = [c for c in map(compactar_documento, self.paginas(PAGAMENTOS["documentos"])) if c]
        planos = somar_pagamentos(relatorios, documentos)
        if not planos:
            self.avisar("transferegov pagamentos: a API não devolveu documentos; arquivo anterior mantido")
            return False
        self.substituir("transferencia", None, [pagamento_registro(k, v, self.hoje.isoformat()) for k, v in planos.items()])
        self.estado["pagamentosEm"] = self.hoje.isoformat()
        return True
