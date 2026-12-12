"""Coletor tse-planos: o plano de governo que cada candidato a presidente e a governador (2026) e cada prefeito eleito (2024) registrou no TSE.

Fonte: um ZIP `proposta_governo/proposta_governo_<ano>_<UF>.zip` por UF (BR para presidente; sem BR nem DF em 2024) dos dados abertos do TSE (PDFs
nomeados com o sequencial; uma candidatura pode ter várias partes, `_01`, `_02`...) e `consulta_cand_<ano>.zip` (nome, partido e resultado).
O `consulta_cand` vai para `cache/tse/` (env MB_CACHE, fora do git). Os ZIPs de planos são lidos por faixa (`Range`): só o índice e os PDFs dos
candidatos que interessam são baixados (os ZIPs municipais somam 10 GB, com todos os candidatos). Na base ficam só o registro `plano_governo` de
cada candidatura (link da ficha no TSE, páginas e eixos do sumário). O PDF em si não é copiado.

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
ANOS = [2024, 2026]
CARGOS = ("PRESIDENTE", "GOVERNADOR", "PREFEITO")
UFS = ["BR", "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR",
       "RS", "SC", "SE", "SP", "TO"]
VERSAO = 3   # aumente quando mudar a leitura dos PDFs, para refazer os anos já gravados
ANO_EM_ANDAMENTO = 2026
DIAS_ENTRE_ATUALIZACOES = 7


def _eleito(lin: dict) -> bool:
    return (lin.get("DS_SIT_TOT_TURNO") or "").strip().upper().startswith("ELEITO")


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

    def _parcial(self, ano: int) -> list[str] | None:
        """UFs já lidas de um ano que o prazo interrompeu (com a versão atual da leitura), ou None."""
        p = (self.estado.get("planosParcial") or {}).get(str(ano))
        return p["ufs"] if p and p.get("versao") == VERSAO else None

    def precisa_coletar(self, ano: int) -> bool:
        antigos = list(self.armazem.ler(CHAVE, "plano_governo", ano))
        if self.forcar or not antigos or self._parcial(ano) is not None:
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
        """UF do ZIP -> sequencial -> linha do último turno de cada candidato a presidente (UF `BR`) ou a governador e de cada prefeito eleito."""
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
        for uf, por_sq in achados.items():   # o plano de prefeito só interessa do eleito: os não eleitos são a maior parte dos ZIPs
            for sq in [sq for sq, lin in por_sq.items() if lin["DS_CARGO"] == "PREFEITO" and not _eleito(lin)]:
                del por_sq[sq]
        return {uf: por_sq for uf, por_sq in achados.items() if por_sq}

    def planos_da_uf(self, ano: int, uf: str, candidatos: dict[str, dict]) -> list[PlanoGoverno]:
        url = f"{CDN}/proposta_governo/proposta_governo_{ano}_{uf}.zip"
        remoto = leitura.ArquivoRemoto(self.tamanho_remoto(url), lambda ini, fim: self.faixa(url, ini, fim, timeout=300))
        partes: dict[str, list[tuple[str, bytes]]] = {}
        for sq, arquivo, conteudo in leitura.planos_do_zip(remoto, set(candidatos)):
            self.checar_prazo()
            partes.setdefault(sq, []).append((arquivo, conteudo))
        registros = []
        for sq, arquivos in partes.items():
            lin = candidatos[sq]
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
            prefeito = lin["DS_CARGO"] == "PREFEITO"
            registros.append(PlanoGoverno(
                fonte_id=FONTE_ID, id_fonte=sq, ano=ano, cargo=lin["DS_CARGO"], uf=uf, ue=(lin.get("SG_UE") or "").strip() or None if prefeito else None,
                municipio=(lin.get("NM_UE") or "").strip() or None if prefeito else None, nome=(lin.get("NM_CANDIDATO") or "").strip() or None,
                partido=(lin.get("SG_PARTIDO") or "").strip() or None, situacao=None if resultado.startswith("#") else resultado or None,
                detalhes=detalhes, url=url_ficha(ano, {"eleicao": (lin.get("CD_ELEICAO") or "").strip(), "uf": uf, "sequencial": sq})))
        return registros

    def coletar_ano(self, ano: int) -> None:
        candidatos = self.candidatos(ano)
        if ano % 4 == 2 and not candidatos.get("BR"):   # ano de eleição geral
            raise RuntimeError(f"nenhum candidato a presidente em {ano}; algo mudou no arquivo do TSE")
        if not candidatos:
            raise RuntimeError(f"nenhum candidato com plano de governo em {ano}; algo mudou no arquivo do TSE")
        antigos = list(self.armazem.ler_modelos(CHAVE, PlanoGoverno, ano))
        feitas = list(self._parcial(ano) or [])
        registros: list[PlanoGoverno] = [r for r in antigos if r.uf in feitas]
        try:
            for uf in UFS:
                if uf in feitas or uf not in candidatos:
                    continue
                self.checar_prazo()
                try:
                    achados = self.planos_da_uf(ano, uf, candidatos[uf])
                except PrazoEsgotado:
                    raise
                except Exception as e:  # noqa: BLE001
                    self.avisar(f"planos de governo {ano} {uf}: {e}")
                    achados = [r for r in antigos if r.uf == uf]
                registros += achados
                feitas.append(uf)
        except PrazoEsgotado:
            if ano % 4 == 0 and registros:   # o ano municipal é grande: guarda o que já leu e continua na próxima coleta
                self.estado.setdefault("planosParcial", {})[str(ano)] = {"versao": VERSAO, "ufs": feitas}
                self.substituir("plano_governo", ano, registros)
            raise
        if ano % 4 == 2 and not any(r.uf == "BR" for r in registros):
            raise RuntimeError(f"o ZIP de {ano} não trouxe nenhum plano de presidente")
        self.substituir("plano_governo", ano, registros)
        (self.estado.get("planosParcial") or {}).pop(str(ano), None)
        print(f"Planos de governo {ano}: {len(registros)} candidatos")
