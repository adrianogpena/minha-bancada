"""Coletor tse-planos: o plano de governo que cada candidato a presidente e a governador registrou no TSE.

Fonte: um ZIP `proposta_governo/proposta_governo_<ano>_<UF>.zip` por UF (BR para presidente) dos dados abertos do TSE (PDFs nomeados com o
sequencial; uma candidatura pode ter várias partes, `_01`, `_02`...) e `consulta_cand_<ano>.zip` (nome, partido e resultado). Os ZIPs vão para `cache/tse/` (env MB_CACHE, fora do git); na base ficam só o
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
CARGOS = ("PRESIDENTE", "GOVERNADOR")
UFS = ["BR", "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR",
       "RS", "SC", "SE", "SP", "TO"]
VERSAO = 2   # aumente quando mudar a leitura dos PDFs, para refazer os anos já gravados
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

    def candidatos(self, ano: int) -> dict[str, dict[str, dict]]:
        """UF do ZIP -> sequencial -> linha do último turno de cada candidato a presidente (UF `BR`) ou a governador."""
        achados: dict[str, dict[str, dict]] = {}
        zip_cand = self._zip(f"{CDN}/consulta_cand/consulta_cand_{ano}.zip")
        try:
            for lin in linhas_csv(zip_cand):
                cargo = (lin.get("DS_CARGO") or "").strip().upper()
                if cargo not in CARGOS:
                    continue
                uf = "BR" if cargo == "PRESIDENTE" else (lin.get("SG_UF") or "").strip().upper()
                sq = lin["SQ_CANDIDATO"].strip()
                por_uf = achados.setdefault(uf, {})
                if sq not in por_uf or int(lin.get("NR_TURNO") or 1) >= int(por_uf[sq].get("NR_TURNO") or 1):
                    por_uf[sq] = {**lin, "DS_CARGO": cargo}
        finally:
            zip_cand.unlink(missing_ok=True)
        return achados

    def planos_da_uf(self, ano: int, uf: str, candidatos: dict[str, dict]) -> list[PlanoGoverno]:
        zip_planos = self._zip(f"{CDN}/proposta_governo/proposta_governo_{ano}_{uf}.zip")
        partes: dict[str, list[tuple[str, bytes]]] = {}
        try:
            for sq, arquivo, conteudo in leitura.planos_do_zip(zip_planos):
                partes.setdefault(sq, []).append((arquivo, conteudo))
        finally:
            zip_planos.unlink(missing_ok=True)
        registros = []
        for sq, arquivos in partes.items():
            self.checar_prazo()
            lin = candidatos.get(sq)
            if lin is None:   # o ZIP de uma UF também traz planos de outros cargos (senador, prefeito...), que não coletamos
                if uf == "BR":
                    self.avisar(f"plano de governo {ano}: o sequencial {sq} não está na lista de candidatos a presidente")
                continue
            arquivos.sort()
            paginas, eixos = None, []
            for n, (arquivo, conteudo) in enumerate(arquivos):
                try:
                    pag, ei = leitura.ler_pdf(conteudo)
                except Exception as e:  # noqa: BLE001
                    self.avisar(f"plano de governo {ano}, {sq}: PDF {arquivo} ilegível ({e})")
                    continue
                paginas = (paginas or 0) + pag
                if n == 0:
                    eixos = ei   # o sumário e as páginas dos eixos são do primeiro PDF; os demais são anexos
            detalhes = {"arquivo": arquivos[0][0], "bytes": sum(len(c) for _, c in arquivos), "eixos": eixos, "versao": VERSAO,
                        "coletadoEm": self.hoje.isoformat()}
            if len(arquivos) > 1:
                detalhes["partes"] = len(arquivos)
            if paginas:
                detalhes["paginas"] = paginas
            resultado = (lin.get("DS_SIT_TOT_TURNO") or "").strip()
            registros.append(PlanoGoverno(
                fonte_id=FONTE_ID, id_fonte=sq, ano=ano, cargo=lin["DS_CARGO"], uf=uf, nome=(lin.get("NM_CANDIDATO") or "").strip() or None,
                partido=(lin.get("SG_PARTIDO") or "").strip() or None, situacao=None if resultado.startswith("#") else resultado or None,
                detalhes=detalhes, url=url_ficha(ano, {"eleicao": (lin.get("CD_ELEICAO") or "").strip(), "uf": uf, "sequencial": sq})))
        return registros

    def coletar_ano(self, ano: int) -> None:
        candidatos = self.candidatos(ano)
        if not candidatos.get("BR"):
            raise RuntimeError(f"nenhum candidato a presidente em {ano}; algo mudou no arquivo do TSE")
        antigos = list(self.armazem.ler_modelos(CHAVE, PlanoGoverno, ano))
        registros: list[PlanoGoverno] = []
        for uf in UFS:
            self.checar_prazo()
            try:
                achados = self.planos_da_uf(ano, uf, candidatos.get(uf, {}))
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"planos de governo {ano} {uf}: {e}")
                achados = [r for r in antigos if r.uf == uf]
            registros += achados
        if not any(r.uf == "BR" for r in registros):
            raise RuntimeError(f"o ZIP de {ano} não trouxe nenhum plano de presidente")
        self.substituir("plano_governo", ano, registros)
        print(f"Planos de governo {ano}: {len(registros)} candidatos a presidente e governador")
