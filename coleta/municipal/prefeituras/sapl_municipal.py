"""Câmaras Municipais de capitais que usam o SAPL (AC, RR, RN, PB): o Executivo consta como autor das matérias, então basta achar esse autor."""

import re

from coleta.adaptadores import sapl
from coleta.municipal.prefeituras import comum
from nucleo.normalizar import sem_acento

# projetos, vetos e mensagens do prefeito; emendas, pareceres e requerimentos ficam de fora
TIPO_PREFEITO = re.compile(r"^(projeto de lei|lei ordin|proposta de emenda|projeto de emenda|medida provis|veto|mensagem)", re.I)
NAO_PREFEITO = re.compile(r"legislativo|substitutivo", re.I)


def autores_prefeitura(c, host: str) -> set[int]:
    ids = {a["id"] for a in sapl.paginar(c, host, "base/autor")
           if re.search(r"prefeit|executivo", sem_acento(f"{a.get('nome')} {a.get('cargo')}"))}
    if not ids:
        raise RuntimeError("autor do prefeito não encontrado")
    return ids


def coletar(c, uf: str, host: str) -> None:
    autores = autores_prefeitura(c, host)
    tipos = {i: t for i, t in sapl.tipos_materia(c, host).items()
             if TIPO_PREFEITO.match(t["descricao"].strip()) and not NAO_PREFEITO.search(t["descricao"])}
    for ano in range(comum.ANO_INICIAL, c.hoje.year + 1):
        c.checar_prazo()
        if not comum.relida(c, uf, ano):
            continue
        itens = {}
        for tid, t in tipos.items():
            for m in sapl.paginar(c, host, "materia/materialegislativa", ano=ano, tipo=tid):
                if autores & set(m.get("autores") or []):
                    itens[str(m["id"])] = sapl.compactar_materia(m, {tid: t})
        comum.gravar_ano(c, uf, ano, host, itens, lambda k, m: f"https://{host}/materia/{k}")
