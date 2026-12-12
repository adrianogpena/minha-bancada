# Dados e endpoints que faltam

Roteiro do que procurar: fontes que não conseguimos acessar e dados que temos em uns lugares e faltam em outros. Apurado em 2026-11-30 a partir de `ENDPOINTS.md`, `FUTURAS_IMPLEMENTACOES.md`, `CHANGELOG.md`, `TRANSPARENCIA_INTERNACIONAL.md`, `dados/municipais/capitais_sem_dados.md` e dos arquivos que cada coletor grava em `dados/estaduais/<UF>/`.

- O que já existe: `DADOS_POR_ESTADO.md` (inventário) e `CHANGELOG.md`. Ideias de funcionalidade: `FUTURAS_IMPLEMENTACOES.md`. Relatório detalhado por Assembleia (URL, método, campos, esforço): `docs/levantamento_estaduais/<UF>.md`.
- Ao fechar uma lacuna, tire-a daqui no mesmo commit do coletor; endpoint novo vai para `ENDPOINTS.md` e a coleta para o `CHANGELOG.md`.
- Antes de escrever coletor de Assembleia, confira se usa SAPL (`https://sapl.al.<uf>.leg.br/api/parlamentares/legislatura/?page_size=1`); se usar, basta o host em `ASSEMBLEIAS`.
- Para testar hosts de outra rede: workflow manual `.github/workflows/testar-hosts.yml` (Actions, saída nos EUA). De vários países, inclusive o Brasil: API do check-host.net (`check-http` com `node=br1.node.check-host.net`, `br2`, `pt1`, `us1`, `de1`; pede User-Agent de navegador). No navegador: Firefox com a aba Rede, procurando o CSV/JSON/API por trás da página.
- Saída pelo Brasil (runner ou proxy em São Paulo): plano de teste em `docs/plano_saida_brasil.md`.
- URL sem acesso que já tem alternativa em uso sai daqui e vai para `URLS_SEM_ACESSO.md`, no mesmo commit em que a alternativa entra.

## 1. Endpoints sem acesso

<!-- gerado: inicio -->
Gerado do registro (`fontes/*.yaml`): fontes com situação diferente de ativa e hosts sem coletor que só respondem a IP brasileiro. "BR" = só responde do Brasil.

| Fonte | Host | Área | Situação | BR | Detalhe |
|---|---|---|---|---|---|
| camara.rio | `camara.rio` | outros | ativa | sim | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| sistemas.al.ma.leg.br | `sistemas.al.ma.leg.br` | outros | ativa | sim | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| www.al.ap.gov.br | `www.al.ap.gov.br` | outros | ativa | sim | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| www.al.ap.leg.br | `www.al.ap.leg.br` | outros | ativa | sim | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| www.al.ma.leg.br | `www.al.ma.leg.br` | outros | ativa | sim | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| www.camarapoa.rs.gov.br | `www.camarapoa.rs.gov.br` | outros | ativa | sim | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| www.cmbh.mg.gov.br | `www.cmbh.mg.gov.br` | outros | ativa | sim | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| www.in.gov.br | `www.in.gov.br` | outros | ativa | sim | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| ba_dados_emendas | `dados.ba.gov.br` | BA | instavel | sim | SSLError: HTTPSConnectionPool(host='dados.ba.gov.br', port=443): Max retries exceeded with url: /dataset/emend |
| mg_site | `www.almg.gov.br` | MG | instavel | sim | ConnectTimeout: HTTPSConnectionPool(host='www.almg.gov.br', port=443): Max retries exceeded with url: /transparencia |
| mg_dadosabertos | `dadosabertos.almg.gov.br` | MG | instavel | sim | ConnectTimeout: HTTPSConnectionPool(host='dadosabertos.almg.gov.br', port=443): Max retries exceeded with url: /api/ |
| mt_site | `www.al.mt.gov.br` | MT | instavel | sim | ConnectTimeout: HTTPSConnectionPool(host='www.al.mt.gov.br', port=443): Max retries exceeded with url: / (Caused by |
| rr_sapl | `sapl.al.rr.leg.br` | RR | bloqueada | sim | HTTP 403 |
| rs_dados_diarias | `dados.rs.gov.br` | RS | instavel | sim | ReadTimeout: HTTPSConnectionPool(host='dados.rs.gov.br', port=443): Read timed out. (read timeout=60) |
| se_legis | `aleselegis.al.se.leg.br` | SE | instavel | sim | ConnectTimeout: HTTPSConnectionPool(host='aleselegis.al.se.leg.br', port=443): Max retries exceeded with url: /spl/p |
| tse_divulgacandcontas | `divulgacandcontas.tse.jus.br` | outros | bloqueada | — | HTTP 403 |
| ibge_municipios | `servicodados.ibge.gov.br` | outros | instavel | — | ConnectTimeout: HTTPSConnectionPool(host='servicodados.ibge.gov.br', port=443): Max retries exceeded with url: /api/ |
| ibge_malha_estado | `servicodados.ibge.gov.br` | outros | instavel | — | ConnectTimeout: HTTPSConnectionPool(host='servicodados.ibge.gov.br', port=443): Max retries exceeded with url: /api/ |
| ibge_malha_pais | `servicodados.ibge.gov.br` | outros | instavel | — | ConnectTimeout: HTTPSConnectionPool(host='servicodados.ibge.gov.br', port=443): Max retries exceeded with url: /api/ |
| pr_t_presenca_mensal | `transparencia.assembleia.pr.leg.br` | outros | instavel | — | HTTP 404 |
| pr_t_rreo | `transparencia.assembleia.pr.leg.br` | outros | bloqueada | — | HTTP 403 |
| pr_t_gestao_fiscal | `transparencia.assembleia.pr.leg.br` | outros | bloqueada | — | HTTP 403 |
<!-- gerado: fim -->

## 2. Assembleias: dados por tipo e UFs onde faltam

Base: arquivos presentes em `dados/estaduais/<UF>/` em 2026-11-30. SAPL = AC, AL, AM, PB, PI, RO, TO (coletor comum). AP e MA não têm coletor. DF tem (`coletar_estadual_df.py`, desde 2026-12-01: deputados, proposições, verba, gabinete, contratos e licitações).

| Dado (arquivo) | UFs que têm | UFs onde falta | Motivo conhecido onde falta |
|---|---|---|---|
| Deputados da Casa (`deputados`) | 25 UFs com coletor (DF: lista do TSE) | AP, MA | sem coletor; deputados só pelo TSE |
| Proposições (`materias_<ano>`) | SAPL, BA, CE, DF, GO, MG, PE, PR, RJ, RN, SC, SP | AP, ES, MA, MS, MT, PA, RR, RS, SE | ES, RS, SE, MT: site só responde a IP brasileiro (1.1); MS: captcha; PA: pager DevExpress não resolvido; RR: SAPL só do Brasil (1.1); GO só requerimentos com etapa |
| Votações nominais (`votacoes`) | AC, AM, PB, PI, RO, CE, GO, PA, PR (só 2026), RN | AL, AP, BA, DF, ES, MA, MG, MS, MT, PE, RJ, RR, RS, SC, SE, SP, TO | DF: o PLE não foi levantado para votações; AL, TO: o SAPL não registra votos; BA: NoPaper só do Brasil (1.1); MG: não está na API (testar `plenario/reunioes/detalhes`); PE: só com login; SC: só votação simbólica nas sessões amostradas; SP: só PDF por sessão; RJ: não achada em fonte aberta; MS: captcha; ES, RS, SE, MT, RR: só do Brasil (1.1); PR 2023-2025: ZIPs disponíveis, não coletados |
| Presença (`presenca`) | BA (até 18/06/2025), PA, PR, RJ, RN, SC, SP | SAPL, AP, CE, DF, ES, GO, MA, MG, MS, MT, PE, RR, RS, SE | CE: não existe no portal; PE: só com login; MG: não está na API; BA depois de jun/2025: NoPaper só do Brasil (1.1); SAPL: não levantado |
| Verba indenizatória / cota (`verbas`) | BA, CE, DF (2023 em diante), ES (sem fornecedor), GO, MG, MS, PA, PE, RR (de set/2025), SC, SE, SP | SAPL, AP, MA, MT, PR, RJ, RN, RS | PR: reCAPTCHA; RN: token; MT: API vazia; RJ: DOCIGP sem fonte aberta; RS: só do Brasil (1.1); SAPL: não levantado |
| Fornecedor com CNPJ na verba | CE, DF, MG, MS, PE, SP | BA, ES, GO, PA, RR, SC, SE e as UFs sem verba | BA: CNPJ só na página de cada lançamento (~14 mil requisições); SC: favorecido sem CNPJ; ES, GO, PA, RR, SE: a fonte não traz fornecedor |
| Remuneração (`remuneracao`) | CE, GO, MS, MT, PA, PR, SC, SE, SP | SAPL, AP, BA, DF, ES, MA, MG, PE, RJ, RN, RR, RS | BA: só PDF; MG: só subsídio fixo e PDFs agregados; PE: só por cargo; RJ: só PDF; RN: token; RR: sem planilha por deputado; DF: CKAN `tabelas-de-remuneracao` só por cargo, não por pessoa |
| Diárias (`diarias`) | CE, ES, GO, MT, PA, PR, RR, RS, SC | SAPL, AP, BA, DF, MA, MG, MS, PE, RJ, RN, SE, SP | BA: diárias não listam deputado; MS: 2021-2026 sem despesa; RJ: só PDF; SE: 2023-2024 fora, resto em PDF; MG: não aparece na transparência; SP: sem fonte |
| Gabinete / servidores (`gabinete`) | CE, DF, MT, PA, PE, PR, RR, SC, SE | SAPL, AP, BA, ES, GO, MA, MG, MS, RJ, RN, RS, SP | RN: token; SP: parado em 2023; MG: não aparece; RJ: folha só em PDF |
| Emendas ao orçamento (`emendas`) | BA, RJ | todas as outras | CE: só quadro consolidado da LOA; PA: portal do Estado, não coletado; RR: link vazio; SE: Power BI; MT: API vazia; GO: não existe; SP: sem fonte; DF: o CKAN lista emendas em CSV sem coluna de autor |
| Normas e leis com autoria (`normas`, `leis`) | PR, RJ (2023-2024 parcial), RN, SP | demais | PA: só o catálogo de leis 2025-2026, sem autoria; MG: pesquisa de legislação sem autoria; resto não levantado |
| Pautas e atas (`pautas`) | MS, PA, PR (parado em 2026-11-09), RJ, RN, SP | demais | MG: API de plenário traz `uriPauta`/`uriResultado`, não lido |
| Contratos do órgão (`orgao`) | BA, CE, DF, GO, MS, MT, PA, PE, PR, RJ, RN, RR, SC, SE, SP | SAPL, AP, ES, MA, MG, RS | MG: `prestacao_contas/contratos/indexados` (só vigentes) não coletado; ES: só pagamentos no CKAN do Estado. Com CNPJ: CE, GO, MT, PE, RJ, RN, SC, SP e, pelo PNCP, SE e RR; sem CNPJ: BA, PA e PR (fornecedor só pelo nome), MS (só título e link); PA sem valor |
| Licitações (`licitacoes`) | DF, PA, RR | demais | PR: `/api/licitacoes` exige `tipo` |
| Atas de registro de preço | RJ, RR (via PNCP) | demais | BA: fora; MG: HTML com links ao PNCP |
| Regras da verba (`regras_ressarcimento`) | BA, CE, GO, MS, MT, PR, SC, SP | demais | MG: Deliberação da Mesa 2.446/2009 pela API de legislação |
| Projetos do governador (`governo`) | AC, AM, PB, RO, CE, SC | AL, PI, TO (arquivo vazio), AP, BA, DF (não levantado), ES, GO, MA, MG, MS, MT, PA, PE, PR, RJ, RN, RR, RS, SE, SP | depende de a fonte de proposições registrar o Executivo como autor; RJ: a busca é por deputado; não levantado nas outras UFs |
| Trâmites (`movimentos`) das proposições | SAPL, BA, CE, MG, RN, SC | DF, GO, PE, PR, RJ, SP (e as UFs sem proposições) | DF: o PLE só dá a etapa; PR: `tramites` vazio; GO: só requerimentos, rota de tramitação não testada; PE: a API só dá a ementa; RJ e SP: não levantado |
| Etapa padrão da proposição | MG, GO, SC, BA, CE | demais | PE, RJ, RN e SP não publicam situação; SAPL e PR só "em tramitação"/"fora de tramitação" |
| Requerimentos, indicações e moções | GO (requerimentos até 2023), MG (RQC, RQN), PE | BA, CE, RJ, RN, SP e demais | só tipos de projeto entram por decisão; SP tem ~79 mil documentos desde 2023 |
| Partido do deputado pela Assembleia | demais | AC, AL, AM, PB, PI, RO, TO | a lista do SAPL não traz partido (vem do TSE); ler a ficha do SAPL |
| Foto do deputado | demais | MG, ES, MT, RS (fonte sem URL ou só do Brasil); MS, RJ, SC (não existe na fonte lida) | MG: `www.almg.gov.br/a-assembleia/deputados/legislatura-atual/fotos/{id}.jpg`; o site usa a foto do TSE |
| E-mail do deputado | demais | ES, MS, RJ (TSE), RN, SE | RN: só na página `www.al.rn.leg.br/deputado/<id>/<slug>`; ES: site só do Brasil |
| Suplentes em exercício | quem tem lista própria da Casa | ES, MS, RJ, RS (lista do TSE) | os eleitos do TSE não trazem suplentes; o TSE não é coletado para não eleitos (ver 4) |

Ligação com o TSE incompleta (nome sem par): ES 26 de 30 favorecidos da cota (suplentes Allan Ferreira, Antonio Carlos Machado e Marcos Madureira; Lucinio "Assumçao" no TSE), MG 72 de 77, PA 37 de 41 (e 4 nomes de urna sem voto gravado: Delegado Toni Cunha, Eliel Faustino, Igor Normando, Torrinho Torres), PE 41 de 49, SC 37 de 41, MS (CEAP e remuneração de substitutos como Gleice Jane Barbosa e Neno Razuk ficam de fora), RN 23 de 24, SE 23 de 24, MT 23 de 24. Correções em `scripts/ligacoes_manuais.json`.

Coletado em parte do período: PR relê só 2026 (2023-2025 ficam como estão; votações e normas só de 2026); ES só 2026 (cada CSV anual leva ~23 min); RR verba de set/2025 e diárias de out/2025 em diante; SE remuneração de 2025 em diante; GO remuneração de 2026 e requerimentos até 2023; BA proposições até 2025 (a fonte não tem 2026); RJ presença só 2026; PA leis e pautas de 2025 em diante.

Base mínima (deputados com partido e foto, projetos com autoria, votações nominais, presença, verba ou cota e remuneração): nenhuma UF atinge; falta 1 item a CE e GO (presença), PA (projetos), PR (verba) e SP (votações nominais); ao DF faltam 4 (foto, votações nominais, presença, remuneração). Itens que faltam por UF: `DADOS_POR_ESTADO.md`, "Base mínima".

## 3. Assembleias: o que falta por UF

"Bloqueado ou inexistente" é o que a fonte não deixa coletar; "Disponível, não coletado" é o que só falta escrever no coletor (do `DADOS_POR_ESTADO.md`).

| UF | Coletor | Bloqueado ou inexistente | Disponível, não coletado | Onde procurar / observação |
|---|---|---|---|---|
| AC, AM, PB, PI, RO | SAPL comum | — | partido (ficha do SAPL), presença, verba, remuneração, diárias, gabinete, contratos, emendas, pautas e atas, normas com autoria | portal de transparência de cada Casa (não investigado); fora do escopo do pacote 3.4 (pedido do usuário). PB: `sapl.al.pb.leg.br` recusa conexão com frequência |
| AL, TO | SAPL comum | votações nominais (SAPL sem votos); projetos do governador (vazio) | os mesmos de AC | — |
| AP | não | tudo (só do Brasil) | — | ver 1.1; hoje só TSE e SICONFI |
| BA | sim | votações e presença depois de jun/2025 (NoPaper, só do Brasil), diárias, gabinete, normas com autoria | remuneração (PDF), fornecedor e CNPJ da verba por lançamento, ficha do deputado, requerimentos e indicações, liquidações das emendas, detalhe dos contratos, pautas até 06/2025 (PDF) | ver 1.1 e 1.5 |
| CE | sim | presença, atas, leis com autoria, emendas (só quadro) | indicações e requerimentos, comissões, frentes, ordem do dia, empenhos | — |
| DF | sim (CKAN e PLE) | votações, remuneração por pessoa (`tabelas-de-remuneracao` só por cargo), emendas por autor (CSV sem coluna de autor) | presença, diárias, pautas, normas, trâmites (o PLE só dá a etapa) | os dois hosts respondem daqui (2026-12-01) |
| ES | parcial (cota e diárias do Estado) | site da Assembleia (proposições, votações, presença, folha, gabinete, contratos, foto, e-mail) | cota e diárias de 2023-2025 no CKAN do Estado (~23 min por ano) | ver 1.1; Observatório da ALES |
| GO | sim | emendas; projetos de lei pela busca (vazia ou 500) | presença (só datas e pauta), gabinete, histórico de trâmites | ver 1.1 (alegodigital) |
| MA | não | tudo (só do Brasil) | — | ver 1.1; hoje só TSE e SICONFI |
| MG | sim | votações, presença, remuneração, diárias, gabinete, emendas (não estão na API) | foto, ficha (naturalidade, profissão, redes), CSV aberto `verbas-indenizatorias` 2019-2026 (sem valor, emitente nem CNPJ; a verba por nota já vem da API), comissões, pronunciamentos, pautas e resultados de plenário, contratos vigentes, atas de registro, normas, regras da verba | API e site responderam em 2026-11-30; rotas em `docs/levantamento_estaduais/MG.md` |
| MS | sim | proposições e votações (SGPL), presença, diárias, gabinete, normas, emendas, foto, fornecedor dos contratos | CEAP e remuneração dos substitutos sem ficha no TSE | ver 1.4 e 1.5 |
| MT | sim | verba, cota, emendas (API vazia) | foto, proposições, votações, presença (`www.al.mt.gov.br`, só do Brasil; do Actions só às vezes) | coletor de gabinete e contratos sem teste ao vivo: regravar amostras |
| PA | sim | regras da verba | proposições (pager DevExpress), emendas (portal do Estado), anexos de contratos, votos dos 4 nomes sem ligação | sem proposições também não há "na pauta desta semana" |
| PE | sim | presença, votações (login), remuneração por pessoa, diárias, nome civil | situação, tramitação e texto das proposições, emendas, licitações | — |
| PR | sim | verba (ressarcimento), dispensas, RREO, gestão fiscal, presença mensal, trâmites, passagens e cartões por deputado | votações, proposições e normas de 2023-2025 (relidas só em 2026), licitações, obras, ordem cronológica, receitas, emendas | ver 1.3, 1.4 e 1.6; autor das proposições só por nome; portal em 403 desde 2026-11-29 |
| RJ | sim | foto, subsídio, votações | verba (DOCIGP), diárias, viagens, folha e benefícios (PDF), execução das emendas (painel), indicações e requerimentos, projetos do Executivo; normas de 2025-2026 acima do teto de 1000 linhas | ver 1.4 e 1.5 |
| RN | sim | verba (CEAP), remuneração, gabinete, regras (token); diárias de deputado, emendas | e-mail, requerimentos e indicações, votações de comissão | token Bearer (decisão do usuário) |
| RR | sim | proposições, votações, presença (SAPL só do Brasil), remuneração por deputado, emendas | verba e diárias antes de set-out/2025 (não levantado se o portal tem os meses anteriores) | ver 1.1 |
| RS | só diárias | site da Assembleia (tudo) | remuneração na folha estadual do CKAN (não confirmada), emendas (portal do Executivo) | ver 1.1 |
| SC | sim | votações (só simbólicas), normas exportáveis, foto | destino e motivo das diárias, presença em comissões, despesas, pagamentos e receitas do órgão | — |
| SE | sim | proposições, normas, votações, presença, pautas (Alese Legis) | diárias (PDF), folha de 2023-2024 (outro layout), emendas (Power BI) | ver 1.1 e 1.5 |
| SP | sim | gabinete atualizado (parado em 05/2023), diárias, emendas | votações nominais (PDF por sessão), requerimentos, indicações e moções (~79 mil), convênios e aditamentos | coleta do zero ~30 min, acima do prazo do job |

## 4. Outras esferas

### Câmara dos Deputados e Senado (fonte aberta, não coletado)

- Câmara: emendas, pareceres e requerimentos de proposições (só projetos entram); nomes e salários do pessoal de gabinete, remuneração do deputado e detalhe das viagens em missão (o portal só dá a contagem e os totais, já coletados).
- Senado: partido dos coautores e total; resposta a requerimento de informação (RQS); conteúdo dos PDFs (pareceres, emendas); autor de emenda ligado ao senador (a API só dá o nome); link oficial da CEAPS (hoje aponta a raiz do portal).

### TSE

- Candidatos não eleitos e suplentes (`consulta_cand`): não coletados. Por isso suplentes em exercício nas Assembleias ficam sem ligação.
- CPF de doadores e fornecedores individuais de campanha (só o CNPJ de doador PJ é guardado); endereço das escolas e voto seção a seção; demais colunas do perfil do eleitorado: na fonte, não guardados.
- Motivo de cassação (indeferimento) 2022 e 2024: ZIPs baixados em `dados/tse_bruto/`, sem coletor.

### Governo do estado

- Projetos do governador à Assembleia: só nas UFs da seção 2.
- SICONFI: despesa com pessoal e limites da LRF (RGF) já coletados para os 27 estados, mas não mostrados no site; receitas e despesas do Executivo (RREO) não coletadas.
- Licitações e contratos do estado (PNCP por UF ou por CNPJ dos órgãos): falta a lista de CNPJs.
- Sanções CEIS/CNEP: download do dia, não coletado (o TCU já entra: inidôneos e inabilitados nos fornecedores).

### Prefeituras e Câmaras Municipais

- Projetos do prefeito da capital: só 7 de 26 capitais (São Paulo, Salvador, Goiânia, Rio Branco, Boa Vista, Natal, João Pessoa). As outras 19 e o motivo: seções 1.1 a 1.6 e `dados/municipais/capitais_sem_dados.md`.
- Votações das Câmaras Municipais: não coletadas.
- Vereadores em exercício: SAPL das Câmaras (26 UFs; 12 Câmaras com erro de DNS, SSL ou 404) e folha do TCE só em PE e PB. TCEs sem acesso: MG, MT, MS, BA, AC, AL, AP, RO e RR (`docs/levantamento_vereadores_tce.md`). O SAPL não traz partido nem a data real da posse do suplente.
- Receitas e despesas da capital (SICONFI RREO; a DCA da Câmara Municipal já entra como custo da Casa) e salário de vereador (cada portal; Querido Diário descartado por ora).

### Ministros de Estado e ministérios

- Data de nomeação e exoneração, atos assinados, ministros anteriores: DOU (WAF daqui; testar pela saída no Brasil; INLABS pede cadastro).
- Agenda: coletada pelo ZIP mensal aberto da CGU (últimos 12 meses, só ministros); faltam os participantes e os anos anteriores (ver `URLS_SEM_ACESSO.md`).
- Salário, cargos, jetons, servidores, convênios, dotação autorizada: Portal da Transparência (chave já existe; rotas a conferir).
- Posse do ministro do Empreendedorismo; `vinculados` de 28 pastas (o Planalto voltou a responder em 2026-12-01; alternativa estruturada: API do SIORG, `estruturaorganizacional.dados.gov.br/doc/estrutura-organizacional/resumida?codigoPoder=1&codigoEsfera=1`, 200, 33 MB); votos em conselhos (fonte não medida).

### Tribunais superiores

- Lista oficial de ministros: STJ e STM já vêm dos sites oficiais; STF, TST, TSE e TCU seguem pela Wikipédia (ver 1.3), assim como os ministros anteriores; substitutos do TCU.
- Votos e decisões: só contagem de relatorias do TCU e do STJ é coletada. O STJ tem mais dados abertos (`dadosabertos.web.stj.jus.br`: atas de distribuição, pautas; voto por ministro não conferido); STF, TST, TSE e STM sem fonte aberta que responda.

### Emendas parlamentares federais

- Emendas de bancada, de comissão e de relator: coletadas, sem pessoa (122 autores em `semLigacao.emendas_coletivas`).
- Emendas Pix: movimento bancário, ordens bancárias e empenhos do Transferegov não coletados (ligados à conta ou ao repasse, não ao favorecido); pessoa física favorecida sem nome nem documento, por decisão.

## 5. Coletado e não mostrado no site

Já está em `dados/`, falta a tela. Lista completa, com arquivo e campo: `DADOS_POR_ESTADO.md`, "Coletado e não usado no site". Campos só de controle de cache (`coletadoEm`, `consultadoEm`, `finalizada`, `vistos`, `sessoes`) ficam de fora daqui.

| Origem | O que falta mostrar | Observação |
|---|---|---|
| SICONFI | despesa com pessoal e limites da LRF (RGF) do Legislativo e do Executivo, 27 estados | do site só sai o custo da Casa (DCA) |
| TSE | eleitorado e disputa do exterior (`ZZ`, 2022) | nenhuma página de estado usa a chave ZZ |
| TSE | motivo de cassação (indeferimento) 2022 e 2024 | ZIPs em `dados/tse_bruto/`, sem coletor |
| Senado | `senado_materias.json` (situação dos projetos) e `processo` das votações | só alimenta o resumo diário da página Histórico |
| Câmara | `despesas.porMes` da cota | gerado e não lido |
| Emendas federais | emendas de bancada, de comissão e de relator | sem pessoa (ver 4) |
| Assembleias | `legislatura` dos deputados; `idsAutores` (autores que não são deputados) em matérias, governo e prefeitura; `emTramitacao` do governo e da prefeitura | — |
| Assembleias | anos anteriores a 2023: CE `verbas_2022`, BA `emendas_2017..2022` | `gerar_estaduais.py` só lê de 2023 em diante |
| Assembleia PA | verba: `data`, `descricao`, `assessores`; diárias: `categoria`, destino e motivo | o resumo de diárias só traz total e quantidade por ano |
| Assembleia SC | verba e diárias: `data`, `trecho`, `quantidade`; `nomeFonte` dos deputados | — |
| Assembleia RJ | emendas: `numero`, `beneficiario`, `municipio`, `valor` | o resumo só traz empenhado, pago e quantidade por ano |
| Assembleia MT | remuneração: `folha` (13º); diárias: `dataFim`, `passagem`, `quantidade`, `anulado`, `situacao`, `empenho` | o resumo de remuneração usa só o último mês |
| Assembleias RR, RS e ES | campos extras da verba e das diárias (`item`, `grupo`, `dataFim`, `tipo`, `origem`, `empenho`, `referencia`, `pagoEm`, `motivo`, `destino`) | extras além do contrato |
