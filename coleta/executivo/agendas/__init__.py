"""Agenda de compromissos dos ministros de Estado (e-Agendas), pelo ZIP mensal aberto da CGU. Substitui a API e-Agendas, que exige token.

Fonte: https://dadosabertos-download.cgu.gov.br/dados_e-agendas/dados_e-agendas.zip, sem chave. Um ZIP (~200 MB) com um CSV por mês
(AAAA-MM.csv, a partir de 2022-10; UTF-8, `,`, tudo entre aspas; datas dd-mm-aaaa; vazio = "ND"). O ZIP não traz id de agente.

Só ficam as linhas cujo cargo é de ministro (`Cargo/Função` começa por "MINISTRO", "MINISTRA", "MINISTR0(A)"...), pelo cargo e nunca pelo nome:
a pessoa é decidida por `nucleo.identidades`. Não são gravados Participantes, Detalhes, Vinculações, Objetivos nem Informações complementares
(dados de particulares).

Grava `Agenda` (fonte `agendas.cgu_e_agendas`, id = "ID do registro"): `nome`, `cargo`, `orgao`, `data`, `descricao` (assunto do compromisso) e, em
`detalhes`, `tipo` (tipo de registro), `horaInicio`, `local`, `forma`, `modificadoEm` (o `Last-Modified` do ZIP) e `coletadoEm`. Datas em ISO. De 2023 em
diante, até `MESES_GUARDADOS` meses.

O ZIP vem uma vez, sem Range (o WAF da CGU responde 405 com captcha depois de várias leituras com Range): a resposta é aberta em fluxo, o
`Last-Modified` é comparado ao guardado e, se igual, o corpo nem é lido. Anos encerrados não são regravados.
"""

import csv
import io
import re
import tempfile
import zipfile
from datetime import date

from coleta.base import Coletor as Base
from coleta.base import PrazoEsgotado
from nucleo import normalizar
from nucleo.esquemas import Agenda

CHAVE = "agendas"
FONTE_ID = "agendas.cgu_e_agendas"
URL = "https://dadosabertos-download.cgu.gov.br/dados_e-agendas/dados_e-agendas.zip"
ANO_INICIAL = 2023   # governo atual começa em 1º de janeiro de 2023
MESES_GUARDADOS = 12   # o ZIP tem ~100 mil compromissos de ministros desde 2023 (passa de 15 MB em JSON): só os últimos meses ficam no repositório
BLOCO = 1 << 20
CARGO_MINISTRO = re.compile(r"MINISTR[AO0]\b", re.I)


def _texto(linha: dict, campo: str) -> str:
    valor = " ".join((linha.get(campo) or "").split())
    return "" if valor.upper() == "ND" else valor


def compactar(linha: dict, modificado: str = "", coletado: str = "") -> Agenda | None:
    """O compromisso de uma linha do CSV, ou None quando o cargo não é de ministro ou falta id, nome ou data."""
    cargo = _texto(linha, "Cargo/Função")
    ident, nome = _texto(linha, "ID do registro"), _texto(linha, "Nome")
    data = normalizar.data_br_iso(_texto(linha, "Data de início").replace("-", "/"))
    if not CARGO_MINISTRO.match(cargo) or not ident or not nome or not data:
        return None
    detalhes = {"tipo": _texto(linha, "Tipo de registro"), "horaInicio": _texto(linha, "Hora de início"), "local": _texto(linha, "Local"),
                "forma": _texto(linha, "Forma de realização"), "modificadoEm": modificado, "coletadoEm": coletado}
    return Agenda(fonte_id=FONTE_ID, id_fonte=ident, url=URL, nome=nome, cargo=cargo, orgao=_texto(linha, "Órgão/Entidade") or None, data=data,
                  descricao=_texto(linha, "Assunto do Compromisso") or None, detalhes={k: v for k, v in detalhes.items() if v})


def meses_do_zip(arquivo) -> list[tuple[int, int, str]]:
    """[(ano, mês, nome do CSV)] do ZIP, na ordem."""
    with zipfile.ZipFile(arquivo) as z:
        achados = [(m.group(1), m.group(2), n) for n in z.namelist() if (m := re.fullmatch(r"(\d{4})-(\d{2})\.csv", n))]
    return sorted((int(a), int(m), n) for a, m, n in achados)


def itens_do_zip(arquivo, anos=None, desde: str = "", modificado: str = "", coletado: str = "") -> dict[int, dict[str, Agenda]]:
    """{ano: {id: Agenda}} dos CSVs dos `anos` (todos se None), só compromissos de `desde` (ISO) em diante."""
    saida: dict[int, dict[str, Agenda]] = {}
    with zipfile.ZipFile(arquivo) as z:
        for ano, mes, nome in meses_do_zip(arquivo):
            if ano < ANO_INICIAL or (anos is not None and ano not in anos) or f"{ano}-{mes:02d}-31" < desde:
                continue
            with z.open(nome) as bruto:
                for linha in csv.DictReader(io.TextIOWrapper(bruto, encoding="utf-8", newline="")):
                    achado = compactar(linha, modificado, coletado)
                    if achado and achado.data >= desde:
                        saida.setdefault(int(achado.data[:4]), {})[achado.id_fonte] = achado
    return saida


def corte(hoje: date, meses: int = MESES_GUARDADOS) -> str:
    """Primeiro dia (ISO) da janela dos últimos `meses` meses fechados mais o corrente."""
    total = hoje.year * 12 + hoje.month - 1 - meses
    return date(total // 12, total % 12 + 1, 1).isoformat()


class Coletor(Base):
    CHAVE = CHAVE
    CONTRATOS = []

    def etapas(self):
        return [("agendas", self.agendas)]

    def guardados(self) -> set:
        """`Last-Modified` do ZIP guardado nos arquivos do ano passado e do corrente."""
        achados = set()
        for ano in (self.hoje.year - 1, self.hoje.year):
            ultimo = next(iter(self.armazem.ler(self.CHAVE, "agenda", ano)), None)
            if ultimo:
                achados.add(ultimo.get("detalhes", {}).get("modificadoEm"))
        return achados

    def agendas(self) -> None:
        try:
            resposta = self.get(URL, stream=True, timeout=300)
            with resposta:
                modificado = resposta.headers.get("Last-Modified", "")
                if modificado and self.guardados() == {modificado}:
                    return
                desde = max(corte(self.hoje), f"{ANO_INICIAL}-01-01")
                anos = {a for a in range(max(ANO_INICIAL, int(desde[:4])), self.hoje.year + 1) if not self.ano_encerrado("agenda", a)}
                with tempfile.TemporaryFile() as tmp:
                    for bloco in resposta.iter_content(BLOCO):
                        tmp.write(bloco)
                    tmp.seek(0)
                    por_ano = itens_do_zip(tmp, anos, desde, modificado, self.hoje.isoformat())
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            self.avisar(f"agendas: {e}; arquivos anteriores mantidos")
            return
        if not por_ano:
            self.avisar("agendas: nenhum compromisso de ministro no ZIP; arquivos anteriores mantidos")
            return
        for ano, itens in sorted(por_ano.items()):
            self.substituir("agenda", ano, itens.values())
