"""Coletor tse-consultas: resumos dos ZIPs do TSE por eleição (coligações, votos dos partidos, comparecimento e vagas, perfil do eleitorado,
prestação de contas dos eleitos e votos por seção).

Os ZIPs (de 6 MB a 1,3 GB) vão para `cache/tse/` (env MB_CACHE, fora do git) e são apagados depois de lidos; na base ficam só os resumos, em
`base/tse-consultas/<entidade>/<ano>.jsonl`, e uma `marca` por conjunto e ano. Coligações, contas e seções dependem dos eleitos de `tse-eleitos`
(que precisa ter rodado): a marca guarda a assinatura da lista de eleitos e o resumo é refeito quando ela muda.

Incremental: um conjunto e ano com marca na versão atual não é baixado de novo quando o ano já encerrou (`ano < hoje.year - 1`); o ano recente
é refeito na releitura completa (a cada 14 dias). Uma etapa por conjunto; o ano ou o conjunto que falha não derruba os outros.
"""

import datetime as dt
import os
from pathlib import Path

from coleta.base import Coletor as Base
from coleta.base import PrazoEsgotado
from coleta.tse.consultas import leitura, modelos
from coleta.tse.eleitos import modelos as modelos_eleitos
from nucleo.armazem import Armazem

CHAVE = "tse-consultas"
PASTA_ELEITOS = "tse-eleitos"
CDN = os.environ.get("TSE_CDN", "https://cdn.tse.jus.br/estatistica/sead/odsele")
ANOS = [2022, 2024]
VERSAO = {"coligacoes": 1, "partidos": 1, "disputa": 1, "eleitorado": 1, "contas": 4, "secoes": 2}   # aumente quando mudar o processamento
UFS_DE_SECAO = ["AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI",
                "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO", "ZZ", "BR"]   # ZZ = exterior; BR = presidente (só 2022)
CONJUNTOS_DEPENDENTES = ("coligacoes", "contas", "secoes")   # leem a lista de eleitos de tse-eleitos


def _colunas_do_zip(url: str):
    def buscar(ctx):
        from coleta import contratos

        return {"colunas": contratos._contrato_apis().cabecalho_csv(url)}

    return buscar


def _contrato(nome: str, caminho: str, criticas: list[str]) -> dict:
    url = f"{CDN}/{caminho}"
    return {"nome": nome, "fonte": url, "buscar": _colunas_do_zip(url), "usados": [], "colunas_criticas": criticas, "colunas_esperadas": []}


class Coletor(Base):
    CHAVE = CHAVE
    CONTRATOS = [
        _contrato("tse_consulta_coligacao", "consulta_coligacao/consulta_coligacao_2024.zip",
                  ["DS_CARGO", "SG_UE", "SG_PARTIDO", "TP_AGREMIACAO", "NM_COLIGACAO", "DS_COMPOSICAO_COLIGACAO", "DS_SITUACAO"]),
        _contrato("tse_votacao_partido_munzona", "votacao_partido_munzona/votacao_partido_munzona_2024.zip",
                  ["DS_CARGO", "SG_UE", "SG_PARTIDO", "SG_FEDERACAO", "QT_TOTAL_VOTOS_LEG_VALIDOS", "QT_VOTOS_NOMINAIS_VALIDOS"]),
        _contrato("tse_detalhe_votacao_munzona", "detalhe_votacao_munzona/detalhe_votacao_munzona_2024.zip",
                  ["SG_UF", "DS_CARGO", "SG_UE", "NR_TURNO", "QT_APTOS", "QT_COMPARECIMENTO", "QT_ABSTENCOES", "QT_VOTOS_BRANCOS",
                   "QT_TOTAL_VOTOS_NULOS", "QT_TOTAL_VOTOS_VALIDOS"]),
        _contrato("tse_consulta_vagas", "consulta_vagas/consulta_vagas_2024.zip", ["SG_UF", "DS_CARGO", "SG_UE", "QT_VAGA"]),
        _contrato("tse_perfil_eleitorado", "perfil_eleitorado/perfil_eleitorado_2024.zip",
                  ["CD_MUNICIPIO", "CD_GENERO", "CD_FAIXA_ETARIA", "CD_GRAU_ESCOLARIDADE", "QT_ELEITORES"]),
        _contrato("tse_votacao_secao_2024", "votacao_secao/votacao_secao_2024_AC.zip",
                  ["SQ_CANDIDATO", "NR_TURNO", "QT_VOTOS", "SG_UF", "CD_MUNICIPIO", "NM_MUNICIPIO", "NR_ZONA", "NR_LOCAL_VOTACAO", "NM_LOCAL_VOTACAO"]),
        _contrato("tse_eleitorado_locais_votacao", "eleitorado_locais_votacao/eleitorado_local_votacao_2024.zip",
                  ["SG_UF", "CD_MUNICIPIO", "NR_ZONA", "NR_LOCAL_VOTACAO", "NR_LATITUDE", "NR_LONGITUDE"]),
    ]

    def __init__(self, *args, anos: list[int] | None = None, forcar: bool = False, cache: Path | None = None, ufs_de_secao: list[str] | None = None, **kw):
        super().__init__(*args, **kw)
        self.anos = list(anos if anos is not None else ANOS)
        self.forcar = forcar
        self.ufs_de_secao = list(ufs_de_secao if ufs_de_secao is not None else UFS_DE_SECAO)
        self.cache = Path(cache if cache is not None else os.environ.get("MB_CACHE", "cache")) / "tse"
        self._zips: set[str] = set()

    def etapas(self):
        return [(c, lambda c=c: self.conjunto(c)) for c in modelos.CONJUNTOS] + [("fechamento", self.fechar)]

    # ------------------------------------------------------------------ ZIPs no cache

    def _zip(self, url: str) -> Path:
        """Baixa o ZIP para cache/tse/ aos poucos (pode ter mais de 1 GB) e devolve o caminho."""
        destino = self.cache / url.rsplit("/", 1)[-1]
        if url in self._zips and destino.exists():
            return destino
        destino.parent.mkdir(parents=True, exist_ok=True)
        tmp = destino.with_name(destino.name + ".tmp")
        with self.get(url, stream=True, timeout=300) as r, open(tmp, "wb") as f:
            for bloco in r.iter_content(1 << 20):
                f.write(bloco)
        os.replace(tmp, destino)
        self._zips.add(url)
        return destino

    def _descartar(self, url: str) -> None:
        (self.cache / url.rsplit("/", 1)[-1]).unlink(missing_ok=True)
        self._zips.discard(url)

    # ------------------------------------------------------------------ marcas e eleitos

    def _marca(self, conjunto: str, ano: int) -> dict | None:
        return next((m for m in self.armazem.ler(CHAVE, "marca", ano) if m["id_fonte"] == f"{conjunto}:{ano}"), None)

    def eleitos(self, ano: int) -> list[dict]:
        """Eleitos do ano (formato antigo de dados/tse/<ano>/<UF>.json), lidos da base do coletor tse-eleitos."""
        lista = [modelos_eleitos.para_legado(r) for r in Armazem(self.base).ler(PASTA_ELEITOS, "eleito", ano)]
        if not lista:
            raise RuntimeError(f"sem eleitos de {ano} na base ({PASTA_ELEITOS}); rode esse coletor antes")
        return lista

    def ano_encerrado_aqui(self, ano: int) -> bool:
        return ano < self.hoje.year - 1

    def precisa(self, conjunto: str, ano: int, assinatura: int | None = None) -> bool:
        marca = self._marca(conjunto, ano)
        if self.forcar or marca is None:
            return True
        info = marca.get("detalhes") or {}
        if info.get("versao", 0) < VERSAO[conjunto]:
            return True
        if assinatura is not None and info.get("assinatura") not in (None, assinatura):
            return True
        return self.completa and not self.ano_encerrado_aqui(ano)

    # ------------------------------------------------------------------ conjuntos

    def conjunto(self, nome: str) -> None:
        for ano in self.anos:
            self.checar_prazo()
            try:
                eleitos = self.eleitos(ano) if nome in CONJUNTOS_DEPENDENTES else None
                assinatura = leitura.assinatura_dos_eleitos(eleitos) if eleitos is not None else None
                if not self.precisa(nome, ano, assinatura):
                    print(f"TSE {nome} {ano}: em cache, nada a fazer")
                    continue
                por_uf, extra = getattr(self, f"ler_{nome}")(ano, eleitos)
                self.salvar(nome, ano, por_uf, assinatura, extra)
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"TSE {nome} {ano}: {e}")

    def salvar(self, nome: str, ano: int, por_uf: dict[str, dict], assinatura: int | None, extra: dict) -> None:
        registros = [modelos.resumo(nome, ano, uf, local, dados) for uf, mapa in sorted(por_uf.items()) for local, dados in mapa.items()]
        self.substituir(modelos.CONJUNTOS[nome][0].ENTIDADE, ano, registros)
        detalhes = {"coletadoEm": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), **extra, "versao": VERSAO[nome], "ufs": sorted(por_uf)}
        if assinatura is not None:
            detalhes["assinatura"] = assinatura
        self.gravar([modelos.marca(nome, ano, **detalhes)])
        self.salvar_estado()
        print(f"TSE {nome} {ano}: {len(registros)} resumos em {len(por_uf)} UFs")

    def ler_coligacoes(self, ano: int, eleitos: list[dict]):
        por_uf: dict[str, set] = {}
        for e in eleitos:
            por_uf.setdefault(e["uf"], set()).add((e["cargo"], e["unidadeEleitoral"], e.get("partido")))
        url = f"{CDN}/consulta_coligacao/consulta_coligacao_{ano}.zip"
        resultado = leitura.resumir_coligacoes(self._zip(url), por_uf)
        self._descartar(url)
        return resultado, {}

    def ler_partidos(self, ano: int, eleitos=None):
        url = f"{CDN}/votacao_partido_munzona/votacao_partido_munzona_{ano}.zip"
        resultado = leitura.resumir_partidos(self._zip(url))
        self._descartar(url)
        return resultado, {}

    def ler_disputa(self, ano: int, eleitos=None):
        detalhe = f"{CDN}/detalhe_votacao_munzona/detalhe_votacao_munzona_{ano}.zip"
        vagas = f"{CDN}/consulta_vagas/consulta_vagas_{ano}.zip"
        resultado = leitura.resumir_disputa(self._zip(detalhe), self._zip(vagas))
        self._descartar(detalhe)
        self._descartar(vagas)
        return resultado, {}

    def ler_eleitorado(self, ano: int, eleitos=None):
        url = f"{CDN}/perfil_eleitorado/perfil_eleitorado_{ano}.zip"
        resultado = leitura.resumir_eleitorado(self._zip(url))
        self._descartar(url)
        return resultado, {}

    def ler_contas(self, ano: int, eleitos: list[dict]):
        alvo = {e.get("sequencialChapa") or e["sequencial"]: e["uf"] for e in eleitos}
        url = f"{CDN}/prestacao_contas/prestacao_de_contas_eleitorais_candidatos_{ano}.zip"
        resultado = leitura.resumir_contas(self._zip(url), ano, alvo)
        self._descartar(url)
        return resultado, {"prestacoes": sum(len(m) for m in resultado.values())}

    def ler_secoes(self, ano: int, eleitos: list[dict]):
        alvo = {e.get("sequencialChapa") or e["sequencial"]: (e["uf"], e["cargo"].replace("VICE-", "")) for e in eleitos}
        url = f"{CDN}/eleitorado_locais_votacao/eleitorado_local_votacao_{ano}.zip"
        soma = leitura.SomaDeSecoes(alvo, leitura.carregar_locais(self._zip(url)))
        self._descartar(url)
        for uf in self.ufs_de_secao:
            self.checar_prazo()
            url = f"{CDN}/votacao_secao/votacao_secao_{ano}_{uf}.zip"
            try:
                caminho = self._zip(url)
            except PrazoEsgotado:
                raise
            except OSError as e:
                if getattr(getattr(e, "response", None), "status_code", None) == 404:
                    continue   # nem toda UF tem arquivo em todo ano (BR só em 2022)
                raise
            print(f"  {caminho.name}")
            soma.somar(caminho)
            self._descartar(url)
        resultado = soma.resumir()
        return resultado, {"eleitos": sum(len(m) for m in resultado.values())}

    def fechar(self) -> None:
        """Marca a releitura completa quando todos os conjuntos e anos têm marca e nada avisou de erro."""
        if self.completa and not self.avisos and all(self._marca(c, a) for c in modelos.CONJUNTOS for a in self.anos):
            self.marcar_completa()
