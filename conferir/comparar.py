"""python -m conferir.comparar --antes <site antigo> --depois <site novo> --saida <relatorio.md>

Compara os dados de dois sites (pasta `site/dados`, ou `site`): arquivos, ids, valores e ligações. Regra em docs/comparador.md.
Só usa a biblioteca padrão.
"""
import argparse
import json
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

IGNORADOS = frozenset({"coletadoEm", "atualizadoEm", "geradoEm", "consultadoEm"})   # datas de coleta
ARQUIVOS_IGNORADOS = frozenset({"meta.json", "fatias.json"})                        # na raiz dos dados
EXEMPLOS = 20
TIPOS = ("arquivo sumiu", "arquivo novo", "id sumiu", "id novo", "valor numérico", "outro valor")


def ler(caminho: Path, padrao=None):
    return json.loads(caminho.read_bytes()) if caminho.exists() else padrao


def retrato_das_ligacoes(site: Path, emendas: dict) -> dict:
    """{registro da fonte: para onde ele aponta}. Os candidatos do TSE ficam de fora: são o ponto de partida das pessoas."""
    nucleo = site / "nucleo"
    atual = {f"emendas|{autor}": pessoa for autor, pessoa in emendas.items()}
    for p in ler(nucleo / "pessoas.json") or []:
        fontes = p.get("fontes", {})
        for casa in ("camara", "senado"):
            if fontes.get(casa):
                atual[f"{casa}|{fontes[casa]}"] = p["id"]
        for uf, did in fontes.get("estadual", []):
            atual[f"estadual|{uf}|{did}"] = p["id"]
    ligacoes = ler(nucleo / "ligacoes.json", {}) or {}
    for uf, tabela in ligacoes.get("registros", {}).items():
        atual.update({f"registro|{uf}|{nome}": str(v[0]) for nome, v in tabela["nomes"].items()})
    atual.update({f"doador|{k}": v[0] for k, v in ligacoes.get("doadores", {}).get("registros", {}).items()})
    atual.update({f"viagem|{k}": v[0] for k, v in ligacoes.get("ministros", {}).get("viagens", {}).items()})
    for pessoa, itens in (ler(site / "inabilitados_tcu.json", {}) or {}).items():
        atual.update({f"inabilitado|{i.get('processo')}|{i.get('nome')}": pessoa for i in itens})
    for t in ler(site / "tribunais.json", []) or []:
        atual.update({f"tribunal|{m['id']}": m["pessoa"] for m in t.get("ministros", []) if m.get("pessoa")})
    return atual


# --- fatias ----------------------------------------------------------------------------------------

def ler_fatiada(pasta: Path) -> dict:
    """{id: conteúdo} de uma pasta em fatias."""
    juntos = {}
    for arq in sorted(pasta.glob("*.json")):
        juntos.update(ler(arq))
    return juntos


def desfazer_fatias(site: Path, destino: Path) -> Path:
    """Copia o site para `destino` com um arquivo por id nas pastas que `fatias.json` lista."""
    shutil.copytree(site, destino)
    for pasta in ler(destino / "fatias.json", {}) or {}:
        conteudo = ler_fatiada(destino / pasta)
        for arq in (destino / pasta).glob("*.json"):
            arq.unlink()
        for id_, x in conteudo.items():
            (destino / pasta / f"{id_}.json").write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")
    return destino


class Site:
    """Os arquivos lógicos de um site, por pasta, com as fatias desfeitas na leitura."""

    def __init__(self, raiz: Path):
        if not (raiz / "meta.json").exists() and (raiz / "dados").is_dir():
            raiz = raiz / "dados"
        self.raiz = raiz
        self.fatiadas = set(ler(raiz / "fatias.json", {}) or {})
        self.pastas = defaultdict(list)
        for arq in raiz.rglob("*.json"):
            pasta = arq.parent.relative_to(raiz).as_posix()
            pasta = "" if pasta == "." else pasta
            if not (pasta == "" and arq.name in ARQUIVOS_IGNORADOS):
                self.pastas[pasta].append(arq)
        if not self.pastas:
            raise SystemExit(f"Nenhum dado em {raiz}")

    def carregar(self, pasta: str) -> dict:
        """{nome do arquivo sem .json: conteúdo}."""
        if pasta in self.fatiadas:
            return ler_fatiada(self.raiz / pasta)
        return {a.stem: ler(a) for a in self.pastas.get(pasta, [])}


# --- comparação ------------------------------------------------------------------------------------

def canonico(x) -> str:
    """Forma comparável: sem datas de coleta, sem a ordem das listas de registros e com 10.0 igual a 10."""
    if isinstance(x, dict):
        return "{" + ",".join(f"{json.dumps(k, ensure_ascii=False)}:{canonico(x[k])}" for k in sorted(x) if k not in IGNORADOS) + "}"
    if isinstance(x, list):
        partes = [canonico(v) for v in x]
        # lista de escalares fica na ordem: pode ser um par ([método, confiança])
        if x and (all(isinstance(v, dict) for v in x) or all(isinstance(v, list) for v in x)):
            partes.sort()
        return "[" + ",".join(partes) + "]"
    if isinstance(x, float) and x.is_integer():
        x = int(x)
    return json.dumps(x, ensure_ascii=False)


def eh_numero(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def curto(x) -> str:
    texto = canonico(x)
    return texto if len(texto) <= 120 else texto[:117] + "..."


def diferencas(antes, depois, onde: str, achados: dict):
    """Acrescenta a `achados` {tipo: [exemplo]} o que difere entre os dois conteúdos."""
    if canonico(antes) == canonico(depois):
        return
    if isinstance(antes, dict) and isinstance(depois, dict):
        for k in sorted((antes.keys() | depois.keys()) - IGNORADOS):
            if k not in depois:
                achados["id sumiu"].append(f"{onde} {k}")
            elif k not in antes:
                achados["id novo"].append(f"{onde} {k}")
            else:
                diferencas(antes[k], depois[k], f"{onde} {k}", achados)
    elif isinstance(antes, list) and isinstance(depois, list):
        listas(antes, depois, onde, achados)
    else:
        tipo = "valor numérico" if eh_numero(antes) or eh_numero(depois) else "outro valor"
        achados[tipo].append(f"{onde}: {curto(antes)} -> {curto(depois)}")


def listas(antes: list, depois: list, onde: str, achados: dict):
    registros = all(isinstance(v, (dict, list)) for v in antes + depois)
    if not registros and len(antes) == len(depois):
        for i, (a, d) in enumerate(zip(antes, depois)):
            diferencas(a, d, f"{onde}[{i}]", achados)
        return
    # tira o que é igual dos dois lados; o que sobra casa por `id`, ou na ordem canônica
    comuns = Counter(map(canonico, antes)) & Counter(map(canonico, depois))

    def sobras(lista):
        resta, saida = Counter(comuns), defaultdict(list)
        for texto, v in sorted(((canonico(v), v) for v in lista), key=lambda par: par[0]):
            if resta[texto]:
                resta[texto] -= 1
                continue
            chave = f"id={v['id']}" if isinstance(v, dict) and "id" in v else "" if registros else texto
            saida[chave].append(v)
        return saida

    a, d = sobras(antes), sobras(depois)
    for chave in sorted(a.keys() | d.keys()):
        x, y = a.get(chave, []), d.get(chave, [])
        for v, w in zip(x, y):
            diferencas(v, w, f"{onde}[{chave}]", achados)
        for tipo, extra in (("id sumiu", x[len(y):]), ("id novo", y[len(x):])):
            achados[tipo].extend(f"{onde}[{chave}]" if chave.startswith("id=") else f"{onde}: {curto(v)}" for v in extra)


def comparar(antes: Path, depois: Path) -> dict:
    """{"pastas": {pasta: {"antes": n, "depois": n, "achados": {tipo: [exemplo]}}}, "ligacoes": {tipo: [exemplo]}}"""
    a, d = Site(antes), Site(depois)
    pastas = {}
    for pasta in sorted(a.pastas.keys() | d.pastas.keys()):
        x, y = a.carregar(pasta), d.carregar(pasta)
        achados = defaultdict(list)
        achados["arquivo sumiu"] = sorted(x.keys() - y.keys())
        achados["arquivo novo"] = sorted(y.keys() - x.keys())
        for nome in sorted(x.keys() & y.keys()):
            diferencas(x[nome], y[nome], f"{nome}.json", achados)
        pastas[pasta or "(raiz)"] = {"antes": len(x), "depois": len(y), "achados": achados}

    x, y = retrato_das_ligacoes(a.raiz, {}), retrato_das_ligacoes(d.raiz, {})
    ligacoes = {"sumiu": [f"{k}: {x[k]}" for k in sorted(x.keys() - y.keys())],
                "nova": [f"{k}: {y[k]}" for k in sorted(y.keys() - x.keys())],
                "mudou": [f"{k}: {x[k]} -> {y[k]}" for k in sorted(x.keys() & y.keys()) if x[k] != y[k]]}
    return {"pastas": pastas, "ligacoes": ligacoes, "totalLigacoes": (len(x), len(y))}


def total(res: dict) -> int:
    return (sum(len(v) for p in res["pastas"].values() for v in p["achados"].values())
            + sum(len(v) for v in res["ligacoes"].values()))


def markdown(res: dict) -> str:
    n = total(res)
    antes, depois = res["totalLigacoes"]
    linhas = ["## Comparação dos dados", "", f"**{n} diferenças**" if n else "**Sem diferenças**", "",
              "| Pasta | Arquivos antes | Arquivos depois | " + " | ".join(TIPOS) + " |",
              "|---|---:|---:|" + "---:|" * len(TIPOS)]
    for nome, p in res["pastas"].items():
        linhas.append(f"| {nome} | {p['antes']} | {p['depois']} | " + " | ".join(str(len(p["achados"].get(t, []))) for t in TIPOS) + " |")
    linhas += ["", f"Ligações: {antes} antes, {depois} depois; " + ", ".join(f"{len(v)} {t}" for t, v in res["ligacoes"].items()) + "."]
    detalhes = [(nome, t, p["achados"].get(t, [])) for nome, p in res["pastas"].items() for t in TIPOS]
    detalhes += [("ligações", t, v) for t, v in res["ligacoes"].items()]
    for nome, tipo, itens in detalhes:
        if itens:
            linhas += ["", f"### {nome}: {tipo} ({len(itens)})", *[f"- {x}" for x in itens[:EXEMPLOS]]]
    return "\n".join(linhas) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m conferir.comparar")
    ap.add_argument("--antes", type=Path, required=True)
    ap.add_argument("--depois", type=Path, required=True)
    ap.add_argument("--saida", type=Path, help="grava o relatório em Markdown")
    args = ap.parse_args(argv)
    texto = markdown(comparar(args.antes, args.depois))
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    print(texto)
    if args.saida:
        args.saida.parent.mkdir(parents=True, exist_ok=True)
        args.saida.write_text(texto, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
