"""
Descobre, pelo título de eleitor do TSE, quais registros de eleitos são a mesma pessoa com nome civil ou nascimento diferente entre
eleições, e grava em dados/tse/mesma_pessoa.json só os pares "ano:sequencial" (nucleo_identidades.grupos_mesma_pessoa). O número do título
nunca é gravado nem impresso. Baixa só o consulta_cand de cada ano, e só quando a lista de eleitos em dados/tse/ muda.

Uso:
    python scripts/coletar_tse_titulos.py             # depois de coletar_tse_eleitos.py
    python scripts/coletar_tse_titulos.py --forcar

Fonte: https://dadosabertos.tse.jus.br (Candidatos)
"""

import argparse
import json
import zlib

import coletar_tse_eleitos
import nucleo_identidades

COLUNA = "NR_TITULO_ELEITORAL_CANDIDATO"


def eleitos() -> dict:
    """{"ano:sequencial": chave da pessoa} de tudo o que está em dados/tse/<ano>/."""
    saida = {}
    for pasta in sorted(p for p in coletar_tse_eleitos.DADOS.glob("*") if p.is_dir() and p.name.isdigit()):
        for arq in sorted(pasta.glob("[A-Z][A-Z].json")):
            for e in json.loads(arq.read_text(encoding="utf-8")):
                saida[f"{pasta.name}:{e['sequencial']}"] = nucleo_identidades.chave_pessoa(int(pasta.name), e)
    return saida


def titulo_valido(valor: str | None) -> str | None:
    """Só dígitos, de 10 a 13; vazio, mascarado ou repetido (zeros) vale como ausente."""
    v = (valor or "").strip()
    return v.zfill(12) if v.isdigit() and 10 <= len(v) <= 13 and len(set(v)) > 1 else None


def titulos_do_ano(ano: int, sequenciais: set) -> dict:
    """{sequencial: título} dos eleitos do ano."""
    zip_cand = coletar_tse_eleitos.baixar(f"{coletar_tse_eleitos.CDN}/consulta_cand/consulta_cand_{ano}.zip")
    achados = {}
    try:
        for lin in coletar_tse_eleitos.linhas_csv(zip_cand):
            if COLUNA not in lin:
                raise RuntimeError(f"coluna {COLUNA} ausente no consulta_cand de {ano}")
            sq = lin.get("SQ_CANDIDATO")
            if sq in sequenciais and (t := titulo_valido(lin[COLUNA])):
                achados[sq] = t
    finally:
        zip_cand.unlink()
    print(f"  eleitos com título: {len(achados)} de {len(sequenciais)}")
    if not achados:
        raise RuntimeError(f"nenhum título válido no consulta_cand de {ano}")
    return achados


def coletar(forcar: bool = False) -> None:
    arquivo = coletar_tse_eleitos.DADOS / "mesma_pessoa.json"
    chaves = eleitos()
    assinatura = zlib.crc32("\n".join(f"{r}|{'|'.join(c)}" for r, c in sorted(chaves.items())).encode("utf-8"))
    if not forcar and arquivo.exists() and json.loads(arquivo.read_text(encoding="utf-8")).get("assinatura") == assinatura:
        print("Títulos do TSE: eleitos sem mudança, nada a fazer")
        return
    por_ano: dict = {}
    for registro in chaves:
        ano, sq = registro.split(":")
        por_ano.setdefault(int(ano), set()).add(sq)
    registros = {}
    for ano, sequenciais in sorted(por_ano.items()):
        titulos = titulos_do_ano(ano, sequenciais)
        registros.update({f"{ano}:{sq}": (chaves[f"{ano}:{sq}"], titulos.get(sq)) for sq in sequenciais})
    grupos, recusadas = nucleo_identidades.grupos_mesma_pessoa(registros)
    arquivo.write_text(json.dumps({"assinatura": assinatura, "grupos": grupos}, separators=(",", ":")), encoding="utf-8")
    print(f"Mesma pessoa pelo título: {len(grupos)} grupos; chaves com mais de um título (não unidas): {recusadas}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--forcar", action="store_true")
    a = p.parse_args()
    try:
        coletar(a.forcar)
    except Exception as e:   # o arquivo anterior continua valendo
        coletar_tse_eleitos.avisar(f"títulos do TSE: {e}")


if __name__ == "__main__":
    main()
