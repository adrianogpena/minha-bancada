"""Ponte com o formato antigo de `dados/` para o Senado (as legislaturas estão em `legado_legislaturas`).

Arquivos: `senado.json`, `senado_votacoes/<ano>.json` (e `_rotulos.json`, que se refaz dos votos), `senado_ceaps.json`, `senado_recursos.json`,
`senado_aposentados.json`, `senado_ficha.json`, `senado_autorias.json`, `senado_materias.json`, `senado_processos/<ano>.json` e `senado_atividade.json`.

Mapa (entidade do novo armazém <- arquivo antigo):
- `parlamentar` <- `senado.json`: `id`, `nome`, `nomeCivil`, `partido`, `uf`, `foto`, `email` nos campos do esquema; `pagina` é a `url` (sem ela, a
  página do perfil); `titular`, `exercicioDesde`, `genero`, `participacao` e `fimMandato` em `detalhes`; `detalhes.ordem` é a posição na lista.
- `votacao` <- `senado_votacoes/<ano>.json`: `data`, `descricao`, `proposicao`, `resultadoTexto` (= `resultado`) nos campos do esquema; `hora`,
  `propId`, `ementa`, `aprovada`, `secreta`, `totais`, `sessao`, `processo` e `orientacoes` em `detalhes`.
- `voto` <- `votos` da votação: `[código do senador, voto, rótulo]` -> `parlamentar`, `voto`, `detalhes.rotulo` e `detalhes.ordem`.
- `despesa` (`tipo="cota"`) <- `senado_ceaps.json`: `mes`, `data`, `valor`, `categoria` (= `tipo`), `fornecedor`, `documento` (= `cnpj`);
  `detalhes.ordem` é a posição na lista do senador.
- `recursos_senador` <- `senado_recursos.json` (`recursos` e `escritorios` do senador; `ano` do registro é o ano do arquivo).
- `aposentado` <- `senado_aposentados.json` (`coletadoEm` = `coletado_em` de cada registro).
- `ficha` <- `senado_ficha.json`; `atividade` <- `senado_atividade.json`.
- `proposicao` e `autoria` <- `senado_autorias.json` (a matéria é uma só, as autorias são uma por senador; `detalhes` da proposição: `processo`,
  `dataSituacao`, `atualizadoEm`). `senado_materias.json` se refaz das proposições de tipo projeto; a matéria que só consta nele (sem autoria
  guardada) vira `proposicao` com `detalhes.soMateria`.
- `processo` <- `senado_processos/<ano>.json`: `processo`, `atualizadoEm`, `consultadoEm`, `camara` e `camaraNumero` nos campos do registro; o
  resto em `detalhe`.
"""

import json
from collections.abc import Iterator
from pathlib import Path

from coleta.senado.registros import (
    CHAVE, F_ATIVIDADE, F_FICHA, F_PROCESSO, F_PROCESSOS, F_RECURSOS, PAGINA_SENADOR, PAGINA_TRANSPARENCIA, TIPOS_PROJETO_SENADO,
    AtividadeSenador, FichaSenador, ProcessoSenado, RecursosSenador, aposentados_da_lista, despesas_da_cota, parlamentar_do_senado,
    proposicao_e_autoria, votacao_e_votos)
from nucleo.armazem import Armazem
from nucleo.esquemas import Proposicao

ARQUIVOS = ["senado.json", "senado_votacoes/[0-9]*.json", "senado_ceaps.json", "senado_recursos.json", "senado_aposentados.json", "senado_ficha.json",
            "senado_autorias.json", "senado_materias.json", "senado_processos/[0-9]*.json", "senado_atividade.json"]

CAMPOS_PROCESSO = ("processo", "atualizadoEm", "consultadoEm", "camara", "camaraNumero")


def _ler(caminho: Path, padrao=None):
    return json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else padrao


def migrar(dados: Path) -> Iterator:
    dados = Path(dados)
    for ordem, s in enumerate(_ler(dados / "senado.json", []) or []):
        yield parlamentar_do_senado(s, ordem)

    for arq in sorted((dados / "senado_votacoes").glob("[0-9]*.json"), key=lambda p: p.stem):
        for v in (_ler(arq, {}) or {}).values():
            votacao, votos = votacao_e_votos(v, v.get("orientacoes"))
            yield votacao
            yield from votos

    ceaps = _ler(dados / "senado_ceaps.json", {}) or {}
    for cod, itens in (ceaps.get("itens") or {}).items():
        yield from despesas_da_cota(cod, ceaps["ano"], itens)

    recursos = _ler(dados / "senado_recursos.json", {}) or {}
    ano = recursos.get("ano")
    por_senador = recursos.get("recursos") or {}
    escritorios = recursos.get("escritorios") or {}
    for sid in sorted(set(por_senador) | set(escritorios), key=lambda s: (len(s), s)):
        yield RecursosSenador(fonte_id=F_RECURSOS, id_fonte=sid, url=f"{PAGINA_TRANSPARENCIA}/{sid}", ano=ano, parlamentar=sid,
                              recursos=por_senador.get(sid), escritorios=escritorios.get(sid))

    aposentados = _ler(dados / "senado_aposentados.json", {}) or {}
    yield from aposentados_da_lista(aposentados.get("itens") or [], aposentados.get("coletadoEm"))

    for sid, f in (_ler(dados / "senado_ficha.json", {}) or {}).items():
        yield FichaSenador(fonte_id=F_FICHA, id_fonte=sid, url=f"{PAGINA_SENADOR}/{sid}", parlamentar=sid, comissoes=f.get("comissoes", []),
                           mandatos=f.get("mandatos", []))

    vistas: set[str] = set()
    for sid, itens in (_ler(dados / "senado_autorias.json", {}) or {}).items():
        for ordem, a in enumerate(itens):
            proposicao, autoria = proposicao_e_autoria(sid, a, ordem)
            vistas.add(a["id"])
            yield proposicao
            yield autoria
    for mid, m in (_ler(dados / "senado_materias.json", {}) or {}).items():
        if mid not in vistas:
            yield Proposicao(fonte_id=F_PROCESSOS, id_fonte=mid, casa="senado", data=m.get("dataApresentacao"), situacao=m.get("situacao"),
                             detalhes={"processo": m.get("processo"), "dataSituacao": m.get("dataSituacao"), "soMateria": True})

    for arq in sorted((dados / "senado_processos").glob("[0-9]*.json"), key=lambda p: p.stem):
        for mid, r in (_ler(arq, {}) or {}).items():
            yield ProcessoSenado(
                fonte_id=F_PROCESSO, id_fonte=mid, ano=int(arq.stem), processo=r.get("processo"), atualizado_em=r.get("atualizadoEm"),
                consultado_em=r.get("consultadoEm"), camara=r.get("camara"), camara_numero=r.get("camaraNumero"),
                detalhe={k: v for k, v in r.items() if k not in CAMPOS_PROCESSO})

    for sid, a in (_ler(dados / "senado_atividade.json", {}) or {}).items():
        yield AtividadeSenador(fonte_id=F_ATIVIDADE, id_fonte=sid, url=f"{PAGINA_SENADOR}/{sid}", parlamentar=sid, atividade=a)


def _gravar(caminho: Path, obj) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def _ordem(r: dict) -> int:
    return (r.get("detalhes") or {}).get("ordem", 0)


def _senadores(armazem: Armazem, destino: Path) -> None:
    achados = sorted(armazem.ler(CHAVE, "parlamentar"), key=_ordem)
    if not achados:
        return
    lista = []
    for p in achados:
        det = p.get("detalhes") or {}
        pagina = p.get("url")
        lista.append({"titular": det.get("titular"), "exercicioDesde": det.get("exercicioDesde"), "id": p["id_fonte"], "nome": p.get("nome"),
                      "nomeCivil": p.get("nome_civil"), "partido": p.get("partido"), "uf": p.get("uf"), "foto": p.get("foto"),
                      "pagina": None if pagina == f"{PAGINA_SENADOR}/{p['id_fonte']}" else pagina, "email": p.get("email"), "genero": det.get("genero"),
                      "participacao": det.get("participacao"), "fimMandato": det.get("fimMandato")})
    _gravar(destino / "senado.json", lista)


def _votacoes(armazem: Armazem, destino: Path) -> None:
    rotulos: dict[str, dict[str, int]] = {}
    for ano in armazem.anos(CHAVE, "votacao"):
        votos: dict[str, list] = {}
        for x in sorted(armazem.ler(CHAVE, "voto", ano), key=lambda x: (x["votacao"], (x.get("detalhes") or {}).get("ordem", 0))):
            rotulo = (x.get("detalhes") or {}).get("rotulo")
            votos.setdefault(x["votacao"], []).append([x["parlamentar"], x["voto"], *([rotulo] if rotulo is not None else [])])
            if rotulo is not None:
                r = rotulos.setdefault(x["voto"], {})
                r[rotulo] = r.get(rotulo, 0) + 1
        mapa = {}
        for v in armazem.ler(CHAVE, "votacao", ano):
            det = v.get("detalhes") or {}
            item = {"id": v["id_fonte"], "data": v.get("data"), "hora": det.get("hora"), "descricao": v.get("descricao", ""), "proposicao": v.get("proposicao"),
                    **{k: det.get(k) for k in ("propId", "ementa", "aprovada")}, "resultadoTexto": v.get("resultado"),
                    **{k: det.get(k) for k in ("secreta", "totais", "sessao", "processo")}, "votos": votos.get(v["id_fonte"], [])}
            if "orientacoes" in det:
                item["orientacoes"] = det["orientacoes"]
            mapa[v["id_fonte"]] = item
        _gravar(destino / "senado_votacoes" / f"{ano}.json", mapa)
    if rotulos:
        _gravar(destino / "senado_votacoes" / "_rotulos.json", rotulos)


def _ceaps(armazem: Armazem, destino: Path) -> None:
    anos = armazem.anos(CHAVE, "despesa")
    if not anos:
        return
    ano = anos[-1]
    por: dict[str, list] = {}
    for d in sorted(armazem.ler(CHAVE, "despesa", ano), key=_ordem):
        por.setdefault(d["parlamentar"], []).append({"mes": d.get("mes"), "tipo": d.get("categoria"), "valor": d.get("valor"), "fornecedor": d.get("fornecedor"),
                                                     "cnpj": d.get("documento"), "data": d.get("data")})
    _gravar(destino / "senado_ceaps.json", {"ano": ano, "itens": por})


def _recursos(armazem: Armazem, destino: Path) -> None:
    anos = armazem.anos(CHAVE, "recursos_senador")
    if not anos:
        return
    recursos, escritorios = {}, {}
    for r in armazem.ler(CHAVE, "recursos_senador", anos[-1]):
        if r.get("recursos") is not None:
            recursos[r["parlamentar"]] = r["recursos"]
        if r.get("escritorios") is not None:
            escritorios[r["parlamentar"]] = r["escritorios"]
    _gravar(destino / "senado_recursos.json", {"ano": anos[-1], "recursos": recursos, "escritorios": escritorios})


def _aposentados(armazem: Armazem, destino: Path) -> None:
    achados = sorted(armazem.ler(CHAVE, "aposentado"), key=_ordem)
    if achados:
        _gravar(destino / "senado_aposentados.json", {"coletadoEm": achados[0].get("coletado_em"), "itens": [
            {"nome": a["nome"], "tipo": a["tipo"], "inicio": a.get("inicio"), "valor": a.get("valor")} for a in achados]})


def _autorias(armazem: Armazem, destino: Path) -> None:
    materias = {p["id_fonte"]: p for p in armazem.ler(CHAVE, "proposicao")}
    autorias: dict[str, list] = {}
    for a in sorted(armazem.ler(CHAVE, "autoria"), key=_ordem):
        p = materias[a["proposicao"]]
        det = p.get("detalhes") or {}
        autorias.setdefault(a["parlamentar"], []).append({
            "id": p["id_fonte"], "processo": det.get("processo"), "tipo": p.get("tipo"), "numero": p.get("numero"), "ano": p.get("ano"), "ementa": p.get("ementa"),
            "principal": a.get("principal", False),
            **({"totalAutores": a["total_autores"], "coautores": a.get("coautores"), "partidosDistintos": a.get("partidos_distintos")}
               if a.get("total_autores") is not None else {}),
            **({"parceiros": a["parceiros"]} if a.get("parceiros") is not None else {}),
            "dataApresentacao": p.get("data"), "situacao": p.get("situacao"), "dataSituacao": det.get("dataSituacao"),
            **({"atualizadoEm": det["atualizadoEm"]} if "atualizadoEm" in det else {})})
    if autorias:
        _gravar(destino / "senado_autorias.json", autorias)
    projetos = {mid: {"situacao": p.get("situacao"), "dataSituacao": (p.get("detalhes") or {}).get("dataSituacao"), "dataApresentacao": p.get("data"),
                      "processo": (p.get("detalhes") or {}).get("processo")}
                for mid, p in materias.items() if p.get("tipo") in TIPOS_PROJETO_SENADO or (p.get("detalhes") or {}).get("soMateria")}
    if projetos:
        _gravar(destino / "senado_materias.json", projetos)


def _processos(armazem: Armazem, destino: Path) -> None:
    for ano in armazem.anos(CHAVE, "processo"):
        mapa = {}
        for r in armazem.ler(CHAVE, "processo", ano):
            campos = {"processo": r.get("processo"), "atualizadoEm": r.get("atualizado_em"), "consultadoEm": r.get("consultado_em"),
                      "camara": r.get("camara"), "camaraNumero": r.get("camara_numero")}
            mapa[r["id_fonte"]] = {**(r.get("detalhe") or {}), **{k: v for k, v in campos.items() if v is not None}}
        _gravar(destino / "senado_processos" / f"{ano}.json", dict(sorted(mapa.items(), key=lambda kv: int(kv[0]))))


def exportar(base: Path, destino: Path) -> None:
    """Refaz os arquivos antigos do Senado em `destino` (a árvore `dados/`)."""
    armazem, destino = Armazem(Path(base)), Path(destino)
    _senadores(armazem, destino)
    _votacoes(armazem, destino)
    _ceaps(armazem, destino)
    _recursos(armazem, destino)
    _aposentados(armazem, destino)
    fichas = {r["parlamentar"]: {"comissoes": r.get("comissoes", []), "mandatos": r.get("mandatos", [])} for r in armazem.ler(CHAVE, "ficha")}
    if fichas:
        _gravar(destino / "senado_ficha.json", fichas)
    _autorias(armazem, destino)
    _processos(armazem, destino)
    atividade = {r["parlamentar"]: r["atividade"] for r in armazem.ler(CHAVE, "atividade")}
    if atividade:
        _gravar(destino / "senado_atividade.json", atividade)
