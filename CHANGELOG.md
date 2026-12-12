# CHANGELOG

Só mudanças de comportamento: o que o site ou a coleta passa a fazer diferente. De onde vem cada dado está no registro (`fontes/*.yaml`, `ENDPOINTS.md`). As entradas anteriores à reconstrução estão em `docs/historico_changelog.md`.

## Calendário legislativo (2026-12-09)

- Nova coleta `calendario`, diária: sessões e reuniões de comissão da Câmara (Plenário e comissões, com a pauta de cada evento) e reuniões de comissão do Senado (com os itens e o resultado), de 7 dias atrás a 60 dias à frente; na coleta completa, desde 1º de janeiro. A pauta é relida de 3 dias atrás a 14 dias à frente (até 500 por coleta); depois disso fica a última lida. Cada item guarda só o rótulo e o id da proposição; ementa e autores vêm do índice de proposições.
- Nova página `calendario.html` (menu Atuação): grade do mês com a quantidade de compromissos e de votações por dia; ao escolher o dia, as votações nominais do Plenário (Câmara e Senado, com link para o placar) e a pauta de cada evento, com link para a proposição, ementa, relator e autores. Filtros por casa, por estado (projetos com algum autor do estado) e busca por proposição, assunto, órgão ou autor.
- A grade do calendário separa os compromissos por casa (C e S), marca com ★ os dias de sessão deliberativa do Plenário da Câmara, destaca os feriados nacionais de data fixa e o recesso parlamentar (18 a 31 de julho e 23 de dezembro a 1º de fevereiro), cada um com a lei ou o artigo da Constituição como fonte no painel do dia, e, com um estado escolhido, destaca os dias com pauta de autor do estado. Há legenda abaixo da grade. Sexta-feira da Paixão, Carnaval e Corpus Christi não entram (a data muda e não é feriado nacional fixo por lei).
- A lista do dia ganha filtros de tipo (Plenário, reuniões de comissão, audiências e seminários, outros), de situação (em andamento, convocada ou agendada, encerrada ou realizada, cancelada ou suspensa) e "ocultar eventos sem itens publicados"; esses filtros valem também para os números da grade. A lista pode ser agrupada por casa ou por órgão, a situação aparece como selo em cada evento e cada evento tem link direto (`?dia=...&evento=...`), que abre e rola até ele. Nas votações, o resultado (Aprovada ou Rejeitada) vira selo e o placar mostra a abstenção.
- O calendário ganha atalhos de navegação: "Próxima sessão deliberativa" (pula para o próximo dia com sessão deliberativa do Plenário da Câmara), "Próximo dia com resultado" (com estado ou busca escolhidos, pula para o próximo dia com pauta que passa nos filtros) e exportação para agenda em `.ics` (um evento, os eventos do dia ou o mês, já com os filtros; horário de Brasília). Com uma busca, a grade destaca os dias em que ela aparece e mostra quantos são; cada projeto da pauta tem o link "Ver em que dias aparece".
- A pauta do Plenário do Senado ainda não aparece (só as comissões). Evento sem link da fonte mostra "Dado sem fonte".

## Plano de governo dos prefeitos eleitos (2026-12-09)

- A coleta `tse-planos` passa a ler o plano de governo de cada prefeito eleito em 2024 (ZIPs municipais do TSE, 10 GB com todos os candidatos). Ela lê cada ZIP por faixa (`Range`): baixa só o índice e os PDFs dos eleitos. Se o prazo da coleta acabar no meio, guarda as UFs já lidas e continua na próxima.
- Na aba Propostas do prefeito eleito aparece o quadro "Plano de governo registrado em 2024" com o link da candidatura no TSE e o número de páginas; os eixos só aparecem quando o PDF tem sumário numerado. Os planos de prefeito ficam em `dados/plano_governo/<UF>.json`, um arquivo por UF.

## Plano de governo dos governadores eleitos (2026-12-09)

- A coleta `tse-planos` passa a ler também o plano de governo de cada candidato a governador de 2026 (os 27 ZIPs estaduais do TSE). Candidatura com mais de um PDF vale como um plano só: as páginas somam e o sumário é o do primeiro PDF.
- Na aba Propostas do governador eleito aparece o quadro "Plano de governo registrado em 2026" com o link da candidatura no TSE e o número de páginas. Os eixos só aparecem quando o PDF tem sumário numerado com páginas (hoje, o do Ceará). Não há relação com projetos enviados à Assembleia.

## Plano de governo do presidente e relação com o que ele enviou ao Congresso (2026-12-09)

- Nova coleta `tse-planos`: o plano de governo que cada candidato a presidente de 2026 registrou no TSE (link da candidatura, número de páginas e os eixos do sumário do PDF). O PDF não é copiado.
- Na aba Propostas do presidente (ficha de 2026 e do cargo atual) aparece o quadro "Plano de governo registrado em 2026", com os 13 eixos e a página de cada um.
- Cada projeto e medida provisória que o presidente enviou ao Congresso mostra o eixo do plano que trata do mesmo assunto: pelo tema oficial da Câmara (grau 1) e, nos créditos extraordinários, pelo ministério ou órgão beneficiado (grau 2), com os dois quando forem diferentes. O site só indica por onde começar a ler: não diz se o ato segue ou contraria o plano. Tema ou órgão sem eixo correspondente aparece como "sem relação direta registrada".
- A lista de propostas enviadas ganha um filtro: busca por texto (ementa, tipo e número, tema oficial e ministério beneficiado) e por eixo do plano, para ver todas as que tratam do mesmo assunto.
- Só o plano de 2026 entra por enquanto, ligado a todos os atos de 2023 em diante. O plano de 2022 ainda não foi coletado.

## Layout padrão do político: ministros e deputados estaduais (2026-12-09)

- Ministros e deputados estaduais seguem o mesmo layout dos demais: abas Perfil, Patrimônio, Quem o elegeu?, Votações e Propostas, e no Perfil as seções Ficha, Trajetória, Gastos e benefícios, Emendas parlamentares e Atuação. Seção sem informação continua na página e diz por que não temos o dado. A aba "Perfil e bens" do deputado estadual virou "Perfil" e os bens foram para a aba Patrimônio. O ministro mantém as abas Prestação de contas, Viagens e Agenda; Votações e Propostas explicam que ministro não vota nem propõe.

## Layout padrão do político: deputados e senadores (2026-12-09)

- As páginas de deputado federal e de senador seguem o mesmo layout: abas Perfil, Patrimônio, Quem o elegeu?, Votações e Propostas. O Perfil tem sempre Ficha, Trajetória, Gastos e benefícios, Emendas parlamentares e Atuação, nessa ordem. Seção sem informação continua na página e diz que não temos o dado e por quê.
- Nova aba Patrimônio, com os bens declarados ao TSE na eleição do mandato (deputados eleitos em 2022; senadores de 2018 ainda sem bens coletados). A aba "Perfil e gastos" passa a se chamar "Perfil".

## Layout padrão do político: presidente, governadores, prefeitos e candidatos (2026-12-09)

- A página genérica do político (Presidente, governadores, prefeitos, candidatos) segue o mesmo layout dos deputados e senadores: abas Perfil, Patrimônio, Quem o elegeu?, Votações e Propostas, com as mesmas seções no Perfil. Seção sem informação continua na página com o aviso de que não temos o dado. Os bens declarados saíram da aba "Perfil e bens" (agora "Perfil") e foram para a aba Patrimônio.

## Mesa Diretora da Câmara nas páginas dos deputados (2026-12-09)

- A página de quem ocupa um cargo da Mesa que não é a Presidência (1º e 2º Vice-Presidentes, 1º ao 4º Secretários, 1º ao 4º Suplentes) ganha faixa no topo, selo ao lado do partido e, no perfil, a explicação do cargo: como é escolhido, mandato, o que faz, o que a Mesa decide em conjunto e limites. A lista dos 11 ocupantes atuais, cada um com link para sua página, aparece nessas páginas e na do Presidente. Quem já ocupou o cargo mostra só uma nota com o período.

## Presidência da Câmara em destaque (2026-12-09)

- A página do deputado que preside a Câmara (Mesa Diretora, cargo Presidente, sem data de fim) ganha uma faixa no topo, um selo "Presidente da Câmara" ao lado do partido e, no perfil, a explicação do cargo: como é eleito, mandato, o que faz a mais, o que não pode e o que significa o rótulo "Art. 17 (presidência)" nas votações. Quem já presidiu mostra só uma nota com o período. A lista de deputados também mostra o selo.

## Verba do CE sem categoria falsa (2026-12-09)

- A verba de desempenho dos deputados do Ceará deixa de usar o histórico do empenho como categoria (dava quase uma categoria por lançamento). A fonte não publica categoria: o gasto aparece como "sem detalhe" e o histórico continua na descrição do lançamento.

## Data no rodapé (2026-12-08)

- O rodapé volta a mostrar "Última atualização", agora só o dia, tirado da coleta mais recente registrada na base.

## Reconstrução do projeto (2026-12-08)

- **Base em JSON Lines na branch `dados`.** A coleta grava registros tipados por entidade e ano (`python -m coleta`), só o robô commita na `dados`, e o código deixa de receber commits de dados.
- **Tipos.** Os registros são validados e normalizados na entrada (documento, nome, data, valor); o front tem os tipos conferidos com `tsc`.
- **Eventos.** O Histórico, os feeds e os e-mails saem dos eventos do dia, calculados entre a base anterior e a nova.
- **Fatias.** O site gerado agrupa os dados por pessoa em fatias, para ter menos arquivos.
- **Cloudflare.** O site passa a ser publicado em https://minha-bancada.pages.dev, com os dados no R2.
- **Documentação.** `ENDPOINTS.md`, `DADOS_POR_ESTADO.md` e partes de `DADOS_FALTANTES.md` e do Mapa dos dados são gerados do registro. Assembleia nova começa com `python -m coleta novo-estado`.
