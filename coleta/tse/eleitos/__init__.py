"""Coletor tse-eleitos: eleitos de cada eleição (com bens, votos, redes e fotos) e o agrupamento "mesma pessoa" pelo título de eleitor.

Os ZIPs do TSE vão para `cache/tse/` (env MB_CACHE, fora do git); na base ficam só os derivados: `eleito`, `marca` e `mesma_pessoa`
em `base/tse-eleitos/` e as fotos reduzidas em `base/tse-eleitos/fotos/<ano>/`. Anos encerrados são baixados uma vez; o ano em andamento
é baixado de novo quando o Last-Modified do CDN muda, a cada DIAS_ENTRE_ATUALIZACOES dias e na releitura completa.
"""

import datetime as dt
import os
import zipfile
from collections import defaultdict
from pathlib import Path

from coleta.base import Coletor as Base
from coleta.base import PrazoEsgotado
from coleta.tse.eleitos import modelos, titulos
from coleta.tse.eleitos.leitura import (ANO_EM_ANDAMENTO, CARGOS_COM_FOTO, COLUNAS, SO_CARGOS, fechar_bens, linhas_csv, montar_eleitos, ordenar,
                                        somar_bens, somar_redes, somar_votos, ultimo_turno)
from nucleo.armazem import Armazem
from nucleo.normalizar import sem_acento

CHAVE = "tse-eleitos"
CDN = os.environ.get("TSE_CDN", "https://cdn.tse.jus.br/estatistica/sead/odsele")
CDN_FOTOS = "https://cdn.tse.jus.br/estatistica/sead/eleicoes/eleicoes{ano}/fotos/foto_cand{ano}_{uf}_div.zip"
ANOS = [2014, 2018, 2022, 2024, 2026]
VERSAO = 9   # aumente quando mudar o processamento, para refazer os anos em cache
DIAS_ENTRE_ATUALIZACOES = 7   # reserva: refaz o ano em andamento mesmo sem mudança de Last-Modified
ARQUIVOS_DATADOS = ["consulta_cand/consulta_cand_{ano}.zip", "votacao_candidato_munzona/votacao_candidato_munzona_{ano}.zip",
                    "bem_candidato/bem_candidato_{ano}.zip"]
LADO_FOTO = 160
CARGOS_ESTADUAIS = ("DEPUTADO ESTADUAL", "DEPUTADO DISTRITAL")
FICHA_2022 = "https://divulgacandcontas.tse.jus.br/divulga/#/candidato/2022/2040602022/{uf}/{sq}"


def _colunas_do_zip(url: str):
    def buscar(ctx):
        from coleta import contratos

        return {"colunas": contratos._contrato_apis().cabecalho_csv(url)}

    return buscar


def _contrato(nome: str, caminho: str, criticas: list[str], esperadas: list[str] | None = None) -> dict:
    url = f"{CDN}/{caminho}"
    return {"nome": nome, "fonte": url, "buscar": _colunas_do_zip(url), "usados": [], "colunas_criticas": criticas,
            "colunas_esperadas": esperadas or []}


def deputados(base: Path, uf: str) -> list[dict]:
    """Eleitos de 2022 a deputado estadual (distrital, no DF) da UF no formato de deputados.json, em ordem alfabética."""
    eleitos = [modelos.para_legado(r) for r in Armazem(base).ler(CHAVE, "eleito", 2022)
               if r.get("uf") == uf and r.get("cargo") in CARGOS_ESTADUAIS and r.get("situacao") == "eleito"]
    lista = [{"id": e["sequencial"], "nome": e.get("urna") or e["nome"], "nomeCivil": e["nome"], "foto": None, "email": e.get("email"),
              "titular": True, "partido": e.get("partido"), "fonte": FICHA_2022.format(uf=uf, sq=e["sequencial"])} for e in ordenar(eleitos)]
    return sorted(lista, key=lambda d: sem_acento(d["nome"]))


class Coletor(Base):
    CHAVE = CHAVE
    CONTRATOS = [
        _contrato("tse_consulta_cand", "consulta_cand/consulta_cand_2024.zip",
                  ["SQ_CANDIDATO", "DS_CARGO", "DS_SIT_TOT_TURNO", "SG_UF", "SG_UE", "NM_UE", "NR_CANDIDATO"], COLUNAS),
        _contrato("tse_bem_candidato", "bem_candidato/bem_candidato_2024.zip",
                  ["SQ_CANDIDATO", "DS_TIPO_BEM_CANDIDATO", "DS_BEM_CANDIDATO", "VR_BEM_CANDIDATO"]),
        _contrato("tse_votacao_munzona", "votacao_candidato_munzona/votacao_candidato_munzona_2024.zip",
                  ["DS_CARGO", "NR_TURNO", "SG_UE", "SQ_CANDIDATO", "QT_VOTOS_NOMINAIS", "DT_ELEICAO"]),
        _contrato("tse_redes_sociais", "consulta_cand/rede_social_candidato_2024.zip", ["SQ_CANDIDATO", "DS_URL"]),
    ]

    def __init__(self, *args, anos: list[int] | None = None, forcar: bool = False, cache: Path | None = None, **kw):
        super().__init__(*args, **kw)
        self.anos = list(anos if anos is not None else ANOS)
        self.forcar = forcar
        self.cache = Path(cache if cache is not None else os.environ.get("MB_CACHE", "cache")) / "tse"
        self._zips: set[str] = set()

    def etapas(self):
        return [("eleitos", self.eleitos), ("titulos", self.titulos), ("limpeza", self.limpar_cache)]

    # ------------------------------------------------------------------ ZIPs no cache

    def _zip(self, url: str) -> Path:
        """Baixa o ZIP para cache/tse/ (uma vez por coleta) e devolve o caminho."""
        destino = self.cache / url.rsplit("/", 1)[-1]
        if url not in self._zips or not destino.exists():
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(self.baixar(url, timeout=300))
            self._zips.add(url)
        return destino

    def _descartar(self, caminho: Path, url: str | None = None) -> None:
        caminho.unlink(missing_ok=True)
        self._zips.discard(url or "")

    def limpar_cache(self) -> None:
        for url in list(self._zips):
            self._descartar(self.cache / url.rsplit("/", 1)[-1], url)

    # ------------------------------------------------------------------ eleitos

    def _marca(self, ano: int) -> dict | None:
        return next((m for m in self.armazem.ler(CHAVE, "marca", ano) if m["id_fonte"] == str(ano)), None)

    def modificados_no_cdn(self, ano: int) -> dict | None:
        """Last-Modified de cada arquivo de ARQUIVOS_DATADOS; None se algum falhar."""
        datas = {}
        try:
            for modelo in ARQUIVOS_DATADOS:
                nome = modelo.format(ano=ano)
                r = self.get(f"{CDN}/{nome}", stream=True, timeout=60)
                r.close()
                if not r.headers.get("Last-Modified"):
                    return None
                datas[nome] = r.headers["Last-Modified"]
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            print(f"TSE {ano}: não consegui ler o Last-Modified ({e})")
            return None
        return datas

    def precisa_coletar(self, ano: int, modificados: dict | None = None) -> bool:
        marca = self._marca(ano)
        if self.forcar or marca is None:
            return True
        info = marca.get("detalhes") or {}
        if info.get("versao", 1) < VERSAO:
            return True
        if ano != ANO_EM_ANDAMENTO:
            return False
        if self.completa:
            return True
        quando = dt.date.fromisoformat(info["coletadoEm"][:10])
        if (self.hoje - quando).days > DIAS_ENTRE_ATUALIZACOES:
            return True
        return modificados is not None and modificados != info.get("modificados")

    def eleitos(self) -> None:
        for ano in self.anos:
            self.checar_prazo()
            modificados = self.modificados_no_cdn(ano) if ano == ANO_EM_ANDAMENTO else None
            if not self.precisa_coletar(ano, modificados):
                print(f"TSE {ano}: em cache, nada a fazer")
                continue
            try:
                self.coletar_ano(ano, modificados)
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"TSE {ano}: {e}")
        if self.completa and all(self._marca(a) for a in self.anos):
            self.marcar_completa()

    def coletar_ano(self, ano: int, modificados: dict | None = None) -> None:
        url_cand = f"{CDN}/consulta_cand/consulta_cand_{ano}.zip"
        candidatos = ultimo_turno(linhas_csv(self._zip(url_cand)), ano)
        eleitos, aviso = montar_eleitos(candidatos, ano)
        del candidatos
        if aviso:
            self.avisar(aviso)
        if not eleitos:
            raise RuntimeError(f"Nenhum eleito encontrado em {ano}; algo mudou no arquivo do TSE.")

        try:
            url = f"{CDN}/votacao_candidato_munzona/votacao_candidato_munzona_{ano}.zip"
            caminho = self._zip(url)
            somar_votos(linhas_csv(caminho), ano, eleitos)
            self._descartar(caminho, url)
        except PrazoEsgotado:
            raise
        except Exception as e:  # noqa: BLE001
            self.avisar(f"votos de {ano}: {e}")
        if ano in SO_CARGOS:
            for e in eleitos.values():
                e["totalBens"] = None   # não coletado: zero seria lido como "sem bens"
        else:
            try:
                url = f"{CDN}/bem_candidato/bem_candidato_{ano}.zip"
                caminho = self._zip(url)
                somar_bens(linhas_csv(caminho), eleitos)
                self._descartar(caminho, url)
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"bens de {ano}: {e}")
            fechar_bens(eleitos)
            try:
                self.coletar_redes(ano, eleitos)
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"redes sociais de {ano}: {e}")
            try:
                self.coletar_fotos(ano, eleitos)
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"fotos de {ano}: {e}")
        self.salvar_ano(ano, eleitos, modificados)

    def coletar_redes(self, ano: int, eleitos: dict) -> None:
        """Redes sociais e sites que cada candidato declarou ao registrar a candidatura (2022: um arquivo por UF)."""
        base = f"{CDN}/consulta_cand/rede_social_candidato_{ano}"
        urls = [f"{base}_{uf}.zip" for uf in sorted({e["uf"] for e in eleitos.values()})] if ano == 2022 else [f"{base}.zip"]
        for url in urls:
            try:
                caminho = self._zip(url)
            except PrazoEsgotado:
                raise
            except Exception as e:  # noqa: BLE001
                self.avisar(f"redes sociais de {ano} ({url.rsplit('/', 1)[-1]}): {e}")
                continue
            somar_redes(linhas_csv(caminho), eleitos)
            self._descartar(caminho, url)

    def coletar_fotos(self, ano: int, eleitos: dict) -> None:
        """Fotos oficiais da candidatura, reduzidas, só de quem ocupa cargo estadual ou federal (base/tse-eleitos/fotos/<ano>/)."""
        from PIL import Image

        por_uf = defaultdict(list)
        for e in eleitos.values():
            if e["cargo"] in CARGOS_COM_FOTO:
                por_uf[e["uf"]].append(e)
        pasta = self.base / CHAVE / "fotos" / str(ano)
        pasta.mkdir(parents=True, exist_ok=True)
        for uf, lista in sorted(por_uf.items()):
            url = CDN_FOTOS.format(ano=ano, uf=uf)
            try:
                caminho = self._zip(url)
            except PrazoEsgotado:
                raise
            except Exception as ex:  # noqa: BLE001
                self.avisar(f"fotos de {ano}/{uf}: {ex}")
                continue
            with zipfile.ZipFile(caminho) as arq:
                nomes = {n.rsplit("/", 1)[-1]: n for n in arq.namelist() if n.lower().endswith(".jpg")}
                for e in lista:
                    nome = nomes.get(f"F{uf}{e['sequencial']}_div.jpg") or nomes.get(f"FBR{e['sequencial']}_div.jpg")
                    if not nome:
                        continue
                    try:
                        with arq.open(nome) as f:
                            img = Image.open(f).convert("RGB")
                        img.thumbnail((LADO_FOTO, LADO_FOTO))
                        img.save(pasta / f"{e['sequencial']}.jpg", quality=80, optimize=True)
                        e["foto"] = f"fotos/{ano}/{e['sequencial']}.jpg"
                    except Exception as ex:  # noqa: BLE001
                        self.avisar(f"foto {e['sequencial']}: {ex}")
            self._descartar(caminho, url)

    def salvar_ano(self, ano: int, eleitos: dict, modificados: dict | None = None) -> None:
        registros = [modelos.de_legado(ano, e) for e in ordenar(list(eleitos.values()))]
        self.substituir("eleito", ano, registros)
        extra = {"modificados": modificados} if ano == ANO_EM_ANDAMENTO and modificados else {}
        self.gravar([modelos.marca(ano, coletadoEm=dt.datetime.combine(self.hoje, dt.datetime.now(dt.UTC).timetz()).isoformat(timespec="seconds"), eleitos=len(eleitos),
                                   versao=VERSAO, **extra)])
        self.salvar_estado()

    # ------------------------------------------------------------------ mesma pessoa pelo título de eleitor

    def titulos(self) -> None:
        """Agrupa os registros que são a mesma pessoa pelo título (o número nunca é gravado). Só relê quando a lista de eleitos muda."""
        por_ano: dict[int, dict[str, dict]] = {}
        for r in self.armazem.ler(CHAVE, "eleito"):
            por_ano.setdefault(r["ano"], {})[r["id_fonte"]] = {"sequencial": r["id_fonte"], "nome": r.get("nome"),
                                                                "nascimento": r.get("nascimento")}
        chaves = titulos.chaves_das_pessoas((ano, e) for ano, por_sq in sorted(por_ano.items()) for e in por_sq.values())
        if not chaves:
            return
        assinatura = titulos.assinatura(chaves)
        antiga = next((m for m in self.armazem.ler(CHAVE, "marca") if m["id_fonte"] == modelos.MARCA_TITULOS), None)
        if not self.forcar and antiga and (antiga.get("detalhes") or {}).get("assinatura") == assinatura:
            print("Títulos do TSE: eleitos sem mudança, nada a fazer")
            return
        registros = {}
        for ano, por_sq in sorted(por_ano.items()):
            url = f"{CDN}/consulta_cand/consulta_cand_{ano}.zip"
            achados = titulos.titulos_do_zip(self._zip(url), ano, set(por_sq))
            registros.update({f"{ano}:{sq}": (chaves[f"{ano}:{sq}"], achados.get(sq)) for sq in por_sq})
        grupos, recusadas = titulos.agrupar(registros)
        self.substituir("mesma_pessoa", None, [modelos.grupo(g) for g in grupos])
        self.gravar([modelos.marca_titulos(assinatura)])
        print(f"Mesma pessoa pelo título: {len(grupos)} grupos; chaves com mais de um título (não unidas): {recusadas}")
