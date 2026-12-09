"""Coletor tse-planos: o plano de governo que cada candidato a presidente registrou no TSE.

Fonte: ZIP `proposta_governo/proposta_governo_<ano>_BR.zip` dos dados abertos do TSE (um PDF por candidatura, nomeado com o sequencial) e
`consulta_cand_<ano>.zip` (nome, partido e resultado). Os ZIPs vão para `cache/tse/` (env MB_CACHE, fora do git); na base ficam só o
registro `plano_governo` de cada candidatura (link da ficha no TSE, páginas e eixos do sumário). O PDF em si não é copiado.

Ano encerrado é lido uma vez; o ano em andamento é lido de novo na releitura completa e a cada DIAS_ENTRE_ATUALIZACOES dias.
"""

import datetime as dt
import os
from pathlib import Path

from coleta.base import Coletor as Base
from coleta.base import PrazoEsgotado
from coleta.tse.eleitos.leitura import linhas_csv
from coleta.tse.eleitos.modelos import url_ficha
from coleta.tse.planos import leitura
from coleta.tse.planos.modelos import FONTE_ID, PlanoGoverno

CHAVE = "tse-planos"
CDN = os.environ.get("TSE_CDN", "https://cdn.tse.jus.br/estatistica/sead/odsele")
ANOS = [2026]
CARGO = "PRESIDENTE"
UF = "BR"
VERSAO = 1   # aumente quando mudar a leitura dos PDFs, para refazer os anos já gravados
ANO_EM_ANDAMENTO = 2026
DIAS_ENTRE_ATUALIZACOES = 7


def _contrato(nome: str, caminho: str, criticas: list[str]) -> dict:
    url = f"{CDN}/{caminho}"

    def buscar(ctx):
        from coleta import contratos

        return {"colunas": contratos._contrato_apis().cabecalho_csv(url)}

    return {"nome": nome, "fonte": url, "buscar": buscar, "usados": [], "colunas_criticas": criticas, "colunas_esperadas": []}


class Coletor(Base):
    CHAVE = CHAVE
    CONTRATOS = [_contrato("tse_consulta_cand", "consulta_cand/consulta_cand_2026.zip",
                           ["SQ_CANDIDATO", "DS_CARGO", "NM_CANDIDATO", "SG_PARTIDO", "DS_SIT_TOT_TURNO", "NR_TURNO", "CD_ELEICAO"])]

    def __init__(self, *args, anos: list[int] | None = None, forcar: bool = False, cache: Path | None = None, **kw):
        super().__init__(*args, **kw)
        self.anos = list(anos if anos is not None else ANOS)
        self.forcar = forcar
        self.cache = Path(cache if cache is not None else os.environ.get("MB_CACHE", "cache")) / "tse"

    def etapas(self):
        return [("planos", self.planos)]

    def _zip(self, url: str) -> Path:
        destino = self.cache / url.rsplit("/", 1)[-1]
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(self.baixar(url, timeout=300))
        return destino

    def precisa_coletar(self, ano: int) -> bool:
        antigos = list(self.armazem.ler(CHAVE, "plano_governo", ano))
        if self.forcar or not antigos:
            return True
        info = antigos[0].get("detalhes") or {}
        if info.get("versao", 0) < VERSAO:
            return True
        if ano != ANO_EM_ANDAMENTO:
            return False
        if self.completa:
            return True
        quando = dt.date.fromisoformat(info["coletadoEm"][:10])
        return (self.hoje - quando).days > DIAS_ENTRE_ATUALIZACOES

    def planos(self) -> None:
        for ano in self.anos:
            self.checar_prazo()
            if not self.precisa_coletar(ano):
                print(f"Planos de governo {ano}: em cache, nada a fazer")
                continue
            try:
                self.coletar_ano(ano)
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"planos de governo {ano}: {e}")
        if self.completa and all(list(self.armazem.ler(CHAVE, "plano_governo", a)) for a in self.anos):
            self.marcar_completa()

    def candidatos(self, ano: int) -> dict[str, dict]:
        """Sequencial -> linha do último turno de cada candidato a presidente."""
        achados: dict[str, dict] = {}
        zip_cand = self._zip(f"{CDN}/consulta_cand/consulta_cand_{ano}.zip")
        try:
            for lin in linhas_csv(zip_cand):
                if (lin.get("DS_CARGO") or "").strip().upper() != CARGO:
                    continue
                sq = lin["SQ_CANDIDATO"].strip()
                if sq not in achados or int(lin.get("NR_TURNO") or 1) >= int(achados[sq].get("NR_TURNO") or 1):
                    achados[sq] = lin
        finally:
            zip_cand.unlink(missing_ok=True)
        return achados

    def coletar_ano(self, ano: int) -> None:
        candidatos = self.candidatos(ano)
        if not candidatos:
            raise RuntimeError(f"nenhum candidato a presidente em {ano}; algo mudou no arquivo do TSE")
        zip_planos = self._zip(f"{CDN}/proposta_governo/proposta_governo_{ano}_{UF}.zip")
        registros = []
        try:
            for sq, arquivo, conteudo in leitura.planos_do_zip(zip_planos):
                self.checar_prazo()
                lin = candidatos.get(sq)
                if lin is None:
                    self.avisar(f"plano de governo {ano}: o sequencial {sq} não está na lista de candidatos")
                    continue
                try:
                    paginas, eixos = leitura.ler_pdf(conteudo)
                except Exception as e:  # noqa: BLE001
                    self.avisar(f"plano de governo {ano}, {sq}: PDF ilegível ({e})")
                    paginas, eixos = None, []
                detalhes = {"arquivo": arquivo, "bytes": len(conteudo), "eixos": eixos, "versao": VERSAO, "coletadoEm": self.hoje.isoformat()}
                if paginas:
                    detalhes["paginas"] = paginas
                resultado = (lin.get("DS_SIT_TOT_TURNO") or "").strip()
                registros.append(PlanoGoverno(
                    fonte_id=FONTE_ID, id_fonte=sq, ano=ano, cargo=CARGO, uf=UF, nome=(lin.get("NM_CANDIDATO") or "").strip() or None,
                    partido=(lin.get("SG_PARTIDO") or "").strip() or None, situacao=None if resultado.startswith("#") else resultado or None, detalhes=detalhes,
                    url=url_ficha(ano, {"eleicao": (lin.get("CD_ELEICAO") or "").strip(), "uf": UF, "sequencial": sq})))
        finally:
            zip_planos.unlink(missing_ok=True)
        if not registros:
            raise RuntimeError(f"o ZIP de {ano} não trouxe nenhum plano")
        self.substituir("plano_governo", ano, registros)
        print(f"Planos de governo {ano}: {len(registros)} candidatos a presidente")
