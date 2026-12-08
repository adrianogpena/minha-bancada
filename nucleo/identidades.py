"""
Núcleo de identidades: um id próprio para cada pessoa e para cada partido, ligando as fontes.

  site/dados/nucleo/pessoas.json    [{id, nome, nascimento, genero, nomes, partido, fontes, ligacao}]
  site/dados/nucleo/partidos.json   {partidos: [...], federacoes: [...]}
  site/dados/nucleo/ligacoes.json   como cada fonte foi ligada a cada pessoa, o que ficou ambíguo e o que não casou

Fontes: dados/tse/<ano>/<UF>.json (eleitos), Câmara (deputados federais em exercício), dados/senado.json e
dados/estaduais/<UF>/deputados.json. Não acessa a internet; chamado pelo scripts/gerar.py.

Id da pessoa ("pes_" + 12 hex): hash de "nome|nascimento" quando os dois existem (TSE e Câmara), então a mesma pessoa
tem o mesmo id em qualquer eleição e sem depender da ordem dos arquivos. Quem só tem id de uma fonte (senador e deputado
estadual sem ligação com o TSE) usa o id daquela fonte; se a ligação aparecer depois, o id muda.

Ligação com o TSE, da mais para a menos segura (`ligacao[fonte] = [método, confiança]`):
  nome+nascimento (alta)         nome civil e data de nascimento iguais
  sequencial (alta)              o id da Assembleia é o sequencial do TSE (RJ)
  nome+cargo+uf, nome+uf (média) nome civil igual, no cargo da Casa ou em qualquer cargo, na mesma UF
  nome parecido+nascimento (média)  mesmo nascimento e UF, e nome civil que difere em uma letra, na pontuação ou em nome do meio
                                 abreviado (`nomes_parecidos`); vale antes do nome de urna e nunca une dois registros do TSE
  manual (alta)                  deputado em exercício apontado em ligacoes_manuais.json (`camara`) para um registro do TSE
  urna+cargo+uf (baixa)          nome parlamentar igual ao nome de urna, no cargo da Casa e na mesma UF
Se mais de uma pessoa casa, ou as datas de nascimento divergem, não liga: a fonte fica com id próprio e entra em
`ambiguos`. Partidos: `partido_id` unifica grafias (PC do B, PCdoB; União Brasil, UB) e `PARTIDOS` guarda
renomeações (alias) e fusões (sucessor).

Nome em registro (autor de projeto, favorecido de diária, gabinete, voto...) -> deputado da Assembleia: `ligar_nomes(nomes,
deputados, uf)` é o único lugar que compara nomes de registros das Assembleias; os coletores só chamam. `ESTRATEGIAS[uf]` guarda
a regra de cada UF. O resultado de cada coleta vai para dados/estaduais/<UF>/ligacoes.json (`gravar_ligacoes`) e `construir` junta
tudo em `ligacoes.json` do núcleo, com a pessoa. Correção manual: scripts/ligacoes_manuais.json.

Doador de campanha -> fornecedor das cotas: `ligar_doadores(doadores, fornecedores)`, só para fornecedor com CNPJ (pessoa jurídica):
  cnpj (alta)   os 8 primeiros dígitos do CNPJ do doador (prestação de contas do TSE) são o id `for_<8 dígitos>` do fornecedor
  nome (média)  doador sem CNPJ na fonte (coleta antiga): nome padronizado igual ao de um único fornecedor com CNPJ
Nome que casa com mais de um fornecedor não liga (`ambiguos`). `scripts/gerar_doadores.py` só chama; o resultado vai para `ligacoes.json` (`doadores`).

Ministros de tribunais superiores (dados/tribunais/): `ligar_tribunais` liga o ministro à única pessoa do núcleo de mesmo nome civil com mandato na Câmara ou no Senado
(`ligacao["tribunal"]` = nome, média); sem par ou com mais de uma, não liga e não cria pessoa. Resultado em `nucleo["tribunais"]`.

Ministros de Estado (lista do Planalto, dados/ministros/): `ligar_ministros` liga cada ministro à pessoa do núcleo (`ligacao["planalto"]`):
  nome (alta)   nome civil igual ao de uma única pessoa que é parlamentar licenciado para ser ministro (dados/ministros/licencas.json)
  nome (média)  nome civil igual ao de uma única pessoa do núcleo (TSE, Câmara, Senado, Assembleia); com mais de uma, não liga
Sem par, o ministro ganha pessoa própria (fonte "planalto"). `ligar_requerimentos` liga requerimento -> ministro da pasta
(`ligacoes["ministros"]["requerimentos"]`, `[pessoa, método, confiança]`); a pasta vem de `regras_ministerios.pastas_do_texto`:
  nome+pasta (alta)   o nome do ministro aparece na ementa e a pasta é a dele
  pasta+data (média)  a pasta é a dele e o pedido é de depois do dia em que o parlamentar se licenciou para o cargo
  pasta+data (baixa)  idem, com o início vindo só do dia em que o nome entrou na lista do Planalto
`ligar_autoria_senado` liga o texto de autoria dos requerimentos do Senado ao senador (nome+uf, média).
`ligar_inabilitados` liga cada inabilitado do TCU (dados/tcu/inabilitados.json, só nome e UF do caso) à pessoa com candidatura de mesmo nome
completo na mesma UF (`ligacao["inabilitados"]` = nome+uf, média); nome repetido na UF vai para `ambiguos`.
`ligar_legislaturas` (dados/legislaturas.json) dá a quem exerceu mandato federal desde 2015 os nomes parlamentares, as UFs e os anos de
mandato (`fontes.camaraLegislaturas`, `fontes.senadoLegislaturas`; nome+nascimento alta, nome+uf média) e cria a pessoa que falta, mantida
só quando é autora de emenda (id de "nome|nascimento" ou, sem nascimento, o da fonte).
`ligar_emendas` liga o autor de cada emenda federal (dados/emendas, Portal da Transparência) à pessoa que foi parlamentar federal e tem esse
nome (`ligacao["emendas"]` = nome+cargo, média); nome de mais de uma pessoa vai para `ambiguos`, autor coletivo (bancada, comissão) não liga.
"""

import difflib
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from gerar.apoio import destino
from gerar.politicos import ler, salvar
from nucleo import normalizar, regras_ministerios
from nucleo.ids import gerar_id
from nucleo.normalizar import nome_chave

# chave -> (sigla, nome, número, outras grafias, sucessor). Renomeação é grafia; fusão ou extinção tem sucessor.
PARTIDOS = {
    "MDB": ("MDB", "Movimento Democrático Brasileiro", 15, ("PMDB",), None),
    "PT": ("PT", "Partido dos Trabalhadores", 13, (), None),
    "PSDB": ("PSDB", "Partido da Social Democracia Brasileira", 45, (), None),
    "PP": ("PP", "Progressistas", 11, ("Progressistas", "Partido Progressista"), None),
    "PDT": ("PDT", "Partido Democrático Trabalhista", 12, (), None),
    "PSB": ("PSB", "Partido Socialista Brasileiro", 40, (), None),
    "PL": ("PL", "Partido Liberal", 22, ("PR", "Partido Liberal"), None),
    "PSD": ("PSD", "Partido Social Democrático", 55, (), None),
    "UNIAO": ("UNIÃO", "União Brasil", 44, ("UB", "União", "União Brasil"), None),
    "REPUBLICANOS": ("REPUBLICANOS", "Republicanos", 10, ("PRB", "REP"), None),
    "PODE": ("PODE", "Podemos", 20, ("PODEMOS", "PTN"), None),
    "PSOL": ("PSOL", "Partido Socialismo e Liberdade", 50, (), None),
    "PV": ("PV", "Partido Verde", 43, (), None),
    "CIDADANIA": ("CIDADANIA", "Cidadania", 23, ("PPS",), None),
    "NOVO": ("NOVO", "Partido Novo", 30, (), None),
    "REDE": ("REDE", "Rede Sustentabilidade", 18, (), None),
    "SOLIDARIEDADE": ("SOLIDARIEDADE", "Solidariedade", 77, ("SD", "SDD"), None),
    "AVANTE": ("AVANTE", "Avante", 70, ("PT do B",), None),
    "AGIR": ("AGIR", "Agir", 36, ("PTC",), None),
    "DC": ("DC", "Democracia Cristã", 27, ("PSDC",), None),
    "PCDOB": ("PCdoB", "Partido Comunista do Brasil", 65, ("PC do B",), None),
    "MOBILIZA": ("MOBILIZA", "Mobiliza", 33, ("PMN",), None),
    "PRD": ("PRD", "Partido Renovação Democrática", 25, (), None),
    "PMB": ("PMB", "Partido da Mulher Brasileira", 35, (), None),
    "PRTB": ("PRTB", "Partido Renovador Trabalhista Brasileiro", 28, (), None),
    "MISSAO": ("MISSÃO", "Partido Missão", 14, (), None),
    # extintos por fusão ou incorporação
    "PSL": ("PSL", "Partido Social Liberal", 17, (), "UNIAO"),
    "DEM": ("DEM", "Democratas", 25, (), "UNIAO"),
    "PTB": ("PTB", "Partido Trabalhista Brasileiro", 14, (), "PRD"),
    "PATRIOTA": ("PATRIOTA", "Patriota", 51, ("PEN",), "PRD"),
    "PRP": ("PRP", "Partido Republicano Progressista", 44, (), "PATRIOTA"),
    "PROS": ("PROS", "Partido Republicano da Ordem Social", 90, (), "SOLIDARIEDADE"),
    "PSC": ("PSC", "Partido Social Cristão", 20, (), "PODE"),
    "PHS": ("PHS", "Partido Humanista da Solidariedade", 31, (), "PODE"),
    "PPL": ("PPL", "Partido Pátria Livre", 54, (), "PCDOB"),
}


def sem_acento(texto: str | None) -> str:
    t = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def norm_nome(nome: str | None) -> str:
    """Nome sem acento, minúsculo, sem o apelido entre parênteses e com espaços simples."""
    return " ".join(sem_acento(re.sub(r"\s*\(.*?\)", "", nome or "")).lower().split())


def norm_municipio(nome: str | None) -> str:
    """Nome de município sem acento, minúsculo e sem pontuação (apóstrofo e hífen viram espaço)."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sem_acento(nome).lower()).split())


def _chave_partido(sigla: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", sem_acento(sigla).upper())


ALIAS_PARTIDO = {}
for _k, (_sigla, _nome, _num, _outras, _suc) in PARTIDOS.items():
    for _g in (_k, _sigla, *_outras):
        ALIAS_PARTIDO[_chave_partido(_g)] = _k


def partido_id(sigla: str | None, desconhecidas: set | None = None) -> str | None:
    """"par_<chave>" para a sigla em qualquer grafia conhecida. None se vazia ou se for federação ("FE UNIÃO PP").
    Sigla fora de PARTIDOS ganha id pela própria grafia e entra em `desconhecidas`."""
    if not sigla or not sigla.strip():
        return None
    if re.match(r"\s*FE\b", sigla):
        return None
    dentro = re.search(r"\(([^)]+)\)", sigla)
    chave = _chave_partido(dentro.group(1) if dentro else sigla)
    if not chave:
        return None
    if chave in ALIAS_PARTIDO:
        return "par_" + ALIAS_PARTIDO[chave].lower()
    if desconhecidas is not None:
        desconhecidas.add(sigla.strip())
    return "par_" + chave.lower()


def _atual(chave: str) -> str:
    while chave in PARTIDOS and PARTIDOS[chave][4]:
        chave = PARTIDOS[chave][4]
    return chave


def federacao_de(texto: str | None, desconhecidas: set | None = None) -> tuple | None:
    """Membros ("par_…") da federação do TSE ('13-PT/65-PC do B/43-PV' ou 'PT/PC do B/PV'), em ordem alfabética."""
    if not texto:
        return None
    ids = {partido_id(re.sub(r"^\d+-", "", p.strip()), desconhecidas) for p in texto.split("/")}
    ids.discard(None)
    return tuple(sorted(ids)) if len(ids) > 1 else None


def federacao_id(membros: tuple) -> str:
    """"fed_<partidos em ordem alfabética>" de uma federação (membros no formato de `federacao_de`)."""
    return "fed_" + "_".join(m[4:] for m in membros)


FEDERAIS = {"DEPUTADO FEDERAL"}
SENADORES = {"SENADOR"}
ESTADUAIS = {"DEPUTADO ESTADUAL", "DEPUTADO DISTRITAL"}


def chave_pessoa(ano: int, e: dict) -> tuple:
    """(fonte, id original) de `gerar_id("pes", ...)` para um registro do TSE."""
    nome, nasc = e.get("nome"), e.get("nascimento")
    return ("nn", f"{norm_nome(nome)}|{nasc}") if nome and nasc else ("tse", f"{ano}|{e['sequencial']}")


def _ordem_registro(registro: str) -> tuple:
    ano, sequencial = registro.split(":")
    return (int(ano), len(sequencial), sequencial)


def grupos_mesma_pessoa(registros: dict) -> tuple[list, int]:
    """`registros`: {"ano:sequencial": (chave de `chave_pessoa`, título de eleitor ou None)}. Chaves com o mesmo título são a mesma
    pessoa. Devolve (grupos, chaves recusadas): cada grupo traz o menor registro de cada chave unida, o de menor id primeiro. Chave com
    dois títulos (homônimos nascidos no mesmo dia) não une ninguém. O título não sai daqui."""
    titulos_da_chave = defaultdict(set)
    menor = {}
    for registro in sorted(registros, key=_ordem_registro):
        chave, titulo = registros[registro]
        menor.setdefault(chave, registro)
        if titulo:
            titulos_da_chave[chave].add(titulo)
    chaves_do_titulo = defaultdict(set)
    for chave, titulos in titulos_da_chave.items():
        if len(titulos) == 1:
            chaves_do_titulo[next(iter(titulos))].add(chave)
    grupos = [sorted((menor[c] for c in chaves), key=_ordem_registro) for chaves in chaves_do_titulo.values() if len(chaves) > 1]
    return sorted(grupos, key=lambda g: _ordem_registro(g[0])), sum(len(t) > 1 for t in titulos_da_chave.values())


class _Registro:
    def __init__(self):
        self.por_id = {}
        self.ancoras = {}

    def obter(self, fonte: str, id_original) -> dict:
        """A pessoa de `gerar_id("pes", fonte, id_original)`: fonte "nn" (id "nome|nascimento"), "tse" ("ano|sequencial"), "camara",
        "senado" ou "estadual" ("UF|id"). Ver ids.py."""
        ancora = (fonte, str(id_original))
        pid = gerar_id("pes", fonte, id_original)
        if pid in self.por_id:
            if self.ancoras[pid] != ancora:
                raise RuntimeError(f"colisão de id de pessoa: {ancora!r} e {self.ancoras[pid]!r}")
            return self.por_id[pid]
        self.ancoras[pid] = ancora
        p = self.por_id[pid] = {"id": pid, "nome": None, "nascimento": None, "genero": None, "nomes": {},
                                "tse": [], "camara": None, "senado": None, "estadual": [], "planalto": [], "ligacao": {}, "partidoFonte": None,
                                "legislaturas": {},
                                "ufsFederais": set(), "anosEmenda": []}
        return p


def _guardar_nome(p: dict, nome: str | None) -> None:
    if nome and nome.strip():
        p["nomes"].setdefault(norm_nome(nome), nome.strip())


def _preencher(p: dict, nome=None, nascimento=None, genero=None) -> None:
    p["nome"] = p["nome"] or (nome.strip() if nome else None)
    p["nascimento"] = p["nascimento"] or nascimento or None
    p["genero"] = p["genero"] or (genero.upper() if genero else None)


PARECIDO = "nome parecido+nascimento"
MINIMO_UMA_LETRA = 12   # abaixo disto, uma letra a mais ou a menos pode ser outro nome


def _uma_edicao(a: str, b: str) -> bool:
    """Uma letra trocada, a mais ou a menos, ou duas vizinhas invertidas."""
    if len(a) > len(b):
        a, b = b, a
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), len(a))
    if len(b) - len(a) == 1:
        return a[i:] == b[i + 1:]
    if len(a) != len(b) or i == len(a):
        return False
    if a[i + 1:] == b[i + 1:]:   # "o" por "a" no fim de uma palavra muda o gênero: podem ser gêmeos
        return not ({a[i], b[i]} == {"a", "o"} and a[i + 1:i + 2] in ("", " "))
    return a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:]


def nomes_parecidos(a: str | None, b: str | None) -> bool:
    """Grau mínimo para tratar dois nomes civis como o mesmo. Só vale com nascimento e UF iguais, conferidos por quem chama. Aceita:
    pontuação ou espaço diferente ("D'Angelo", "D Angelo"); uma única letra de diferença no nome inteiro (erro de digitação); ou
    nomes do meio abreviados pela inicial, com as outras palavras iguais ("Guilherme A. Uchoa"). Sobrenome a mais ou a menos não vale."""
    x, y = (re.findall(r"[a-z0-9]+", norm_nome(n)) for n in (a, b))
    if len(x) < 2 or len(y) < 2:
        return False
    if "".join(x) == "".join(y):
        return True
    junto_x, junto_y = " ".join(x), " ".join(y)
    if min(len(junto_x), len(junto_y)) >= MINIMO_UMA_LETRA and _uma_edicao(junto_x, junto_y):
        # a letra não pode ser uma palavra inteira nem a única diferença entre dois números
        return len(x) == len(y) and all(min(len(p), len(q)) > 1 for p, q in zip(x, y) if p != q)
    if len(x) != len(y) or len(x) < 3 or x[0] != y[0] or x[-1] != y[-1]:
        return False
    return all(p == q or (min(len(p), len(q)) == 1 and p[0] == q[0]) for p, q in zip(x, y))


class _IndiceTse:
    """Pessoas do TSE por nome, para ligar quem vem de outra fonte."""

    def __init__(self, por_id: dict):
        self.por_id = por_id
        self.civil_cargo = defaultdict(set)    # (nome, uf, cargo)
        self.civil = defaultdict(set)          # (nome, uf)
        self.urna_cargo = defaultdict(set)     # (urna, uf, cargo)
        self.por_nome_nasc = {}                # (nome, nascimento)
        self.sequencial_estadual = {}          # (uf, sequencial) das Assembleias
        self.por_data = defaultdict(set)       # (uf, nascimento) -> {(id, nome civil)}

    def adicionar(self, pid: str, e: dict) -> None:
        uf, cargo = e.get("uf"), e["cargo"]
        self.civil_cargo[(norm_nome(e.get("nome")), uf, cargo)].add(pid)
        self.civil[(norm_nome(e.get("nome")), uf)].add(pid)
        if e.get("nascimento"):
            self.por_data[(uf, e["nascimento"])].add((pid, e.get("nome")))
        self.urna_cargo[(norm_nome(e.get("urna")), uf, cargo)].add(pid)
        if cargo in ESTADUAIS:
            self.sequencial_estadual[(uf, str(e["sequencial"]))] = pid

    def _sem_conflito(self, ids: set, nascimento: str | None) -> set:
        if not nascimento:
            return ids
        return {i for i in ids if not self.por_id[i]["nascimento"] or self.por_id[i]["nascimento"] == nascimento}

    def achar(self, civis: list, urnas: list, uf: str, cargos: set, nascimento: str | None = None):
        """(id, método, confiança) se uma só pessoa casa; ("ambiguo", ids) se várias; None se nenhuma."""
        ambiguos: set = set()
        civis, urnas = [norm_nome(n) for n in civis if n], [norm_nome(n) for n in urnas if n]
        etapas = [("nome+cargo+uf", "média", [self.civil_cargo.get((n, uf, c), set()) for n in civis for c in cargos]),
                  ("nome+uf", "média", [self.civil.get((n, uf), set()) for n in civis]),
                  ("urna+cargo+uf", "baixa", [self.urna_cargo.get((n, uf, c), set()) for n in urnas for c in cargos])]
        for metodo, confianca, grupos in etapas:
            ids = self._sem_conflito(set().union(*grupos), nascimento)
            if len(ids) == 1:
                return next(iter(ids)), metodo, confianca
            ambiguos |= ids
        return ("ambiguo", ambiguos) if ambiguos else None


# ---------------------------------------------------------------- nome em registro -> deputado da Assembleia

_DADOS = Path(__file__).resolve().parent / "dados"   # JSON escritos à mão (correção manual e posses)


def _palavras(nome: str, ignorar=()) -> list[str]:   # copiada de coleta_comum.palavras
    return [t for t in re.sub(r"[^a-z ]", " ", normalizar.sem_acento(nome)).split() if t not in ignorar]


POSSES = {(x["pasta"], x["nome"]): x for x in ler(_DADOS / "ministros_posse.json", []) or []}   # posse e quem nomeou (Wikipédia), por pasta e nome do Planalto
MANUAIS = ler(_DADOS / "ligacoes_manuais.json", {}) or {}   # {uf: {nome da fonte, como em `chave_manual`: nome do deputado}, "viagens": {"pasta|nome no Planalto": nome civil}, "camara": {id na Câmara: {nome, nascimento} do registro no TSE}}
CAMPOS_NOME = ("nome", "nomeCivil")
SEM_NOME = "sem-nome"   # id da pessoa "Sem Nome": quem uma fonte cita e não achamos (ou achamos ambíguo) no banco; página sem-nome.html
SEM_NOME_PESSOA = "pes_sem_nome"
_LOG: dict = defaultdict(lambda: {"nomes": {}, "ambiguos": {}, "semPar": set()})   # uf -> o que `ligar_nomes` decidiu neste processo

TITULOS_UF = {
    "DF": {"dr", "dra", "doutor", "doutora", "prof", "profa", "dep", "deputado", "deputada", "de", "da", "do", "dos", "das", "e"},
    "MT": {"dr", "dra", "prof", "profa", "dep", "deputado", "deputada", "de", "da", "do", "dos", "das", "e"},
    "PA": {"dr", "dra", "prof", "profa", "deleg", "delegado", "delegada", "dep", "deputado", "deputada"},
    "PE": {"del", "delegado", "delegada", "dr", "dra", "prof", "profa", "dep", "de", "da", "do", "dos", "das"},
    "PR": {"dr", "dra", "doutor", "doutora", "secretaria"},
    "RJ": {"dr", "dra", "prof", "profa", "delegado", "delegada", "dep"},
    "RR": {"dr", "dra", "prof", "profa", "coronel", "dep", "de", "da", "do", "dos", "das"},
    "SC": {"dr", "dra", "prof", "profa", "delegado", "delegada", "dep", "deputado", "deputada", "da", "de", "do", "dos", "das", "e"},
    "SE": {"dr", "dra", "prof", "profa", "dep"},
    "SP": {"agente", "federal", "major", "coronel", "delegado", "delegada", "dr", "dra", "doutor", "doutora", "professor", "professora",
           "pastor", "pastora", "capitao", "sargento", "tenente", "cabo", "soldado", "padre", "bispo", "enfermeira", "enfermeiro",
           "do", "da", "de", "dos", "das", "e"},
}
EXPANSAO_PR = {"del": "delegado", "delegada": "delegado", "prof": "professor"}
SINONIMOS_SE = {"junior": "jr", "jr": "jr"}


def _indice_nomes(deputados: list[dict], prep=None) -> dict:
    por_nome: dict[str, set] = {}
    for campo in CAMPOS_NOME:
        for d in deputados:
            if d.get(campo):
                por_nome.setdefault(normalizar.sem_acento(prep(d[campo]) if prep else d[campo]), set()).add(d["id"])
    return por_nome


def _casar_exato(nomes, deputados: list[dict], prep=None):
    """Nome da fonte (sem prefixo "DEP", sem acento e caixa) igual ao nome ou ao nome civil de um só deputado."""
    por_nome = _indice_nomes(deputados, prep)
    ligados, ambiguos = {}, {}
    for n in nomes:
        ids = por_nome.get(normalizar.sem_acento(normalizar.nome_limpo(prep(n) if prep else n)), set())
        if len(ids) == 1:
            ligados[n] = (next(iter(ids)), "nome", "média")
        elif ids:
            ambiguos[n] = sorted(map(str, ids))
    return ligados, ambiguos


def _decidir(n: str, ids: set, metodo: str, confianca: str, ligados: dict, ambiguos: dict) -> bool:
    if len(ids) == 1:
        ligados[n] = (next(iter(ids)), metodo, confianca)
        ambiguos.pop(n, None)
        return True
    if ids:
        ambiguos[n] = sorted(map(str, ids))
    return False


def _por_palavras(nomes, deputados: list[dict], ligados: dict, ambiguos: dict, ignorar, extra=None) -> None:
    """Quem não casou inteiro casa quando todas as suas palavras estão em um só nome do deputado. `extra`: [(método, confiança,
    função(nome, deputados) -> ids)] tentadas quando as palavras não acharam um só."""
    for n in nomes:
        alvo = set(_palavras(n, ignorar))
        if n in ligados or not alvo:
            continue
        ids = {d["id"] for d in deputados if any(d.get(c) and alvo <= set(_palavras(d[c], ignorar)) for c in CAMPOS_NOME)}
        if _decidir(n, ids, "palavras", "baixa", ligados, ambiguos):
            continue
        for metodo, confianca, fn in extra or ():
            if _decidir(n, fn(n, deputados), metodo, confianca, ligados, ambiguos):
                break


def _sem_ponto(nome) -> str:
    return " ".join((nome or "").replace(".", " ").split())


def _chave_manual(uf: str, n: str) -> str:
    """"Dep.Fulano" sem espaço, sem pontos e sem acento: a chave de `MANUAIS[uf]`."""
    n = normalizar.sem_acento(normalizar.nome_limpo(re.sub(r"^\s*dep\.(?=\S)", "dep. ", n or "", flags=re.I)))
    return n.replace(".", "")


def _estrategia_ms(nomes, deputados, uf):
    manuais = MANUAIS.get(uf, {})
    ligados, ambiguos = _casar_exato(nomes, deputados, prep=lambda n: manuais.get(_chave_manual(uf, n), _chave_manual(uf, n)))
    ligados = {n: (i, "manual", "alta") if _chave_manual(uf, n) in manuais else (i, m, c) for n, (i, m, c) in ligados.items()}
    return ligados, ambiguos


def _estrategia_pe(nomes, deputados, uf):
    """"João Paulo do PT" também tenta "João Paulo" entre os deputados do PT, quando "PT" é partido de um deputado. Por fim,
    palavras sem título abreviado nem preposição ("DEL. GLEIDE ANGELO" e "Delegada Gleide Ângelo", "NINO ENOQUE" e "Nino de
    Enoque", na lotação do gabinete)."""
    ligados, ambiguos = _casar_exato(nomes, deputados)
    partidos = {normalizar.sem_acento(d["partido"]) for d in deputados if d.get("partido")}
    for n in nomes:
        m = re.match(r"^(.*\S)\s+d[oa]\s+(\S+)\s*$", n, re.I)
        if n in ligados or not m or normalizar.sem_acento(m.group(2)) not in partidos:
            continue
        do_partido = [d for d in deputados if normalizar.sem_acento(d.get("partido")) == normalizar.sem_acento(m.group(2))]
        achado, _ = _casar_exato([m.group(1)], do_partido)
        if m.group(1) in achado:
            ligados[n] = (achado[m.group(1)][0], "nome+partido", "média")
    _por_palavras(nomes, deputados, ligados, ambiguos, TITULOS_UF[uf])
    return ligados, ambiguos


def _extremos(nome: str, ignorar) -> tuple:
    p = _palavras(nome, ignorar)
    return (p[0], p[-1]) if len(p) >= 2 else ()


def _estrategia_rr(nomes, deputados, uf):
    ignorar = TITULOS_UF[uf]

    def por_extremos(nome, deps):
        return {d["id"] for d in deps if _extremos(nome, ignorar) and any(d.get(c) and _extremos(nome, ignorar) == _extremos(d[c], ignorar) for c in CAMPOS_NOME)}

    manuais = MANUAIS.get(uf, {})
    fixos = {n: manuais[_chave_manual(uf, n)] for n in nomes if _chave_manual(uf, n) in manuais}
    ligados, ambiguos = _casar_exato([n for n in nomes if n not in fixos], deputados)
    alvos, _ = _casar_exato(set(fixos.values()), deputados)
    ligados |= {n: (alvos[alvo][0], "manual", "alta") for n, alvo in fixos.items() if alvo in alvos}
    _por_palavras(nomes, deputados, ligados, ambiguos, ignorar, extra=[("extremos", "baixa", por_extremos)])
    return ligados, ambiguos


def _estrategia_palavras(nomes, deputados, uf):
    ligados, ambiguos = _casar_exato(nomes, deputados)
    _por_palavras(nomes, deputados, ligados, ambiguos, TITULOS_UF[uf])
    return ligados, ambiguos


def _estrategia_mt(nomes, deputados, uf):
    """Nome inteiro; o que sobra liga quando as palavras (sem títulos e "de", "da"...) são as mesmas, na ordem, do nome ou do nome civil
    de um só deputado ("GAB DEP JULIO DE CAMPOS" da lotação contra "Júlio Campos"). Sem casar por subconjunto: serve também ao nome
    de assessor nas diárias."""
    ligados, ambiguos = _casar_exato(nomes, deputados)
    ignorar = TITULOS_UF[uf]
    for n in nomes:
        alvo = _palavras(n, ignorar)
        if n in ligados or not alvo:
            continue
        ids = {d["id"] for d in deputados for c in CAMPOS_NOME if d.get(c) and _palavras(d[c], ignorar) == alvo}
        _decidir(n, ids, "palavras", "baixa", ligados, ambiguos)
    return ligados, ambiguos


def _estrategia_pa(nomes, deputados, uf):
    """Como `_estrategia_palavras`; o que sobra liga quando o nome parlamentar de uma só palavra (seis letras ou mais, "Torrinho") é a
    primeira palavra do nome da fonte ("TORRINHO TORRES") e nenhum outro deputado tem essa palavra."""
    ligados, ambiguos = _estrategia_palavras(nomes, deputados, uf)
    ignorar = TITULOS_UF[uf]
    unicos = {}
    for d in deputados:
        p = _palavras(d["nome"], ignorar)
        if len(p) == 1 and len(p[0]) >= 6:
            unicos.setdefault(p[0], set()).add(d["id"])
    for n in nomes:
        p = _palavras(n, ignorar)
        if n not in ligados and n not in ambiguos and len(p) >= 2 and len(unicos.get(p[0], ())) == 1:
            ligados[n] = (next(iter(unicos[p[0]])), "palavras", "baixa")
    return ligados, ambiguos


def _cabe(a: list, b: list) -> bool:
    """Toda palavra de `a` está em `b`, igual ou como começo de palavra de 4 letras ou mais ("alex" em "alexander")."""
    return bool(a) and all(any(x == y or (len(x) >= 4 and y.startswith(x)) for y in b) for x in a)


def _unico(alvo: list, candidatos: list[tuple]):
    """(chave, conflito) do único candidato que casa com `alvo` (um contém o outro); (None, ids) se houver zero ou mais de um."""
    achados = {k for k, toks in candidatos if _cabe(alvo, toks) or (len(toks) >= 2 and _cabe(toks, alvo))}
    if len(achados) > 1:
        achados = {k for k, toks in candidatos if sorted(toks) == sorted(alvo)} or achados
    return (next(iter(achados)), achados) if len(achados) == 1 else (None, achados)


def _estrategia_sc(nomes, deputados, uf):
    """O que não casa inteiro casa pelas palavras (sem "da", "de"...) com um só nome; "Ana (Paulinha)" também tenta o apelido."""
    ligados, ambiguos = _casar_exato(nomes, deputados)
    tokens = lambda t: _palavras(t, TITULOS_UF[uf])  # noqa: E731
    candidatos = [(d["id"], t) for d in deputados for c in (*CAMPOS_NOME, "nomeFonte") if d.get(c) and (t := tokens(d[c]))]
    for n in nomes:
        if n in ligados:
            continue
        for v in [re.sub(r"\([^)]*\)", " ", n)] + re.findall(r"\(([^)]*)\)", n):
            achado, conflito = _unico(tokens(v), candidatos)
            if achado is not None:
                ligados[n] = (achado, "palavras", "baixa")
                ambiguos.pop(n, None)
                break
            if conflito:
                ambiguos[n] = sorted(map(str, conflito))
    return ligados, ambiguos


def _tokens_pr(nome: str) -> list[str]:
    t = re.sub(r"\(.*?\)", " ", nome or "")
    t = normalizar.sem_acento(normalizar.nome_limpo(t)).replace(".", " ")
    return [EXPANSAO_PR.get(p, p) for p in t.split() if p not in TITULOS_UF["PR"]]


def _estrategia_pr(nomes, deputados, uf):
    """Nome inteiro (nome, nome civil, ficha); "ANA JÚLIA DO PT" sem o partido; o nome contido em um só deputado ("BAZANA" em
    "PEDRO PAULO BAZANA"); por fim, nomes quase iguais."""
    partidos = {normalizar.sem_acento(d["partido"]) for d in deputados if d.get("partido")}
    por_alias = [(a, d["id"]) for d in deputados for a in
                 [x for x in (_tokens_pr(d["nome"]), _tokens_pr(d.get("nomeCivil") or ""), [p for p in d["id"].split("-") if not p.isdigit()]) if x]]
    ligados, ambiguos = {}, {}
    for n in nomes:
        t = _tokens_pr(n)
        if len(t) > 2 and t[-2] in ("do", "da") and t[-1] in partidos:
            t = t[:-2]
        if not t:
            continue
        etapas = [("nome", "média", lambda a: a == t), ("palavras", "baixa", lambda a: set(t) <= set(a) or set(a) <= set(t)),
                  ("similaridade", "baixa", lambda a: difflib.SequenceMatcher(None, " ".join(a), " ".join(t)).ratio() >= 0.9)]
        for metodo, confianca, casa in etapas:
            ids = {i for a, i in por_alias if casa(a)}
            if ids:
                _decidir(n, ids, metodo, confianca, ligados, ambiguos)
                break
    return ligados, ambiguos


def _estrategia_ce(nomes, deputados, uf):
    """Sem diferenciar pontos: "AP. LUIZ HENRIQUE" e "Ap Luiz Henrique"."""
    return _casar_exato(nomes, deputados, prep=_sem_ponto)


ESTRATEGIAS = {"CE": _estrategia_ce, "DF": _estrategia_palavras, "MS": _estrategia_ms, "MT": _estrategia_mt, "PA": _estrategia_pa, "PE": _estrategia_pe, "PR": _estrategia_pr,
               "RJ": _estrategia_palavras, "RR": _estrategia_rr, "SC": _estrategia_sc, "SE": _estrategia_mt}


def ligar_nomes(nomes, deputados: list[dict], uf: str | None = None, sem_nome: bool = False, registrar: bool = True) -> dict:
    """{nome como veio da fonte: id do deputado}. Com `sem_nome=True`, nome ambíguo ou sem par vale `SEM_NOME`; sem ele fica de fora (e entra em `ambiguos` ou `semPar` do log); nome em branco fica de fora. `sem_nome=True` só onde o nome é o político da ação (autor, voto): em fonte que filtra (favorecido, servidor, diária) quem não liga não é político que faltou. Sem o parâmetro, devolve só o que ligou.
    `uf` escolhe a regra em `ESTRATEGIAS` (padrão: nome ou nome civil igual, sem acento nem prefixo "DEP") e identifica o log.
    `registrar=False`: comparação em que `deputados` não é a lista da Assembleia (ex.: eleitos do TSE, para montar essa lista); fica fora do log,
    porque a tabela gravada só aponta para id de deputado."""
    nomes = [n for n in dict.fromkeys(nomes) if isinstance(n, str)]
    ligados, ambiguos = ESTRATEGIAS.get(uf, lambda n, d, u: _casar_exato(n, d))(nomes, deputados, uf)
    if uf and registrar:
        log = _LOG[uf]
        for n in nomes:
            if not n.strip():
                continue
            if n in ligados:
                log["nomes"][n] = list(ligados[n])
                log["ambiguos"].pop(n, None)
                log["semPar"].discard(n)
            elif n in ambiguos:
                log["ambiguos"][n] = ambiguos[n]
            else:
                log["semPar"].add(n)
    saida = {n: i for n, (i, _, _) in ligados.items()}
    if sem_nome:
        for n in nomes:
            if n.strip() and n not in saida:
                saida[n] = SEM_NOME
    return saida


def ligar_doadores(doadores, fornecedores: list[dict]) -> tuple[dict, dict]:
    """`doadores`: [(chave, nome, cnpj ou None)] como a prestação de contas publica; `fornecedores`: nucleo/fornecedores.json.
    Devolve ({chave: [id do fornecedor, método, confiança]}, {chave: [ids]}) com o que ligou e o que ficou ambíguo."""
    empresas = {f["id"]: f for f in fornecedores if f.get("tipo") == "PJ"}
    por_nome = defaultdict(set)
    for f in empresas.values():
        for n in (f["nome"], *f.get("nomes", ())):
            if nome_chave(n):
                por_nome[nome_chave(n)].add(f["id"])
    ligados, ambiguos = {}, {}
    for chave, nome, cnpj in doadores:
        if cnpj:
            if (id_ := f"for_{cnpj[:8]}") in empresas:
                ligados[chave] = [id_, "cnpj", "alta"]
        elif (ids := por_nome.get(nome_chave(nome), set())):
            if len(ids) == 1:
                ligados[chave] = [next(iter(ids)), "nome", "média"]
            else:
                ambiguos[chave] = sorted(ids)
    return ligados, ambiguos


def _tokens_sp(nome: str) -> list[str]:
    return normalizar.sem_acento(re.sub(r"[^\w\s]", " ", nome or "")).split()


def ligar_civis(civis, deputados: list[dict], uf: str = "SP") -> dict:
    """{nome civil: id}: as palavras do nome parlamentar (sem títulos como "Agente Federal") estão todas no nome civil, e só um
    deputado serve ao nome civil e só um nome civil serve ao deputado."""
    chaves = {}
    for d in deputados:
        t = [p for p in _tokens_sp(d["nome"]) if p not in TITULOS_UF[uf]] or _tokens_sp(d["nome"])
        chaves[d["id"]] = set(t)
    por_civil = {}
    for civil in civis:
        achados = {i for i, t in chaves.items() if t and t <= set(_tokens_sp(civil))}
        if len(achados) == 1:
            por_civil[civil] = next(iter(achados))
    contagem: dict = defaultdict(int)
    for i in por_civil.values():
        contagem[i] += 1
    ligados = {c: i for c, i in por_civil.items() if contagem[i] == 1}
    _LOG[uf]["nomes"].update({c: [i, "palavras", "baixa"] for c, i in ligados.items()})
    return ligados


def ligar_civis_pelo_tse(civis, deputados: list[dict], candidatos: list[dict], uf: str = "SP") -> dict:
    """Para quem sobrou: o nome de urna do TSE casa com o nome parlamentar e o nome civil do TSE com o do subsídio
    (igual ou com os nomes de um dentro do outro)."""
    por_urna: dict = defaultdict(list)
    for c in candidatos:
        por_urna[normalizar.sem_acento(c.get("urna"))].append(c)
    ligados: dict = {}
    for d in deputados:
        achados = por_urna.get(normalizar.sem_acento(d["nome"])) or []
        if len(achados) != 1:
            continue
        civil_tse = set(_tokens_sp(achados[0].get("nome")))
        serve = [c for c in civis if civil_tse <= set(_tokens_sp(c)) or set(_tokens_sp(c)) <= civil_tse]
        if len(serve) == 1:
            ligados[serve[0]] = d["id"]
    _LOG[uf]["nomes"].update({c: [i, "urna+tse", "média"] for c, i in ligados.items()})
    return ligados


def _tokens_se(nome: str) -> list[str]:
    return [SINONIMOS_SE.get(p, p) for p in re.sub(r"[^a-z ]", " ", normalizar.sem_acento(nome)).split() if p not in TITULOS_UF["SE"]]


def _casam_se(a: str, b: str) -> bool:
    a, b = _tokens_se(a), _tokens_se(b)
    if not a or not b:
        return False
    return "".join(a) == "".join(b) or set(b) <= set(a) or set(a) <= set(b)


def eleito_do_tse(uf: str, nome: str, eleitos: list[dict]) -> dict | None:
    """O único eleito do TSE (de `comum.eleitos_tse`) cujo nome de urna ou nome civil casa com `nome`, da Assembleia, ou None.
    SC compara por palavras (começo de palavra vale); SE, pelas palavras sem "Dr.", "Prof." e com "Júnior" = "Jr"."""
    if uf == "SC":
        tokens = lambda t: _palavras(t, TITULOS_UF["SC"])  # noqa: E731
        candidatos = [(e["sequencial"], t) for e in eleitos for campo in ("nome", "urna") if e.get(campo) and (t := tokens(e[campo]))]
        achado, _ = _unico(tokens(nome), candidatos)
        return next((e for e in eleitos if e["sequencial"] == achado), None) if achado is not None else None
    achados = [e for e in eleitos if _casam_se(nome, e.get("urna") or "") or _casam_se(nome, e["nome"])]
    return achados[0] if len(achados) == 1 else None


# ---------------------------------------------------------------- ministros de Estado

PARTICULAS = {"de", "da", "do", "das", "dos", "e"}
SUFIXOS = {"filho", "junior", "jr", "neto", "sobrinho"}


def _inicio_licenca(p: dict, licenciados: dict) -> str | None:
    """Dia em que o parlamentar saiu da Casa para ser ministro: o último afastamento por "Ministro de Estado" da Câmara sem reassunção
    depois dele; no Senado, o primeiro afastamento cujo cargo é de ministro (as renovações repetem o cargo)."""
    cam = licenciados.get("camara", {}).get(str(p["camara"])) if p["camara"] else None
    if cam:
        inicio = None
        for h in sorted(cam.get("historico", []), key=lambda h: h["data"]):
            if h.get("situacao") == "Licença" and "inistro" in (h.get("descricao") or ""):
                inicio = h["data"]
            elif h.get("situacao") == "Exercício" and inicio:
                inicio = None
        return inicio
    sen = licenciados.get("senado", {}).get(str(p["senado"])) if p["senado"] else None
    datas = [a["inicio"] for a in (sen or {}).get("afastamentos", []) if "inistro" in (a.get("cargo") or "") and a.get("inicio")]
    return min(datas) if datas else None


def ligar_ministros(planalto: dict, reg: "_Registro", licenciados: dict, chaves: dict, ambiguos: list, resumo, sem_ligacao,
                    gabinete: dict | None = None) -> list[dict]:
    """Cada par cargo+nome da lista do Planalto vira {pasta, cargo, nome, pessoa, inicio, inicioFonte, fim?} e a pessoa ganha
    `ligacao["planalto"]`. O início é o da licença do parlamentar, quando houve; senão o dia em que a coleta viu o nome pela primeira
    vez (aproximado: o Planalto não publica datas). Quem está em `ministros_posse.json` (só ministros atuais) leva a data da posse e o
    presidente que o nomeou, com a página da Wikipédia de onde saíram: `inicioFonte = "wikipedia"`, `nomeadoPor`, `inicioUrl`.
    `gabinete` (dados/ministros/gabinete.json, tabela da Wikipédia com posse e saída) traz os ministros que já saíram e que o Planalto
    não lista: entram com `inicioFonte = "wikipedia"`, `inicio`, `fim` e `inicioUrl` da página; a pessoa é a de mesmo nome civil (única) ou
    própria. Quando o Planalto também lista o ex-ministro, vale o par da Wikipédia (com as datas reais)."""
    por_nome = defaultdict(set)
    for pid, p in reg.por_id.items():
        if p["nome"]:
            por_nome[norm_nome(p["nome"])].add(pid)

    def pessoa_de(pasta: str, nome: str, chave: str):
        ids = por_nome.get(chave, set())
        if len(ids) == 1:
            p = reg.por_id[next(iter(ids))]
            licenciado = _inicio_licenca(p, licenciados)
            p["ligacao"]["planalto"] = ["nome", "alta" if licenciado else "média"]
            resumo["planalto"]["nome"] += 1
        else:
            if ids:
                ambiguos.append({"fonte": "planalto", "id": f"{pasta}|{chave}", "nome": nome, "uf": None, "candidatos": sorted(ids)})
            sem_ligacao["planalto"] += 1
            p = reg.obter("planalto", chave)
            licenciado = None
        _preencher(p, nome)
        _guardar_nome(p, nome)
        if pasta not in p["planalto"]:
            p["planalto"].append(pasta)
        chaves[("planalto", pasta, chave)] = p["id"]
        return p, licenciado

    passados = [x for x in (gabinete or {}).get("itens", []) if x.get("pasta") and x.get("saida") and norm_nome(x["nome"])]
    ja_no_gabinete = {(x["pasta"], norm_nome(x["nome"])) for x in passados}
    saida = []
    for situacao in ("atuais", "anteriores"):
        for x in planalto.get(situacao, []):
            pasta = regras_ministerios.pasta_do_cargo(x["cargo"])
            nome = x["nome"].strip()
            chave = norm_nome(nome)
            if not pasta or not chave or (x.get("vistoAte") and (pasta, chave) in ja_no_gabinete):
                continue
            p, licenciado = pessoa_de(pasta, nome, chave)
            posse = None if x.get("vistoAte") else POSSES.get((pasta, nome))
            saida.append({"pasta": pasta, "cargo": x["cargo"], "nome": nome, "pessoa": p["id"],
                          "inicio": posse["posse"] if posse else licenciado or x["vistoDesde"],
                          "inicioFonte": "wikipedia" if posse else "licenca" if licenciado else "planalto",
                          **({"nomeadoPor": posse["nomeadoPor"], "inicioUrl": posse["fonte"]} if posse else {}),
                          **({"fim": x["vistoAte"]} if x.get("vistoAte") else {})})
    for x in passados:
        nome = x["nome"].strip()
        p, _ = pessoa_de(x["pasta"], nome, norm_nome(nome))
        saida.append({"pasta": x["pasta"], "cargo": x["ministerio"], "nome": nome, "pessoa": p["id"], "inicio": x["posse"],
                      "inicioFonte": "wikipedia", "nomeadoPor": "Luiz Inácio Lula da Silva", "inicioUrl": gabinete["fonte"], "fim": x["saida"],
                      **({"interino": True} if x.get("interino") else {})})
    return saida


ORGAO_PRESIDENCIA = "20000"   # órgão superior das pastas sem código próprio em regras_ministerios.ORGAO_SUPERIOR


def ligar_viagens_ministros(viagens: list[dict], ministros: list[dict]) -> dict:
    """{id da viagem: [pessoa, pasta, método, confiança]}: "nome+cargo" (média) ou "manual" (alta). A viagem (dados/viagens_ministros, só cargo de natureza especial) é do
    ministro com o mesmo nome completo quando o órgão superior é o da pasta (o da Presidência, nas pastas dela) e ela começa no período do
    cargo: antes da posse a pessoa podia ser secretário-executivo, com a mesma função. Quando o início do cargo é só o dia em que a coleta
    viu o nome, viagens anteriores ficam de fora. Mais de uma pessoa possível não liga. Quando o Planalto usa um nome diferente do nome
    civil, o civil vem de `MANUAIS["viagens"]`, pela pasta e pelo nome do Planalto."""
    manuais = MANUAIS.get("viagens", {})
    por_nome = defaultdict(list)
    for m in ministros:
        civil = manuais.get(f"{m['pasta']}|{norm_nome(m['nome'])}")
        m = {**m, "ligacao": ["manual", "alta"] if civil else ["nome+cargo", "média"]}
        por_nome[(norm_nome(civil or m["nome"]), regras_ministerios.ORGAO_SUPERIOR.get(m["pasta"], ORGAO_PRESIDENCIA))].append(m)
    saida = {}
    for v in viagens:
        inicio = v.get("inicio") or ""
        cargos = [m for m in por_nome.get((norm_nome(v["nome"]), v.get("orgao")), []) if m["inicio"] <= inicio <= (m.get("fim") or "9999")]
        if len({m["pessoa"] for m in cargos}) == 1:
            m = max(cargos, key=lambda m: m["inicio"])
            saida[v["id"]] = [m["pessoa"], m["pasta"], *m["ligacao"]]
    return saida


def ligar_agendas_ministros(agendas: dict[str, dict], ministros: list[dict]) -> dict:
    """{id do compromisso: [pessoa, pasta, método, confiança]}: "nome+cargo" (média) ou "manual" (alta). O compromisso (dados/agendas_ministros,
    só cargo de ministro) é do ministro com o mesmo nome completo cuja pasta é a do órgão da agenda (`regras_ministerios.pasta_do_orgao`) e
    cujo período no cargo contém a data; quando o início é só o dia em que a coleta viu o nome na lista do Planalto, o cargo da agenda
    (de ministro) já vale desde antes, e só o fim limita. O nome vale igual ao do Planalto ou, quando difere do civil, ao civil que vem de
    `MANUAIS["viagens"]` ou `MANUAIS["agendas"]` (pela pasta e pelo nome do Planalto; ligação "manual"). Mais de uma pessoa possível não liga."""
    manuais = {**MANUAIS.get("viagens", {}), **MANUAIS.get("agendas", {})}
    por_nome = defaultdict(list)
    for m in ministros:
        civil = manuais.get(f"{m['pasta']}|{norm_nome(m['nome'])}")
        por_nome[(norm_nome(m["nome"]), m["pasta"])].append({**m, "ligacao": ["nome+cargo", "média"]})
        if civil:
            por_nome[(norm_nome(civil), m["pasta"])].append({**m, "ligacao": ["manual", "alta"]})
    saida = {}
    for aid, a in agendas.items():
        pasta = regras_ministerios.pasta_do_orgao(a.get("orgao"))
        cargos = [m for m in por_nome.get((norm_nome(a["nome"]), pasta), [])
                  if (m["inicio"] <= a["data"] or m.get("inicioFonte") == "planalto") and a["data"] <= (m.get("fim") or "9999")]
        if len({m["pessoa"] for m in cargos}) == 1:
            m = max(cargos, key=lambda m: m["inicio"])
            saida[aid] = [m["pessoa"], m["pasta"], *m["ligacao"]]
    return saida


def id_ministro_tribunal(sigla: str, m: dict) -> str:
    """Id do ministro de tribunal superior: página dele na Wikipédia ou, sem ela, tribunal|nome (o `nomeWiki`, quando a composição
    vem do site oficial e o nome da Wikipédia é o que deu o id antes). Quem só está no site oficial do STJ usa a matrícula."""
    if m.get("matricula") and not m.get("wiki") and not m.get("nomeWiki"):
        return gerar_id("mtr", "stj", m["matricula"])
    return gerar_id("mtr", "wikipedia", m.get("wiki") or f"{sigla}|{normalizar.sem_acento(m.get('nomeWiki') or m['nome']).lower()}")


_PARTICULAS_NOME = {"de", "da", "do", "das", "dos", "e"}


def _palavras_nome(nome: str) -> frozenset:
    return frozenset(p for p in norm_nome(nome).split() if p not in _PARTICULAS_NOME)


def casar_ministros_oficiais(sigla: str, oficiais: list[dict], wikipedia: list[dict]) -> dict[int, int]:
    """Liga cada linha da composição oficial à linha da Wikipédia do mesmo ministro: {posição na oficial: posição na Wikipédia}.
    Nome normalizado igual; senão, todas as palavras de um contidas no outro com candidato único dos dois lados; ambíguo não liga.
    Correção manual: `MANUAIS["tribunais"]["SIGLA|nome oficial normalizado"]` = nome na Wikipédia."""
    manuais = MANUAIS.get("tribunais", {})
    wnomes = [norm_nome(w["nome"]) for w in wikipedia]
    wpal = [_palavras_nome(w["nome"]) for w in wikipedia]
    ligados: dict[int, int] = {}
    for i, o in enumerate(oficiais):
        chave = norm_nome(o["nome"])
        alvo = manuais.get(f"{sigla}|{chave}")
        candidatos = [j for j, n in enumerate(wnomes) if n == norm_nome(alvo)] if alvo else [j for j, n in enumerate(wnomes) if n == chave]
        if not candidatos:
            pal = _palavras_nome(o["nome"])
            candidatos = [j for j, p in enumerate(wpal) if pal and p and (pal <= p or p <= pal)]
        if len(candidatos) == 1:
            ligados[i] = candidatos[0]
    donos = defaultdict(list)
    for i, j in ligados.items():
        donos[j].append(i)
    return {i: j for i, j in ligados.items() if len(donos[j]) == 1}


def ligar_tribunais(tribunais: dict, reg: "_Registro", ambiguos: list, resumo, sem_ligacao) -> dict:
    """Liga cada ministro dos tribunais superiores (dados/tribunais/) à pessoa do núcleo de mesmo nome civil (`ligacao["tribunal"]` =
    nome, média): só quando é uma única pessoa (ex-parlamentares no TCU e no STF). Sem par, não cria pessoa. {id do ministro: pessoa}."""
    por_nome = defaultdict(set)
    for pid, p in reg.por_id.items():
        if p["nome"] and (p["camara"] or p["senado"]):   # candidato sem mandato federal é homônimo provável de juiz
            por_nome[norm_nome(p["nome"])].add(pid)
    saida = {}
    for sigla, t in tribunais.items():
        for m in t.get("atuais", []):
            chave = norm_nome(m["nome"])
            ids = por_nome.get(chave, set())
            mid = id_ministro_tribunal(sigla, m)
            if len(ids) == 1:
                pid = next(iter(ids))
                reg.por_id[pid]["ligacao"]["tribunal"] = ["nome", "média"]
                resumo["tribunal"]["nome"] += 1
                saida[mid] = pid
            else:
                if ids:
                    ambiguos.append({"fonte": "tribunal", "id": f"{sigla}|{chave}", "nome": m["nome"], "uf": None, "candidatos": sorted(ids)})
                sem_ligacao["tribunal"] += 1
    return saida


def ligar_aposentados(aposentados: dict, reg: "_Registro", ambiguos: list, resumo, sem_ligacao) -> list[dict]:
    """Cada ex-senador aposentado da lista do Senado (só tem o nome) é ligado à pessoa do núcleo de mesmo nome que já foi candidata a
    senador ou senadora; nome repetido não liga. Devolve [{pessoa, nome, tipo, inicio, valor}] só dos ligados."""
    por_nome = defaultdict(set)
    for pid, p in reg.por_id.items():
        if p["nome"] and (p["senado"] or any(t[2] in SENADORES for t in p["tse"])):
            por_nome[norm_nome(p["nome"])].add(pid)
    saida = []
    for x in aposentados.get("itens", []):
        chave = norm_nome(x["nome"])
        ids = por_nome.get(chave, set())
        if len(ids) == 1:
            p = reg.por_id[next(iter(ids))]
            p["ligacao"]["aposentadoria"] = ["nome+cargo", "média"]
            resumo["aposentadoria"]["nome+cargo"] += 1
            saida.append({"pessoa": p["id"], "nome": x["nome"], "tipo": x["tipo"], "inicio": x.get("inicio"), "valor": x.get("valor")})
        else:
            if ids:
                ambiguos.append({"fonte": "aposentadoria", "id": chave, "nome": x["nome"], "uf": None, "candidatos": sorted(ids)})
            sem_ligacao["aposentadoria"] += 1
    return saida


EMENDAS_COLETIVAS = ("de bancada", "de comissao", "de relator")   # tipo da emenda no Portal da Transparência
EXERCICIO_ATUAL = 2022   # eleição da legislatura de quem está na lista da Câmara ou do Senado
LEGISLATURA_ATUAL = 57   # a eleita em EXERCICIO_ATUAL


def _federal(p: dict, uf: str | None, eleicao: int, cargo_eleito: str | None = "DEPUTADO FEDERAL") -> None:
    """Anota a UF do vínculo federal e, se houve mandato (`cargo_eleito`), os anos de emenda dele: a emenda de um ano é feita no anterior,
    então a primeira é a do segundo ano depois da eleição, e a última a do ano seguinte ao fim da legislatura (do segundo, no Senado)."""
    if uf:
        p["ufsFederais"].add(uf)
    if cargo_eleito:
        p["anosEmenda"].append((eleicao + 2, eleicao + (9 if cargo_eleito in SENADORES else 5)))


def _mandato_cobre(p: dict, itens: list[dict]) -> bool:
    return any(ini <= (x.get("ano") or 0) <= fim for x in itens for ini, fim in p["anosEmenda"])


def _destinos(itens: list[dict]) -> set:
    """UFs de destino das emendas; "Nacional" e "MÚLTIPLO" não têm."""
    return {destino(x.get("local"))[1] for x in itens} - {None}


def _autor_provado(p: dict, itens: list[dict]) -> bool:
    """Desempate de nome repetido: mandato federal em algum ano das emendas e, havendo destino com UF, algum numa UF da pessoa."""
    destinos = _destinos(itens)
    return _mandato_cobre(p, itens) and (not destinos or bool(destinos & p["ufsFederais"]))


def _pode_ser_autor(p: dict, itens: list[dict]) -> bool:
    """Falso só quando nada prova mandato em ano algum das emendas, elas têm destino em município ou estado e nenhum é de UF da pessoa:
    é um homônimo de quem fez a emenda e não está nos dados coletados."""
    if _mandato_cobre(p, itens):
        return True
    destinos = _destinos(itens)
    return not destinos or bool(destinos & p["ufsFederais"])


CASAS_LEGISLATURAS = {"camara": "camaraLegislaturas", "senado": "senadoLegislaturas"}   # casa -> fonte


def _chave_civil(nome: str | None) -> str:
    """Nome sem pontuação nem espaço: "D'Angelo" e "D Angelo" são o mesmo na comparação com as listas por legislatura."""
    return re.sub(r"[^a-z0-9]", "", norm_nome(nome))


def _parlamentar_federal(p: dict) -> bool:
    return bool(p["camara"] or p["senado"] or p["legislaturas"] or any(t[2] in FEDERAIS | SENADORES for t in p["tse"]))


def ligar_legislaturas(listas: dict, reg: "_Registro", ambiguos: list, resumo, sem_ligacao) -> list:
    """`listas`: dados/legislaturas.json, quem exerceu mandato na Câmara e no Senado desde 2015. Dá à pessoa os nomes parlamentares, as UFs
    e os anos de emenda de cada legislatura (`fontes.camaraLegislaturas` e `fontes.senadoLegislaturas`; `fontes.camara` e `fontes.senado`
    continuam sendo só de quem está no cargo). A pessoa é a do mesmo id na Casa, a de nome civil e nascimento iguais (alta) ou a única de
    nome civil igual com vínculo federal na UF e sem nascimento diferente (média). Sem ninguém com o nome civil, e sem parlamentar ou
    candidato federal com um dos nomes parlamentares, cria a pessoa. As criadas são provisórias: `descartar_sem_emendas` apaga as que não
    são autoras. Devolve os ids das criadas."""
    por_civil = defaultdict(set)
    federais = set()   # nomes de quem já era parlamentar ou candidato federal antes das listas
    for pid, p in reg.por_id.items():
        nomes = [n for n in (p["nome"], *p["nomes"]) if n]
        for n in nomes:
            por_civil[_chave_civil(n)].add(pid)
        if _parlamentar_federal(p):
            federais.update(_chave_civil(n) for n in nomes)
    criadas = []
    por_data = defaultdict(set)
    for pid, p in reg.por_id.items():
        if p["nascimento"]:
            por_data[p["nascimento"]].add(pid)
    for casa, fonte in CASAS_LEGISLATURAS.items():
        proprios = {str(p[casa]): pid for pid, p in reg.por_id.items() if p[casa]}
        for x in listas.get(casa, []):
            civil, nasc, ufs = x.get("nomeCivil"), x.get("nascimento") or None, {uf for uf, _ in x["vinculos"]}
            if not civil:
                continue
            ids = por_civil.get(_chave_civil(civil), set())
            pid, como = proprios.get(x["id"]), None
            if not pid:
                mesma_data = {i for i in ids if nasc and reg.por_id[i]["nascimento"] == nasc}
                na_uf = {i for i in ids if reg.por_id[i]["ufsFederais"] & ufs
                         and not (nasc and reg.por_id[i]["nascimento"] not in (None, nasc))}
                parecidos = {i for i in por_data.get(nasc, ()) if reg.por_id[i]["ufsFederais"] & ufs
                             and nomes_parecidos(civil, reg.por_id[i]["nome"])} if nasc else set()
                if len(mesma_data) == 1:
                    pid, como = next(iter(mesma_data)), ["nome+nascimento", "alta"]
                elif len(na_uf) == 1:
                    pid, como = next(iter(na_uf)), ["nome+uf", "média"]
                elif len(parecidos) == 1:
                    pid, como = next(iter(parecidos)), [PARECIDO, "média"]
            if pid:
                p = reg.por_id[pid]
            elif not ids and not federais & {_chave_civil(n) for n in (civil, *x["nomes"])}:
                p = reg.obter("nn", f"{norm_nome(civil)}|{nasc}") if nasc else reg.obter(fonte, x["id"])
                criadas.append(p["id"])
                if nasc:
                    por_data[nasc].add(p["id"])
                _preencher(p, civil, nasc)
                por_civil[_chave_civil(civil)].add(p["id"])
            else:
                if len(ids) > 1:
                    ambiguos.append({"fonte": fonte, "id": x["id"], "nome": civil, "uf": None, "candidatos": sorted(ids)})
                sem_ligacao[fonte] += 1
                continue
            if como:
                p["ligacao"][fonte] = como
                resumo[fonte][como[0]] += 1
            p["legislaturas"].setdefault(fonte, x["id"])   # registro repetido na fonte: vale o de menor id (a lista vem em ordem)
            for nome in (civil, *x["nomes"]):
                _guardar_nome(p, nome)
            for uf, legislatura in x["vinculos"]:
                _federal(p, uf, EXERCICIO_ATUAL + 4 * (legislatura - LEGISLATURA_ATUAL))
    return criadas


def descartar_sem_emendas(criadas: list, reg: "_Registro", ambiguos: list) -> None:
    """Apaga a pessoa criada por `ligar_legislaturas` que não ficou com emenda nem é candidata de um nome ambíguo."""
    citadas = {pid for a in ambiguos for pid in a["candidatos"]}
    for pid in criadas:
        if "emendas" not in reg.por_id[pid]["ligacao"] and pid not in citadas:
            del reg.por_id[pid]
            del reg.ancoras[pid]


def ligar_emendas(emendas: list[dict], reg: "_Registro", ambiguos: list, resumo, sem_ligacao) -> list[dict]:
    """`emendas`: itens de dados/emendas/<ano>.json. O autor (nome parlamentar ou civil, como o Portal da Transparência publica) é ligado à
    pessoa do núcleo que já foi parlamentar federal (Câmara, Senado ou candidata a deputado federal ou senador) e tem esse nome; nome de mais de
    uma pessoa só liga quando `_autor_provado` vale para uma só delas. A decisão é por nome e código do autor, e `_pode_ser_autor` recusa o homônimo. Autor coletivo (emenda de bancada, de comissão ou de relator) não tem pessoa e conta à parte, em
    `semLigacao["emendas_coletivas"]`; `semLigacao["emendas"]` fica com os autores individuais (os de nome repetido também vão para `ambiguos`).
    Só `nome+cargo`, confiança média. Devolve os itens ligados, com `pessoa`."""
    por_nome = defaultdict(set)
    for pid, p in reg.por_id.items():
        if _parlamentar_federal(p):
            for n in (norm_nome(p["nome"]), *p["nomes"]):
                if n:
                    por_nome[n].add(pid)
    grupos = defaultdict(list)   # (nome, código do autor no código da emenda) -> itens individuais: um nome pode ter dois autores
    coletivos = set()
    individuais = []
    for x in emendas:
        nome = norm_nome(x["autor"])
        if any(t in sem_acento(x.get("tipo")).lower() for t in EMENDAS_COLETIVAS):
            if nome not in coletivos:
                coletivos.add(nome)
                sem_ligacao["emendas_coletivas"] += 1
            continue
        chave = (nome, str(x.get("codigo") or "")[4:8])
        grupos[chave].append(x)
        individuais.append((chave, x))
    resultado = {}   # grupo -> id da pessoa
    vistos = {}      # nome -> algum grupo dele ligou, para contar cada autor uma vez
    repetidos = set()
    for chave, itens in grupos.items():
        nome = chave[0]
        ids = por_nome.get(nome, set())
        vistos.setdefault(nome, False)
        if len(ids) > 1:
            provados = {i for i in ids if _autor_provado(reg.por_id[i], itens)}
            if len(provados) == 1:
                ids = provados
            elif nome not in repetidos:
                repetidos.add(nome)
                ambiguos.append({"fonte": "emendas", "id": nome, "nome": itens[0]["autor"], "uf": None, "candidatos": sorted(ids)})
        if len(ids) == 1 and _pode_ser_autor(reg.por_id[next(iter(ids))], itens):
            resultado[chave] = next(iter(ids))
            reg.por_id[resultado[chave]]["ligacao"].setdefault("emendas", ["nome+cargo", "média"])
            vistos[nome] = True
    for ligou in vistos.values():
        if ligou:
            resumo["emendas"]["nome+cargo"] += 1
        else:
            sem_ligacao["emendas"] += 1
    return [{"pessoa": resultado[chave], **x} for chave, x in individuais if chave in resultado]


def ligar_inabilitados(inabilitados: dict, reg: "_Registro", indice: "_IndiceTse", ambiguos: list, resumo, sem_ligacao) -> list[dict]:
    """Cada inabilitado do TCU (nome e UF do caso, sem CPF no TSE para conferir) é ligado à pessoa do núcleo que tem candidatura com o
    mesmo nome completo na mesma UF; nome repetido na UF não liga. Só `nome+uf`, confiança média: homônimo de outra cidade ainda passa,
    por isso o site mostra o processo. Devolve [{pessoa, nome, processo, deliberacao, acordao, transito, fim, uf, municipio}] só dos ligados."""
    saida = []
    for x in inabilitados.get("itens", []):
        ids = indice.civil.get((norm_nome(x["nome"]), x.get("uf")), set()) if x.get("uf") else set()
        if len(ids) == 1:
            pid = next(iter(ids))
            reg.por_id[pid]["ligacao"].setdefault("inabilitados", ["nome+uf", "média"])
            resumo["inabilitados"]["nome+uf"] += 1
            saida.append({"pessoa": pid, **x})
        else:
            if ids:
                ambiguos.append({"fonte": "inabilitados", "id": x["processo"], "nome": x["nome"], "uf": x.get("uf"), "candidatos": sorted(ids)})
            sem_ligacao["inabilitados"] += 1
    return saida


def _nome_na_ementa(nome: str, ementa: str) -> bool:
    """Os dois primeiros nomes ("José Múcio"), ou um deles e o último ("Mauro Vieira" para Mauro Luiz Iecker Vieira), aparecem juntos na ementa."""
    partes = [t for t in norm_nome(nome).split() if t not in PARTICULAS]
    while len(partes) > 2 and partes[-1] in SUFIXOS:
        partes.pop()
    if len(partes) < 2:
        return False
    return f"{partes[0]} {partes[1]}" in ementa or any(f"{a} {partes[-1]}" in ementa for a in partes[:2] if a != partes[-1])


def ligar_requerimentos(itens: dict, ministros: list[dict]) -> dict:
    """`itens`: {id: {ementa, dataApresentacao, pastas}} (pastas de `regras_ministerios.pastas_do_texto`). Devolve {id: [pessoa, método, confiança]}
    só para os que tiveram ministro; sem ele o requerimento fica com a pasta e sem pessoa."""
    por_pasta = defaultdict(list)
    for m in ministros:
        por_pasta[m["pasta"]].append(m)
    ligados = {}
    for rid, it in itens.items():
        ementa = norm_nome(it.get("ementa"))
        dia = it.get("dataApresentacao") or ""
        for pasta in it.get("pastas", [])[:1]:
            candidatos = por_pasta.get(pasta, [])
            citado = [m for m in candidatos if _nome_na_ementa(m["nome"], ementa)]
            if len({m["pessoa"] for m in citado}) == 1:
                ligados[rid] = [citado[0]["pessoa"], "nome+pasta", "alta"]
                continue
            no_cargo = [m for m in candidatos if m["inicio"] <= dia and (not m.get("fim") or dia <= m["fim"])]
            if len({m["pessoa"] for m in no_cargo}) == 1:
                ligados[rid] = [no_cargo[0]["pessoa"], "pasta+data", "média" if no_cargo[0]["inicioFonte"] == "licenca" else "baixa"]
    return ligados


def ligar_autoria_senado(autorias, senadores: list[dict]) -> dict:
    """{texto da autoria: [[id do senador, método, confiança], ...]} para "Senador Fulano (PSD/MS), Senadora Fulana (PT/BA)" e
    "Líder do PP Fulana (PP/MS)". Quem não casa com um só senador em exercício não entra na lista do texto."""
    por_nome = defaultdict(set)
    for s in senadores:
        for n in (s.get("nome"), s.get("nomeCivil")):
            if n:
                por_nome[(norm_nome(n), s["uf"])].add(str(s["id"]))
    saida = {}
    for texto in dict.fromkeys(a for a in autorias if isinstance(a, str)):
        achados = []
        for nome, uf in re.findall(r"(?:Senador(?:a)?|Líder d[oa] \S+)\s+(.+?)\s*\([^/()]+/([A-Z]{2})\)", texto):
            ids = por_nome.get((norm_nome(nome), uf), set())
            if len(ids) == 1:
                achados.append([next(iter(ids)), "nome+uf", "média"])
        saida[texto] = achados
    return saida


# ---------------------------------------------------------------- vereadores em exercício (folha do TCE) -> eleito de 2024

FONTES_VEREADORES = {"PE": "vereador_pe", "PB": "vereador_pb"}
FONTE_VEREADOR_SAPL = "vereador_sapl"                        # as outras UFs: SAPL de cada Câmara (coletar_vereadores_sapl.py)
GRAFIAS_MUNICIPIO = {("PE", "sao caetano"): "sao caitano", ("PA", "eldorado do carajas"): "eldorado dos carajas",
                     ("RO", "espigao d oeste"): "espigao do oeste"}   # (UF, nome do TCE) -> nome do TSE, ambos por `norm_municipio`

# Municípios com eleição de vereador em 2024 mas sem resultado no TSE (candidaturas `#NE`, resultado `#NULO`): nossa coleta só guarda
# eleitos e não tem o código. (UF, nome por `norm_municipio`) -> código TSE (SG_UE do `consulta_cand_2024`).
CODIGOS_SEM_RESULTADO = {("PI", "caraubas do piaui"): "12670"}


def _itens_sapl(arquivo: Path) -> list:
    """Vereadores de uma UF no SAPL, no formato da folha do TCE: `unidade` = URL da Câmara (a fonte), `matricula` = id no SAPL, `urna` =
    nome parlamentar, `cpf` = id no SAPL (o SAPL não traz CPF; o id separa homônimos e une afastamentos da mesma pessoa). Câmara com erro
    e sem itens, ou sem vereadores, não entra: o município fica como estava."""
    itens = []
    for url, c in sorted(((ler(arquivo, {}) or {}).get("camaras") or {}).items()):
        for it in c.get("itens") or []:
            if it.get("nome") and it.get("municipio"):
                itens.append({"municipio": it["municipio"], "unidade": url, "matricula": str(it["idParlamentar"]), "nome": it["nome"],
                              "urna": it.get("nomeParlamentar"), "cpf": f"sapl{it['idParlamentar']}", "ingresso": it.get("ingresso"),
                              "afastamento": it.get("afastamento")})
    return itens


def itens_vereadores(bruto: Path) -> list:
    """[(UF, fonte, vereadores)] lidos de dados/municipais/: folha do TCE em PE (coletar_vereadores.py) e PB (junta os anos e deriva o
    afastamento); nas demais UFs, o SAPL das Câmaras."""
    from coleta.municipal.vereadores.tce import mandatos_pb   # aqui dentro: evita ciclo de importação com a coleta

    pe = (ler(bruto / "municipais" / "PE" / "vereadores.json", {}) or {}).get("itens", [])
    anos = [(ler(a, {}) or {}).get("itens", []) for a in sorted((bruto / "municipais" / "PB").glob("vereadores_*.json"))]
    saida = [("PE", "vereador_pe", pe), ("PB", "vereador_pb", mandatos_pb(anos) if anos else [])]
    for arq in sorted((bruto / "municipais").glob("[A-Z][A-Z]/vereadores_sapl.json")):
        if arq.parent.name not in FONTES_VEREADORES:
            saida.append((arq.parent.name, FONTE_VEREADOR_SAPL, _itens_sapl(arq)))
    return saida


def _eleitos_parecidos(nome: str, eleitos: list) -> list:
    """Eleitos (id, civil, urna) cujo nome civil é quase igual a `nome` (já normalizado: similaridade >= 0,85) ou tem as palavras de um nome
    dentro do outro (o menor com ao menos 2 palavras)."""
    palavras = set(nome.split())
    achados = []
    for e in eleitos:
        outras = set(e[1].split())
        menor = min(palavras, outras, key=len)
        if difflib.SequenceMatcher(None, nome, e[1]).ratio() >= 0.85 or (len(menor) >= 2 and (palavras <= outras or outras <= palavras)):
            achados.append(e)
    return achados


def _similares_vereadores(nomes: dict, eleitos: list) -> dict:
    """Do SAPL de um município: {nome normalizado -> id do eleito} só para o nome sem par exato que tem um único eleito parecido, ainda sem
    par exato e que nenhum outro nome sem par também reivindica. Qualquer dúvida deixa o nome de fora."""
    exatos = set()
    for n, grupo in nomes.items():
        chaves = [(1, n)] + ([(2, norm_nome(grupo[0]["urna"]))] if grupo[0].get("urna") else []) + [(2, n)]
        for i, k in chaves:
            exatos |= {e[0] for e in eleitos if e[i] == k}
    livres = [e for e in eleitos if e[0] not in exatos]
    propostas = {}
    for n, grupo in nomes.items():
        sem_par = not any(e[1] == n or e[2] == n or (grupo[0].get("urna") and e[2] == norm_nome(grupo[0]["urna"])) for e in eleitos)
        if sem_par:
            parecidos = _eleitos_parecidos(n, livres)
            if len(parecidos) == 1:
                propostas[n] = parecidos[0][0]
    contagem = Counter(propostas.values())
    return {n: i for n, i in propostas.items() if contagem[i] == 1}


def ligar_vereadores(bruto: Path, reg: "_Registro", eleitos: dict, codigos: dict, chaves: dict, ambiguos: list, resumo, sem_ligacao) -> dict:
    """Liga cada vereador da folha do TCE (PE, PB) ou do SAPL (demais UFs) ao eleito de 2024 do mesmo município pelo nome civil (alta) ou
    de urna (média). `eleitos`: (UF, código TSE do município) -> [(pessoa, nome civil, urna)], já normalizados; `codigos`: (UF,
    `norm_municipio`) -> código TSE.
    O município da fonte vira código por `norm_municipio` e `GRAFIAS_MUNICIPIO`; o que não casa fica em `semCodigo` e não liga.
    Nome que casa com mais de um eleito, ou que a fonte traz com duas pessoas (dois CPFs mascarados no TCE, dois ids no SAPL: homônimos),
    não liga e não gera mandato. Exceção no SAPL: ids diferentes da mesma Câmara com o nome de um único eleito são a mesma pessoa, e o
    mandato cita o menor id entre os ativos. O CPF (no SAPL, o id) só separa homônimos e une mandatos da mesma pessoa. Sem eleito de mesmo nome, é um
    suplente que assumiu: ganha pessoa própria (`gerar_id("pes", "<fonte>", unidade|matrícula|ingresso)`). No SAPL o nome parlamentar
    também casa com o nome de urna do TSE (média). Sem par exato, liga por `similaridade` (baixa) só se um único eleito livre do município
    tem nome quase igual ou contido e nenhum outro nome do SAPL o reivindica (`_similares_vereadores`); na dúvida não liga. Devolve {itens, municipios, semCodigo}: `municipios` são os (UF, código) com lista
    completa (no SAPL, com ao menos tantos vereadores quanto eleitos; instância parcial não marca ninguém como fora de exercício) e `itens`
    cada mandato ligado: {fonte, uf, municipio, chave, pessoa, eleito, ingresso, afastamento}."""
    itens, municipios, sem_codigo = [], set(), defaultdict(set)
    chave_de = lambda it: f"{it['unidade']}|{it['matricula']}|{it['ingresso'] or ''}"
    for uf, fonte, lista in sorted(itens_vereadores(bruto)):
        por_municipio = defaultdict(lambda: defaultdict(list))
        for it in lista:
            nome_m = norm_municipio(it["municipio"])
            codigo = codigos.get((uf, GRAFIAS_MUNICIPIO.get((uf, nome_m), nome_m)))
            if codigo:
                por_municipio[codigo][norm_nome(it["nome"])].append(it)
            else:
                sem_codigo[uf].add(it["municipio"])
        for codigo, nomes in sorted(por_municipio.items()):
            if fonte != FONTE_VEREADOR_SAPL or len({chave_de(it) for g in nomes.values() for it in g}) >= len(eleitos.get((uf, codigo), [])):
                municipios.add((uf, codigo))
            similares = _similares_vereadores(nomes, eleitos.get((uf, codigo), [])) if fonte == FONTE_VEREADOR_SAPL else {}
            for n, grupo in sorted(nomes.items()):
                cpfs = sorted({it["cpf"] for it in grupo if it["cpf"]})
                pessoas = [grupo] if len(cpfs) <= 1 else [[it for it in grupo if it["cpf"] == c] for c in cpfs]
                sem_ligacao[fonte] += len(grupo) - sum(map(len, pessoas))
                cand, metodo, confianca = set(), None, None
                tentativas = [("nome+municipio", "alta", 1, n), ("urna+municipio", "média", 2, n)]
                if fonte == FONTE_VEREADOR_SAPL and grupo[0].get("urna"):
                    tentativas.append(("urna+municipio", "média", 2, norm_nome(grupo[0]["urna"])))
                for metodo, confianca, i, chave_nome in tentativas:
                    cand = {e[0] for e in eleitos.get((uf, codigo), []) if e[i] == chave_nome}
                    if cand:
                        break
                if not cand and n in similares and len(pessoas) == 1:
                    cand, metodo, confianca = {similares[n]}, "similaridade", "baixa"
                # No SAPL, ids diferentes da mesma Câmara com o nome de um único eleito são cadastro repetido da mesma pessoa
                if fonte == FONTE_VEREADOR_SAPL and len(cand) == 1 and len({it["unidade"] for it in grupo}) == 1:
                    pessoas = [grupo]
                if cand and (len(cand) > 1 or len(pessoas) > 1):
                    ambiguos.append({"fonte": fonte, "id": f"{codigo}|{n}", "nome": grupo[0]["nome"], "uf": uf, "candidatos": sorted(cand)})
                    sem_ligacao[fonte] += 1
                    continue
                for g in pessoas:
                    # nucleo_mandatos.construir fica com o último ativo como fonte do mandato: no SAPL o menor id vai por último
                    g = sorted(g, key=(lambda it: (-int(it["matricula"]), it["ingresso"] or "")) if fonte == FONTE_VEREADOR_SAPL else chave_de)
                    if cand:
                        p = reg.por_id[next(iter(cand))]
                        p["ligacao"][fonte] = [metodo, confianca]
                        resumo[fonte][metodo] += 1
                    else:
                        p = reg.obter(fonte, chave_de(g[0]))
                        _preencher(p, g[0]["nome"])
                        _guardar_nome(p, g[0]["nome"])
                        sem_ligacao[fonte] += 1
                    for it in g:
                        chaves[(fonte, chave_de(it))] = p["id"]
                        itens.append({"fonte": fonte, "uf": uf, "municipio": codigo, "chave": chave_de(it), "pessoa": p["id"], "eleito": bool(cand),
                                      "ingresso": it["ingresso"], "afastamento": it.get("afastamento")})
    return {"itens": itens, "municipios": sorted(municipios), "semCodigo": {uf: sorted(v) for uf, v in sorted(sem_codigo.items())}}


def gravar_ligacoes(uf: str | None = None, raiz: Path | None = None, arquivo: Path | None = None) -> None:
    """Junta o que `ligar_nomes` decidiu neste processo ao dados/estaduais/<UF>/ligacoes.json, de cada UF, para o cache do CI não perdê-lo:
    {nomes: {nome: [id, método, confiança]}, ambiguos: {nome: [ids]}, semPar: [nomes]}.
    `uf` grava só a dela; `arquivo` (só com `uf`) troca o caminho, para a base nova."""
    raiz = raiz or Path("dados") / "estaduais"
    for uf, log in sorted((u, _LOG.pop(u)) for u in ([uf] if uf else list(_LOG)) if u in _LOG):
        if not (log["nomes"] or log["ambiguos"] or log["semPar"]):
            continue
        arq = arquivo or raiz / uf / "ligacoes.json"
        antes = ler(arq, {}) or {}
        nomes = {**antes.get("nomes", {}), **log["nomes"]}
        ambiguos = {n: v for n, v in {**antes.get("ambiguos", {}), **log["ambiguos"]}.items() if n not in nomes}
        sem_par = {n for n in [*antes.get("semPar", []), *log["semPar"]] if n not in nomes and n not in ambiguos}
        e_nome = lambda n: any(c.isalpha() for c in n)  # noqa: E731  (número gravado antes como nome sai daqui)
        salvar(arq, {"nomes": {n: v for n, v in nomes.items() if e_nome(n)}, "ambiguos": {n: v for n, v in ambiguos.items() if e_nome(n)},
                     "semPar": sorted(filter(e_nome, sem_par))})


def construir(deputados: dict, bruto: Path) -> dict:
    """Devolve {pessoas, partidos, ligacoes, chaves}. `chaves` liga a fonte à pessoa, em memória:
    ("tse", ano, sequencial), ("camara", id), ("senado", id), ("estadual", uf, id), ("planalto", pasta, nome) e ("vereador_pe"/"vereador_pb", unidade|matrícula|ingresso) -> id da pessoa.
    `ministros` é a lista do Planalto já ligada (ligar_ministros)."""
    reg = _Registro()
    indice = _IndiceTse(reg.por_id)
    chaves = {}
    desconhecidas: set = set()
    federacoes: dict = {}
    seen_partido = Counter()
    resumo = defaultdict(Counter)
    sem_ligacao = Counter()
    ambiguos = []
    eleitos_ver = defaultdict(list)    # (UF, código do município) -> eleitos vereadores de 2024
    codigos_mun = dict(CODIGOS_SEM_RESULTADO)   # (UF, norm_municipio) -> código TSE, dos candidatos de 2024

    def partido(sigla):
        pid = partido_id(sigla, desconhecidas)
        if pid:
            seen_partido[pid] += 1
        return pid

    # --- TSE: uma pessoa por nome civil + nascimento, em todas as eleições; nome ou nascimento que mudou é unido pelo título de
    # eleitor (dados/tse/mesma_pessoa.json, gravado por coletar_tse_titulos.py), com o id do registro mais antigo
    anos = [(int(p.name), p) for p in sorted(p for p in (bruto / "tse").glob("*") if p.is_dir() and p.name.isdigit())]
    registros_tse = [(ano, e) for ano, pasta in anos for arq in sorted(pasta.glob("[A-Z][A-Z].json")) for e in ler(arq, [])]
    chave_do_registro = {f"{ano}:{e['sequencial']}": chave_pessoa(ano, e) for ano, e in registros_tse}
    unidas = {}   # chave -> chave que dá o id
    for grupo in (ler(bruto / "tse" / "mesma_pessoa.json", {}) or {}).get("grupos", []):
        achadas = [chave_do_registro[r] for r in grupo if r in chave_do_registro]
        for chave in achadas[1:]:
            unidas[chave] = achadas[0]
    destinos_unidos = set(unidas.values())
    for ano, e in registros_tse:
        nome, nasc = e.get("nome"), e.get("nascimento")
        original = chave_pessoa(ano, e)
        chave = unidas.get(original, original)
        p = reg.obter(*chave)
        if chave in destinos_unidos:   # o nome e o nascimento mostrados são os da eleição mais recente
            p["nome"], p["nascimento"] = (nome or "").strip() or p["nome"], nasc or p["nascimento"]
            _guardar_nome(p, nome)
            if "tse" not in p["ligacao"] and original != chave:
                p["ligacao"]["tse"] = ["titulo", "alta"]
                resumo["tse"]["titulo"] += 1
        _preencher(p, nome, nasc, e.get("genero"))
        _guardar_nome(p, e.get("urna"))
        par = partido(e.get("partido"))
        p["tse"].append([ano, e["sequencial"], e["cargo"], par])
        if e["cargo"] in FEDERAIS | SENADORES:
            _federal(p, e.get("uf"), ano, e["cargo"] if e.get("situacao") == "eleito" else None)
        chaves[("tse", ano, e["sequencial"])] = p["id"]
        indice.adicionar(p["id"], e)
        if nome and nasc:
            indice.por_nome_nasc[(norm_nome(nome), nasc)] = p["id"]
        if ano == 2024 and e["cargo"] == "VEREADOR" and e.get("municipio"):
            codigos_mun[(e["uf"], norm_municipio(e["municipio"]))] = str(e["unidadeEleitoral"])
            if e.get("situacao") == "eleito" and nome:
                eleitos_ver[(e["uf"], str(e["unidadeEleitoral"]))].append((p["id"], norm_nome(nome), norm_nome(e.get("urna"))))
        fed = federacao_de(e.get("federacao"), desconhecidas)
        if fed:
            federacoes.setdefault(fed, 0)
            federacoes[fed] += 1

    def ligar(fonte, ident, uf, civis, urnas, cargos, nome, nascimento=None, ancora_propria=None, sequencial=None):   # ancora_propria: (fonte, id)
        """Acha (ou cria) a pessoa da fonte e anota o método da ligação. Devolve a pessoa."""
        achado = None
        manual = MANUAIS.get(fonte, {}).get(str(ident)) if fonte == "camara" else None   # fontes divergem demais para a regra
        no_tse = manual and indice.por_nome_nasc.get((norm_nome(manual["nome"]), manual["nascimento"]))
        if no_tse:
            achado = (no_tse, "manual", "alta")
        elif nascimento and civis and (norm_nome(civis[0]), nascimento) in indice.por_nome_nasc:
            achado = (indice.por_nome_nasc[(norm_nome(civis[0]), nascimento)], "nome+nascimento", "alta")
        elif sequencial and (uf, str(sequencial)) in indice.sequencial_estadual:
            achado = (indice.sequencial_estadual[(uf, str(sequencial))], "sequencial", "alta")
        else:
            r = indice.achar(civis, urnas, uf, cargos, nascimento)
            if nascimento and civis and (not r or r[0] == "ambiguo" or r[2] == "baixa"):
                parecidos = {i for i, n in indice.por_data.get((uf, nascimento), ()) if nomes_parecidos(civis[0], n)}
                if len(parecidos) == 1:
                    r = (next(iter(parecidos)), PARECIDO, "média")
            if r and r[0] == "ambiguo":
                ambiguos.append({"fonte": fonte, "id": str(ident), "nome": nome, "uf": uf, "candidatos": sorted(r[1])})
            elif r:
                achado = r
        if achado:
            p = reg.por_id[achado[0]]
            p["ligacao"][fonte] = [achado[1], achado[2]]
            resumo[fonte][achado[1]] += 1
            return p
        sem_ligacao[fonte] += 1
        return reg.obter(*ancora_propria)

    # --- Câmara
    for did, d in deputados.items():
        civil, nasc = d.get("nomeCivil"), d.get("nascimento")
        p = ligar("camara", did, d["uf"], [civil] if civil else [], [d.get("nome")], FEDERAIS, d.get("nome"), nasc,
                  ancora_propria=("nn", f"{norm_nome(civil)}|{nasc}") if civil and nasc else ("camara", did))
        _guardar_nome(p, civil)
        _preencher(p, civil or d.get("nome"), nasc)
        _guardar_nome(p, d.get("nome"))
        p["camara"] = d["id"]
        _federal(p, d["uf"], EXERCICIO_ATUAL)
        p["partidoFonte"] = partido(d.get("partido")) or p["partidoFonte"]
        chaves[("camara", str(d["id"]))] = p["id"]

    # --- Senado
    for s in ler(bruto / "senado.json", []) or []:
        civil = s.get("nomeCivil")
        p = ligar("senado", s["id"], s["uf"], [civil] if civil else [], [s.get("nome")], SENADORES, s.get("nome"),
                  ancora_propria=("senado", s["id"]))
        _preencher(p, civil or s.get("nome"), None, s.get("genero") and sem_acento(s["genero"]))
        _guardar_nome(p, s.get("nome"))
        p["senado"] = str(s["id"])
        _federal(p, s["uf"], EXERCICIO_ATUAL)
        p["partidoFonte"] = partido(s.get("partido")) or p["partidoFonte"]
        chaves[("senado", str(s["id"]))] = p["id"]

    # --- Assembleias estaduais
    for pasta in sorted(x for x in (bruto / "estaduais").glob("*") if x.is_dir()):
        uf = pasta.name
        for d in (ler(pasta / "deputados.json", {}) or {}).get("deputados", []):
            civil = d.get("nomeCivil")
            p = ligar("estadual", f"{uf}:{d['id']}", uf, [civil] if civil else [], [d.get("nome")], ESTADUAIS, d.get("nome"),
                      ancora_propria=("estadual", f"{uf}|{d['id']}"), sequencial=d["id"])
            _preencher(p, civil or d.get("nome"))
            _guardar_nome(p, d.get("nome"))
            if [uf, str(d["id"])] not in p["estadual"]:
                p["estadual"].append([uf, str(d["id"])])
            p["partidoFonte"] = partido(d.get("partido")) or p["partidoFonte"]
            chaves[("estadual", uf, str(d["id"]))] = p["id"]

    # --- nomes em registros das Assembleias (dados/estaduais/<UF>/ligacoes.json, gravado pelos coletores)
    registros, resumo_registros = {}, {}
    for pasta in sorted(x for x in (bruto / "estaduais").glob("*") if x.is_dir()):
        tabela = ler(pasta / "ligacoes.json", None)
        if not tabela:
            continue
        uf = pasta.name
        registros[uf] = {"nomes": {n: [*v, chaves.get(("estadual", uf, str(v[0])))] for n, v in tabela.get("nomes", {}).items()},
                         "ambiguos": tabela.get("ambiguos", {}), "semPar": tabela.get("semPar", [])}
        resumo_registros[uf] = dict(Counter(v[1] for v in tabela.get("nomes", {}).values()))

    # --- Ministros de Estado (lista do Planalto): pessoa do núcleo pelo nome civil
    ministros = ligar_ministros(ler(bruto / "ministros" / "planalto.json", {}) or {}, reg,
                                ler(bruto / "ministros" / "licencas.json", {}) or {}, chaves, ambiguos, resumo, sem_ligacao,
                                ler(bruto / "ministros" / "gabinete.json", {}) or None)

    tribunais = ligar_tribunais((ler(bruto / "tribunais" / "tribunais.json", {}) or {}).get("tribunais", {}), reg, ambiguos, resumo, sem_ligacao)

    aposentados = ligar_aposentados(ler(bruto / "senado_aposentados.json", {}) or {}, reg, ambiguos, resumo, sem_ligacao)
    inabilitados = ligar_inabilitados(ler(bruto / "tcu" / "inabilitados.json", {}) or {}, reg, indice, ambiguos, resumo, sem_ligacao)

    criadas = ligar_legislaturas(ler(bruto / "legislaturas.json", {}) or {}, reg, ambiguos, resumo, sem_ligacao)
    emendas = ligar_emendas([i for arq in sorted((bruto / "emendas").glob("[0-9]*.json")) for i in (ler(arq, {}) or {}).get("itens", [])],
                            reg, ambiguos, resumo, sem_ligacao)
    descartar_sem_emendas(criadas, reg, ambiguos)

    vereadores = ligar_vereadores(bruto, reg, eleitos_ver, codigos_mun, chaves, ambiguos, resumo, sem_ligacao)

    pessoas = []
    for pid in sorted(reg.por_id):
        p = reg.por_id[pid]
        tse = sorted(p["tse"], key=lambda t: (t[0], str(t[1])))
        fontes = {k: v for k, v in (("tse", tse), ("camara", p["camara"]), ("senado", p["senado"]), ("estadual", p["estadual"]), ("planalto", p["planalto"]),
                                   *sorted(p["legislaturas"].items())) if v}
        nomes = [v for k, v in p["nomes"].items() if k != norm_nome(p["nome"])]
        atual = p["partidoFonte"] or (tse[-1][3] if tse else None)
        pessoas.append({k: v for k, v in {
            "id": pid, "nome": p["nome"], "nascimento": p["nascimento"], "genero": p["genero"], "nomes": nomes,
            "partido": atual, "fontes": fontes, "ligacao": p["ligacao"]}.items() if v})

    pessoas.append({"id": SEM_NOME_PESSOA, "nome": "Sem Nome", "semNome": True})

    usadas = {pid for pid in seen_partido}
    linhas = []
    for chave, (sigla, nome, numero, outras, suc) in PARTIDOS.items():
        linhas.append({"id": "par_" + chave.lower(), "sigla": sigla, "nome": nome, "numero": numero,
                       "outrasSiglas": list(outras), **({"sucessor": "par_" + suc.lower(), "atual": "par_" + _atual(chave).lower()} if suc else {})})
    for pid in sorted(usadas - {x["id"] for x in linhas}):
        linhas.append({"id": pid, "sigla": pid[4:].upper(), "conhecido": False})
    nomes_partido = {x["id"]: x["sigla"] for x in linhas}
    fed_saida = [{"id": federacao_id(membros), "nome": "/".join(nomes_partido.get(m, m) for m in membros),
                  "membros": list(membros), "eleitos": n}
                 for membros, n in sorted(federacoes.items())]

    return {
        "pessoas": pessoas,
        "partidos": {"partidos": linhas, "federacoes": fed_saida},
        "ligacoes": {"resumo": {f: dict(c) for f, c in resumo.items()}, "semLigacao": dict(sem_ligacao),
                     "ambiguos": ambiguos, "partidosDesconhecidos": sorted(desconhecidas),
                     "registros": registros, "resumoRegistros": resumo_registros, "municipiosSemCodigo": vereadores["semCodigo"]},
        "chaves": chaves,
        "ministros": ministros,
        "vereadores": vereadores,
        "tribunais": tribunais,
        "aposentados": aposentados,
        "inabilitados": inabilitados,
        "emendas": emendas,
    }


def salvar_nucleo(nucleo: dict, saida: Path) -> None:
    for nome in ("pessoas", "partidos", "ligacoes"):
        salvar(saida / f"{nome}.json", nucleo[nome])
    ligacoes = nucleo["ligacoes"]
    print(f"Pessoas: {len(nucleo['pessoas'])}; ligadas ao TSE: {sum(sum(c.values()) for c in ligacoes['resumo'].values())}, "
          f"sem ligação: {sum(ligacoes['semLigacao'].values())}, ambíguas: {len(ligacoes['ambiguos'])}")


def ligar_registros(registros, campo_nome: str, deputados, uf=None) -> dict[str, tuple[str, str]]:
    """{id_fonte: (método, confiança)} dos `Registro` cujo `campo_nome` (nome em `detalhes` ou atributo) liga a um deputado; só chama `ligar_nomes`."""
    def nome(r):
        return getattr(r, campo_nome, None) or (r.detalhes or {}).get(campo_nome)
    nomes = {r.id_fonte: nome(r) for r in registros if nome(r)}
    ligados = ligar_nomes(sorted(set(nomes.values())), deputados, uf)
    meta = lambda n: tuple(_LOG[uf]["nomes"][n][1:]) if uf and n in _LOG[uf]["nomes"] else ("nome", "média")  # noqa: E731
    return {i: meta(n) for i, n in nomes.items() if n in ligados}
