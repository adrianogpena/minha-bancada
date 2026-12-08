"""Gera a documentação das fontes a partir do registro (fontes/*.yaml) e dos esquemas.

Uso: python -m nucleo.documentar

Escreve ENDPOINTS.md e DADOS_POR_ESTADO.md inteiros e, em DADOS_FALTANTES.md e site/mapa-dados.html,
só o trecho entre os marcadores. tests/nucleo/test_r_documentar.py falha se um arquivo commitado não bater.
"""
import re
from html import escape
from pathlib import Path

from nucleo import esquemas, fontes
from nucleo.esquemas.fontes import Coletor, Fonte

RAIZ = Path(__file__).resolve().parent.parent
INICIO, FIM = "<!-- gerado: inicio -->", "<!-- gerado: fim -->"
UFS = "AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split()

CABECALHO_ENDPOINTS = """# Endpoints usados

Lista de todos os endpoints externos que o projeto consulta. Arquivo gerado por `python -m nucleo.documentar` a partir de `fontes/*.yaml`: não edite à mão.

**Ao criar um endpoint novo, acrescente a fonte em `fontes/<chave>.yaml`** (a URL deve ser concreta e leve) e gere de novo.
Um teste (`tests/test_endpoints_doc.py`) falha se um host usado no código não aparece aqui.

Status (campo `situacao` do registro): ✅ OK (ativa) · ❌ ERRO (instável, fora do ar ou bloqueada).

| Nome | Grupo | URL de teste | Usado em | Status | Verificado em | Detalhe |
|---|---|---|---|---|---|---|
"""

OBSERVACOES = """## Observações sobre os erros

- **senado_transparencia**: o link antigo `www12.senado.leg.br/transparencia/sen/<id>` dava 404; o site passou a usar `www6g.senado.leg.br/transparencia/sen/<id>` (`site/assets/js/senador.js`, `site/assets/js/comum.js`).
- **tse_votacao_secao_2024** e **tse_fotos_2024**: a sonda usa o AC; o DF não tem eleição municipal e dá 404 em 2024 (os arquivos existem para as demais UFs).
- **tse_divulgacandcontas**: responde 403 a clientes automatizados; é só link para o navegador (pode funcionar para pessoas).
- **sapl_*_PB (Assembleia da Paraíba)**: o servidor não responde (timeout de 60 s).
- **Assembleias estaduais bloqueadas ou fora do ar (2026-10-22)**: `www.al.ap.leg.br`, `www.cl.df.gov.br`, `www.al.es.gov.br` e `sistemas.al.ma.leg.br` dão timeout de qualquer ferramenta (sem coletor). `sapl.al.rr.leg.br` responde 403 a clientes automatizados; `albalegis.nopapercloud.com.br` (BA) dá 403 do Cloudflare; `sgpl.consulta.al.ms.gov.br` (MS) pede captcha; `api-transparencia.al.rn.leg.br` (RN) exige token Bearer; `consultas.assembleia.pr.leg.br` (PR) usa reCAPTCHA; `aleselegis.al.se.leg.br` e `www.al.mt.gov.br` não respondem. São só links de fonte ou hosts não coletados.

- **crt.sectigo.com (BA)**: o servidor de dados abertos da BA não envia o certificado intermediário (Sectigo OV R36); `coletar_estadual_ba.py` traz o arquivo `sectigo_ov_r36.pem`, baixado uma vez de `http://crt.sectigo.com/SectigoPublicServerAuthenticationCAOVR36.crt`. Não é consultado a cada coleta.
- Links de fonte: `https://www.cl.df.gov.br/` (Câmara Legislativa do DF).
"""

CABECALHO_ESTADOS = """# Dados por estado

Inventário do que o projeto coleta, estado por estado. Os valores não entram aqui, só qual dado temos e de onde vem. Arquivo gerado por `python -m nucleo.documentar` a partir de `fontes/*.yaml` e `nucleo/esquemas`: não edite à mão. O que falta coletar e os endpoints sem acesso estão em `DADOS_FALTANTES.md`; ideias de funcionalidade, em `FUTURAS_IMPLEMENTACOES.md`. Dados nacionais sem recorte por estado (ministros, tribunais, fornecedores) estão no `README.md` e no `CHANGELOG.md`.

Regra do projeto: todo dado sobre um político tem a fonte ao lado, com link para conferir.
"""

# entidade do registro -> nome no mapa dos dados; as que não estão aqui são controle interno da coleta
ROTULOS = {
    "aposentado": "aposentadorias", "atividade": "atividade parlamentar", "autoria": "autoria de projetos",
    "bloco": "blocos", "blocos_historico": "histórico de blocos", "camara": "Câmaras Municipais",
    "contrato": "contratos", "despesa": "despesas", "eleito": "eleitos", "emenda": "emendas",
    "ficha": "ficha do parlamentar", "legislatura_parlamentar": "legislaturas", "mesma_pessoa": "registros da mesma pessoa",
    "norma": "normas", "orgao_deputado": "órgãos e comissões", "parlamentar": "parlamentares", "presenca": "presença",
    "processo": "processos", "proposicao": "proposições", "recursos_deputado": "recursos do mandato",
    "recursos_senador": "recursos do mandato", "regra_ressarcimento": "regras de ressarcimento", "servidor": "servidores",
    "sessao": "pautas e atas", "tramitacao": "tramitação", "transferencia": "transferências", "votacao": "votações",
    "voto": "votos",
}

# grupo do coletor -> (nome da fonte no mapa, onde aparece)
GRUPOS = {
    "camara": ("Câmara dos Deputados", "Câmara e ficha do deputado"),
    "senado": ("Senado Federal", "Senado e ficha do senador"),
    "estaduais": ("Assembleia Legislativa", "Assembleias e ficha do deputado estadual"),
    "vereadores": ("Câmaras Municipais e Tribunais de Contas", "Ficha do vereador"),
    "prefeituras": ("Prefeituras e Câmaras das capitais", "Ficha do prefeito"),
    "tse": ("Tribunal Superior Eleitoral", "Ficha do político"),
    "siconfi": ("Tesouro Nacional (SICONFI)", "Finanças públicas"),
}


def _celula(texto: str) -> str:
    return " ".join(texto.replace("|", "/").split())


def endpoints(registro: dict[str, Coletor]) -> str:
    linhas = []
    for coletor in registro.values():
        usado = coletor.coletor or "link de fonte (sem coletor)"
        for fonte in coletor.fontes:
            status = "✅ OK" if fonte.situacao == "ativa" else "❌ ERRO"
            for i, url in enumerate(fonte.endpoints or [f"https://{fonte.host}/"], 1):
                nome = fonte.id if i == 1 else f"{fonte.id} ({i})"
                celulas = [nome, coletor.grupo, url, usado, status, "—", _celula(fonte.detalhe) or "—"]
                linhas.append("| " + " | ".join(celulas) + " |")
    return CABECALHO_ENDPOINTS + "\n".join(linhas) + "\n\n" + OBSERVACOES


def _por_uf(registro: dict[str, Coletor]) -> dict[str, list[tuple[Coletor, list[Fonte]]]]:
    """UF -> [(coletor, fontes dele naquela UF)]; no coletor sem UF, a UF vem do fim do nome da fonte."""
    saida: dict[str, list[tuple[Coletor, list[Fonte]]]] = {uf: [] for uf in UFS}
    for coletor in registro.values():
        if coletor.uf:
            saida[coletor.uf].append((coletor, coletor.fontes))
        elif coletor.grupo == "estaduais":
            for uf in UFS:
                da_uf = [f for f in coletor.fontes if f.nome.endswith(f"_{uf}")]
                if da_uf:
                    saida[uf].append((coletor, da_uf))
    return saida


def _campos_dos_esquemas() -> dict[str, list[str]]:
    classes = (getattr(esquemas, nome) for nome in esquemas.__all__)
    return {c.ENTIDADE: list(c.model_fields) for c in classes if "ENTIDADE" in vars(c)}


def dados_por_estado(registro: dict[str, Coletor]) -> str:
    partes = [CABECALHO_ESTADOS]
    usadas: set[str] = set()
    for uf, coletores in _por_uf(registro).items():
        partes.append(f"## {uf}\n")
        if not coletores:
            partes.append("Sem coletor de Assembleia.\n")
        for coletor, da_uf in coletores:
            brasil = " (só responde do Brasil)" if coletor.brasil else ""
            linhas = [f"Coletor `{coletor.coletor}`{brasil}", "", "| Fonte | Host | Situação | Entidades gravadas |", "|---|---|---|---|"]
            for f in da_uf:
                usadas.update(f.entidades)
                linhas.append(f"| {f.nome} | `{f.host}` | {f.situacao} | {', '.join(f.entidades) or '—'} |")
            partes.append("\n".join(linhas) + "\n")
    campos = _campos_dos_esquemas()
    linhas = ["## Campos das entidades", "", "| Entidade | Campos do esquema |", "|---|---|"]
    linhas += [f"| {e} | {', '.join(campos[e])} |" for e in sorted(usadas & campos.keys())]
    partes.append("\n".join(linhas) + "\n")
    return "\n".join(partes)


def faltantes(registro: dict[str, Coletor]) -> str:
    """Seção 1 do DADOS_FALTANTES.md: fontes fora de `ativa` e hosts só do Brasil que não têm coletor."""
    linhas = [
        "Gerado do registro (`fontes/*.yaml`): fontes com situação diferente de ativa e hosts sem coletor que só respondem a IP brasileiro. "
        '"BR" = só responde do Brasil.',
        "",
        "| Fonte | Host | Área | Situação | BR | Detalhe |",
        "|---|---|---|---|---|---|",
    ]
    for coletor in registro.values():
        for f in coletor.fontes:
            if f.situacao != "ativa" or (coletor.brasil and not coletor.coletor):
                area = coletor.uf or coletor.grupo
                br = "sim" if coletor.brasil else "—"
                linhas.append(f"| {f.nome} | `{f.host}` | {area} | {f.situacao} | {br} | {_celula(f.detalhe) or '—'} |")
    return "\n".join(linhas)


def mapa(registro: dict[str, Coletor]) -> str:
    linhas = [
        "  <h2>De cada fonte, o que entra</h2>",
        "  <p>Lista gerada do registro de fontes do projeto. Só aparecem as fontes que já declaram o que gravam.</p>",
        '  <div class="rolagem"><table class="tabela">',
        "    <thead><tr><th>Fonte</th><th>Endereço</th><th>O que entra</th><th>Aparece em</th></tr></thead>",
        "    <tbody>",
    ]
    for coletor in registro.values():
        itens = sorted({ROTULOS[e] for f in coletor.fontes for e in f.entidades if e in ROTULOS})
        if not itens:
            continue
        nome, onde = GRUPOS[coletor.grupo]
        if coletor.uf:
            nome = f"{nome} ({coletor.uf})"
        hosts = sorted({f.host for f in coletor.fontes if f.entidades})
        celulas = [nome, ", ".join(hosts), ", ".join(itens), onde]
        linhas.append("      <tr>" + "".join(f"<td>{escape(c, quote=False)}</td>" for c in celulas) + "</tr>")
    linhas += ["    </tbody>", "  </table></div>"]
    return "\n".join(linhas)


def entre_marcadores(texto: str, novo: str) -> str:
    padrao = re.compile(f"({re.escape(INICIO)}\n).*?({re.escape(FIM)})", re.S)
    saida, n = padrao.subn(lambda m: f"{m[1]}{novo}\n{m[2]}", texto)
    if n != 1:
        raise ValueError(f"esperado um par de marcadores, achados {n}")
    return saida


def gerar(raiz: Path = RAIZ) -> dict[str, str]:
    """{caminho relativo: conteúdo esperado}, sem gravar nada."""
    registro = fontes.carregar(raiz / "fontes")

    def atual(caminho: str) -> str:
        return (raiz / caminho).read_text(encoding="utf-8")

    return {
        "ENDPOINTS.md": endpoints(registro),
        "DADOS_POR_ESTADO.md": dados_por_estado(registro),
        "DADOS_FALTANTES.md": entre_marcadores(atual("DADOS_FALTANTES.md"), faltantes(registro)),
        "site/mapa-dados.html": entre_marcadores(atual("site/mapa-dados.html"), mapa(registro)),
    }


def main() -> None:
    for caminho, texto in gerar().items():
        (RAIZ / caminho).write_text(texto, encoding="utf-8", newline="\n")
        print(f"gerado: {caminho}")


if __name__ == "__main__":
    main()
