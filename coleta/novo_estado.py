"""Gerador de Assembleia nova: `python -m coleta novo-estado <UF> --sistema sapl|ckan|eloweb|suap|pncp|html [--host h]`.

SAPL é só configuração: acrescenta a fonte em `fontes/estaduais-sapl.yaml`. Nos outros sistemas cria o pacote
`coleta/estaduais/<uf>/` (coletor e `legado.py` vazio), o teste, a amostra e `fontes/estaduais-<uf>.yaml`. O coletor
criado é um esqueleto: quem o escreve troca a leitura, a conversão e a amostra pelas da fonte real. UF que já existe é recusada.
"""

import argparse
import json
from datetime import date
from pathlib import Path
from string import Template

from coleta.base import RAIZ

UFS = "AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split()

SISTEMAS = {
    "sapl": {"tipo": "SAPL", "host": "sapl.al.{uf}.leg.br"},
    "ckan": {
        "tipo": "CKAN", "host": "dados.{uf}.gov.br", "entidade": "despesa", "classe": "Despesa",
        "importar": "from coleta.adaptadores import ckan",
        "constantes": 'DATASET = "TROQUE-o-nome-do-conjunto"',
        "ler": [
            "pacote = ckan.package_show(self, URL, DATASET)",
            'linhas = [linha for r in ckan.recursos(pacote) for linha in ckan.recurso_csv(self, r["url"])]',
            'return [linha for linha in linhas if linha["data"].endswith(str(ano))]',
        ],
        "campos": [
            'id_fonte=str(b["id"])', 'casa=CASA', 'tipo="outro"', 'data=normalizar.data_br_iso(b["data"])',
            'valor=normalizar.valor_br(b["valor"])', 'categoria=b["descricao"]',
        ],
        "amostra": {"id": "{ano}-1", "data": "01/02/{ano}", "valor": "1.234,56", "descricao": "Exemplo"},
    },
    "eloweb": {
        "tipo": "eloweb", "host": "almt.eloweb.net", "entidade": "despesa", "classe": "Despesa",
        "importar": "from coleta.adaptadores import eloweb",
        "constantes": "# o endereço do portal está fixo em coleta/adaptadores/eloweb.py (MT): torne-o parâmetro antes de usar",
        "ler": ["return eloweb.diarias(self, ano)"],
        "campos": [
            'id_fonte=str(b["id"])', 'casa=CASA', 'tipo="diaria"', 'data=normalizar.data_iso(b["data"])',
            'valor=b["valor"]', 'nome=b["nome"]',
        ],
        "amostra": {"id": "{ano}-1", "data": "{ano}-02-01", "valor": 1234.56, "nome": "Exemplo"},
    },
    "suap": {
        "tipo": "SUAP", "host": "suap.camaragyn.go.gov.br", "entidade": "proposicao", "classe": "Proposicao",
        "importar": "from coleta.adaptadores import suap",
        "constantes": "# o endereço da consulta está fixo em coleta/adaptadores/suap.py (Goiânia): torne-o parâmetro antes de usar",
        "ler": ["return suap.todos(self, ano)"],
        "campos": [
            'id_fonte=b["uuid"]', 'casa=CASA', 'ementa=b["assunto"]', 'data=normalizar.data_br_iso(b["criado"])',
            'situacao=b["situacao"]',
        ],
        "amostra": {"uuid": "{ano}-1", "assunto": "Exemplo", "criado": "01/02/{ano}", "situacao": "Em trâmite"},
    },
    "pncp": {
        "tipo": "PNCP", "host": "pncp.gov.br", "entidade": "contrato", "classe": "Contrato",
        "importar": "from coleta.adaptadores import pncp",
        "constantes": 'CNPJ = "00000000000000"   # TROQUE pelo CNPJ da Assembleia (só dígitos)',
        "ler": ['return pncp.registros(self, "contratos", CNPJ, ano)'],
        "campos": [
            'id_fonte=b["numeroControlePNCP"]', 'tipo="contrato"', 'objeto=b["objetoContrato"]', 'valor=b["valorGlobal"]',
            'inicio=normalizar.data_iso(b["dataVigenciaInicio"])',
        ],
        "amostra": {"numeroControlePNCP": "{ano}-1", "objetoContrato": "Exemplo", "valorGlobal": 1234.56,
                    "dataVigenciaInicio": "{ano}-02-01"},
    },
    "html": {
        "tipo": "HTML", "host": "www.al.{uf}.leg.br", "entidade": "proposicao", "classe": "Proposicao",
        "importar": "import re",
        "constantes": 'LINHA = re.compile(r\'<tr data-id="([^"]+)" data-data="([^"]+)"><td>([^<]*)</td>\')   # TROQUE',
        "ler": [
            'pagina = self.get(URL, params={"ano": ano}).text',
            'return [{"id": i, "data": d, "ementa": e} for i, d, e in LINHA.findall(pagina)]',
        ],
        "campos": [
            'id_fonte=b["id"]', 'casa=CASA', 'ementa=b["ementa"]', 'data=normalizar.data_br_iso(b["data"])',
        ],
        "amostra": {"id": "{ano}-1", "data": "01/02/{ano}", "ementa": "Exemplo"},
    },
}

COLETOR = Template('''"""Assembleia Legislativa de $UF (sistema: $SISTEMA).

Esqueleto criado por `python -m coleta novo-estado`. Antes de ligar em `fontes/$CHAVE.yaml` (`frequencia: diaria`):
- troque `ler` e `registros` pelo que a fonte publica e a amostra `$AMOSTRA` por uma resposta real reduzida
  (`self.gravar_amostra` com MB_GRAVAR_AMOSTRAS=1);
- procure filtro ou ordenação por data para não reler o ano inteiro (`self.meses_a_ler`, `self.escalonar`);
- ligue nomes a deputados só por `self.ligar` e grave o rótulo de categoria como a fonte publica;
- meça uma coleta do zero e uma com cache.
"""

$IMPORTAR
from coleta.base import Coletor as Base
from nucleo import normalizar
from nucleo.esquemas import $CLASSE

CHAVE = "$CHAVE"
FONTE_ID = "$FONTE_ID"
CASA = "al$uf"
URL = "https://$HOST/"
ANO_INICIAL = 2023
$CONSTANTES


class Coletor(Base):
    CHAVE = CHAVE
    UF = "$UF"
    CONTRATOS = [{"nome": "$AMOSTRA", "fonte": URL, "buscar": None, "usados": $USADOS}]

    def ler(self, ano: int) -> list[dict]:
        """Resposta da fonte para o ano, sem conversão."""
$LER

    def registros(self, brutos: list[dict], ano: int) -> list[$CLASSE]:
        return [
            $CLASSE(
                fonte_id=FONTE_ID,
                url=URL,
                ano=ano,
$CAMPOS
            )
            for b in brutos
        ]

    def etapas(self):
        anos = range(ANO_INICIAL, self.hoje.year + 1)
        completa = self.completa
        lidos: set[int] = set()

        def ler_ano(ano: int):
            if not self.ano_encerrado($CLASSE.ENTIDADE, ano):
                self.checar_prazo()
                novos = self.registros(self.ler(ano), ano)
                if completa:
                    self.substituir($CLASSE.ENTIDADE, ano, novos)
                else:
                    self.gravar(novos)
            lidos.add(ano)

        def fechar():
            if completa and len(lidos) == len(anos):
                self.marcar_completa()

        return [*((str(a), lambda a=a: ler_ano(a)) for a in anos), ("completa", fechar)]
''')

LEGADO = Template('''"""$UF não tem arquivos no formato antigo."""

from collections.abc import Iterator
from pathlib import Path

ARQUIVOS = []


def migrar(dados: Path) -> Iterator:
    return iter(())


def exportar(base: Path, destino: Path) -> None:
    pass
''')

TESTE = Template('''import json
from datetime import date, timedelta
from pathlib import Path

from coleta.estaduais.$uf import ANO_INICIAL, Coletor
from nucleo import fontes
from nucleo.armazem import Armazem

RAIZ = Path(__file__).resolve().parents[2]
ENTIDADE = "$ENTIDADE"
HOJE = date(2027, 3, 10)
ANOS = list(range(ANO_INICIAL, HOJE.year + 1))
AMOSTRA = json.loads((RAIZ / "tests" / "fixtures" / "contratos" / "$AMOSTRA.json").read_text(encoding="utf-8"))["amostra"]


def item(ano, numero=1):
    texto = json.dumps(AMOSTRA[0], ensure_ascii=False)
    ano_da_amostra = "2026"
    return json.loads(texto.replace(ano_da_amostra + "-1", f"{ano}-{numero}").replace(ano_da_amostra, str(ano)))


def rodar(tmp_path, monkeypatch, hoje, itens=1, **kw):
    pedidos = []

    def ler(self, ano):
        pedidos.append(ano)
        return [item(ano, n) for n in range(1, itens + 1)]

    monkeypatch.setattr(Coletor, "ler", ler)
    coletor = Coletor(base=tmp_path / "base", hoje=hoje, registro=fontes.carregar(RAIZ / "fontes"), **kw)
    coletor.rodar()
    return pedidos, coletor


def quantos(tmp_path, ano):
    return len(list(Armazem(tmp_path / "base").ler("$CHAVE", ENTIDADE, ano)))


def test_incremental_le_so_o_que_pode_ter_mudado_e_junta(tmp_path, monkeypatch):
    pedidos, _ = rodar(tmp_path, monkeypatch, HOJE, itens=2)
    assert pedidos == ANOS
    pedidos, _ = rodar(tmp_path, monkeypatch, HOJE + timedelta(days=1))
    assert pedidos == [HOJE.year - 1, HOJE.year]
    assert quantos(tmp_path, HOJE.year) == 2


def test_completa_vencida_troca_o_ano(tmp_path, monkeypatch):
    rodar(tmp_path, monkeypatch, HOJE, itens=2)
    _, coletor = rodar(tmp_path, monkeypatch, HOJE + timedelta(days=Coletor.RENOVAR_COMPLETA_DIAS))
    assert quantos(tmp_path, HOJE.year) == 1
    assert coletor.estado["completaEm"] == (HOJE + timedelta(days=Coletor.RENOVAR_COMPLETA_DIAS)).isoformat()


def test_prazo_esgotado_termina_limpo(tmp_path, monkeypatch):
    pedidos, coletor = rodar(tmp_path, monkeypatch, HOJE, prazo_min=0)
    assert pedidos == []
    assert coletor.estado["etapas_falhas"] == [str(ANO_INICIAL)]
    assert "completaEm" not in coletor.estado


def test_contrato_da_amostra(tmp_path):
    coletor = Coletor(base=tmp_path, hoje=HOJE, registro=fontes.carregar(RAIZ / "fontes"))
    registros = coletor.registros(AMOSTRA, 2026)
    assert [r.ENTIDADE for r in registros] == [ENTIDADE]
    for campo in Coletor.CONTRATOS[0]["usados"]:
        assert campo.removeprefix("[].") in AMOSTRA[0]
''')


def _bloco_fonte(chave: str, nome: str, host: str, tipo: str, endpoint: str, entidades: str) -> str:
    return (f"- id: {chave}.{nome}\n  nome: {nome}\n  host: {host}\n  tipo: {tipo}\n  endpoints:\n  - {endpoint}\n"
            f"  entidades: [{entidades}]\n  conexoes: 2\n  pausa: 0.0\n  situacao: ativa\n"
            "  detalhe: criado por novo-estado; conferir\n")


def _escrever(caminho: Path, texto: str) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(texto, encoding="utf-8", newline="\n")
    return caminho


def criar(uf: str, sistema: str, raiz: Path = RAIZ, host: str | None = None) -> list[Path]:
    """Cria os arquivos da Assembleia da `uf` em `raiz` e devolve os caminhos escritos."""
    uf = uf.upper()
    if uf not in UFS:
        raise ValueError(f"UF desconhecida: {uf}")
    if sistema not in SISTEMAS:
        raise ValueError(f"sistema desconhecido: {sistema}")
    raiz, minuscula, cfg = Path(raiz), uf.lower(), SISTEMAS[sistema]
    host = host or cfg["host"].format(uf=minuscula)
    chave = f"estaduais-{minuscula}"
    pacote = raiz / "coleta" / "estaduais" / minuscula
    registro = raiz / "fontes" / f"{chave}.yaml"
    sapl = raiz / "fontes" / "estaduais-sapl.yaml"
    texto_sapl = sapl.read_text(encoding="utf-8") if sapl.exists() else ""
    if pacote.exists() or registro.exists() or f"nome: sapl_estadual_{uf}\n" in texto_sapl:
        raise ValueError(f"{uf} já existe")

    if sistema == "sapl":
        if not texto_sapl:
            raise ValueError(f"falta {sapl}")
        bloco = _bloco_fonte("estaduais-sapl", f"sapl_estadual_{uf}", host, cfg["tipo"],
                             f"https://{host}/api/parlamentares/legislatura/?page_size=1", "")
        return [_escrever(sapl, texto_sapl.rstrip("\n") + "\n" + bloco)]

    nome_fonte = f"{minuscula}_{sistema}"
    amostra = f"{minuscula}_exemplo"
    valores = {
        "UF": uf, "uf": minuscula, "SISTEMA": sistema, "CHAVE": chave, "FONTE_ID": f"{chave}.{nome_fonte}", "HOST": host,
        "AMOSTRA": amostra, "CLASSE": cfg["classe"], "ENTIDADE": cfg["entidade"], "IMPORTAR": cfg["importar"],
        "CONSTANTES": cfg["constantes"],
        "USADOS": json.dumps([f"[].{c}" for c in cfg["amostra"]]),
        "LER": "\n".join(f"        {linha}" for linha in cfg["ler"]),
        "CAMPOS": "\n".join(f"                {campo}," for campo in cfg["campos"]),
    }
    exemplo = {k: v.replace("{ano}", "2026") if isinstance(v, str) else v for k, v in cfg["amostra"].items()}
    cabecalho = (f"chave: {chave}\ncoletor: coleta.estaduais.{minuscula}\nuf: {uf}\ngrupo: estaduais\n"
                 "frequencia: evento\nbrasil: false\nprazo_min: 25\nfontes:\n")
    fixture = {"fonte": f"https://{host}/", "capturadoEm": date.today().isoformat(), "amostra": [exemplo]}
    return [
        _escrever(pacote / "__init__.py", COLETOR.substitute(valores)),
        _escrever(pacote / "legado.py", LEGADO.substitute(valores)),
        _escrever(raiz / "tests" / "coleta" / f"test_r_{minuscula}.py", TESTE.substitute(valores)),
        _escrever(raiz / "tests" / "fixtures" / "contratos" / f"{amostra}.json",
                  json.dumps(fixture, ensure_ascii=False, indent=1) + "\n"),
        _escrever(registro, cabecalho + _bloco_fonte(chave, nome_fonte, host, cfg["tipo"], f"https://{host}/", cfg["entidade"])),
    ]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m coleta novo-estado")
    p.add_argument("uf")
    p.add_argument("--sistema", required=True, choices=sorted(SISTEMAS))
    p.add_argument("--host", help="host da fonte, quando não for o padrão do sistema")
    p.add_argument("--raiz", type=Path, default=RAIZ, help="raiz do repositório")
    a = p.parse_args(argv)
    try:
        escritos = criar(a.uf, a.sistema, a.raiz, a.host)
    except ValueError as e:
        p.error(str(e))
    for caminho in escritos:
        print(caminho.relative_to(a.raiz).as_posix())
    print("confira o host, rode `python -m nucleo.documentar` e complete o esqueleto")
    return 0
