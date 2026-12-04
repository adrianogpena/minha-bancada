# Dados e endpoints que faltam

Roteiro do que procurar: fontes que não conseguimos acessar e dados que temos em uns lugares e faltam em outros. Apurado em 2026-11-30 a partir de `ENDPOINTS.md`, `FUTURAS_IMPLEMENTACOES.md`, `CHANGELOG.md`, `TRANSPARENCIA_INTERNACIONAL.md`, `dados/municipais/capitais_sem_dados.md` e dos arquivos que cada coletor grava em `dados/estaduais/<UF>/`.

- O que já existe: `DADOS_POR_ESTADO.md` (inventário) e `CHANGELOG.md`. Ideias de funcionalidade: `FUTURAS_IMPLEMENTACOES.md`. Relatório detalhado por Assembleia (URL, método, campos, esforço): `docs/levantamento_estaduais/<UF>.md`.
- Ao fechar uma lacuna, tire-a daqui no mesmo commit do coletor; endpoint novo vai para `ENDPOINTS.md` e a coleta para o `CHANGELOG.md`.
- Antes de escrever coletor de Assembleia, confira se usa SAPL (`https://sapl.al.<uf>.leg.br/api/parlamentares/legislatura/?page_size=1`); se usar, basta o host em `ASSEMBLEIAS`.
- Para testar hosts de outra rede: workflow manual `.github/workflows/testar-hosts.yml` (Actions, saída nos EUA). De vários países, inclusive o Brasil: API do check-host.net (`check-http` com `node=br1.node.check-host.net`, `br2`, `pt1`, `us1`, `de1`; pede User-Agent de navegador). No navegador: Firefox com a aba Rede, procurando o CSV/JSON/API por trás da página.
- Saída pelo Brasil (runner ou proxy em São Paulo): plano de teste em `docs/plano_saida_brasil.md`.
- URL sem acesso que já tem alternativa em uso sai daqui e vai para `URLS_SEM_ACESSO.md`, no mesmo commit em que a alternativa entra.

## 1. Endpoints sem acesso

"Rede" = desta rede (saída em Portugal: a CDN responde do ponto de Lisboa); "Actions" = `testar-hosts.yml` de 2026-11-13 (run 43412347819); "BR" = nós brasileiros do check-host.net em 2026-12-01 e, onde indicado, uma VM da Magalu Cloud em São Paulo (IP `201.23.76.48`, AS272432) em 2026-12-04, com `curl` de 20 s (ver `docs/plano_saida_brasil.md`). `sapl.al.ap.leg.br` e `sapl.cl.df.gov.br` não resolvem DNS nem do Brasil. Datas diferentes vêm indicadas.

**Bloqueio geográfico (2026-12-01).** Quase todo "sem resposta" é bloqueio de IP estrangeiro: os mesmos hosts respondem 200 ou 302 dos dois nós do Brasil e dão timeout dos nós de Portugal, EUA e Alemanha. Os sites estão no ar; falta só coletar com saída no Brasil (ver `docs/plano_saida_brasil.md`). Enquanto isso, continuam como ✖ na matriz do `DADOS_POR_ESTADO.md`.

### 1.1 Só respondem a IP brasileiro

| Host | Área | O que teria | BR | Fora do Brasil | Próximo passo |
|---|---|---|---|---|---|
| `www.al.ap.leg.br`, `www.al.ap.gov.br` | Assembleia AP | tudo (sem coletor) | 200 em `br1`, timeout em `br2`; VM Magalu (2026-12-04): 200 em `www.al.ap.gov.br` e `www.al.ap.leg.br` (0,6 a 0,8 s) | timeout; `sapl.al.ap.leg.br` e `transparencia.al.ap.leg.br` não resolvem; Wayback 403 | levantar as rotas pela saída no Brasil |
| `www.al.ma.leg.br`, `sistemas.al.ma.leg.br/transparencia/` | Assembleia MA | tudo (sem coletor) | 301 e 302; VM Magalu: 200 nos dois hosts (0,8 a 1 s) | timeout | levantar as rotas pela saída no Brasil |
| `www.al.es.gov.br`, `www3.al.es.gov.br/observatorio/` | Assembleia ES | proposições, salário, viagens, presença (`/Transparencia`, `/DadosAbertos/Remuneracao`), Observatório | 200; VM Magalu: 200 nos dois hosts (0,6 a 1,3 s) | timeout | idem |
| `www.al.rs.gov.br` (e `ww2.`) | Assembleia RS | proposições, votações, presença, verba, folha | 200; VM Magalu: `www.al.rs.gov.br` dá 200 só com um redirecionamento (428 bytes) para o **portal novo `ww4.al.rs.gov.br`** (200, 185 KB, 1,7 s); `ww2.al.rs.gov.br` dá 403 (IIS) também do Brasil | timeout; `al.rs.gov.br` e `dados.al.rs.gov.br` não resolvem | idem |
| `aleselegis.al.se.leg.br` | Assembleia SE | proposições, votações, presença | 200; VM Magalu: 200 (1,3 s) | timeout | idem |
| `www.al.mt.gov.br` | Assembleia MT | presença, votações, proposições | 200; VM Magalu: 200 (5 s) | timeout, salvo um nó dos EUA (`us1`, por isso respondia no Actions) | idem; o Actions pode falhar conforme a máquina |
| `alegodigital.al.go.leg.br/spl/`, `portal.al.go.leg.br/deputados` | Assembleia GO | projetos de lei, trâmites (`requerimentos/<id>/tramitacao`) | 200 e 302; VM Magalu: 200 nos dois hosts (0,3 a 1,4 s) | timeout (a falha de TLS no Actions era o mesmo bloqueio) | idem |
| `camara.rio`, `www.cmbh.mg.gov.br`, `www.camarapoa.rs.gov.br` | Câmaras de RJ, BH e Porto Alegre | projetos do prefeito | 200; VM Magalu: BH e Porto Alegre 200 (0,1 e 0,6 s); `camara.rio` 200 pelo túnel, mas na VM o `curl` dá erro de certificado (cadeia incompleta, código 60) | timeout | idem |
| `albalegis.nopapercloud.com.br` | Assembleia BA | votações, presença depois de 18/06/2025, API de dados abertos | 200; VM Magalu: 200 (0,2 s), pelo túnel 1,6 s | Cloudflare 403 | o 403 é regra geográfica, não desafio a robô: do Brasil é acesso comum; idem |
| `sapl.al.rr.leg.br` (`/api/parlamentares/...`) | Assembleia RR | proposições e votações | 200 em `br1`, 403 em `br2`; VM Magalu: 200 na página e na API; 300 requisições seguidas a 1 s de pausa, 300 com 200 (o 403 do `br2` era a faixa dele, não regra geral de datacenter) | 403 | idem; ver se o 403 do `br2` é por IP de datacenter |

### 1.2 Sem resposta por outro motivo

| Host | Área | O que teria | Situação | Próximo passo |
|---|---|---|---|---|
| `api.queridodiario.org.br` | Diários municipais | salário de vereador | timeout daqui; 200 em todos os nós do check-host (2026-12-01) | decidido não fazer por ora |

Responderam daqui em 2026-12-01 e saíram da lista: `www.almg.gov.br` e `dadosabertos.almg.gov.br` (MG), `servicodados.ibge.gov.br`, `dados.rs.gov.br` (diárias do RS), `dados.ba.gov.br`, Planalto (`ccivil_03/.../D11401.htm`).

### 1.3 Bloqueio de WAF, Cloudflare ou 403

| Host | Área | O que teria | Situação | Próximo passo |
|---|---|---|---|---|
| `transparencia.assembleia.pr.leg.br/api/dispensas` | Assembleia PR | dispensas de licitação | 404 em todos os nós (2026-12-01): a rota mudou | achar o caminho novo pela página |
| Pautas do PR (listagem) | Assembleia PR | "na pauta desta semana" | 403 desde 2026-11-09, também no Actions | retestar; dados parados |
| Tribunais superiores e TCU | Tribunais superiores e TCU | lista oficial de ministros | 2026-12-01: STF (`verTexto.asp?servico=sobreStfComposicao...`) dá 200 sem os nomes no HTML; TCU (`/institucional/ministros/`) é página montada por JavaScript; TST: desafio do AWS WAF em todo nó; `www.tse.jus.br`: 403 daqui, irregular nos nós | seguem pela Wikipédia; o Wikidata foi testado e descartado (ver `URLS_SEM_ACESSO.md`) |
| `www.in.gov.br` (busca, `leiturajornal`, base de dados) | DOU | nomeação e exoneração de ministros, atos assinados, ministros anteriores | "Request Rejected" daqui (2026-12-01); 200 em `br1`, `br2` e `pt1` sem conferir o corpo; VM Magalu (2026-12-04): sem "Request Rejected", raiz 200, mas `/leiturajornal` e `/consulta/-/buscar/dou` dão 404 (rota) | achar a rota certa pela saída no Brasil; senão INLABS (cadastro do usuário) |
| `divulgacandcontas.tse.jus.br` | TSE | só link | 403 a cliente automatizado | nada (funciona no navegador) |
| Câmaras de Cuiabá, São Luís e Vitória | Câmaras das capitais | projetos do prefeito | "Request Rejected" ou 403 (Cloudflare), também com Firefox automatizado | retestar pela saída no Brasil; senão pedir à Casa |

URLs que já têm alternativa em uso (DF, STJ, STM, e-Agendas, ObrasGov): `URLS_SEM_ACESSO.md`.

### 1.4 Captcha, login ou token

| Host | Área | O que teria | Situação | Próximo passo |
|---|---|---|---|---|
| `api-transparencia.al.rn.leg.br` | Assembleia RN | cota (CEAP), gabinete, remuneração, verba, regras | token Bearer embutido no JS do site | aguarda decisão do usuário |
| `consultas.assembleia.pr.leg.br` (ressarcimento), `/api/rreo`, `/api/gestao_fiscal` | Assembleia PR | ressarcimento por deputado, RREO, gestão fiscal | reCAPTCHA / 403 | e-SIC da ALEP; não contornar |
| `sgpl.consulta.al.ms.gov.br` | Assembleia MS | proposições e votações | captcha | pedir à Casa |
| `legis.alepe.pe.gov.br` | Assembleia PE | presença, votações nominais | só com login | não são públicas |
| Curitiba (SPL II), Campo Grande, Florianópolis | Câmaras das capitais | projetos do prefeito | CAPTCHA no login ou desafio reCAPTCHA | pedir à Casa |
| Teresina (`protocolo.cmteresina.pi.gov.br`) | Câmara da capital | projetos do prefeito | pede número do processo e senha; transparência 404 | — |
| INLABS (`inlabs.in.gov.br`) | DOU | atos de ministros | cadastro do usuário | depende do usuário |
| `dados.gov.br` (CKAN) | catálogo federal | descoberta de bases | 401 (token) | só serve para descobrir bases |
| `docigp.alerj.rj.gov.br/transparencia` | Assembleia RJ | verba de gabinete por deputado | aplicação com login e consulta, não explorada | explorar no Firefox; senão LAI |

### 1.5 Só em PDF, painel ou quadro (sem arquivo de dados)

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

### 1.6 A fonte responde, mas vem quebrada ou vazia

| Endpoint | Área | Situação | Próximo passo |
|---|---|---|---|
| `transparencia.assembleia.pr.leg.br/api/presenca/mensal` | Assembleia PR | 404 em todo mês testado (2026-10-31) | retestar |
| `webservices.assembleia.pr.leg.br/api/public/proposicao/{código}` | Assembleia PR | HTTP 200 com `ORA-00942` (`sucesso:false`): sem trâmites | revisar a cada trimestre |
| PR `/api/ressarcimento`, `/api/passagens`, `/api/cartoes`, `/api/estoque` | Assembleia PR | vazios ou sem deputado; o coletor avisa (`avisar_publicados`) quando passarem a trazer | esperar o aviso |
| PR `tramites` das proposições | Assembleia PR | vazio nas 3.621 proposições de 2026 | — |
| `almt.eloweb.net` `/verbas`, `/cotas-parlamentares`, `/emendas-parlamentares`; `/servidores` | Assembleia MT | vazios; `/servidores` 404 no Actions (rota mudou ou pede parâmetro); a API respondeu daqui em 2026-11-30 | regravar amostras (`contrato_apis.py --gravar estadual_mt_gabinete` e os outros) |
| SAPL da Câmara de Recife | Câmara da capital | 503 (manutenção) | se voltar, uma linha em `CAMARAS` |
| SAPL de Aracaju (`190.15.122.10:8080/sapl`) | Câmara da capital | 503 na pesquisa | — |
| Câmaras de Belém, Maceió, Macapá, Porto Velho, Fortaleza, Manaus, Palmas | Câmaras das capitais | sem autor do Executivo, lista incompleta, sem API ou sem dados atuais (`capitais_sem_dados.md`) | — |
| SAPL de AL e TO | Assembleias AL e TO | não registram votos nominais (`votacoes.json` vazio) | atas das sessões ou e-SIC |
| SAPL de AL, PI e TO (autor Executivo) | Governo AL, PI e TO | nenhuma matéria do governador encontrada (`governo_<ano>.json` vazio) | conferir como o SAPL registra o autor Executivo nessas Casas |
| Alego, `/api/transparencia/requerimentos` e `remuneracoes` | Assembleia GO | requerimentos só até 2023; remuneração vazia antes de 2026 | — |
| ALEMS, `/consulta-diarias` | Assembleia MS | 2021-2026 só "Não houve despesa" | — |
| Portal da Transparência `/servidores?orgaoServidorExercicio=`, `/convenios` | Ministérios | vazios (filtro a conferir) | conferir filtros |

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
