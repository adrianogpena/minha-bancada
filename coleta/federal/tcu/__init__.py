"""Pessoas inabilitadas pelo TCU para exercer cargo ou função pública (sanção do art. 60 da Lei Orgânica do TCU) e empresas inidôneas.

Fonte: API aberta do TCU, sem chave (https://contas.tcu.gov.br/ords/condenacao/consulta/inabilitados), paginada por `limit` (máx. 500) e
`offset`. Cada item traz nome, CPF, processo, deliberação, datas do acórdão, do trânsito em julgado e do fim da sanção, e a UF e o município do
caso. O CPF não é guardado (regra do projeto); o nome e a UF ligam à pessoa em `nucleo.identidades`.

Também coleta os inidôneos (proibidos de licitar com a administração federal, art. 46), em .../consulta/inidoneos, mesmo formato com
`cpf_cnpj`. Só o CNPJ válido é guardado (empresa); CPF de pessoa física é descartado. Liga a fornecedor por CNPJ em `nucleo.fornecedores`.

O esquema não tem uma entidade de sanção: os dois grupos são gravados como `Fornecedor` (sem ano), um registro por processo e nome, com o fonte
(`tcu.tcu_inabilitados` ou `tcu.tcu_inidoneos`) distinguindo a lista. `documento` = CNPJ (só inidôneos); `detalhes`: processo, deliberacao,
acordao, transito, fim, uf, municipio, coletadoEm. Cada leitura troca a lista inteira do fonte (a lista tem centenas de itens).
"""

import re

from coleta.base import Coletor as Base
from nucleo import normalizar
from nucleo.esquemas import Fornecedor

URL = "https://contas.tcu.gov.br/ords/condenacao/consulta/inabilitados"
URL_INIDONEOS = "https://contas.tcu.gov.br/ords/condenacao/consulta/inidoneos"
FONTE_ID = "tcu.tcu_inabilitados"
FONTE_ID_INIDONEOS = "tcu.tcu_inidoneos"
POR_PAGINA = 500
LIMITE_PAGINAS = 50   # a lista tem centenas de itens; mais que isso é laço na paginação


def dia(texto: str | None) -> str | None:
    """'2022-07-16T03:00:00Z' -> '2022-07-16' (o TCU manda a meia-noite de Brasília em UTC)."""
    m = re.match(r"\d{4}-\d{2}-\d{2}", texto or "")
    return m.group(0) if m else None


def compactar(i: dict, fonte_id: str = FONTE_ID, url: str = URL, coletado_em: str | None = None) -> Fornecedor | None:
    nome = " ".join((i.get("nome") or "").split())
    if not nome or not i.get("processo"):
        return None
    processo = i["processo"].strip()
    detalhes = {
        "processo": processo, "deliberacao": (i.get("deliberacao") or "").strip() or None, "acordao": dia(i.get("data_acordao")),
        "transito": dia(i.get("data_transito_julgado")), "fim": dia(i.get("data_final")), "uf": (i.get("uf") or "").strip().upper() or None,
        "municipio": (i.get("municipio") or "").strip() or None, "coletadoEm": coletado_em}
    return Fornecedor(fonte_id=fonte_id, id_fonte=f"{processo}|{nome}", url=url, nome=nome, nome_chave=nome,
                      detalhes={k: v for k, v in detalhes.items() if v})


def compactar_inidoneo(i: dict, coletado_em: str | None = None) -> Fornecedor | None:
    doc = normalizar.documento(i.get("cpf_cnpj"))
    base = compactar(i, FONTE_ID_INIDONEOS, URL_INIDONEOS, coletado_em)
    if not base or not doc or doc[0] != "cnpj":
        return None
    return base.model_copy(update={"documento": doc[1]})


class Coletor(Base):
    CHAVE = "tcu"
    CONTRATOS = [
        {"nome": "tcu_inabilitados", "fonte": URL, "buscar": None,
         "usados": ["hasMore", "items[].nome", "items[].processo", "items[].deliberacao", "items[].data_acordao", "items[].data_transito_julgado",
                    "items[].data_final", "items[].uf", "items[].municipio"]},
        {"nome": "tcu_inidoneos", "fonte": URL_INIDONEOS, "buscar": None,
         "usados": ["hasMore", "items[].nome", "items[].cpf_cnpj", "items[].processo", "items[].deliberacao", "items[].data_acordao",
                    "items[].data_transito_julgado", "items[].data_final", "items[].uf"]}]

    def etapas(self):
        return [("inabilitados", self.inabilitados), ("inidoneos", self.inidoneos)]

    def paginar(self, url: str, compacta) -> list[Fornecedor]:
        itens, offset = [], 0
        for _ in range(LIMITE_PAGINAS):
            d = self.json(url, params={"limit": POR_PAGINA, "offset": offset}, timeout=60)
            if offset == 0:
                self.gravar_amostra("tcu_" + url.rsplit("/", 1)[1], {"items": d.get("items", [])[:5], "hasMore": d.get("hasMore")})
            itens += [c for c in map(compacta, d.get("items", [])) if c]
            if not d.get("hasMore"):
                break
            offset += POR_PAGINA
        else:
            raise RuntimeError("paginação do TCU não terminou")
        return itens

    def _trocar(self, fonte_id: str, itens: list[Fornecedor]) -> None:
        outros = [r for r in self.armazem.ler_modelos(self.CHAVE, Fornecedor) if r.fonte_id != fonte_id]
        self.substituir("fornecedor", None, outros + itens)

    def coletar(self) -> list[Fornecedor]:
        itens = self.paginar(URL, lambda i: compactar(i, FONTE_ID, URL, self.hoje.isoformat()))
        if not itens:
            raise RuntimeError("lista de inabilitados do TCU vazia")
        return itens

    def coletar_inidoneos(self) -> list[Fornecedor]:
        itens = self.paginar(URL_INIDONEOS, lambda i: compactar_inidoneo(i, self.hoje.isoformat()))
        if not itens:
            raise RuntimeError("lista de inidôneos do TCU vazia")
        return itens

    def inabilitados(self) -> None:
        self._trocar(FONTE_ID, self.coletar())

    def inidoneos(self) -> None:
        self._trocar(FONTE_ID_INIDONEOS, self.coletar_inidoneos())
