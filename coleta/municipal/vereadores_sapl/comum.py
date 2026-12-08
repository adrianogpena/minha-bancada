"""Constantes e registros do coletor de vereadores pelo SAPL das Câmaras Municipais (sistema do Interlegis).

Pasta `vereadores-sapl`, três entidades além da `coleta_arquivo` (de `coleta.municipal.vereadores.comum`):
  `camara`     (fonte `interlegis_sapl_cm`)  uma por Câmara descoberta no diretório do Interlegis: `id_fonte` = CNPJ, `url` = SAPL da Câmara.
  `leitura`    (fonte `sapl_camara_vereadores`)  a última leitura do SAPL de cada Câmara: `lido_em` e, se deu erro, `erro`; `id_fonte` = URL do SAPL.
  `parlamentar` um mandato por registro: `detalhes` com municipio, camara, nomeParlamentar, cargo, idParlamentar, titular, ingresso e afastamento.
"""

from nucleo.esquemas import Parlamentar
from nucleo.esquemas.base import Registro

CHAVE = "vereadores-sapl"
CASA = "camara_municipal"
LEGISLATURA = "2025-2028"
INTERLEGIS = "https://www12.senado.leg.br/interlegis/orgaosatendidos"
UFS_PADRAO = ["MG", "PR", "SP", "PE", "BA", "MT", "PB", "RS", "RN", "PI", "RO", "RJ", "CE", "TO", "GO", "SC", "AM",
              "ES", "PA", "MA", "AC", "MS", "AP", "AL", "RR", "SE"]   # todas as UFs com Câmaras no SAPL, maiores primeiro
DESCOBERTA_DIAS = 30
REVISITA_DIAS = 7
REVISITA_VAZIA_DIAS = 30
PAGINAS_MAX = 150
TRABALHADORES = 8        # um host por Câmara: 8 Câmaras ao mesmo tempo, no máximo 2 conexões em cada

# `fonte_id` dos registros: `<CHAVE>.<nome>` do registro de fontes (fontes/vereadores-sapl.yaml)
F_INTERLEGIS = f"{CHAVE}.interlegis_sapl_cm"
F_SAPL = f"{CHAVE}.sapl_camara_vereadores"


class Camara(Registro):
    ENTIDADE = "camara"
    uf: str
    nome: str
    cnpj: str
    municipio: str | None = None


class Leitura(Registro):
    ENTIDADE = "leitura"
    uf: str
    nome: str
    cnpj: str
    municipio: str | None = None
    lido_em: str
    erro: str | None = None


def mandato(uf: str, item: dict) -> Parlamentar:
    """`item` no formato de `itens` de `vereadores_sapl.json`."""
    detalhes = {k: item.get(k) for k in ("municipio", "camara", "nomeParlamentar", "cargo", "idParlamentar", "titular", "ingresso", "afastamento")}
    ident = item.get("idParlamentar")
    return Parlamentar(fonte_id=F_SAPL, id_fonte=f"{item['camara']}|{'' if ident is None else ident}|{item.get('ingresso') or ''}|{int(bool(item.get('titular')))}",
                       url=f"{item['camara']}/parlamentar/{ident}" if ident is not None else item["camara"], casa=CASA, uf=uf, nome=item["nome"],
                       legislatura=LEGISLATURA, detalhes=detalhes)


def trocar(c, modelo, entidade: str, uf: str, novos) -> None:
    """Troca o que `uf` tem na entidade (a partição `sem-ano`); as outras UFs ficam como estão."""
    manter = [modelo.model_validate(r) for r in c.armazem.ler(c.CHAVE, entidade) if r["uf"] != uf]
    c.substituir(entidade, None, [*manter, *novos])
