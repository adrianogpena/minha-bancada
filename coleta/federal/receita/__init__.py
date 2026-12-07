"""Coletor receita: dados cadastrais das empresas que são fornecedoras das cotas e verbas (atividade, abertura, situação, sócios), do CNPJ aberto
da Receita Federal (compartilhamento público, por WebDAV).

Os arquivos mensais (Empresas, Estabelecimentos e Sócios, de 0 a 9, mais as tabelas de códigos) somam vários GB: vão para `cache/receita/<AAAA-MM>/`
(env MB_CACHE, fora do git), com download retomável, e são apagados depois de lidos. Na base (`base/receita/`) ficam só as empresas fornecedoras (tipo PJ,
lidas de `site/dados/nucleo/fornecedores.json`, ou do arquivo em MB_FORNECEDORES), a descrição dos códigos usados e a marca da competência.
Não guarda CPF de sócio: a Receita já o publica mascarado e o projeto só usa o nome e a qualificação.

Frequência evento: a base só muda quando a Receita publica uma competência nova ou quando muda a lista de fornecedores (assinatura na marca).
`mes` (AAAA-MM, ou env RFB_MES) fixa a competência; sem ele, vale a mais recente publicada entre os últimos meses.
"""

import csv
import io
import json
import os
import re
import time
import zipfile
import zlib
from datetime import UTC, datetime
from pathlib import Path

from coleta.base import Coletor as Base
from coleta.base import PrazoEsgotado
from coleta.federal.receita import modelos
from nucleo.normalizar import data_iso, valor_br

CHAVE = "receita"
BASE = os.environ.get("RFB_BASE", "https://arquivos.receitafederal.gov.br/public.php/webdav")
TOKEN = os.environ.get("RFB_TOKEN", "YggdBLfdninEJX9")
PARTES = range(10)
MAX_SOCIOS = 30
MAX_SECUNDARIOS = 20
VERSAO = 1
TENTATIVAS = 20
MESES_A_PROCURAR = 4
FORNECEDORES = Path("site/dados/nucleo/fornecedores.json")

csv.field_size_limit(1 << 24)


def arquivos() -> list[str]:
    return [*(f"{g}{i}.zip" for g in ("Empresas", "Estabelecimentos", "Socios") for i in PARTES),
            "Cnaes.zip", "Naturezas.zip", "Qualificacoes.zip", "Municipios.zip"]


def compactar(texto) -> str | None:
    return " ".join((texto or "").split()) or None


def data_receita(texto: str | None) -> str | None:
    """"20190315" -> "2019-03-15"; "0", "00000000" e data que não existe viram None."""
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", (texto or "").strip())
    return data_iso("-".join(m.groups())) if m else None


def codigo(texto: str | None) -> str | None:
    t = (texto or "").strip()
    return t or None


def linhas(zip_path: Path):
    """Linhas (listas de campos, sem cabeçalho, `;`, latin-1) do primeiro arquivo dentro do ZIP."""
    with zipfile.ZipFile(zip_path) as z, z.open(z.namelist()[0]) as f:
        yield from csv.reader(io.TextIOWrapper(f, encoding="latin-1", newline=""), delimiter=";")


def raizes_dos_fornecedores(arq: Path) -> set[str]:
    if not arq.exists():
        raise RuntimeError(f"falta {arq}; gere o núcleo de fornecedores antes")
    return {f["id"][4:] for f in json.loads(arq.read_text(encoding="utf-8")) if f.get("tipo") == "PJ"}


def ler_empresas(pasta: Path, alvo: set[str]) -> dict:
    """Empresas: razão social, natureza jurídica, capital social e porte (arquivos Empresas<N>.zip)."""
    saida = {}
    for i in PARTES:
        for c in linhas(pasta / f"Empresas{i}.zip"):
            if c[0] in alvo and len(c) >= 6:
                saida[c[0]] = {"razaoSocial": compactar(c[1]), "natureza": codigo(c[2]), "capitalSocial": valor_br(c[4]), "porte": codigo(c[5])}
    return saida


def ler_estabelecimentos(pasta: Path, alvo: set[str]) -> dict:
    """Matriz de cada empresa (situação, abertura, atividade, local) e quantos estabelecimentos tem (Estabelecimentos<N>.zip)."""
    saida = {}
    for i in PARTES:
        for c in linhas(pasta / f"Estabelecimentos{i}.zip"):
            if c[0] not in alvo or len(c) < 21:
                continue
            e = saida.setdefault(c[0], {"estabelecimentos": 0})
            e["estabelecimentos"] += 1
            if c[3] == "1":   # matriz
                e.update(situacao=codigo(c[5]), situacaoData=data_receita(c[6]), abertura=data_receita(c[10]), cnaePrincipal=codigo(c[11]),
                         cnaesSecundarios=[x for x in c[12].split(",") if x][:MAX_SECUNDARIOS], uf=codigo(c[19]), municipio=codigo(c[20]))
    return saida


def ler_socios(pasta: Path, alvo: set[str]) -> dict:
    """Sócios [nome, qualificação, entrada na sociedade, tipo (1 empresa, 2 pessoa física, 3 estrangeiro)] (Socios<N>.zip)."""
    saida = {}
    for i in PARTES:
        for c in linhas(pasta / f"Socios{i}.zip"):
            if c[0] in alvo and len(c) >= 6 and compactar(c[2]):
                saida.setdefault(c[0], []).append([compactar(c[2]), codigo(c[4]), data_receita(c[5]), codigo(c[1])])
    return {r: sorted(s, key=lambda x: (x[2] or "9999", x[0]))[:MAX_SOCIOS] for r, s in saida.items()}


def ler_tabela(zip_path: Path) -> dict:
    return {c[0]: compactar(c[1]) for c in linhas(zip_path) if len(c) >= 2}


def montar(pasta: Path, alvo: set[str]) -> tuple[dict, dict]:
    """({raiz: empresa}, tabelas com a descrição dos códigos usados)."""
    empresas, estab, socios = ler_empresas(pasta, alvo), ler_estabelecimentos(pasta, alvo), ler_socios(pasta, alvo)
    saida = {}
    for raiz in sorted(set(empresas) | set(estab)):
        e = {**empresas.get(raiz, {}), **estab.get(raiz, {}), "socios": socios.get(raiz)}
        saida[raiz] = {k: v for k, v in e.items() if v not in (None, [], "")}
    tabelas = {"cnae": ler_tabela(pasta / "Cnaes.zip"), "natureza": ler_tabela(pasta / "Naturezas.zip"),
               "qualificacao": ler_tabela(pasta / "Qualificacoes.zip"), "municipio": ler_tabela(pasta / "Municipios.zip")}
    usados = {"cnae": {c for e in saida.values() for c in [e.get("cnaePrincipal"), *e.get("cnaesSecundarios", ())] if c},
              "natureza": {e["natureza"] for e in saida.values() if e.get("natureza")},
              "qualificacao": {s[1] for e in saida.values() for s in e.get("socios", ()) if s[1]},
              "municipio": {e["municipio"] for e in saida.values() if e.get("municipio")}}
    return saida, {k: {c: tabelas[k][c] for c in sorted(usados[k]) if c in tabelas[k]} for k in tabelas}


def assinatura(raizes: set[str]) -> int:
    return zlib.crc32(",".join(sorted(raizes)).encode("utf-8"))


class Coletor(Base):
    CHAVE = CHAVE
    CONTRATOS = [{"nome": "receita_cnpj", "fonte": f"{BASE}/<AAAA-MM>/Cnaes.zip", "buscar": None, "usados": []}]

    def __init__(self, *args, mes: str | None = None, forcar: bool = False, cache: Path | None = None, fornecedores: Path | None = None, **kw):
        super().__init__(*args, **kw)
        self.mes = mes or os.environ.get("RFB_MES")
        self.forcar = forcar
        self.cache = Path(cache if cache is not None else os.environ.get("MB_CACHE", "cache")) / "receita"
        self.fornecedores = Path(fornecedores or os.environ.get("MB_FORNECEDORES") or FORNECEDORES)
        self._plano: tuple[str, set[str]] | None | bool = False

    def etapas(self):
        return [("baixar", self.baixar), ("empresas", self.empresas)]

    # ------------------------------------------------------------------ o que ler

    def _auth(self) -> dict:
        return {"auth": (TOKEN, "")}

    def competencia(self) -> str:
        """`mes` dado, ou o mais recente dos últimos meses com arquivo publicado."""
        if self.mes:
            return self.mes
        ano, mes = self.hoje.year, self.hoje.month
        for _ in range(MESES_A_PROCURAR):
            candidato = f"{ano:04d}-{mes:02d}"
            try:
                self.get(f"{BASE}/{candidato}/Cnaes.zip", stream=True, timeout=60, **self._auth()).close()
                return candidato
            except PrazoEsgotado:
                raise
            except OSError:
                ano, mes = (ano - 1, 12) if mes == 1 else (ano, mes - 1)
        raise RuntimeError(f"nenhuma competência publicada nos últimos {MESES_A_PROCURAR} meses")

    def planejar(self) -> tuple[str, set[str]] | None:
        """(competência, raízes dos fornecedores) a ler, ou None se a base já está em dia. Calculado uma vez."""
        if self._plano is not False:
            return self._plano
        alvo = raizes_dos_fornecedores(self.fornecedores)
        mes = self.competencia()
        marca = next((m for m in self.armazem.ler(CHAVE, "marca") if m["id_fonte"] == modelos.MARCA), None)
        info = (marca or {}).get("detalhes") or {}
        em_dia = (marca is not None and not self.forcar and info.get("competencia") == mes and info.get("versao", 0) >= VERSAO
                  and info.get("assinatura") in (None, assinatura(alvo)))
        self._plano = None if em_dia else (mes, alvo)
        return self._plano

    # ------------------------------------------------------------------ download retomável

    def baixar_arquivo(self, mes: str, nome: str) -> None:
        destino = self.cache / mes / nome
        url = f"{BASE}/{mes}/{nome}"
        try:
            with self.get(url, stream=True, timeout=60, **self._auth()) as r:
                esperado = int(r.headers.get("Content-Length", 0))
        except PrazoEsgotado:
            raise
        except OSError as e:
            codigo_http = getattr(getattr(e, "response", None), "status_code", "erro")
            self.avisar(f"{url}: HTTP {codigo_http}")
            return
        if destino.exists() and destino.stat().st_size == esperado:
            print(f"já baixado: {nome}")
            return
        print(f"Baixando {url} ({esperado / 1e6:.0f} MB)")
        destino.parent.mkdir(parents=True, exist_ok=True)
        tmp = destino.with_suffix(".tmp")
        for tentativa in range(1, TENTATIVAS + 1):
            ja = tmp.stat().st_size if tmp.exists() else 0
            if esperado and ja > esperado:
                tmp.unlink()
                ja = 0
            if esperado and ja == esperado:
                break
            try:
                with self.get(url, stream=True, timeout=300, headers={"Range": f"bytes={ja}-"} if ja else {}, **self._auth()) as r:
                    if ja and r.status_code != 206:
                        ja = 0
                    with open(tmp, "ab" if ja else "wb") as f:
                        for bloco in r.iter_content(1 << 20):
                            f.write(bloco)
                break
            except PrazoEsgotado:
                raise
            except OSError as e:
                print(f"  ! {nome}: conexão caiu ({e.__class__.__name__}), tentativa {tentativa}/{TENTATIVAS}; retomando")
                time.sleep(5 * tentativa)
        else:
            raise OSError(f"{nome}: não baixou após {TENTATIVAS} tentativas; rode de novo para retomar")
        if esperado and tmp.stat().st_size != esperado:
            tmp.unlink()
            raise OSError(f"{nome}: tamanho diferente do esperado ({esperado})")
        tmp.replace(destino)

    def baixar(self) -> None:
        plano = self.planejar()
        if plano is None:
            print("Receita: competência e fornecedores sem mudança, nada a fazer")
            return
        for nome in arquivos():
            self.baixar_arquivo(plano[0], nome)

    # ------------------------------------------------------------------ empresas

    def empresas(self) -> None:
        plano = self.planejar()
        if plano is None:
            return
        mes, alvo = plano
        print(f"Receita {mes}: {len(alvo)} empresas fornecedoras")
        saida, tabelas = montar(self.cache / mes, alvo)
        self.substituir("empresa", None, [modelos.empresa(raiz, e) for raiz, e in saida.items()])
        self.substituir("tabela", None, [modelos.tabela(nome, codigos) for nome, codigos in tabelas.items()])
        self.gravar([modelos.marca(competencia=mes, coletadoEm=datetime.now(UTC).isoformat(timespec="seconds"), empresas=len(saida),
                                   fonte=BASE, versao=VERSAO, assinatura=assinatura(alvo))])
        self.salvar_estado()
        print(f"  {len(saida)} encontradas")
        for arq in (self.cache / mes).glob("*"):
            arq.unlink()
