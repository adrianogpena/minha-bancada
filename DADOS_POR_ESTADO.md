# Dados por estado

Inventário do que o projeto já coleta, estado por estado, separado por tipo de dado. Os valores não entram aqui, só qual dado temos, de onde vem e se o site o mostra. Revisado em 2026-11-30 contra os coletores, o `CHANGELOG.md` e os arquivos de `dados/`. O que falta coletar e os endpoints sem acesso estão em `DADOS_FALTANTES.md`; ideias de funcionalidade, em `FUTURAS_IMPLEMENTACOES.md`. Dados nacionais sem recorte por estado (ministros, tribunais, fornecedores) estão no `README.md` e no `CHANGELOG.md`.

Regra do projeto: todo dado sobre um político tem a fonte ao lado, com link para conferir.

## Legenda de status

- `mostrado no site`: o dado chega a `site/dados/` e uma página do site o exibe (`site/assets/app.js` e os módulos de `site/assets/js/`).
- `coletado, não usado no site`: está em `dados/` (ou passa para `site/dados/`), mas nenhuma tela o exibe.
- `disponível na fonte, não coletado`: a fonte oferece, o coletor não guarda.
- `bloqueado`: a fonte existe, mas não responde a coleta (rede, WAF, captcha, token).
- `não existe`: a fonte não publica o dado.

Como o status foi apurado: leitura dos coletores e geradores em `scripts/` e busca de cada campo em `site/assets/`. Um campo só é marcado como não usado quando nenhuma página o referencia. Dado novo entra neste arquivo no mesmo commit do coletor.

## Dados comuns a todos os estados

Valem para os 27 estados. Nos tópicos por estado aparece "igual ao comum" e só as diferenças são listadas. Os arquivos por UF seguem a mesma estrutura em todos os estados.

### Eleições (TSE)

Por candidato eleito (e quem foi ao 2º turno em 2026). Anos: 2018 (só senadores), 2022 (federais e estaduais, governador, senador, presidente), 2024 (prefeito, vice e vereador) e 2026 (mesmos cargos de 2022, com a eleição já apurada). Candidatos não eleitos não entram.

| Tipo | Dado | Campo | Fonte | Status |
|---|---|---|---|---|
| Eleição | identificação | `nome`, `urna`, `nomeSocial`, `numero`, `sequencial` | TSE, Candidatos e Bens de candidatos (`coletar_tse_eleitos.py`, `dados/tse/<ano>/<UF>.json`) | mostrado no site |
| Eleição | cargo e resultado | `cargo`, `situacao` (eleito ou 2turno), `resultado`, `eleicao` | TSE, Candidatos e Bens de candidatos (`coletar_tse_eleitos.py`, `dados/tse/<ano>/<UF>.json`) | mostrado no site |
| Eleição | local | `uf`, `unidadeEleitoral`, `municipio` | TSE, Candidatos e Bens de candidatos (`coletar_tse_eleitos.py`, `dados/tse/<ano>/<UF>.json`) | mostrado no site |
| Eleição | partido e legenda | `partido`, `federacao`, `coligacao`, `composicaoColigacao` | TSE, Candidatos e Bens de candidatos (`coletar_tse_eleitos.py`, `dados/tse/<ano>/<UF>.json`) | mostrado no site |
| Eleição | votos | `votos` (`turno`, `data`, `votos`, `percentual`) | TSE, Candidatos e Bens de candidatos (`coletar_tse_eleitos.py`, `dados/tse/<ano>/<UF>.json`) | mostrado no site |
| Eleição | dados pessoais declarados | `nascimento`, `genero`, `ufNascimento`, `estadoCivil`, `corRaca`, `instrucao`, `ocupacao`, `email` | TSE, Candidatos e Bens de candidatos (`coletar_tse_eleitos.py`, `dados/tse/<ano>/<UF>.json`) | mostrado no site |
| Eleição | bens declarados | `bens` (tipo, descrição, valor) e `totalBens`; evolução do patrimônio entre eleições (calculada em `gerar_politicos.py`) | TSE, Candidatos e Bens de candidatos (`coletar_tse_eleitos.py`, `dados/tse/<ano>/<UF>.json`) | mostrado no site |
| Eleição | redes e foto | `redes`, `foto` | TSE, Candidatos e Bens de candidatos (`coletar_tse_eleitos.py`, `dados/tse/<ano>/<UF>.json`) | mostrado no site |
| Eleição | chapa | `sequencialChapa`, `titular` (ligam o vice ao titular para contas e votos) | TSE, Candidatos e Bens de candidatos (`coletar_tse_eleitos.py`, `dados/tse/<ano>/<UF>.json`) | mostrado no site |
| Eleição | candidatos não eleitos e suplentes | toda a lista de candidaturas (consulta_cand) | TSE, Candidatos e Bens de candidatos | disponível na fonte, não coletado |
| Contas de campanha | receitas e despesas | `receitas`, `despesasContratadas`, `despesasPagas` | TSE, Prestação de contas (`coletar_tse_contas.py`, `dados/tse/contas/<ano>/<UF>.json`) | mostrado no site |
| Contas de campanha | origem do dinheiro | `origensReceita`, `principaisDoadores` (nome, origem, valor), `doadoresOriginarios` | TSE, Prestação de contas (`coletar_tse_contas.py`, `dados/tse/contas/<ano>/<UF>.json`) | mostrado no site |
| Contas de campanha | gastos | `gastosPorCategoria`; custo por voto e mediana (calculados em `gerar_politicos.py`) | TSE, Prestação de contas (`coletar_tse_contas.py`, `dados/tse/contas/<ano>/<UF>.json`) | mostrado no site |
| Contas de campanha | CPF/CNPJ de doadores e fornecedores de campanha | colunas do ZIP; o coletor guarda só o nome do doador, não guarda fornecedor individual | TSE, Prestação de contas | disponível na fonte, não coletado |
| Votação por seção | totais | `totalVotos`, `turno` | TSE, Votação por seção e locais de votação (`coletar_tse_secoes.py`, `dados/tse/secoes/<ano>/<UF>.json`) | mostrado no site |
| Votação por seção | locais de votação | `locaisDeVotacao` (nome, latitude, longitude, votos) | TSE, Votação por seção e locais de votação (`coletar_tse_secoes.py`, `dados/tse/secoes/<ano>/<UF>.json`) | mostrado no site |
| Votação por seção | municípios | `municipios` (principais), `votosPorMunicipio` (mapa) | TSE, Votação por seção e locais de votação (`coletar_tse_secoes.py`, `dados/tse/secoes/<ano>/<UF>.json`) | mostrado no site |
| Votação por seção | endereço das escolas e votos seção a seção | colunas do ZIP; o coletor resume e não guarda o endereço | TSE, Votação por seção e locais de votação | disponível na fonte, não coletado |
| Disputa | comparecimento | `aptos`, `comparecimento`, `abstencoes`, `brancos`, `nulos`, `validos` | TSE, Detalhe da votação por município e zona e Vagas (`coletar_tse_disputa.py`, `dados/tse/disputa/<ano>/<UF>.json`) | mostrado no site |
| Disputa | vagas | `vagas` por cargo e local | TSE, Detalhe da votação por município e zona e Vagas (`coletar_tse_disputa.py`, `dados/tse/disputa/<ano>/<UF>.json`) | mostrado no site |
| Partidos | votos por partido | `totalVotos`, por sigla: votos de legenda, nominais e federação (só cargos proporcionais) | TSE, Votação por partido por município e zona (`coletar_tse_partidos.py`, `dados/tse/partidos/<ano>/<UF>.json`) | mostrado no site |
| Coligações | legendas do cargo | `coligacoes` (tipo C/F/I, nome, composição, situação) e `coligacaoDoPartido` (só o partido de quem foi eleito) | TSE, Consulta de coligações (`coletar_tse_coligacoes.py`, `dados/tse/coligacoes/<ano>/<UF>.json`) | mostrado no site |
| Eleitorado | perfil por município e UF | `total`, `porGenero`, `porFaixaEtaria`, `porEscolaridade` | TSE, Perfil do eleitorado (`coletar_tse_eleitorado.py`, `dados/tse/eleitorado/<ano>/<UF>.json`) | mostrado no site |
| Eleitorado | eleitorado do exterior (ZZ) | `dados/tse/eleitorado/2022/ZZ.json`, `dados/tse/disputa/2022/ZZ.json` | TSE, Perfil do eleitorado (`coletar_tse_eleitorado.py`, `dados/tse/eleitorado/<ano>/<UF>.json`) | coletado, não usado no site |
| Eleitorado | demais colunas do perfil (ex.: estado civil, deficiência) | colunas do ZIP `perfil_eleitorado`, não conferidas coluna a coluna neste inventário | TSE, Perfil do eleitorado | disponível na fonte, não coletado |
| Cassação | motivo de cassação (indeferimento de candidatura) | ZIPs `dados/tse_bruto/motivo_cassacao/` de 2022 e 2024 (baixados por `baixar_tse.py`, fora do git, sem coletor) | TSE, Motivo de cassação | coletado, não usado no site |

### Câmara dos Deputados

Nacional: a bancada de cada estado é o filtro por `uf` dos 513 deputados em exercício. Arquivos em `dados/deputados/<id>.json` e `dados/*.json`.

| Dado | Fonte | Status |
|---|---|---|
| Ficha: `nome`, `nomeCivil`, `partido`, `uf`, `foto`, `email`, `situacao`, `condicaoEleitoral` | API de Dados Abertos da Câmara (`coletar_congresso.py`), `/deputados/<id>` | mostrado no site |
| Ficha: `gabinete` (prédio, sala, andar, telefone, email) | API de Dados Abertos da Câmara (`coletar_congresso.py`) | mostrado no site |
| Ficha: `nascimento`, `municipioNascimento`, `ufNascimento`, `escolaridade`, `redesSociais` | API de Dados Abertos da Câmara (`coletar_congresso.py`) | mostrado no site |
| Ficha: `coletadoEm` (data da coleta) | API de Dados Abertos da Câmara (`coletar_congresso.py`) | coletado, não usado no site |
| Ficha: profissões, ocupações anteriores (título, entidade, UF, ano de início e fim), mandatos externos, histórico de partido e de status da 57ª legislatura | API de Dados Abertos da Câmara (`coletar_congresso.py`, `coletar_complementos`), `dados/deputados/<id>.json` (relido a cada 1 a 7 dias por deputado) | mostrado no site (bloco Trajetória) |
| Discursos (total, por ano, por tipo, palavras mais frequentes) e eventos (total, por ano, os 5 mais recentes) | API da Câmara, `/deputados/<id>/discursos` e `/eventos` (`coletar_complementos`) | mostrado no site (bloco Trajetória) |
| Coautoria (parceiros mais frequentes; partido × partido) e "Em que áreas atua" (projetos no tema das comissões de que participa) | derivados em `gerar_coautoria.py` e `gerar.py` (tabela `scripts/comissoes_temas.json`, art. 32 do RICD) | mostrado no site |
| Proposições: `proposicoes` (`id`, `tipo`, `numero`, `ano`, `ementa`) | API de Dados Abertos da Câmara (`coletar_congresso.py`), `dados/proposicoes/<id>.json` | mostrado no site |
| Proposições: situação: `situacao`, `codSituacao`, `tramitacao`, `despacho`, `orgao`, `dataSituacao`, `regime`, `palavrasChave`, `dataApresentacao`, `inteiroTeor` | API de Dados Abertos da Câmara (`coletar_congresso.py`), `dados/proposicoes_detalhe.json` | mostrado no site |
| Proposições: tramitações e leis citadas | API da Câmara (`/proposicoes/{id}/tramitacoes`) e LexML (`coletar_leis.py`); `dados/proposicoes_tramitacoes.json` e `dados/leis.json`, no git | mostrado no site (ficha da proposição) |
| Proposições: `ementaDetalhada` | API de Dados Abertos da Câmara (`coletar_congresso.py`), `dados/proposicoes_detalhe.json` | mostrado no site (quando difere da ementa) |
| Proposições: `finalizada`, `consultadoEm` (controle do cache) | API de Dados Abertos da Câmara (`coletar_congresso.py`), `dados/proposicoes_detalhe.json` | coletado, não usado no site |
| Proposições: autores e coautores, temas, votações do projeto | `dados/proposicoes_autores.json`, `proposicoes_temas.json`, `proposicoes_votacoes.json` | mostrado no site |
| Proposições: emendas, pareceres e requerimentos (só projetos entram) | `/proposicoes` | disponível na fonte, não coletado |
| Votações nominais: `id`, `data`, `hora`, `descricao`, `proposicao`, `propId`, `ementa`, `aprovada`, `votos` (deputado, voto) | API de Dados Abertos da Câmara (`coletar_congresso.py`), `dados/votacoes/<ano>.json` | mostrado no site |
| Votações nominais: `orgao` da votação (hoje só PLEN) | API de Dados Abertos da Câmara (`coletar_congresso.py`), `dados/votacoes/<ano>.json` | mostrado no site |
| Votações nominais: orientação das bancadas e blocos; fidelidade ao partido com o bloco vigente na data | `dados/orientacoes.json`, `dados/blocos.json`, `dados/blocos_historico.json` (histórico desde 2026-11-28) | mostrado no site |
| Presença: sessões deliberativas, sessões, comissões e outros eventos por deputado, por ano (2023 a 2026) | `dados/presenca_eventos.json` | mostrado no site |
| Presença: ausências em plenário e frequência nas reuniões de comissão por ano (titular, suplente, justificada) | portal da Câmara, `/deputados/<id>/presenca-plenario/<ano>` e `/presenca-comissoes/<ano>` (HTML), em `dados/camara_recursos.json` | mostrado no site |
| Órgãos e frentes: `frentes` da 57ª legislatura (`id`, `titulo`); órgãos (`sigla`, `nome`, `cargo`, `inicio`, `fim`) | API de Dados Abertos da Câmara (`coletar_congresso.py`), `dados/orgaos_deputados.json` | mostrado no site |
| Cota parlamentar: `mes`, `tipo`, `valor`, `fornecedor`, `cnpj`, `data`, `documento` | Câmara, CSV `cotas/Ano-<ano>.csv.zip` | mostrado no site |
| Cota parlamentar: `despesas.porMes` (soma por mês, gerada em `gerar.py`) | derivado da cota | coletado, não usado no site |
| Cota parlamentar: limite mensal da UF e média da bancada do estado | calculado em `gerar.py` | mostrado no site |
| Executivo federal: o que o Presidente enviou ao Congresso: `tipo`, `numero`, `ano`, `ementa`, `dataApresentacao`, `situacao`, `dataSituacao`, `inteiroTeor` | API de Dados Abertos da Câmara (`coletar_congresso.py`), `dados/executivo.json` | mostrado no site |
| Recursos: pessoal de gabinete por grupo funcional, imóvel funcional, auxílio-moradia, viagens em missão oficial, passaporte diplomático; verba de gabinete do ano (gasto, não utilizado, por mês, limite) e dos anos anteriores | portal da Câmara, `/deputados/<id>`, `/verba-gabinete?ano=` e `/pessoal-gabinete` (HTML), em `dados/camara_recursos.json` | mostrado no site (Recursos e benefícios) |
| Gastos e pessoal: nomes e salários do pessoal de gabinete, remuneração do deputado, detalhe das viagens em missão | portal da transparência da Câmara | disponível na fonte, não coletado |

### Senado

Nacional: 3 senadores por estado em `dados/senado.json`, filtrados por `uf`.

| Dado | Fonte | Status |
|---|---|---|
| Ficha: `id`, `nome`, `nomeCivil`, `partido`, `uf`, `foto`, `pagina`, `email`, `genero`, `participacao`, `titular`, `exercicioDesde`, `fimMandato` | API de Dados Abertos do Senado (`coletar_congresso.py`) | mostrado no site |
| Votações nominais: `id`, `data`, `hora`, `descricao`, `proposicao`, `propId`, `ementa`, `aprovada`, `resultadoTexto`, `secreta`, `totais`, `sessao`, `votos` (senador, voto, rótulo) | API de Dados Abertos do Senado (`coletar_congresso.py`), `dados/senado_votacoes/<ano>.json` | mostrado no site |
| Votações nominais: `processo` (id do processo da votação) | API de Dados Abertos do Senado (`coletar_congresso.py`), `dados/senado_votacoes/<ano>.json` | coletado, não usado no site |
| Autorias: matérias de autoria (`id`, `tipo`, `numero`, `ano`, `ementa`, `principal`, `dataApresentacao`, `situacao`, `dataSituacao`) | API de Dados Abertos do Senado (`coletar_congresso.py`), `dados/senado_autorias.json` (fora do git) | mostrado no site |
| Autorias: `dados/senado_materias.json` (situação dos projetos, com `processo`): só alimenta o resumo diário da página Histórico | API de Dados Abertos do Senado (`coletar_congresso.py`) | coletado, não usado no site |
| Cota (CEAPS): `mes`, `tipo`, `valor`, `fornecedor`, `data` | Senado, despesas_ceaps (`dados/senado_ceaps.json`, fora do git) | mostrado no site |
| Outros recursos: `foraCota`, `totalForaCota`, `beneficios`, `pessoal`, `escritorios` (nome, endereço) | API de Dados Abertos do Senado (`coletar_congresso.py`), `dados/senado_recursos.json` | mostrado no site |
| Comissões e mandatos: comissões de que participa (atuais e do mandato corrente) e histórico de mandatos com as filiações | API do Senado, `/senador/{codigo}/comissoes` e `/mandatos` (`coletar_congresso.py`, `coletar_ficha_senado`), `dados/senado_ficha.json` (fora do git) | mostrado no site |
| Atividade desde 2023: relatorias, discursos e apartes (com assuntos indexados), cargos, licenças, lideranças | API do Senado, `/processo/relatoria?codigoParlamentar=`, `/senador/{id}/discursos`, `/apartes`, `/cargos`, `/licencas`, `/composicao/lideranca` (`dados/senado_atividade.json`, fora do git) | mostrado no site |
| Coautoria (com quem mais assina) e presença nas votações nominais por ano, com a mediana | derivados da autoria e das votações já coletadas | mostrado no site |
| Matérias dos senadores: detalhe (apelido, situações, documentos, despachos, deliberação, norma gerada, número na outra Casa), relatores, emendas e orientação das lideranças em cada votação | API do Senado, `/processo/{id}`, `/processo/relatoria`, `/processo/emenda`, `/plenario/votacao/orientacaoBancada/{data}` (`dados/senado_processos/<ano>.json`, no git) | mostrado no site (ficha da proposição) |
| Aposentadoria parlamentar de ex-senadores (tipo, início, valor mensal) | `adm.senado.gov.br/adm-dadosabertos/api/v1/senadores/aposentados` (`dados/senado_aposentados.json`, fora do git); ligada por nome | mostrado no site |
| Partido dos coautores; resposta a requerimento de informação (RQS); conteúdo dos PDFs (pareceres, emendas) | API do Senado | disponível na fonte, não coletado |

### Assembleia Legislativa

As Assembleias com SAPL (AC, AL, AM, PB, PI, RO, TO) usam o coletor comum (`coletar_estaduais.py`, pasta `dados/estaduais/<UF>/`); outras 17 UFs (BA, CE, ES, GO, MG, MS, MT, PA, PE, PR, RJ, RN, RR, RS, SC, SE, SP) têm `coletar_estadual_<uf>.py` próprio, com o que cada fonte aberta dá (tópicos por estado). Sem coletor: AP, DF e MA. Os nomes de autor, favorecido, servidor e votante ligam ao deputado só por `nucleo_identidades.ligar_nomes`; o voto de nome sem par vai para a pessoa "Sem Nome" (GO, CE, PA, PR). Lacunas: `DADOS_FALTANTES.md`.

| Dado | Fonte | Status |
|---|---|---|
| Deputados: `id`, `nome`, `nomeCivil`, `titular`, `email`, `foto` | SAPL da Assembleia (`deputados.json`) | mostrado no site |
| Deputados: `legislatura`, `host` (arquivo `deputados.json`) | SAPL | coletado, não usado no site |
| Projetos: `materias_<ano>.json` (2023 a 2026): `tipo`, `tipoDescricao`, `numero`, `ano`, `dataApresentacao`, `ementa`, `situacao`, `linkTexto`, `idsDeputados`, total de autores | SAPL, `/materia` | mostrado no site |
| Projetos: `emTramitacao` (chega a `site/dados/estadual/<UF>/<id>.json`) | SAPL | mostrado no site |
| Projetos: `movimentos` (data, texto, órgão) e `vistas` (controle) | SAPL, `/api/materia/tramitacao/?materia=<id>` (até 400 leituras por UF e execução) | mostrado no site (Tramitação na Casa) |
| Projetos: `idsAutores` (autores que não são deputados) | SAPL | coletado, não usado no site |
| Votações nominais: `votacoes.json`: `data`, `idMateria`, `sim`, `nao`, `abstencoes`, `aprovada`, `resultado`, `votos` (deputado, voto); `materias_votadas.json`: `tipo`, `numero`, `ano`, `ementa` | SAPL (AL e TO não registram votos nominais) | mostrado no site |
| Página da Assembleia como órgão (`assembleia.html`): maiores fornecedores, contratos, atas, licitações, regras da verba, leis | `orgao_<ano>.json`, `licitacoes_<ano>.json`, `pncp_<ano>.json`, `regras_ressarcimento.json`, `leis_<ano>.json` dos coletores próprios | mostrado no site |
| Etapa padrão da proposição (apresentada, comissão, plenário, aprovada, virou norma, arquivada) | `scripts/situacoes_estaduais.json` sobre a situação da fonte: MG, GO, SC, BA e CE | mostrado no site |
| Custo da Casa (Ação Legislativa liquidada dividida pelas cadeiras) | SICONFI, DCA (ver "Finanças do estado") | mostrado no site (mapa) |
| Perfil da bancada com quem está no cargo (`composicao: "atual"`) | `deputados.json` ligado às candidaturas de 2022 do TSE | mostrado no site (mapa) |
| Presença, cota/verba, remuneração, diárias, gabinete, contratos, emendas, pautas e atas e normas com autoria: pendentes nas 7 UFs do SAPL (ver `DADOS_FALTANTES.md`); nas outras UFs, tópico de cada estado | portais de transparência | disponível na fonte, não coletado |

### Governo do estado

O governador consta como autor de matérias no SAPL; `coletar_governadores.py` guarda o que enviou à Assembleia em `dados/estaduais/<UF>/governo_<ano>.json` (2023 a 2026). Com dados: AC, AM, PB e RO (SAPL) e CE e SC (lidos pelo coletor da Assembleia); em AL, PI e TO o coletor roda e não acha matérias do governador. Os dados do governador como candidato (bens, contas, votos) estão em Eleições (TSE).

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens enviados: `tipo`, `tipoDescricao`, `numero`, `ano`, `dataApresentacao`, `ementa`, `situacao`, `linkTexto` | SAPL | mostrado no site |
| Projetos, vetos e mensagens enviados: `emTramitacao`, `idsAutores` | SAPL | coletado, não usado no site |
| Despesa com pessoal e limites da LRF do Executivo estadual | SICONFI, RGF (ver "Finanças do estado") | coletado, não usado no site |
| Receitas e despesas do Executivo estadual (RREO), licitações e contratos (PNCP) | SICONFI e PNCP | disponível na fonte, não coletado |

### Prefeitura da capital

`coletar_prefeituras.py` (SAPL) e `coletar_prefeitura_{ba,go,sp}.py` guardam o que o prefeito da capital enviou à Câmara Municipal em `dados/municipais/<UF>/prefeitura_<ano>.json` (2025 e 2026). Só 7 capitais têm coletor. As demais e o motivo estão em `dados/municipais/capitais_sem_dados.md`.

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens enviados: `tipo`, `tipoDescricao`, `numero`, `ano`, `dataApresentacao`, `ementa`, `situacao`, `linkTexto` | SAPL ou sistema próprio da Câmara | mostrado no site |
| Projetos, vetos e mensagens enviados: `coletadoEm`, `idsAutores`, `emTramitacao`; em SP também `enviados` e `vistos` (controle) | idem | coletado, não usado no site |
| Votações da Câmara Municipal da capital | sistema de cada Câmara | disponível na fonte, não coletado |

### Câmaras Municipais (vereadores)

Vereadores eleitos em 2024 vêm do TSE (Eleições). Quem está no cargo hoje vem de duas fontes, ligadas ao eleito por `nucleo_identidades.ligar_vereadores` (nome civil, alta; nome de urna, média; sem par vira suplente com mandato próprio).

| Dado | Fonte | Status |
|---|---|---|
| Vereadores em exercício (nome civil, nome parlamentar, titular, ingresso, afastamento), sem partido nem CPF | SAPL de cada Câmara, descoberto pelo diretório do Interlegis (`coletar_vereadores_sapl.py`; `dados/municipais/<UF>/camaras_sapl.json` e `vereadores_sapl.json`); 26 UFs (DF não tem Câmara Municipal) | mostrado no site (perfil das Câmaras no mapa) |
| Vereadores em exercício pela folha de pagamento (PE e PB) | TCE-PE (`sistemas.tce.pe.gov.br/DadosAbertos`) e TCE-PB (`download.tce.pb.gov.br/dados-abertos`); `dados/municipais/PE/vereadores.json`, `PB/vereadores_<ano>.json` | mostrado no site |
| Perfil da Câmara com quem está no cargo (`composicao: "atual"`, `cadeiras`, `lista`) | derivado (`gerar_politicos.vereadores_em_exercicio`); só quando a lista tem tantos nomes quanto cadeiras | mostrado no site (mapa) |
| Custo da Câmara Municipal (Ação Legislativa liquidada dividida pelas cadeiras) | SICONFI, DCA por município (`dados/siconfi_municipios/<UF>.json`, último ano publicado) | mostrado no site (mapa) |
| Folha dos demais TCEs; salário de vereador | TCEs (MG, MT, MS, BA, AC, AL, AP, RO, RR sem acesso; ver `docs/levantamento_vereadores_tce.md`); portal de cada Câmara | disponível na fonte, não coletado |

### Emendas parlamentares federais

O destino da emenda tem município e UF, então cada estado vê as emendas que recebeu; o autor é o deputado ou senador.

| Dado | Fonte | Status |
|---|---|---|
| Emendas de 2019 em diante: autor, local do gasto (município e UF), função, subfunção, empenhado, liquidado, pago; totais por ano e por área; mapa dos municípios de destino | Portal da Transparência, API `/api-de-dados/emendas` (chave `PORTAL_TRANSPARENCIA_CHAVE`; `coletar_emendas.py`, `dados/emendas/<ano>.json`) | mostrado no site (ficha do parlamentar) |
| Emendas Pix: plano de ação (situação, objeto), beneficiário e executores (nome, CNPJ) | Transferegov, `api-publica.transferegov.gestao.gov.br/especiais` (`dados/transferegov/especiais/<ano>.json`), ligado pelo código da emenda | mostrado no site |
| Emendas Pix: pagamentos por plano e favorecido | Transferegov, `/relatorios-gestao-novos-especiais` e `/relatorios-gestao-documento-liquidacao-especiais` (`dados/transferegov/pagamentos.json`, relido a cada 14 dias) | mostrado no site |
| Emendas de bancada, de comissão e de relator | mesma API do Portal | coletado, não usado no site (sem pessoa; contadas em `semLigacao.emendas_coletivas`) |
| Movimento bancário, ordens bancárias e empenhos das Emendas Pix | Transferegov | disponível na fonte, não coletado (ligados à conta ou ao repasse da União, não ao favorecido) |

### Finanças do estado (SICONFI)

Dado da instituição, não do político: inclui AP, ES e MA, cujas Assembleias não têm coletor próprio completo.

| Dado | Fonte | Status |
|---|---|---|
| Despesa com pessoal e limites da LRF do Legislativo e do Executivo (bruta, líquida, RCL, % da RCL, limites máximo, prudencial e de alerta), desde 2023 | SICONFI, RGF Anexo 01 (`apidatalake.tesouro.gov.br/ords/siconfi/tt/rgf`; `coletar_siconfi.py`, `dados/siconfi/<UF>.json`) | coletado, não usado no site |
| Despesa da função Legislativa (Ação Legislativa e Controle Externo), por ano encerrado | SICONFI, DCA Anexo I-E (`.../tt/dca`), mesmo arquivo (`legislativa`) | mostrado no site (custo da Assembleia) |
| Receitas e despesas do estado e da capital (RREO) | SICONFI, `.../tt/rreo` | disponível na fonte, não coletado |

## Estados

## AC: Acre

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estaduais.py` (SAPL), dados em `dados/estaduais/AC/`. A lista de deputados do SAPL não traz partido (vem do TSE).

| Dado | Fonte | Status |
|---|---|---|
| Deputados | igual ao comum; 25 deputados; host `sapl.al.ac.leg.br` | mostrado no site |
| Projetos (autoria) | igual ao comum; matérias por ano: 2023: 214, 2024: 227, 2025: 327, 2026: 180 | mostrado no site |
| Tramitação (`movimentos`) | igual ao comum | mostrado no site |
| Votações nominais | igual ao comum; 42 votações com votos nominais | mostrado no site |
| Presença, cota/verba, remuneração, diárias, gabinete, contratos, emendas, pautas e atas, normas com autoria | portal de transparência da Assembleia (não investigado; ver `DADOS_FALTANTES.md`) | disponível na fonte, não coletado |

### Governo do estado

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do governador à Assembleia | igual ao comum; arquivos `governo_2023` a `governo_2026` | mostrado no site |

### Prefeitura da capital

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do prefeito de Rio Branco à Câmara Municipal | igual ao comum; fonte: SAPL da Câmara de Rio Branco; arquivos `prefeitura_2025` e `prefeitura_2026` | mostrado no site |

## AL: Alagoas

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estaduais.py` (SAPL), dados em `dados/estaduais/AL/`. A lista de deputados do SAPL não traz partido (vem do TSE).

| Dado | Fonte | Status |
|---|---|---|
| Deputados | igual ao comum; 34 deputados; host `sapl.al.al.leg.br` | mostrado no site |
| Projetos (autoria) | igual ao comum; matérias por ano: 2023: 675, 2024: 593, 2025: 637, 2026: 348 | mostrado no site |
| Tramitação (`movimentos`) | igual ao comum | mostrado no site |
| Votações nominais | o SAPL não registra votos nominais (`votacoes.json` vazio) | não existe |
| Presença, cota/verba, remuneração, diárias, gabinete, contratos, emendas, pautas e atas, normas com autoria | portal de transparência da Assembleia (não investigado; ver `DADOS_FALTANTES.md`) | disponível na fonte, não coletado |

### Governo do estado

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do governador à Assembleia | coletor roda, mas não achou matérias do governador no SAPL (arquivos `governo_<ano>.json` vazios); sem dados, a página cai no texto padrão | mostrado no site |

### Prefeitura da capital

sem coletor para Maceió: pesquisa de projetos da Câmara de Maceió lista só o cabeçalho da mensagem, sem situação nem link (ver `dados/municipais/capitais_sem_dados.md`).

## AM: Amazonas

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estaduais.py` (SAPL), dados em `dados/estaduais/AM/`. A lista de deputados do SAPL não traz partido (vem do TSE).

| Dado | Fonte | Status |
|---|---|---|
| Deputados | igual ao comum; 26 deputados; host `sapl.al.am.leg.br` | mostrado no site |
| Projetos (autoria) | igual ao comum; matérias por ano: 2023: 1370, 2024: 1007, 2025: 1101, 2026: 659 | mostrado no site |
| Tramitação (`movimentos`) | igual ao comum | mostrado no site |
| Votações nominais | igual ao comum; 3237 votações com votos nominais | mostrado no site |
| Presença, cota/verba, remuneração, diárias, gabinete, contratos, emendas, pautas e atas, normas com autoria | portal de transparência da Assembleia (não investigado; ver `DADOS_FALTANTES.md`) | disponível na fonte, não coletado |

### Governo do estado

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do governador à Assembleia | igual ao comum; arquivos `governo_2023` a `governo_2026` | mostrado no site |

### Prefeitura da capital

sem coletor para Manaus: Manaus: sem dados atuais (ver `dados/municipais/capitais_sem_dados.md`).

## AP: Amapá

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

sem coletor; motivo: o site da Assembleia (`www.al.ap.leg.br`) não responde (timeout desta rede em 2026-10-22 e 2026-11-30, e do Actions em 2026-11-13); `sapl.al.ap.leg.br` não resolve e o Wayback devolve 403. Deputados: só o TSE. Despesa com pessoal da Assembleia: SICONFI (ver "Finanças do estado"). Nova tentativa: `DADOS_FALTANTES.md`, seção 1.

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

sem coletor para Macapá: o site da Câmara de Macapá não expõe API de proposições (ver `dados/municipais/capitais_sem_dados.md`).

## BA: Bahia

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_ba.py`; dados em `dados/estaduais/BA/`. 63 deputados.

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome, partido, foto, nome civil, e-mail | ALBA, lista e ficha em HTML (`al.ba.gov.br/deputados`) | mostrado no site |
| Ficha: nascimento, profissão, formação, mandatos, filiações | ALBA, ficha `/deputados/deputado-estadual/<id>` | disponível na fonte, não coletado ("No cargo até" vem do TSE) |
| Projetos de autoria 2023-2025 (PL, PLC, PEC, PDL, PRS): 490, 341 e 230 | ALBA, `/atividade-legislativa-nova/proposicoes`; sem proposição de 2026 na fonte | mostrado no site |
| Tramitação (`movimentos`) e etapa padrão (663 de 1.061 classificadas) | ALBA, bloco TRAMITAÇÃO da página da proposição | mostrado no site |
| Requerimentos, indicações, moções | ALBA | disponível na fonte, não coletado (só projetos entram) |
| Presença em plenário 2021 a 18/06/2025 (presente e ausente por mês) | ALBA, `/atividade-legislativa/sessoes-plenarias` e `/frequencia-sessao/<id>` | mostrado no site |
| Presença depois de 18/06/2025, votações nominais, API de dados abertos | NoPaper (`albalegis.nopapercloud.com.br`) | bloqueado (HTTP 403 Cloudflare no curl e no Firefox) |
| Verba indenizatória 2023-2026: mês, categoria, valor, processo, nota | ALBA, planilha `verbas-idenizatorias-excel?ano=` | mostrado no site |
| Verba: fornecedor, CNPJ, glosa, PDF da nota | ALBA, `/transparencia/verbas-idenizatorias/<id>/` | disponível na fonte, não coletado (uma requisição por lançamento, cerca de 14 mil) |
| Regras da verba (8 normas em PDF) | ALBA, `/transparencia/verbas-regula` | mostrado no site (página da Assembleia) |
| Emendas parlamentares (despesas por deputado e ano, 2017-2026) | Dados Abertos Bahia (CKAN), ZIP com CSV DESPESAS | mostrado no site (de 2023 em diante) |
| Emendas: pagamentos de 2026 (credor, data, objeto, valor, empenho, efetivado) | CKAN, CSV PAGAMENTOS no mesmo ZIP; credor só por razão social | mostrado no site |
| Emendas: liquidações | CKAN, CSV LIQUIDACAO_ORCAMENTO | disponível na fonte, não coletado (o pagamento já traz o valor efetivado) |
| Contratos do órgão 2023-2026 (fornecedor só por nome, valor, modalidade, situação) | ALBA, `/transparencia/contratos-convenios` | mostrado no site (página da Assembleia) |
| Detalhe do contrato (objeto completo, vigência final); atas de registro de preço | ALBA; `licita.alba.ba.gov.br` lista licitações sem ata nem CNPJ | disponível na fonte, não coletado |
| Remuneração dos deputados | ALBA RH, PDF `ALBA_ECV_Deputados.pdf` | disponível na fonte, não coletado (só o subsídio único em PDF) |
| Diárias de deputados, gabinete, normas com autoria | ALBA | não existe (o portal de RH só lista servidores; os outros não são publicados) |

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do prefeito de Salvador à Câmara Municipal | igual ao comum; fonte: consulta própria da Câmara de Salvador (Scriptcase); arquivos `prefeitura_2025` e `prefeitura_2026` | mostrado no site |

## CE: Ceará

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_ce.py`; dados em `dados/estaduais/CE/`. 54 deputados (titulares, licenciados e suplentes em exercício).

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome, partido, foto, e-mail, nome civil | Alece, `al.ce.gov.br/deputados` e fichas (HTML) | mostrado no site |
| Projetos 2023+ (PL, PLC, PEC, PDL, PR) com autoria e situação | Alece, `www2.al.ce.gov.br/legislativo/proposicoes` | mostrado no site |
| Tramitação (`movimentos`, lista "Localização") e etapa padrão (4.784 de 5.492 classificadas) | mesma listagem | mostrado no site |
| Indicações e requerimentos | Alece, www2 | disponível na fonte, não coletado (milhares; só tipos de projeto entram) |
| Votações nominais (61 matérias, voto por deputado) | Alece, `transparencia.al.ce.gov.br/consultas-gerais/votacao-nominal` (XLSX por matéria) | mostrado no site |
| Verba de desempenho parlamentar (VDP) por mês, com fornecedor e CNPJ, 2022-2026 | Alece, `transparencia.al.ce.gov.br/despesas/verba-desempenho-parlamentar/csv` | mostrado no site |
| VDP: `empenho` e `descricao` de cada lançamento | mesmo CSV | mostrado no site |
| VDP: arquivo de 2022 | mesmo CSV; o site só lê anos a partir de 2023 | coletado, não usado no site |
| Regras da verba (normativos da VDP) | Alece, página da VDP | mostrado no site (página da Assembleia) |
| Remuneração mensal 2023+ (bruto, líquido, descontos, teto, 13º) | Alece, `/gestao-de-pessoas/pessoal/csv` (categoria DEPUTADOS) | mostrado no site |
| Gabinete: servidores com lotação "GABINETE DEPUTADO(A) <nome>" (sem valores) | Alece, modal de cada linha de `/gestao-de-pessoas/pessoal` (~170 páginas por mês publicado) | mostrado no site |
| Diárias 2023+ (quase nenhuma é de deputado; nenhuma em 2026) | Alece, `/despesas/despesas-diarias?export=csv` | mostrado no site |
| Contratos e atas de registro de preço do órgão (fornecedor, CNPJ, valor, vigência, aditivos) | Alece, API `transparencia.al.ce.gov.br/api/contratos` | mostrado no site (página da Assembleia) |
| Emendas parlamentares | Alece, `/pagina/transparencia-e-rastreabilidade-de-emendas` | disponível na fonte, não coletado (só o quadro consolidado da LOA, sem arquivo) |
| Presença em plenário, atas de sessão, leis com autoria | Alece | não existe (presença e leis com autoria não publicadas; a busca de atas volta vazia) |
| Comissões, frentes, ordem do dia; empenhos | Alece | disponível na fonte, não coletado |

### Governo do estado

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do governador à Assembleia | mensagens do Executivo (tabela `projeto_mens` da Alece), lidas pelo coletor da Assembleia; arquivos `governo_2023` a `governo_2026` | mostrado no site |

### Prefeitura da capital

sem coletor para Fortaleza: SAPL de Fortaleza não registra o autor nas matérias do Executivo (ver `dados/municipais/capitais_sem_dados.md`).

## DF: Distrito Federal

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2026; igual ao comum; 2022 e 2026 trazem deputado distrital no lugar de deputado estadual; sem prefeito, vice e vereador (o DF não tem eleição municipal, por isso sem arquivo de 2024) | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022 (DF sem 2024: não há eleição municipal) | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022 (DF sem 2024: não há eleição municipal) | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022 (DF sem 2024: não há eleição municipal) | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022 (DF sem 2024: não há eleição municipal) | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022 (DF sem 2024: não há eleição municipal) | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022 (DF sem 2024: não há eleição municipal) | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa (Câmara Legislativa do DF)

coletor `scripts/coletar_estadual_df.py` (desde 2026-12-01; histórico das URLs trocadas: `URLS_SEM_ACESSO.md`). Deputados distritais: eleitos de 2022 do TSE. Pelo CKAN `https://dados.cl.df.gov.br` (sem chave): verbas indenizatórias de 2023 em diante (`verbas_<ano>.json`, com fornecedor e CNPJ; o CPF do deputado não é gravado), gabinete (`gabinete.json`, relação nominal de servidores lotados no gabinete do deputado, sem remuneração), contratos e atas do órgão (`orgao_<ano>.json`, com o link do PDF) e licitações (`licitacoes_<ano>.json`). Pelo PLE `https://ple.cl.df.gov.br/pleservico/api/public`: proposições de 2023 em diante (`materias_<ano>.json`: PL, PLC, PELO, PDL e PR com deputado distrital na autoria; `situacao` é a fase, sem resultado; link do documento principal). Fora: votações, presença, diárias, emendas por autor (CSV sem coluna de autor), remuneração por pessoa (`tabelas-de-remuneracao` só por cargo), foto e partido da Casa (vêm do TSE). Despesa com pessoal da Câmara Legislativa: SICONFI (ver "Finanças do estado"). Detalhes: `DADOS_FALTANTES.md`.

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

não se aplica: Brasília não tem prefeito.

## ES: Espírito Santo

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_es.py`; dados em `dados/estaduais/ES/`. 30 deputados; `www.al.es.gov.br` não responde (timeout desta rede e do Actions), então a lista é a dos eleitos de 2022 do TSE e a despesa vem do Portal da Transparência do Estado (CKAN). Pelo ITGP, a Assembleia publica proposições, salário nominal, viagens e presença, e não publica votações nominais (não conferido).

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome, partido, nome civil | TSE 2022 (suplentes em exercício ficam de fora: 26 de 30 favorecidos da cota de 2026 ligam ao TSE) | mostrado no site |
| Foto e e-mail da Assembleia | `www.al.es.gov.br` | bloqueado (sem resposta) |
| Cota parlamentar (reembolso) 2026: mês, valor pago, documento, mês de referência; sem categoria nem fornecedor | CKAN `dados.es.gov.br`, CSV `Despesas-<ano>.csv` (1,2 a 1,5 GB, lido em streaming e retomável por `parcial_<ano>.json`) | mostrado no site |
| Diárias 2026: data, valor pago, documento; destino e motivo só em texto livre | mesmo CSV | mostrado no site |
| Verba: `referencia`; diárias: `dataFim`, `pagoEm`, `motivo`, `destino` | mesmo CSV | coletado, não usado no site |
| Cota e diárias de 2023-2025 | mesmo CSV | disponível na fonte, não coletado (cada CSV anual leva cerca de 23 min; só 2026 entra) |
| Remuneração, presença, proposições, votações nominais, gabinete, contratos | `www.al.es.gov.br`; Observatório `www3.al.es.gov.br/observatorio/` (painéis, sem API confirmada) | bloqueado (sem resposta; não estão no portal do Estado) |

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

sem coletor para Vitória: site da Câmara de Vitória responde 403 (desafio Cloudflare) (ver `dados/municipais/capitais_sem_dados.md`).

## GO: Goiás

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_go.py`; dados em `dados/estaduais/GO/`. 43 deputados.

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome, partido, e-mail, foto, nome civil | Alego, `portal.al.go.leg.br/deputados/em-exercicio` e `/perfil/<id>` | mostrado no site |
| Requerimentos de 2023 (autoria) e etapa padrão | Alego Transparência, `/api/transparencia/requerimentos` (a API só lista até 2023) | mostrado no site |
| Projetos de lei e histórico de tramitação | Alego, `processos/busca-avancada`; `alegodigital.al.go.leg.br/spl/` | disponível na fonte, não coletado (a busca devolve vazio sem os parâmetros certos, a simples dá 500; o SPL falha no TLS) |
| Votações nominais 2023+ (2.114 votações) | Alego Transparência, `votacoes.json?tipo=detalhes&ano=` | mostrado no site |
| Verba indenizatória mensal 2023-2026 (valor apresentado e indenizado) | Alego Transparência, `/api/transparencia/verbas_indenizatorias`; sem fornecedor nem categoria | mostrado no site |
| Regras da verba e das diárias (Resolução 1.531/2015 e decretos) | Alego Transparência, `legislacoes` | mostrado no site (página da Assembleia) |
| Remuneração 2026 | Alego Transparência, `/api/transparencia/remuneracoes?categoria=7` (vazio antes de 2026) | mostrado no site |
| Diárias dos deputados 2023-2026 | Alego Transparência, `/api/transparencia/diarias` | mostrado no site |
| Contratos (empenhado e pago, CNPJ, PDF) e atas de registro de preço do órgão | Alego Transparência, `contratos-e-convenios/contratos` e `/atas-de-registro-de-preco` | mostrado no site (página da Assembleia) |
| Presença | Alego Transparência | disponível na fonte, não coletado (a API só traz datas e pauta das sessões) |
| Emendas | Alego | não existe |

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do prefeito de Goiânia à Câmara Municipal | igual ao comum; fonte: SUAP da Câmara de Goiânia; arquivos `prefeitura_2025` e `prefeitura_2026` | mostrado no site |

## MA: Maranhão

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

sem coletor; motivo: `sistemas.al.ma.leg.br` e `www.al.ma.leg.br` não respondem (timeout desta rede em 2026-10-22 e 2026-11-30, e do Actions em 2026-11-13). Deputados: só o TSE. Despesa com pessoal da Assembleia: SICONFI (ver "Finanças do estado"). Detalhes: `DADOS_FALTANTES.md`.

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

sem coletor para São Luís: site da Câmara de São Luís responde 403 (ver `dados/municipais/capitais_sem_dados.md`).

## MG: Minas Gerais

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_mg.py`; dados em `dados/estaduais/MG/`. 77 deputados em exercício; 72 ligam à ficha do TSE. A API e o site deram timeout desta rede em 2026-10-24 e responderam em 2026-11-30.

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome, partido, nome civil, e-mail | ALMG, API `dadosabertos.almg.gov.br/api/v2/deputados/em_exercicio` e `lista_telefonica` | mostrado no site |
| Foto | ALMG, `www.almg.gov.br/a-assembleia/deputados/legislatura-atual/fotos/{id}.jpg` | disponível na fonte, não coletado (a API não dá a URL; o site usa a do TSE) |
| Ficha: naturalidade, nascimento, profissão, redes sociais; comissões, pronunciamentos, reuniões | ALMG, `deputados/{id}` e rotas de comissões | disponível na fonte, não coletado |
| Proposições de autoria 2023-2026 (PL, PLC, PEC, RQC, RQN etc.) | ALMG, `proposicoes/pesquisa/direcionada` (leitura incremental por `ord=3`) | mostrado no site |
| Tramitação (`movimentos`) e etapa padrão | ALMG, `listaHistoricoTramitacoes` do mesmo item | mostrado no site |
| Verba indenizatória 2025-2026 por nota (tipo, fornecedor, CNPJ, data, valor) | ALMG, `prestacao_contas/verbas_indenizatorias/deputados/{id}/{ano}/{mes}` | mostrado no site |
| CSV `verbas-indenizatorias` 2019-2026 | ALMG, arquivos abertos | disponível na fonte, não coletado (sem valores, emitente e CNPJ) |
| Pautas e resultados de plenário, contratos vigentes, atas de registro de preço, normas, regras da verba | ALMG: `uriPauta`/`uriResultado` do plenário, `prestacao_contas/contratos/indexados`, `/transparencia/contratos/ARP/`, `legislacao/mineira/pesquisa/direcionada`, Deliberação da Mesa 2.446/2009 | disponível na fonte, não coletado (rotas em `docs/levantamento_estaduais/MG.md`) |
| Votações nominais, presença | ALMG | não existe (Swagger sem rota; testar `plenario/reunioes/detalhes`) |
| Remuneração nominal, diárias, gabinete, emendas | ALMG | não existe (só o subsídio fixo e PDFs agregados; diárias e gabinete não aparecem na transparência) |

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

sem coletor para Belo Horizonte: site da Câmara de Belo Horizonte inalcançável da rede onde se testou (ver `dados/municipais/capitais_sem_dados.md`).

## MS: Mato Grosso do Sul

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_ms.py`; dados em `dados/estaduais/MS/`. 24 deputados; a lista é a dos eleitos de 2022 do TSE (a página da Assembleia é HTML dinâmico).

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome, partido, nome civil | TSE 2022 (a lista da ALEMS não foi achada em formato coletável) | mostrado no site |
| Foto e e-mail da Assembleia | ALEMS | não existe (não achados) |
| CEAP 2023-2026 por nota (categoria, fornecedor, CNPJ, valor, comprovante em PDF) | ALEMS, `transparencia2.al.ms.gov.br/ceap/notas/exportar-csv?ano=` | mostrado no site |
| CEAP: `documento`, `emissao` e comprovante em PDF de cada nota | mesmo CSV | mostrado no site |
| CEAP de substitutos sem ficha no TSE (Gleice Jane Barbosa, Neno Razuk e outros) | mesmo CSV | disponível na fonte, não coletado (sem deputado eleito de 2022 para ligar) |
| Regras da verba (página da CEAP e Ato 52/2019 da Mesa) | `transparencia2.al.ms.gov.br/pagina/ceap`, `gerdocumento/5477` | mostrado no site (página da Assembleia) |
| Remuneração mensal 2023-2026 (créditos, débitos, líquido; só quem fecha com o subtotal do PDF) | portal antigo ALEMS, `gerdocumento/1201` (PDF mensal lido com pypdf) | mostrado no site |
| Pautas e ordem do dia (projeto, processo, autor, ementa; autor ligado ao deputado) e atas das sessões (link) | `al.ms.gov.br/Pauta`, `/Ordemdodia`; atas `gerdocumento/2128` | mostrado no site |
| Contratos por processo e atas de adesão (só título e links, sem fornecedor nem valor; PNCP sem dados do CNPJ) | portal antigo ALEMS, `gerdocumento/1230` a `1236` e `1887` | mostrado no site (página da Assembleia) |
| Diárias | ALEMS, `/consulta-diarias` | não existe (2021-2026 só "Não houve despesa") |
| Proposições e votações nominais | SGPL, `sgpl.consulta.al.ms.gov.br` | bloqueado (desafio captcha/proof-of-work) |
| Presença, gabinete, normas com autoria, emendas | ALEMS | não existe (não publicados; `consulta-servidores` não traz lotação) |

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

sem coletor para Campo Grande: site da Câmara de Campo Grande só responde com reCAPTCHA (ver `dados/municipais/capitais_sem_dados.md`).

## MT: Mato Grosso

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_mt.py`; dados em `dados/estaduais/MT/`. 24 deputados; a lista vem do portal de transparência (Elotech). O coletor de gabinete, contratos e regras foi escrito sem teste ao vivo (HTTP 451 desta rede em 2026-11-02; a API respondeu em 2026-11-30): amostras a regravar.

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome civil, matrícula; partido e nome parlamentar via TSE (23 de 24) | ALMT, API Elotech `almt.eloweb.net/portaltransparencia-api/api/servidores?cargo=DEPUTADO` | mostrado no site |
| Foto | `www.al.mt.gov.br` | disponível na fonte, não coletado (só responde do Actions) |
| Remuneração mensal 2023-2026 (vencimentos, descontos, proventos; 13º como linha extra) | ALMT, Elotech `/servidores/{matrícula}`, `dadosFinanceiros` | mostrado no site |
| Diárias 2023-2026 (só as dos deputados) | ALMT, Elotech `/diarias` | mostrado no site |
| Gabinete: servidores ativos com lotação `GAB DEP <nome>` | ALMT, Elotech `/servidores?lotacao=GAB` | mostrado no site |
| Contratos e atas de registro de preço do órgão (fornecedor, CNPJ, valor, vigência, PDFs) | ALMT, Elotech `/contratos`, `/contratos/arquivos` | mostrado no site (página da Assembleia) |
| Regras das diárias (resolução e tabela, links) | ALMT, Elotech `/publicacoes` | mostrado no site (página da Assembleia) |
| Verbas, cotas parlamentares, emendas | ALMT, Elotech | não existe (rotas vazias) |
| Projetos, votações nominais, presença | `www.al.mt.gov.br` | disponível na fonte, não coletado (o portal Elotech não tem essas rotas; o site só responde do Actions) |
| Remuneração: `folha`; diárias: `dataFim`, `passagem`, `quantidade`, `anulado`, `situacao`, `empenho` | Elotech | coletado, não usado no site |

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

sem coletor para Cuiabá: site da Câmara de Cuiabá responde "Request Rejected" (firewall) (ver `dados/municipais/capitais_sem_dados.md`).

## PA: Pará

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_pa.py`; dados em `dados/estaduais/PA/`. 41 deputados; 37 ligam à ficha do TSE.

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome, partido, foto, ficha, e-mail, nome civil | ALEPA, `alepa.pa.gov.br/Transparencia/FrequenciaSessoes` (cartões) e fichas | mostrado no site |
| Presença mensal desde fev/2023 (presente, licenciado, ausente) | ALEPA, `FrequenciaSessoes` (POST de callback DevExpress) | mostrado no site |
| Votações nominais desde fev/2023 (157 votações; sem ementa) | ALEPA, `/Legislativo/VotacoesNominais` e `DetalhesVotacaoNominal` | mostrado no site |
| Votos de 4 nomes de urna sem ligação (Delegado Toni Cunha, Eliel Faustino, Igor Normando, Torrinho Torres) | mesma página | disponível na fonte, não coletado (nome sem par não é gravado) |
| Verba indenizatória 2023-2026 por liquidação (data, classificação, descrição, valor) | ALEPA, painéis Quartertec (`alepa.quartertec.com.br`, dashboards 57 e 58); sem fornecedor | mostrado no site |
| Verba de gabinete: total mensal e nº de assessores (só jun a set/2026) | ALEPA, SIGEP `frame_verbagabinete.php` | mostrado no site |
| Gabinete: servidores ativos com lotação `GAB. DEP. <nome>` | ALEPA, SIGEP `downloadcsvpessoal.php` | mostrado no site |
| Remuneração do deputado 2026 (bruto, líquido e componentes por mês) | ALEPA, SIGEP `frame_servidores.php` + `detalhecc.php` | mostrado no site |
| Diárias dos parlamentares 2023-2026 | ALEPA, painéis Quartertec; destino e motivo em texto livre | mostrado no site |
| Verba: `data`, `descricao`, `assessores`; diárias: `categoria`, descrição com destino e motivo | painéis Quartertec e SIGEP | coletado, não usado no site |
| Leis 2025-2026 (catálogo sem autoria nem data: tipo, número, ementa, PDF) | ALEPA, `bancodeleis.alepa.pa.gov.br/api/leis.php` | mostrado no site (página da Assembleia) |
| Pautas e atas 2025-2026 (links por data) | ALEPA, `CallbackPanelPautas` e `CallbackPanelAtas` | mostrado no site (documentos das votações) |
| Contratos (fornecedor só por nome, sem valor) e atas de registro de preço do órgão | ALEPA, Quartertec `dashboard52` e `dashboard59` | mostrado no site (página da Assembleia) |
| Licitações e contratações diretas 2023+ (valor estimado, empresa por nome) | ALEPA, Quartertec `dashboard59` | mostrado no site (página da Assembleia) |
| Anexos de contratos e licitações | ALEPA | disponível na fonte, não coletado (URL de download não achada) |
| Proposições (projetos de autoria) | ALEPA | disponível na fonte, não coletado (paginação do pager DevExpress não resolvida); sem elas, não há "na pauta desta semana" |
| Emendas estaduais | portal do Estado, `www.sistemas.pa.gov.br/portaltransparencia/emendas-parlamentares-estaduais` | disponível na fonte, não coletado |
| Regras da verba | ALEPA | não existe (não publicadas) |

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

sem coletor para Belém: listagens de Belém vêm vazias ou sem autor para projetos do Executivo (ver `dados/municipais/capitais_sem_dados.md`).

## PB: Paraíba

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estaduais.py` (SAPL), dados em `dados/estaduais/PB/`. A lista de deputados do SAPL não traz partido (vem do TSE). O SAPL da PB recusa conexão com frequência: a sessão tira o host da coleta depois de 6 falhas seguidas.

| Dado | Fonte | Status |
|---|---|---|
| Deputados | igual ao comum; 41 deputados; host `sapl.al.pb.leg.br` | mostrado no site |
| Projetos (autoria) | igual ao comum; matérias por ano: 2023: 1660, 2024: 2008, 2025: 2978, 2026: 1887 | mostrado no site |
| Tramitação (`movimentos`) | igual ao comum | mostrado no site |
| Votações nominais | igual ao comum; 232 votações com votos nominais | mostrado no site |
| Presença, cota/verba, remuneração, diárias, gabinete, contratos, emendas, pautas e atas, normas com autoria | portal de transparência da Assembleia (não investigado; ver `DADOS_FALTANTES.md`) | disponível na fonte, não coletado |

### Governo do estado

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do governador à Assembleia | igual ao comum; arquivos `governo_2023` a `governo_2026` | mostrado no site |

### Prefeitura da capital

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do prefeito de João Pessoa à Câmara Municipal | igual ao comum; fonte: SAPL da Câmara de João Pessoa; arquivos `prefeitura_2025` e `prefeitura_2026` | mostrado no site |

## PE: Pernambuco

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_pe.py`; dados em `dados/estaduais/PE/`. 49 deputados em exercício; 8 não ligam à ficha do TSE (suplentes em exercício).

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome parlamentar, partido, e-mail, foto | ALEPE, `alepe.pe.gov.br/servicos/transparencia/dep/deputados.php?leg=-16` e `dadosabertos.alepe.pe.gov.br/api/v1/parlamentares/` | mostrado no site |
| Nome civil | ALEPE | não existe (a fonte não dá) |
| Projetos, indicações e requerimentos de autoria 2023-2026 (ementa) | ALEPE, `dadosabertos.alepe.pe.gov.br/api/v1/proposicoes/`; autor ligado por nome | mostrado no site |
| Situação, tramitação e texto das proposições | ALEPE | disponível na fonte, não coletado (a API só dá a ementa) |
| Verba indenizatória 2023-2026 por nota (rubrica, data, empresa, CNPJ, valor, pedido ou complemento) | ALEPE, `adm/verbaindenizatoria*.php` | mostrado no site |
| Gabinete: servidores com lotação "GAB.DEP. <nome>" (sem valores) | ALEPE, `dadosabertos.alepe.pe.gov.br/api/v1/servidores/` | mostrado no site |
| Contratos do órgão 2023-2026 (fornecedor, CNPJ, valor, vigência) | ALEPE, `dadosabertos.alepe.pe.gov.br/api/v1/contratos/` (~650 desde 2013) | mostrado no site (página da Assembleia) |
| Remuneração | ALEPE, API `remuneracao` | não existe por pessoa (só a tabela por cargo) |
| Presença e votações nominais | ALEPE | não existe em fonte aberta (`legis.alepe.pe.gov.br` só tem tela de login) |
| Diárias | ALEPE | não existe (não achadas na transparência) |
| Emendas, licitações | ALEPE, `/financas` | disponível na fonte, não coletado (não investigadas; emendas impositivas aparecem só em requerimentos) |

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

sem coletor para Recife: SAPL do Recife em manutenção (503) (ver `dados/municipais/capitais_sem_dados.md`).

## PI: Piauí

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estaduais.py` (SAPL), dados em `dados/estaduais/PI/`. A lista de deputados do SAPL não traz partido (vem do TSE).

| Dado | Fonte | Status |
|---|---|---|
| Deputados | igual ao comum; 42 deputados; host `sapl.al.pi.leg.br` | mostrado no site |
| Projetos (autoria) | igual ao comum; matérias por ano: 2023: 532, 2024: 356, 2025: 480, 2026: 281 | mostrado no site |
| Tramitação (`movimentos`) | igual ao comum | mostrado no site |
| Votações nominais | igual ao comum; 150 votações com votos nominais | mostrado no site |
| Presença, cota/verba, remuneração, diárias, gabinete, contratos, emendas, pautas e atas, normas com autoria | portal de transparência da Assembleia (não investigado; ver `DADOS_FALTANTES.md`) | disponível na fonte, não coletado |

### Governo do estado

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do governador à Assembleia | coletor roda, mas não achou matérias do governador no SAPL (arquivos `governo_<ano>.json` vazios); sem dados, a página cai no texto padrão | mostrado no site |

### Prefeitura da capital

sem coletor para Teresina: acompanhamento de processos de Teresina pede número e senha; portal da transparência fora do ar (ver `dados/municipais/capitais_sem_dados.md`).

## PR: Paraná

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_pr.py`; dados em `dados/estaduais/PR/`. 54 deputados. Desde 2026-10-31 o coletor relê só 2026 (`PRIMEIRO_ANO`); os arquivos de 2023 a 2025 ficam como estão. Em 2026-11-29/30 o portal de transparência respondeu 403 (daqui e do Actions): pautas paradas em 2026-11-09.

| Dado | Fonte | Status |
|---|---|---|
| Deputados | ALEP, `assembleia.pr.leg.br/deputados/conheca` | mostrado no site |
| Proposições de autoria 2023-2026 | ALEP, POST `webservices.assembleia.pr.leg.br/api/public/proposicao/filtrar`; autor só por nome, ligado por nome | mostrado no site |
| Trâmites das proposições | ALEP, webservice | não existe (`tramites` vazio em 2026; o detalhe devolve erro `ORA-00942`) |
| Votações nominais 2026 (687 votações, voto por deputado) | ALEP, `/api/votacoes/dados-abertos` (ZIP de planilhas por sessão em `storage2.assembleia.pr.leg.br`) | mostrado no site |
| Votações nominais de 2023 a 2025 | mesma fonte (ZIPs em 86% a 90% das sessões) | disponível na fonte, não coletado |
| Normas legais de autoria de deputado (2026) | ALEP, POST `webservices.assembleia.pr.leg.br/api/public/norma-legal/filtrar` | mostrado no site |
| Presença | ALEP, `/api/presenca/ano` | mostrado no site |
| Remuneração 2026 | ALEP, `transparencia.assembleia.pr.leg.br/api/remuneracao` | mostrado no site |
| Diárias (ligadas por nome civil) | ALEP, `/api/diarias` | mostrado no site |
| Gabinete: servidores com lotação `GAB. DEP. <nome>` (sem valores) | ALEP, `/api/remuneracao/recente` | mostrado no site |
| Pautas (Ordem do Dia, CCJ, comissões) e atas de 2026, com os projetos de cada pauta ("na pauta desta semana") | ALEP, `/plenario/pautas/*/ajax`, `/plenario/atas-sessoes-plenarias/ajax`; PDFs em `storage2` | mostrado no site |
| Contratos, atas de registro de preço e de adesão do órgão 2026 (fornecedor sem CNPJ, valor, vigência) | ALEP, `/compras-e-licitacoes/contratos/contratos`, `/api/atas-registro-preco`, `/api/atas-adesao` | mostrado no site (página da Assembleia) |
| Regras do ressarcimento (resolução 06/2025) | ALEP, `/legislacao/atos-normativos-proprios/ressarcimento-atividade-parlamentar` | mostrado no site (página da Assembleia) |
| Ressarcimento de despesas (verba) | ALEP, `consultas.assembleia.pr.leg.br` | bloqueado (reCAPTCHA) |
| Passagens, cartões e estoque por deputado | ALEP, `/api/passagens`, `/api/cartoes`, `/api/estoque` | não existe (vazios ou sem deputado; o coletor avisa se passarem a trazer) |
| Dispensas, RREO, gestão fiscal | ALEP, `/api/dispensas`, `/api/rreo`, `/api/gestao_fiscal` | bloqueado (403 ou reCAPTCHA) |
| Licitações, obras, ordem cronológica, receitas | ALEP, transparência | disponível na fonte, não coletado |
| Emendas | ALEP | disponível na fonte, não coletado (não investigadas) |

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

sem coletor para Curitiba: consulta de proposições de Curitiba exige CAPTCHA (ver `dados/municipais/capitais_sem_dados.md`).

## RJ: Rio de Janeiro

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_rj.py`; dados em `dados/estaduais/RJ/`. 70 deputados; a lista é a dos eleitos de 2022 do TSE (`www.alerj.rj.gov.br/Deputados` dá 404). O servidor Lotus Notes (`alerjln1`) e o portal da transparência são lidos em paralelo, cada um com o seu ritmo.

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome, partido, e-mail | TSE 2022 (suplentes em exercício ficam de fora) | mostrado no site |
| Foto | ALERJ | não existe (não existe na fonte lida) |
| Presença mensal em sessões (faltas; 2026) | ALERJ, Lotus Notes `alerjln1.alerj.rj.gov.br/ordemdia.nsf/presint?OpenForm` | mostrado no site |
| Proposições 2023-2026 (PEC, PLC, PL, PDL, PR, indicação legislativa) com autores | ALERJ, `scpro2327.nsf` (busca por deputado) | mostrado no site |
| Normas com autoria 2023-2026 (lei, lei complementar, decreto legislativo, resolução) | ALERJ, `contlei.nsf`; resoluções de 2025-2026 batem o teto de 1000 linhas da busca | mostrado no site |
| Pautas plenárias (com os projetos de cada uma, "na pauta desta semana") e atas de comissões (links) | ALERJ, `ordemdia.nsf`, `compcom.nsf`, `comtemp.nsf` | mostrado no site |
| Contratos 2024-2026 (número, objeto, CNPJ, valor, situação) e atas de registro de preço (link) | ALERJ, transparência `/118` (PDF lido com pypdf) e `/51` | mostrado no site (página da Assembleia) |
| Emendas impositivas 2025-2026 (autor, valor, órgão, função, objeto, beneficiário, município) | ALERJ, transparência `/121` (XLSX por ano) | mostrado no site |
| Emendas: `numero`, `beneficiario`, `municipio`, `valor` | XLSX `/121` | coletado, não usado no site |
| Acompanhamento da execução das emendas | ALERJ, `/134` | disponível na fonte, não coletado (só painéis Data Studio e Power BI) |
| Diárias `/119`, viagens `/66`, folha `/73`, benefícios `/33` | ALERJ, transparência | disponível na fonte, não coletado (só PDF; `/73` é de servidores) |
| Subsídio dos deputados | ALERJ, `/62` | não existe (página sem arquivo; só o texto constitucional) |
| Verba de gabinete | ALERJ, `docigp.alerj.rj.gov.br/transparencia` | disponível na fonte, não coletado (aplicação com login e consulta, não explorada) |
| Votações nominais | ALERJ | não existe em fonte aberta achada (a `ordemdia` só traz a pauta) |
| Indicações, requerimentos, moções, ofícios; projetos do Executivo | ALERJ, `scpro2327.nsf` | disponível na fonte, não coletado (a busca é por deputado) |

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

sem coletor para Rio de Janeiro: site da Câmara do Rio inalcançável da rede onde se testou (ver `dados/municipais/capitais_sem_dados.md`).

## RN: Rio Grande do Norte

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_rn.py`; dados em `dados/estaduais/RN/`. 24 deputados; 23 ligam à ficha do TSE.

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome civil, partido atual, foto | ALRN, API `api-transparencialegislativa.al.rn.leg.br/elegis-api-transp-legislativa/parlamentar` | mostrado no site |
| E-mail | ALRN, `www.al.rn.leg.br/deputado/<id>/<slug>` | disponível na fonte, não coletado (não vem na API) |
| Projetos 2023-2026 (só "Projeto" e "Proposta"; autoria por iniciativa) | ALRN, API `processo?iniciativa=` | mostrado no site |
| Tramitação (`movimentos`) | ALRN, API `processo/<id>/tramitacao` | mostrado no site |
| Normas de iniciativa de deputado (6 em 2025) | ALRN, API `processo?tipoPropositura=` confirmado pela tramitação | mostrado no site |
| Requerimentos, indicações, ofícios | ALRN, API | disponível na fonte, não coletado |
| Votações nominais de plenário (86; votos secretos só como placar) | ALRN, API `processo/ultimas-votacoes` e `detalhamento-votacao` | mostrado no site |
| Votações de comissão | ALRN, API | disponível na fonte, não coletado (sem campo de comissão no contrato) |
| Presença 2024-2026 em sessões plenárias | ALRN, API `reuniao/presenca/<id>` | mostrado no site |
| Pautas (ordem do dia e expediente, com os projetos de cada sessão) e atas (link) | ALRN, API `processo?reuniao=` e `legis-videos/reuniao/<id>` | mostrado no site |
| Contratos e atas de registro de preço do órgão (fornecedor, CNPJ e valor nos contratos) | PNCP, CNPJ 08.493.371/0001-64 | mostrado no site (página da Assembleia) |
| Cotas (CEAP), gabinete, remuneração, regras do ressarcimento | ALRN, `api-transparencia.al.rn.leg.br` | bloqueado (401; token Bearer embutido no JS do site, não usado por ser credencial) |
| Diárias de deputados, emendas | ALRN | não existe (as diárias de `api-transparencia` só trazem servidores; emendas não encontradas) |

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do prefeito de Natal à Câmara Municipal | igual ao comum; fonte: SAPL da Câmara de Natal; arquivos `prefeitura_2025` e `prefeitura_2026` | mostrado no site |

## RO: Rondônia

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estaduais.py` (SAPL), dados em `dados/estaduais/RO/`. A lista de deputados do SAPL não traz partido (vem do TSE).

| Dado | Fonte | Status |
|---|---|---|
| Deputados | igual ao comum; 26 deputados; host `sapl.al.ro.leg.br` | mostrado no site |
| Projetos (autoria) | igual ao comum; matérias por ano: 2023: 601, 2024: 432, 2025: 756, 2026: 785 | mostrado no site |
| Tramitação (`movimentos`) | igual ao comum | mostrado no site |
| Votações nominais | igual ao comum; 367 votações com votos nominais | mostrado no site |
| Presença, cota/verba, remuneração, diárias, gabinete, contratos, emendas, pautas e atas, normas com autoria | portal de transparência da Assembleia (não investigado; ver `DADOS_FALTANTES.md`) | disponível na fonte, não coletado |

### Governo do estado

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do governador à Assembleia | igual ao comum; arquivos `governo_2023` a `governo_2026` | mostrado no site |

### Prefeitura da capital

sem coletor para Porto Velho: SAPL de Porto Velho não registra o autor nas matérias do Executivo (ver `dados/municipais/capitais_sem_dados.md`).

## RR: Roraima

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_rr.py`; dados em `dados/estaduais/RR/`. 25 deputados. Os links de download do portal expiram: a fonte guardada é a página da lista e o caminho "pasta/arquivo" em `arquivo`.

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome parlamentar, nome civil, partido, foto, e-mail, ficha | ALERR, `al.rr.leg.br/deputados-estaduais-2023/` e fichas | mostrado no site |
| Verba indenizatória de set/2025 em diante (categoria e valor por deputado e mês; ODT) | ALERR, `transparencia.al.rr.leg.br` (plugin WP Display Files) | mostrado no site |
| Diárias de out/2025 em diante (XLSX/ODS mensal) | ALERR, `transparencia.al.rr.leg.br` | mostrado no site |
| Gabinete: servidores de `GAB. DEP. <nome>` (cargo, símbolo, vínculo, admissão; sem remuneração) | ALERR, `gestao-de-pessoal-a-partir-de-set25` (`CONSULTA SERVIDORES.xlsx`) | mostrado no site |
| Contratos do órgão de out/2025 em diante (links dos PDFs; fornecedor e valor só no PDF) | ALERR, `contratos-a-partir-de-out25` | mostrado no site (página da Assembleia) |
| Contratos 2024-2026 com fornecedor, CNPJ e valor | PNCP, CNPJ 34.808.220/0001-68 (`pncp_<ano>.json`, junto ao contrato do portal quando é o mesmo) | mostrado no site (página da Assembleia) |
| Licitações e contratações diretas de out/2025 em diante | ALERR, `licitacoes-a-partir-de-out25` (XLSX mensal) | mostrado no site (página da Assembleia) |
| Verba: `item`, `grupo`; envelope `mesesColetados`; diárias: `dataFim` | ODT e XLSX | coletado, não usado no site |
| Projetos, votações nominais, presença | ALERR, `sapl.al.rr.leg.br` | bloqueado (403 a cliente automatizado, também do Actions) |
| Remuneração por deputado | ALERR | não existe (planilha de servidores sem remuneração e resumos de folha em PDF) |
| Emendas | ALERR | não existe (link vazio `#` no portal) |

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do prefeito de Boa Vista à Câmara Municipal | igual ao comum; fonte: SAPL da Câmara de Boa Vista; arquivos `prefeitura_2025` e `prefeitura_2026` | mostrado no site |

## RS: Rio Grande do Sul

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_rs.py`; dados em `dados/estaduais/RS/`. 55 deputados; a lista é a dos eleitos de 2022 do TSE (`www.al.rs.gov.br` e www2/ww3 não respondem, nem do Actions).

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome parlamentar, nome civil, partido | TSE 2022 | mostrado no site |
| Foto, e-mail, link da ficha da Assembleia | `www.al.rs.gov.br` | bloqueado (sem resposta) |
| Diárias 2023-2026 (só linhas cujo favorecido casa com um deputado) | CKAN `dados.rs.gov.br`, pacote "Diárias do Estado" (ZIP por ano; deu timeout no teste de 2026-10-24) | mostrado no site |
| Diárias: `dataFim`, `tipo`, `origem`, `empenho`; destino e motivo do CSV | CKAN `dados.rs.gov.br` | coletado, não usado no site |
| Remuneração dos deputados | CKAN `dados.rs.gov.br` (folha estadual) | disponível na fonte, não coletado (dado por deputado não confirmado) |
| Projetos, votações nominais, presença, gabinete, contratos | `www.al.rs.gov.br` | bloqueado (sem resposta; o CKAN não tem pacote legislativo nem contratos da Assembleia) |
| Emendas | portal do Estado, `www.transparencia.rs.gov.br/emendas-parlamentares/` | disponível na fonte, não coletado (é do Executivo) |
| Verba ou cota de gabinete | portal do Estado e CKAN | não existe (não achada; painel de diárias em Power BI manda pedir pela LAI) |

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

sem coletor para Porto Alegre: site da Câmara de Porto Alegre inalcançável da rede onde se testou (ver `dados/municipais/capitais_sem_dados.md`).

## SC: Santa Catarina

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_sc.py`; dados em `dados/estaduais/SC/`. 41 deputados; 37 ligam à ficha do TSE.

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome civil, nome de urna, partido, e-mail | ALESC, `transparencia.alesc.sc.gov.br/deputados` + TSE | mostrado no site |
| Foto | ALESC | não existe (não existe na fonte lida) |
| Proposições de autoria 2023-2026 (autor por nome; incremental por data de abertura) | ALESC, e-Legis `portalelegis.alesc.sc.gov.br/proposicoes/processo-legislativo` | mostrado no site |
| Tramitação (`movimentos`) e etapa padrão | ALESC, e-Legis `/proposicoes/<codigo>` (até 400 leituras por execução) | mostrado no site |
| Gabinetes parlamentares (cota de exercício) 2023-2026, com favorecido | ALESC, `/gabinetes-parlamentares/csv/<ano>` | mostrado no site |
| Regras da cota de gabinete | ALESC, `leis.alesc.sc.gov.br/alesc/regulamentacao-interna` | mostrado no site (página da Assembleia) |
| Diárias e passagens dos deputados 2023-2026 | ALESC, `/diarias/csv/<ano>` | mostrado no site |
| Diárias: destino e motivo | ALESC, relatório de cada concessão | disponível na fonte, não coletado (só no relatório) |
| Remuneração (contracheque) 2025-2026 | ALESC, `/deputados/contracheque/<id>?ano=&mes=` | mostrado no site |
| Gabinete: servidores do setor `GAB DEP <nome>` (sem valores) | ALESC, `/servidores?setor_id=<id>` | mostrado no site |
| Presença em sessões plenárias (por sessão desde fev/2023, somada por mês) | ALESC, e-Legis `/sessoes-plenarias/<codigo>/presenca` | mostrado no site |
| Presença em comissões | ALESC, `/comissoes-permanentes/presenca` | disponível na fonte, não coletado |
| Contratos e atas de registro de preço do órgão (fornecedor, CNPJ, valor) | ALESC, `/contratos?ano_vigencia=` (cards HTML) | mostrado no site (página da Assembleia) |
| Verba: `data`, `trecho`; diárias: `quantidade`; deputados: `nomeFonte`; `presenca.json`: chave `sessoes` | CSV e e-Legis | coletado, não usado no site |
| Votações nominais | ALESC, e-Legis | não existe nas sessões amostradas (só votação simbólica; extrato por Ajax, sem exportação) |
| Normas com autoria | ALESC, busca de leis | não existe em formato exportável (a autoria vem da proposição) |
| Despesas, pagamentos a credores, receitas | ALESC, CSV `/despesas/dados-abertos`, `/pagamentos/dados-abertos`, `/receitas/dados-abertos` | disponível na fonte, não coletado (do órgão, não por deputado) |

### Governo do estado

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do governador à Assembleia | proposições de autoria do governador no e-Legis, lidas pelo coletor da Assembleia; arquivos `governo_2023` a `governo_2026` | mostrado no site |

### Prefeitura da capital

sem coletor para Florianópolis: site da Câmara de Florianópolis só responde com reCAPTCHA (ver `dados/municipais/capitais_sem_dados.md`).

## SE: Sergipe

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_se.py`; dados em `dados/estaduais/SE/`. 24 deputados; 23 ligam à ficha do TSE.

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome, partido atual, foto, link da ficha no Alese Legis | Alese, carrossel de `al.se.leg.br`; nome civil completado pelo TSE quando um só eleito casa | mostrado no site |
| E-mail | Alese | não existe (não aparece na página inicial) |
| Ressarcimento dos deputados (verba) 2023-2026: inciso do art. 4º, valor, mês; sem fornecedor | Alese, `wp-json/wp/v2/pages?slug=ressarcimento-dos-deputados` (PDF mensal lido com pypdf) | mostrado no site |
| Remuneração 2025-2026 (bruto, descontos, líquido; 16 dos 24 têm linha com cargo "Deputado") | Alese, `subsidio-e-remuneracoes` (PDF mensal) | mostrado no site |
| Folha de 2023 e 2024 | mesma página | disponível na fonte, não coletado (outro layout de PDF) |
| Gabinete: servidores de "GABINETE DO DEPUTADO <nome>" do último mês (sem valores) | mesma folha em PDF | mostrado no site |
| Contratos e atas de registro do órgão (título e link) | Alese, `wp-json/wp/v2/pages?slug=contratos` | mostrado no site (página da Assembleia) |
| Contratos 2024-2026 com fornecedor, CNPJ e valor | PNCP, CNPJ 13.170.840/0001-44 (`pncp_<ano>.json`; parte pode aparecer duas vezes, a página avisa) | mostrado no site (página da Assembleia) |
| Diárias | Alese, `.../despesas/diarias/` | disponível na fonte, não coletado (PDF sem separador confiável de motivo, destino e cargo) |
| Emendas parlamentares | Alese | disponível na fonte, não coletado (só um painel Power BI do Executivo) |
| Projetos, normas, votações, presença, pautas, atas | Alese Legis, `aleselegis.al.se.leg.br` | bloqueado (timeout, também do Actions; o ITGP diz que a Alese não publica pautas, presença nem votação nominal) |

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

sem coletor para Aracaju: SAPL antigo de Aracaju responde 503 (só HTTP) (ver `dados/municipais/capitais_sem_dados.md`).

## SP: São Paulo

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estadual_sp.py`; dados em `dados/estaduais/SP/`. 94 deputados. A coleta do zero leva cerca de 30 min, acima do prazo de 25 min do job (termina na segunda execução); com cache, cerca de 1 min.

| Dado | Fonte | Status |
|---|---|---|
| Deputados: nome, partido, foto, e-mail, nome civil | Alesp, `al.sp.gov.br/repositorioDados` (`deputados.xml`) | mostrado no site |
| Verba de gabinete 2023+ com CNPJ | Alesp, `despesas_gabinetes_<ano>.xml` | mostrado no site |
| Regras da verba (Ato 02/2002, Resoluções 822/2001 e 824/2002) | Alesp, `www.al.sp.gov.br/deputado/contas/` | mostrado no site (página da Assembleia) |
| Remuneração (folha de subsídio por mês) | Alesp, `folha-deputados-<ano>-<mês>.html` | mostrado no site |
| Presença | Alesp, `legis-api-portal-prd.al.sp.gov.br` | mostrado no site |
| Projetos de autoria (só PL, PLC, PR, PDL, PEC, PCONST) | Alesp, `proposituras.zip` + `documento_autor.zip` | mostrado no site |
| Normas com autoria 2023-2026 (projetos de deputado que viraram norma) | Alesp, API `/processo?transformadoNorma=true` e `/processo/detalhes/todos/...` | mostrado no site |
| Pautas, ordem do dia e atas do plenário e das comissões (com os projetos de cada pauta, "na pauta desta semana") | Alesp, API `/sessoes-plenarias/*`, `/colegiado/reunioes`; documentos `www.al.sp.gov.br/legis/docs/...` | mostrado no site |
| Contratos, atas de registro de preço e dispensas do órgão (CNPJ, valor, vigência) | Alesp, `www.al.sp.gov.br/alesp/contratos/` e detalhe | mostrado no site (página da Assembleia) |
| Convênios e aditamentos | mesma página | disponível na fonte, não coletado (aditamentos só contados) |
| Requerimentos, indicações, moções | Alesp, `proposituras.zip` | disponível na fonte, não coletado (79 mil documentos) |
| Votações nominais | Alesp, `/sessao-plenaria/?tab=votacoes` | disponível na fonte, não coletado (só PDF por sessão) |
| Gabinete | Alesp, `funcionarios_lotacoes.xml` | não existe atualizado (parado em 05/2023) |
| Diárias e emendas | Alesp | não existe (sem fonte) |

### Governo do estado

sem coletor (depende do coletor da Assembleia)

### Prefeitura da capital

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do prefeito de São Paulo à Câmara Municipal | igual ao comum; fonte: SPLegis da Câmara de São Paulo (webservice); arquivos `prefeitura_2025` e `prefeitura_2026` | mostrado no site |

## TO: Tocantins

### Eleições (TSE)

| Dado | Fonte | Status |
|---|---|---|
| Eleitos (candidatura, bens, votos) | anos com arquivo: 2018, 2022, 2024, 2026; igual ao comum; 2022 e 2026 trazem deputado estadual | mostrado no site |
| Prestação de contas | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votação por seção | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Disputa (comparecimento e vagas) | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Votos por partido | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Coligações | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |
| Eleitorado | igual ao comum; anos com arquivo: 2022, 2024 | mostrado no site |

### Câmara dos Deputados

| Dado | Fonte | Status |
|---|---|---|
| Bancada federal do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Senado

| Dado | Fonte | Status |
|---|---|---|
| Senadores do estado e seus dados | igual ao comum (filtro por `uf`) | mostrado no site |

### Assembleia Legislativa

Módulo: `scripts/coletar_estaduais.py` (SAPL), dados em `dados/estaduais/TO/`. A lista de deputados do SAPL não traz partido (vem do TSE).

| Dado | Fonte | Status |
|---|---|---|
| Deputados | igual ao comum; 26 deputados; host `sapl.al.to.leg.br` | mostrado no site |
| Projetos (autoria) | igual ao comum; matérias por ano: 2023: 589, 2024: 394, 2025: 542, 2026: 275 | mostrado no site |
| Tramitação (`movimentos`) | igual ao comum | mostrado no site |
| Votações nominais | o SAPL não registra votos nominais (`votacoes.json` vazio) | não existe |
| Presença, cota/verba, remuneração, diárias, gabinete, contratos, emendas, pautas e atas, normas com autoria | portal de transparência da Assembleia (não investigado; ver `DADOS_FALTANTES.md`) | disponível na fonte, não coletado |

### Governo do estado

| Dado | Fonte | Status |
|---|---|---|
| Projetos, vetos e mensagens do governador à Assembleia | coletor roda, mas não achou matérias do governador no SAPL (arquivos `governo_<ano>.json` vazios); sem dados, a página cai no texto padrão | mostrado no site |

### Prefeitura da capital

sem coletor para Palmas: Palmas: sem dados atuais (ver `dados/municipais/capitais_sem_dados.md`).

## Coletado e não usado no site

Itens que já estão em `dados/` e que o site não exibe. A lista vem do status `coletado, não usado no site` dos blocos acima.

| Origem | Arquivo bruto | Campo | Observação |
|---|---|---|---|
| Câmara | `dados/deputados/<id>.json` | `coletadoEm` | data da coleta do deputado |
| Câmara | `dados/proposicoes_detalhe.json` | `finalizada`, `consultadoEm`, `codTipoTramitacao` | controle do cache; o código da situação sai no índice como `sc` |
| Câmara | `site/dados/deputado/<id>.json` | `despesas.porMes` | soma da cota por mês, gerada e não lida |
| Senado | `dados/senado_votacoes/<ano>.json` | `processo` | id do processo da votação |
| Senado | `dados/senado_materias.json` | arquivo todo (`situacao`, `dataSituacao`, `dataApresentacao`, `processo`) | só alimenta o resumo diário da página Histórico |
| SICONFI | `dados/siconfi/<UF>.json` | despesa bruta e líquida com pessoal, RCL, % da RCL e limites da LRF (RGF, Legislativo e Executivo) | do site só sai o custo da Casa (DCA, função Legislativa) |
| Assembleias | `dados/estaduais/<UF>/deputados.json` | `legislatura` | número da legislatura |
| Assembleias | `dados/estaduais/<UF>/materias_<ano>.json` | `idsAutores` | autores que não são deputados |
| Governos | `dados/estaduais/<UF>/governo_<ano>.json` | `idsAutores`, `emTramitacao` | só os campos de `gerar_governo` chegam ao site |
| Prefeituras | `dados/municipais/<UF>/prefeitura_<ano>.json` | `coletadoEm`, `idsAutores`, `emTramitacao` | em SP também `enviados` e `vistos` (controle da coleta) |
| Assembleias | `dados/estaduais/CE/verbas_2022.json`; `emendas_2017..2022.json` (BA) | arquivos de anos anteriores a 2023 | `gerar_estaduais.py` só lê anos a partir de 2023 pelo nome do arquivo |
| Assembleias | `dados/estaduais/PA/verbas_<ano>.json`, `diarias_<ano>.json` | `data`, `descricao`, `assessores` (verba); `categoria` e destino/motivo em texto livre (diárias) | o resumo de diárias do site só traz total e quantidade por ano |
| Assembleias | `dados/estaduais/SC/verbas_<ano>.json`, `diarias_<ano>.json`, `deputados.json`, `presenca.json` | `data`, `trecho`; `quantidade`; `nomeFonte`; chave `sessoes` | `sessoes` guarda o cache por sessão lida |
| Assembleias | `dados/estaduais/RJ/emendas_<ano>.json` | `numero`, `beneficiario`, `municipio`, `valor` | o resumo de emendas do site só traz empenhado, pago e quantidade por ano |
| Assembleias | `dados/estaduais/RR/verbas_<ano>.json`, `diarias_<ano>.json` | `item`, `grupo`, `mesesColetados`, `dataFim` | extras além do contrato |
| Assembleias | `dados/estaduais/RS/diarias_<ano>.json` | `dataFim`, `tipo`, `origem`, `empenho` | extras além do contrato |
| Assembleias | `dados/estaduais/MT/remuneracao_<ano>.json`, `diarias_<ano>.json` | `folha`; `dataFim`, `passagem`, `quantidade`, `anulado`, `situacao`, `empenho` | o resumo de remuneração do site usa só o último mês |
| Assembleias | `dados/estaduais/ES/verbas_<ano>.json`, `diarias_<ano>.json` | `referencia`; `dataFim`, `pagoEm`, `motivo`, `destino` | extras além do contrato |
| TSE | `dados/tse/eleitorado/2022/ZZ.json`, `dados/tse/disputa/2022/ZZ.json` | eleitorado e disputa do exterior | nenhuma página de estado usa a chave ZZ |
| TSE | `dados/tse_bruto/motivo_cassacao/motivo_cassacao_2022.zip` e `_2024.zip` | motivos de indeferimento de candidatura | baixados por `baixar_tse.py`, sem coletor, fora do git |

## Comparação entre estados

Resumo das seções de Assembleia dos 27 estados, refeito em 2026-11-30 a partir dos arquivos de `dados/estaduais/<UF>/`. Objetivo: todos os estados com, no mínimo, a base de dados necessária (ver "Base mínima"). O que falta em cada UF e onde procurar: `DADOS_FALTANTES.md` (seções 2 e 3).

### Matriz UF × dado da Assembleia

Legenda: ✅ coletado e mostrado no site; ○ disponível na fonte e não coletado (inclui o que ainda não foi investigado); ✖ bloqueado ou inexistente. Partido e foto valem para o dado da Assembleia (nos estados do SAPL o partido vem só do TSE). Em ES, MS, RJ e RS a lista de deputados vem do TSE; em MT, do portal de transparência. O site mostra tudo o que é coletado a partir de 2023 (`gerar_estaduais.py`); os campos coletados e não usados estão em "Coletado e não usado no site". "Fornecedores" = fornecedor com CNPJ na verba; "Contratos" = contratos e atas do órgão (página da Assembleia).

| UF | Deputados | Partido | Foto | Projetos (autoria) | Votações nominais | Presença | Verba/cota | Fornecedores | Remuneração | Diárias | Emendas | Gabinete | Contratos | Pautas e atas | Normas com autoria |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AC | ✅ | ○ | ✅ | ✅ | ✅ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| AL | ✅ | ○ | ✅ | ✅ | ✖ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| AM | ✅ | ○ | ✅ | ✅ | ✅ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| AP | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ |
| BA | ✅ | ✅ | ✅ | ✅ | ✖ | ✅ | ✅ | ○ | ○ | ✖ | ✅ | ✖ | ✅ | ○ | ✖ |
| CE | ✅ | ✅ | ✅ | ✅ | ✅ | ✖ | ✅ | ✅ | ✅ | ✅ | ○ | ✅ | ✅ | ✖ | ✖ |
| DF | ✅ | ✅ | ✖ | ✅ | ○ | ○ | ✅ | ✅ | ✖ | ○ | ✖ | ✅ | ✅ | ○ | ○ |
| ES | ✅ | ✅ | ✖ | ✖ | ✖ | ✖ | ✅ | ✖ | ✖ | ✅ | ✖ | ✖ | ✖ | ✖ | ✖ |
| GO | ✅ | ✅ | ✅ | ✅ | ✅ | ○ | ✅ | ✖ | ✅ | ✅ | ✖ | ○ | ✅ | ○ | ○ |
| MA | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ |
| MG | ✅ | ✅ | ○ | ✅ | ✖ | ✖ | ✅ | ✅ | ✖ | ✖ | ✖ | ✖ | ○ | ○ | ○ |
| MS | ✅ | ✅ | ✖ | ✖ | ✖ | ✖ | ✅ | ✅ | ✅ | ✖ | ✖ | ✖ | ✅ | ✅ | ✖ |
| MT | ✅ | ✅ | ○ | ○ | ○ | ○ | ✖ | ✖ | ✅ | ✅ | ✖ | ✅ | ✅ | ○ | ○ |
| PA | ✅ | ✅ | ✅ | ○ | ✅ | ✅ | ✅ | ✖ | ✅ | ✅ | ○ | ✅ | ✅ | ✅ | ✖ |
| PB | ✅ | ○ | ✅ | ✅ | ✅ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| PE | ✅ | ✅ | ✅ | ✅ | ✖ | ✖ | ✅ | ✅ | ✖ | ✖ | ○ | ✅ | ✅ | ○ | ○ |
| PI | ✅ | ○ | ✅ | ✅ | ✅ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| PR | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✖ | ✖ | ✅ | ✅ | ○ | ✅ | ✅ | ✅ | ✅ |
| RJ | ✅ | ✅ | ✖ | ✅ | ✖ | ✅ | ○ | ○ | ✖ | ○ | ✅ | ○ | ✅ | ✅ | ✅ |
| RN | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ✅ | ✅ | ✅ |
| RO | ✅ | ○ | ✅ | ✅ | ✅ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ |
| RR | ✅ | ✅ | ✅ | ✖ | ✖ | ✖ | ✅ | ✖ | ✖ | ✅ | ✖ | ✅ | ✅ | ○ | ○ |
| RS | ✅ | ✅ | ✖ | ✖ | ✖ | ✖ | ✖ | ✖ | ○ | ✅ | ○ | ✖ | ✖ | ✖ | ✖ |
| SC | ✅ | ✅ | ✖ | ✅ | ✖ | ✅ | ✅ | ✅ | ✅ | ✅ | ○ | ✅ | ✅ | ○ | ✖ |
| SE | ✅ | ✅ | ✅ | ✖ | ✖ | ✖ | ✅ | ✖ | ✅ | ○ | ○ | ✅ | ✅ | ✖ | ✖ |
| SP | ✅ | ✅ | ✅ | ✅ | ○ | ✅ | ✅ | ✅ | ✅ | ✖ | ✖ | ✖ | ✅ | ✅ | ✅ |
| TO | ✅ | ○ | ✅ | ✅ | ✖ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ○ |

### Dados que só alguns estados têm

| Dado | UFs | Observação |
|---|---|---|
| Fornecedor com CNPJ na verba | CE, MG, MS, PE, SP | SC traz o favorecido sem CNPJ; BA tem o CNPJ só na página de cada lançamento |
| Presença em sessões plenárias | BA, PA, PR, RJ, RN, SC, SP | BA só até 18/06/2025 |
| Gabinete (servidores lotados no gabinete do deputado) | CE, MT, PA, PE, PR, RR, SC, SE | sem valores; o PA também traz total mensal e nº de assessores (jun a set/2026) |
| "Na pauta desta semana" na proposição | PR, RJ, RN, SP | PA tem pautas, mas não tem proposições |
| Normas com autoria | PR, RJ, RN, SP | PA publica só o catálogo de leis, sem autoria |
| Contratos com CNPJ e valor | CE, GO, MT, PE, RJ, RN, SC, SP; SE e RR pelo PNCP | BA, PA e PR trazem o fornecedor só pelo nome; MS só título e link |
| Licitações | PA, RR | — |
| Tramitação (`movimentos`) | SAPL, BA, CE, MG, RN, SC | PR com `tramites` vazio; GO só requerimentos |
| Projetos do governador à Assembleia | AC, AM, PB, RO, CE, SC | AL, PI e TO rodam e voltam vazios |
| Comprovante da despesa em PDF por item | MS, RR | `fonte` aponta para o PDF da nota (MS) ou a lista do mês (RR) |
| Votos secretos (só o placar) | RN | demais UFs só têm voto nominal |
| Remuneração com 13º em linha própria (`folha`) | MT | demais UFs não separam a folha |
| Emendas por deputado | BA, RJ | BA: despesas por deputado e ano do CKAN, com pagamentos de 2026; RJ: emendas impositivas 2025-2026 |
| Dados em UF sem Assembleia coletada (só TSE e SICONFI) | AP, MA | AP e MA sem resposta (só do Brasil) |

### Base mínima

Definição: para cada Assembleia, (1) deputados com partido e foto, (2) projetos com autoria, (3) votações nominais, (4) presença, (5) verba ou cota e (6) remuneração. São as oito primeiras colunas da matriz, sem fornecedores (deputados, partido, foto, projetos, votações, presença, verba, remuneração).

Estados que já atingem a base mínima: nenhum. Perto: CE, GO, PA, PR e SP (falta 1 item cada).

| UF | Itens que faltam | Total |
|---|---|---|
| AC | Partido, Presença, Verba/cota, Remuneração | 4 |
| AL | Partido, Votações nominais, Presença, Verba/cota, Remuneração | 5 |
| AM | Partido, Presença, Verba/cota, Remuneração | 4 |
| AP | Deputados, Partido, Foto, Projetos (autoria), Votações nominais, Presença, Verba/cota, Remuneração | 8 |
| BA | Votações nominais, Remuneração (presença só até 06/2025) | 2 |
| CE | Presença | 1 |
| DF | Foto, Votações nominais, Presença, Remuneração (só por cargo) | 4 |
| ES | Foto, Projetos (autoria), Votações nominais, Presença, Remuneração | 5 |
| GO | Presença | 1 |
| MA | Deputados, Partido, Foto, Projetos (autoria), Votações nominais, Presença, Verba/cota, Remuneração | 8 |
| MG | Foto, Votações nominais, Presença, Remuneração | 4 |
| MS | Foto, Projetos (autoria), Votações nominais, Presença | 4 |
| MT | Foto, Projetos (autoria), Votações nominais, Presença, Verba/cota | 5 |
| PA | Projetos (autoria) | 1 |
| PB | Partido, Presença, Verba/cota, Remuneração | 4 |
| PE | Votações nominais, Presença, Remuneração | 3 |
| PI | Partido, Presença, Verba/cota, Remuneração | 4 |
| PR | Verba/cota | 1 |
| RJ | Foto, Votações nominais, Verba/cota, Remuneração | 4 |
| RN | Verba/cota, Remuneração | 2 |
| RO | Partido, Presença, Verba/cota, Remuneração | 4 |
| RR | Projetos (autoria), Votações nominais, Presença, Remuneração | 4 |
| RS | Foto, Projetos (autoria), Votações nominais, Presença, Verba/cota, Remuneração | 6 |
| SC | Foto, Votações nominais | 2 |
| SE | Projetos (autoria), Votações nominais, Presença | 3 |
| SP | Votações nominais | 1 |
| TO | Partido, Votações nominais, Presença, Verba/cota, Remuneração | 5 |

Motivo e próximo passo de cada falta: `DADOS_FALTANTES.md`.
