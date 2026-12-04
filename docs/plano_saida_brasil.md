# Plano: coletar com saída no Brasil

Objetivo: alcançar os hosts que só respondem a IP brasileiro (`DADOS_FALTANTES.md`, seção 1.1) sem tirar os jobs do GitHub Actions do jeito que estão.

## Ponto de partida (2026-12-01)

- Teste pelo check-host.net: os hosts da seção 1.1 respondem 200, 301 ou 302 dos nós `br1` e `br2` e dão timeout dos nós de Portugal, EUA e Alemanha. A rede local sai por Portugal e o Actions sai pelos EUA, por isso os dois falham.
- Ganho esperado: Assembleias AP, MA, ES, RS, SE, MT e GO (sites próprios); BA (NoPaper: votações e presença depois de jun/2025); RR (SAPL); Câmaras do Rio, de BH e de Porto Alegre; talvez DOU e as Câmaras de Cuiabá, São Luís e Vitória (bloqueio por WAF, que pode ou não ser geográfico).
- Dúvidas que o teste precisa responder:
  1. IP de datacenter brasileiro passa? Os nós do check-host são de datacenter, mas `br2` levou 403 no SAPL de RR e timeout na AP, onde `br1` passou. Pode haver lista de faixas por provedor.
  2. A latência e a vazão bastam para caber no prazo de 25 min do job.
  3. O bloqueio aparece depois de muitas requisições seguidas (WAF por volume) e não só no primeiro acesso.

## Opção A (recomendada para começar): proxy no Brasil, só para os hosts bloqueados

Os jobs continuam nos runners do GitHub. Só as requisições aos hosts da lista saem pelo proxy.

### A.1 Máquina

Uma VPS pequena em São Paulo, em ordem de preferência para o teste:

| Provedor | Máquina | Custo | Observação |
|---|---|---|---|
| Oracle Cloud Free Tier | VM.Standard.E2.1.Micro ou Ampere A1, região `sa-saopaulo-1` | grátis | a região "home" da conta precisa ser São Paulo (escolhida na criação da conta, não muda depois); falta de capacidade é comum no A1 |
| AWS `sa-east-1` | `t4g.nano` | ~US$ 3 a 4 por mês + US$ 0,15/GB de saída | a mais previsível; o IP público fixo (Elastic IP) evita trocar o segredo |
| Magalu Cloud | menor instância | em reais | provedor brasileiro: a faixa de IP pode estar menos sujeita a listas de bloqueio de datacenter estrangeiro |

Antes de montar o proxy, faça o **teste 0**: na VPS, rode o mesmo `curl` dos hosts de `testar-hosts.yml` e `curl https://ipinfo.io/country` (precisa dar `BR`). Se algum host falhar, tente outro provedor antes de seguir (dúvida 1).

### A.2 Proxy

Opção mais segura: **túnel SSH (SOCKS5)**, sem proxy aberto na internet.

- Na VPS: só a porta 22 aberta, login só por chave, um usuário `tunel` sem shell (`ForceCommand /bin/false`, `AllowTcpForwarding yes`, `PermitTTY no`, `X11Forwarding no`).
- No job: um passo que escreve a chave privada (segredo `PROXY_BR_CHAVE`) e abre `ssh -N -D 1080 -o StrictHostKeyChecking=yes tunel@<ip>` em segundo plano, com o `known_hosts` vindo do segredo `PROXY_BR_HOST_KEY`.
- O coletor usa `socks5h://127.0.0.1:1080` (o `h` faz o DNS também sair pelo Brasil). Precisa de `requests[socks]` (PySocks) no `requirements.txt`.

Alternativa: Squid ou tinyproxy com usuário e senha (segredo `PROXY_BR_URL=http://usuario:senha@ip:porta`). É mais simples no job, mas deixa uma porta de proxy exposta, e os IPs do Actions variam demais para restringir por firewall.

### A.3 Mudança no código

1. `scripts/coleta_comum.py`:
   - Constante `HOSTS_SO_BRASIL`: a lista dos hosts da seção 1.1. É conhecimento sobre a fonte, então fica no código, não no ambiente.
   - Em `sessao()`: se `PROXY_BR` estiver no ambiente, `s.proxies.update({f"https://{h}": proxy, f"http://{h}": proxy for h in HOSTS_SO_BRASIL})`. O `requests` aceita chaves `esquema://host` em `proxies`. Sem a variável, nada muda: a rede local e os testes seguem como hoje.
   - `sapl.py` já usa `comum.sessao()`. `coletar_estadual_rn.py`, `pncp.py` e `coletar_congresso.py` têm `sessao()` própria, mas não precisam do proxy.
2. `tests/test_coleta_comum.py`: com `PROXY_BR` definido, um host da lista ganha o proxy e um host fora dela não; sem a variável, `proxies` fica vazio. Offline: o teste só confere o dicionário.
3. `.github/workflows/atualizar.yml`, matriz `estaduais`: o campo `brasil: true` nas entradas que precisam (BA, ES, GO, MT, RR, RS, SE e, quando existirem coletores, AP e MA). Passo condicional `if: matrix.brasil` que abre o túnel e exporta `PROXY_BR` no `$GITHUB_ENV`. Se o túnel não abrir, o passo avisa e o job segue sem proxy (não derruba a coleta).
4. `testar-hosts.yml`: o mesmo passo do túnel e cada host testado duas vezes, direto e com `curl --socks5-hostname 127.0.0.1:1080`, com as duas colunas no resumo.

### A.4 Roteiro de teste

| Passo | Como | Passa se |
|---|---|---|
| 0 | `curl` na própria VPS (A.1) | `BR` no ipinfo e 200/30x em todos os hosts da 1.1 |
| 1 | `testar-hosts.yml` com o túnel (manual, `workflow_dispatch`) | todos os hosts da 1.1 com 200/30x pela coluna "proxy" |
| 2 | Local, com `PROXY_BR` apontando para um túnel aberto daqui: uma coleta curta de um coletor que já existe e esbarra no bloqueio (MT, `www.al.mt.gov.br`; ou BA, NoPaper) | o coletor lê sem timeout; anotar o tempo e o volume em MB |
| 3 | Job `estaduais` de uma UF com `brasil: true`, disparado à mão | o job termina antes de `ESTADUAIS_PRAZO_MIN`; o pacote traz arquivo novo |
| 4 | 7 dias de coleta agendada com 2 ou 3 UFs | nenhum bloqueio novo por volume (dúvida 3); o tráfego da VPS cabe no plano |
| 5 | Levantar as rotas de AP, MA, ES, RS, SE e GO pelo túnel (Firefox com proxy SOCKS em `127.0.0.1:1080`, aba Rede) | um `docs/levantamento_estaduais/<UF>.md` por Casa |

Depois de cada coletor novo: os hosts entram em `ENDPOINTS.md`, a coleta no `CHANGELOG.md` (com o tempo medido) e a lacuna sai do `DADOS_FALTANTES.md`.

### A.5 Riscos

- **Ponto único de falha:** com a VPS fora, as UFs com `brasil: true` ficam sem coleta naquele dia. O cache em `dados/estaduais/` segura o site, e o aviso do passo do túnel aparece no resumo do job.
- **Chave no segredo do repositório:** o repositório é público, mas segredos não vão para workflows de PR vindos de fork. O usuário `tunel` não tem shell: a chave vazada só serviria de proxy até ser trocada.
- **Ritmo:** o proxy não muda `CONEXOES_POR_HOST` nem `PAUSA`. A Casa vê um IP fixo no lugar de vários do Actions, então o bloqueio por volume, se vier, recai sobre esse IP (dúvida 3).
- **BA:** o `DADOS_FALTANTES.md` dizia "não contornar". Do Brasil o NoPaper responde 200 sem desafio a robô, ou seja, é o acesso comum de quem está no país. A decisão de coletar por esse caminho é do usuário.

## Opção B: runner self-hosted na VPS

A VPS roda o agente de runner do GitHub com o rótulo `brasil`, e os jobs dessas UFs rodam lá inteiros.

- Matriz: o campo `runner` nas entradas e `runs-on: ${{ matrix.runner || 'ubuntu-24.04' }}`.
- A VPS precisa ter o que `.github/actions/preparar` instala: Python e as dependências. Com 1 GB de RAM (Free Tier ou `t4g.nano`) só cabe um job por vez, então as UFs com rótulo `brasil` passam a rodar em fila, cada uma com o próprio prazo.
- **Risco principal:** o GitHub desaconselha runner self-hosted em repositório público, porque um PR pode executar código na máquina. Mitigações obrigatórias: nenhum workflow com gatilho `pull_request` usa o rótulo `brasil` (`testes.yml` fica em `ubuntu-24.04`), aprovação obrigatória para workflows de quem não é colaborador (Settings > Actions), runner em modo `--ephemeral` e usuário sem sudo.
- Manutenção: atualizar o agente do runner e o sistema; uma máquina parada vira job na fila até estourar o tempo.

Roteiro de teste: os passos 0 e 5 da opção A valem igual; depois, um job `estaduais` com `runner: brasil` disparado à mão e 7 dias agendado.

## Decisão

Começar pela opção A: muda uma função e um passo do workflow, os jobs continuam em paralelo nos runners do GitHub e não abre a superfície de ataque de um runner self-hosted num repositório público. A opção B só vale se o proxy não bastar: por exemplo, se a Casa bloquear por volume e for preciso espalhar a coleta, ou se a latência pelo túnel estourar o prazo do job.

Critério para encerrar o teste: o passo 3 aprovado em ao menos 2 UFs e o passo 4 sem bloqueio novo. Se o passo 0 falhar em todos os provedores (IP de datacenter brasileiro também bloqueado), as duas opções caem, e voltam o e-SIC e a LAI como caminho.

## Resultado da verificação (2026-12-04)

Verificação parcial: **a VM `proxy-br` não existe**, então os testes dos passos 3 a 6 (SSH, teste 0, túnel, volume) não rodaram.

| Item | Estado |
|---|---|
| Repositório | `infra/proxy_br/` pronto (`cloud-init.yaml`, `testar_hosts.sh`, `testar_volume.sh`). Faltam `HOSTS_SO_BRASIL` e o proxy por host em `coleta_comum.sessao()`, `requests[socks]`, o passo do túnel e `brasil: true` em `atualizar.yml`, e as colunas direto/proxy em `testar-hosts.yml`. |
| Segredos do GitHub | `PROXY_BR_CHAVE` e `PROXY_BR_HOST_KEY` não existem (`gh secret list`). |
| Chaves locais | `~/.ssh/proxy_br_tunel` e `~/.ssh/id_ed25519` existem; nenhum SSH para a VM foi feito (o `known_hosts` só tem o GitHub). |
| Oracle | Conta em Free Trial, tenancy `adrianogpenapt`, região `sa-saopaulo-1`, só o compartimento raiz. A VCN `vcn-proxy-br` (10.0.0.0/16) e a sub-rede pública existem (criadas em 2026-12-01). Nenhuma instância. |
| Criação da VM | Tentada pelo console em 2026-12-04 (Ubuntu 24.04, `VM.Standard.E2.1.Micro`, IP público, `cloud-init.yaml` com as duas chaves públicas): **"Out of capacity for shape VM.Standard.E2.1.Micro in availability domain AD-1"**. São Paulo tem um único AD. Novas tentativas caíram em "Too many requests for the tenant". |
| Recuperação de VM ociosa | A [documentação Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) considera ociosa a VM com CPU (percentil 95) e rede abaixo de 20% em 7 dias (memória também, só nas A1). Um proxy usado minutos por dia se enquadra; o FAQ diz que Always Free não é recuperado, mas há relatos em contrário. A conta ainda é Free Trial. |

Veredito sobre IP de datacenter: **não medido** (depende da VM). Próximos passos: repetir a criação mais tarde (a falta de capacidade costuma passar em horas ou dias), tentar a forma A1 (Ampere) se a E2 continuar sem capacidade, ou seguir a alternativa D1 (AWS `sa-east-1` ou Magalu Cloud, pagas, ou a opção E). Com a VM de pé: testes 3 a 6, depois segredos e código.

## Resultado da verificação Magalu Cloud (2026-12-04)

Alternativa D1-D de `docs/plano_reconstrucao.md`, testada porque a Oracle não teve capacidade. **O IP de datacenter da Magalu passa em todos os hosts da seção 1.1** do `DADOS_FALTANTES.md`; o que falhou não é bloqueio por IP (rota, DNS ou certificado).

### O que foi criado e como ficou

| Item | Valor |
|---|---|
| Conta | ID Magalu ativado com cartão (cobrança de validação estornada), crédito de teste de R$ 50 que vence em 31/12/2026 |
| VM | `proxy-br-teste`, `BV1-1-10` (1 vCPU, 1 GB, 10 GB), Ubuntu 24.04.5, `br-se1-a`, IPv4 `201.23.76.48` (AS272432, Magazine Luiza S/A), `ipinfo.io/country` = `BR` |
| Preço (docs oficiais, vigência 02/10/2026) | R$ 34,99/mês (R$ 0,0479/h); tráfego de saída e IPv4 público sem cobrança hoje, "podem passar a ser cobrados a qualquer momento" |
| Console | Não tem campo `user-data` nem escolha de Security Group na criação (a CLI `mgc` tem `--user-data`). O `cloud-init.yaml` não foi usado: o mesmo conteúdo foi aplicado por SSH com `infra/proxy_br/aplicar_por_ssh.sh` |
| Security Group padrão | Entrada TCP 22 (IPv4 e IPv6), **TCP 3389**, ICMP e a faixa interna `172.18.0.0/16` |
| Acesso | `ubuntu` com `id_ed25519` (chave sem comentário); `tunel` sem shell (`This account is currently not available.`), `sshd_config.d/10-proxy-br.conf`, `fail2ban` e `unattended-upgrades` ativos |
| Boot | A porta 22 só respondeu cerca de 3 a 4 minutos depois de a instância aparecer como "Criando" |

### Teste 0 na VM e túnel daqui

`infra/proxy_br/testar_hosts.sh`, `curl` de 20 s, saída daqui por Portugal (89.181.155.150):

| Host | Direto (PT) | Pela VM | Pelo túnel |
|---|---|---|---|
| `www.al.ap.gov.br`, `www.al.ap.leg.br` | timeout | 200, 0,6 a 0,8 s | 200, 2,1 s |
| `sapl.al.ap.leg.br` | DNS não resolve | DNS não resolve | idem |
| `sistemas.al.ma.leg.br`, `www.al.ma.leg.br` | timeout | 200, 0,8 a 1,0 s | 200, 2,2 a 2,5 s |
| `www.al.es.gov.br`, `www3.al.es.gov.br/observatorio/` | timeout | 200, 0,6 a 1,3 s | 200, 2,7 a 2,8 s |
| `www.al.rs.gov.br` | timeout | 200 (428 B, redireciona para `ww4.al.rs.gov.br`) | 200, 1,6 s |
| `ww4.al.rs.gov.br` | não testado direto | 200, 185 KB, 1,7 s | não testado |
| `ww2.al.rs.gov.br` | timeout | 403 (IIS) | 403 |
| `aleselegis.al.se.leg.br` | timeout | 200, 1,3 s | 200, 2,2 s |
| `alegodigital.al.go.leg.br`, `portal.al.go.leg.br` | timeout | 200, 0,3 a 1,4 s | 200, 2,0 a 2,6 s |
| `www.al.mt.gov.br` | timeout | 200, 5,1 s | 200, 4,6 s |
| `albalegis.nopapercloud.com.br` (BA) | 403 | 200, 0,2 s | 200, 1,6 s |
| `sapl.al.rr.leg.br` (página e API) | 403 | 200, 0,4 a 0,6 s | 200, 1,5 a 1,8 s |
| `camara.rio` | timeout | erro de certificado (código 60); com `-k` 200 | 200, 2,4 s |
| `www.cmbh.mg.gov.br`, `www.camarapoa.rs.gov.br` | timeout | 200, 0,1 a 0,6 s | 200, 1,8 a 2,7 s |
| `www.in.gov.br/leiturajornal` (DOU) | 404 (134 KB) | 404 (134 KB), sem "Request Rejected" | 404 |
| `alerjln1.alerj.rj.gov.br` | 200, 1,9 s | 200, 10,3 s | 200, 1,2 s |
| `dadosabertos.almg.gov.br`, `almt.eloweb.net/servidores` | 404 | 404 | 404 |

O túnel (`ssh -N -D 1080 -i ~/.ssh/proxy_br_tunel tunel@<ip>`) saiu com o IP `201.23.76.48` (BR) e acrescenta cerca de 1 s por requisição.

### Volume (passo 6)

`infra/proxy_br/testar_volume.sh` na VM, 1 conexão, 1 s de pausa: `sapl.al.rr.leg.br/api/...` **300 de 300 com 200**. `www.al.mt.gov.br` foi interrompido sem resultado (cada resposta leva 5 s). O bloqueio por volume em MT, GO e BA só aparece na coleta real (passo 4 do roteiro).

### Custo e comparação

| Opção | Mês | Observação |
|---|---|---|
| Magalu `BV1-1-10` | R$ 34,99 (cerca de US$ 6 a 7) | Funcionou na hora; tráfego e IP grátis por enquanto |
| AWS `sa-east-1` `t4g.nano` | US$ 3 a 4 mais US$ 0,15/GB | Não reconferido nesta sessão; cadastro internacional |
| Oracle Free Tier | R$ 0 | Sem capacidade em 2026-12-04; tentar de novo mais tarde (E2 ou A1) |

Tráfego estimado do proxy: só os hosts da seção 1.1, algumas dezenas de MB por dia (cada coleta lê páginas e JSON pequenos), então o custo de saída, se passarem a cobrar, deve ser de centavos.

### O que falta para a opção A no Actions

1. Reservar o IPv4 público e associá-lo à VM (hoje só está associado) e fechar a regra TCP 3389 do Security Group.
2. Segredos: `PROXY_BR_CHAVE` (privada de `~/.ssh/proxy_br_tunel`) e `PROXY_BR_HOST_KEY` (linha de `ssh-keyscan -t ed25519 <ip>`).
3. `HOSTS_SO_BRASIL` e proxy por host em `coleta_comum.sessao()`, `requests[socks]`, teste em `tests/test_coleta_comum.py`. A lista inclui `ww4.al.rs.gov.br` e exclui `sapl.al.ap.leg.br` e `sapl.cl.df.gov.br`; `camara.rio` precisa da cadeia de certificados.
4. Passo do túnel e `brasil: true` em `atualizar.yml`, e as colunas direto e proxy em `testar-hosts.yml`.
5. Roteiro de teste (passos 1 a 4) e `cron` de `testar_hosts.sh` na VM.

### Recomendação

**Magalu**: é a única opção que entregou IP brasileiro de datacenter sem bloqueio no mesmo dia, ao custo de cerca de R$ 35/mês. A AWS fica como plano B igual em preço; a Oracle só vale tentar de novo se o custo importar mais que o prazo. A opção E só entra se um host bloquear o IP da Magalu por volume (passo 4).

### Estado ao fim da verificação

A VM `proxy-br-teste` foi **apagada** no fim da sessão (para parar a cobrança). Recriar: console da Magalu (Ubuntu 24.04, `BV1-1-10`, `br-se1`, IPv4 público, chave `id_ed25519.pub` sem comentário) e `infra/proxy_br/aplicar_por_ssh.sh`.
