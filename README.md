<p align="center">
  <img src="docs/logo/logo.svg" alt="Minha Bancada" width="380">
</p>

Site estático com todos os políticos com mandato no Brasil, de vereador a presidente, e os eleitos de 2026. Para deputados federais, mostra também como votam, o que propõem e quanto gastam. Os dados vêm do [TSE](https://dadosabertos.tse.jus.br), da [Câmara](https://dadosabertos.camara.leg.br), do [Senado](https://legis.senado.leg.br/dadosabertos), das Assembleias e de outras fontes oficiais, e são atualizados sozinhos todo dia.

**Site: https://minha-bancada.pages.dev**

**Custo:** o GitHub Actions coleta os dados e o plano gratuito da Cloudflare (Pages e R2) hospeda o site.

## Como funciona

```
fontes oficiais ──> python -m coleta ──> base/  (JSON Lines; branch `dados`, só o robô commita)
                                           │
                    python -m gerar  <─────┘
                           │
                           └──> site/dados/ ──> Cloudflare (dados no R2, páginas no Pages)
```

O arquivo `.github/workflows/atualizar.yml` roda todo dia de madrugada (cron 07:47 UTC; o GitHub costuma iniciar horas depois): um job por coletor do registro (`fontes/*.yaml`) e um job final que junta a base, gera os eventos do dia (página **Histórico**), o site, a conferência e os feeds RSS, publica na Cloudflare, envia os e-mails e grava a base na branch `dados`.

## Rodar no seu computador

Precisa de Python 3.12 ou mais novo.

```bash
pip install -r requirements-dev.txt
git clone --branch dados --depth 1 <url do repositório> base   # a base coletada; ou colete só o que precisa
python -m coleta camara-deputados                             # uma chave de fontes/
python -m gerar --base base --saida site/dados
python -m http.server 8000 -d site                            # abra http://localhost:8000
```

Outros comandos: `python -m conferir` (compara base e site), `python -m nucleo.documentar` (documentação das fontes) e `python -m coleta novo-estado <UF> --sistema sapl|ckan|eloweb|suap|pncp|html` (Assembleia nova).

### Testes

Os testes não acessam a internet: as respostas das fontes são simuladas com o formato real de cada uma, e verificam a leitura, a normalização e o tratamento de falhas.

```bash
python -m pytest -q                    # coleta, núcleo, geração e conferência
node --test tests/js/*.test.js         # módulos de site/assets/js
npm ci && npx tsc --noEmit -p tsconfig.json   # tipos do front
node --test tests/e2e/fumaca.test.js   # abre cada página no Chromium sobre dados mínimos (precisa de `npm i --no-save playwright`)
```

### Contrato das APIs externas

`tests/fixtures/contratos/` guarda respostas **reais** (reduzidas) das fontes, e os testes rodam os coletores contra elas. O workflow `Contrato das APIs externas` (`.github/workflows/contratos.yml`) roda toda segunda-feira, consulta as APIs de novo e compara com as amostras: se sumir ou mudar de tipo um campo que o código usa, a execução falha e abre uma issue. Campos novos, respostas vazias e fontes fora do ar viram só avisos no resumo da execução.

```bash
python scripts/contrato_apis.py --verificar            # confere agora (usa a internet)
python scripts/contrato_apis.py --gravar [nome ...]    # regrava as amostras depois de ajustar um coletor
python scripts/contrato_apis.py --listar
```

## Estrutura

| Caminho | O que é |
|---|---|
| `coleta/` | Um pacote por coletor, a classe base (rede, ritmo, prazo, incremental) e os adaptadores por sistema (SAPL, PNCP, CKAN, eloweb, SUAP, Scriptcase). |
| `nucleo/` | Esquemas dos dados, armazém em JSON Lines, ids estáveis, identidades (a única ligação de nomes), normalização, categorias de despesa e documentação. |
| `gerar/` | Monta os JSON enxutos que o site lê, em fatias. Não acessa a internet. |
| `conferir/` | Compara a base com o site: dado perdido ou inventado, id inexistente ou repetido, ligação que mudou. |
| `acompanhar/` | Eventos do dia (Histórico), feeds RSS, resumo por e-mail e avisos aos assinantes (`assinaturas/LEIAME.md`). |
| `fontes/` | Registro das fontes: um YAML por coletor. Gera `ENDPOINTS.md` e `DADOS_POR_ESTADO.md`. |
| `site/` | O site: HTML, CSS e módulos ES em `assets/js/` (entrada `assets/app.js`), sem framework nem etapa de build. |
| `functions/`, `infra/` | Funções e publicação na Cloudflare; saída no Brasil para as fontes que bloqueiam IP de fora. |
| `scripts/`, `dados/` | Pipeline antigo, mantido até ser removido. |
| `CHANGELOG.md` | Mudanças de comportamento. As entradas anteriores à reconstrução estão em `docs/historico_changelog.md`. |

As regras de desenvolvimento e o fluxo de branches estão em `CLAUDE.md`.

## Endpoints desativados

Histórico de endpoints que o projeto usava e que saíram do ar (o Senado marcou a desativação completa de todos em 2026-02-01,
embora alguns ainda respondessem em outubro de 2026). Já não são usados no código.

| Endpoint | Para que servia aqui | Desativado | Substituto adotado | Migração |
|---|---|---|---|---|
| `legis.senado.leg.br/dadosabertos/plenario/votacao/nominal/{ano}` | Votações nominais do Plenário do Senado | 2026-02-01 (descontinuado em 2025-03-18) | `/votacao?dataInicio=&dataFim=` | 2026-10-21 |
| `legis.senado.leg.br/dadosabertos/senador/{codigo}/autorias` | Matérias de autoria de cada senador | 2026-02-01 (descontinuado em 2025-03-18) | `/processo?codigoParlamentarAutor=` | 2026-10-21 |
| `legis.senado.leg.br/dadosabertos/materia/{codigo}` | Situação atual de cada matéria do Senado | 2026-02-01 (descontinuado em 2025-03-18) | `/processo` (a situação já vem na lista de autorias) | 2026-10-21 |

Observações da migração: a resposta antiga de `/materia/{codigo}` já não trazia a situação (`DescricaoSituacao`), então a
situação dos projetos do Senado ficou vazia até a migração. O "autor principal" passou a ser o primeiro autor listado no
processo, porque o endpoint novo não tem o indicador antigo. O Senado também publica rótulos de voto que o coletor antigo
classificava mal (por exemplo "Presente – Não registrou voto", que virava voto contra); agora vão para "sem voto registrado"
e os arquivos já salvos são reclassificados a partir do rótulo original.

Para saber se algum endpoint em uso foi marcado como descontinuado, rode `python scripts/contrato_apis.py --verificar`
(o aviso aparece como "endpoint descontinuado").

## Limites gratuitos para acompanhar

- **Cloudflare Pages:** até 20.000 arquivos por publicação; por isso os dados vão para o R2, que tem cota gratuita de armazenamento e de operações.
- **GitHub Actions:** gratuito sem limite em repositório público.
- **Agendamento:** o GitHub pausa tarefas agendadas em repositórios sem atividade por 60 dias. Se a atualização parar, reative na aba Actions.

## Próximos passos possíveis

- Coletores para as Assembleias que faltam (AP e MA) e câmaras municipais que publicam dados abertos.
- Votações nas comissões, além do Plenário.
- Doações e gastos de campanha (TSE).
- Seguir políticos: lista salva no navegador de cada pessoa.
- Busca por tema nas ementas das proposições.

## Aviso

Projeto independente, sem vínculo com a Câmara dos Deputados ou com partidos. Os dados são exibidos como publicados pela fonte oficial, que prevalece em caso de divergência.
