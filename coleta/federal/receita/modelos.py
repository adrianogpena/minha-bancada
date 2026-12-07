"""Registros do coletor receita e a conversão de/para o formato antigo (dados/receita/cnpj/<NN>.json, tabelas.json e _coleta.json).

A empresa do formato antigo vira `Empresa`: razão social e UF ficam tipadas e o resto, com o mesmo nome de chave, em `detalhes`. `id_fonte` é a
raiz do CNPJ (8 dígitos). Nada de CPF: os sócios guardam só nome, qualificação, entrada e tipo.
"""

from nucleo.esquemas.base import Registro

FONTE_ID = "receita.receita_cnpj"
FONTE_MARCA = "receita"
MARCA = "base"
PAGINA = "https://arquivos.receitafederal.gov.br/index.php/s/YggdBLfdninEJX9"
EXTRAS_DA_MARCA = ("assinatura",)   # só do coletor novo: não volta no `_coleta.json` antigo
NOMES_DE_TABELA = ("cnae", "natureza", "qualificacao", "municipio")


class Empresa(Registro):
    ENTIDADE = "empresa"
    nome: str | None = None   # razão social
    uf: str | None = None


class Tabela(Registro):
    """Descrição dos códigos usados (CNAE, natureza jurídica, qualificação de sócio, município): `detalhes` = {código: descrição}."""

    ENTIDADE = "tabela"


class Marca(Registro):
    """Marca da última coleta (o `_coleta.json` antigo): `detalhes` = competencia, coletadoEm, empresas, fonte, versao (+ assinatura)."""

    ENTIDADE = "marca"


def empresa(raiz: str, e: dict) -> Empresa:
    detalhes = {k: v for k, v in e.items() if k not in ("razaoSocial", "uf")}
    return Empresa(fonte_id=FONTE_ID, id_fonte=raiz, url=PAGINA, nome=e.get("razaoSocial"), uf=e.get("uf"), detalhes=detalhes)


def para_legado(r: dict) -> dict:
    """O dict antigo de um registro `empresa` lido do armazém (chaves sem valor ficam de fora, como o coletor antigo gravava)."""
    e = dict(r.get("detalhes") or {})
    if r.get("nome") is not None:
        e["razaoSocial"] = r["nome"]
    if r.get("uf") is not None:
        e["uf"] = r["uf"]
    return e


def tabela(nome: str, codigos: dict) -> Tabela:
    return Tabela(fonte_id=FONTE_ID, id_fonte=nome, url=PAGINA, detalhes=codigos)


def marca(**detalhes) -> Marca:
    return Marca(fonte_id=FONTE_MARCA, id_fonte=MARCA, detalhes=detalhes)


def coleta_antiga(marca_gravada: dict) -> dict:
    return {k: v for k, v in (marca_gravada.get("detalhes") or {}).items() if k not in EXTRAS_DA_MARCA}
