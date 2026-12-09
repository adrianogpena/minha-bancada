"""Classe base dos coletores: rede, estado, prazo, avisos e gravação no armazém.

Convenção de pacote: todo coletor é um pacote `coleta/<area>/<nome>/` cujo `__init__.py` expõe `Coletor` (subclasse de
`coleta.base.Coletor` com `CHAVE` igual a `fontes/<CHAVE>.yaml`). Ali ficam também os módulos `legado*.py`, cada um com
`ARQUIVOS` (globs dos caminhos antigos em `dados/`), `migrar(dados: Path) -> Iterator[Registro]` (antigo -> novo) e
`exportar(base: Path, destino: Path)` (novo -> árvore antiga, mesmos caminhos e formato). `coleta.legado` junta tudo isso.

Este é o único módulo fora de `scripts/` que importa `requests`.
"""

import json
import os
import sys
import threading
import time
import zlib
from collections.abc import Callable
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from nucleo import fontes as registro_de_fontes
from nucleo.armazem import Armazem
from nucleo.esquemas.fontes import Coletor as RegistroColetor

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
TIMEOUT_PADRAO = 30
TIMEOUT_CONEXAO = 15
FALHAS_DE_CONEXAO_SEGUIDAS = 6
RAIZ = Path(__file__).resolve().parent.parent

Etapa = tuple[str, Callable[[], None]]


class PrazoEsgotado(RuntimeError):
    """O tempo total da coleta acabou: `rodar` guarda o que já foi lido e termina limpo."""


def meses_recentes(hoje: date, quantos: int) -> set[tuple[int, int]]:
    """{(ano, mes)} dos `quantos` meses até o de `hoje`, inclusive."""
    achados, ano, mes = set(), hoje.year, hoje.month
    for _ in range(quantos):
        achados.add((ano, mes))
        ano, mes = (ano - 1, 12) if mes == 1 else (ano, mes - 1)
    return achados


class Coletor:
    CHAVE: str = ""
    UF: str | None = None
    RENOVAR_COMPLETA_DIAS: int = 14
    CONTRATOS: list[dict] = []
    CADEIAS: dict[str, Path] = {}   # host -> arquivo com a cadeia de certificados (verify=)

    def __init__(self, base: Path | None = None, hoje: date | None = None, registro=None, prazo_min: int | None = None):
        self.base = Path(base) if base is not None else Path(os.environ.get("MB_BASE", "base"))
        self.hoje = hoje or date.today()
        todos = registro if registro is not None else registro_de_fontes.carregar()
        if isinstance(todos, RegistroColetor):
            todos = {todos.chave: todos}
        self.cadastro: RegistroColetor | None = todos.get(self.CHAVE)
        self.hosts_brasil: set[str] = registro_de_fontes.hosts_brasil(todos)
        # o ritmo declarado pelo próprio coletor vale sobre o de outro que consulta o mesmo host
        proprio = [self.cadastro] if self.cadastro is not None else []
        self._ritmo = {f.host: (f.conexoes, f.pausa) for c in [*todos.values(), *proprio] for f in c.fontes}
        if prazo_min is None and os.environ.get("ESTADUAIS_PRAZO_MIN"):
            prazo_min = float(os.environ["ESTADUAIS_PRAZO_MIN"])
        if prazo_min is None and self.cadastro is not None:
            prazo_min = self.cadastro.prazo_min
        self.prazo_min = prazo_min
        self._fim = time.monotonic() + prazo_min * 60 if prazo_min is not None else None
        self.armazem = Armazem(self.base)
        self.estado: dict = self.armazem.estado(self.CHAVE)
        self.avisos: list[str] = []
        self.contagem: dict[str, int] = {}
        self.completa: bool = self._completa_vencida()
        self._sessoes: dict[str, requests.Session] = {}
        self._ultimo: dict[str, float] = {}
        self._fora_do_ar: set[str] = set()
        self._falhas_seguidas: dict[str, int] = {}
        self._trava = threading.Lock()

    # ------------------------------------------------------------------ prazo e avisos

    def checar_prazo(self) -> None:
        if self._fim is not None and time.monotonic() >= self._fim:
            raise PrazoEsgotado("prazo de coleta esgotado")

    def avisar(self, msg: str) -> None:
        self.avisos.append(msg)
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::warning::{msg}", file=sys.stderr)
        else:
            print(f"AVISO: {msg}", file=sys.stderr)

    # ------------------------------------------------------------------ rede

    def _sessao(self, host: str) -> requests.Session:
        with self._trava:
            if host not in self._sessoes:
                conexoes = self._ritmo.get(host, (2, 0))[0]
                s = requests.Session()
                s.headers.update({"User-Agent": USER_AGENT, "Accept": "*/*"})
                retry = Retry(total=3, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504), allowed_methods=("GET",))
                adaptador = HTTPAdapter(max_retries=retry, pool_connections=conexoes, pool_maxsize=conexoes, pool_block=True)
                s.mount("https://", adaptador)
                s.mount("http://", adaptador)
                self._sessoes[host] = s
            return self._sessoes[host]

    def proxy(self, host: str) -> dict | None:
        """Proxy SOCKS (env PROXY_BR) só para host de fonte `brasil: true`."""
        url = os.environ.get("PROXY_BR")
        return {"http": url, "https": url} if url and host in self.hosts_brasil else None

    def _pausar(self, host: str) -> None:
        pausa = self._ritmo.get(host, (2, 0))[1]
        if not pausa:
            return
        with self._trava:
            espera = self._ultimo.get(host, 0) + pausa - time.monotonic()
            self._ultimo[host] = max(time.monotonic(), self._ultimo.get(host, 0) + pausa)
        if espera > 0:
            time.sleep(espera)

    def get(self, url: str, **kw) -> requests.Response:
        """GET que levanta em erro HTTP; `kw` vai para `requests` (params, headers, timeout)."""
        return self._pedir("get", url, **kw)

    def post(self, url: str, **kw) -> requests.Response:
        """POST de consulta (data, json, headers), com o ritmo, o proxy e os cookies do `get`; erro HTTP não é repetido."""
        return self._pedir("post", url, **kw)

    def _pedir(self, metodo: str, url: str, **kw) -> requests.Response:
        self.checar_prazo()
        host = urlsplit(url).hostname or ""
        if host in self._fora_do_ar:
            raise requests.ConnectTimeout(f"{host} não aceitou conexão antes nesta coleta")
        t = kw.pop("timeout", TIMEOUT_PADRAO)
        kw["timeout"] = (min(TIMEOUT_CONEXAO, t), t) if isinstance(t, (int, float)) else t
        if (proxies := self.proxy(host)) and "proxies" not in kw:
            kw["proxies"] = proxies
        if host in self.CADEIAS and "verify" not in kw:
            kw["verify"] = str(self.CADEIAS[host])
        self._pausar(host)
        try:
            r = getattr(self._sessao(host), metodo)(url, **kw)
        except requests.ConnectTimeout:
            self._fora_do_ar.add(host)
            raise
        except requests.ConnectionError:
            self._falhas_seguidas[host] = self._falhas_seguidas.get(host, 0) + 1
            if self._falhas_seguidas[host] >= FALHAS_DE_CONEXAO_SEGUIDAS:
                self._fora_do_ar.add(host)
            raise
        self._falhas_seguidas.pop(host, None)
        r.raise_for_status()
        return r

    def json(self, url: str, **kw):
        return self.get(url, **kw).json()

    def baixar(self, url: str, **kw) -> bytes:
        return self.get(url, **kw).content

    def tamanho_remoto(self, url: str, **kw) -> int:
        """Tamanho em bytes de um arquivo remoto, por pedido de faixa (`Range`); levanta se o servidor não aceitar faixas."""
        r = self.get(url, headers={"Range": "bytes=0-0"}, **kw)
        total = r.headers.get("Content-Range", "").rpartition("/")[2]
        if r.status_code != 206 or not total.isdigit():
            raise RuntimeError(f"{url}: o servidor não aceita leitura por faixa")
        return int(total)

    def faixa(self, url: str, inicio: int, fim: int, **kw) -> bytes:
        """Bytes de `inicio` a `fim` (inclusive) de um arquivo remoto."""
        r = self.get(url, headers={"Range": f"bytes={inicio}-{fim}"}, **kw)
        if r.status_code != 206:
            raise RuntimeError(f"{url}: o servidor devolveu o arquivo inteiro em vez da faixa pedida")
        return r.content

    # ------------------------------------------------------------------ estado

    def _completa_vencida(self) -> bool:
        em = self.estado.get("completaEm")
        if not em:
            return True
        try:
            return (self.hoje - date.fromisoformat(em)).days >= self.RENOVAR_COMPLETA_DIAS
        except ValueError:
            return True

    def anos_faltando(self, entidade: str, anos) -> list[int]:
        """Anos de `anos` sem arquivo da entidade: a coleta lê tudo (completa) também nesse caso."""
        return [a for a in anos if not self.armazem.caminho(self.CHAVE, entidade, a).exists()]

    def marcar_completa(self) -> None:
        self.estado["completaEm"] = self.hoje.isoformat()
        self.completa = False

    def salvar_estado(self) -> None:
        self.armazem.salvar_estado(self.CHAVE, self.estado)

    def ano_encerrado(self, entidade: str, ano: int) -> bool:
        """Ano anterior ao passado com arquivo já gravado: não muda mais e não é baixado de novo."""
        return ano < self.hoje.year - 1 and self.armazem.caminho(self.CHAVE, entidade, ano).exists()

    def meses_a_ler(self, entidade: str, ano: int, recentes: int) -> list[int]:
        """Meses do ano a baixar: os que faltam no arquivo (itens com `mes`) e os `recentes` últimos; ano encerrado: nenhum;
        coleta completa: todos até o mês atual."""
        if ano > self.hoje.year or self.ano_encerrado(entidade, ano):
            return []
        ate = self.hoje.month if ano == self.hoje.year else 12
        todos = set(range(1, ate + 1))
        if self.completa:
            return sorted(todos)
        existentes = {d.get("mes") for d in self.armazem.ler(self.CHAVE, entidade, ano)}
        recentes_do_ano = {m for a, m in meses_recentes(self.hoje, recentes) if a == ano}
        return sorted(((todos - existentes) | recentes_do_ano) & todos)

    def escalonar(self, chave: str, n: int) -> bool:
        """True no dia em que `chave` é relida: cada chave cai num dia de um ciclo de `n` dias."""
        return zlib.crc32(chave.encode("utf-8")) % n == self.hoje.toordinal() % n

    # ------------------------------------------------------------------ gravação e ligação

    def gravar(self, registros) -> int:
        registros = list(registros)
        n = self.armazem.gravar(self.CHAVE, registros)
        for r in registros:
            self.contagem[r.ENTIDADE] = self.contagem.get(r.ENTIDADE, 0) + 1
        return n

    def substituir(self, entidade: str, ano: int | None, registros) -> int:
        registros = list(registros)
        n = self.armazem.substituir(self.CHAVE, entidade, ano, registros)
        self.contagem[entidade] = self.contagem.get(entidade, 0) + n
        return n

    def ligar(self, nomes: list[str], deputados: list[dict], uf: str | None = None, **kw) -> dict:
        """{nome da fonte: id do deputado}; delega a `nucleo.identidades.ligar_nomes` e guarda a decisão em base/<CHAVE>/ligacoes.json."""
        from nucleo import identidades   # aqui dentro: o módulo é carregado só quando um coletor liga nomes

        ligados = identidades.ligar_nomes(nomes, deputados, uf or self.UF, **kw)
        self.guardar_ligacoes(uf or self.UF)
        return ligados

    def guardar_ligacoes(self, uf: str | None) -> None:
        """Junta a base/<CHAVE>/ligacoes.json o que o núcleo decidiu sobre os nomes da UF (método, confiança, ambíguos e sem par)."""
        from nucleo import identidades

        if uf:
            identidades.gravar_ligacoes(uf, arquivo=self.base / self.CHAVE / "ligacoes.json")

    def deputados_do_tse(self, uf: str) -> list[dict]:
        """Eleitos de 2022 no formato de deputados.json, lidos da base (coletor tse-eleitos)."""
        from coleta.tse import eleitos   # aqui dentro: o módulo chega com o coletor do TSE

        return eleitos.deputados(self.base, uf)

    def gravar_amostra(self, nome: str, dados) -> None:
        """Grava `dados` em tests/fixtures/contratos/<nome>.json quando MB_GRAVAR_AMOSTRAS=1."""
        if os.environ.get("MB_GRAVAR_AMOSTRAS") != "1":
            return
        caminho = RAIZ / "tests" / "fixtures" / "contratos" / f"{nome}.json"
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")

    # ------------------------------------------------------------------ execução

    def etapas(self) -> list[Etapa]:
        raise NotImplementedError

    def rodar(self) -> int:
        inicio = time.monotonic()
        falhas: list[str] = []
        etapas = self.etapas()
        for i, (nome, fn) in enumerate(etapas):
            try:
                fn()
            except PrazoEsgotado:
                falhas.append(nome)
                restantes = [n for n, _ in etapas[i + 1:]]
                self.avisar(f"{self.CHAVE}: {nome}: prazo esgotado" + (f"; sem rodar: {', '.join(restantes)}" if restantes else ""))
                self.salvar_estado()
                break
            except Exception as e:  # noqa: BLE001
                falhas.append(nome)
                self.avisar(f"{self.CHAVE}: {nome}: {e}")
            self.salvar_estado()
        self.estado.update({
            "ultima_leitura": self.hoje.isoformat(),
            "duracao_s": round(time.monotonic() - inicio, 1),
            "registros": dict(self.contagem),
            "avisos": list(self.avisos),
            "etapas_falhas": falhas,
        })
        self.salvar_estado()
        return 0


def descobrir(registro=None) -> dict[str, type[Coletor]]:
    """{CHAVE: classe} de todo pacote `coleta/<area>/<nome>/` que expõe `Coletor`; com `registro`, só as chaves dele."""
    import importlib
    import pkgutil

    import coleta

    def erro(nome):
        print(f"aviso: {nome}: pacote não carregado", file=sys.stderr)

    achados: dict[str, type[Coletor]] = {}
    for info in pkgutil.walk_packages(coleta.__path__, "coleta.", onerror=erro):
        if not info.ispkg:
            continue
        try:
            classe = getattr(importlib.import_module(info.name), "Coletor", None)
        except Exception as e:  # noqa: BLE001
            print(f"aviso: {info.name}: não importou ({e})", file=sys.stderr)
            continue
        if isinstance(classe, type) and issubclass(classe, Coletor) and classe.CHAVE and (registro is None or classe.CHAVE in registro):
            achados[classe.CHAVE] = classe
    return achados
