import json
from datetime import date
from pathlib import Path

from coleta import contratos
from coleta.estaduais import sc
from coleta.estaduais.sc import comum

HOJE = date(2026, 11, 3)
FIX = Path(contratos.SCRIPTS).parent / "tests" / "fixtures" / "contratos"

DEPUTADOS = [
    {"id": "10", "nome": "Alex Brasil", "nomeCivil": "Alexander Brasil Alves Pereira", "nomeFonte": "Alexander Brasil Alves Pereira", "partido": "PL", "email": None},
    {"id": "11", "nome": "Altair Silva", "nomeCivil": "Altair da Silva", "nomeFonte": "Altair Silva", "partido": None, "email": None},
    {"id": "12", "nome": "Paulinha", "nomeCivil": "Ana Paula da Silva", "nomeFonte": "Paulinha", "partido": None, "email": None},
    {"id": "13", "nome": "Silvio Cardoso Junior", "nomeCivil": "Silvio Cardoso Junior", "nomeFonte": "Silvio Cardoso Junior", "partido": None, "email": None},
    {"id": "14", "nome": "Napoleao Bernardes", "nomeCivil": "Napoleão Bernardes Neto", "nomeFonte": "Napoleao Bernardes Neto", "partido": None, "email": None},
]


def amostra(nome):
    return json.loads((FIX / f"{nome}.json").read_text(encoding="utf-8"))["amostra"]


def coletor(tmp_path, hoje=HOJE, deputados=True):
    c = sc.Coletor(base=tmp_path / "base", hoje=hoje, registro={})
    if deputados:
        c.gravar(comum.parlamentar({**d, "fonte": comum.DEPUTADOS_URL}, n) for n, d in enumerate(DEPUTADOS))
    return c


class Resposta:
    def __init__(self, texto="", conteudo=None):
        self.text = texto
        self.content = conteudo if conteudo is not None else texto.encode("utf-8")


def fingir_get(monkeypatch, c, resposta):
    chamadas = []

    def get(url, params=None, **kw):
        chamadas.append((url, dict(params or {})))
        return Resposta(resposta(url, params or {}))

    monkeypatch.setattr(c, "get", get)
    return chamadas


def cartao_sessao(codigo, data, situacao):
    return (f'<div class="card card-alesc mb-4"><a href="/sessoes-plenarias/{codigo}/presenca">ver</a><h4 class="mb-1">Sessão {codigo}</h4>'
            f'<p>{data} · Ordinária</p><span><i class="bi"></i> {situacao}</span></div></div></div>')


def pagina_presenca(*linhas):
    return "<table>" + "".join(f"<tr><td>{n}</td><td>{s}</td></tr>" for n, s in linhas) + "</table>"


def tabela_deputados(*pares):
    return "<table>" + "".join(f'<tr><td class="fw-semibold">{n}</td><td><a href="/deputados/contracheque/{i}?ano=2026">x</a></td></tr>' for i, n in pares) + "</table>"


def cartao_proposicao(codigo, rotulo, autores, entrada="10/02/2026", situacao="Em tramitação", ementa="Dispõe sobre algo"):
    lis = "".join(f"<li>{a}</li>" for a in autores)
    return (f'<div class="card card-alesc mb-3"><a href="/proposicoes/{codigo}">{rotulo}</a><p class="mb-1 fst-italic" id="e">{ementa}</p>'
            f'<div class="fw-bold col-lg-2">Autoria</div><div class="col-lg-10"><ul>{lis}</ul></div>'
            f'<div class="fw-bold col-lg-2">Entrada</div><div class="col-lg-10">{entrada}</div>'
            f'<div class="fw-bold col-lg-2">Situação atual</div><div class="col-lg-10">{situacao}</div></div>')


def lida(codigo, numero, autores, ano=2026):
    return {"codigo": codigo, "tipo": "PL", "numero": numero, "ano": ano, "dataApresentacao": f"{ano}-02-10", "ementa": "e",
            "situacao": "Em tramitação", "autores": autores}


def opcao(ident, rotulo):
    return f'<option value="{ident}">{rotulo}</option>'


def linha_servidor(nome, vinculo, lotacao, matricula):
    return (f'<tr><td class="fw-semibold">{nome}</td><td>{vinculo}</td><td class="small">{lotacao}</td>'
            f'<td><a href="/servidores/contracheque/{matricula}?ano=2026">x</a></td></tr>')


def cartao_contrato(ident, numero, especie, nome, doc, objeto, valor, modalidade, vigencia, situacao, download=True):
    arquivo = f'<a href="/contratos/download/{ident}">pdf</a>' if download else ""
    return (f'<article class="card card-alesc h-100"><a href="/contratos/{ident}" class="t">Nº {numero}</a>'
            f'<span class="text-uppercase small fw-semibold">{especie}</span>'
            f'<div class="fw-bold">{nome}</div><div class="text-muted small">CNPJ: {doc}</div>'
            f'<span>Objeto</span></div><p class="o">{objeto}</p>'
            f'<div>Valor Original</div><div class="v">{valor}</div>'
            f'<div>Modalidade</div><div>{modalidade}</div>'
            f'<div>Vigência</div><div>{vigencia}</div>'
            f'<span class="badge bg-success">{situacao}</span>{arquivo}</article>')


REGRAS_HTML = ('<section id="gabinetes-parlamentares"><h2>Gabinetes</h2>'
               '<a href="/ato-normativo/legislativo/1">Ato da Mesa 12/2019</a><p class="x fst-italic mb-2">Dispõe sobre as cotas de custeio</p>'
               '<a href="/ato-normativo/legislativo/2">Ato da Mesa 5/2023</a><p class="fst-italic mb-2">Regulamenta a cota do gabinete</p>'
               '<a href="/ato-normativo/legislativo/3">Ato sem relação 8/2024</a><p class="fst-italic mb-2">Dispõe sobre férias</p>'
               '<h5 class="card-title h5" id="outra">Outra</h5>'
               '<a href="/ato-normativo/legislativo/4">Ato 1/2025</a><p class="fst-italic mb-2">cotas de outro grupo</p></section>')
