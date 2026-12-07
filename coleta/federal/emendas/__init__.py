"""Emendas parlamentares federais (individuais, de bancada, de comissão e Pix) pela API do Portal da Transparência.

Fonte: https://api.portaldatransparencia.gov.br/api-de-dados/emendas, com chave gratuita (conta gov.br) no cabeçalho `chave-api-dados`,
lida da variável de ambiente PORTAL_TRANSPARENCIA_CHAVE (secret do Actions) ou, sem ela, da linha `PORTAL_TRANSPARENCIA_CHAVE=...` do `.env` na
raiz do repositório (local, fora do git). Sem a chave, avisa e termina sem erro. A API pagina de 15 em 15 (`pagina` a partir de 1) e filtra
por `ano`; página vazia encerra.

Cada item vem com autor (nome, ou "BANCADA DO CEARÁ" etc.), número, tipo, local do gasto ("MUNICÍPIO (UF)", UF ou "MÚLTIPLO"), função,
subfunção e valores empenhado, liquidado e pago em texto brasileiro. O coletor grava o nome do autor como veio: a ligação a deputado ou
senador é de `nucleo.identidades`, nunca daqui.

Grava `Emenda` (um registro por emenda, local, função e subfunção): `autor`, `ano`, `numero`, `valor_empenhado`, `valor_pago`, `funcao`,
`localidade` (= `local` do arquivo antigo) e, em `detalhes`, `codigo`, `tipo`, `municipio`, `uf`, `subfuncao`, `liquidado`, `coletadoEm`.

Anos encerrados (anterior ao passado, com arquivo) não são baixados de novo; o ano passado e o corrente são relidos inteiros (o pago
cresce) e trocam o arquivo do ano. Ano que falha ou vem vazio mantém o arquivo anterior.
"""

import os
import re
from pathlib import Path

from coleta.base import RAIZ, PrazoEsgotado
from coleta.base import Coletor as Base
from nucleo import normalizar
from nucleo.esquemas import Emenda

URL = "https://api.portaldatransparencia.gov.br/api-de-dados/emendas"
FONTE = "https://portaldatransparencia.gov.br/emendas/consulta"
FONTE_ID = "emendas.portal_transparencia_emendas"
VARIAVEL = "PORTAL_TRANSPARENCIA_CHAVE"
ARQUIVO_ENV = RAIZ / ".env"
ANO_INICIAL = 2019   # legislatura 2019-2022 em diante
LIMITE_PAGINAS = 5000   # ~75 mil emendas por ano; mais que isso é laço na paginação
# O Portal publica o município como "SANTOS - SP" (também "SANTOS (SP)"); o estado inteiro vem como "SÃO PAULO (UF)", sem município.
LOCAL = re.compile(r"^(?P<municipio>.+?)\s*(?:-\s*(?P<uf>[A-Z]{2})|\((?P<uf2>[A-Z]{2})\))$")


def chave_do_ambiente(env: Path | None = None) -> str:
    """A chave da variável de ambiente (Actions) ou, sem ela, da linha `VARIAVEL=...` do `.env` da raiz (local, fora do git)."""
    if os.environ.get(VARIAVEL, "").strip():
        return os.environ[VARIAVEL].strip()
    arq = env or ARQUIVO_ENV
    if arq.exists():
        for linha in arq.read_text(encoding="utf-8").splitlines():
            nome, _, valor = linha.partition("=")
            if nome.strip() == VARIAVEL:
                return valor.strip().strip("\"'")
    return ""


def destino(local: str | None) -> tuple[str | None, str | None]:
    """(município, UF) do local do gasto; (None, None) para estado inteiro, região, "Nacional" e "MÚLTIPLO"."""
    m = LOCAL.match(" ".join((local or "").split()))
    uf = m and (m.group("uf") or m.group("uf2"))
    return (m.group("municipio"), uf) if m and uf != "UF" else (None, None)


def _texto(v) -> str:
    return " ".join(str(v or "").split())


def compactar(i: dict, hoje=None, ano: int | None = None) -> Emenda | None:
    codigo = _texto(i.get("codigoEmenda"))
    autor = _texto(i.get("autor") or i.get("nomeAutor"))
    if not codigo or not autor:
        return None
    local = _texto(i.get("localidadeDoGasto"))
    municipio, uf = destino(local)
    funcao, subfuncao = _texto(i.get("funcao")), _texto(i.get("subfuncao"))
    detalhes = {"codigo": codigo, "tipo": _texto(i.get("tipoEmenda")), "municipio": municipio, "uf": uf, "subfuncao": subfuncao,
                "liquidado": normalizar.valor_br(i.get("valorLiquidado")), "coletadoEm": hoje.isoformat() if hoje else None}
    return Emenda(
        fonte_id=FONTE_ID, id_fonte="|".join((codigo, local, funcao, subfuncao)), url=f"{FONTE}?ano={i.get('ano') or ano}",
        autor=autor, ano=i.get("ano") or ano, numero=_texto(i.get("numeroEmenda")) or None,
        valor_empenhado=i.get("valorEmpenhado"), valor_pago=i.get("valorPago"), funcao=funcao or None, localidade=local or None,
        detalhes={k: v for k, v in detalhes.items() if v not in (None, "")})


class Coletor(Base):
    CHAVE = "emendas"
    CONTRATOS = [{"nome": "portal_transparencia_emendas", "fonte": f"{URL}?ano={{ano}}&pagina={{pagina}}", "buscar": None,
                  "usados": ["[].codigoEmenda", "[].ano", "[].tipoEmenda", "[].autor", "[].numeroEmenda", "[].localidadeDoGasto", "[].funcao",
                             "[].subfuncao", "[].valorEmpenhado", "[].valorLiquidado", "[].valorPago"]}]

    def etapas(self):
        return [("emendas", self.emendas)]

    def coletar_ano(self, ano: int, chave: str) -> list[Emenda]:
        """Todas as páginas de um ano; linhas repetidas (mesma emenda, local e função) valem uma vez."""
        itens: dict[str, Emenda] = {}
        for pagina in range(1, LIMITE_PAGINAS + 1):
            lista = self.json(URL, params={"ano": ano, "pagina": pagina}, headers={"chave-api-dados": chave, "Accept": "application/json"}, timeout=60)
            if not lista:
                break
            if pagina == 1:
                self.gravar_amostra("portal_transparencia_emendas", {"fonte": f"{URL}?ano={{ano}}&pagina={{pagina}}", "amostra": lista[:5]})
            for e in filter(None, (compactar(i, self.hoje, ano) for i in lista)):
                itens[e.id_fonte] = e
        else:
            raise RuntimeError(f"paginação das emendas de {ano} não terminou")
        return list(itens.values())

    def emendas(self, anos: list[int] | None = None) -> None:
        chave = chave_do_ambiente()
        if not chave:
            self.avisar(f"emendas: {VARIAVEL} não definida; coleta pulada")
            return
        for ano in anos or range(ANO_INICIAL, self.hoje.year + 1):
            if not anos and self.ano_encerrado("emenda", ano):
                continue
            try:
                itens = self.coletar_ano(ano, chave)
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"emendas {ano}: {e}")
                continue
            if not itens:
                self.avisar(f"emendas {ano}: a API não devolveu nada; arquivo anterior mantido")
                continue
            self.substituir("emenda", ano, itens)
