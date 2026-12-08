# Minha Bancada

Site estático com os políticos do Brasil, em https://minha-bancada.pages.dev (Cloudflare Pages; os dados saem do R2). Coletores Python leem as fontes oficiais e gravam a base em JSON Lines; `gerar` monta `site/dados/`; o front é HTML e módulos ES em `site/`, sem build. Visão geral: `README.md`.

## Comandos

```bash
pip install -r requirements-dev.txt            # roda sozinho no início das sessões na nuvem
python -m coleta <chave>... [--grupo g]        # coleta (chaves de fontes/*.yaml) para base/; --hoje AAAA-MM-DD
python -m coleta --matriz                      # matriz de coletores do atualizar.yml
python -m coleta novo-estado <UF> --sistema sapl|ckan|eloweb|suap|pncp|html   # Assembleia nova
python -m gerar --base base --saida site/dados # monta o site, sem internet
python -m conferir --base base --site site/dados   # compara base e site
python -m nucleo.documentar                    # ENDPOINTS.md, DADOS_POR_ESTADO.md, DADOS_FALTANTES.md (seção 1), mapa-dados.html
python -m http.server 8000 -d site             # servir local
python -m pytest -q                            # Python, offline
node --test tests/js/*.test.js                 # módulos de site/assets/js
npx tsc --noEmit -p tsconfig.json              # tipos do front (módulos com // @ts-check)
node --test tests/e2e/fumaca.test.js           # fumaça no navegador (Playwright + Chromium), dados mínimos
node --test tests/e2e/mobile.test.js           # celular (320/360/412px): sem rolagem lateral, toque >= 44px, texto >= 13px; MOBILE_FOTOS=<pasta> salva capturas
```

Sem linter. CI (`.github/workflows/testes.yml`, só em PR): pytest, testes JS, `tsc`, fumaça no navegador e `actionlint`. Rode `pytest` antes do push.

## Estrutura

- `coleta/`: um pacote por coletor (`coleta/<area>/<nome>/`, classe `Coletor` com `CHAVE`); `base.py` é a classe base; `adaptadores/` tem as funções por sistema (SAPL, PNCP, CKAN, eloweb, SUAP, Scriptcase).
- `nucleo/`: esquemas, armazém, ids, identidades, normalização, categorias, registro de fontes e documentação.
- `gerar/`: da base ao site. `conferir/`: conferência. `acompanhar/`: eventos do dia, feeds e e-mails.
- `fontes/`: registro, um YAML por coletor (hosts, ritmo, prazo, `brasil`, frequência, entidades).
- `base/`: cópia local da branch `dados` (JSON Lines `base/<chave>/<entidade>/<ano>.jsonl`, `_estado.json`, `versao_esquema`). Fora do git do código; não edite à mão.
- `site/`: o site; `site/dados/` e `site/feeds/` são gerados e não são commitados. `functions/` e `infra/`: Cloudflare e proxy no Brasil.
- `tests/fixtures/contratos/`: respostas reais reduzidas das fontes.
- `scripts/` e `dados/`: pipeline antigo; código novo não vai aí. Ainda valem `scripts/ligacoes_manuais.json`, `scripts/glossario_candidatos.py` e `scripts/contrato_apis.py`. Não faça `grep`/`find` amplos em `dados/`.

## O que não muda (e onde cada regra é garantida)

| Regra | Garantida por |
|---|---|
| Ids estáveis por `nucleo.ids.gerar_id` | `tests/coleta/test_r_arquitetura.py` (`hashlib` só em `ids.py`) |
| Ligação de nomes só em `nucleo/identidades.py` | arquitetura: um só `ligar_nomes` e sem comparação de nomes nos coletores; coletor usa `self.ligar` |
| Fonte ao lado de cada dado | tipo `Registro` (`fonte_id`, `id_fonte`, `url`) e registro `fontes/*.yaml`; o site mostra o link ou "dado sem fonte" |
| Testes sem internet | rede só em `coleta/base.py` (arquitetura); os testes simulam `get`/`json`/`baixar` ou a função que o código chama |
| Amostras reais de contrato | `CONTRATOS` de cada coletor e `tests/fixtures/contratos/` (`coleta/contratos.py`) |
| Coleta incremental com prazo | classe base: `ano_encerrado`, `meses_a_ler`, `escalonar`, releitura completa a cada 14 dias, `checar_prazo`, `prazo_min` |
| Dados normalizados na entrada | `nucleo/tipos.py` nos esquemas (documento, nome, data, valor, mês) |
| Documentação das fontes em dia | `nucleo.documentar` e `tests/nucleo/test_r_documentar.py` |
| Custo zero | GitHub Actions em repositório público e plano gratuito da Cloudflare (`gerar/fatias.py` mantém o orçamento de arquivos e tamanho); única exceção decidida: a VM de saída no Brasil |
| Português | texto, comentários, commits e mensagens |

## Coletores

- Rede só por `self.get/post/json/baixar`: pausa, conexões, proxy (`brasil: true`), certificados e prazo vêm do registro e da classe base. Não paralelize além do `conexoes` da fonte.
- Cada etapa grava o que leu e falha sozinha (`self.avisar`); não engula `PrazoEsgotado`.
- Assembleia nova: `novo-estado` cria o esqueleto (SAPL é só uma fonte em `fontes/estaduais-sapl.yaml`). Complete-o, meça uma coleta do zero e uma com cache, anote no `CHANGELOG.md`, passe a `frequencia` para `diaria` e rode `python -m nucleo.documentar`.
- Teste: incremental (lê só o novo e junta), completa vencida, prazo e contrato. Teste que fixa `hoje` não pode depender do relógio.
- A API mudou: regrave a amostra (`MB_GRAVAR_AMOSTRAS=1 python -m coleta <chave>`, onde o coletor usa `gravar_amostra`, ou `python scripts/contrato_apis.py --gravar <nome>`).

## Dados sem duplicação

1. **Um lugar só.** Cada dado vive em um arquivo; os demais apontam por id. Não copie tipo, ementa, nome ou valor para dentro de outro registro.
2. **Id estável e rastreável.** Todo id novo sai de `nucleo.ids.gerar_id(prefixo, fonte, id_original)` (sha1 de `fonte|id_original`, 12 hex) e o registro guarda a fonte e o id original. Reprocessar nunca muda o id: nada de contador, posição, ordem de arquivo, data da coleta, início de mandato nem id gerado pelo projeto. Duplicata: vale o menor id original. Não leia ano ou UF de dentro do id.
   - Em uso: `pes_` (nn = nome|nascimento, tse, camara, senado, estadual), `man_` (registro do TSE ou da Casa que criou o mandato), `can_`, `dsp_`, `for_pf_`, `for_n_`, `mtr_` (ministro de tribunal superior: página da Wikipédia, ou tribunal|nome sem página; STJ só no site oficial: matrícula), `vot_` (votação nominal do PR: sessão e item), `ctr_` (contrato ou ata do PR: tipo e id), `srv_` (servidor de gabinete: PA matrícula do SIGEP, RR da planilha de pessoal, DF da relação nominal), `lic_` (licitação ou contratação direta: RR processo e procedimento, DF processo), `nor_` (norma da ALERJ: sigla, número e ano).
   - Ficam como são: ids que a fonte publica (deputado na Casa, CNPJ base em `for_<8 dígitos>`) e vocabulários fechados (`par_`, `fed_`). Limite: `pes_` muda se o TSE corrigir nome ou nascimento, ou se quem só tinha id de uma fonte ganhar ligação com o TSE.
3. **Ligação por nome numa tabela só.** Cada ligação fonte -> pessoa tem método (`cpf`, `nome+nascimento`, `sequencial`, `nome+cargo+uf`, `nome+cargo` (aposentados do Senado), `nome+uf`, `urna+cargo+uf`; em Assembleia também `nome`, `palavras`, `extremos`, `nome+partido`, `similaridade`, `urna+tse`; `titulo` (o número do título nunca é gravado); `manual`) e confiança (alta, média, baixa) em `site/dados/nucleo/ligacoes.json` (ambíguos em `ambiguos`, sem par em `semLigacao`).
   - **Proibido ligar fonte a pessoa fora de `nucleo/identidades.py`.** O coletor grava nome e id como vieram e chama `self.ligar` (`identidades.ligar_nomes`; grava `base/<chave>/ligacoes.json`). Regra própria de uma UF vai em `identidades.ESTRATEGIAS`. Nome ambíguo não liga. `manual` só por correção em `scripts/ligacoes_manuais.json`.
4. **Normalizar na entrada**, nunca no front, reusando `nucleo/normalizar.py`: CNPJ/CPF só dígitos com verificador (`documento`; inválido ou mascarado vale como ausente), nome de fornecedor (`nome_chave`), nomes de pessoa (`sem_acento`, `nome_limpo`), data ISO (`data_br_iso`), valor numérico (`valor_br`), mês inteiro.
   - Categoria de despesa: lista única em `nucleo/categorias.py` (`CATEGORIAS`, `REGRAS`). O coletor grava o rótulo da fonte; `gerar` agrupa por id e guarda os `originais`. Rótulo sem regra vira `outros` com aviso: acrescente a palavra em `REGRAS` e um caso em `tests/nucleo/test_r_regras_categorias_despesa.py`. Sem lista por UF nem reagrupamento no front.

## Convenções

- Fonte ou endpoint novo: entra em `fontes/*.yaml`; depois `python -m nucleo.documentar` (não edite à mão os arquivos gerados).
- `CHANGELOG.md` só registra mudança de comportamento (o que o site ou a coleta passa a fazer diferente), no mesmo commit. De onde vem cada dado está no registro. Entradas antigas: `docs/historico_changelog.md`.
- Ligação entre dados criada, alterada ou removida: confira as tabelas manuais de `site/mapa-dados.html` (sem nomes de pessoas) no mesmo commit.
- Glossário (`site/assets/js/glossario.js`): um termo entra quando (1) aparece num texto que o site mostra; (2) é jargão legislativo, jurídico, orçamentário ou eleitoral, ou sigla, que um leigo não entenderia; (3) dá para explicar em até 2 frases, sem opinião, com fonte oficial. Fica de fora: palavra comum, termo explicado no texto, nome próprio e termo sem fonte oficial (avise o usuário). Candidatos: `python scripts/glossario_candidatos.py`; quem aprova é o usuário.
- Ideias pendentes: `FUTURAS_IMPLEMENTACOES.md`.

## Branches e coleta

O robô escreve só na `dados`; as pessoas escrevem só no código.

- `master`: código, protegida, só recebe PR. Nunca faça push direto. O cron do `atualizar.yml` roda nela.
- `develop`: integração, permanente (nunca apague nem recrie). A sessão faz commit na própria branch, rebaseia sobre `origin/develop`, roda `pytest`, dá push em `develop` e apaga a branch da sessão no remoto (`git push origin --delete <branch>`). Não crie PR sem pedido.
- PR pedido: `develop` -> `master` com auto merge (`enable_pr_auto_merge`) e merge commit, nunca squash, para a `develop` não divergir.
- `dados`: órfã, só base normalizada e eventos, só o robô commita.
- O site vai direto para a Cloudflare (cada branch tem prévia); não é commitado nem publicado em outro lugar.
- Testar coletor da `develop`: `workflow_dispatch` do `atualizar.yml` com `ref=develop` e `destino=dados-teste` (o padrão de `destino` é `dados`: sempre informe outro fora da `master`).
- Mudança de formato da base: suba `VERSAO_ESQUEMA` (`nucleo/armazem.py`) e migre a base (arquivo `versao_esquema`) antes de coletar com o código novo.
