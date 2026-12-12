# Endpoints usados

Lista de todos os endpoints externos que o projeto consulta. Arquivo gerado por `python -m nucleo.documentar` a partir de `fontes/*.yaml`: não edite à mão.

**Ao criar um endpoint novo, acrescente a fonte em `fontes/<chave>.yaml`** (a URL deve ser concreta e leve) e gere de novo.
Um teste (`tests/test_endpoints_doc.py`) falha se um host usado no código não aparece aqui.

Status (campo `situacao` do registro): ✅ OK (ativa) · ❌ ERRO (instável, fora do ar ou bloqueada).

| Nome | Grupo | URL de teste | Usado em | Status | Verificado em | Detalhe |
|---|---|---|---|---|---|---|
| agendas.cgu_e_agendas | executivo | https://dadosabertos-download.cgu.gov.br/dados_e-agendas/dados_e-agendas.zip (ZIP mensal aberto de ~210 MB, sem chave; teste só com HEAD, sem Range: o WAF responde 405 com captcha) | coleta.executivo.agendas | ✅ OK | — | HTTP 200 (HEAD), Last-Modified 2026-11-01, 49 CSVs mensais |
| brasil-outros.camara.rio | outros | https://camara.rio/ | link de fonte (sem coletor) | ✅ OK | — | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| brasil-outros.sistemas.al.ma.leg.br | outros | https://sistemas.al.ma.leg.br/ | link de fonte (sem coletor) | ✅ OK | — | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| brasil-outros.www.al.ap.gov.br | outros | https://www.al.ap.gov.br/ | link de fonte (sem coletor) | ✅ OK | — | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| brasil-outros.www.al.ap.leg.br | outros | https://www.al.ap.leg.br/ | link de fonte (sem coletor) | ✅ OK | — | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| brasil-outros.www.al.ma.leg.br | outros | https://www.al.ma.leg.br/ | link de fonte (sem coletor) | ✅ OK | — | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| brasil-outros.www.camarapoa.rs.gov.br | outros | https://www.camarapoa.rs.gov.br/ | link de fonte (sem coletor) | ✅ OK | — | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| brasil-outros.www.cmbh.mg.gov.br | outros | https://www.cmbh.mg.gov.br/ | link de fonte (sem coletor) | ✅ OK | — | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| brasil-outros.www.in.gov.br | outros | https://www.in.gov.br/ | link de fonte (sem coletor) | ✅ OK | — | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| calendario.camara_eventos | calendario | https://dadosabertos.camara.leg.br/api/v2/eventos?dataInicio=2026-12-08&dataFim=2026-12-15&itens=100 | coleta.federal.calendario | ✅ OK | — | HTTP 200, application/json |
| calendario.camara_eventos (2) | calendario | https://dadosabertos.camara.leg.br/api/v2/eventos/80000/pauta | coleta.federal.calendario | ✅ OK | — | HTTP 200, application/json |
| calendario.senado_agenda | calendario | https://legis.senado.leg.br/dadosabertos/comissao/agenda/20261209/20261216 | coleta.federal.calendario | ✅ OK | — | HTTP 200, application/json |
| camara-deputados.camara_deputados | camara | https://dadosabertos.camara.leg.br/api/v2/deputados?itens=1 | coleta.camara.deputados | ✅ OK | — | HTTP 200, application/json |
| camara-deputados.camara_deputado | camara | https://dadosabertos.camara.leg.br/api/v2/deputados/204379 | coleta.camara.deputados | ✅ OK | — | HTTP 200, application/json |
| camara-deputados.camara_despesas | camara | https://dadosabertos.camara.leg.br/api/v2/deputados/204379/despesas?ano=2025&itens=1 | coleta.camara.deputados | ✅ OK | — | HTTP 200, application/json |
| camara-deputados.camara_cota_csv | camara | https://www.camara.leg.br/cotas/Ano-2026.csv.zip | coleta.camara.deputados | ✅ OK | — | HTTP 200, application/zip, 4.4 MB |
| camara-deputados.camara_frentes_deputado | camara | https://dadosabertos.camara.leg.br/api/v2/deputados/204379/frentes | coleta.camara.deputados | ✅ OK | — | HTTP 200, application/json |
| camara-deputados.camara_profissoes | camara | https://dadosabertos.camara.leg.br/api/v2/deputados/204379/profissoes | coleta.camara.deputados | ✅ OK | — | HTTP 200, application/json |
| camara-deputados.camara_ocupacoes | camara | https://dadosabertos.camara.leg.br/api/v2/deputados/204379/ocupacoes | coleta.camara.deputados | ✅ OK | — | HTTP 200, application/json |
| camara-deputados.camara_mandatos_externos | camara | https://dadosabertos.camara.leg.br/api/v2/deputados/204379/mandatosExternos | coleta.camara.deputados | ✅ OK | — | HTTP 200, application/json |
| camara-deputados.camara_historico | camara | https://dadosabertos.camara.leg.br/api/v2/deputados/204379/historico | coleta.camara.deputados | ✅ OK | — | HTTP 200, application/json |
| camara-deputados.camara_discursos | camara | https://dadosabertos.camara.leg.br/api/v2/deputados/204379/discursos?itens=2&ordem=DESC&ordenarPor=dataHoraInicio&dataInicio=2023-02-01 | coleta.camara.deputados | ✅ OK | — | HTTP 200, application/json |
| camara-deputados.camara_eventos | camara | https://dadosabertos.camara.leg.br/api/v2/deputados/204379/eventos?itens=2&ordem=DESC&ordenarPor=dataHoraInicio&dataInicio=2023-02-01 | coleta.camara.deputados | ✅ OK | — | HTTP 200, application/json |
| camara-deputados.camara_arquivo_orgaos | camara | https://dadosabertos.camara.leg.br/arquivos/orgaosDeputados/json/orgaosDeputados-L57.json | coleta.camara.deputados | ✅ OK | — | HTTP 200, application/json |
| camara-deputados.camara_blocos | camara | https://dadosabertos.camara.leg.br/api/v2/blocos?idLegislatura=57&itens=100 | coleta.camara.deputados | ✅ OK | — | HTTP 200, application/json |
| camara-deputados.camara_arquivo_eventos | camara | https://dadosabertos.camara.leg.br/arquivos/eventos/json/eventos-2026.json | coleta.camara.deputados | ✅ OK | — | HTTP 200, application/json |
| camara-deputados.camara_arquivo_presenca | camara | https://dadosabertos.camara.leg.br/arquivos/eventosPresencaDeputados/json/eventosPresencaDeputados-2026.json | coleta.camara.deputados | ✅ OK | — | HTTP 200, application/json |
| camara-deputados.camara_portal_pessoal | camara | https://www.camara.leg.br/deputados/204379/pessoal-gabinete | coleta.camara.deputados | ✅ OK | — | — |
| camara-deputados.camara_portal_verba_ano | camara | https://www.camara.leg.br/deputados/204379/verba-gabinete?ano=2025 | coleta.camara.deputados | ✅ OK | — | — |
| camara-deputados.camara_portal_comissoes | camara | https://www.camara.leg.br/deputados/204379/presenca-comissoes/2025 | coleta.camara.deputados | ✅ OK | — | HTTP 200, text/html |
| camara-deputados.camara_portal_presenca | camara | https://www.camara.leg.br/deputados/204379/presenca-plenario/2025 | coleta.camara.deputados | ✅ OK | — | — |
| camara-deputados.camara_portal_recursos | camara | https://www.camara.leg.br/deputados/204379 | coleta.camara.deputados | ✅ OK | — | — |
| camara-proposicoes.camara_arquivo_temas | camara | https://dadosabertos.camara.leg.br/arquivos/proposicoesTemas/json/proposicoesTemas-2025.json | coleta.camara.proposicoes | ✅ OK | — | HTTP 200, application/json |
| camara-proposicoes.camara_arquivo_orientacoes | camara | https://dadosabertos.camara.leg.br/arquivos/votacoesOrientacoes/json/votacoesOrientacoes-2026.json | coleta.camara.proposicoes | ✅ OK | — | HTTP 200, application/json |
| camara-proposicoes.camara_arquivo_votacoes_proposicoes | camara | https://dadosabertos.camara.leg.br/arquivos/votacoesProposicoes/json/votacoesProposicoes-2025.json | coleta.camara.proposicoes | ✅ OK | — | HTTP 200, application/json |
| camara-proposicoes.camara_proposicoes | camara | https://dadosabertos.camara.leg.br/api/v2/proposicoes?siglaTipo=PL&ano=2025&itens=1 | coleta.camara.proposicoes | ✅ OK | — | HTTP 200, application/json |
| camara-proposicoes.camara_proposicao | camara | https://dadosabertos.camara.leg.br/api/v2/proposicoes/2270800 | coleta.camara.proposicoes | ✅ OK | — | HTTP 200, application/json |
| camara-proposicoes.camara_autores | camara | https://dadosabertos.camara.leg.br/api/v2/proposicoes/2270800/autores | coleta.camara.proposicoes | ✅ OK | — | HTTP 200, application/json |
| camara-proposicoes.camara_tramitacoes | camara | https://dadosabertos.camara.leg.br/api/v2/proposicoes/2270800/tramitacoes | coleta.camara.proposicoes | ✅ OK | — | HTTP 200, application/json |
| camara-proposicoes.camara_relacionadas | camara | https://dadosabertos.camara.leg.br/api/v2/proposicoes/2270800/relacionadas | coleta.camara.proposicoes | ✅ OK | — | HTTP 200, application/json |
| camara-proposicoes.camara_votacoes | camara | https://dadosabertos.camara.leg.br/api/v2/votacoes?dataInicio=2025-03-01&dataFim=2025-03-31&itens=1 | coleta.camara.proposicoes | ✅ OK | — | HTTP 200, application/json |
| camara-proposicoes.camara_votacao | camara | https://dadosabertos.camara.leg.br/api/v2/votacoes/2442848-52 | coleta.camara.proposicoes | ✅ OK | — | HTTP 200, application/json |
| camara-proposicoes.camara_votos | camara | https://dadosabertos.camara.leg.br/api/v2/votacoes/2442848-52/votos | coleta.camara.proposicoes | ✅ OK | — | HTTP 200, application/json |
| camara-proposicoes.camara_proposicao_busca | camara | https://dadosabertos.camara.leg.br/api/v2/proposicoes?siglaTipo=PLP&numero=299&ano=2026 | coleta.camara.proposicoes | ✅ OK | — | HTTP 200, application/json |
| camara-proposicoes.camara_ex_deputado | camara | https://dadosabertos.camara.leg.br/api/v2/deputados/220645 | coleta.camara.proposicoes | ✅ OK | — | HTTP 200, application/json |
| camara-proposicoes.camara_ex_deputado (2) | camara | https://dadosabertos.camara.leg.br/api/v2/deputados/220645/historico | coleta.camara.proposicoes | ✅ OK | — | HTTP 200, application/json |
| emendas.portal_transparencia_emendas | emendas | https://api.portaldatransparencia.gov.br/api-de-dados/emendas?ano=2024&pagina=1 (exige chave) | coleta.federal.emendas | ✅ OK | — | — |
| emendas.portal_transparencia_emendas_consulta | emendas | https://portaldatransparencia.gov.br/emendas/consulta | coleta.federal.emendas | ✅ OK | — | — |
| estaduais-ba.ba_deputados | estaduais | https://www.al.ba.gov.br/deputados/deputados-estaduais | coleta.estaduais.ba | ✅ OK | — | HTTP 200, text/html, 105 KB |
| estaduais-ba.ba_dados_emendas | estaduais | https://dados.ba.gov.br/dataset/emendas-parlamentares | coleta.estaduais.ba | ❌ ERRO | — | SSLError: HTTPSConnectionPool(host='dados.ba.gov.br', port=443): Max retries exceeded with url: /dataset/emend |
| estaduais-ba.ba_dados_emendas (2) | estaduais | https://dados.ba.gov.br/api/3/action/package_show?id=emendas-parlamentares | coleta.estaduais.ba | ❌ ERRO | — | SSLError: HTTPSConnectionPool(host='dados.ba.gov.br', port=443): Max retries exceeded with url: /dataset/emend |
| estaduais-ba.ba_sessoes | estaduais | https://www.al.ba.gov.br/atividade-legislativa/sessoes-plenarias?dataInicio=2025-06-01&dataFim=2025-06-30&page=0 | coleta.estaduais.ba | ✅ OK | — | Lista de sessões plenárias (HTML); cada linha traz o link `/atividade-legislativa/frequencia-sessao/<id>` |
| estaduais-ba.ba_proposicoes | estaduais | https://www.al.ba.gov.br/atividade-legislativa-nova/proposicoes | coleta.estaduais.ba | ✅ OK | — | Lista por tipo (PL, PLC, PEC, PDL, PRS) com filtro de datas e a página de cada proposição (autor, ementa, tramitação) |
| estaduais-ba.ba_proposicoes (2) | estaduais | https://www.al.ba.gov.br/atividade-legislativa-nova/proposicao/PL.-25662-2025 | coleta.estaduais.ba | ✅ OK | — | Lista por tipo (PL, PLC, PEC, PDL, PRS) com filtro de datas e a página de cada proposição (autor, ementa, tramitação) |
| estaduais-ba.ba_frequencia | estaduais | https://www.al.ba.gov.br/atividade-legislativa/frequencia-sessao/6420 | coleta.estaduais.ba | ✅ OK | — | Presença (Sim/Não) por deputado em cada sessão, de 2021 a 18/06/2025; depois a ALBA migrou para o NoPaper (403) |
| estaduais-ba.ba_verbas | estaduais | https://www.al.ba.gov.br/transparencia/verbas-idenizatorias-excel?ano=2026 | coleta.estaduais.ba | ✅ OK | — | Planilha anual (.xlsx) da verba indenizatória por deputado; a página `/transparencia/verbas-idenizatorias?ano=<ano>` é o link de cada lançamento |
| estaduais-ba.ba_contratos | estaduais | https://www.al.ba.gov.br/transparencia/contratos-convenios?dataInicio=2023-01-01&dataFim=2026-12-31&page=0&size=200 | coleta.estaduais.ba | ✅ OK | — | Contratos do órgão (HTML, sem CNPJ: só nome da empresa); detalhe em `/detalhar/<id>` |
| estaduais-ba.ba_verbas_regula | estaduais | https://www.al.ba.gov.br/transparencia/verbas-regula | coleta.estaduais.ba | ✅ OK | — | Normas da verba indenizatória em PDF (`/fserver/...pdf`), só como link |
| estaduais-ba.albalegis.nopapercloud.com.br | estaduais | https://albalegis.nopapercloud.com.br/ | coleta.estaduais.ba | ✅ OK | — | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| estaduais-ce.ce_deputados | estaduais | https://www.al.ce.gov.br/deputados | coleta.estaduais.ce | ✅ OK | — | HTTP 200, text/html, 20 KB |
| estaduais-ce.ce_proposicoes | estaduais | https://www2.al.ce.gov.br/legislativo/proposicoes/numero.php | coleta.estaduais.ce | ✅ OK | — | HTTP 200, text/html, 0 KB |
| estaduais-ce.ce_transparencia | estaduais | https://transparencia.al.ce.gov.br | coleta.estaduais.ce | ✅ OK | — | HTTP 200, text/html |
| estaduais-ce.ce_transparencia (2) | estaduais | https://transparencia.al.ce.gov.br/despesas/verba-desempenho-parlamentar | coleta.estaduais.ce | ✅ OK | — | HTTP 200, text/html |
| estaduais-ce.ce_transparencia (3) | estaduais | https://transparencia.al.ce.gov.br/gestao-de-pessoas/pessoal | coleta.estaduais.ce | ✅ OK | — | HTTP 200, text/html |
| estaduais-ce.ce_transparencia (4) | estaduais | https://transparencia.al.ce.gov.br/despesas/despesas-diarias | coleta.estaduais.ce | ✅ OK | — | HTTP 200, text/html |
| estaduais-ce.ce_transparencia (5) | estaduais | https://transparencia.al.ce.gov.br/api/contratos | coleta.estaduais.ce | ✅ OK | — | HTTP 200, text/html |
| estaduais-df.df_tse | estaduais | https://divulgacandcontas.tse.jus.br/divulga/#/home | coleta.estaduais.df | ✅ OK | — | eleitos de 2022 (cargo DEPUTADO DISTRITAL), lidos da base do coletor do TSE |
| estaduais-df.df_ckan_verbas | estaduais | https://dados.cl.df.gov.br/api/3/action/package_show?id=verbas-indenizatorias | coleta.estaduais.df | ✅ OK | — | — |
| estaduais-df.df_ckan_servidores | estaduais | https://dados.cl.df.gov.br/api/3/action/package_show?id=relacao-nominal-de-deputados-e-servidores | coleta.estaduais.df | ✅ OK | — | — |
| estaduais-df.df_ckan_contratos | estaduais | https://dados.cl.df.gov.br/api/3/action/package_show?id=contratos-atas-de-registro-de-preco-acordos-e-convenios | coleta.estaduais.df | ✅ OK | — | — |
| estaduais-df.df_ckan_licitacoes | estaduais | https://dados.cl.df.gov.br/api/3/action/package_show?id=licitacoes | coleta.estaduais.df | ✅ OK | — | — |
| estaduais-df.df_ple_proposicoes | estaduais | https://ple.cl.df.gov.br/pleservico/api/public/tipo-proposicao/ativas | coleta.estaduais.df | ✅ OK | — | — |
| estaduais-df.df_ple_proposicoes (2) | estaduais | https://ple.cl.df.gov.br/pleservico/api/public/proposicao/filter | coleta.estaduais.df | ✅ OK | — | — |
| estaduais-es.es_deputados | estaduais | https://divulgacandcontas.tse.jus.br/divulga/#/home | coleta.estaduais.es | ✅ OK | — | Eleitos de 2022 a deputado estadual, lidos da base do coletor tse-eleitos (sem requisição neste coletor); a ficha de cada um está na página de candidaturas do TSE |
| estaduais-es.es_dados_despesas | estaduais | https://dados.es.gov.br/api/3/action/package_show?id=portal-da-transparencia-despesas-execucao-orcamentaria-e-financeira | coleta.estaduais.es | ✅ OK | — | HTTP 200, application/json, 87 KB |
| estaduais-es.www.al.es.gov.br | estaduais | https://www.al.es.gov.br/ | coleta.estaduais.es | ✅ OK | — | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| estaduais-es.www3.al.es.gov.br | estaduais | https://www3.al.es.gov.br/ | coleta.estaduais.es | ✅ OK | — | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| estaduais-go.go_portal | estaduais | https://portal.al.go.leg.br/deputados/em-exercicio | coleta.estaduais.go | ✅ OK | — | HTTP 200, text/html |
| estaduais-go.go_transparencia | estaduais | https://transparencia.al.go.leg.br/api/transparencia/verbas_indenizatorias?ano=2026&mes=8 | coleta.estaduais.go | ✅ OK | — | HTTP 200, application/json; responde 403 a rajadas (o coletor espera e repete) |
| estaduais-go.alegodigital.al.go.leg.br | estaduais | https://alegodigital.al.go.leg.br/ | coleta.estaduais.go | ✅ OK | — | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| estaduais-mg.mg_site | estaduais | https://www.almg.gov.br/transparencia/prestacao-de-contas/deputados/verba-indenizatoria/ | coleta.estaduais.mg | ❌ ERRO | — | ConnectTimeout: HTTPSConnectionPool(host='www.almg.gov.br', port=443): Max retries exceeded with url: /transparencia |
| estaduais-mg.mg_dadosabertos | estaduais | https://dadosabertos.almg.gov.br/api/v2 | coleta.estaduais.mg | ❌ ERRO | — | ConnectTimeout: HTTPSConnectionPool(host='dadosabertos.almg.gov.br', port=443): Max retries exceeded with url: /api/ |
| estaduais-ms.ms_tse | estaduais | https://divulgacandcontas.tse.jus.br/divulga/#/home | coleta.estaduais.ms | ✅ OK | — | eleitos de 2022 (cargo DEPUTADO ESTADUAL), lidos da base do coletor do TSE |
| estaduais-ms.ms_transparencia | estaduais | https://transparencia2.al.ms.gov.br | coleta.estaduais.ms | ✅ OK | — | HTTP 200, text/html, 9 KB |
| estaduais-ms.ms_pauta | estaduais | https://al.ms.gov.br/Pauta | coleta.estaduais.ms | ✅ OK | — | HTTP 200, text/html |
| estaduais-ms.ms_transparencia_antigo | estaduais | https://www.transparencia.al.ms.gov.br/pages/index.php/gerdocumento/1201 | coleta.estaduais.ms | ✅ OK | — | HTTP 200, text/html |
| estaduais-mt.mt_site | estaduais | https://www.al.mt.gov.br | coleta.estaduais.mt | ❌ ERRO | — | ConnectTimeout: HTTPSConnectionPool(host='www.al.mt.gov.br', port=443): Max retries exceeded with url: / (Caused by |
| estaduais-mt.mt_eloweb | estaduais | https://almt.eloweb.net/portaltransparencia/1/ | coleta.estaduais.mt | ✅ OK | — | HTTP 200, text/html |
| estaduais-mt.mt_eloweb_contratos | estaduais | https://almt.eloweb.net/portaltransparencia-api/api/contratos/ultimas-atualizacoes | coleta.estaduais.mt | ✅ OK | — | API do portal (cabeçalhos `entidade: 1`, `exercicio`): /servidores?lotacao=GAB, /contratos, /contratos/arquivos, /files/arquivo/{id}, /publicacoes |
| estaduais-pa.pa_alepa | estaduais | https://alepa.pa.gov.br/Transparencia/FrequenciaSessoes | coleta.estaduais.pa | ✅ OK | — | HTTP 200, text/html, 124 KB |
| estaduais-pa.pa_sigep | estaduais | https://sigep.alepa.pa.gov.br/transp/frame_verbagabinete.php | coleta.estaduais.pa | ✅ OK | — | HTTP 200, text/html, 6 KB |
| estaduais-pa.pa_sigep_pessoal | estaduais | https://sigep.alepa.pa.gov.br/transp/downloadcsvpessoal.php?nb=&cb=&lt=GAB.+DEP.+GUSTAVO+SEFER | coleta.estaduais.pa | ✅ OK | — | HTTP 200, text/csv, 18 KB |
| estaduais-pa.pa_sigep_servidores | estaduais | https://sigep.alepa.pa.gov.br/transp/frame_servidores.php | coleta.estaduais.pa | ✅ OK | — | HTTP 200, text/html, 10 KB |
| estaduais-pa.pa_quartertec | estaduais | https://alepa.quartertec.com.br/api/dashboard/data?dashboardId=dashboard57&parameters=%5B%7B%22name%22%3A%22CPF_Deputados%22%2C%22value%22%3A%227BD68C11-DC21-4571-8EF6-AAB6E15355EF%22%2C%22type%22%3A%22System.String%22%2C%22allowMultiselect%22%3Atrue%2C%22selectAll%22%3Atrue%7D%5D&itemId=gridDashboardItem2&query=%7B%22Filter%22%3A%5B%7B%22dimensions%22%3A%5B%7B%22%40ItemType%22%3A%22Dimension%22%2C%22%40DataMember%22%3A%22Ano%22%2C%22%40DefaultId%22%3A%22DataItem0%22%2C%22NumericFormat%22%3A%7B%22%40FormatType%22%3A%22General%22%7D%2C%22%40SortOrder%22%3A%22Descending%22%7D%5D%2C%22values%22%3A%5B%5B2026%5D%5D%7D%5D%7D | coleta.estaduais.pa | ✅ OK | — | HTTP 200, application/json, 45 KB |
| estaduais-pa.pa_quartertec_diarias | estaduais | https://alepa.quartertec.com.br/api/dashboard/data?dashboardId=dashboard58&parameters=%5B%7B%22name%22%3A%22CPF_Deputados%22%2C%22value%22%3A%227BD68C11-DC21-4571-8EF6-AAB6E15355EF%22%2C%22type%22%3A%22System.String%22%2C%22allowMultiselect%22%3Atrue%2C%22selectAll%22%3Atrue%7D%5D&itemId=gridDashboardItem2&query=%7B%22Filter%22%3A%5B%7B%22dimensions%22%3A%5B%7B%22%40ItemType%22%3A%22Dimension%22%2C%22%40DataMember%22%3A%22Ano%22%2C%22%40DefaultId%22%3A%22DataItem0%22%2C%22NumericFormat%22%3A%7B%22%40FormatType%22%3A%22General%22%7D%2C%22%40SortOrder%22%3A%22Descending%22%7D%5D%2C%22values%22%3A%5B%5B2026%5D%5D%7D%5D%7D | coleta.estaduais.pa | ✅ OK | — | HTTP 200, application/json, 45 KB |
| estaduais-pa.pa_votacoes_nominais | estaduais | https://alepa.pa.gov.br/Legislativo/VotacoesNominais | coleta.estaduais.pa | ✅ OK | — | HTTP 200, text/html |
| estaduais-pa.pa_votacao_nominal_detalhe | estaduais | https://alepa.pa.gov.br/Legislativo/DetalhesVotacaoNominal?IdProposicao=16339&IdVotacao=8869 | coleta.estaduais.pa | ✅ OK | — | HTTP 200, text/html, 96 KB |
| estaduais-pa.pa_normas | estaduais | https://bancodeleis.alepa.pa.gov.br/api/leis.php?ano=2026&tipo=4&numero=&q= | coleta.estaduais.pa | ✅ OK | — | HTTP 200, application/json, 4 KB |
| estaduais-pa.pa_pautas | estaduais | https://alepa.pa.gov.br/Legislativo/Pautas | coleta.estaduais.pa | ✅ OK | — | HTTP 200, text/html |
| estaduais-pa.pa_atas | estaduais | https://alepa.pa.gov.br/Legislativo/Atas | coleta.estaduais.pa | ✅ OK | — | HTTP 200, text/html |
| estaduais-pa.pa_contratos | estaduais | https://alepa.quartertec.com.br/api/dashboard/data?dashboardId=dashboard52&itemId=gridDashboardItem1&parameters=%5B%5D&query=%7B%7D | coleta.estaduais.pa | ✅ OK | — | HTTP 200, application/json, 45 KB |
| estaduais-pa.pa_licitacoes | estaduais | https://alepa.quartertec.com.br/api/dashboard/data?dashboardId=dashboard59&itemId=gridDashboardItem2&parameters=%5B%5D&query=%7B%7D | coleta.estaduais.pa | ✅ OK | — | HTTP 200, application/json, 45 KB |
| estaduais-pe.pe_dadosabertos | estaduais | https://dadosabertos.alepe.pe.gov.br/api/v1/parlamentares/ | coleta.estaduais.pe | ✅ OK | — | HTTP 200, application/json, 2 KB |
| estaduais-pe.pe_transparencia | estaduais | https://transparencia.alepe.pe.gov.br/financas/verbas-indenizatorias | coleta.estaduais.pe | ✅ OK | — | HTTP 200, text/html, 0 KB |
| estaduais-pe.pe_legis | estaduais | https://legis.alepe.pe.gov.br | coleta.estaduais.pe | ✅ OK | — | HTTP 200, text/html, 144 KB |
| estaduais-pe.pe_deputados | estaduais | https://www.alepe.pe.gov.br/servicos/transparencia/dep/deputados.php?leg=-16 | coleta.estaduais.pe | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_site | estaduais | https://www.assembleia.pr.leg.br/deputados/conheca | coleta.estaduais.pr | ✅ OK | — | HTTP 200, text/html |
| estaduais-pr.pr_transparencia | estaduais | https://transparencia.assembleia.pr.leg.br/api/remuneracao/meses?ano=2026 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_transparencia (2) | estaduais | https://transparencia.assembleia.pr.leg.br/api/remuneracao/recente | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_transparencia (3) | estaduais | https://transparencia.assembleia.pr.leg.br/legislacao/atos-normativos-proprios/ressarcimento-atividade-parlamentar | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_webservices | estaduais | http://webservices.assembleia.pr.leg.br/api/public/proposicao/campos | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_consultas | estaduais | https://consultas.assembleia.pr.leg.br/#/pesquisa-legislativa | coleta.estaduais.pr | ✅ OK | — | HTTP 200, text/html, 1 KB |
| estaduais-pr.pr_t_diarias | estaduais | https://transparencia.assembleia.pr.leg.br/api/diarias/meses?ano=2026 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_diarias (2) | estaduais | https://transparencia.assembleia.pr.leg.br/api/diarias?ano=2026&mes=10 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_presenca | estaduais | https://transparencia.assembleia.pr.leg.br/api/presenca/ano?ano=2026 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_votacoes_meses | estaduais | https://transparencia.assembleia.pr.leg.br/api/votacoes/meses?ano=2026 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_votacoes_datas | estaduais | https://transparencia.assembleia.pr.leg.br/api/votacoes/datas?ano=2026&mes=10 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_votacoes_sessoes | estaduais | https://transparencia.assembleia.pr.leg.br/api/votacoes/sessoes?ano=2026&mes=10&data=2026-10-01 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_votacoes_itens | estaduais | https://transparencia.assembleia.pr.leg.br/api/votacoes?ano=2026&mes=10&data=2026-10-01&sessao=2116 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_votacoes_zip | estaduais | https://transparencia.assembleia.pr.leg.br/api/votacoes/dados-abertos?sessao=1700 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_storage_votacao | estaduais | https://storage2.assembleia.pr.leg.br/file/public-media/transparencia/sessoes/2026/dados_abertos_32_SESS_O_ORDIN_RIA_1700.zip | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/zip, 57 KB |
| estaduais-pr.pr_t_pautas | estaduais | https://transparencia.assembleia.pr.leg.br/plenario/pautas/ordem-do-dia/ajax | coleta.estaduais.pr | ✅ OK | — | Pautas do plenário, da CCJ e das comissões e atas (JSON paginado por data_inicio, data_fim e page); os PDFs saem de storage2 |
| estaduais-pr.pr_storage_pautas | estaduais | https://storage2.assembleia.pr.leg.br/file/public-media/ccj/mw0r3br9_1d57.pdf | coleta.estaduais.pr | ✅ OK | — | HTTP 200, PDF com texto (pauta), 270 KB |
| estaduais-pr.pr_t_ressarcimento_meses | estaduais | https://transparencia.assembleia.pr.leg.br/api/ressarcimento/meses?ano=2026 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_passagens_meses | estaduais | https://transparencia.assembleia.pr.leg.br/api/passagens/meses?ano=2026 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_passagens | estaduais | https://transparencia.assembleia.pr.leg.br/api/passagens?ano=2026&mes=10 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_cartoes | estaduais | https://transparencia.assembleia.pr.leg.br/api/cartoes?ano=2026&mes=10&tipo=1 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_estoque_meses | estaduais | https://transparencia.assembleia.pr.leg.br/api/estoque/meses?ano=2026 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_contratos | estaduais | https://transparencia.assembleia.pr.leg.br/compras-e-licitacoes/contratos/contratos | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_contratos (2) | estaduais | https://transparencia.assembleia.pr.leg.br/compras-e-licitacoes/contratos/contratos?ano=2026&page=1 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_atas_adesao_meses | estaduais | https://transparencia.assembleia.pr.leg.br/api/atas-adesao/meses?ano=2026 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_atas_adesao_meses (2) | estaduais | https://transparencia.assembleia.pr.leg.br/api/atas-adesao?ano=2026 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_atas_registro_meses | estaduais | https://transparencia.assembleia.pr.leg.br/api/atas-registro-preco/meses?ano=2026 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-pr.pr_t_atas_registro_meses (2) | estaduais | https://transparencia.assembleia.pr.leg.br/api/atas-registro-preco?ano=2026 | coleta.estaduais.pr | ✅ OK | — | HTTP 200, application/json |
| estaduais-rj.rj_deputados | estaduais | https://divulgacandcontas.tse.jus.br/divulga/#/home | coleta.estaduais.rj | ✅ OK | — | Eleitos de 2022 a deputado estadual, lidos da base do coletor tse-eleitos (sem requisição neste coletor); a ficha de cada um está na página de candidaturas do TSE |
| estaduais-rj.rj_transparencia | estaduais | https://transparencia.alerj.rj.gov.br/section/report/121 | coleta.estaduais.rj | ✅ OK | — | HTTP 200, text/html |
| estaduais-rj.rj_ordemdia | estaduais | https://alerjln1.alerj.rj.gov.br/ordemdia.nsf/presint?OpenForm | coleta.estaduais.rj | ✅ OK | — | HTTP 200, text/html |
| estaduais-rj.rj_contlei | estaduais | http://alerjln1.alerj.rj.gov.br/contlei.nsf/LeiOrdInt?OpenForm | coleta.estaduais.rj | ✅ OK | — | HTTP 200, text/html. Normas com autoria: LeiOrdInt, LeiCompInt, DecretoInt, ResolucaoInt; busca `/contlei.nsf/<visão>?SearchView&Query=<ano>&SearchMax=0&SearchOrder=4` (teto de 1000 linhas). Start, Count e ResortAscending derrubam a conexão |
| estaduais-rj.rj_scpro | estaduais | http://alerjln1.alerj.rj.gov.br/scpro2327.nsf/Internet/PropInt?OpenForm | coleta.estaduais.rj | ✅ OK | — | HTTP 200, text/html. Proposições: busca por deputado na visão 02ac6f279b568e24832566ec0018d839 (uma linha por autor); listas LeiInt, LeiCompInt, EmendaInt, DecretoInt, ResolucaoInt, IndLegInt (15 mais novos) |
| estaduais-rj.rj_atas_comissoes | estaduais | http://alerjln1.alerj.rj.gov.br/compcom.nsf/AtasInt?OpenForm | coleta.estaduais.rj | ✅ OK | — | HTTP 200, text/html. Atas das comissões permanentes; busca por ano na visão e36c0566701326d503256810007413ca |
| estaduais-rj.rj_atas_temporarias | estaduais | http://alerjln1.alerj.rj.gov.br/comtemp.nsf/AtasInt?OpenForm | coleta.estaduais.rj | ✅ OK | — | HTTP 200, text/html. Atas das comissões temporárias; busca por ano na visão 0d034cff75b288de03256bb1005be7f8 |
| estaduais-rj.rj_pauta_plenaria | estaduais | http://alerjln1.alerj.rj.gov.br/ordemdia.nsf/OrdemInt?OpenForm | coleta.estaduais.rj | ✅ OK | — | HTTP 200, text/html. Pauta de cada sessão plenária (só o link); busca por ano na visão c97e97dc1275d92503256bac007254ea |
| estaduais-rj.rj_pauta_documento | estaduais | http://alerjln1.alerj.rj.gov.br/ordemdia.nsf/c97e97dc1275d92503256bac007254ea/d0872c36b711160a03258ebc00751617?OpenDocument | coleta.estaduais.rj | ✅ OK | — | HTTP 200, text/html (ISO-8859-1). Ordem do Dia de uma sessão; os itens numerados dão os projetos da pauta |
| estaduais-rj.rj_contratos | estaduais | https://transparencia.alerj.rj.gov.br/section/report/118 | coleta.estaduais.rj | ✅ OK | — | HTTP 200, text/html. Relatório anual de contratos em PDF, lido com pypdf (CNPJ, nome e valor) |
| estaduais-rj.rj_atas_registro | estaduais | https://transparencia.alerj.rj.gov.br/section/report/51 | coleta.estaduais.rj | ✅ OK | — | HTTP 200, text/html. Atas de registro de preços em PDF (só o link) |
| estaduais-rn.rn_api_transparencia | estaduais | https://api-transparencialegislativa.al.rn.leg.br/elegis-api-transp-legislativa/parlamentar | coleta.estaduais.rn | ✅ OK | — | HTTP 200, application/json, 32 KB |
| estaduais-rn.rn_transparencia_verbas | estaduais | https://transparencia.al.rn.leg.br/verbas | coleta.estaduais.rn | ✅ OK | — | HTTP 200, text/html |
| estaduais-rn.rn_transparencia_legislativa | estaduais | https://transparencialegislativa.al.rn.leg.br | coleta.estaduais.rn | ✅ OK | — | HTTP 200, text/html |
| estaduais-rn.rn_pncp | estaduais | https://pncp.gov.br/api/consulta/v1/contratos?dataInicial=20260101&dataFinal=20261231&cnpjOrgao=08493371000164&pagina=1&tamanhoPagina=10 | coleta.estaduais.rn | ✅ OK | — | API federal aberta; contratos e atas (`/atas?cnpj=`) do CNPJ da ALRN, janela máxima de 365 dias, 429 se houver muitas requisições seguidas |
| estaduais-rn.rn_legisvideos | estaduais | https://api-legisvideos.al.rn.leg.br/video/ata/34214e4cd2c6d02887da552b1b84a310 | coleta.estaduais.rn | ✅ OK | — | Link da ata da sessão plenária (o hash vem de legis-videos/reuniao/<id> na API legislativa); só o link é guardado |
| estaduais-rr.rr_deputados | estaduais | https://al.rr.leg.br/deputados-estaduais-2023/ | coleta.estaduais.rr | ✅ OK | — | HTTP 200, text/html, 35 KB |
| estaduais-rr.rr_sapl | estaduais | https://sapl.al.rr.leg.br | coleta.estaduais.rr | ❌ ERRO | — | HTTP 403 |
| estaduais-rr.rr_transparencia | estaduais | https://transparencia.al.rr.leg.br | coleta.estaduais.rr | ✅ OK | — | HTTP 200, text/html |
| estaduais-rr.rr_gestao_pessoal | estaduais | https://transparencia.al.rr.leg.br/execucao-orcamentaria-e-financeira/gestao-de-pessoal-a-partir-de-set25/ | coleta.estaduais.rr | ✅ OK | — | HTTP 200, lista WPDF; CONSULTA SERVIDORES.xlsx mensal (gabinete) |
| estaduais-rr.rr_contratos | estaduais | https://transparencia.al.rr.leg.br/execucao-orcamentaria-e-financeira/contratos-a-partir-de-out25/ | coleta.estaduais.rr | ✅ OK | — | HTTP 200, lista WPDF; pastas por processo com PDFs |
| estaduais-rr.rr_licitacoes | estaduais | https://transparencia.al.rr.leg.br/execucao-orcamentaria-e-financeira/licitacoes-a-partir-de-out25/ | coleta.estaduais.rr | ✅ OK | — | HTTP 200, lista WPDF; XLSX mensal de licitações e contratações diretas |
| estaduais-rr.rr_pncp | estaduais | https://pncp.gov.br/api/consulta/v1/contratos?dataInicial=20260101&dataFinal=20261231&cnpjOrgao=34808220000168&pagina=1&tamanhoPagina=10 | coleta.estaduais.rr | ✅ OK | — | API federal aberta; fornecedor, CNPJ e valor dos contratos do órgão, janela máxima de 365 dias, 429 se houver muitas requisições seguidas |
| estaduais-rs.rs_deputados | estaduais | https://divulgacandcontas.tse.jus.br/divulga/#/home | coleta.estaduais.rs | ✅ OK | — | Eleitos de 2022 a deputado estadual, lidos da base do coletor tse-eleitos (sem requisição neste coletor); a ficha de cada um está na página de candidaturas do TSE |
| estaduais-rs.rs_dados_diarias | estaduais | https://dados.rs.gov.br/api/3/action/package_show?id=diarias-do-estado | coleta.estaduais.rs | ❌ ERRO | — | ReadTimeout: HTTPSConnectionPool(host='dados.rs.gov.br', port=443): Read timed out. (read timeout=60) |
| estaduais-rs.rs_transparencia_diarias | estaduais | https://www.transparencia.rs.gov.br/relatorios/externo/diarias-assembleia/dados/ | coleta.estaduais.rs | ✅ OK | — | HTTP 200, text/html |
| estaduais-rs.ww4.al.rs.gov.br | estaduais | https://ww4.al.rs.gov.br/ | coleta.estaduais.rs | ✅ OK | — | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| estaduais-rs.www.al.rs.gov.br | estaduais | https://www.al.rs.gov.br/ | coleta.estaduais.rs | ✅ OK | — | só responde a IP do Brasil (HOSTS_SO_BRASIL) |
| estaduais-sapl.sapl_estadual_PB | estaduais | https://sapl.al.pb.leg.br/api/parlamentares/legislatura/?page_size=1 | coleta.estaduais.sapl | ✅ OK | — | HTTP 200, application/json, 0 KB |
| estaduais-sapl.sapl_estadual_AM | estaduais | https://sapl.al.am.leg.br/api/parlamentares/legislatura/?page_size=1 | coleta.estaduais.sapl | ✅ OK | — | HTTP 200, application/json, 0 KB |
| estaduais-sapl.sapl_estadual_AL | estaduais | https://sapl.al.al.leg.br/api/parlamentares/legislatura/?page_size=1 | coleta.estaduais.sapl | ✅ OK | — | HTTP 200, application/json, 0 KB |
| estaduais-sapl.sapl_estadual_RO | estaduais | https://sapl.al.ro.leg.br/api/parlamentares/legislatura/?page_size=1 | coleta.estaduais.sapl | ✅ OK | — | HTTP 200, application/json, 0 KB |
| estaduais-sapl.sapl_estadual_AC | estaduais | https://sapl.al.ac.leg.br/api/parlamentares/legislatura/?page_size=1 | coleta.estaduais.sapl | ✅ OK | — | HTTP 200, application/json, 0 KB |
| estaduais-sapl.sapl_estadual_PI | estaduais | https://sapl.al.pi.leg.br/api/parlamentares/legislatura/?page_size=1 | coleta.estaduais.sapl | ✅ OK | — | HTTP 200, application/json, 0 KB |
| estaduais-sapl.sapl_estadual_TO | estaduais | https://sapl.al.to.leg.br/api/parlamentares/legislatura/?page_size=1 | coleta.estaduais.sapl | ✅ OK | — | HTTP 200, application/json, 0 KB |
| estaduais-sapl.sapl_materia_PB | estaduais | https://sapl.al.pb.leg.br/api/materia/materialegislativa/?page_size=1&ano=2025 | coleta.estaduais.sapl | ✅ OK | — | HTTP 200, application/json, 1 KB |
| estaduais-sapl.sapl_votoparlamentar_PB | estaduais | https://sapl.al.pb.leg.br/api/sessao/votoparlamentar/?page_size=1 | coleta.estaduais.sapl | ✅ OK | — | HTTP 200, application/json, 0 KB |
| estaduais-sc.sc_portal_elegis | estaduais | https://portalelegis.alesc.sc.gov.br | coleta.estaduais.sc | ✅ OK | — | HTTP 200, text/html |
| estaduais-sc.sc_transparencia | estaduais | https://transparencia.alesc.sc.gov.br/deputados?ano=&mes= | coleta.estaduais.sc | ✅ OK | — | HTTP 200, text/html |
| estaduais-sc.sc_leis | estaduais | https://leis.alesc.sc.gov.br/alesc/regulamentacao-interna | coleta.estaduais.sc | ✅ OK | — | — |
| estaduais-se.se_deputados | estaduais | https://al.se.leg.br/ | coleta.estaduais.se | ✅ OK | — | HTTP 200, text/html |
| estaduais-se.se_legis | estaduais | https://aleselegis.al.se.leg.br/spl/parlamentar.aspx | coleta.estaduais.se | ❌ ERRO | — | ConnectTimeout: HTTPSConnectionPool(host='aleselegis.al.se.leg.br', port=443): Max retries exceeded with url: /spl/p |
| estaduais-se.se_ressarcimento | estaduais | https://al.se.leg.br/wp-json/wp/v2/pages?slug=ressarcimento-dos-deputados | coleta.estaduais.se | ✅ OK | — | Página do portal (abas Ano > Mês) com um PDF de texto por mês: `/download/<slug>/?wpdmdl=<ID>` (deputado, inciso do art. 4º, valor; lido com pypdf) |
| estaduais-se.se_folha | estaduais | https://al.se.leg.br/wp-json/wp/v2/pages?slug=subsidio-e-remuneracoes | coleta.estaduais.se | ✅ OK | — | Folha mensal em PDF (remuneração dos deputados e lotação "GABINETE DO DEPUTADO"), mesmo padrão `?wpdmdl=<ID>` |
| estaduais-se.se_contratos | estaduais | https://al.se.leg.br/wp-json/wp/v2/pages?slug=contratos | coleta.estaduais.se | ✅ OK | — | Lista de PDFs de contratos e atas de registro de preços por ano (só título e link) |
| estaduais-se.se_pncp | estaduais | https://pncp.gov.br/api/consulta/v1/contratos?dataInicial=20260101&dataFinal=20261231&cnpjOrgao=13170840000144&pagina=1&tamanhoPagina=10 | coleta.estaduais.se | ✅ OK | — | API federal aberta; fornecedor, CNPJ e valor dos contratos do órgão, janela máxima de 365 dias, 429 se houver muitas requisições seguidas |
| estaduais-sp.sp_dados_abertos | estaduais | https://www.al.sp.gov.br/repositorioDados/deputados/deputados.xml | coleta.estaduais.sp | ✅ OK | — | HTTP 200, application/xml |
| estaduais-sp.sp_legis_api | estaduais | https://legis-api-portal-prd.al.sp.gov.br/parlamentar-portal | coleta.estaduais.sp | ✅ OK | — | HTTP 200, application/json |
| estaduais-sp.sp_legis_api (2) | estaduais | https://legis-api-portal-prd.al.sp.gov.br/lista-presenca-parlamentar/300607/10/2026 | coleta.estaduais.sp | ✅ OK | — | HTTP 200, application/json |
| estaduais-sp.sp_proposituras | estaduais | https://www.al.sp.gov.br/repositorioDados/processo_legislativo/proposituras.zip | coleta.estaduais.sp | ✅ OK | — | HTTP 200, application/zip (XML dentro); autoria só de PL, PLC, PR, PDL, PEC e P. Const. |
| estaduais-sp.sp_proposituras (2) | estaduais | https://www.al.sp.gov.br/repositorioDados/processo_legislativo/documento_autor.zip | coleta.estaduais.sp | ✅ OK | — | HTTP 200, application/zip (XML dentro); autoria só de PL, PLC, PR, PDL, PEC e P. Const. |
| estaduais-sp.sp_legis | estaduais | https://www3.al.sp.gov.br/legis/ | coleta.estaduais.sp | ✅ OK | — | HTTP 200, text/html |
| estaduais-sp.sp_legis_normas | estaduais | https://legis-api-portal-prd.al.sp.gov.br/processo?listaIdTipoProcesso=1&transformadoNorma=true&ano=2025&page=0&size=5 | coleta.estaduais.sp | ✅ OK | — | HTTP 200, application/json |
| estaduais-sp.sp_legis_processo | estaduais | https://legis-api-portal-prd.al.sp.gov.br/processo/detalhes/todos/PL/2025/1373 | coleta.estaduais.sp | ✅ OK | — | HTTP 200, application/json |
| estaduais-sp.sp_legis_sessoes | estaduais | https://legis-api-portal-prd.al.sp.gov.br/sessoes-plenarias/consulta?ano=2026&page=0&size=5 | coleta.estaduais.sp | ✅ OK | — | HTTP 200, application/json |
| estaduais-sp.sp_legis_integra | estaduais | https://legis-api-portal-prd.al.sp.gov.br/sessoes-plenarias/24176/integra | coleta.estaduais.sp | ✅ OK | — | HTTP 200, application/json |
| estaduais-sp.sp_legis_reunioes | estaduais | https://legis-api-portal-prd.al.sp.gov.br/colegiado/reunioes?ano=2026&page=0&size=5 | coleta.estaduais.sp | ✅ OK | — | HTTP 200, application/json |
| estaduais-sp.sp_pauta_documento | estaduais | https://www.al.sp.gov.br/legis/docs/2026/11/27/310000026125.html | coleta.estaduais.sp | ✅ OK | — | HTTP 200, text/html (UTF-8). Pauta, ordem do dia ou pauta de comissão; os itens "PL n/ano Autoria:" dão os projetos da pauta |
| estaduais-sp.sp_contratos | estaduais | https://www.al.sp.gov.br/alesp/contratos/ | coleta.estaduais.sp | ✅ OK | — | HTTP 200, text/html, 4 MB |
| estaduais-sp.sp_contratos_detalhe | estaduais | https://www.al.sp.gov.br/alesp/contratos/detalhe/?detContrato=34494620f2524439b93eb453de874dc9 | coleta.estaduais.sp | ✅ OK | — | HTTP 200, text/html (latin-1). Tabela "Contrato" com contratada e CNPJ, vigência, valor total e documentos; a tabela "Informações Financeiras" não é lida |
| estaduais-sp.sp_verba | estaduais | https://www.al.sp.gov.br/repositorioDados/deputados/despesas_gabinetes_2025.xml | coleta.estaduais.sp | ✅ OK | — | HTTP 200, application/xml. Verba de gabinete por ano (matrícula, mês, tipo, fornecedor, CNPJ, valor) |
| estaduais-sp.sp_folha | estaduais | https://www.al.sp.gov.br/alesp/folha-de-pagamento-deputados/ | coleta.estaduais.sp | ✅ OK | — | HTTP 200, text/html (latin-1). Índice dos meses e tabela do mês (nome civil, bruto, tributos, líquido) |
| estaduais-sp.sp_folha (2) | estaduais | https://www.al.sp.gov.br/repositorio/folha-de-pagamento/folha-deputados-2026-08.html | coleta.estaduais.sp | ✅ OK | — | HTTP 200, text/html (latin-1). Índice dos meses e tabela do mês (nome civil, bruto, tributos, líquido) |
| estaduais-sp.sp_regras | estaduais | https://www.al.sp.gov.br/deputado/contas/ | coleta.estaduais.sp | ✅ OK | — | HTTP 200, text/html (latin-1). Página de prestação de contas; os links /norma?id= são os textos legais da verba |
| executivo.camara_executivo | executivo | https://dadosabertos.camara.leg.br/api/v2/proposicoes?autor=Poder%20Executivo&siglaTipo=PL&ano=2025&itens=1 | coleta.executivo.executivo | ✅ OK | — | HTTP 200, application/json |
| governadores.sapl_PB | governadores | https://sapl.al.pb.leg.br/api/materia/materialegislativa/?page_size=100 | coleta.executivo.governadores | ✅ OK | — | — |
| governadores.sapl_AM | governadores | https://sapl.al.am.leg.br/api/materia/materialegislativa/?page_size=100 | coleta.executivo.governadores | ✅ OK | — | — |
| governadores.sapl_AL | governadores | https://sapl.al.al.leg.br/api/materia/materialegislativa/?page_size=100 | coleta.executivo.governadores | ✅ OK | — | — |
| governadores.sapl_RO | governadores | https://sapl.al.ro.leg.br/api/materia/materialegislativa/?page_size=100 | coleta.executivo.governadores | ✅ OK | — | — |
| governadores.sapl_AC | governadores | https://sapl.al.ac.leg.br/api/materia/materialegislativa/?page_size=100 | coleta.executivo.governadores | ✅ OK | — | — |
| governadores.sapl_PI | governadores | https://sapl.al.pi.leg.br/api/materia/materialegislativa/?page_size=100 | coleta.executivo.governadores | ✅ OK | — | — |
| governadores.sapl_TO | governadores | https://sapl.al.to.leg.br/api/materia/materialegislativa/?page_size=100 | coleta.executivo.governadores | ✅ OK | — | — |
| leis.lexml_norma | leis | https://www.lexml.gov.br/urn/urn:lex:br:federal:lei:1995-12-26;9250 | coleta.federal.leis | ✅ OK | — | — |
| ministros.camara_arquivo_proposicoes | ministros | https://dadosabertos.camara.leg.br/arquivos/proposicoes/json/proposicoes-2026.json | coleta.executivo.ministros | ✅ OK | — | — |
| ministros.camara_arquivo_autores | ministros | https://dadosabertos.camara.leg.br/arquivos/proposicoesAutores/json/proposicoesAutores-2026.json | coleta.executivo.ministros | ✅ OK | — | — |
| ministros.senado_afastados | ministros | https://legis.senado.leg.br/dadosabertos/senador/lista/afastados.json | coleta.executivo.ministros | ✅ OK | — | — |
| ministros.senado_requerimentos | ministros | https://legis.senado.leg.br/dadosabertos/processo?sigla=RQS&ano=2026 | coleta.executivo.ministros | ✅ OK | — | — |
| ministros.planalto_ministros | ministros | https://www.gov.br/planalto/pt-br/conheca-a-presidencia/ministros-e-ministras | coleta.executivo.ministros | ✅ OK | — | — |
| ministros.wikipedia_gabinete_api | ministros | https://pt.wikipedia.org/w/api.php?action=parse&page=Lista_de_membros_do_gabinete_de_Lula_(2023%E2%80%93presente)&prop=wikitext&format=json&formatversion=2&redirects=1 | coleta.executivo.ministros | ✅ OK | — | — |
| ministros.camara_arquivo_temas | ministros | https://dadosabertos.camara.leg.br/arquivos/proposicoesTemas/json/proposicoesTemas-2026.json | coleta.executivo.ministros | ✅ OK | — | — |
| ministros.camara_tramitacoes | ministros | https://dadosabertos.camara.leg.br/api/v2/proposicoes/{id}/tramitacoes | coleta.executivo.ministros | ✅ OK | — | — |
| ministros.camara_historico | ministros | https://dadosabertos.camara.leg.br/api/v2/deputados/{id}/historico | coleta.executivo.ministros | ✅ OK | — | — |
| ministros.senado_atuais | ministros | https://legis.senado.leg.br/dadosabertos/senador/lista/atual.json | coleta.executivo.ministros | ✅ OK | — | — |
| obras.obrasgov_projetos | obras | https://api-publica.obrasgov.gestao.gov.br/obras/projeto-investimento?uf_principal=AP&situacao=Paralisada&pagina=1&tamanho_da_pagina=200 (sem chave; máximo 200 por página; OpenAPI em /obras/openapi.json; a API antiga api.obrasgov.gestao.gov.br não se usa) | coleta.federal.obras | ✅ OK | — | HTTP 200, 156.247 obras no país, 834 paralisadas e 1.030 inacabadas |
| orcamento-ministerios.portal_transparencia_orcamento_ministerios | ministros | https://api.portaldatransparencia.gov.br/api-de-dados/despesas/por-orgao?ano=2025&orgaoSuperior=26000&pagina=1 (exige chave) | coleta.federal.orcamento_ministerios | ✅ OK | — | — |
| outros.senado_senador | outros | https://legis.senado.leg.br/dadosabertos/senador/5012 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/xml, 1 KB |
| outros.senado_documento | outros | https://legis.senado.leg.br/sdleg-getter/dadosabertos/documento/38df22dd-1022-46cf-ac9d-d24f038d1d0d | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/pdf, 153 KB |
| outros.senado_norma | outros | https://legis.senado.leg.br/norma/551126 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html |
| outros.camara_legin_norma | outros | https://www2.camara.leg.br/legin/fed/lei/1995/lei-9250-26-dezembro-1995-362566-norma-pl.html | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html, 13 KB |
| outros.senado_processo | outros | https://legis.senado.leg.br/dadosabertos/processo/1582415 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json, 2 KB |
| outros.wikipedia_ministros | outros | https://pt.wikipedia.org/wiki/Gabinete_do_Brasil | link de fonte (sem coletor) | ✅ OK | — | — |
| outros.tse_dados_abertos | outros | https://dadosabertos.tse.jus.br | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html, 15 KB |
| outros.tse_divulgacandcontas | outros | https://divulgacandcontas.tse.jus.br/divulga/ | link de fonte (sem coletor) | ❌ ERRO | — | HTTP 403 |
| outros.ibge_municipios | outros | https://servicodados.ibge.gov.br/api/v1/localidades/municipios | link de fonte (sem coletor) | ❌ ERRO | — | ConnectTimeout: HTTPSConnectionPool(host='servicodados.ibge.gov.br', port=443): Max retries exceeded with url: /api/ |
| outros.ibge_malha_estado | outros | https://servicodados.ibge.gov.br/api/v3/malhas/estados/53?formato=application/vnd.geo%2Bjson&intrarregiao=municipio&qualidade=minima | link de fonte (sem coletor) | ❌ ERRO | — | ConnectTimeout: HTTPSConnectionPool(host='servicodados.ibge.gov.br', port=443): Max retries exceeded with url: /api/ |
| outros.ibge_malha_pais | outros | https://servicodados.ibge.gov.br/api/v3/malhas/paises/BR?formato=application/vnd.geo%2Bjson&intrarregiao=UF&qualidade=minima | link de fonte (sem coletor) | ❌ ERRO | — | ConnectTimeout: HTTPSConnectionPool(host='servicodados.ibge.gov.br', port=443): Max retries exceeded with url: /api/ |
| outros.siconfi_portal | outros | https://siconfi.tesouro.gov.br/ | link de fonte (sem coletor) | ✅ OK | — | — |
| outros.df_geoserver_ras | outros | https://catalogo.ipe.df.gov.br/geoserver/ows?service=WFS&version=1.0.0&request=GetFeature&typeName=geonode:regioes_administrativas&outputFormat=application/json&srsName=EPSG:4326&maxFeatures=1 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.camara_portal | outros | https://www.camara.leg.br/deputados/204379 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html |
| outros.camara_ficha_tramitacao | outros | https://www.camara.leg.br/proposicoesWeb/fichadetramitacao?idProposicao=2270800 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html |
| outros.camara_cota_limites | outros | https://www2.camara.leg.br/comunicacao/assessoria-de-imprensa/guia-para-jornalistas/cota-parlamentar | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html |
| outros.camara_decreto_legislativo_172 | outros | https://www2.camara.leg.br/legin/fed/decleg/2022/decretolegislativo-172-21-dezembro-2022-793529-republicacao-166629-pl.html | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html, 8 KB |
| outros.senado_materia_portal | outros | https://www25.senado.leg.br/web/atividade/materias/-/materia/99175 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html |
| outros.senado_transparencia | outros | https://www6g.senado.leg.br/transparencia/sen/5012 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html, 44 KB |
| outros.planalto_constituicao | outros | https://www.planalto.gov.br/ccivil_03/constituicao/constituicao.htm | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html, 1.8 MB |
| outros.planalto_codigo_eleitoral | outros | https://www.planalto.gov.br/ccivil_03/leis/l4737compilado.htm | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html, 436 KB |
| outros.leaflet_js | outros | https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/javascript, 41 KB |
| outros.osm_tiles | outros | https://tile.openstreetmap.org/0/0/0.png | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, image/png, 6 KB |
| outros.google_fonts | outros | https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/css |
| outros.pr_t_remuneracao_recente | outros | https://transparencia.assembleia.pr.leg.br/api/remuneracao/recente | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_t_diarias_ultimo | outros | https://transparencia.assembleia.pr.leg.br/api/diarias/ultimo-periodo | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_t_presenca_meses | outros | https://transparencia.assembleia.pr.leg.br/api/presenca/meses?ano=2026 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_t_presenca_datas | outros | https://transparencia.assembleia.pr.leg.br/api/presenca/datas?ano=2026&mes=10 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_t_presenca_mensal | outros | https://transparencia.assembleia.pr.leg.br/api/presenca/mensal?ano=2026&mes=10 | link de fonte (sem coletor) | ❌ ERRO | — | HTTP 404 |
| outros.pr_t_pauta_ordem_dia | outros | https://transparencia.assembleia.pr.leg.br/plenario/pautas/ordem-do-dia/ajax?ano=2026&mes=10 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_t_pauta_ccj | outros | https://transparencia.assembleia.pr.leg.br/plenario/pautas/ccj/ajax?ano=2026&mes=10 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_t_pauta_comissoes | outros | https://transparencia.assembleia.pr.leg.br/plenario/pautas/comissoes-tematicas/ajax?ano=2026&mes=10 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_t_atas | outros | https://transparencia.assembleia.pr.leg.br/plenario/atas-sessoes-plenarias/ajax?ano=2026&mes=10 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_t_licitacoes_meses | outros | https://transparencia.assembleia.pr.leg.br/api/licitacoes/meses?ano=2026 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_t_dispensas_meses | outros | https://transparencia.assembleia.pr.leg.br/api/dispensas/meses?ano=2026 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_t_atos_normativos | outros | https://transparencia.assembleia.pr.leg.br/api/atos-normativos?tipo=4 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_t_obras | outros | https://transparencia.assembleia.pr.leg.br/api/obras/2026 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_t_rreo | outros | https://transparencia.assembleia.pr.leg.br/api/rreo | link de fonte (sem coletor) | ❌ ERRO | — | HTTP 403 |
| outros.pr_t_gestao_fiscal | outros | https://transparencia.assembleia.pr.leg.br/api/gestao_fiscal | link de fonte (sem coletor) | ❌ ERRO | — | HTTP 403 |
| outros.pr_t_ordem_cronologica_anos | outros | https://transparencia.assembleia.pr.leg.br/receitas-e-despesas/ordem-cronologica-pagamentos/anos-com-dados | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_t_siafic_meses | outros | https://transparencia.assembleia.pr.leg.br/siafic/ordem-bancaria/meses | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_t_pessoal_comissionados | outros | https://transparencia.assembleia.pr.leg.br/pessoal/comissionados | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html |
| outros.pr_t_pessoal_estaveis | outros | https://transparencia.assembleia.pr.leg.br/pessoal/estaveis | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html |
| outros.pr_t_pessoal_inativos | outros | https://transparencia.assembleia.pr.leg.br/pessoal/inativos | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html |
| outros.pr_t_pessoal_pensionistas | outros | https://transparencia.assembleia.pr.leg.br/pessoal/pensionistas | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html |
| outros.pr_t_pessoal_temporarios | outros | https://transparencia.assembleia.pr.leg.br/pessoal/temporarios | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html |
| outros.pr_t_pessoal_estagiarios | outros | https://transparencia.assembleia.pr.leg.br/pessoal/estagiarios | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html |
| outros.pr_t_pessoal_terceirizados | outros | https://transparencia.assembleia.pr.leg.br/pessoal/terceirizados | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html |
| outros.pr_t_pessoal_cedidos | outros | https://transparencia.assembleia.pr.leg.br/pessoal/cedidos-por-outros-orgaos | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html |
| outros.pr_t_pessoal_adidos | outros | https://transparencia.assembleia.pr.leg.br/pessoal/adidos | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html |
| outros.pr_t_receitas | outros | https://transparencia.assembleia.pr.leg.br/receitas-e-despesas/receitas/compilado-de-receitas | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, text/html |
| outros.pr_webservices_norma_campos | outros | http://webservices.assembleia.pr.leg.br/api/public/norma-legal/campos | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_webservices_norma | outros | http://webservices.assembleia.pr.leg.br/api/public/norma-legal/63009 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| outros.pr_webservices_proposicao | outros | http://webservices.assembleia.pr.leg.br/api/public/proposicao/121701 | link de fonte (sem coletor) | ✅ OK | — | HTTP 200, application/json |
| prefeituras.sapl_municipal_AC | prefeituras | https://sapl.riobranco.ac.leg.br/api/base/autor/?page_size=1 | coleta.municipal.prefeituras | ✅ OK | — | HTTP 200, application/json, 0 KB |
| prefeituras.sapl_municipal_RR | prefeituras | https://sapl.boavista.rr.leg.br/api/base/autor/?page_size=1 | coleta.municipal.prefeituras | ✅ OK | — | HTTP 200, application/json, 0 KB |
| prefeituras.sapl_municipal_RN | prefeituras | https://sapl.natal.rn.leg.br/api/base/autor/?page_size=1 | coleta.municipal.prefeituras | ✅ OK | — | HTTP 200, application/json, 0 KB |
| prefeituras.sapl_municipal_PB | prefeituras | https://sapl.joaopessoa.pb.leg.br/api/base/autor/?page_size=1 | coleta.municipal.prefeituras | ✅ OK | — | HTTP 200, application/json, 0 KB |
| prefeituras.splegis_promoventes | prefeituras | https://splegisws.saopaulo.sp.leg.br/ws/ws2.asmx/PromoventesCMSPJSON | coleta.municipal.prefeituras | ✅ OK | — | HTTP 200, application/json, 11 KB |
| prefeituras.splegis_projetos | prefeituras | https://splegisws.saopaulo.sp.leg.br/ws/ws2.asmx/ProjetosPorAnoJSON?Ano=2025 | coleta.municipal.prefeituras | ✅ OK | — | HTTP 200, application/json |
| prefeituras.splegis_consulta | prefeituras | https://splegisconsulta.saopaulo.sp.leg.br | coleta.municipal.prefeituras | ✅ OK | — | HTTP 200, text/html, 5 KB |
| prefeituras.go_suap | prefeituras | https://suap.camaragyn.go.gov.br/camara/consulta_publica/?classificacao=PL&interessado=Prefeito&ano=2025&page=1 | coleta.municipal.prefeituras | ✅ OK | — | HTTP 200, text/html, 4 KB; só com a cadeia extra de scripts/certs |
| prefeituras.ba_salvador | prefeituras | https://cmsalvador.sys.inf.br/cl/prop_interna/ | coleta.municipal.prefeituras | ✅ OK | — | HTTP 200, text/html, 44 KB |
| prefeituras.ba_salvador_tram | prefeituras | https://cmsalvador.sys.inf.br/cl/prop_interna_tram/ | coleta.municipal.prefeituras | ✅ OK | — | HTTP 200, text/html, 0 KB |
| receita.receita_cnpj | tse | https://arquivos.receitafederal.gov.br/public.php/webdav/2026-09/Cnaes.zip | coleta.federal.receita | ✅ OK | — | HTTP 200, application/zip, 21 KB |
| relatorias.tcu_acordaos | executivo | https://dados-abertos.apps.tcu.gov.br/api/acordao/recupera-acordaos?inicio=0&quantidade=1000 | coleta.executivo.relatorias | ✅ OK | — | — |
| relatorias.stj_dados_abertos | executivo | https://dadosabertos.web.stj.jus.br/api/3/action/package_show?id=espelhos-de-acordaos-corte-especial | coleta.executivo.relatorias | ✅ OK | — | — |
| senado.senado_lista | senado | https://legis.senado.leg.br/dadosabertos/senador/lista/atual.json | coleta.senado | ✅ OK | — | HTTP 200, application/json, 11 KB |
| senado.senado_comissoes | senado | https://legis.senado.leg.br/dadosabertos/senador/5012/comissoes.json | coleta.senado | ✅ OK | — | HTTP 200, application/json, 5 KB |
| senado.senado_mandatos | senado | https://legis.senado.leg.br/dadosabertos/senador/5012/mandatos.json | coleta.senado | ✅ OK | — | HTTP 200, application/json, 0 KB |
| senado.senado_votacoes | senado | https://legis.senado.leg.br/dadosabertos/votacao?dataInicio=2025-03-01&dataFim=2025-03-31 | coleta.senado | ✅ OK | — | HTTP 200, application/json, 5 KB |
| senado.senado_processos | senado | https://legis.senado.leg.br/dadosabertos/processo?codigoParlamentarAutor=5012 | coleta.senado | ✅ OK | — | HTTP 200, application/json |
| senado.senado_processo_detalhe | senado | https://legis.senado.leg.br/dadosabertos/processo/9127383 | coleta.senado | ✅ OK | — | HTTP 200, application/json, 15 KB |
| senado.senado_relatoria_materia | senado | https://legis.senado.leg.br/dadosabertos/processo/relatoria?codigoMateria=176328 | coleta.senado | ✅ OK | — | HTTP 200, application/json |
| senado.senado_emendas | senado | https://legis.senado.leg.br/dadosabertos/processo/emenda?codigoMateria=176328 | coleta.senado | ✅ OK | — | HTTP 200, application/json |
| senado.senado_orientacoes | senado | https://legis.senado.leg.br/dadosabertos/plenario/votacao/orientacaoBancada/20261118 | coleta.senado | ✅ OK | — | HTTP 200, application/xml, 3 KB |
| senado.senado_relatorias | senado | https://legis.senado.leg.br/dadosabertos/processo/relatoria?codigoParlamentar=5012 | coleta.senado | ✅ OK | — | — |
| senado.senado_discursos | senado | https://legis.senado.leg.br/dadosabertos/senador/5012/discursos.json?dataInicio=20260101&dataFim=20261030 | coleta.senado | ✅ OK | — | — |
| senado.senado_apartes | senado | https://legis.senado.leg.br/dadosabertos/senador/5012/apartes.json | coleta.senado | ✅ OK | — | — |
| senado.senado_cargos | senado | https://legis.senado.leg.br/dadosabertos/senador/5012/cargos.json | coleta.senado | ✅ OK | — | — |
| senado.senado_licencas | senado | https://legis.senado.leg.br/dadosabertos/senador/5012/licencas.json | coleta.senado | ✅ OK | — | — |
| senado.senado_liderancas | senado | https://legis.senado.leg.br/dadosabertos/composicao/lideranca | coleta.senado | ✅ OK | — | — |
| senado.senado_ceaps | senado | https://adm.senado.gov.br/adm-dadosabertos/api/v1/senadores/despesas_ceaps/2025 | coleta.senado | ✅ OK | — | HTTP 200, application/json, 10.1 MB |
| senado.senado_recursos | senado | https://adm.senado.gov.br/adm-dadosabertos/api/v1/senadores/5012/recursos-utilizados?ano=2025 | coleta.senado | ✅ OK | — | HTTP 200, application/json |
| senado.senado_escritorios | senado | https://adm.senado.gov.br/adm-dadosabertos/api/v1/senadores/escritorios-apoio | coleta.senado | ✅ OK | — | HTTP 200, application/json |
| senado.camara_deputados_legislatura | senado | https://dadosabertos.camara.leg.br/api/v2/deputados?idLegislatura=56&itens=100&pagina=1 | coleta.senado | ✅ OK | — | — |
| senado.camara_deputados_todos | senado | https://dadosabertos.camara.leg.br/arquivos/deputados/json/deputados.json | coleta.senado | ✅ OK | — | — |
| senado.senado_legislaturas | senado | https://legis.senado.leg.br/dadosabertos/senador/lista/legislatura/55/57?exercicio=S (nascimento em /dadosabertos/senador/5573) | coleta.senado | ✅ OK | — | — |
| senado.senado_aposentados | senado | https://adm.senado.gov.br/adm-dadosabertos/api/v1/senadores/aposentados | coleta.senado | ✅ OK | — | HTTP 200, application/json |
| senado.camara_proposicoes | senado | https://dadosabertos.camara.leg.br/api/v2/proposicoes?siglaTipo=PLP&numero=299&ano=2026 | coleta.senado | ✅ OK | — | id do projeto na Câmara, a partir do número que o Senado informa |
| siconfi-municipios.siconfi_dca_municipios | siconfi | https://apidatalake.tesouro.gov.br/ords/siconfi/tt/dca?an_exercicio=2024&no_anexo=DCA-Anexo%20I-E&id_ente=3550308&limit=1 (uma consulta por município; a subfunção 01.031 é a Câmara Municipal) | coleta.federal.siconfi_municipios | ✅ OK | — | ~5.570 municípios, cerca de 2,5 s por consulta; o coletor guarda o que leu e respeita o prazo do job |
| siconfi.siconfi_rgf | siconfi | https://apidatalake.tesouro.gov.br/ords/siconfi/tt/rgf?an_exercicio=2025&in_periodicidade=Q&nr_periodo=3&co_tipo_demonstrativo=RGF&no_anexo=RGF-Anexo%2001&co_esfera=E&co_poder=L&id_ente=16&limit=1 | coleta.federal.siconfi | ✅ OK | — | HTTP 200, application/json |
| siconfi.siconfi_dca | siconfi | https://apidatalake.tesouro.gov.br/ords/siconfi/tt/dca?an_exercicio=2024&no_anexo=DCA-Anexo%20I-E&id_ente=35&limit=1 | coleta.federal.siconfi | ✅ OK | — | HTTP 200, application/json |
| tcu.tcu_inabilitados | tcu | https://contas.tcu.gov.br/ords/condenacao/consulta/inabilitados | coleta.federal.tcu | ✅ OK | — | — |
| tcu.tcu_inidoneos | tcu | https://contas.tcu.gov.br/ords/condenacao/consulta/inidoneos | coleta.federal.tcu | ✅ OK | — | — |
| transferegov.transferegov_especiais | emendas | https://api-publica.transferegov.gestao.gov.br/especiais/data-atualizacao (planos de ação, beneficiários e executores das Emendas Pix; o host antigo api.transferegov.gestao.gov.br está bloqueado) | coleta.federal.transferegov_especiais | ✅ OK | — | — |
| transferegov.transferegov_pagamentos | emendas | https://api-publica.transferegov.gestao.gov.br/especiais/relatorios-gestao-documento-liquidacao-especiais?pagina=1&tamanho_da_pagina=200 (e /relatorios-gestao-novos-especiais; documentos pagos e quem recebeu, nas Emendas Pix) | coleta.federal.transferegov_especiais | ✅ OK | — | — |
| transferegov.transferegov_dados_abertos | emendas | https://www.gov.br/transferegov/pt-br/ferramentas-gestao/api-de-dados-abertos-transferegov.br | coleta.federal.transferegov_especiais | ✅ OK | — | — |
| tribunais.wikipedia_tribunais_api | executivo | https://pt.wikipedia.org/w/api.php?action=parse&prop=text&format=json&formatversion=2&redirects=1&page=Supremo_Tribunal_Federal | coleta.executivo.tribunais | ✅ OK | — | — |
| tribunais.stf_composicao | executivo | https://portal.stf.jus.br/ostf/ministros/ | coleta.executivo.tribunais | ✅ OK | — | — |
| tribunais.stj_composicao | executivo | https://www.stj.jus.br/web/verMinistrosSTJ?parametro=1 | coleta.executivo.tribunais | ✅ OK | — | — |
| tribunais.tst_composicao | executivo | https://www.tst.jus.br/ministros | coleta.executivo.tribunais | ✅ OK | — | — |
| tribunais.tse_composicao | executivo | https://www.tse.jus.br/institucional/composicao-do-tse | coleta.executivo.tribunais | ✅ OK | — | — |
| tribunais.stm_composicao | executivo | https://www.stm.jus.br/institucional/conheca-o-superior-tribunal-militar/composicao-da-corte | coleta.executivo.tribunais | ✅ OK | — | — |
| tribunais.tcu_composicao | executivo | https://portal.tcu.gov.br/ministros-e-ministros-substitutos | coleta.executivo.tribunais | ✅ OK | — | — |
| tse-consultas.tse_prestacao_contas | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/prestacao_contas/prestacao_de_contas_eleitorais_candidatos_2024.zip | coleta.tse.consultas | ✅ OK | — | HTTP 200, application/zip, 1348.3 MB |
| tse-consultas.tse_votacao_partido_munzona | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/votacao_partido_munzona/votacao_partido_munzona_2024.zip | coleta.tse.consultas | ✅ OK | — | HTTP 200, application/zip, 6.1 MB |
| tse-consultas.tse_votacao_secao | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/votacao_secao/votacao_secao_2022_DF.zip | coleta.tse.consultas | ✅ OK | — | HTTP 200, application/zip, 34.3 MB |
| tse-consultas.tse_votacao_secao_2024 | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/votacao_secao/votacao_secao_2024_AC.zip | coleta.tse.consultas | ✅ OK | — | HTTP 200, application/zip, 5.6 MB |
| tse-consultas.tse_perfil_eleitorado | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/perfil_eleitorado/perfil_eleitorado_2024.zip | coleta.tse.consultas | ✅ OK | — | HTTP 200, application/zip, 333.6 MB |
| tse-consultas.tse_detalhe_votacao_munzona | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/detalhe_votacao_munzona/detalhe_votacao_munzona_2024.zip | coleta.tse.consultas | ✅ OK | — | HTTP 200, application/zip, 1.5 MB |
| tse-consultas.tse_consulta_coligacao | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_coligacao/consulta_coligacao_2024.zip | coleta.tse.consultas | ✅ OK | — | HTTP 200, application/zip, 11.0 MB |
| tse-consultas.tse_consulta_vagas | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_vagas/consulta_vagas_2024.zip | coleta.tse.consultas | ✅ OK | — | HTTP 200, application/zip, 564 KB |
| tse-consultas.tse_eleitorado_locais_votacao | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/eleitorado_locais_votacao/eleitorado_local_votacao_2024.zip | coleta.tse.consultas | ✅ OK | — | HTTP 200, application/zip, 45.3 MB |
| tse-eleitos.tse_consulta_cand | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_cand/consulta_cand_2024.zip | coleta.tse.eleitos | ✅ OK | — | HTTP 200, application/zip, 63.9 MB |
| tse-eleitos.tse_bem_candidato | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/bem_candidato/bem_candidato_2024.zip | coleta.tse.eleitos | ✅ OK | — | HTTP 200, application/zip, 44.2 MB |
| tse-eleitos.tse_votacao_candidato_munzona | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/votacao_candidato_munzona/votacao_candidato_munzona_2024.zip | coleta.tse.eleitos | ✅ OK | — | HTTP 200, application/zip, 48.2 MB |
| tse-eleitos.tse_rede_social_candidato | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_cand/rede_social_candidato_2024.zip | coleta.tse.eleitos | ✅ OK | — | HTTP 200, application/zip, 20.0 MB |
| tse-eleitos.tse_rede_social_candidato_2022_UF | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_cand/rede_social_candidato_2022_DF.zip | coleta.tse.eleitos | ✅ OK | — | HTTP 200, application/zip, 188 KB |
| tse-eleitos.tse_motivo_cassacao | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/motivo_cassacao/motivo_cassacao_2024.zip | coleta.tse.eleitos | ✅ OK | — | HTTP 200, application/zip, 588 KB |
| tse-eleitos.tse_fotos | tse | https://cdn.tse.jus.br/estatistica/sead/eleicoes/eleicoes2022/fotos/foto_cand2022_DF_div.zip | coleta.tse.eleitos | ✅ OK | — | HTTP 200, application/zip, 25.4 MB |
| tse-eleitos.tse_fotos_2024 | tse | https://cdn.tse.jus.br/estatistica/sead/eleicoes/eleicoes2024/fotos/foto_cand2024_AC_div.zip | coleta.tse.eleitos | ✅ OK | — | HTTP 200, application/zip, 68.3 MB |
| tse-planos.tse_proposta_governo | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/proposta_governo/proposta_governo_2026_BR.zip | coleta.tse.planos | ✅ OK | — | HTTP 200, application/zip, 17.4 MB |
| tse-planos.tse_proposta_governo (2) | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/proposta_governo/proposta_governo_2026_SP.zip | coleta.tse.planos | ✅ OK | — | HTTP 200, application/zip, 17.4 MB |
| tse-planos.tse_proposta_governo (3) | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/proposta_governo/proposta_governo_2024_AC.zip | coleta.tse.planos | ✅ OK | — | HTTP 200, application/zip, 17.4 MB |
| tse-planos.tse_consulta_cand | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_cand/consulta_cand_2026.zip | coleta.tse.planos | ✅ OK | — | HTTP 200, application/zip |
| tse-planos.tse_consulta_cand (2) | tse | https://cdn.tse.jus.br/estatistica/sead/odsele/consulta_cand/consulta_cand_2024.zip | coleta.tse.planos | ✅ OK | — | HTTP 200, application/zip |
| vereadores-sapl.interlegis_sapl_cm | vereadores | https://www12.senado.leg.br/interlegis/orgaosatendidos?servico=SAPL&uf=MG&tipocasa=CM&p=1 | coleta.municipal.vereadores_sapl | ✅ OK | — | — |
| vereadores-sapl.sapl_camara_vereadores | vereadores | https://sapl.alfenas.mg.leg.br/api/parlamentares/legislatura/?page_size=1 | coleta.municipal.vereadores_sapl | ✅ OK | — | — |
| vereadores.tce_pe_vereadores | vereadores | https://sistemas.tce.pe.gov.br/DadosAbertos/ListaServidores!json?NomeCargo=VEREADOR&UnidadeJurisdicionadaTCE=2 | coleta.municipal.vereadores | ✅ OK | — | — |
| vereadores.tce_pb_servidores | vereadores | https://download.tce.pb.gov.br/dados-abertos/?list-type=2&delimiter=/&prefix=dados-por-municipio/&max-keys=1 | coleta.municipal.vereadores | ✅ OK | — | — |
| vereadores.tce_pb_portal | vereadores | https://dados-abertos.tce.pb.gov.br/ | coleta.municipal.vereadores | ✅ OK | — | — |
| viagens-ministros.portal_transparencia_viagens | ministros | https://portaldatransparencia.gov.br/download-de-dados/viagens/2026 (ZIP anual, sem chave; redireciona para dadosabertos-download.cgu.gov.br) | coleta.federal.viagens_ministros | ✅ OK | — | — |

## Observações sobre os erros

- **senado_transparencia**: o link antigo `www12.senado.leg.br/transparencia/sen/<id>` dava 404; o site passou a usar `www6g.senado.leg.br/transparencia/sen/<id>` (`site/assets/js/senador.js`, `site/assets/js/comum.js`).
- **tse_votacao_secao_2024** e **tse_fotos_2024**: a sonda usa o AC; o DF não tem eleição municipal e dá 404 em 2024 (os arquivos existem para as demais UFs).
- **tse_divulgacandcontas**: responde 403 a clientes automatizados; é só link para o navegador (pode funcionar para pessoas).
- **sapl_*_PB (Assembleia da Paraíba)**: o servidor não responde (timeout de 60 s).
- **Assembleias estaduais bloqueadas ou fora do ar (2026-10-22)**: `www.al.ap.leg.br`, `www.cl.df.gov.br`, `www.al.es.gov.br` e `sistemas.al.ma.leg.br` dão timeout de qualquer ferramenta (sem coletor). `sapl.al.rr.leg.br` responde 403 a clientes automatizados; `albalegis.nopapercloud.com.br` (BA) dá 403 do Cloudflare; `sgpl.consulta.al.ms.gov.br` (MS) pede captcha; `api-transparencia.al.rn.leg.br` (RN) exige token Bearer; `consultas.assembleia.pr.leg.br` (PR) usa reCAPTCHA; `aleselegis.al.se.leg.br` e `www.al.mt.gov.br` não respondem. São só links de fonte ou hosts não coletados.

- **crt.sectigo.com (BA)**: o servidor de dados abertos da BA não envia o certificado intermediário (Sectigo OV R36); `coletar_estadual_ba.py` traz o arquivo `sectigo_ov_r36.pem`, baixado uma vez de `http://crt.sectigo.com/SectigoPublicServerAuthenticationCAOVR36.crt`. Não é consultado a cada coleta.
- Links de fonte: `https://www.cl.df.gov.br/` (Câmara Legislativa do DF).
