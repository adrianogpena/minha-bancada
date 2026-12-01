# Minha Bancada

Site estático (GitHub Pages) com os políticos do Brasil. Scripts Python coletam dados (TSE, Câmara, Senado, Assembleias) e geram `site/dados/`; o front é HTML/JS puro em `site/`. Visão geral e fluxo: `README.md`.

## Comandos

```bash
pip install -r requirements-dev.txt   # roda sozinho no início das sessões na nuvem
python -m pytest -q                   # Python, offline, poucos segundos
node --test tests/js/app.test.js      # módulos de site/assets/js
node --test tests/e2e/fumaca.test.js  # fumaça no navegador (Playwright + Chromium) sobre dados mínimos (tests/e2e/preparar_site.py)
node --test tests/e2e/mobile.test.js  # modo celular (320/360/412px): sem rolagem lateral, alvo de toque >= 44px, texto >= 13px; MOBILE_FOTOS=<pasta> salva capturas
python scripts/gerar.py               # gera site/dados/ a partir de dados/
python -m http.server 8000 -d site    # servir local
```

Sem build nem linter. CI (`.github/workflows/testes.yml`): pytest + teste JS, fumaça no navegador (job próprio) e `actionlint` nos workflows. Os testes rodam só em PR (não no push); rode `pytest` localmente antes do push.

## Estrutura

- `scripts/coletar*.py`: um coletor por fonte. `gerar*.py`, `nucleo_identidades.py`, `nucleo_mandatos.py`, `nucleo_candidaturas.py`, `nucleo_fornecedores.py`, `cadastro_proposicoes.py` montam os JSON do site, todos chamados por `gerar.py`, sem internet. `historico.py`, `feeds.py`, `resumo_email.py` rodam após a coleta diária.
- `dados/`: cache bruto e histórico versionado (~270 MB). Não use `grep`/`find` amplos aqui; busque em `scripts/`, `tests/`, `site/*.html` e `site/assets`.
- `site/dados/` e `dados/deputados/` etc. são gerados e estão no `.gitignore`. Núcleo normalizado em `site/dados/nucleo/` (pessoas, partidos, ligacoes, mandatos, fornecedores, candidaturas/, disputas/).
- `tests/fixtures/contratos/`: respostas reais reduzidas das APIs; os testes rodam os coletores contra elas.

## Convenções

- Texto, comentários, commits e mensagens em português.
- Endpoint novo: registrar em `ENDPOINTS.md` e o conjunto no `CHANGELOG.md` (`tests/test_endpoints_doc.py` exige todo host externo consultado em `ENDPOINTS.md`). Ideias pendentes: `FUTURAS_IMPLEMENTACOES.md`.
- Glossário (`site/assets/js/glossario.js`): um termo entra quando (1) aparece num texto que o site mostra (rótulo, situação, descrição de votação, nome de cargo ou de verba); (2) é jargão legislativo, jurídico, orçamentário ou eleitoral, ou sigla, que um leigo não entenderia pelo contexto; (3) dá para explicar em até 2 frases, sem opinião, com fonte oficial. Fica de fora: palavra comum, termo explicado no próprio texto, nome próprio e termo sem fonte oficial (avise o usuário). Candidatos: `python scripts/glossario_candidatos.py`; quem aprova é o usuário.
- Testes nunca acessam a internet; simule a resposta no formato real da API. Mudou um coletor por mudança na API: regrave amostras com `python scripts/contrato_apis.py --gravar <nome>`.
- Ligação entre dados (fonte -> pessoa, mandato, ministro, fornecedor, proposição etc.) criada, alterada ou removida: atualize `site/mapa-dados.html` (página "Mapa dos dados", sem nomes de pessoas) no mesmo commit.
- Commits de dados diários (`Dados atualizados em ...`, `Histórico diário ...`, `Retrato das ligações ...`) vêm do Actions; não edite `dados/` à mão.
- Nunca faça push direto na `master`.
- `develop` é a branch permanente de integração (nunca apague, nem recrie): a `master` só recebe o que passou no PR e a `develop` tem tudo da `master` mais as implementações novas. A sessão faz commit na própria branch, rebaseia sobre `origin/develop`, roda `pytest`, dá push em `develop` e então apaga a branch da sessão no remoto (`git push origin --delete <branch>`). Não crie PR sem pedido.
- Quando o PR for pedido (depois de N implementações), abra `develop` -> `master` com auto merge ativado (`enable_pr_auto_merge`). O `atualizar.yml` sincroniza a `develop` com a `master` todo dia (dados e commits de merge); se o passo avisar conflito, resolva à mão: `git checkout develop && git merge origin/master && git push origin develop`.

## Dados sem duplicação

Valem para todo código novo e para qualquer arquivo que você tocar. Onde o código atual ainda foge da regra, não amplie o desvio e, se o ajuste couber na tarefa, corrija.

1. **Um lugar só.** Cada dado vive em um arquivo; os demais apontam por id (como `proposicoes_cadastro/<ano>.json` com `proposicoes/<idDeputado>.json`, e `nucleo/`). Não copie tipo, ementa, nome ou valor para dentro de outro registro.
2. **Id estável e rastreável.** Todo id novo sai de `ids.gerar_id(prefixo, fonte, id_original)` (sha1 de `fonte|id_original`, 12 hex; `scripts/ids.py`), e o registro guarda a fonte e o id original (`fontes`, `eleicao` + `sequencial`...). Reprocessar nunca gera id diferente: nada de contador, posição na lista, ordem de arquivo, data da coleta, data de início de mandato nem id que o próprio projeto gerou. Quando dois registros da fonte viram um (duplicata), vale o de menor id original. Não use `hashlib.sha1` fora de `ids.py` (`tests/test_ids.py` confere). Em uso: `pes_` (nn = nome|nascimento, tse, camara, senado, estadual), `man_` (registro do TSE ou da Casa que criou o mandato), `can_`, `dsp_`, `for_pf_`, `for_n_`, `mtr_` (ministro de tribunal superior: página da Wikipédia, ou tribunal|nome da Wikipédia quando não tem página; ministro do STJ que só está no site oficial: matrícula do STJ), `vot_` (votação nominal da Assembleia do PR: sessão e id do item), `ctr_` (contrato ou ata da Assembleia do PR: tipo e id na fonte), `srv_` (servidor de gabinete da Assembleia do PA: matrícula do SIGEP; RR: matrícula da planilha de pessoal; DF: matrícula da relação nominal da Câmara Legislativa), `lic_` (licitação ou contratação direta da Assembleia de RR: processo e procedimento; DF: processo da licitação). Ficam como são: ids que a fonte já publica (deputado na Casa, CNPJ base em `for_<8 dígitos>`) e vocabulários fechados nossos (`par_`, `fed_`). Não leia ano, UF etc. de dentro do id (`split("_")`): leia do campo. Limite conhecido: `pes_` muda se o TSE corrigir nome ou nascimento, ou se quem só tinha id de uma fonte ganhar ligação com o TSE.
3. **Ligação por nome numa tabela só.** Toda ligação fonte -> pessoa registra método (`cpf`, `nome+nascimento`, `sequencial`, `nome+cargo+uf`, `nome+cargo` (aposentados do Senado), `nome+uf`, `urna+cargo+uf`; em registros de Assembleia também `nome`, `palavras`, `extremos`, `nome+partido`, `similaridade`, `urna+tse`; `titulo` (registros do TSE da mesma pessoa, `dados/tse/mesma_pessoa.json`, sem o número do título, que nunca é gravado); `manual`) e confiança (alta/média/baixa) em `site/dados/nucleo/ligacoes.json`, gerado por `nucleo_identidades.py` (`ligacao[fonte] = [método, confiança]`; ambíguos em `ambiguos`, sem par em `semLigacao`). Nome em registro de Assembleia (autor, favorecido, gabinete, voto) -> deputado: `nucleo_identidades.ligar_nomes(nomes, deputados, UF)`; a regra de cada UF fica em `nucleo_identidades.ESTRATEGIAS`, o coletor só chama (`ligar = partial(nucleo_identidades.ligar_nomes, uf=UF)`). A coleta grava `dados/estaduais/<UF>/ligacoes.json` e `gerar.py` junta em `nucleo/ligacoes.json` (`registros`). Correção manual: `scripts/ligacoes_manuais.json`. Comparar nomes de deputado com TSE: `nucleo_identidades.eleito_do_tse`. Regra dura: **proibido ligar fonte a pessoa fora de `nucleo_identidades.py`.** Coletor não compara nomes por conta própria: grava o nome e o id da fonte como vieram e chama `nucleo_identidades.ligar_nomes`. UF com regra própria de nome (título, apelido, partido no nome) ganha entrada em `ESTRATEGIAS`, não função no coletor. Não crie outra função de ligação nem outra tabela. Nome ambíguo não liga. `manual` só por correção explícita num arquivo versionado, nunca no código do coletor.
4. **Normalizar na entrada**, no coletor ou no primeiro passo de `gerar*`, nunca no front:
   - CNPJ/CPF só dígitos, com zero à esquerda restaurado e dígito verificador conferido; inválido, zerado ou mascarado vale como ausente (`nucleo_fornecedores.documento`). Reuse, não reimplemente.
   - Nome de fornecedor padronizado por `nucleo_fornecedores.nome_chave` (sem acento, caixa, pontuação nem forma jurídica); `coleta_comum.sem_acento`/`nome_limpo` para nomes de pessoa.
   - Datas em ISO `AAAA-MM-DD` (`coleta_comum.data_br_iso`); valores em número (`valor_br`), mês como inteiro.
   - Categoria de despesa: lista fixa única em `scripts/regras_categorias_despesa.py` (`CATEGORIAS`, regras em `REGRAS`, `categoria_id`, `agrupar`), para Câmara, Senado e Assembleias. O coletor grava o rótulo da fonte como veio (`categoria`/`tipo`); o `gerar*` agrupa por id e guarda os rótulos originais em `originais`. Rótulo sem regra vira `outros` e `gerar.py` avisa (`regras_categorias_despesa.DESCONHECIDAS`): acrescente a palavra em `REGRAS` e um caso em `tests/test_regras_categorias_despesa.py`. Não crie lista de categorias por UF nem reagrupe no front.

## Coletores de Assembleias estaduais (novo estado)

Um `scripts/coletar_estadual_<uf>.py` por UF fora do SAPL, com job próprio na matriz `estaduais` de `.github/workflows/atualizar.yml` (job lento não segura os outros). Use `coleta_comum as comum` (`sessao()`, `salvar`, `ler`, `avisar`) e `nucleo_identidades.ligar_nomes` para ligar nomes a deputados e grave em `dados/estaduais/<UF>/`. Foco no tempo de execução:

- **Nunca refaça tudo todo dia.** O CI parte de checkout limpo; só o que está commitado em `dados/estaduais/` vale como cache. Antes de escrever o coletor, meça uma coleta do zero e uma com cache (`time` em Python, contra a API real) e anote no `CHANGELOG.md`.
- **Anos encerrados** (`comum.ano_encerrado`: `ano < hoje.year - 1` com arquivo existente) não são baixados de novo. Dado mensal (verba, remuneração, diárias): releia só os meses que faltam no arquivo e `comum.meses_recentes(hoje, MESES_RECENTES)`; o resto vem do arquivo anterior (guarde `mes` em cada item).
- **Proposições, leitura incremental.** Procure na API ordenação ou filtro por data de alteração (MG tem `ord=3`, por `dataUltimaAcao`; RN lista da mais nova para a mais antiga). Leia até a data da coleta anterior (1 dia de folga) e junte com `materias_<ano>.json`. Sem isso, guarde no arquivo anual `vistas` ({chave: dia em que o detalhe foi lido}, inclusive o que não é de deputado, como na BA) e releia o ano corrente escalonado (`zlib.crc32(chave) % N`), nunca tudo no mesmo dia.
- **Releitura completa de segurança** a cada `RENOVAR_COMPLETA_DIAS` (14): guarde `completaEm` no arquivo e faça a completa também quando faltar o arquivo de algum ano. O incremental não vê mudança que não altera o campo de ordenação (ex.: arquivamentos no RN).
- **Ritmo da fonte.** Respeite pausa e conexões simultâneas (`CONEXOES_POR_HOST` e `PAUSA`); não paralelize além, o bloqueio costuma vir sem aviso.
- **Prazo.** O job tem `ESTADUAIS_PRAZO_MIN` (25 min): o coletor guarda o que leu e termina. Grave o arquivo ao fim de cada etapa (ano, deputado) e faça cada etapa falhar com `comum.avisar` sem derrubar as outras.
- **Teste offline** em `tests/test_coletar_estadual_<uf>.py`: caminho incremental (lê só o novo, junta com o guardado, completa velha lê tudo) e amostra real em `tests/fixtures/contratos/` (`CONTRATOS` no coletor). Todo `monkeypatch` deve cobrir a função que o código realmente chama (na BA, `baixar_ckan` e não `baixar`), senão o teste vai à internet.
- Os itens que o coletor grava obedecem à seção "Dados sem duplicação" (documento, nome e data normalizados; ligação de deputado pelo núcleo; categoria só como a fonte publica, o `gerar*` mapeia).
