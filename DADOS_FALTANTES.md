# Dados e endpoints que faltam

Roteiro do que procurar: fontes que não conseguimos acessar e dados que temos em uns lugares e faltam em outros. Apurado em 2026-11-30 a partir de `ENDPOINTS.md`, `FUTURAS_IMPLEMENTACOES.md`, `CHANGELOG.md`, `TRANSPARENCIA_INTERNACIONAL.md`, `dados/municipais/capitais_sem_dados.md` e dos arquivos que cada coletor grava em `dados/estaduais/<UF>/`.

- O que já existe: `DADOS_POR_ESTADO.md` (inventário) e `CHANGELOG.md`. Ideias de funcionalidade: `FUTURAS_IMPLEMENTACOES.md`. Relatório detalhado por Assembleia (URL, método, campos, esforço): `docs/levantamento_estaduais/<UF>.md`.
- Ao fechar uma lacuna, tire-a daqui no mesmo commit do coletor; endpoint novo vai para `ENDPOINTS.md` e a coleta para o `CHANGELOG.md`.
- Antes de escrever coletor de Assembleia, confira se usa SAPL (`https://sapl.al.<uf>.leg.br/api/parlamentares/legislatura/?page_size=1`); se usar, basta o host em `ASSEMBLEIAS`.
- Para testar hosts de outra rede: workflow manual `.github/workflows/testar-hosts.yml` (Actions). No navegador: Firefox com a aba Rede, procurando o CSV/JSON/API por trás da página.

## 1. Endpoints sem acesso

"Rede" = timeout ou DNS desta rede; "Actions" = resultado do `testar-hosts.yml` de 2026-11-13 (run 43412347819), salvo outra data.

### 1.1 Sem resposta (timeout, recusa ou DNS)

Host sem resposta conta como bloqueado (✖ na matriz do `DADOS_POR_ESTADO.md`); quem responde só do Actions (MT) fica como disponível, não coletado.

| Host | Área | O que teria | Situação | Próximo passo |
|---|---|---|---|---|
| `www.al.ap.leg.br`, `sapl.al.ap.leg.br` | Assembleia AP | tudo (sem coletor) | timeout em 2026-11-30, também do Actions; SAPL não resolve; Wayback (2024-12-06) 403 | abrir a cópia do Wayback no Firefox; testar de outra rede |
| `sistemas.al.ma.leg.br/transparencia/`, `www.al.ma.leg.br/sitealema/` | Assembleia MA | tudo (sem coletor) | timeout em 2026-11-30, também do Actions | ver no banco do ITGP o que a ALEMA publica; outra rede |
| `sapl.cl.df.gov.br` | Câmara Legislativa DF | proposições e votações | não resolve | usar `ple.cl.df.gov.br` (responde; API não levantada) |
| `www.al.es.gov.br` | Assembleia ES | proposições, salário, viagens, presença (`/Transparencia`, `/DadosAbertos/Remuneracao`) | timeout, também do Actions | Observatório (`www3.al.es.gov.br/observatorio/`): inspecionar os XHR |
| `www.al.rs.gov.br`, `ww2.al.rs.gov.br`, `al.rs.gov.br`, `dados.al.rs.gov.br` | Assembleia RS | proposições, votações, presença, verba, folha | timeout ou ECONNREFUSED; os dois últimos não resolvem | outra rede; pedir pela LAI (painel de diárias em Power BI) |
| `dados.rs.gov.br` | CKAN do RS (diárias) | diárias da Assembleia | ReadTimeout no teste de 2026-10-24 (coletor existe) | retestar |
| `aleselegis.al.se.leg.br` | Assembleia SE | proposições, votações, presença | timeout, também do Actions | outra rede |
| `www.al.mt.gov.br` | Assembleia MT | presença, votações, proposições | timeout daqui; 200 do Actions | levantar as rotas pelo Actions |
| `alegodigital.al.go.leg.br/spl/` | Assembleia GO | projetos de lei, trâmites (`requerimentos/<id>/tramitacao`) | falha de TLS (curl 35) no Actions; timeout local | testar com outro cliente TLS; `portal.al.go.leg.br/deputados` e `processos/busca-simples` não testados |
| `www.almg.gov.br`, `dadosabertos.almg.gov.br` | Assembleia MG | (coletor existe) | timeout em 2026-10-24; responderam em 2026-11-30 | retestar e rodar `testar_endpoints.py` |
| `servicodados.ibge.gov.br` | IBGE (municípios, malhas) | malhas e municípios | timeout em 2026-10-24 | malhas já versionadas no repositório; IBGE só reserva |
| `camara.rio`, `cmbh.mg.gov.br`, `camarapoa.rs.gov.br` | Câmaras de RJ, BH e Porto Alegre | projetos do prefeito | sem resposta, também no Firefox | outra rede |
| `api.queridodiario.org.br` | Diários municipais | salário de vereador | HTTP 520 e timeout alternados (2026-10-29) | decidido não fazer por ora |
| Planalto (decretos de estrutura) | Ministérios | `vinculados` de 28 pastas | derruba a conexão (2026-11-30) | conferir à mão ou de outro ambiente |

### 1.2 Bloqueio de WAF, Cloudflare ou 403

| Host | Área | O que teria | Situação | Próximo passo |
|---|---|---|---|---|
| `albalegis.nopapercloud.com.br` | Assembleia BA | votações, presença depois de 18/06/2025, API de dados abertos | Cloudflare 403, inclusive no Firefox | pedir exportação à ALBA (e-SIC); não contornar |
| `sapl.al.rr.leg.br` | Assembleia RR | proposições e votações | 403 a cliente automatizado, também do Actions | testar no Firefox; pedir à Casa |
| `transparencia.assembleia.pr.leg.br/api/dispensas` | Assembleia PR | dispensas de licitação | 403 | achar o caminho da página |
| Pautas do PR (listagem) | Assembleia PR | "na pauta desta semana" | 403 desde 2026-11-09, também no Actions | retestar; dados parados |
| `portal.stf.jus.br`, `transparencia.stf.jus.br`, `www.tse.jus.br`, `www.stj.jus.br`, `www.stm.jus.br`, `www.tst.jus.br`, `portal.tcu.gov.br` | Tribunais superiores e TCU | lista oficial de ministros | 403, "Request Rejected", resposta vazia ou falha de TLS | hoje vem da Wikipédia; outra rede ou Actions |
| `www.in.gov.br` (busca e `leiturajornal`) | DOU | nomeação e exoneração de ministros, atos assinados, ministros anteriores | "Request Rejected" (2026-11-30) | INLABS (depende de cadastro do usuário) |
| `divulgacandcontas.tse.jus.br` | TSE | só link | 403 a cliente automatizado | nada (funciona no navegador) |
| ObrasGov | Obras federais por UF | obras com recurso federal | Cloudflare bloqueia `curl` | testar com navegador automatizado |
| Câmaras de Cuiabá, São Luís e Vitória | Câmaras das capitais | projetos do prefeito | "Request Rejected" ou 403 (Cloudflare), também com Firefox automatizado | pedir à Casa |

### 1.3 Captcha, login ou token

| Host | Área | O que teria | Situação | Próximo passo |
|---|---|---|---|---|
| `api-transparencia.al.rn.leg.br` | Assembleia RN | cota (CEAP), gabinete, remuneração, verba, regras | token Bearer embutido no JS do site | aguarda decisão do usuário |
| `consultas.assembleia.pr.leg.br` (ressarcimento), `/api/rreo`, `/api/gestao_fiscal` | Assembleia PR | ressarcimento por deputado, RREO, gestão fiscal | reCAPTCHA / 403 | e-SIC da ALEP; não contornar |
| `sgpl.consulta.al.ms.gov.br` | Assembleia MS | proposições e votações | captcha | pedir à Casa |
| `legis.alepe.pe.gov.br` | Assembleia PE | presença, votações nominais | só com login | não são públicas |
| Curitiba (SPL II), Campo Grande, Florianópolis | Câmaras das capitais | projetos do prefeito | CAPTCHA no login ou desafio reCAPTCHA | pedir à Casa |
| Teresina (`protocolo.cmteresina.pi.gov.br`) | Câmara da capital | projetos do prefeito | pede número do processo e senha; transparência 404 | — |
| INLABS (`inlabs.in.gov.br`) | DOU | atos de ministros | cadastro do usuário | depende do usuário |
| e-Agendas (`eagendas.cgu.gov.br/api/v2`) | CGU | agenda dos ministros | token gerado após login | depende do usuário |
| `dados.gov.br` (CKAN) | catálogo federal | descoberta de bases | 401 (token) | só serve para descobrir bases |
| `docigp.alerj.rj.gov.br/transparencia` | Assembleia RJ | verba de gabinete por deputado | aplicação com login e consulta, não explorada | explorar no Firefox; senão LAI |

### 1.4 Só em PDF, painel ou quadro (sem arquivo de dados)

| Onde | Área | O que teria | Situação | Próximo passo |
|---|---|---|---|---|
| ALBA, `ALBA_ECV_Deputados.pdf` | Assembleia BA | remuneração | PDF com o subsídio único | ler o PDF ou pedir CSV (e-SIC) |
| ALERJ, transparência `/119`, `/66`, `/73`, `/33` | Assembleia RJ | diárias, viagens, folha, benefícios | só PDF | ler os PDFs (como já se faz com os contratos `/118`) |
| ALERJ, `/134` | Assembleia RJ | execução das emendas impositivas | painéis Data Studio e Power BI | inspecionar os XHR do painel |
| Alese, `.../despesas/diarias/` e folha de 2023-2024 | Assembleia SE | diárias; remuneração de 2023-2024 | PDF sem separador confiável; folha antiga com outro layout | parser próprio por layout |
| Alese, emendas; RS, painel de diárias | Assembleias SE e RS | emendas (SE); diárias detalhadas (RS) | Power BI | inspecionar os XHR; RS manda pedir pela LAI |
| Alesp, `/sessao-plenaria/?tab=votacoes` | Assembleia SP | votações nominais | PDF por sessão | extrair o texto dos PDFs |
| Alece, `/pagina/transparencia-e-rastreabilidade-de-emendas` | Assembleia CE | emendas | quadro consolidado da LOA, sem arquivo | e-SIC |
| ALMG | Assembleia MG | remuneração | subsídio fixo e PDFs mensais agregados | e-SIC |
| ALEMS, contratos (`gerdocumento/1230` a `1236`) | Assembleia MS | fornecedor e valor dos contratos | PDFs escaneados, OCR com erros, vários CNPJs por arquivo; PNCP vazio para o CNPJ | fica só o link |

### 1.5 A fonte responde, mas vem quebrada ou vazia

| Endpoint | Área | Situação | Próximo passo |
|---|---|---|---|
| `transparencia.assembleia.pr.leg.br/api/presenca/mensal` | Assembleia PR | 404 em todo mês testado (2026-10-31) | retestar |
| `webservices.assembleia.pr.leg.br/api/public/proposicao/{código}` | Assembleia PR | HTTP 200 com `ORA-00942` (`sucesso:false`): sem trâmites | revisar a cada trimestre |
| PR `/api/ressarcimento`, `/api/passagens`, `/api/cartoes`, `/api/estoque` | Assembleia PR | vazios ou sem deputado; o coletor avisa (`avisar_publicados`) quando passarem a trazer | esperar o aviso |
| PR `tramites` das proposições | Assembleia PR | vazio nas 3.621 proposições de 2026 | — |
| `almt.eloweb.net` `/verbas`, `/cotas-parlamentares`, `/emendas-parlamentares`; `/servidores` | Assembleia MT | vazios; `/servidores` 404 no Actions (rota mudou ou pede parâmetro); a API respondeu daqui em 2026-11-30 | regravar amostras (`contrato_apis.py --gravar estadual_mt_gabinete` e os outros) |
| `dados.ba.gov.br` (emendas) | Estado BA | SSLError (2026-10-24) | retestar |
| SAPL da Câmara de Recife | Câmara da capital | 503 (manutenção) | se voltar, uma linha em `CAMARAS` |
| SAPL de Aracaju (`190.15.122.10:8080/sapl`) | Câmara da capital | 503 na pesquisa | — |
| Câmaras de Belém, Maceió, Macapá, Porto Velho, Fortaleza, Manaus, Palmas | Câmaras das capitais | sem autor do Executivo, lista incompleta, sem API ou sem dados atuais (`capitais_sem_dados.md`) | — |
| SAPL de AL e TO | Assembleias AL e TO | não registram votos nominais (`votacoes.json` vazio) | atas das sessões ou e-SIC |
| SAPL de AL, PI e TO (autor Executivo) | Governo AL, PI e TO | nenhuma matéria do governador encontrada (`governo_<ano>.json` vazio) | conferir como o SAPL registra o autor Executivo nessas Casas |
| Alego, `/api/transparencia/requerimentos` e `remuneracoes` | Assembleia GO | requerimentos só até 2023; remuneração vazia antes de 2026 | — |
| ALEMS, `/consulta-diarias` | Assembleia MS | 2021-2026 só "Não houve despesa" | — |
| Portal da Transparência `/servidores?orgaoServidorExercicio=`, `/convenios` | Ministérios | vazios (filtro a conferir) | conferir filtros |

## 2. Assembleias: dados por tipo e UFs onde faltam

Base: arquivos presentes em `dados/estaduais/<UF>/` em 2026-11-30. SAPL = AC, AL, AM, PB, PI, RO, TO (coletor comum). AP e MA não têm coletor; DF também não, mas tem fonte aberta (ver 3).

| Dado (arquivo) | UFs que têm | UFs onde falta | Motivo conhecido onde falta |
|---|---|---|---|
| Deputados da Casa (`deputados`) | 24 UFs com coletor | AP, DF, MA | sem coletor; deputados só pelo TSE |
| Proposições (`materias_<ano>`) | SAPL, BA, CE, GO, MG, PE, PR, RJ, RN, SC, SP | AP, DF, ES, MA, MS, MT, PA, RR, RS, SE | DF: `ple.cl.df.gov.br` não levantado (CKAN para em 2020); ES, RS, SE: site sem resposta (bloqueado); MT: só responde do Actions; MS: captcha; PA: pager DevExpress não resolvido; RR: SAPL 403; GO só requerimentos com etapa |
| Votações nominais (`votacoes`) | AC, AM, PB, PI, RO, CE, GO, PA, PR (só 2026), RN | AL, AP, BA, DF, ES, MA, MG, MS, MT, PE, RJ, RR, RS, SC, SE, SP, TO | AL, TO: o SAPL não registra votos; BA: NoPaper 403; MG: não está na API (testar `plenario/reunioes/detalhes`); PE: só com login; SC: só votação simbólica nas sessões amostradas; SP: só PDF por sessão; RJ: não achada em fonte aberta; MS: captcha; ES, RS, SE: sem resposta (bloqueado); MT: só responde do Actions; RR: SAPL 403; PR 2023-2025: ZIPs disponíveis, não coletados |
| Presença (`presenca`) | BA (até 18/06/2025), PA, PR, RJ, RN, SC, SP | SAPL, AP, CE, DF, ES, GO, MA, MG, MS, MT, PE, RR, RS, SE | CE: não existe no portal; PE: só com login; MG: não está na API; BA depois de jun/2025: NoPaper 403; SAPL: não levantado |
| Verba indenizatória / cota (`verbas`) | BA, CE, ES (sem fornecedor), GO, MG, MS, PA, PE, RR (de set/2025), SC, SE, SP | SAPL, AP, DF, MA, MT, PR, RJ, RN, RS | PR: reCAPTCHA; RN: token; MT: API vazia; RJ: DOCIGP sem fonte aberta; RS: sem resposta; DF: CKAN `verbas-indenizatorias` disponível; SAPL: não levantado |
| Fornecedor com CNPJ na verba | CE, MG, MS, PE, SP | BA, ES, GO, PA, RR, SC, SE e as UFs sem verba | BA: CNPJ só na página de cada lançamento (~14 mil requisições); SC: favorecido sem CNPJ; ES, GO, PA, RR, SE: a fonte não traz fornecedor |
| Remuneração (`remuneracao`) | CE, GO, MS, MT, PA, PR, SC, SE, SP | SAPL, AP, BA, DF, ES, MA, MG, PE, RJ, RN, RR, RS | BA: só PDF; MG: só subsídio fixo e PDFs agregados; PE: só por cargo; RJ: só PDF; RN: token; RR: sem planilha por deputado; DF: CKAN `tabelas-de-remuneracao` disponível |
| Diárias (`diarias`) | CE, ES, GO, MT, PA, PR, RR, RS, SC | SAPL, AP, BA, DF, MA, MG, MS, PE, RJ, RN, SE, SP | BA: diárias não listam deputado; MS: 2021-2026 sem despesa; RJ: só PDF; SE: 2023-2024 fora, resto em PDF; MG: não aparece na transparência; SP: sem fonte |
| Gabinete / servidores (`gabinete`) | CE, MT, PA, PE, PR, RR, SC, SE | SAPL, AP, BA, DF, ES, GO, MA, MG, MS, RJ, RN, RS, SP | RN: token; SP: parado em 2023; MG: não aparece; RJ: folha só em PDF; DF: CKAN `relacao-nominal-de-deputados-e-servidores` disponível |
| Emendas ao orçamento (`emendas`) | BA, RJ | todas as outras | CE: só quadro consolidado da LOA; PA: portal do Estado, não coletado; RR: link vazio; SE: Power BI; MT: API vazia; GO: não existe; SP: sem fonte; DF: CKAN lista emendas, não conferido |
| Normas e leis com autoria (`normas`, `leis`) | PR, RJ (2023-2024 parcial), RN, SP | demais | PA: só o catálogo de leis 2025-2026, sem autoria; MG: pesquisa de legislação sem autoria; resto não levantado |
| Pautas e atas (`pautas`) | MS, PA, PR (parado em 2026-11-09), RJ, RN, SP | demais | MG: API de plenário traz `uriPauta`/`uriResultado`, não lido |
| Contratos do órgão (`orgao`) | BA, CE, GO, MS, MT, PA, PE, PR, RJ, RN, RR, SC, SE, SP | SAPL, AP, DF, ES, MA, MG, RS | MG: `prestacao_contas/contratos/indexados` (só vigentes) não coletado; ES: só pagamentos no CKAN do Estado; DF: CKAN lista contratos, não conferido. Com CNPJ: CE, GO, MT, PE, RJ, RN, SC, SP e, pelo PNCP, SE e RR; sem CNPJ: BA, PA e PR (fornecedor só pelo nome), MS (só título e link); PA sem valor |
| Licitações (`licitacoes`) | PA, RR | demais | PR: `/api/licitacoes` exige `tipo`; DF: CKAN lista licitações |
| Atas de registro de preço | RJ, RR (via PNCP) | demais | BA: fora; MG: HTML com links ao PNCP |
| Regras da verba (`regras_ressarcimento`) | BA, CE, GO, MS, MT, PR, SC, SP | demais | MG: Deliberação da Mesa 2.446/2009 pela API de legislação |
| Projetos do governador (`governo`) | AC, AM, PB, RO, CE, SC | AL, PI, TO (arquivo vazio), AP, BA, DF, ES, GO, MA, MG, MS, MT, PA, PE, PR, RJ, RN, RR, RS, SE, SP | depende de a fonte de proposições registrar o Executivo como autor; RJ: a busca é por deputado; não levantado nas outras UFs |
| Trâmites (`movimentos`) das proposições | SAPL, BA, CE, MG, RN, SC | GO, PE, PR, RJ, SP (e as UFs sem proposições) | PR: `tramites` vazio; GO: só requerimentos, rota de tramitação não testada; PE: a API só dá a ementa; RJ e SP: não levantado |
| Etapa padrão da proposição | MG, GO, SC, BA, CE | demais | PE, RJ, RN e SP não publicam situação; SAPL e PR só "em tramitação"/"fora de tramitação" |
| Requerimentos, indicações e moções | GO (requerimentos até 2023), MG (RQC, RQN), PE | BA, CE, RJ, RN, SP e demais | só tipos de projeto entram por decisão; SP tem ~79 mil documentos desde 2023 |
| Partido do deputado pela Assembleia | demais | AC, AL, AM, PB, PI, RO, TO | a lista do SAPL não traz partido (vem do TSE); ler a ficha do SAPL |
| Foto do deputado | demais | MG, ES, MT, RS (fonte sem URL ou sem resposta); MS, RJ, SC (não existe na fonte lida) | MG: `www.almg.gov.br/a-assembleia/deputados/legislatura-atual/fotos/{id}.jpg`; o site usa a foto do TSE |
| E-mail do deputado | demais | ES, MS, RJ (TSE), RN, SE | RN: só na página `www.al.rn.leg.br/deputado/<id>/<slug>`; ES: site sem resposta |
| Suplentes em exercício | quem tem lista própria da Casa | ES, MS, RJ, RS (lista do TSE) | os eleitos do TSE não trazem suplentes; o TSE não é coletado para não eleitos (ver 4) |

Ligação com o TSE incompleta (nome sem par): ES 26 de 30 favorecidos da cota (suplentes Allan Ferreira, Antonio Carlos Machado e Marcos Madureira; Lucinio "Assumçao" no TSE), MG 72 de 77, PA 37 de 41 (e 4 nomes de urna sem voto gravado: Delegado Toni Cunha, Eliel Faustino, Igor Normando, Torrinho Torres), PE 41 de 49, SC 37 de 41, MS (CEAP e remuneração de substitutos como Gleice Jane Barbosa e Neno Razuk ficam de fora), RN 23 de 24, SE 23 de 24, MT 23 de 24. Correções em `scripts/ligacoes_manuais.json`.

Coletado em parte do período: PR relê só 2026 (2023-2025 ficam como estão; votações e normas só de 2026); ES só 2026 (cada CSV anual leva ~23 min); RR verba de set/2025 e diárias de out/2025 em diante; SE remuneração de 2025 em diante; GO remuneração de 2026 e requerimentos até 2023; BA proposições até 2025 (a fonte não tem 2026); RJ presença só 2026; PA leis e pautas de 2025 em diante.

Base mínima (deputados com partido e foto, projetos com autoria, votações nominais, presença, verba ou cota e remuneração): nenhuma UF atinge; falta 1 item a CE e GO (presença), PA (projetos), PR (verba) e SP (votações nominais). Itens que faltam por UF: `DADOS_POR_ESTADO.md`, "Base mínima".

## 3. Assembleias: o que falta por UF

"Bloqueado ou inexistente" é o que a fonte não deixa coletar; "Disponível, não coletado" é o que só falta escrever no coletor (do `DADOS_POR_ESTADO.md`).

| UF | Coletor | Bloqueado ou inexistente | Disponível, não coletado | Onde procurar / observação |
|---|---|---|---|---|
| AC, AM, PB, PI, RO | SAPL comum | — | partido (ficha do SAPL), presença, verba, remuneração, diárias, gabinete, contratos, emendas, pautas e atas, normas com autoria | portal de transparência de cada Casa (não investigado); fora do escopo do pacote 3.4 (pedido do usuário). PB: `sapl.al.pb.leg.br` recusa conexão com frequência |
| AL, TO | SAPL comum | votações nominais (SAPL sem votos); projetos do governador (vazio) | os mesmos de AC | — |
| AP | não | tudo | — | ver 1.1; só TSE e SICONFI |
| BA | sim | votações e presença depois de jun/2025 (NoPaper), diárias, gabinete, normas com autoria | remuneração (PDF), fornecedor e CNPJ da verba por lançamento, ficha do deputado, requerimentos e indicações, liquidações das emendas, detalhe dos contratos, pautas até 06/2025 (PDF) | ver 1.2 e 1.4 |
| CE | sim | presença, atas, leis com autoria, emendas (só quadro) | indicações e requerimentos, comissões, frentes, ordem do dia, empenhos | — |
| DF | não | `sapl.cl.df.gov.br` | **tudo pelo CKAN** `https://dados.cl.df.gov.br/api/3/action/package_list`: `verbas-indenizatorias` (CPF e CNPJ), `relacao-nominal-de-deputados-e-servidores`, `tabelas-de-remuneracao`, contratos, licitações, emendas; proposições em `ple.cl.df.gov.br` | testar o host no Actions |
| ES | parcial (cota e diárias do Estado) | site da Assembleia (proposições, votações, presença, folha, gabinete, contratos, foto, e-mail) | cota e diárias de 2023-2025 no CKAN do Estado (~23 min por ano) | ver 1.1; Observatório da ALES |
| GO | sim | emendas; projetos de lei pela busca (vazia ou 500) | presença (só datas e pauta), gabinete, histórico de trâmites | ver 1.1 (alegodigital) |
| MA | não | tudo | — | ver 1.1; só TSE e SICONFI |
| MG | sim | votações, presença, remuneração, diárias, gabinete, emendas (não estão na API) | foto, ficha (naturalidade, profissão, redes), CSV aberto `verbas-indenizatorias` 2019-2026 (sem valor, emitente nem CNPJ; a verba por nota já vem da API), comissões, pronunciamentos, pautas e resultados de plenário, contratos vigentes, atas de registro, normas, regras da verba | API e site responderam em 2026-11-30; rotas em `docs/levantamento_estaduais/MG.md` |
| MS | sim | proposições e votações (SGPL), presença, diárias, gabinete, normas, emendas, foto, fornecedor dos contratos | CEAP e remuneração dos substitutos sem ficha no TSE | ver 1.3 e 1.4 |
| MT | sim | verba, cota, emendas (API vazia) | foto, proposições, votações, presença (`www.al.mt.gov.br`, só do Actions) | coletor de gabinete e contratos sem teste ao vivo: regravar amostras |
| PA | sim | regras da verba | proposições (pager DevExpress), emendas (portal do Estado), anexos de contratos, votos dos 4 nomes sem ligação | sem proposições também não há "na pauta desta semana" |
| PE | sim | presença, votações (login), remuneração por pessoa, diárias, nome civil | situação, tramitação e texto das proposições, emendas, licitações | — |
| PR | sim | verba (ressarcimento), dispensas, RREO, gestão fiscal, presença mensal, trâmites, passagens e cartões por deputado | votações, proposições e normas de 2023-2025 (relidas só em 2026), licitações, obras, ordem cronológica, receitas, emendas | ver 1.2, 1.3 e 1.5; autor das proposições só por nome; portal em 403 desde 2026-11-29 |
| RJ | sim | foto, subsídio, votações | verba (DOCIGP), diárias, viagens, folha e benefícios (PDF), execução das emendas (painel), indicações e requerimentos, projetos do Executivo; normas de 2025-2026 acima do teto de 1000 linhas | ver 1.3 e 1.4 |
| RN | sim | verba (CEAP), remuneração, gabinete, regras (token); diárias de deputado, emendas | e-mail, requerimentos e indicações, votações de comissão | token Bearer (decisão do usuário) |
| RR | sim | proposições, votações, presença (SAPL 403), remuneração por deputado, emendas | verba e diárias antes de set-out/2025 (não levantado se o portal tem os meses anteriores) | ver 1.2 |
| RS | só diárias | site da Assembleia (tudo) | remuneração na folha estadual do CKAN (não confirmada), emendas (portal do Executivo) | ver 1.1 |
| SC | sim | votações (só simbólicas), normas exportáveis, foto | destino e motivo das diárias, presença em comissões, despesas, pagamentos e receitas do órgão | — |
| SE | sim | proposições, normas, votações, presença, pautas (Alese Legis) | diárias (PDF), folha de 2023-2024 (outro layout), emendas (Power BI) | ver 1.1 e 1.4 |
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

- Projetos do prefeito da capital: só 7 de 26 capitais (São Paulo, Salvador, Goiânia, Rio Branco, Boa Vista, Natal, João Pessoa). As outras 19 e o motivo: seções 1.1 a 1.5 e `dados/municipais/capitais_sem_dados.md`.
- Votações das Câmaras Municipais: não coletadas.
- Vereadores em exercício: SAPL das Câmaras (26 UFs; 12 Câmaras com erro de DNS, SSL ou 404) e folha do TCE só em PE e PB. TCEs sem acesso: MG, MT, MS, BA, AC, AL, AP, RO e RR (`docs/levantamento_vereadores_tce.md`). O SAPL não traz partido nem a data real da posse do suplente.
- Receitas e despesas da capital (SICONFI RREO; a DCA da Câmara Municipal já entra como custo da Casa) e salário de vereador (cada portal; Querido Diário descartado por ora).

### Ministros de Estado e ministérios

- Data de nomeação e exoneração, atos assinados, ministros anteriores: DOU (WAF; INLABS pede cadastro).
- Agenda: e-Agendas (token).
- Salário, cargos, jetons, servidores, convênios, dotação autorizada: Portal da Transparência (chave já existe; rotas a conferir).
- Posse do ministro do Empreendedorismo; `vinculados` de 28 pastas (Planalto derruba a conexão); votos em conselhos (fonte não medida).

### Tribunais superiores

- Lista oficial de ministros (WAF; hoje Wikipédia), ministros anteriores, substitutos do TCU.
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
