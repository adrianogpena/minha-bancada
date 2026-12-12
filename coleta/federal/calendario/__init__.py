"""Calendário legislativo: sessões do Plenário e reuniões de comissão da Câmara e do Senado, com a pauta de cada uma.

Câmara: `/eventos` (uma semana por vez, 100 eventos por página) e `/eventos/{id}/pauta` (itens da pauta; um pedido por evento). Senado:
`comissao/agenda/{início}/{fim}`, que já traz as partes e os itens de cada reunião, com o resultado quando a reunião acontece.
A pauta do Plenário do Senado não tem endpoint aberto achado (ver FUTURAS_IMPLEMENTACOES.md).

Grava `Pauta` (um por evento, no ano da data): `id_fonte` = id do evento na Casa. Cada item guarda o rótulo ("PL 123/2025"), a ordem e,
na Câmara, o id da proposição (`prop`); ementa e autores vêm da proposição, no `gerar`. A janela lida é de DIAS_ATRAS dias antes de hoje a
DIAS_A_FRENTE depois (na coleta completa, desde 1º de janeiro). A pauta só é relida para eventos de PAUTA_ATRAS dias atrás a PAUTA_A_FRENTE
dias à frente, no máximo ORCAMENTO_PAUTAS por coleta; fora disso fica a última pauta lida.
"""

import html
import re
from datetime import date, timedelta
from typing import Any

from coleta.base import Coletor as Base
from nucleo.esquemas import Pauta

CAMARA_API = "https://dadosabertos.camara.leg.br/api/v2"
SENADO_API = "https://legis.senado.leg.br/dadosabertos"
JSON = {"Accept": "application/json"}
DIAS_ATRAS = 7
DIAS_A_FRENTE = 60
PAUTA_ATRAS = 3
PAUTA_A_FRENTE = 14
ORCAMENTO_PAUTAS = 500
POR_PAGINA = 100
MAX_PAGINAS = 20
DIAS_POR_PEDIDO = 7
MAX_TITULO = 300


def limpar(texto: str | None) -> str | None:
    """Texto sem marcas HTML, com espaços simples e no máximo MAX_TITULO caracteres."""
    if not texto:
        return None
    t = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", texto)).split())
    return (t[:MAX_TITULO - 1].rstrip() + "…") if len(t) > MAX_TITULO else (t or None)


def como_lista(x: Any) -> list:
    """A API do Senado devolve objeto quando há um item e lista quando há vários."""
    return x if isinstance(x, list) else [x] if x else []


def dia_e_hora(texto: str | None) -> tuple[str | None, str | None]:
    """("2026-12-08", "10:00") de "2026-12-08T10:00[:00.000]"."""
    if not texto or len(texto) < 10:
        return None, None
    return texto[:10], (texto[11:16] or None)


def rotulo_proposicao(p: dict) -> str | None:
    if p.get("siglaTipo") and p.get("numero") and p.get("ano"):
        return f"{p['siglaTipo']} {p['numero']}/{p['ano']}"
    return None


def item_camara(i: dict) -> dict:
    p = i.get("proposicao_") or {}
    item = {"ordem": i.get("ordem"), "rotulo": rotulo_proposicao(p) or limpar(i.get("titulo")), "prop": p.get("id"),
            "regime": i.get("regime"), "relator": (i.get("relator") or {}).get("nome"), "situacao": limpar(i.get("situacaoItem"))}
    return {k: v for k, v in item.items() if v not in (None, "")}


def evento_camara(e: dict, itens: list[dict] | None, itens_em: str | None) -> Pauta | None:
    data, hora = dia_e_hora(e.get("dataHoraInicio"))
    if not data:
        return None
    orgaos = e.get("orgaos") or []
    return Pauta(fonte_id="calendario.camara_eventos", id_fonte=str(e["id"]), url=f"https://www.camara.leg.br/evento-legislativo/{e['id']}",
                 casa="camara", data=data, hora=hora, tipo=e.get("descricaoTipo"), orgao=", ".join(o["sigla"] for o in orgaos if o.get("sigla")) or None,
                 orgao_nome=", ".join(o["nome"] for o in orgaos if o.get("nome")) or None, situacao=e.get("situacao"),
                 titulo=limpar(e.get("descricao")), local=(e.get("localCamara") or {}).get("nome") or e.get("localExterno"),
                 itens=itens or [], itens_em=itens_em)


def itens_senado(r: dict) -> list[dict]:
    itens = []
    for parte in como_lista(r.get("partes")):
        for i in como_lista(parte.get("itens")):
            item = {"ordem": int(i["ordem"]) if str(i.get("ordem", "")).isdigit() else None, "rotulo": limpar(i.get("nome")),
                    "resultado": limpar(i.get("siglaResultado")), "relatorio": limpar(i.get("siglaRelatorio"))}
            itens.append({k: v for k, v in item.items() if v not in (None, "")})
    return itens


def reuniao_senado(r: dict, hoje: str) -> Pauta | None:
    data, hora = dia_e_hora(r.get("dataInicio"))
    if not data:
        return None
    colegiado = r.get("colegiadoCriador") or {}
    partes = como_lista(r.get("partes"))
    tipo = (partes[0].get("descricaoTipo") if partes else None) or (r.get("tipo") or {}).get("descricao")
    return Pauta(fonte_id="calendario.senado_agenda", id_fonte=str(r["codigo"]), url=f"https://legis.senado.leg.br/comissoes/reuniao?reuniao={r['codigo']}",
                 casa="senado", data=data, hora=hora, tipo=tipo, orgao=colegiado.get("sigla"), orgao_nome=colegiado.get("nome"),
                 situacao=r.get("situacao"), titulo=limpar(r.get("titulo")), local=limpar(r.get("local")), itens=itens_senado(r), itens_em=hoje)


class Coletor(Base):
    CHAVE = "calendario"
    CONTRATOS = []
    orcamento = ORCAMENTO_PAUTAS

    def etapas(self):
        return [("camara", self.camara), ("senado", self.senado)]

    def janela(self) -> tuple[date, date]:
        ini = date(self.hoje.year, 1, 1) if self.completa else self.hoje - timedelta(days=DIAS_ATRAS)
        return ini, self.hoje + timedelta(days=DIAS_A_FRENTE)

    def eventos_camara(self, ini: date, fim: date) -> list[dict]:
        """Eventos de `ini` a `fim`, uma semana por vez: num período longo a API pagina errado (pula e corta eventos)."""
        achados: dict[int, dict] = {}
        cursor = ini
        while cursor <= fim:
            ate = min(fim, cursor + timedelta(days=DIAS_POR_PEDIDO - 1))
            for pagina in range(1, MAX_PAGINAS + 1):
                lote = self.json(f"{CAMARA_API}/eventos", headers=JSON, params={"dataInicio": cursor.isoformat(), "dataFim": ate.isoformat(), "itens": POR_PAGINA,
                                                                                    "pagina": pagina, "ordem": "ASC", "ordenarPor": "dataHoraInicio"})["dados"]
                achados.update({e["id"]: e for e in lote})
                if len(lote) < POR_PAGINA:
                    break
            else:
                self.avisar(f"calendario: Câmara passou de {MAX_PAGINAS} páginas de eventos entre {cursor} e {ate}")
            cursor = ate + timedelta(days=1)
        return list(achados.values())

    def pauta_camara(self, evento_id: int) -> list[dict]:
        dados = self.json(f"{CAMARA_API}/eventos/{evento_id}/pauta", headers=JSON)["dados"]
        return [item_camara(i) for i in sorted(dados, key=lambda i: i.get("ordem") or 0)]

    def camara(self) -> None:
        ini, fim = self.janela()
        anteriores = {r["id_fonte"]: r for r in self.armazem.ler(self.CHAVE, "pauta") if r["casa"] == "camara"}
        de, ate = self.hoje - timedelta(days=PAUTA_ATRAS), self.hoje + timedelta(days=PAUTA_A_FRENTE)
        lidas = falhas = 0
        registros = []
        for e in self.eventos_camara(ini, fim):
            antes = anteriores.get(str(e["id"]), {})
            itens, itens_em = antes.get("itens"), antes.get("itens_em")
            data = (e.get("dataHoraInicio") or "")[:10]
            if de.isoformat() <= data <= ate.isoformat() and e.get("situacao") != "Cancelada" and lidas < self.orcamento:
                lidas += 1
                try:
                    itens, itens_em = self.pauta_camara(e["id"]), self.hoje.isoformat()
                except Exception as erro:  # noqa: BLE001
                    falhas += 1
                    if falhas <= 3:
                        self.avisar(f"calendario: pauta do evento {e['id']}: {erro}")
            elif e.get("situacao") == "Cancelada":
                itens, itens_em = [], None
            if (r := evento_camara(e, itens, itens_em)) is not None:
                registros.append(r)
        self.gravar(registros)
        print(f"Calendário da Câmara: {len(registros)} eventos, {lidas} pautas lidas, {falhas} falhas")
        if falhas > 3:
            self.avisar(f"calendario: {falhas} pautas da Câmara falharam")

    def senado(self) -> None:
        ini, fim = self.janela()
        registros = []
        cursor = ini
        while cursor <= fim:
            fim_mes = min(fim, (cursor.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1))
            url = f"{SENADO_API}/comissao/agenda/{cursor:%Y%m%d}/{fim_mes:%Y%m%d}"
            reunioes = ((self.json(url, headers=JSON).get("AgendaReuniao") or {}).get("reunioes") or {}).get("reuniao")
            registros += [r for x in como_lista(reunioes) if (r := reuniao_senado(x, self.hoje.isoformat())) is not None]
            cursor = fim_mes + timedelta(days=1)
        self.gravar(registros)
        print(f"Calendário do Senado: {len(registros)} reuniões de comissão")
