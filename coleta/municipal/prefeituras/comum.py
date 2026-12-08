"""Constantes e registros que os coletores de prefeituras (projetos que o prefeito de cada capital enviou à Câmara Municipal) usam.

Sem rede aqui: quem baixa é o `Coletor` (`self.get/json/post/baixar`). Cada projeto é uma `Proposicao` (pasta `prefeituras`, `casa` = `prefeitura_<UF>`):
  id_fonte  a chave do arquivo antigo (SAPL: id da matéria; SP: `PL-1-2026`; BA: `PLE-10/2025`; GO: `PL-10-2026`; veto de SP: `VET-<chave>`).
  detalhes  tipoDescricao, emTramitacao, linkTexto e, no SAPL, idsAutores (os mesmos nomes de chave do arquivo antigo).
O `ano` do registro (a partição) é o do arquivo antigo (`prefeitura_<ano>.json`); quando o ano do projeto é outro (GO), ele vai em `detalhes.anoProjeto`; `ColetaArquivo` guarda `coletadoEm` e o host de cada arquivo, `Visto` os
projetos de SP já consultados.
"""

import json
from collections.abc import Iterable
from datetime import date
from pathlib import Path

from coleta.adaptadores import sapl
from nucleo.esquemas import Proposicao
from nucleo.esquemas.base import Registro

CHAVE = "prefeituras"
ANO_INICIAL = 2025  # mandato atual começa em 1º de janeiro de 2025
RENOVAR_ANO_ANTIGO_DIAS = sapl.RENOVAR_ANO_ANTIGO_DIAS

# UF da capital -> (código TSE do município, host do SAPL da Câmara Municipal).
# Câmaras de capitais com API aberta, dados atuais e o Executivo registrado como autor, verificadas em 2026-10.
# Ficaram de fora Porto Velho e Fortaleza (matérias do Executivo sem autor), Manaus e Palmas (sem dados atuais).
# Sem coletor (motivos em dados/municipais/capitais_sem_dados.md): Curitiba (CAPTCHA), Campo Grande e Florianópolis (reCAPTCHA), Cuiabá, São Luís
# e Vitória (site bloqueia scripts), Teresina (senha), Belém (sem projetos do Executivo), Maceió (dados incompletos), Macapá (sem API), Aracaju
# (SAPL antigo com 503); Recife tem SAPL, mas ficou em manutenção (503); Rio de Janeiro, Belo Horizonte e Porto Alegre não responderam.
CAMARAS = {
    "AC": ("01392", "sapl.riobranco.ac.leg.br"),
    "RR": ("03018", "sapl.boavista.rr.leg.br"),
    "RN": ("17612", "sapl.natal.rn.leg.br"),
    "PB": ("20516", "sapl.joaopessoa.pb.leg.br"),
}
# Câmaras com sistema próprio (um módulo cada: sp.py, ba.py, go.py)
OUTRAS = {"SP": ("71072", "splegisconsulta.saopaulo.sp.leg.br"),
          "BA": ("38490", "cmsalvador.sys.inf.br/cl/prop_interna/"),
          "GO": ("93734", "suap.camaragyn.go.gov.br")}
TODAS = {**CAMARAS, **OUTRAS}

# `fonte_id` dos registros: `<CHAVE>.<nome>` do registro de fontes (fontes/prefeituras.yaml)
FONTES = {**{uf: f"{CHAVE}.sapl_municipal_{uf}" for uf in CAMARAS}, "SP": f"{CHAVE}.splegis_consulta", "BA": f"{CHAVE}.ba_salvador",
          "GO": f"{CHAVE}.go_suap"}
F_SP_PROMOVENTES = f"{CHAVE}.splegis_promoventes"
F_SP_PROJETOS = f"{CHAVE}.splegis_projetos"
F_BA_TRAM = f"{CHAVE}.ba_salvador_tram"


def casa(uf: str) -> str:
    return f"prefeitura_{uf}"


class ColetaArquivo(Registro):
    """`coletadoEm` e o host de um `prefeitura_<ano>.json` antigo."""

    ENTIDADE = "coleta_arquivo"
    uf: str
    coletado_em: str
    host: str


class Visto(Registro):
    """Projeto de SP já consultado (tipo|numero|ano): as próximas execuções olham só os novos."""

    ENTIDADE = "visto"
    uf: str
    item: str
    dia: str


def materia(uf: str, chave, m: dict, ano_arquivo: int, url_padrao: str) -> Proposicao:
    """`m` no formato do item de `materias` do arquivo antigo."""
    detalhes = {"tipoDescricao": m.get("tipoDescricao"), "emTramitacao": m.get("emTramitacao"), "linkTexto": m.get("linkTexto")}
    if "idsAutores" in m:
        detalhes["idsAutores"] = m["idsAutores"]
    ano = m.get("ano") if m.get("ano") is not None else ano_arquivo
    if ano != ano_arquivo:
        detalhes["anoProjeto"] = ano   # o registro fica no ano do arquivo antigo (a partição); o do projeto só difere em GO
    return Proposicao(fonte_id=FONTES[uf], id_fonte=str(chave), url=m.get("linkTexto") or url_padrao, casa=casa(uf), tipo=m.get("tipo"),
                      numero=None if m.get("numero") is None else str(m["numero"]), ano=ano_arquivo,
                      ementa=m.get("ementa"), data=m.get("dataApresentacao"), situacao=m.get("situacao"), detalhes=detalhes)


def relida(c, uf: str, ano: int) -> bool:
    """Ano corrente: sempre. Anos anteriores: só depois de RENOVAR_ANO_ANTIGO_DIAS da última leitura (ou sem leitura)."""
    if ano >= c.hoje.year:
        return True
    antigo = next((r for r in c.armazem.ler(c.CHAVE, "coleta_arquivo", ano) if r["uf"] == uf), None)
    return antigo is None or (c.hoje - date.fromisoformat(antigo["coletado_em"])).days >= RENOVAR_ANO_ANTIGO_DIAS


def gravar_ano(c, uf: str, ano: int, host: str, materias: dict[str, dict], url_padrao, extras: Iterable[Registro] = ()) -> None:
    """Troca os projetos de `uf` no ano (as outras UFs ficam como estão) e anota a leitura do arquivo."""
    novos = [materia(uf, k, m, ano, url_padrao(k, m)) for k, m in materias.items()]
    manter = [Proposicao.model_validate(r) for r in c.armazem.ler(c.CHAVE, "proposicao", ano) if r["casa"] != casa(uf)]
    c.substituir("proposicao", ano, [*manter, *novos])
    c.gravar([ColetaArquivo(fonte_id=FONTES[uf], id_fonte=f"{uf}-{ano}", ano=ano, uf=uf, coletado_em=c.hoje.isoformat(), host=host), *extras])


def ler(caminho: Path, padrao=None):
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else padrao


def escrever(caminho: Path, obj) -> None:
    """Arquivo no formato antigo de `dados/`: JSON compacto com as chaves ordenadas."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
