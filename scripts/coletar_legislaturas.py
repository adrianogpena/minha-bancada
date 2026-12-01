"""
Quem exerceu mandato na Câmara e no Senado desde a 55ª legislatura (2015), para ligar o autor de emenda que saiu do cargo.

Fontes, sem chave: Dados Abertos da Câmara (lista de deputados por legislatura e o arquivo com todos os deputados, que tem o nome civil
e o nascimento) e do Senado (senadores em exercício por legislatura; o nascimento só vem no detalhe de cada um).
Grava dados/legislaturas.json:
  {coletadoEm, encerradas: [55, ...], camara: [{id, nomeCivil, nascimento?, nomes, vinculos: [[UF, legislatura]]}], senado: [idem]}
A ligação com as pessoas é feita em nucleo_identidades.py.

Leitura incremental: legislatura encerrada da Câmara não é baixada de novo; o arquivo de todos os deputados só é baixado quando há
deputado sem nome civil guardado, e o detalhe do senador só para quem ainda não foi lido. A lista do Senado é um pedido só.

Uso:
    python scripts/coletar_legislaturas.py
"""

import datetime as dt
import re
from pathlib import Path

import coleta_comum as comum

ARQUIVO = Path(__file__).resolve().parent.parent / "dados" / "legislaturas.json"
CAMARA_API = "https://dadosabertos.camara.leg.br/api/v2"
CAMARA_TODOS = "https://dadosabertos.camara.leg.br/arquivos/deputados/json/deputados.json"
SENADO_API = "https://legis.senado.leg.br/dadosabertos/senador"
PRIMEIRA = 55   # 2015-2019: fez as emendas dos primeiros anos coletados
ANO_PRIMEIRA = 2015
JSON = {"Accept": "application/json"}
POR_PAGINA = 100
LIMITE_PAGINAS = 40   # uma legislatura tem cerca de 12 páginas; mais que isto é laço na paginação


def legislaturas(hoje: dt.date) -> list[int]:
    return list(range(PRIMEIRA, PRIMEIRA + (hoje.year - ANO_PRIMEIRA) // 4 + 1))


def encerrada(legislatura: int, hoje: dt.date) -> bool:
    """Um ano de folga depois do fim: quem entrou nos últimos dias ainda aparece."""
    return hoje.year > ANO_PRIMEIRA + 4 * (legislatura - PRIMEIRA + 1)


def data_iso(texto: str | None) -> str | None:
    return texto if texto and re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto) else None


def deputados_da_legislatura(s, legislatura: int) -> list[dict]:
    saida = []
    for pagina in range(1, LIMITE_PAGINAS + 1):
        itens = comum.get(s, f"{CAMARA_API}/deputados", headers=JSON,
                          params={"idLegislatura": legislatura, "itens": POR_PAGINA, "pagina": pagina}).json()["dados"]
        saida += itens
        if len(itens) < POR_PAGINA:
            return saida
    raise RuntimeError(f"paginação da {legislatura}ª legislatura não terminou")


def coletar_camara(s, hoje: dt.date, anterior: list[dict], ja_encerradas: set) -> tuple[list[dict], set]:
    """(deputados, legislaturas encerradas já lidas)."""
    deputados = {d["id"]: {**d, "nomes": set(d["nomes"]), "vinculos": {tuple(v) for v in d["vinculos"]}} for d in anterior}
    lidas = set(ja_encerradas)
    for leg in legislaturas(hoje):
        if leg in lidas:
            continue
        itens = deputados_da_legislatura(s, leg)
        for d in deputados.values():
            if itens:
                d["vinculos"] = {v for v in d["vinculos"] if v[1] != leg}
        for i in itens:   # a lista repete o deputado a cada troca de partido
            d = deputados.setdefault(str(i["id"]), {"id": str(i["id"]), "nomes": set(), "vinculos": set()})
            d["nomes"].add(" ".join(i["nome"].split()))
            d["vinculos"].add((i["siglaUf"], leg))
        if itens and encerrada(leg, hoje):
            lidas.add(leg)
    if any(not d.get("nomeCivil") for d in deputados.values()):
        todos = comum.get(s, CAMARA_TODOS, timeout=180).json()["dados"]
        por_id = {x["uri"].rsplit("/", 1)[1]: x for x in todos}
        for did, d in deputados.items():
            x = por_id.get(did)
            if x and not d.get("nomeCivil") and x.get("nomeCivil"):
                d["nomeCivil"] = " ".join(x["nomeCivil"].split())
                if data_iso(x.get("dataNascimento")):
                    d["nascimento"] = x["dataNascimento"]
                if x.get("nome"):
                    d["nomes"].add(" ".join(x["nome"].split()))
    return _ordenar(d for d in deputados.values() if d["vinculos"]), lidas


def _lista(v) -> list:
    return v if isinstance(v, list) else [v] if v else []


def senadores_em_exercicio(s, hoje: dt.date) -> list[dict]:
    """Quem exerceu o mandato nas legislaturas coletadas, ainda sem nascimento."""
    todas = legislaturas(hoje)
    resposta = comum.get(s, f"{SENADO_API}/lista/legislatura/{todas[0]}/{todas[-1]}", headers=JSON, params={"exercicio": "S"}, timeout=120).json()
    saida = []
    for x in _lista(resposta["ListaParlamentarLegislatura"]["Parlamentares"]["Parlamentar"]):
        ident = x["IdentificacaoParlamentar"]
        vinculos = set()
        for m in _lista((x.get("Mandatos") or {}).get("Mandato")):
            for chave in ("PrimeiraLegislaturaDoMandato", "SegundaLegislaturaDoMandato"):
                leg = int((m.get(chave) or {}).get("NumeroLegislatura") or 0)
                if leg in todas and m.get("UfParlamentar"):
                    vinculos.add((m["UfParlamentar"], leg))
        civil = " ".join((ident.get("NomeCompletoParlamentar") or "").split())
        if civil and vinculos:
            saida.append({"id": str(ident["CodigoParlamentar"]), "nomeCivil": civil,
                          "nomes": {" ".join(ident["NomeParlamentar"].split())}, "vinculos": vinculos})
    return saida


def nascimento_senador(s, codigo: str) -> str | None:
    detalhe = comum.get(s, f"{SENADO_API}/{codigo}", headers=JSON).json()["DetalheParlamentar"]["Parlamentar"]
    return data_iso((detalhe.get("DadosBasicosParlamentar") or {}).get("DataNascimento"))


def coletar_senado(s, hoje: dt.date, anterior: list[dict]) -> list[dict]:
    """`nascimento` vazio ("") marca o detalhe já lido que não traz a data; sem a chave, a leitura falhou e é refeita."""
    lidos = {x["id"]: x["nascimento"] for x in anterior if "nascimento" in x}
    senadores = senadores_em_exercicio(s, hoje)
    if not senadores:
        raise RuntimeError("lista de senadores por legislatura vazia")
    for x in senadores:
        if x["id"] in lidos:
            x["nascimento"] = lidos[x["id"]]
            continue
        try:
            x["nascimento"] = nascimento_senador(s, x["id"]) or ""
        except Exception as e:
            comum.avisar(f"nascimento do senador {x['id']}: {e}")
    return _ordenar(senadores)


def _ordenar(itens) -> list[dict]:
    return sorted(({**x, "nomes": sorted(x["nomes"]), "vinculos": sorted(list(v) for v in x["vinculos"])} for x in itens),
                  key=lambda x: int(x["id"]))


def coletar(s=None, hoje: dt.date | None = None, arquivo: Path = ARQUIVO) -> dict:
    """A falha de uma Casa vira aviso e mantém o que estava guardado dela."""
    s = s or comum.sessao()
    hoje = hoje or dt.date.today()
    saida = comum.ler(arquivo, {}) or {}
    try:
        saida["camara"], lidas = coletar_camara(s, hoje, saida.get("camara", []), set(saida.get("encerradas", [])))
        saida["encerradas"] = sorted(lidas)
        saida["coletadoEm"] = hoje.isoformat()
        comum.salvar(arquivo, saida)
    except Exception as e:
        comum.avisar(f"legislaturas da Câmara: {e}")
    try:
        saida["senado"] = coletar_senado(s, hoje, saida.get("senado", []))
        saida["coletadoEm"] = hoje.isoformat()
        comum.salvar(arquivo, saida)
    except Exception as e:
        comum.avisar(f"legislaturas do Senado: {e}")
    return saida


def main() -> None:
    saida = coletar()
    print(f"Legislaturas: {len(saida.get('camara', []))} deputados e {len(saida.get('senado', []))} senadores")


if __name__ == "__main__":
    main()
