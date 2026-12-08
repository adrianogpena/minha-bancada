"""Ponte com o formato antigo de `dados/` para os deputados da Câmara.

Arquivos: `deputados/<id>.json` (a ficha, com a cota do ano), `deputados.json` (ids em exercício), `orgaos_deputados.json`,
`blocos.json`, `blocos_historico.json`, `presenca_eventos.json` e `camara_recursos.json`.

Mapa (entidade do novo armazém <- arquivo antigo):
- `parlamentar` <- `deputados/<id>.json`: `id`, `nome`, `nomeCivil`, `partido`, `uf`, `foto`, `email`, `situacao`, `nascimento` nos campos
  do esquema; o resto da ficha em `detalhes` com o mesmo nome de chave (`condicaoEleitoral`, `gabinete`, `municipioNascimento`,
  `ufNascimento`, `escolaridade`, `redesSociais`, `proposicoes`, `frentes`, `profissoes`, `ocupacoes`, `mandatosExternos`, `historico`,
  `discursos`, `discursosResumo`, `eventos`, `leituraIncremental`, `complementosEm`, `coletadoEm`); `despesasAno` (= `despesas.ano`) e
  `naLista` (= estar em `deputados.json`) são internos.
- `despesa` (`tipo="cota"`) <- `despesas.itens` da ficha: `mes`, `data`, `valor`, `categoria` (= `tipo`), `fornecedor`, `documento`
  (= `cnpj`); `detalhes.documento` (= link `documento`) e `detalhes.ordem` (posição na lista).
- `orgao_deputado` <- `orgaos_deputados.json`; `bloco` <- `blocos.json`; `blocos_historico` <- `blocos_historico.json`;
  `presenca` <- `presenca_eventos.json` (um por deputado e ano, mais um por ano com `detalhes.sessoesDeliberativas`);
  `recursos_deputado` <- `camara_recursos.json`.

`proposicoes` da ficha: vem de `detalhes` quando a ficha foi migrada; senão das `Proposicao` do coletor camara-proposicoes ligadas ao
deputado (`detalhes.deputadosLista` ou `autores[].id_fonte`), da mais nova para a mais antiga.
"""

import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from coleta.camara.deputados.registros import (
    CHAVE, COTA_CSV, F_BLOCOS, F_COTA, F_DEPUTADO, F_ORGAOS, F_PRESENCA, F_RECURSOS, INTERNOS, LEGISLATURA, PORTAL, Bloco, BlocosHistorico,
    OrgaoDeputado, RecursosDeputado, id_despesa)
from nucleo.armazem import Armazem
from nucleo.esquemas import Despesa, Parlamentar, Presenca

ARQUIVOS = ["deputados/*.json", "deputados.json", "orgaos_deputados.json", "blocos.json", "blocos_historico.json", "presenca_eventos.json",
            "camara_recursos.json"]

CAMPOS = ("id", "nome", "nomeCivil", "partido", "uf", "foto", "email", "situacao", "nascimento", "despesas")
PROPOSICOES = "camara-proposicoes"


def _ler(caminho: Path, padrao=None):
    return json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else padrao


def migrar(dados: Path) -> Iterator:
    dados = Path(dados)
    em_exercicio = {int(i) for i in _ler(dados / "deputados.json", [])}
    for arq in sorted((dados / "deputados").glob("*.json"), key=lambda p: p.stem):
        f = json.loads(arq.read_text(encoding="utf-8"))
        did = f["id"]
        despesas = f.get("despesas") or {}
        ano = despesas.get("ano")
        detalhes = {k: v for k, v in f.items() if k not in CAMPOS}
        if ano is not None:
            detalhes["despesasAno"] = ano
        if did in em_exercicio:
            detalhes["naLista"] = True
        yield Parlamentar(fonte_id=F_DEPUTADO, id_fonte=str(did), url=f"{PORTAL}/{did}", casa="camara", legislatura=str(LEGISLATURA),
                          nome=f.get("nome") or "", nome_civil=f.get("nomeCivil"), partido=f.get("partido"), uf=f.get("uf"), foto=f.get("foto"),
                          email=f.get("email"), situacao=f.get("situacao"), nascimento=f.get("nascimento"), detalhes=detalhes)
        repetidas: Counter = Counter()
        for ordem, item in enumerate(despesas.get("itens") or []):
            chave = json.dumps(item, sort_keys=True, default=str)
            repeticao = repetidas[chave]
            repetidas[chave] += 1
            yield Despesa(fonte_id=F_COTA, id_fonte=id_despesa(did, ano, item, repeticao), url=item.get("documento") or COTA_CSV.format(ano=ano),
                          casa="camara", tipo="cota", parlamentar=str(did), ano=ano, mes=item.get("mes"), data=item.get("data"),
                          valor=item.get("valor"), categoria=item.get("tipo"), fornecedor=item.get("fornecedor"), documento=item.get("cnpj"),
                          detalhes={"documento": item.get("documento"), "ordem": ordem})

    for did, lista in (_ler(dados / "orgaos_deputados.json", {}) or {}).items():
        vistos: Counter = Counter()
        for ordem, o in enumerate(lista):
            base = f"{did}|{o['sigla']}|{o.get('cargo') or ''}|{o.get('inicio') or ''}"
            yield OrgaoDeputado(fonte_id=F_ORGAOS, id_fonte=f"{base}|{vistos[base]}", parlamentar=str(did), sigla=o["sigla"], nome=o.get("nome"),
                                cargo=o.get("cargo"), inicio=o.get("inicio"), fim=o.get("fim"), detalhes={"ordem": ordem})
            vistos[base] += 1

    nomes: Counter = Counter()
    for i, b in enumerate(_ler(dados / "blocos.json", []) or []):
        id_fonte = b["nome"] if not nomes[b["nome"]] else f"{b['nome']}|{nomes[b['nome']]}"
        nomes[b["nome"]] += 1
        yield Bloco(fonte_id=F_BLOCOS, id_fonte=id_fonte, nome=b["nome"], federacao=b.get("federacao", False), partidos=b.get("partidos", []),
                    detalhes={"ordem": i})

    por_dia: Counter = Counter()
    for h in _ler(dados / "blocos_historico.json", []) or []:
        yield BlocosHistorico(fonte_id=F_BLOCOS, id_fonte=f"{h['desde']}|{por_dia[h['desde']]:03d}", ano=int(h["desde"][:4]), desde=h["desde"],
                              legislatura=h["legislatura"], blocos=h["blocos"])
        por_dia[h["desde"]] += 1

    for ano, v in (_ler(dados / "presenca_eventos.json", {}) or {}).items():
        yield Presenca(fonte_id=F_PRESENCA, id_fonte=str(ano), ano=int(ano), detalhes={"sessoesDeliberativas": v.get("sessoesDeliberativas")})
        for did, d in (v.get("deputados") or {}).items():
            yield Presenca(fonte_id=F_PRESENCA, id_fonte=f"{ano}-{did}", parlamentar=str(did), ano=int(ano), sessoes=d.get("sessoes"),
                           detalhes={"comissoes": d.get("comissoes"), "outros": d.get("outros")})

    for did, item in ((_ler(dados / "camara_recursos.json", {}) or {}).get("recursos") or {}).items():
        yield RecursosDeputado(fonte_id=F_RECURSOS, id_fonte=str(did), url=f"{PORTAL}/{did}", parlamentar=str(did), recursos=item)


def _gravar(caminho: Path, obj) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def _proposicoes(armazem: Armazem) -> dict[str, list]:
    """{id do deputado: proposições dele no coletor camara-proposicoes}, da mais nova para a mais antiga.

    O vínculo vem de `detalhes.deputadosLista` (a lista de cada deputado, com requerimentos etc.) e de `autores` (só os projetos).
    A base é lida uma vez só para todos os deputados."""
    achadas: dict[str, list] = {}
    for p in armazem.ler(PROPOSICOES, "proposicao"):
        deputados = {str(d) for d in (p.get("detalhes") or {}).get("deputadosLista") or []}
        deputados |= {a["id_fonte"] for a in p.get("autores") or [] if a.get("id_fonte")}
        if not deputados:
            continue
        numero = p.get("numero")
        item = {"id": int(p["id_fonte"]) if str(p["id_fonte"]).isdigit() else p["id_fonte"], "tipo": p.get("tipo"),
                "numero": int(numero) if str(numero).isdigit() else numero, "ano": p.get("ano"), "ementa": (p.get("ementa") or "").strip()}
        for did in deputados:
            achadas.setdefault(did, []).append(item)
    for lista in achadas.values():
        lista.sort(key=lambda x: str(x["id"]).zfill(12), reverse=True)
    return achadas


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos de deputados da Câmara em `destino` (a árvore `dados/`)."""
    armazem, destino = Armazem(Path(base)), Path(destino)
    parlamentares = list(armazem.ler(CHAVE, "parlamentar"))
    if parlamentares:
        despesas: dict[tuple[str, int], list] = {}
        for d in armazem.ler(CHAVE, "despesa"):
            despesas.setdefault((d["parlamentar"], d["ano"]), []).append(d)
        proposicoes = _proposicoes(armazem)
        for p in parlamentares:
            det = p.get("detalhes") or {}
            ano = det.get("despesasAno")
            itens = sorted(despesas.get((p["id_fonte"], ano), []), key=lambda d: (d.get("detalhes") or {}).get("ordem", 0))
            ficha = {
                "id": int(p["id_fonte"]), "nome": p.get("nome"), "nomeCivil": p.get("nome_civil"), "partido": p.get("partido"), "uf": p.get("uf"),
                "foto": p.get("foto"), "email": p.get("email"), "situacao": p.get("situacao"), "nascimento": p.get("nascimento"),
                **{k: v for k, v in det.items() if k not in INTERNOS},
                "despesas": {"ano": ano, "itens": [
                    {"mes": d.get("mes"), "tipo": d.get("categoria"), "valor": d.get("valor"), "fornecedor": d.get("fornecedor"),
                     "cnpj": d.get("documento"), "data": d.get("data"), "documento": (d.get("detalhes") or {}).get("documento")} for d in itens]},
            }
            if p["id_fonte"] in proposicoes:
                ficha["proposicoes"] = proposicoes[p["id_fonte"]]
            ficha.setdefault("proposicoes", [])
            _gravar(destino / "deputados" / f"{p['id_fonte']}.json", ficha)
        _gravar(destino / "deputados.json", sorted(int(p["id_fonte"]) for p in parlamentares if (p.get("detalhes") or {}).get("naLista")))

    orgaos: dict[str, list] = {}
    for o in armazem.ler(CHAVE, "orgao_deputado"):
        orgaos.setdefault(o["parlamentar"], []).append(o)
    if orgaos:
        _gravar(destino / "orgaos_deputados.json", {
            did: [{"sigla": o["sigla"], "nome": o.get("nome"), "cargo": o.get("cargo"), "inicio": o.get("inicio"), "fim": o.get("fim")}
                  for o in sorted(lista, key=lambda o: (o.get("detalhes") or {}).get("ordem", 0))] for did, lista in orgaos.items()})

    blocos = sorted(armazem.ler(CHAVE, "bloco"), key=lambda b: (b.get("detalhes") or {}).get("ordem", 0))
    if blocos:
        _gravar(destino / "blocos.json", [{"nome": b["nome"], "federacao": b.get("federacao", False), "partidos": b.get("partidos", [])} for b in blocos])

    historico = list(armazem.ler(CHAVE, "blocos_historico"))
    if historico:
        historico.sort(key=lambda h: h["id_fonte"])
        _gravar(destino / "blocos_historico.json", [{"desde": h["desde"], "legislatura": h["legislatura"], "blocos": h["blocos"]} for h in historico])

    presenca: dict[str, dict] = {}
    for r in armazem.ler(CHAVE, "presenca"):
        ano = str(r["ano"])
        det = r.get("detalhes") or {}
        v = presenca.setdefault(ano, {"sessoesDeliberativas": None, "deputados": {}})
        if r.get("parlamentar") is None:
            v["sessoesDeliberativas"] = det.get("sessoesDeliberativas")
        else:
            v["deputados"][r["parlamentar"]] = {"sessoes": r.get("sessoes"), "comissoes": det.get("comissoes"), "outros": det.get("outros")}
    if presenca:
        _gravar(destino / "presenca_eventos.json", dict(sorted(presenca.items())))

    recursos = {r["parlamentar"]: r["recursos"] for r in armazem.ler(CHAVE, "recursos_deputado")}
    if recursos:
        _gravar(destino / "camara_recursos.json", {"recursos": recursos})
