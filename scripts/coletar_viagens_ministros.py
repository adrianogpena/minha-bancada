"""
Viagens a serviço de quem ocupa cargo de natureza especial no Executivo federal (os ministros de Estado entre eles), pelo arquivo anual
de viagens do Portal da Transparência (dados do SCDP).

Fonte: https://portaldatransparencia.gov.br/download-de-dados/viagens/<ano>, sem chave. O endereço redireciona para um ZIP cujo nome leva a
data da geração (2026_20261129_Viagens.zip), com <ano>_Viagem.csv (cp1252, `;`, valores em texto brasileiro). A API `/viagens` do Portal
não serve: pagina de 15 em 15 por órgão e por mês, sem filtro de cargo.

Só ficam as linhas de função CNE-0001 ("Cargo de Natureza Especial"), a de ministro, que também é a de secretário-executivo e de outros
cargos: o coletor grava o nome como veio e quem é ministro é decidido por nucleo_identidades.ligar_viagens_ministros. O CPF não é gravado.

Grava dados/viagens_ministros/<ano>.json: {coletadoEm, fonte, arquivo, itens:[{id, nome, orgao, orgaoNome, inicio, fim, destinos, motivo,
situacao, urgente?, diarias, passagens, outros, devolucao}]}. `id` é o identificador do processo de viagem, `orgao` o código do órgão
superior, datas em ISO, valores em reais (float).

Anos encerrados (com arquivo) não são baixados de novo; o ano passado e o corrente só quando o nome do ZIP muda.

Uso:
    python scripts/coletar_viagens_ministros.py [ano ...]
    python scripts/coletar_viagens_ministros.py --amostra   # regrava tests/fixtures/contratos/portal_transparencia_viagens.json
"""

import csv
import datetime as dt
import io
import sys
import tempfile
import zipfile
from pathlib import Path

import coleta_comum as comum

DADOS = comum.RAIZ / "dados" / "viagens_ministros"
URL = "https://portaldatransparencia.gov.br/download-de-dados/viagens"
AMOSTRA = comum.RAIZ / "tests" / "fixtures" / "contratos" / "portal_transparencia_viagens.json"
ANO_INICIAL = 2023   # governo atual começa em 1º de janeiro de 2023
FUNCAO = "CNE-0001"
BLOCO = 1 << 20


def compactar(linha: dict) -> dict | None:
    def texto(campo: str) -> str:
        return " ".join((linha.get(campo) or "").split())
    ident, nome = texto("Identificador do processo de viagem"), texto("Nome")
    if texto("Função") != FUNCAO or not ident or not nome:
        return None
    item = {
        "id": ident, "nome": nome, "orgao": texto("Código do órgão superior"), "orgaoNome": texto("Nome do órgão superior"),
        "inicio": comum.data_br_iso(texto("Período - Data de início")), "fim": comum.data_br_iso(texto("Período - Data de fim")),
        "destinos": texto("Destinos"), "motivo": texto("Motivo"), "situacao": texto("Situação"),
        "urgente": True if texto("Viagem Urgente").upper() == "SIM" else None,
        "diarias": comum.valor_br(texto("Valor diárias")), "passagens": comum.valor_br(texto("Valor passagens")),
        "outros": comum.valor_br(texto("Valor outros gastos")), "devolucao": comum.valor_br(texto("Valor devolução")),
    }
    return {k: v for k, v in item.items() if v not in (None, "")}


def linhas_do_zip(arquivo):
    """Linhas (dict) de <ano>_Viagem.csv dentro do ZIP."""
    with zipfile.ZipFile(arquivo) as z:
        nome = next(n for n in z.namelist() if n.endswith("_Viagem.csv"))
        with z.open(nome) as bruto:
            yield from csv.DictReader(io.TextIOWrapper(bruto, encoding="cp1252", errors="replace", newline=""), delimiter=";")


def itens_do_zip(arquivo) -> list[dict]:
    itens = {c["id"]: c for c in map(compactar, linhas_do_zip(arquivo)) if c}
    return sorted(itens.values(), key=lambda c: (c.get("inicio", ""), c["id"]))


def abrir(s, ano: int):
    """Resposta em fluxo já redirecionada e o nome do ZIP que o Portal está servindo."""
    r = comum.get(s, f"{URL}/{ano}", stream=True, timeout=120)
    return r, r.url.rsplit("/", 1)[-1]


def baixar(resposta, destino) -> None:
    for bloco in resposta.iter_content(BLOCO):
        destino.write(bloco)
    destino.seek(0)


def coletar(anos: list[int] | None = None, hoje: dt.date | None = None, s=None) -> None:
    hoje = hoje or dt.date.today()
    s = s or comum.sessao(1)
    for ano in anos or range(ANO_INICIAL, hoje.year + 1):
        arquivo = DADOS / f"{ano}.json"
        if not anos and comum.ano_encerrado(ano, hoje, arquivo):
            continue
        try:
            resposta, nome = abrir(s, ano)
            with resposta:
                if not anos and (comum.ler(arquivo, {}) or {}).get("arquivo") == nome:
                    print(f"Viagens {ano}: {nome} já coletado")
                    continue
                with tempfile.TemporaryFile() as tmp:
                    baixar(resposta, tmp)
                    itens = itens_do_zip(tmp)
        except Exception as e:  # noqa: BLE001
            comum.avisar(f"viagens {ano}: {e}; arquivo anterior mantido")
            continue
        if not itens:
            comum.avisar(f"viagens {ano}: nenhuma linha {FUNCAO}; arquivo anterior mantido")
            continue
        comum.salvar(arquivo, {"coletadoEm": hoje.isoformat(), "fonte": f"{URL}/{ano}", "arquivo": nome, "itens": itens})
        print(f"Viagens {ano}: {len(itens)}")


def gravar_amostra(hoje: dt.date | None = None, s=None) -> None:
    """Amostra de contrato: as primeiras linhas cruas de CNE-0001 e uma de outra função, com o CPF apagado."""
    hoje = hoje or dt.date.today()
    resposta, nome = abrir(s or comum.sessao(1), hoje.year)
    with resposta, tempfile.TemporaryFile() as tmp:
        baixar(resposta, tmp)
        cne, outras = [], []
        for linha in linhas_do_zip(tmp):
            lista, limite = (cne, 3) if linha.get("Função") == FUNCAO else (outras, 1)
            if len(lista) < limite:
                lista.append({**linha, "CPF viajante": ""})
            if len(cne) == 3 and outras:
                break
    comum.salvar(AMOSTRA, {"fonte": f"{URL}/{hoje.year}", "arquivo": nome, "capturadoEm": hoje.isoformat(), "amostra": cne + outras})
    print(f"Amostra gravada em {AMOSTRA}")


def main() -> None:
    args = sys.argv[1:]
    if args == ["--amostra"]:
        gravar_amostra()
    else:
        coletar([int(a) for a in args] or None)


if __name__ == "__main__":
    main()
