"""Constantes, registros auxiliares e funções que o coletor das Assembleias com SAPL (`estaduais-sapl`) e a ponte com o formato antigo usam.

Sem rede aqui: quem baixa é o `Coletor` (`self.get/json/baixar`, via `coleta.adaptadores.sapl`).

- A lista de UFs e hosts vem de `fontes/estaduais-sapl.yaml`: uma fonte `sapl_estadual_<UF>` (tipo SAPL) por Assembleia. Acrescentar uma UF é
  acrescentar essa fonte no YAML (`assembleias()`).
- `fonte_id(uf)` = `estaduais-sapl.sapl_estadual_<UF>`: cada UF tem o seu, então registros de UFs diferentes convivem nos mesmos arquivos do armazém
  (`substituir_uf` troca só os da UF).
- `ColetaArquivo`, `Visto`, `MateriaVotada`: registros auxiliares que guardam o que os arquivos antigos tinham fora dos dados (`coletadoEm`, `vistas`) e a
  descrição das matérias votadas.
- `ler`/`escrever`: arquivo antigo em JSON compacto, chaves ordenadas.
"""

import json
import re
from collections.abc import Callable
from pathlib import Path

import yaml

from coleta.base import RAIZ
from nucleo.esquemas import Parlamentar, Proposicao, Tramitacao, Votacao, Voto
from nucleo.esquemas.base import Registro
from nucleo.esquemas.fontes import Coletor as RegistroColetor

CHAVE = "estaduais-sapl"
YAML = RAIZ / "fontes" / f"{CHAVE}.yaml"
NOME_FONTE = re.compile(r"sapl_estadual_([A-Z]{2})")
MOVIMENTOS_POR_EXECUCAO = 400   # tramitações lidas (um GET por matéria) por UF e execução; o resto fica para os próximos dias
# só projetos de verdade; requerimentos e indicações são milhares por ano e pesariam no repositório
TIPO_PROJETO = re.compile(r"^(projeto|proposta de emenda|medida provis)", re.I)


class ColetaArquivo(Registro):
    """`coletadoEm` de um arquivo antigo (`materias_<ano>.json`) de uma UF."""

    ENTIDADE = "coleta_arquivo"
    arquivo: str
    coletado_em: str


class Visto(Registro):
    """Dia em que a tramitação de `item` (id da matéria) foi lida (`vistas` de `materias_<ano>.json`)."""

    ENTIDADE = "visto"
    arquivo: str
    item: str
    dia: str


class MateriaVotada(Registro):
    """Matéria de uma votação nominal (de deputado ou não); `id_fonte` = id da matéria no SAPL."""

    ENTIDADE = "materia_votada"
    tipo: str | None = None
    tipo_descricao: str | None = None
    numero: int | str | None = None
    ementa: str | None = None


MODELOS = {m.ENTIDADE: m for m in (Parlamentar, Proposicao, Tramitacao, Votacao, Voto, ColetaArquivo, Visto, MateriaVotada)}


def fonte_id(uf: str) -> str:
    return f"{CHAVE}.sapl_estadual_{uf}"


def casa(uf: str) -> str:
    return f"al{uf.lower()}"


def assembleias(cadastro: RegistroColetor | None = None) -> dict[str, str]:
    """{UF: host do SAPL} das fontes `sapl_estadual_<UF>` do registro (do YAML, quando não vier um)."""
    if cadastro is None:
        cadastro = RegistroColetor.model_validate(yaml.safe_load(YAML.read_text(encoding="utf-8")))
    achados = {}
    for f in cadastro.fontes:
        m = NOME_FONTE.fullmatch(f.nome)
        if m:
            achados[m.group(1)] = f.host
    return achados


UFS = tuple(assembleias())


def visto(uf: str, ano: int, item, dia: str) -> Visto:
    return Visto(fonte_id=fonte_id(uf), id_fonte=f"materias|{item}", ano=ano, arquivo="materias", item=str(item), dia=dia)


def coleta_arquivo(uf: str, ano: int, dia: str) -> ColetaArquivo:
    return ColetaArquivo(fonte_id=fonte_id(uf), id_fonte=f"materias-{ano}", ano=ano, arquivo="materias", coletado_em=dia)


def link_materia(host: str, mid) -> str:
    return f"https://{host}/materia/{mid}"


def link_parlamentar(host: str, pid) -> str:
    return f"https://{host}/parlamentar/{pid}"


def ler(caminho: Path, padrao=None):
    return json.loads(Path(caminho).read_text(encoding="utf-8")) if Path(caminho).exists() else padrao


def escrever(caminho: Path, obj) -> None:
    """Arquivo no formato antigo de `dados/`: JSON compacto com as chaves ordenadas."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def da_uf(coletor_ou_armazem, uf: str, entidade: str, ano: int | None = None) -> list[dict]:
    """Registros da UF na entidade (e ano, se dado), como dicts do armazém."""
    armazem = getattr(coletor_ou_armazem, "armazem", coletor_ou_armazem)
    fid = fonte_id(uf)
    return [d for d in armazem.ler(CHAVE, entidade, ano) if d["fonte_id"] == fid]


def substituir_uf(coletor, uf: str, entidade: str, ano: int | None, registros, descartar: Callable[[dict], bool] | None = None) -> int:
    """Troca no arquivo da entidade e do ano os registros da UF (ou só os que `descartar(dict)` indicar) pelos `registros`; as outras UFs ficam."""
    fid = fonte_id(uf)
    registros = list(registros)
    mantidos = [MODELOS[entidade].model_validate(d) for d in coletor.armazem.ler(CHAVE, entidade, ano)
                if d["fonte_id"] != fid or (descartar is not None and not descartar(d))]
    coletor.armazem.substituir(CHAVE, entidade, ano, [*mantidos, *registros])
    coletor.contagem[entidade] = coletor.contagem.get(entidade, 0) + len(registros)
    return len(registros)
