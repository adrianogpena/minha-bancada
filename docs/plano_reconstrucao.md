# Plano de reconstrução do Minha Bancada

Escrito em 2026-12-04. A reconstrução é feita num worktree (branch `reconstrucao`). Enquanto isso a `master` e a `develop`
continuam coletando e publicando como hoje. No fim, `reconstrucao` substitui a `master`.

As decisões em aberto estão na seção 2. Cada uma tem as opções, as vantagens e as desvantagens e uma recomendação. Marque a
escolhida em **Escolha:** antes de começar a fase que depende dela.

## 1. Ponto de partida (medido em 2026-12-04)

| Item | Hoje |
|---|---|
| Código | 102 scripts Python (~31 mil linhas), dos quais 18 coletores estaduais de 15 a 60 KB; 5,4 mil linhas de JS |
| Repositório | `.git` com 344 MB; `dados/` versionado e commit diário do robô |
| Site publicado | `site/dados` local: 622 MB em **20.704 arquivos** (Câmara local parcial: no CI é maior). Maiores pastas: `tramitacao/` 6.000, `tramitacao_senado/` 5.957, `p/` 5.625 (192 MB), `emendas/` 1.169, `estadual/` 1.012 (168 MB) |
| Brutos fora do git | `dados/tse_bruto` 7 GB, `dados/receita_bruto` 7 GB (só locais) |
| Documentação à mão | CHANGELOG 200 KB, DADOS_POR_ESTADO 116 KB, ENDPOINTS 68 KB, DADOS_FALTANTES 29 KB, `mapa-dados.html` 38 KB |
| Saída no Brasil | A VM da Oracle não pôde ser criada (2026-12-04: "Out of capacity"). A VM de teste da **Magalu Cloud** foi apagada em 2026-12-04 e **recriada em 2026-12-05** como `proxy-br` (`br-se1-a`, IP `201.23.19.70`, recurso de IP próprio). Segredos `PROXY_BR_CHAVE` e `PROXY_BR_HOST_KEY`, `HOSTS_SO_BRASIL`, o túnel no `atualizar.yml` e `testar-hosts.yml` já estão na `develop`. **A VM fica ligada até você decidir retirá-la** (decidido em 2026-12-05). Falta a medição por volume (fase 0, passo 5) |

Limites que já pesam: o GitHub Pages recomenda até 1 GB por site. O plano gratuito da Cloudflare (Pages e Workers) aceita
**20.000 arquivos** por site, e o site atual já passa disso. Qualquer hospedagem nova exige reduzir a contagem de arquivos (fase 4).

### O que não muda

As regras do `CLAUDE.md` continuam valendo: ids estáveis por `ids.gerar_id`, a ligação de nomes só em `nucleo_identidades`,
a fonte ao lado de cada dado, testes sem internet, amostras reais de contrato, coleta incremental com prazo, custo zero e
textos em português. A reconstrução não troca essas regras. Ela troca **onde** cada uma é garantida: da revisão e do
`conferir_dados.py` para o tipo, a classe base e o registro de fontes.

## 2. Decisões

### D1. Saída por IP brasileiro (fase 0, primeira de todas)

Hosts afetados: `DADOS_FALTANTES.md` seção 1.1 (Assembleias de AP, MA, ES, RS, SE, MT, GO, BA/NoPaper e RR/SAPL, e as Câmaras do Rio, de BH e de Porto Alegre).

| Opção | Vantagens | Desvantagens |
|---|---|---|
| **A. VM Oracle como proxy SOCKS por túnel SSH** (plano atual) | Grátis; os jobs continuam em paralelo nos runners do GitHub; só os hosts bloqueados passam pela VM; não abre o repositório público a execução de código na VM | A Oracle pode **recuperar VM Always Free ociosa** (CPU, rede e memória abaixo de 20% por 7 dias): um proxy usado minutos por dia corre esse risco. Ponto único de falha. IP de datacenter pode estar bloqueado (o `br2` levou 403 no RR) |
| **B. VM Oracle como runner self-hosted** | Grátis; job inteiro com IP brasileiro; o uso diário reduz o risco de recuperação | O GitHub desaconselha runner self-hosted em repositório público (PR executaria código na VM, o que exige as mitigações de `plano_saida_brasil.md`). A E2.1.Micro tem 1 GB de RAM: um job por vez, em fila. Manutenção do agente |
| **C. VM Oracle A1 (Ampere, até 4 OCPU e 24 GB grátis) rodando toda a coleta por `cron`** e enviando o resultado ao GitHub | Tudo sai do Brasil; máquina forte de graça; sem limite de 6 h de job nem de prazo por UF; uso constante evita a recuperação | A capacidade A1 em São Paulo costuma faltar na criação. Sai do Actions: logs, avisos e reexecução manual passam a ser seus. É um servidor para manter (atualizações, disco, monitoramento) |
| **D. VPS paga no Brasil** (AWS `t4g.nano` em `sa-east-1`, Magalu Cloud ou Hostinger) | Previsível, sem risco de recuperação; Magalu tem faixa de IP brasileira, talvez menos bloqueada | **Não é grátis** (US$ 3 a 6 por mês) |
| **E. Aparelho numa casa no Brasil** (Raspberry Pi ou PC de alguém, como saída Tailscale ou runner) | Grátis; IP residencial, o que menos sofre bloqueio de datacenter | Depende de outra pessoa e da energia e da internet dela; a casa vê o tráfego da coleta |

Descartadas: Cloudflare Workers como saída (a Cloudflare não garante IP brasileiro de saída, e muitas Casas bloqueiam faixas
da Cloudflare); proxies públicos gratuitos e Tor (instáveis e sem garantia de origem); free tier do Google Cloud (só EUA);
runners do GitHub (não há escolha de região no plano gratuito).

**Recomendação:** terminar **A** agora, porque é o que já está quase pronto. Para evitar a recuperação da VM, ela pode rodar
uma tarefa diária própria, como o teste de hosts (`infra/proxy_br/testar_hosts.sh`) agendado. Se o passo 0 mostrar que IP de
datacenter não passa, pular para **E**. Reavaliar **C** na fase 3 se a nova arquitetura sair do Actions (D3).

**Resultado da verificação (2026-12-04): a opção D com Magalu Cloud passou no teste 0.** A Oracle não teve capacidade
(`VM.Standard.E2.1.Micro`, único AD de São Paulo), então a opção A foi testada com a Magalu, que serve ao mesmo
roteiro (túnel SSH SOCKS):

| Item | Medido |
|---|---|
| VM | `proxy-br-teste`, `BV1-1-10` (1 vCPU, 1 GB, 10 GB), Ubuntu 24.04.5, `br-se1-a`, id `f973dd82-d4b4-4614-a8f1-3447b750aeb1`, VPC `vpc_default`, usuário padrão `ubuntu`, chave SSH `admin-teste` (`id_ed25519.pub` sem comentário) |
| IP | `201.23.76.48`, `ipinfo.io/country` = `BR`, AS272432 (Magazine Luiza S/A) |
| Custo | R$ 34,99/mês (R$ 0,0479/h, impostos incluídos). Tráfego de saída e IPv4 público **sem cobrança hoje**, mas a documentação da Magalu avisa que a cobrança pode começar a qualquer momento. Crédito de teste de R$ 50 que **vence em 31/12/2026**; depois, cartão cadastrado |
| Teste 0 (na VM) | 19 dos 26 endereços de `testar_hosts.sh` com 200, e nenhum host da seção 1.1 do `DADOS_FALTANTES.md` com bloqueio por IP: AP (`www.al.ap.gov.br`, `www.al.ap.leg.br`), MA, ES, SE, GO, MT, BA (NoPaper), RR (SAPL, página e API), BH e Porto Alegre respondem 200; RS responde 200 com redirecionamento; `camara.rio` só falha por certificado (ver abaixo). Os outros 7 são 404 de rota, 403 do `ww2.al.rs` e DNS que não resolve (abaixo). Tempos de 0,1 a 1,4 s; `www.al.mt.gov.br` 5 s e `alerjln1` 10 s |
| Túnel daqui | `ssh -N -D 1080` com o usuário `tunel`: IP de saída `201.23.76.48` (BR). Os mesmos hosts dão 200 pelo túnel (1 a 5 s) contra timeout, 403 (RR e BA) ou falha direto, saindo por Portugal. O `tunel` não tem shell (`This account is currently not available.`) |
| Volume | `sapl.al.rr.leg.br/api/...`: 300 requisições seguidas a 1 s de pausa, 300 com 200 (o `br2` do check-host levou 403 nesse host por ser datacenter, e esta faixa passa). `www.al.mt.gov.br` ficou sem medir: o teste foi interrompido |

Diferenças e anomalias do teste (nenhuma é bloqueio por IP):

- `www.al.rs.gov.br` responde 200 com 428 bytes: é um redirecionamento (`meta refresh`) para o **novo portal `ww4.al.rs.gov.br`**, que responde 200 (185 KB). Os coletores do RS devem usar `ww4`, e `HOSTS_SO_BRASIL` precisa dele. `ww2.al.rs.gov.br` dá 403 (IIS "Access is denied"), do Brasil também.
- `sapl.al.ap.leg.br` e `sapl.cl.df.gov.br` **não resolvem DNS** nem da VM: não existem, não é geografia.
- `camara.rio`: o `curl` da VM falha com erro de certificado (código 60, cadeia incompleta no Ubuntu). Com `-k` e pelo túnel (cadeia do Windows) responde 200. O coletor precisa tratar a cadeia (`verify=` com o intermediário), sem desligar a verificação.
- `www.in.gov.br/leiturajornal` dá 404 (rota), mas **sem "Request Rejected"**, e a raiz responde 200: o WAF do DOU deixa passar o IP da Magalu. Falta achar a rota certa.
- `dadosabertos.almg.gov.br/api/v2` e `almt.eloweb.net/servidores` dão 404 igual direto e pela VM (rota, não bloqueio).

Limites do que foi medido: um único IP, um único dia, um host sob volume. O bloqueio por volume em Casas como MT e GO só aparece na fase 0, passo 5.

**Comparação de custo:** Magalu R$ 34,99/mês (cerca de US$ 6 a 7); AWS `sa-east-1` `t4g.nano` US$ 3 a 4/mês mais US$ 0,15/GB de saída (preço do plano de saída, não reconferido); Oracle grátis, mas sem VM até a capacidade voltar (há também a forma A1). A Magalu entrega hoje, sem esperar capacidade nem cadastro em outro país. O tráfego da coleta pelo proxy é pequeno (só os hosts da 1.1, algumas dezenas de MB por dia), então o custo de saída, se a Magalu passar a cobrar, deve ser de centavos.

**Escolha:** **D com Magalu Cloud** (VM `BV1-1-10`, `br-se1`), como proxy SOCKS por túnel SSH (opção A, na máquina da D). Oracle e AWS ficam como plano B. A opção E só entra se a Magalu bloquear por volume na fase 0.

### D2. Hospedagem do site

Sobre a Cloudflare: a conta que você já usa aceita **outro projeto grátis** (Pages: até 100 projetos por conta; Workers:
sem cobrança até 100 mil requisições por dia). O projeto ganha um endereço `minha-bancada.pages.dev` (ou `.workers.dev`), ou
um subdomínio de um domínio seu. O R2 (armazenamento) tem **10 GB grátis por conta, somados entre projetos**: o uso do outro
projeto entra na mesma conta. A saída do R2 é grátis. O R2 costuma pedir um meio de pagamento cadastrado para ser ativado,
mesmo sem cobrar: confira no painel se já está ativo para o outro projeto.

| Opção | Vantagens | Desvantagens |
|---|---|---|
| **A. Manter o GitHub Pages** e só reduzir arquivos | Nada novo para configurar; o deploy atual funciona | Recomendado até 1 GB por site e ~100 GB por mês de tráfego; sem funções no servidor (sem prévia de link gerada sob demanda); o crescimento estadual e municipal encosta no limite |
| **B. Cloudflare Pages + R2** (páginas e código no Pages, dados grandes no R2) | Tráfego ilimitado; dados fora do limite de 20 mil arquivos; Pages Functions dá prévia de link e redirecionamentos; deploy por `wrangler` no Actions | Duas peças (Pages e R2) e um token da Cloudflare como segredo; o R2 grátis é compartilhado com o outro projeto; a cota de 1 milhão de escritas por mês exige enviar só os arquivos que mudaram |
| **C. Cloudflare Workers com assets estáticos + R2** | É o produto que a Cloudflare está priorizando (o Pages recebe menos novidades); o Worker serve dados do R2 no mesmo domínio, com cache | Mesmos 20 mil arquivos no plano grátis; configuração um pouco mais técnica que o Pages |
| **D. GitHub Pages para as páginas + R2 para os dados** | Mudança mínima no deploy | Dois domínios: exige CORS; sem funções no servidor |

**Recomendação:** **B**, ou **C** se você preferir o mesmo produto do outro projeto (confirme qual ele usa). Em qualquer
caso, a fase 4 reduz `site/` para bem menos de 20 mil arquivos, e o que é volumoso (tramitações, por político, estaduais)
vai para o R2 ou para arquivos agregados.

**Escolha:** **B. Cloudflare Pages + R2** (escolhida em 2026-12-04).

### D3. Onde ficam os dados brutos e o estado da coleta

| Opção | Vantagens | Desvantagens |
|---|---|---|
| **A. Como hoje, `dados/` na própria branch** | Nada muda | O repositório cresce todo dia; a `develop` precisa sincronizar dados com a `master` (conflitos); o histórico do código some no meio dos commits do robô |
| **B. Branch órfã `dados` no mesmo repositório** | Separa dados e código sem outro repositório; o histórico de dados continua no git (o diff serve de auditoria); o checkout do código fica leve | O `.git` continua crescendo (um clone completo traz tudo; `--single-branch` evita); os jobs fazem dois checkouts |
| **C. Repositório separado `minha-bancada-dados`** | Isolamento total; o repositório de código fica pequeno para sempre; dá para arquivar ou podar o de dados sem tocar no código | Um token com permissão de escrita no outro repositório; dois repositórios para manter |
| **D. R2 (objetos) com instantâneos diários** | Sem crescimento do git; o mesmo lugar da publicação | Perde o diff do git como auditoria (o registro de eventos, D5, precisa cobrir); cota de 10 GB compartilhada; o estado da coleta passa a depender de um serviço externo |

**Recomendação:** **C**. O ganho mais claro é a `develop` e a `master` deixarem de carregar dados. Também limita o estrago se
um dia for preciso podar o histórico de dados.

**Escolha:** **B. Branch órfã `dados`** no mesmo repositório (escolhida em 2026-12-04). Consequência: o `.git` continua crescendo; na D10 o `filter-repo` roda só na `master` e na `develop`, ou a `dados` é criada depois.

### D4. Formato dos dados normalizados (dentro do pipeline)

| Opção | Vantagens | Desvantagens |
|---|---|---|
| **A. JSON, como hoje** | Legível; diff do git funciona; nenhuma dependência nova | Arquivos grandes; sem consulta; validação só por código |
| **B. SQLite (um arquivo por domínio ou um único)** | Consultas e junções em SQL; um só arquivo; `sqlite3` já vem no Python | Diff do git inútil (binário); conflitos impossíveis de resolver à mão |
| **C. Parquet com DuckDB** | Compacto e colunar; ótimo para agregados (fornecedores, votações) | Duas dependências grandes (`duckdb`, `pyarrow`); binário, sem diff |
| **D. JSON Lines por entidade e ano, ordenado por id** | Diff linha a linha; anexar é barato; ler com `json` puro | Sem consulta; precisa ordenar de forma estável para o diff valer |

**Recomendação:** **D** para o que é versionado (o diff continua servindo de auditoria e o histórico sai dele), e SQLite
apenas como produto da geração quando o site precisar de consulta (D6).

**Escolha:** **D. JSON Lines por entidade e ano**, ordenado por id (escolhida em 2026-12-04).

### D5. Histórico diário (eventos)

| Opção | Vantagens | Desvantagens |
|---|---|---|
| **A. Como hoje** (`historico.py` compara pelo git) | Funciona e tem testes | Amarrado ao git e ao formato atual de `dados/`; refazer dias passados depende do histórico do repositório |
| **B. Registro de eventos sem apagamentos**, gerado pela comparação entre os dados normalizados de duas execuções, em `eventos/AAAA-MM.jsonl` | Independe de onde os dados ficam; RSS, e-mail e a página Histórico leem uma fonte só; cada evento traz a fonte | Exige converter `dados/historico/` para o novo formato (um script de migração) |

**Recomendação:** **B**, com a conversão dos dias já gravados.

**Escolha:** **B. Registro de eventos** em `eventos/AAAA-MM.jsonl` (escolhida em 2026-12-04).

### D6. Como o navegador lê os dados

| Opção | Vantagens | Desvantagens |
|---|---|---|
| **A. Muitos JSON pequenos, como hoje** | Simples; cada página baixa só o que usa | Já passa de 20 mil arquivos |
| **B. JSON agregado em fatias** (por UF, ano e tipo; `tramitacao/` por ano em vez de um arquivo por proposição) | Poucos arquivos; continua JSON puro; cache funciona bem | Algumas páginas baixam mais do que mostram (pede fatias de tamanho equilibrado, ~200 KB a 2 MB) |
| **C. SQLite no R2 lido por partes** (`sql.js-httpvfs`, com requisição por intervalo de bytes) | Um arquivo; consultas cruzadas no navegador (busca, filtros, fornecedores) | ~1 MB de WASM; cada consulta faz várias requisições pequenas; mais difícil de depurar |
| **D. Parquet com DuckDB-WASM** | Agregações rápidas | WASM de vários MB; pesado no celular |

**Recomendação:** **B** como base e **C** só para a busca e o explorador de fornecedores, se fizer falta.

**Escolha:** **B. JSON agregado em fatias** (escolhida em 2026-12-04).

### D7. Páginas por político

São dezenas de milhares de políticos com os vereadores, então gerar um HTML por pessoa estoura os 20 mil arquivos.

| Opção | Vantagens | Desvantagens |
|---|---|---|
| **A. Como hoje** (`politico.html?id=` montada no navegador) | Nenhuma mudança | Sem indexação no Google e sem prévia de link |
| **B. HTML gerado só para federais, senadores, governadores, ministros e estaduais** (~3 mil); vereadores seguem como hoje | Indexação e prévia onde há mais procura; dentro do limite | Dois caminhos de página para manter |
| **C. Função no servidor** (Pages Functions ou Worker) que monta o `<head>` com título e `og:` a partir do JSON | Prévia de link para todos, sem arquivos extras | Exige a Cloudflare (D2 B ou C); conta na cota grátis de 100 mil requisições por dia; o Google indexa melhor HTML completo |

**Recomendação:** **C** se D2 for Cloudflare. Senão, **B**.

**Escolha:** **C. Pages Functions** (escolhida em 2026-12-04).

### D8. Esquemas e validação (Python)

| Opção | Vantagens | Desvantagens |
|---|---|---|
| **A. `pydantic` v2** | Validação e normalização no tipo (CNPJ, data ISO, valor); gera JSON Schema para o front; rápido | Dependência nova e grande; curva para quem nunca usou |
| **B. `dataclasses` + validadores próprios** | Sem dependência | Reimplementa o que o pydantic faz; o JSON Schema seria escrito à mão |
| **C. JSON Schema escrito à mão** com `jsonschema` | Um esquema serve a Python e JS | Erros de validação pouco claros; a normalização continua em código separado |

**Recomendação:** **A**. O JSON Schema gerado alimenta os tipos do front (D9).

**Escolha:** **A. `pydantic` v2** (escolhida em 2026-12-04).

### D9. Front-end

| Opção | Vantagens | Desvantagens |
|---|---|---|
| **A. JS puro como hoje, sem verificação de tipos** | Nada muda | Erro de formato de dado só aparece no navegador |
| **B. JS puro com `// @ts-check` + JSDoc e `tsc --noEmit` no CI** | Continua sem build; tipos gerados dos esquemas (D8) pegam campo renomeado | `typescript` como dependência de desenvolvimento; anotar os módulos aos poucos |
| **C. TypeScript com build (`esbuild`)** | Tipos completos, empacotamento e minificação | Passa a ter etapa de build; contraria a ideia de site sem build |

**Recomendação:** **B**.

**Escolha:** **B. `// @ts-check` + JSDoc e `tsc --noEmit` no CI** (escolhida em 2026-12-04).

### D10. Histórico do git na troca da `master`

| Opção | Vantagens | Desvantagens |
|---|---|---|
| **A. Juntar `reconstrucao` na `master` normalmente** e apagar `dados/` num commit | Nada é reescrito; links para commits antigos continuam valendo | O `.git` continua com os 344 MB (e o que crescer até lá) para sempre |
| **B. `git filter-repo` tirando `dados/` de todo o histórico** e forçando a `master` | O repositório fica pequeno; o histórico do código fica | Muda todos os hashes: clones, forks e links para commits quebram; exige push forçado e desativar a proteção da `master` por um momento |
| **C. Histórico novo (branch órfã)** com o repositório antigo arquivado como `minha-bancada-legado` | Começo limpo; o antigo fica consultável | Perde o histórico do código no repositório principal; issues e estrelas ficam no repositório que você mantiver com o nome |

**Recomendação:** **B**, feito no dia da troca, depois que os dados já estiverem no repositório de dados (D3 C). Se você
prefere não reescrever nada, **A**.

**Escolha:** **B. `git filter-repo`** tirando `dados/` do histórico (escolhida em 2026-12-04).

### D11. Como fazer a troca

| Opção | Vantagens | Desvantagens |
|---|---|---|
| **A. Troca direta**: quando a reconstrução ficar pronta, substitui a `master` | Rápido | Um erro de coleta ou geração só aparece em produção |
| **B. Execução em paralelo por 14 dias**: o pipeline novo roda agendado no worktree e publica num endereço de prévia (`*.pages.dev`), e um comparador confere todo dia o que o site antigo e o novo mostram | Pega dado perdido ou alterado antes da troca; a releitura completa de 14 dias roda ao menos uma vez | Duas coletas diárias batendo nas mesmas fontes (respeitar o ritmo: a nova pode ler do repositório de dados em vez de coletar de novo nos primeiros dias) |

**Recomendação:** **B**.

**Escolha:** **B. Execução em paralelo por 14 dias** (escolhida em 2026-12-04). Agendamento resolvido em 2026-12-05: um Cloudflare Worker com Cron Trigger chama `workflow_dispatch` na `reconstrucao` (ver "Pendências resolvidas").

## 3. Fases

Cada fase termina com testes verdes e um commit na `reconstrucao`. Nenhuma fase depende de uma decisão de fase posterior.

### Fase 0. Saída no Brasil (na `develop`, não no worktree)

Vem primeiro porque serve ao projeto atual e ao novo, e destrava dados hoje bloqueados.

O teste 0 foi feito em 2026-12-04 na Magalu Cloud (D1). A VM de teste foi apagada e a definitiva `proxy-br` (IP `201.23.19.70`) foi criada em 2026-12-05. Os passos 1 a 4 estão feitos na `develop` (commit `e2e29261`): VM com porta 3389 fechada e `aplicar_por_ssh.sh` aplicado, segredos gravados, `HOSTS_SO_BRASIL` e proxy em `coleta_comum.sessao()`, passo do túnel e `brasil: true` no `atualizar.yml`, colunas direto/proxy no `testar-hosts.yml`. O `testar-hosts.yml` confirmou que o túnel abre no runner. Ressalvas: a impressão digital do host não foi conferida com o log de boot do console, e o passo do túnel ainda não foi exercitado numa coleta real do `atualizar.yml`. O texto dos passos 1 a 4 abaixo fica como registro. O que falta, em ordem: passo 5 (medição por volume), 6, 8 e os hosts da lista abaixo.

1. **Recriar e fechar a VM** (console da Magalu: Ubuntu 24.04, `BV1-1-10`, `br-se1`, IPv4 público, chave `id_ed25519.pub` sem comentário; depois `infra/proxy_br/aplicar_por_ssh.sh`):
   - Reservar o IPv4 público e associá-lo à VM (Rede > IPs Públicos). Sem reserva, o IP pode mudar ao desligar ou recriar, e o segredo `PROXY_BR_HOST_KEY` e o host do workflow quebram. Ao apagar a VM, apagar também a reserva (senão continua cobrando).
   - No Grupo de Segurança Padrão, apagar a regra de entrada **TCP 3389** (RDP, sem uso) e deixar só TCP 22. Decidir se mantém ICMP.
   - Renomear a instância para `proxy-br` (a criada se chama `proxy-br-teste`) e confirmar o `unattended-upgrades` e o `fail2ban` ativos (estão, em 2026-12-04).
   - O console da Magalu **não tem campo `user-data`** (a CLI `mgc` tem), então o `cloud-init.yaml` não foi aplicado. O mesmo conteúdo (usuário `tunel`, `sshd_config.d/10-proxy-br.conf`, fail2ban, unattended-upgrades) foi aplicado por SSH com `infra/proxy_br/aplicar_por_ssh.sh`. Para recriar a VM: `mgc virtual-machine instances create ... --user-data "$(cat cloud-init.yaml)"` ou criar pelo console e rodar esse script.
2. **Segredos do GitHub** (hoje não existem, `gh secret list`):
   - `PROXY_BR_CHAVE`: o conteúdo de `~/.ssh/proxy_br_tunel` (privada do túnel).
   - `PROXY_BR_HOST_KEY`: uma linha `known_hosts` da VM, de `ssh-keyscan -t ed25519 <ip-reservado>`. A VM nova terá outra chave de host: confira a impressão digital no log de boot do console (`Visualizar logs`) antes de gravar o segredo.
3. **Código:** `HOSTS_SO_BRASIL` e proxy por host em `coleta_comum.sessao()`, `requests[socks]` no `requirements.txt` e teste
   offline em `tests/test_coleta_comum.py`. A lista parte da seção 1.1 e leva em conta o teste: incluir `ww4.al.rs.gov.br`
   (portal novo do RS, que `www.al.rs.gov.br` redireciona), `www.al.ap.gov.br`/`www.al.ap.leg.br`, `www.al.ma.leg.br`,
   `sistemas.al.ma.leg.br`, `www.al.es.gov.br`, `www3.al.es.gov.br`, `aleselegis.al.se.leg.br`, `alegodigital.al.go.leg.br`,
   `portal.al.go.leg.br`, `www.al.mt.gov.br`, `albalegis.nopapercloud.com.br`, `sapl.al.rr.leg.br`, `camara.rio`,
   `www.cmbh.mg.gov.br`, `www.camarapoa.rs.gov.br` e `www.in.gov.br`. Fora da lista: `sapl.al.ap.leg.br` e `sapl.cl.df.gov.br`
   (não resolvem). `camara.rio` precisa da cadeia de certificados (erro 60 no Ubuntu da VM).
4. **Workflow:** passo do túnel em `atualizar.yml` (`ssh -N -D 1080 -o StrictHostKeyChecking=yes`, `known_hosts` do segredo,
   `PROXY_BR=socks5h://127.0.0.1:1080` no `$GITHUB_ENV`; se o túnel não abrir, avisar no resumo e seguir sem proxy),
   `brasil: true` na matriz `estaduais` (BA, ES, GO, MT, RR, RS, SE e, quando existirem, AP e MA) e colunas direto e proxy em
   `testar-hosts.yml`.
5. Passos 1 a 4 do roteiro de `plano_saida_brasil.md` (uma UF manual, depois 7 dias agendados com 2 ou 3 UFs). **Só aqui
   se mede o bloqueio por volume** nos hosts mais sensíveis (MT, GO, BA): respeitar `CONEXOES_POR_HOST = 2` e a `PAUSA` de cada
   coletor. Se algum host bloquear o IP da Magalu por volume, parar e decidir D1 de novo (opção E).
6. Contra a perda do túnel: tarefa diária na própria VM (`testar_hosts.sh` por `cron`) e alerta se o túnel não abrir no job.
   Na Magalu não há recuperação por ociosidade como na Oracle, mas há o risco de cobrança nova de IP e tráfego.
7. **Custo:** o crédito de R$ 50 vence em 31/12/2026. Depois, R$ 34,99/mês no cartão cadastrado. **Decisão (2026-12-05):
   a VM fica ligada até você decidir retirá-la**; não há data para reavaliar. Conferir a tela de Faturamento da Magalu no
   fim de janeiro de 2027 e, se começarem a cobrar IP ou tráfego, refazer a conta (D1).
8. Atualizar `DADOS_FALTANTES.md` (coluna "BR" da seção 1.1 com o que foi medido), `plano_saida_brasil.md` (seção
   "Resultado da verificação Magalu Cloud (2026-12-04)"), `ENDPOINTS.md` (hosts novos, `ww4.al.rs.gov.br`) e `CHANGELOG.md`.

Pronto quando: 2 UFs da seção 1.1 coletadas pelo Actions por 7 dias seguidos sem bloqueio, o IP reservado e os segredos
gravados.

### Fase 1. Preparar o worktree e a linha de base

1. `git worktree add ../minha-bancada-reconstrucao -b reconstrucao develop`.
2. **Linha de base:** guardar, fora do git, um retrato do `site/dados` completo do último deploy (artefato do Actions) e da
   saída do `conferir_dados.py`. É o "gabarito" que o comparador da fase 10 usa.
3. **Regra de convivência:** a `develop` segue recebendo correções e dados. Toda semana, `git merge develop` na `reconstrucao`.
   Mudança de coletor feita na `develop` entra numa lista `docs/reconstrucao_portar.md` para ser levada ao coletor novo.
   Recurso grande novo na `develop` fica congelado enquanto durar a reconstrução (combine isso).
4. Criar o projeto na Cloudflare (D2). A branch órfã `dados` (D3 B) só nasce depois do `filter-repo` (D10); antes disso o pipeline novo escreve em `dados-paralelo`.

### Fase 2. Fundação

1. **Registro de fontes** (`fontes/registro.yaml` ou `scripts/fontes.py`): cada fonte com id, host, endpoints, tipo
   (REST, SAPL, CKAN, eloweb, Scriptcase, SUAP, HTML, PDF), frequência, UF, entidades que fornece, se precisa do Brasil
   (`brasil: true`), ritmo (`conexoes`, `pausa`) e situação. Carregado de `ENDPOINTS.md` por um script de migração único.
2. **Esquemas** (D8) em `nucleo/esquemas.py`: `Fonte`, `Pessoa`, `Partido`, `Mandato`, `Candidatura`, `Disputa`,
   `Proposicao`, `Tramitacao`, `Votacao`, `Voto`, `Despesa`, `Fornecedor`, `Contrato`, `Servidor`, `Evento`. Todo registro
   tem `fonte_id` obrigatório. Os tipos de campo normalizam na entrada: `Cnpj`, `Cpf`, `DataISO`, `Valor`, `NomeChave`,
   reaproveitando `nucleo_fornecedores.documento`, `nome_chave` e `coleta_comum.data_br_iso`.
3. **Classe base `Coletor`** (`coleta/base.py`): sessão com ritmo por host e proxy pelo registro; cache; cursor incremental
   (`ultima_leitura`, `completaEm`); releitura completa a cada `RENOVAR_COMPLETA_DIAS`; anos encerrados; prazo; gravação ao
   fim de cada etapa; `avisar`; gravação de amostras de contrato. A subclasse implementa só `etapas()`, `listar()`,
   `detalhar()` e `converter()`. A ligação de nomes é chamada pela base (`nucleo_identidades.ligar_nomes`), nunca pela
   subclasse.
4. **Adaptadores por sistema** (`coleta/adaptadores/`): `sapl.py`, `ckan.py`, `eloweb.py`, `scriptcase.py`, `suap.py`,
   `pncp.py`, partindo do código que já existe.
5. **Armazenamento** (D3, D4): `armazem.py` lê e grava as entidades por tipo e ano, ordenadas por id, no repositório de dados.
6. **Testes:** a base com um coletor de brinquedo (incremental, completa, prazo, falha de etapa); um teste que proíbe
   `requests` fora de `coleta/base.py` e comparação de nomes fora de `nucleo_identidades`.

### Fase 3. Coletores federais

Ordem: TSE → Câmara → Senado → emendas, TCU, Siconfi, Transferegov, leis.

1. Reescrever cada coletor sobre a base, com as amostras de `tests/fixtures/contratos/` reaproveitadas. `coletar_congresso.py`
   (2 mil linhas) vira `coleta/camara/` em módulos por assunto (deputados, proposições, votações, despesas, recursos).
2. `nucleo_identidades`, `nucleo_mandatos`, `nucleo_candidaturas` e `nucleo_fornecedores` passam a ler e gravar pelos esquemas.
   A lógica de ligação não muda: os testes atuais dela devem passar sem alteração.
3. Conversão única dos dados que já existem (`dados/` → formato novo), com teste de ida e volta.
4. Workflow novo em `.github/workflows/` da `reconstrucao`: a matriz sai do registro de fontes (grupos diário, semanal e
   por evento; `brasil: true` ganha o túnel).

### Fase 4. Geração e publicação

1. `gerar/` monta os arquivos do site a partir das entidades, em fatias (D6): por exemplo, `tramitacao/<ano>.json` no lugar de
   6.000 arquivos e `estadual/<UF>/<tipo>.json`.
2. **Orçamento de tamanho** testado: total de arquivos menor que 15 mil (folga sobre os 20 mil) e nenhum arquivo acima de 20 MB.
3. Deploy (D2): `wrangler` no Actions; envio ao R2 só dos arquivos que mudaram (hash), para caber em 1 milhão de escritas por mês.
4. `conferir_dados.py` vira `conferir/`: o que o tipo já garante sai; sobram a comparação entre execuções e os cortes de propósito.

### Fase 5. Assembleias estaduais

1. SAPL primeiro: os 7 estados (AC, AL, AM, PB, PI, RO, TO) e a parte SAPL de RR viram só configuração no registro.
2. Depois os estados com sistema conhecido (eloweb no MT, CKAN no ES, RS e BA, Scriptcase), e por fim os de site próprio
   (PR, PA, SP, RJ, RN, CE, MS, GO, SC, SE, PE, MG, DF; a BA entra aqui só pela parte própria, o resto é CKAN), um por vez, com o teste do estado adaptado à base.
3. Com a fase 0 pronta: novos coletores para AP e MA e as partes antes bloqueadas (ES, RS, SE, GO, MT, BA/NoPaper, RR).
4. Cada estado mede a coleta do zero e com cache e anota no CHANGELOG, como hoje.

### Fase 6. Executivo, tribunais e municípios

Ministros, ministérios (orçamento, agendas, viagens), tribunais, prefeituras e vereadores, sobre a mesma base e os adaptadores.

### Fase 7. Acompanhamento

1. Registro de eventos (D5) e conversão de `dados/historico/`.
2. `feeds.py`, `resumo_email.py` e `assinaturas.py` passam a ler os eventos. Os assinantes atuais e a chave pública não mudam.

### Fase 8. Front-end

1. Ajustar os módulos de `site/assets/js` para as fatias novas (D6). Os testes de `tests/js` e `tests/e2e` são o critério.
2. Tipos (D9): JSON Schema gerado dos esquemas → `site/assets/tipos.d.ts`; `// @ts-check` módulo a módulo, começando por `comum.js`.
3. Páginas por político (D7).
4. Página de saúde das fontes, gerada do registro: última leitura, volume, tempo e situação de cada fonte (substitui `status_apis.json`).

### Fase 9. Documentação gerada

1. `ENDPOINTS.md`, `DADOS_POR_ESTADO.md`, a seção 1 do `DADOS_FALTANTES.md` e `site/mapa-dados.html` passam a ser gerados do
   registro e dos esquemas. Um teste falha se o arquivo commitado não bater com o gerado.
2. O CHANGELOG fica só com as mudanças de comportamento. O "de onde vem cada dado" passa a vir do registro.
3. `CLAUDE.md` reescrito: as regras invioláveis e os comandos. As regras de "novo estado" viram um gerador:
   `python -m coleta novo-estado <UF> --sistema <tipo>` cria coletor, teste, amostra e entrada no registro.

### Fase 10. Execução em paralelo e troca

1. (D11 B) Pipeline novo agendado por 14 dias publicando na prévia; o comparador confere todo dia, contra o site antigo,
   contagens por entidade, ids, ligações e valores.
2. Critério de troca: 14 dias sem diferença sem explicação, os testes de CI verdes (pytest, JS, fumaça, celular) e as páginas
   principais conferidas no navegador, no desktop e no celular.
3. Troca: congelar a `develop`; último `merge develop`; promover `dados-paralelo` a `dados`; (D10) reescrever ou não
   o histórico; `reconstrucao` vira `master`; recriar a `develop` a partir dela (exceção combinada à regra "nunca recrie a
   develop", só neste dia); apontar o domínio para a nova hospedagem; desligar o Pages antigo depois de 7 dias com o
   redirecionamento.
4. Remover o worktree.

## Branches e coleta depois da troca (definido em 2026-12-05)

Regra: o robô escreve só na `dados`; as pessoas escrevem só no código. Commits de dados e de código nunca disputam a mesma branch.

**Branches**

- `master`: código, protegida, só recebe PR. É a branch padrão, então o `schedule` funciona nela.
- `develop`: integração do código, permanente (nunca apague nem recrie). Cada branch ganha prévia própria no Cloudflare Pages.
- `dados`: órfã, só dados normalizados e eventos, e só o robô commita nela.
- O `site/` gerado não é commitado em lugar nenhum: vai direto ao Cloudflare.

**Coleta diária** (workflow na `master`, cron)

1. Cada job da matriz faz checkout do código da `master` e da `dados` em `dados/`.
2. Coleta de forma incremental e grava só nos caminhos da sua fonte (por exemplo `estaduais/MT/`): jobs diferentes nunca tocam o mesmo arquivo.
3. Um job final junta os resultados e faz um commit na `dados`, com `git pull --rebase` e retry no push. `concurrency: dados` impede duas coletas ao mesmo tempo.
4. O mesmo job gera os eventos do dia (D5), gera o site a partir da `dados` e faz o deploy no Cloudflare.

**Subir alterações de código**

- Commit na `develop`, `pytest`, e PR `develop` → `master` com auto merge. Use merge commit, não squash, para a `develop` não divergir da `master`.
- O passo do `atualizar.yml` que sincroniza a `develop` com a `master` some: existia por causa dos commits de dados.
- Mudança de código na `master` gera deploy novo, com a `dados` mais recente.

**Dois pontos de atrito**

1. Testar um coletor da `develop` sem sujar a `dados`: o `workflow_dispatch` ganha os inputs `ref` (código) e `destino` (branch de dados, padrão `dados-teste`, cópia descartável). Só a `master` escreve na `dados`.
2. Mudança de formato dos dados: arquivo `versao_esquema` na `dados`. O pipeline roda a migração antes da coleta e recusa seguir se a versão não bater.

**Durante a reconstrução (D11 B):** o pipeline antigo segue coletando na `master`, com `dados/` na própria branch. O novo roda na `reconstrucao`, disparado pelo Worker, lê uma cópia e escreve em `dados-paralelo`. Na troca, `dados-paralelo` vira a `dados`.

Alternativa descartada: só `master`, com PRs curtos e sem `develop`. Funcionaria com a `dados` separada, mas o fluxo atual (sessões na `develop`, PR em lote) já está nas regras e a prévia por branch cobre o papel de staging.

Na fase 9, o `CLAUDE.md` novo grava este fluxo no lugar das regras atuais de `develop` e commits de dados.

## 4. Riscos

| Risco | Mitigação |
|---|---|
| A reconstrução se arrasta e a `develop` se afasta | Merge semanal; lista de porte; congelar recursos grandes; as fases 3 e 4 já entregam um site federal completo na prévia |
| A VM de saída fica fora do ar ou a Magalu muda a cobrança | Alerta no job do túnel; `cloud-init.yaml` e `aplicar_por_ssh.sh` recriam a VM em minutos; IP reservado; plano B (Oracle, AWS `sa-east-1` ou opção E) |
| Cota grátis da Cloudflare dividida com o outro projeto | Medir o uso do R2 do outro projeto antes da fase 4; orçamento de tamanho testado no CI |
| Dados perdidos na conversão | Testes de ida e volta na conversão; comparador da fase 10; linha de base da fase 1 |
| A execução paralela lê a branch `dados-paralelo` e a `dados` só nasce na troca | Conferir na fase 10 que a promoção de `dados-paralelo` a `dados` preserva o histórico dos eventos |
| Ids mudam sem querer | `tests/test_ids.py` e o retrato de ligações (`dados/conferencia/ligacoes.json`) passam a rodar também contra a linha de base |
| Bloqueio por volume no IP brasileiro | Ritmo por host no registro; a execução paralela lê do repositório de dados em vez de coletar duas vezes |

## Pendências resolvidas (2026-12-05)

- **Agendamento (D11 B):** o `schedule` do GitHub só dispara na branch padrão. Um Cloudflare Worker com Cron Trigger chama `workflow_dispatch` na branch `reconstrucao`.
- **D3 B com D10 B:** `filter-repo` só na master e na develop; a branch órfã `dados` é criada depois. Um `git bundle` do repositório antigo fica no R2 como backup.
- **Brutos (TSE e Receita, ~14 GB):** não são guardados. O CI não os baixa (fora do git em `.gitignore:18` e `:21`, download manual). Ficam só os derivados na `dados`, com URL e hash no registro de fontes.
- **Linha de base (fase 1.2):** Release do GitHub com `.tar.zst` do `site/dados` e a saída do `conferir_dados.py` (artefato do Actions expira em 90 dias).
- **Comparador:** regra em `docs/comparador.md`. Compara contagem, ids, ligações e valores; ignora datas de coleta e ordem; tolerância 0 em ids e valores.
- **Domínio:** não há domínio próprio (o site está em `adrianogpena.github.io/minha-bancada/`). O novo site usa `*.pages.dev`; o Pages antigo ganha página de aviso com meta refresh; `feeds.py` passa a apontar para o endereço novo.
- **Mapa de migração:** `docs/mapa_migracao.md` gerado por script na fase 2. Módulos `coleta/`, `nucleo/`, `gerar/`, `conferir/`; Python 3.12 (conferir o do CI).

## Ainda em aberto (2026-12-05)

1. **R2 da Cloudflare (D2):** conferir se o R2 já está ativo na conta (meio de pagamento) e quanto o outro projeto usa dos 10 GB. Antes da fase 4.
2. **Congelar recursos grandes na `develop` (fase 1.3):** ainda não combinado.
3. **Fase 0, passo 6:** `cron` do `testar_hosts.sh` na VM e alerta se o túnel não abrir.
4. **Fase 0, verificação:** conferir a impressão digital do host (`PROXY_BR_HOST_KEY`) com o log de boot do console e exercitar o passo do túnel numa coleta real (`ssh -f` sobrevive entre passos? `PROXY_BR` chega ao coletor por `GITHUB_ENV`?).
5. **Hosts sem rota certa:** `www.al.mt.gov.br` (timeout direto e pelo proxy), `www.in.gov.br/leiturajornal`, `dadosabertos.almg.gov.br/api/v2` (404), `camara.rio` (certificado: `verify=` com o intermediário, sem desligar a verificação) e a confirmação do `ww4.al.rs.gov.br`.
6. **Versão do Python:** 3.12, conferir a do CI.
7. **Custo da VM:** decidido em 2026-12-05 manter até você retirar; conferir o faturamento no fim de janeiro de 2027.
8. Textos de D3 e D10 abaixo ainda recomendam "repositório separado" (opção C); valem as **Escolhas** de cada uma.

## Fontes consultadas (limites da Cloudflare)

- Limites do Pages: https://developers.cloudflare.com/pages/platform/limits/
- Limites do Workers (assets estáticos): https://developers.cloudflare.com/workers/platform/limits/
- Aumento do limite de arquivos só nos planos pagos: https://developers.cloudflare.com/changelog/post/2025-09-02-increased-static-asset-limits/
- Preço do R2: https://developers.cloudflare.com/r2/pricing/
