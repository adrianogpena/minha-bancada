"""
Agenda de compromissos dos ministros de Estado (e-Agendas), pelo ZIP mensal aberto da CGU. Substitui a API e-Agendas, que exige token.

Fonte: https://dadosabertos-download.cgu.gov.br/dados_e-agendas/dados_e-agendas.zip, sem chave. Um ZIP (~200 MB) com um CSV por mês
(AAAA-MM.csv, a partir de 2022-10; UTF-8, `,`, tudo entre aspas; datas dd-mm-aaaa; vazio = "ND"). O ZIP não traz id de agente.

Só ficam as linhas cujo cargo é de ministro (`Cargo/Função` começa por "MINISTRO", "MINISTRA", "MINISTR0(A)"...), pelo cargo e nunca pelo nome:
a pessoa é decidida por nucleo_identidades.ligar_agendas_ministros. Não são gravados Participantes, Detalhes, Vinculações, Objetivos nem
Informações complementares (dados de particulares).

Grava dados/agendas_ministros/<ano>.json: {coletadoEm, modificadoEm, fonte, itens:{ID do registro: {nome, cargo, orgao, tipo, data, horaInicio?,
assunto?, local?, forma?}}}. `modificadoEm` é o `Last-Modified` do ZIP; datas em ISO. De 2023 em diante, até `MESES_GUARDADOS` meses.

O HEAD vem primeiro: `Last-Modified` igual ao guardado e nada baixado. Anos encerrados (`comum.ano_encerrado`) não são regravados.
O WAF da CGU responde 405 com captcha depois de várias leituras com Range: este coletor baixa o ZIP inteiro, uma vez, sem Range.

Uso:
    python scripts/coletar_agendas.py
"""

import datetime as dt
import csv
import io
import re
import sys
import tempfile
import zipfile
from pathlib import Path

import coleta_comum as comum

DADOS = comum.RAIZ / "dados" / "agendas_ministros"
URL = "https://dadosabertos-download.cgu.gov.br/dados_e-agendas/dados_e-agendas.zip"
ANO_INICIAL = 2023   # governo atual começa em 1º de janeiro de 2023
MESES_GUARDADOS = 12   # o ZIP tem ~100 mil compromissos de ministros desde 2023 (passa de 15 MB em JSON): só os últimos meses ficam no repositório
BLOCO = 1 << 20
CARGO_MINISTRO = re.compile(r"MINISTR[AO0]\b", re.I)


def _texto(linha: dict, campo: str) -> str:
    valor = " ".join((linha.get(campo) or "").split())
    return "" if valor.upper() == "ND" else valor


def compactar(linha: dict) -> tuple[str, dict] | None:
    """(ID do registro, item) de uma linha do CSV, ou None quando o cargo não é de ministro ou falta id, nome ou data."""
    cargo = _texto(linha, "Cargo/Função")
    ident, nome = _texto(linha, "ID do registro"), _texto(linha, "Nome")
    data = comum.data_br_iso(_texto(linha, "Data de início").replace("-", "/"))
    if not CARGO_MINISTRO.match(cargo) or not ident or not nome or not data:
        return None
    hora = _texto(linha, "Hora de início")
    item = {"nome": nome, "cargo": cargo, "orgao": _texto(linha, "Órgão/Entidade"), "tipo": _texto(linha, "Tipo de registro"), "data": data,
            "horaInicio": hora, "assunto": _texto(linha, "Assunto do Compromisso"), "local": _texto(linha, "Local"),
            "forma": _texto(linha, "Forma de realização")}
    return ident, {k: v for k, v in item.items() if v}


def meses_do_zip(arquivo):
    """[(ano, mês, nome do CSV)] do ZIP, na ordem."""
    with zipfile.ZipFile(arquivo) as z:
        achados = [(m.group(1), m.group(2), n) for n in z.namelist() if (m := re.fullmatch(r"(\d{4})-(\d{2})\.csv", n))]
    return sorted((int(a), int(m), n) for a, m, n in achados)


def itens_do_zip(arquivo, anos=None, desde: str = "") -> dict[int, dict]:
    """{ano: {id: item}} dos CSVs dos `anos` (todos se None), só compromissos de `desde` (ISO) em diante."""
    saida: dict[int, dict] = {}
    with zipfile.ZipFile(arquivo) as z:
        for ano, mes, nome in meses_do_zip(arquivo):
            if ano < ANO_INICIAL or (anos is not None and ano not in anos) or f"{ano}-{mes:02d}-31" < desde:
                continue
            with z.open(nome) as bruto:
                for linha in csv.DictReader(io.TextIOWrapper(bruto, encoding="utf-8", newline="")):
                    achado = compactar(linha)
                    if achado and achado[1]["data"] >= desde:
                        saida.setdefault(int(achado[1]["data"][:4]), {})[achado[0]] = achado[1]
    return saida


def corte(hoje: dt.date, meses: int = MESES_GUARDADOS) -> str:
    """Primeiro dia (ISO) da janela dos últimos `meses` meses fechados mais o corrente."""
    total = hoje.year * 12 + hoje.month - 1 - meses
    return dt.date(total // 12, total % 12 + 1, 1).isoformat()


def coletar(hoje: dt.date | None = None, s=None) -> None:
    hoje = hoje or dt.date.today()
    s = s or comum.sessao(1)
    try:
        cabecalho = s.head(URL, timeout=60, allow_redirects=True)
        cabecalho.raise_for_status()
        modificado = cabecalho.headers.get("Last-Modified", "")
    except Exception as e:  # noqa: BLE001
        comum.avisar(f"agendas: HEAD do ZIP falhou ({e}); arquivos anteriores mantidos")
        return
    atuais = [comum.ler(DADOS / f"{a}.json", {}) or {} for a in range(hoje.year - 1, hoje.year + 1)]
    guardados = {x.get("modificadoEm") for x in atuais if x}
    if modificado and guardados == {modificado}:
        print(f"Agendas: sem mudança ({modificado})")
        return
    desde = max(corte(hoje), f"{ANO_INICIAL}-01-01")
    anos = {a for a in range(max(ANO_INICIAL, int(desde[:4])), hoje.year + 1) if not comum.ano_encerrado(a, hoje, DADOS / f"{a}.json")}
    try:
        with s.get(URL, stream=True, timeout=300) as r, tempfile.TemporaryFile() as tmp:
            r.raise_for_status()
            for bloco in r.iter_content(BLOCO):
                tmp.write(bloco)
            tmp.seek(0)
            por_ano = itens_do_zip(tmp, anos, desde)
    except Exception as e:  # noqa: BLE001
        comum.avisar(f"agendas: {e}; arquivos anteriores mantidos")
        return
    if not por_ano:
        comum.avisar("agendas: nenhum compromisso de ministro no ZIP; arquivos anteriores mantidos")
        return
    for ano, itens in sorted(por_ano.items()):
        comum.salvar(DADOS / f"{ano}.json", {"coletadoEm": hoje.isoformat(), "modificadoEm": modificado, "fonte": URL, "itens": itens})
        print(f"Agendas {ano}: {len(itens)}")


def main() -> None:
    if sys.argv[1:]:
        sys.exit(__doc__)
    coletar()


if __name__ == "__main__":
    main()
