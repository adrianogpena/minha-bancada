# Dados por estado

Inventário do que o projeto coleta, estado por estado. Os valores não entram aqui, só qual dado temos e de onde vem. Arquivo gerado por `python -m nucleo.documentar` a partir de `fontes/*.yaml` e `nucleo/esquemas`: não edite à mão. O que falta coletar e os endpoints sem acesso estão em `DADOS_FALTANTES.md`; ideias de funcionalidade, em `FUTURAS_IMPLEMENTACOES.md`. Dados nacionais sem recorte por estado (ministros, tribunais, fornecedores) estão no `README.md` e no `CHANGELOG.md`.

Regra do projeto: todo dado sobre um político tem a fonte ao lado, com link para conferir.

## AC

Coletor `coleta.estaduais.sapl`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| sapl_estadual_AC | `sapl.al.ac.leg.br` | ativa | — |

## AL

Coletor `coleta.estaduais.sapl`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| sapl_estadual_AL | `sapl.al.al.leg.br` | ativa | — |

## AM

Coletor `coleta.estaduais.sapl`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| sapl_estadual_AM | `sapl.al.am.leg.br` | ativa | — |

## AP

Sem coletor de Assembleia.

## BA

Coletor `coleta.estaduais.ba` (só responde do Brasil)

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| ba_deputados | `www.al.ba.gov.br` | ativa | parlamentar |
| ba_dados_emendas | `dados.ba.gov.br` | instavel | emenda, transferencia |
| ba_sessoes | `www.al.ba.gov.br` | ativa | sessao |
| ba_proposicoes | `www.al.ba.gov.br` | ativa | proposicao, tramitacao |
| ba_frequencia | `www.al.ba.gov.br` | ativa | presenca |
| ba_verbas | `www.al.ba.gov.br` | ativa | despesa |
| ba_contratos | `www.al.ba.gov.br` | ativa | contrato |
| ba_verbas_regula | `www.al.ba.gov.br` | ativa | regra_ressarcimento |
| albalegis.nopapercloud.com.br | `albalegis.nopapercloud.com.br` | ativa | — |

## CE

Coletor `coleta.estaduais.ce`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| ce_deputados | `www.al.ce.gov.br` | ativa | parlamentar |
| ce_proposicoes | `www2.al.ce.gov.br` | ativa | proposicao, tramitacao |
| ce_transparencia | `transparencia.al.ce.gov.br` | ativa | votacao, voto, proposicao, despesa, servidor, contrato, regra_ressarcimento, coleta_arquivo |

## DF

Coletor `coleta.estaduais.df`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| df_tse | `divulgacandcontas.tse.jus.br` | ativa | parlamentar |
| df_ckan_verbas | `dados.cl.df.gov.br` | ativa | despesa, coleta_arquivo |
| df_ckan_servidores | `dados.cl.df.gov.br` | ativa | servidor, coleta_arquivo |
| df_ckan_contratos | `dados.cl.df.gov.br` | ativa | contrato, coleta_arquivo |
| df_ckan_licitacoes | `dados.cl.df.gov.br` | ativa | contrato, coleta_arquivo |
| df_ple_proposicoes | `ple.cl.df.gov.br` | ativa | proposicao, coleta_arquivo |

## ES

Coletor `coleta.estaduais.es` (só responde do Brasil)

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| es_deputados | `divulgacandcontas.tse.jus.br` | ativa | parlamentar |
| es_dados_despesas | `dados.es.gov.br` | ativa | despesa, coleta_arquivo |
| www.al.es.gov.br | `www.al.es.gov.br` | ativa | — |
| www3.al.es.gov.br | `www3.al.es.gov.br` | ativa | — |

## GO

Coletor `coleta.estaduais.go` (só responde do Brasil)

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| go_portal | `portal.al.go.leg.br` | ativa | parlamentar |
| go_transparencia | `transparencia.al.go.leg.br` | ativa | despesa, votacao, voto, proposicao, contrato, regra_ressarcimento, coleta_arquivo |
| alegodigital.al.go.leg.br | `alegodigital.al.go.leg.br` | ativa | — |

## MA

Sem coletor de Assembleia.

## MG

Coletor `coleta.estaduais.mg` (só responde do Brasil)

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| mg_site | `www.almg.gov.br` | instavel | — |
| mg_dadosabertos | `dadosabertos.almg.gov.br` | instavel | parlamentar, proposicao, tramitacao, despesa, coleta_arquivo |

## MS

Coletor `coleta.estaduais.ms`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| ms_tse | `divulgacandcontas.tse.jus.br` | ativa | parlamentar |
| ms_transparencia | `transparencia2.al.ms.gov.br` | ativa | despesa, coleta_arquivo |
| ms_pauta | `al.ms.gov.br` | ativa | sessao, coleta_arquivo |
| ms_transparencia_antigo | `www.transparencia.al.ms.gov.br` | ativa | despesa, sessao, contrato, regra_ressarcimento, coleta_arquivo |

## MT

Coletor `coleta.estaduais.mt` (só responde do Brasil)

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| mt_site | `www.al.mt.gov.br` | instavel | — |
| mt_eloweb | `almt.eloweb.net` | ativa | parlamentar, despesa, servidor, regra_ressarcimento, coleta_arquivo |
| mt_eloweb_contratos | `almt.eloweb.net` | ativa | contrato, coleta_arquivo |

## PA

Coletor `coleta.estaduais.pa`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| pa_alepa | `alepa.pa.gov.br` | ativa | parlamentar, presenca |
| pa_sigep | `sigep.alepa.pa.gov.br` | ativa | despesa |
| pa_sigep_pessoal | `sigep.alepa.pa.gov.br` | ativa | servidor |
| pa_sigep_servidores | `sigep.alepa.pa.gov.br` | ativa | despesa |
| pa_quartertec | `alepa.quartertec.com.br` | ativa | despesa |
| pa_quartertec_diarias | `alepa.quartertec.com.br` | ativa | despesa |
| pa_votacoes_nominais | `alepa.pa.gov.br` | ativa | — |
| pa_votacao_nominal_detalhe | `alepa.pa.gov.br` | ativa | votacao, voto, proposicao |
| pa_normas | `bancodeleis.alepa.pa.gov.br` | ativa | norma |
| pa_pautas | `alepa.pa.gov.br` | ativa | sessao |
| pa_atas | `alepa.pa.gov.br` | ativa | sessao |
| pa_contratos | `alepa.quartertec.com.br` | ativa | contrato |
| pa_licitacoes | `alepa.quartertec.com.br` | ativa | contrato |

## PB

Coletor `coleta.estaduais.sapl`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| sapl_estadual_PB | `sapl.al.pb.leg.br` | ativa | — |
| sapl_materia_PB | `sapl.al.pb.leg.br` | ativa | — |
| sapl_votoparlamentar_PB | `sapl.al.pb.leg.br` | ativa | — |

## PE

Coletor `coleta.estaduais.pe`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| pe_dadosabertos | `dadosabertos.alepe.pe.gov.br` | ativa | proposicao, servidor, contrato |
| pe_transparencia | `transparencia.alepe.pe.gov.br` | ativa | despesa |
| pe_legis | `legis.alepe.pe.gov.br` | ativa | — |
| pe_deputados | `www.alepe.pe.gov.br` | ativa | parlamentar |

## PI

Coletor `coleta.estaduais.sapl`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| sapl_estadual_PI | `sapl.al.pi.leg.br` | ativa | — |

## PR

Coletor `coleta.estaduais.pr`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| pr_site | `www.assembleia.pr.leg.br` | ativa | parlamentar |
| pr_transparencia | `transparencia.assembleia.pr.leg.br` | ativa | despesa, servidor, regra_ressarcimento, coleta_arquivo |
| pr_webservices | `webservices.assembleia.pr.leg.br` | ativa | proposicao, norma |
| pr_consultas | `consultas.assembleia.pr.leg.br` | ativa | — |
| pr_t_diarias | `transparencia.assembleia.pr.leg.br` | ativa | despesa, coleta_arquivo |
| pr_t_presenca | `transparencia.assembleia.pr.leg.br` | ativa | presenca |
| pr_t_votacoes_meses | `transparencia.assembleia.pr.leg.br` | ativa | — |
| pr_t_votacoes_datas | `transparencia.assembleia.pr.leg.br` | ativa | — |
| pr_t_votacoes_sessoes | `transparencia.assembleia.pr.leg.br` | ativa | — |
| pr_t_votacoes_itens | `transparencia.assembleia.pr.leg.br` | ativa | — |
| pr_t_votacoes_zip | `transparencia.assembleia.pr.leg.br` | ativa | votacao, voto |
| pr_storage_votacao | `storage2.assembleia.pr.leg.br` | ativa | votacao, voto |
| pr_t_pautas | `transparencia.assembleia.pr.leg.br` | ativa | sessao |
| pr_storage_pautas | `storage2.assembleia.pr.leg.br` | ativa | — |
| pr_t_ressarcimento_meses | `transparencia.assembleia.pr.leg.br` | ativa | — |
| pr_t_passagens_meses | `transparencia.assembleia.pr.leg.br` | ativa | — |
| pr_t_passagens | `transparencia.assembleia.pr.leg.br` | ativa | — |
| pr_t_cartoes | `transparencia.assembleia.pr.leg.br` | ativa | — |
| pr_t_estoque_meses | `transparencia.assembleia.pr.leg.br` | ativa | — |
| pr_t_contratos | `transparencia.assembleia.pr.leg.br` | ativa | contrato, coleta_arquivo |
| pr_t_atas_adesao_meses | `transparencia.assembleia.pr.leg.br` | ativa | contrato |
| pr_t_atas_registro_meses | `transparencia.assembleia.pr.leg.br` | ativa | contrato |

## RJ

Coletor `coleta.estaduais.rj`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| rj_deputados | `divulgacandcontas.tse.jus.br` | ativa | parlamentar |
| rj_transparencia | `transparencia.alerj.rj.gov.br` | ativa | emenda |
| rj_ordemdia | `alerjln1.alerj.rj.gov.br` | ativa | presenca |
| rj_contlei | `alerjln1.alerj.rj.gov.br` | ativa | norma |
| rj_scpro | `alerjln1.alerj.rj.gov.br` | ativa | proposicao |
| rj_atas_comissoes | `alerjln1.alerj.rj.gov.br` | ativa | sessao |
| rj_atas_temporarias | `alerjln1.alerj.rj.gov.br` | ativa | sessao |
| rj_pauta_plenaria | `alerjln1.alerj.rj.gov.br` | ativa | sessao |
| rj_pauta_documento | `alerjln1.alerj.rj.gov.br` | ativa | sessao |
| rj_contratos | `transparencia.alerj.rj.gov.br` | ativa | contrato |
| rj_atas_registro | `transparencia.alerj.rj.gov.br` | ativa | contrato |

## RN

Coletor `coleta.estaduais.rn`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| rn_api_transparencia | `api-transparencialegislativa.al.rn.leg.br` | ativa | parlamentar, proposicao, tramitacao, presenca, votacao, voto, norma |
| rn_transparencia_verbas | `transparencia.al.rn.leg.br` | ativa | — |
| rn_transparencia_legislativa | `transparencialegislativa.al.rn.leg.br` | ativa | sessao |
| rn_pncp | `pncp.gov.br` | ativa | contrato |
| rn_legisvideos | `api-legisvideos.al.rn.leg.br` | ativa | sessao |

## RO

Coletor `coleta.estaduais.sapl`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| sapl_estadual_RO | `sapl.al.ro.leg.br` | ativa | — |

## RR

Coletor `coleta.estaduais.rr` (só responde do Brasil)

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| rr_deputados | `al.rr.leg.br` | ativa | parlamentar |
| rr_sapl | `sapl.al.rr.leg.br` | bloqueada | — |
| rr_transparencia | `transparencia.al.rr.leg.br` | ativa | despesa, coleta_arquivo |
| rr_gestao_pessoal | `transparencia.al.rr.leg.br` | ativa | servidor, coleta_arquivo |
| rr_contratos | `transparencia.al.rr.leg.br` | ativa | contrato, coleta_arquivo |
| rr_licitacoes | `transparencia.al.rr.leg.br` | ativa | contrato, coleta_arquivo |
| rr_pncp | `pncp.gov.br` | ativa | contrato, coleta_arquivo |

## RS

Coletor `coleta.estaduais.rs` (só responde do Brasil)

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| rs_deputados | `divulgacandcontas.tse.jus.br` | ativa | parlamentar |
| rs_dados_diarias | `dados.rs.gov.br` | instavel | despesa, coleta_arquivo |
| rs_transparencia_diarias | `www.transparencia.rs.gov.br` | ativa | — |
| ww4.al.rs.gov.br | `ww4.al.rs.gov.br` | ativa | — |
| www.al.rs.gov.br | `www.al.rs.gov.br` | ativa | — |

## SC

Coletor `coleta.estaduais.sc`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| sc_portal_elegis | `portalelegis.alesc.sc.gov.br` | ativa | sessao, presenca, proposicao, tramitacao, coleta_arquivo |
| sc_transparencia | `transparencia.alesc.sc.gov.br` | ativa | parlamentar, despesa, servidor, contrato, coleta_arquivo |
| sc_leis | `leis.alesc.sc.gov.br` | ativa | norma |

## SE

Coletor `coleta.estaduais.se` (só responde do Brasil)

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| se_deputados | `al.se.leg.br` | ativa | parlamentar |
| se_legis | `aleselegis.al.se.leg.br` | instavel | — |
| se_ressarcimento | `al.se.leg.br` | ativa | despesa, coleta_arquivo |
| se_folha | `al.se.leg.br` | ativa | despesa, servidor, coleta_arquivo |
| se_contratos | `al.se.leg.br` | ativa | contrato, coleta_arquivo |
| se_pncp | `pncp.gov.br` | ativa | contrato, coleta_arquivo |

## SP

Coletor `coleta.estaduais.sp`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| sp_dados_abertos | `www.al.sp.gov.br` | ativa | parlamentar |
| sp_legis_api | `legis-api-portal-prd.al.sp.gov.br` | ativa | parlamentar, presenca |
| sp_proposituras | `www.al.sp.gov.br` | ativa | proposicao |
| sp_legis | `www3.al.sp.gov.br` | ativa | — |
| sp_legis_normas | `legis-api-portal-prd.al.sp.gov.br` | ativa | norma_vista |
| sp_legis_processo | `legis-api-portal-prd.al.sp.gov.br` | ativa | norma |
| sp_legis_sessoes | `legis-api-portal-prd.al.sp.gov.br` | ativa | sessao, sessao_lida |
| sp_legis_integra | `legis-api-portal-prd.al.sp.gov.br` | ativa | sessao |
| sp_legis_reunioes | `legis-api-portal-prd.al.sp.gov.br` | ativa | sessao |
| sp_pauta_documento | `www.al.sp.gov.br` | ativa | — |
| sp_contratos | `www.al.sp.gov.br` | ativa | — |
| sp_contratos_detalhe | `www.al.sp.gov.br` | ativa | contrato |
| sp_verba | `www.al.sp.gov.br` | ativa | despesa |
| sp_folha | `www.al.sp.gov.br` | ativa | despesa |
| sp_regras | `www.al.sp.gov.br` | ativa | regra_ressarcimento |

## TO

Coletor `coleta.estaduais.sapl`

| Fonte | Host | Situação | Entidades gravadas |
|---|---|---|---|
| sapl_estadual_TO | `sapl.al.to.leg.br` | ativa | — |

## Campos das entidades

| Entidade | Campos do esquema |
|---|---|
| contrato | fonte_id, id_fonte, url, ano, detalhes, orgao, tipo, numero, objeto, fornecedor, documento, valor, inicio, fim |
| despesa | fonte_id, id_fonte, url, ano, detalhes, casa, tipo, parlamentar, nome, mes, data, valor, categoria, fornecedor, documento |
| emenda | fonte_id, id_fonte, url, ano, detalhes, autor, numero, valor_empenhado, valor_pago, funcao, localidade |
| norma | fonte_id, id_fonte, url, ano, detalhes, casa, tipo, numero, data, ementa, proposicao |
| parlamentar | fonte_id, id_fonte, url, ano, detalhes, casa, uf, nome, nome_civil, partido, foto, situacao, legislatura, nascimento, email |
| presenca | fonte_id, id_fonte, url, ano, detalhes, parlamentar, nome, mes, data, sessoes, presencas, ausencias |
| proposicao | fonte_id, id_fonte, url, ano, detalhes, casa, tipo, numero, ementa, data, situacao, autores |
| servidor | fonte_id, id_fonte, url, ano, detalhes, orgao, matricula, nome, cargo, lotacao, gabinete_de, mes, remuneracao |
| sessao | fonte_id, id_fonte, url, ano, detalhes, casa, data, tipo, titulo |
| tramitacao | fonte_id, id_fonte, url, ano, detalhes, proposicao, casa, data, orgao, descricao, situacao |
| transferencia | fonte_id, id_fonte, url, ano, detalhes, origem, destino, data, valor, finalidade |
| votacao | fonte_id, id_fonte, url, ano, detalhes, casa, data, descricao, proposicao, resultado |
| voto | fonte_id, id_fonte, url, ano, detalhes, votacao, parlamentar, nome, voto, partido |
