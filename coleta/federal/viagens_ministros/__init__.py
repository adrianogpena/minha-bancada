"""Viagens a serviço de quem ocupa cargo de natureza especial no Executivo federal (os ministros de Estado entre eles), pelo arquivo anual
de viagens do Portal da Transparência (dados do SCDP).

Fonte: https://portaldatransparencia.gov.br/download-de-dados/viagens/<ano>, sem chave. O endereço redireciona para um ZIP cujo nome leva a
data da geração (2026_20261129_Viagens.zip), com <ano>_Viagem.csv (cp1252, `;`, valores em texto brasileiro). A API `/viagens` do Portal
não serve: pagina de 15 em 15 por órgão e por mês, sem filtro de cargo.

Só ficam as linhas de função CNE-0001 ("Cargo de Natureza Especial"), a de ministro, que também é a de secretário-executivo e de outros
cargos: o coletor grava o nome como veio e quem é ministro é decidido por `nucleo.identidades`. O CPF não é gravado.

Grava `Viagem` (um por processo de viagem): `nome`, `orgao` (nome do órgão superior), `data` (início), `destino` e, em `detalhes`, `orgao`
(código do órgão superior), `fim`, `motivo`, `situacao`, `urgente`, `diarias`, `passagens`, `outros`, `devolucao`, `arquivo` (nome do ZIP) e
`coletadoEm`. Datas em ISO, valores em reais.

Anos encerrados (com arquivo) não são baixados de novo; o ano passado e o corrente só quando o nome do ZIP muda. O ano que falha ou vem
vazio mantém o arquivo anterior.
"""

import csv
import io
import tempfile
import zipfile

from coleta.base import Coletor as Base
from coleta.base import PrazoEsgotado
from nucleo import normalizar
from nucleo.esquemas import Viagem

URL = "https://portaldatransparencia.gov.br/download-de-dados/viagens"
FONTE_ID = "viagens-ministros.portal_transparencia_viagens"
ANO_INICIAL = 2023   # governo atual começa em 1º de janeiro de 2023
FUNCAO = "CNE-0001"
BLOCO = 1 << 20


def compactar(linha: dict, ano: int, nome_zip: str = "", hoje=None) -> Viagem | None:
    def texto(campo: str) -> str:
        return " ".join((linha.get(campo) or "").split())

    ident, nome = texto("Identificador do processo de viagem"), texto("Nome")
    if texto("Função") != FUNCAO or not ident or not nome:
        return None
    detalhes = {
        "orgao": texto("Código do órgão superior"), "fim": normalizar.data_br_iso(texto("Período - Data de fim")), "motivo": texto("Motivo"),
        "situacao": texto("Situação"), "urgente": True if texto("Viagem Urgente").upper() == "SIM" else None,
        "diarias": normalizar.valor_br(texto("Valor diárias")), "passagens": normalizar.valor_br(texto("Valor passagens")),
        "outros": normalizar.valor_br(texto("Valor outros gastos")), "devolucao": normalizar.valor_br(texto("Valor devolução")),
        "arquivo": nome_zip, "coletadoEm": hoje.isoformat() if hoje else None}
    return Viagem(fonte_id=FONTE_ID, id_fonte=ident, url=f"{URL}/{ano}", nome=nome, orgao=texto("Nome do órgão superior") or None,
                  data=normalizar.data_br_iso(texto("Período - Data de início")), destino=texto("Destinos") or None, ano=ano,
                  detalhes={k: v for k, v in detalhes.items() if v not in (None, "")})


def linhas_do_zip(arquivo):
    """Linhas (dict) de <ano>_Viagem.csv dentro do ZIP."""
    with zipfile.ZipFile(arquivo) as z:
        nome = next(n for n in z.namelist() if n.endswith("_Viagem.csv"))
        with z.open(nome) as bruto:
            yield from csv.DictReader(io.TextIOWrapper(bruto, encoding="cp1252", errors="replace", newline=""), delimiter=";")


class Coletor(Base):
    CHAVE = "viagens-ministros"
    CONTRATOS = [{"nome": "portal_transparencia_viagens", "fonte": f"{URL}/{{ano}}", "buscar": None,
                  "usados": ["Identificador do processo de viagem", "Nome", "Função", "Código do órgão superior", "Nome do órgão superior",
                             "Período - Data de início", "Período - Data de fim", "Destinos", "Motivo", "Situação", "Viagem Urgente", "Valor diárias",
                             "Valor passagens", "Valor outros gastos", "Valor devolução"]}]

    def etapas(self):
        return [("viagens", self.viagens)]

    def registros_do_zip(self, arquivo, ano: int, nome_zip: str) -> list[Viagem]:
        itens = {v.id_fonte: v for v in (compactar(linha, ano, nome_zip, self.hoje) for linha in linhas_do_zip(arquivo)) if v}
        return list(itens.values())

    def viagens(self, anos: list[int] | None = None) -> None:
        for ano in anos or range(ANO_INICIAL, self.hoje.year + 1):
            if not anos and self.ano_encerrado("viagem", ano):
                continue
            try:
                resposta = self.get(f"{URL}/{ano}", stream=True, timeout=120)
                nome = resposta.url.rsplit("/", 1)[-1]
                with resposta:
                    ultimo = next(iter(self.armazem.ler(self.CHAVE, "viagem", ano)), {})
                    if not anos and ultimo.get("detalhes", {}).get("arquivo") == nome:
                        continue
                    with tempfile.TemporaryFile() as tmp:
                        for bloco in resposta.iter_content(BLOCO):
                            tmp.write(bloco)
                        tmp.seek(0)
                        itens = self.registros_do_zip(tmp, ano, nome)
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"viagens {ano}: {e}; arquivo anterior mantido")
                continue
            if not itens:
                self.avisar(f"viagens {ano}: nenhuma linha {FUNCAO}; arquivo anterior mantido")
                continue
            self.substituir("viagem", ano, itens)
