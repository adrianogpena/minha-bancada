"""Obras e projetos de investimento por UF (ObrasGov, cadastro federal de investimentos), da API pública sem chave.

Fonte: https://api-publica.obrasgov.gestao.gov.br/obras/ (OpenAPI em /obras/openapi.json). `projeto-investimento?uf_principal=XX&situacao=Paralisada`,
até 200 por página. Para cada UF: o total de cada situação (consulta com `tamanho_da_pagina=1`, só o `total_items`) e os itens completos só das
situações Paralisada e Inacabada. A fonte não tem autor nem parlamentar: a obra não é ligada a político.

Grava `Obra` (um por projeto): `nome`, `orgao` (órgão responsável), `data` (início previsto), `valor` (soma de `vl_investimento_previsto`) e em
`detalhes` uf, situacao, fimPrevisto, inicioEfetivo, cnpjOrgao, executores [{nome, cnpj?}]. CNPJ só dígitos e com dígito verificador (CPF não se grava).
Cada UF tem ainda um registro de totais (`id_fonte` = "uf|<UF>", sem obra): `detalhes` uf, totais {situação: n} e coletadoEm.

Uma UF coletada há menos de DIAS_RELER dias não é lida de novo. Uma etapa por UF. UF incompleta (falha, filtro que não confere, total que não bate,
prazo) mantém o que estava gravado. O corte de executores por tamanho (15 MB no git) não existe aqui: o armazém não tem esse limite.
"""

from collections import defaultdict
from datetime import date

from coleta.base import Coletor as Base
from nucleo import normalizar
from nucleo.esquemas import Obra

BASE = "https://api-publica.obrasgov.gestao.gov.br/obras/"
URL = BASE + "projeto-investimento"
FONTE_ID = "obras.obrasgov_projetos"
UFS = ["AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR",
       "RS", "SC", "SE", "SP", "TO"]
SITUACOES = ["Cadastrada", "Cancelada", "Concluída", "Em execução", "Inacabada", "Paralisada"]
SITUACOES_LISTADAS = ["Paralisada", "Inacabada"]
TAMANHO = 200   # máximo da API (201 dá 422)
DIAS_RELER = 7


class Incompleta(RuntimeError):
    pass


def _cnpj(bruto) -> str | None:
    doc = normalizar.documento(bruto)
    return doc[1] if doc and doc[0] == "cnpj" else None


def _texto(v) -> str:
    return " ".join((v or "").split())


def compactar(obra: dict, uf: str | None = None) -> Obra | None:
    """Registro de uma obra da API, ou None sem id ou nome."""
    ident, nome = (obra.get("id_projeto_investimento") or "").strip(), _texto(obra.get("desc_nome"))
    if not ident or not nome:
        return None
    uf = uf or obra.get("uf_principal")
    valores = [v["vl_investimento_previsto"] for v in obra.get("investimentos_previstos") or [] if isinstance(v.get("vl_investimento_previsto"), (int, float))]
    executores = []
    for e in obra.get("executores") or []:
        n = _texto(e.get("organizacao_executor"))
        if n:
            executores.append({k: v for k, v in {"nome": n, "cnpj": _cnpj(e.get("cnpj_executor"))}.items() if v})
    detalhes = {"uf": uf, "situacao": obra.get("situacao"), "fimPrevisto": normalizar.data_iso(obra.get("dt_final_prevista")),
                "inicioEfetivo": normalizar.data_iso(obra.get("dt_inicial_efetiva")), "cnpjOrgao": _cnpj(obra.get("cnpj_organizacao_resp")),
                "executores": executores}
    return Obra(fonte_id=FONTE_ID, id_fonte=ident, url=f"{URL}?uf_principal={uf}&situacao={obra.get('situacao')}", nome=nome,
                orgao=_texto(obra.get("organizacao_resp")) or None, data=normalizar.data_iso(obra.get("dt_inicial_prevista")),
                valor=round(sum(valores), 2) if valores else None, detalhes={k: v for k, v in detalhes.items() if v not in (None, "", [])})


def registro_totais(uf: str, totais: dict, coletado_em: str | None) -> Obra:
    return Obra(fonte_id=FONTE_ID, id_fonte=f"uf|{uf}", url=f"{URL}?uf_principal={uf}", detalhes={"uf": uf, "totais": totais, "coletadoEm": coletado_em})


def e_totais(r: Obra) -> bool:
    return r.id_fonte.startswith("uf|")


class Coletor(Base):
    CHAVE = "obras"
    CONTRATOS = [{"nome": "obrasgov_projetos", "fonte": f"{URL}?uf_principal=AP&situacao=Paralisada&pagina=1&tamanho_da_pagina=1", "buscar": None,
                  "usados": ["total_items", "total_pages", "data[].id_projeto_investimento", "data[].desc_nome", "data[].situacao", "data[].uf_principal",
                             "data[].dt_inicial_prevista", "data[].dt_final_prevista", "data[].dt_inicial_efetiva", "data[].organizacao_resp",
                             "data[].cnpj_organizacao_resp", "data[].executores[].organizacao_executor", "data[].executores[].cnpj_executor",
                             "data[].investimentos_previstos[].vl_investimento_previsto"]}]

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.ufs = list(UFS)

    def etapas(self):
        return [(uf, lambda uf=uf: self.coletar_uf_se_velha(uf)) for uf in self.ufs]

    def consultar(self, uf: str, situacao: str, pagina: int, tamanho: int) -> dict:
        return self.json(URL, params={"uf_principal": uf, "situacao": situacao, "pagina": pagina, "tamanho_da_pagina": tamanho}, timeout=60)

    def coletar_uf(self, uf: str) -> list[Obra]:
        """Os registros da UF (obras e totais); levanta `Incompleta` se a leitura não fechar."""
        totais = {}
        for situacao in SITUACOES:
            self.checar_prazo()
            totais[situacao] = int(self.consultar(uf, situacao, 1, 1)["total_items"])
        itens: dict[str, Obra] = {}
        for situacao in SITUACOES_LISTADAS:
            pagina, paginas = 1, 1
            while pagina <= paginas:
                self.checar_prazo()
                r = self.consultar(uf, situacao, pagina, TAMANHO)
                paginas = int(r.get("total_pages") or 0)
                for obra in r.get("data") or []:
                    if obra.get("situacao") != situacao or obra.get("uf_principal") != uf:
                        raise Incompleta(f"{uf} {situacao}: o filtro da API não valeu (veio {obra.get('uf_principal')} {obra.get('situacao')})")
                    item = compactar(obra, uf)
                    if item:
                        itens[item.id_fonte] = item
                pagina += 1
            achados = sum(1 for i in itens.values() if i.detalhes.get("situacao") == situacao)
            if achados != totais[situacao]:
                raise Incompleta(f"{uf} {situacao}: {achados} itens lidos, a API informou {totais[situacao]}")
        return [registro_totais(uf, totais, self.hoje.isoformat()), *itens.values()]

    def recente(self, uf: str) -> bool:
        for r in self.armazem.ler_modelos(self.CHAVE, Obra):
            if e_totais(r) and r.detalhes.get("uf") == uf:
                em = normalizar.data_iso(r.detalhes.get("coletadoEm"))
                return bool(em) and (self.hoje - date.fromisoformat(em)).days < DIAS_RELER
        return False

    def trocar_uf(self, uf: str, novos: list[Obra]) -> None:
        """Troca as obras da UF, que se espalham pelos anos do início previsto; o resto do armazém fica como está."""
        outros = [r for r in self.armazem.ler_modelos(self.CHAVE, Obra) if r.detalhes.get("uf") != uf]
        grupos: dict[int | None, list[Obra]] = defaultdict(list)
        for r in outros + novos:
            grupos[r.ano].append(r)
        anos = set(grupos) | {int(a) for a in self.armazem.anos(self.CHAVE, "obra")}
        if self.armazem.caminho(self.CHAVE, "obra", None).exists():
            anos.add(None)
        for ano in sorted(anos, key=lambda a: (a is None, a or 0)):
            self.substituir("obra", ano, grupos.get(ano, []))

    def coletar_uf_se_velha(self, uf: str) -> None:
        if self.recente(uf):
            return
        try:
            novos = self.coletar_uf(uf)
        except Incompleta as e:
            if "prazo" in str(e):
                raise
            self.avisar(f"obras {uf}: {e}; dados anteriores mantidos")
            return
        self.trocar_uf(uf, novos)
