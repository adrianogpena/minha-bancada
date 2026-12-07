"""Orçamento de cada ministério: empenhado, liquidado e pago por órgão superior e por órgão vinculado, pelo Portal da Transparência
(`/despesas/por-orgao`, com a chave de `coleta.federal.emendas.chave_do_ambiente`). Sem chave, avisa e termina.

Grava `OrcamentoOrgao` (um por órgão vinculado e ano): `orgao` = nome do órgão, `valor` = pago, e em `detalhes` `superior` (código do órgão
superior), `superiorNome`, `codigo` (do órgão), `empenhado`, `liquidado`, `coletadoEm`. Só os órgãos superiores de
`nucleo.regras_ministerios.ORGAO_SUPERIOR`. Anos encerrados não são baixados de novo; o ano passado e o corrente são relidos, órgão superior
por órgão superior: o que falha ou vem vazio mantém o valor anterior. A API não traz a dotação autorizada, só o que foi empenhado, liquidado e pago.
"""

from coleta.base import Coletor as Base
from coleta.base import PrazoEsgotado
from coleta.federal.emendas import VARIAVEL, chave_do_ambiente
from nucleo import normalizar, regras_ministerios
from nucleo.esquemas import OrcamentoOrgao

URL = "https://api.portaldatransparencia.gov.br/api-de-dados/despesas/por-orgao"
FONTE = "https://portaldatransparencia.gov.br/orgaos"
FONTE_ID = "orcamento-ministerios.portal_transparencia_orcamento_ministerios"
ANO_INICIAL = 2023   # governo atual começa em 1º de janeiro de 2023
LIMITE_PAGINAS = 20


def _texto(v) -> str:
    return " ".join((v or "").split())


def compactar(linha: dict, ano: int, hoje=None, superior: str = "", superior_nome: str = "") -> OrcamentoOrgao:
    codigo = str(linha.get("codigoOrgao") or "").strip()
    detalhes = {"superior": superior, "superiorNome": superior_nome, "codigo": codigo, "empenhado": normalizar.valor_br(linha.get("empenhado")),
                "liquidado": normalizar.valor_br(linha.get("liquidado")), "coletadoEm": hoje.isoformat() if hoje else None}
    return OrcamentoOrgao(fonte_id=FONTE_ID, id_fonte=f"{superior}|{codigo}|{ano}", url=f"{FONTE}/{codigo}", orgao=_texto(linha.get("orgao")) or codigo,
                          ano=ano, valor=linha.get("pago"), detalhes={k: v for k, v in detalhes.items() if v not in (None, "")})


class Coletor(Base):
    CHAVE = "orcamento-ministerios"
    CONTRATOS = [{"nome": "portal_transparencia_orcamento_ministerios", "fonte": f"{URL}?ano={{ano}}&orgaoSuperior=26000&pagina=1", "buscar": None,
                  "usados": ["[].ano", "[].orgao", "[].codigoOrgao", "[].orgaoSuperior", "[].codigoOrgaoSuperior", "[].empenhado", "[].liquidado", "[].pago"]}]

    def etapas(self):
        return [("orcamento", self.orcamento)]

    def coletar_orgao_superior(self, ano: int, codigo: str, chave: str) -> list[OrcamentoOrgao] | None:
        """Órgãos do órgão superior no ano, ou None se a API não devolveu nada."""
        orgaos: dict[str, OrcamentoOrgao] = {}
        nome = ""
        linhas = []
        for pagina in range(1, LIMITE_PAGINAS + 1):
            lista = self.json(URL, params={"ano": ano, "orgaoSuperior": codigo, "pagina": pagina},
                              headers={"chave-api-dados": chave, "Accept": "application/json"}, timeout=60)
            if not lista:
                break
            for linha in lista:
                nome = nome or _texto(linha.get("orgaoSuperior"))
                if str(linha.get("codigoOrgaoSuperior")) == codigo and linha.get("codigoOrgao"):
                    linhas.append(linha)
        else:
            raise RuntimeError(f"paginação do órgão {codigo} não terminou")
        for linha in linhas:
            orgaos[str(linha["codigoOrgao"])] = compactar(linha, ano, self.hoje, codigo, nome)
        return list(orgaos.values()) or None

    def orcamento(self, anos: list[int] | None = None) -> None:
        chave = chave_do_ambiente()
        if not chave:
            self.avisar(f"orçamento dos ministérios: {VARIAVEL} não definida; coleta pulada")
            return
        for ano in anos or range(ANO_INICIAL, self.hoje.year + 1):
            if not anos and self.ano_encerrado("orcamento_orgao", ano):
                continue
            lidos: dict[str, list[OrcamentoOrgao]] = {}
            for codigo in sorted(set(regras_ministerios.ORGAO_SUPERIOR.values())):
                try:
                    novo = self.coletar_orgao_superior(ano, codigo, chave)
                except PrazoEsgotado:
                    raise
                except Exception as e:  # noqa: BLE001
                    self.avisar(f"orçamento dos ministérios {ano}, órgão {codigo}: {e}; valor anterior mantido")
                    continue
                if novo:
                    lidos[codigo] = novo
            if not lidos:
                self.avisar(f"orçamento dos ministérios {ano}: a API não devolveu nada; arquivo anterior mantido")
                continue
            antigos = [r for r in self.armazem.ler_modelos(self.CHAVE, OrcamentoOrgao, ano) if r.detalhes.get("superior") not in lidos]
            self.substituir("orcamento_orgao", ano, antigos + [r for orgaos in lidos.values() for r in orgaos])
