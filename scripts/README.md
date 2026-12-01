# Hierarquia dos scripts

Quais scripts são executados direto, quem chama quem e como eles se dividem.

Como ler:

- **Executa**: um workflow ou uma pessoa roda `python scripts/x.py`.
- **Importa**: um script usa funções de outro. Importar não executa a coleta do outro; na maioria dos casos só reaproveita uma função.
- `──▶` nas árvores quer dizer "chama".

## 1. Visão geral

```
APIs e sites ──▶ coletar*.py ──▶ dados/ ──▶ gerar.py ──▶ site/dados/ ──▶ site (HTML e JS)
                                    │            └──▶ conferir_dados.py (confere o resultado)
                                    └── git ──▶ historico.py, feeds.py, resumo_email.py, assinaturas.py
```

## 2. O que é executado direto

### 2.1 Coleta diária (`.github/workflows/atualizar.yml`)

Cada linha é um job. Os jobs de coleta rodam em paralelo (só `regras_leis_citadas` espera `senado`). Dentro do job, os scripts rodam na ordem mostrada.

| Job | Scripts, na ordem |
|---|---|
| camara | `coletar_congresso.py --so deputados`, `--so votacoes`, `--so proposicoes` |
| senado | `coletar_congresso.py --so senado`, `coletar_legislaturas.py` |
| tse | `coletar_tse_eleitos.py`, `coletar_tse_titulos.py` |
| executivo | `coletar_executivo.py` |
| obras | `coletar_obras.py` |
| ministros | `coletar_ministros.py`, `coletar_tribunais.py`, `coletar_relatorias.py`, `coletar_agendas.py` |
| estaduais (um por UF; as do SAPL juntas) | `coletar_estaduais.py <UFs>` |
| governadores | `coletar_governadores.py` |
| tcu | `coletar_tcu.py` |
| emendas | `coletar_emendas.py`, `coletar_orcamento_ministerios.py`, `coletar_viagens_ministros.py`, `coletar_transferegov_especiais.py` |
| siconfi | `coletar_siconfi.py`, `coletar_siconfi_municipios.py` |
| prefeituras | `coletar_prefeituras.py` |
| vereadores | `coletar_vereadores.py`, `coletar_vereadores_sapl.py` |
| leis | `coletar_leis.py` |
| status_apis | `testar_endpoints.py --sem-tabela` |

Cada job de coleta empacota o que gravou com `empacotar.sh`. Depois, o job **publicar** junta os pacotes e roda:

1. `gerar.py`
2. commit dos dados
3. `historico.py` e novo commit
4. `feeds.py --dias 14`
5. publicação do site
6. `conferir_dados.py` (depois do site no ar) e commit do retrato das ligações
7. sincronização da `develop`
8. `resumo_email.py` e `assinaturas.py` (só na execução agendada)

O preparo comum dos jobs (Python e dependências) está na ação `.github/actions/preparar`.

### 2.2 Outros workflows

| Workflow | Executa |
|---|---|
| `republicar.yml` | `gerar.py`, `historico.py --so-espelhar`, `feeds.py` |
| `confirmacoes.yml` | `assinaturas.py --so-confirmacoes` |
| `contratos.yml` | `contrato_apis.py --verificar` |
| `testar-avisos.yml` | `gerar.py`, `feeds.py`, `resumo_email.py`, `assinaturas.py` |

### 2.3 Só na mão (nenhum workflow executa)

| Script | Para quê | Quando rodar |
|---|---|---|
| `baixar_tse.py` | Baixa os ZIPs extras do TSE para `dados/tse_bruto/` | Antes dos resumos do TSE abaixo |
| `coletar_tse_contas.py` | Prestação de contas de campanha | Depois de `baixar_tse.py` |
| `coletar_tse_disputa.py` | Comparecimento e vagas | Depois de `baixar_tse.py` |
| `coletar_tse_secoes.py` | Onde cada eleito foi votado | Depois de `baixar_tse.py` |
| `coletar_tse_eleitorado.py` | Perfil do eleitorado | Depois de `baixar_tse.py` |
| `coletar_tse_partidos.py` | Votos por partido | Depois de `baixar_tse.py` |
| `coletar_tse_coligacoes.py` | Coligações e federações | Depois de `baixar_tse.py` e `coletar_tse_eleitos.py` |
| `coletar_receita.py` | Dados das empresas fornecedoras (CNPJ aberto) | Só local; usa `nucleo/fornecedores.json`, gerado por `gerar.py` |
| `atualizar_municipios_ibge.py` | Refaz `dados/municipios_ibge.json` | Se a fonte mudar |
| `atualizar_malhas_mapa.py` | Refaz as malhas do mapa | Se a fonte mudar |
| `atualizar_mapa_df.py` | Refaz o mapa das regiões do DF | Se a fonte mudar |
| `criar_chaves_email.py` | Chaves do aviso por e-mail | Configuração do aviso |
| `glossario_candidatos.py` | Sugere termos para o glossário | Quando quiser revisar o glossário |
| `contrato_apis.py --gravar <nome>` | Regrava as amostras de teste | Quando uma API mudar |
| `dev_mobile.js` | Abre o site em modo celular (`npm run dev:mobile`) | Desenvolvimento do front |

Os `coletar_estadual_<uf>.py` e `coletar_prefeitura_<uf>.py` também podem ser executados sozinhos para depurar uma UF. No workflow, quem os chama é o script genérico.

## 3. Quem chama quem

### 3.1 Coleta: despacho dos genéricos para os especializados

```
coletar_estaduais.py <UFs>
 ├─ UF do SAPL (lista ASSEMBLEIAS: PB AM AL RO AC PI TO) ──▶ o próprio script coleta
 └─ demais UFs ──▶ coletar_estadual_<uf>.py : coletar()
                   (BA CE DF ES GO MG MS MT PA PE PR RJ RN RR RS SC SE SP)
                   depois: nucleo_identidades.gravar_ligacoes(uf)

coletar_prefeituras.py <UFs>
 ├─ lista CAMARAS, com SAPL (AC RR RN PB) ──▶ o próprio script coleta
 └─ lista OUTRAS (SP BA GO) ──▶ coletar_prefeitura_<uf>.py : coletar()
```

`coletar_estaduais.py` não tem lista dos especializados: ele acha todos os arquivos `coletar_estadual_*.py` e lê a constante `UF` de cada um. Um estado novo entra sem editar o genérico (no workflow, é preciso acrescentá-lo à matriz). Se a UF tiver módulo próprio, ele tem prioridade sobre o SAPL.

Nas prefeituras, a capital nova com sistema próprio precisa entrar em `OUTRAS`.

`contrato_apis.py` usa a mesma descoberta por nome de arquivo para juntar os `CONTRATOS` de cada UF.

### 3.2 Coleta: reaproveitamento de código

| Base | Quem importa |
|---|---|
| `coleta_comum.py` | Todos os `coletar_estadual_<uf>.py` e boa parte dos outros coletores (sessão HTTP, cache, datas, valores, avisos) |
| `pncp.py` (contratos no PNCP) | `coletar_estadual_rn`, `_rr`, `_se` |
| `sapl.py` (API do SAPL e sua sessão) | `coletar_estaduais`, `coletar_governadores`, `coletar_prefeituras`, `coletar_prefeitura_ba`, `_go`, `_sp` |
| `coletar_estaduais.py` (lista `ASSEMBLEIAS`) | `coletar_governadores` |
| `coletar_congresso.py` | `coletar_executivo`, `coletar_ministros` |
| `coletar_emendas.py` | `coletar_orcamento_ministerios` |
| `coletar_siconfi.py` | `coletar_siconfi_municipios` |
| `coletar_vereadores.py` | `coletar_vereadores_sapl` |
| `coletar_tse_eleitos.py` | `coletar_tse_titulos` |
| `coletar_tse_disputa.py` | `coletar_tse_partidos` |

Outras bases usadas por coletores: `nucleo_identidades.py` (toda ligação de nome a pessoa), `ids.py` (ids estáveis), `nucleo_fornecedores.py` (CNPJ, CPF e nomes), `cadastro_proposicoes.py` (usado por `coletar_congresso.py`), `regras_ministerios.py` e `regras_leis_citadas.py`.

### 3.3 Geração

`gerar.py` é o único ponto de entrada. Os módulos de geração não têm comando próprio: são chamados por ele.

```
gerar.py : main()   (chamadas principais, na ordem)
 1. nucleo_identidades.construir          núcleo de pessoas, partidos e ligações
 2. gerar_emendas.totais
 3. gerar_coautoria.construir
 4. gerar_politicos.eleicao_deputados
 5. (o próprio gerar.py) votações, deputados federais e senadores
 6. gerar_proposicoes.gerar
 7. nucleo_fornecedores.construir
 8. gerar_doadores.construir
 9. gerar_ministros.construir
10. nucleo_identidades.salvar_nucleo      depois de 8 e 9, que também registram ligações
11. gerar_ministros.salvar_ministros
12. gerar_tribunais.construir / salvar_tribunais
13. gerar_emendas.salvar
14. nucleo_candidaturas.construir / salvar_candidaturas
15. nucleo_mandatos.construir / salvar_mandatos
16. nucleo_fornecedores.salvar_fornecedores, gerar_doadores.salvar_doadores
17. gerar_empresas.construir / salvar_empresas
18. gerar_estaduais.gerar ──▶ gerar_politicos.gerar
19. gerar_prefeituras.gerar
20. (o próprio gerar.py) eleitorado, status das APIs, histórico e meta
```

Os módulos de geração usam também `regras_categorias_despesa.py`, `regras_fuso_horario.py`, `regras_leis_citadas.py`, `regras_ministerios.py` e `ids.py`.

Alguns importam coletores (`nucleo_identidades`, `gerar_politicos`, `gerar_prefeituras`, `gerar_emendas`, `gerar_tribunais`). É só para reaproveitar listas e funções: **`gerar.py` não acessa a internet**.

### 3.4 Conferência, histórico e avisos

```
conferir_dados.py ──▶ gerar.py e módulos de geração (reaproveita as regras para comparar)

assinaturas.py ──▶ feeds.py ──▶ resumo_email.py
historico.py   ──▶ feeds.py, resumo_email.py, historico_ministros.py,
                   cadastro_proposicoes.py, nucleo_identidades.py, regras_ministerios.py,
                   regras_fuso_horario.py
resumo_email.py ──▶ historico_ministros.py, cadastro_proposicoes.py, regras_fuso_horario.py, nomes_legados.py
```

## 4. Divisão: coleta, geração e outros

Há uma só pasta; a divisão é lógica. O prefixo do nome diz o que o script é:

| Prefixo | Significado |
|---|---|
| `coletar_` | Busca dados e grava em `dados/`. Os subgrupos são `coletar_tse_`, `coletar_estadual_<uf>` e `coletar_prefeitura_<uf>` |
| `gerar_` | Parte da geração, chamada por `gerar.py` |
| `nucleo_` | Núcleo normalizado (`site/dados/nucleo/`): pessoas, candidaturas, mandatos e fornecedores. Os coletores também usam as regras de nomes e documentos daqui |
| `atualizar_` | Refaz um arquivo de referência (mapas, códigos do IBGE); roda na mão |
| `baixar_` | Só baixa arquivos brutos |
| `regras_` | Regras de um assunto, importadas por outros scripts; não se executa direto |

Os demais nomes (histórico, avisos, manutenção e bases) estão explicados na seção 5.

### Coleta (acessa a internet ou lê arquivos baixados e grava em `dados/`)

| Grupo | Scripts |
|---|---|
| Federal | `coletar_congresso.py`, `coletar_executivo.py`, `coletar_ministros.py`, `coletar_tribunais.py`, `coletar_relatorias.py`, `coletar_emendas.py`, `coletar_orcamento_ministerios.py`, `coletar_viagens_ministros.py`, `coletar_agendas.py`, `coletar_obras.py`, `coletar_transferegov_especiais.py`, `coletar_tcu.py`, `coletar_leis.py`, `coletar_receita.py`, `coletar_legislaturas.py` |
| TSE | `coletar_tse_eleitos.py`, `coletar_tse_titulos.py`, `coletar_tse_contas.py`, `coletar_tse_disputa.py`, `coletar_tse_secoes.py`, `coletar_tse_eleitorado.py`, `coletar_tse_partidos.py`, `coletar_tse_coligacoes.py` |
| Estadual | `coletar_estaduais.py`, `coletar_estadual_<uf>.py` (18), `coletar_governadores.py`, `coletar_siconfi.py` |
| Municipal | `coletar_prefeituras.py`, `coletar_prefeitura_{ba,go,sp}.py`, `coletar_vereadores.py`, `coletar_vereadores_sapl.py`, `coletar_siconfi_municipios.py` |
| Bases e downloads | `coleta_comum.py`, `sapl.py`, `pncp.py`, `baixar_tse.py`, `atualizar_malhas_mapa.py`, `atualizar_mapa_df.py` |

### Geração (lê `dados/` e grava `site/dados/`, sem internet)

- Entrada: `gerar.py`.
- Páginas e dados do site: `gerar_politicos.py`, `gerar_proposicoes.py`, `gerar_estaduais.py`, `gerar_prefeituras.py`, `gerar_emendas.py`, `gerar_ministros.py`, `gerar_tribunais.py`, `gerar_coautoria.py`, `gerar_doadores.py`, `gerar_empresas.py`.
- Núcleo: `nucleo_identidades.py`, `nucleo_candidaturas.py`, `nucleo_mandatos.py`, `nucleo_fornecedores.py`.

### Outros

| Grupo | Scripts |
|---|---|
| Regras compartilhadas | `ids.py`, `regras_categorias_despesa.py`, `regras_fuso_horario.py`, `regras_leis_citadas.py`, `regras_ministerios.py`, `cadastro_proposicoes.py` |
| Histórico e avisos | `historico.py`, `feeds.py`, `resumo_email.py`, `assinaturas.py`, `criar_chaves_email.py`, `historico_ministros.py`, `nomes_legados.py` |
| Qualidade e manutenção | `conferir_dados.py`, `contrato_apis.py`, `testar_endpoints.py`, `glossario_candidatos.py` |
| Fora do Python | `empacotar.sh`, `dev_mobile.js`, os `.json` de configuração e correções manuais, `certs/` |

## 5. O que fazem os scripts de apoio

Em geral o nome diz o **assunto** do script. A maioria é uma caixa de ferramentas que outros importam, para cada regra ficar em um só lugar.

### Regras de um assunto (bibliotecas, sem execução direta)

| Script | O que faz | Quem usa |
|---|---|---|
| `regras_ministerios.py` | Descobre **de qual ministério fala um texto**, como a ementa de um requerimento ou um cargo na lista do Planalto. Não coleta ministros. | Geração, orçamento dos ministérios, histórico e conferência |
| `regras_leis_citadas.py` | Acha **leis citadas num texto** ("Altera a Lei nº 9.250...") e monta o identificador oficial (URN LEX) e um id estável. Não acessa a internet; quem busca o resumo é o `coletar_leis.py`. | `coletar_leis.py`, `gerar_proposicoes.py` |
| `regras_categorias_despesa.py` | Lista única de **categorias de despesa**, para comparar gastos entre Câmara, Senado e Assembleias. | `gerar.py`, `gerar_estaduais.py` |
| `regras_fuso_horario.py` | Trata **datas e horas** das fontes no horário de Brasília. | `gerar.py`, histórico e e-mail |
| `ids.py` | Cria os **ids do projeto** de um jeito só, para não mudarem quando os dados são reprocessados. | Núcleo, `regras_leis_citadas.py` e alguns coletores |
| `cadastro_proposicoes.py` | Guarda cada **proposição da Câmara uma única vez** (tipo, número, ementa). | Coleta da Câmara, histórico e e-mail |

### Apoio à coleta

| Script | O que faz |
|---|---|
| `coleta_comum.py` | Ferramentas comuns de coleta: conexão, cache, avisos, datas e valores. Também descreve o formato dos arquivos estaduais. |
| `sapl.py` | Acesso à API do **SAPL**: sessão, paginação e formato das matérias. |
| `pncp.py` | Busca contratos e atas no **PNCP** (Portal Nacional de Contratações Públicas), para as Assembleias de RN, RR e SE. |

### Histórico e avisos

| Script | O que faz |
|---|---|
| `historico.py` | Registra **o que mudou em cada dia**, com a fonte. |
| `historico_ministros.py` | Compara duas coletas e diz **o que mudou nos ministros** e nos pedidos feitos a eles. O histórico, o e-mail e o RSS o usam. |
| `feeds.py` | Cria os **feeds RSS** do "Fique informado". |
| `resumo_email.py` | Monta o **e-mail com as mudanças** entre duas versões dos dados. Também é a leitura do git usada por histórico, RSS e avisos (`carregar`, com um só processo `git cat-file --batch`). |
| `assinaturas.py` | Envia os **avisos aos assinantes**, com e-mails criptografados. |
| `criar_chaves_email.py` | Cria o par de **chaves da criptografia** desses avisos. |
| `nomes_legados.py` | Converte **nomes antigos de campos** dos arquivos JSON para os atuais, usado ao ler versões anteriores. |

### Manutenção

| Script | O que faz |
|---|---|
| `conferir_dados.py` | Confere se o `gerar.py` **perdeu, alterou ou inventou** dados. |
| `contrato_apis.py` | Verifica se as **APIs externas ainda devolvem os campos** de que os coletores precisam. |
| `testar_endpoints.py` | Testa os **endereços listados em `ENDPOINTS.md`**. |
| `glossario_candidatos.py` | Sugere **termos para o glossário** do site. |

## 6. Por que há scripts genéricos e especializados

**A diferença está nas fontes.** Cada Casa publica os dados do seu jeito.

- **Genérico:** várias Casas usam o mesmo sistema, o SAPL (Interlegis), com a mesma API (`sapl.py`). Basta um código e uma lista de UF e endereço. Casos: `coletar_estaduais.py`, `coletar_prefeituras.py`, `coletar_governadores.py` e `coletar_vereadores_sapl.py`. Outra Casa com SAPL e dados completos costuma exigir só uma linha na lista.
- **Especializado:** a Casa tem sistema próprio, com outro formato (API própria, página HTML, planilha, CSV ou PDF), outra paginação, outro ritmo permitido e outra forma de saber o que mudou. Juntar tudo num script só criaria uma pilha de `if uf == ...`.

O que a separação traz:

1. **Falha isolada.** Se uma fonte muda ou sai do ar, as outras continuam. No workflow, cada UF fora do SAPL tem seu job, e uma lenta não segura as demais.
2. **Ajuste por fonte.** Cache, leitura incremental, pausas e prazo variam de um site para outro.
3. **Manutenção e teste.** Corrigir uma UF mexe em um arquivo, e cada uma pode ter teste e contrato próprios.

Para o especializado não virar cópia, o que é igual fica nas bases:

| O que é comum | Onde fica |
|---|---|
| Sessão HTTP, cache, avisos, datas e valores | `coleta_comum.py` |
| Ligação de nome a deputado, inclusive a regra própria de cada UF (`ESTRATEGIAS`) | `nucleo_identidades.py` |
| Ids estáveis | `ids.py` |
| CNPJ, CPF e nome de fornecedor | `nucleo_fornecedores.py` |
| Categorias de despesa | `regras_categorias_despesa.py` |
| Contratos no PNCP | `pncp.py` |
| API do SAPL | `sapl.py` |

**Contrato de saída.** Os coletores estaduais gravam em `dados/estaduais/<UF>/` no formato descrito no início de `coleta_comum.py`. Por isso a **especialização fica na coleta**: um único `gerar_estaduais.py` monta o site para todas as UFs, sem precisar conhecer o formato original de cada fonte.

```
fontes diferentes ──▶ coletores especializados ──▶ mesmo formato ──▶ um gerador
```

## 7. Ao criar ou mudar um script

Atualize este arquivo quando mudar um workflow, criar ou remover um script ou mudar quem chama quem. As regras para um coletor estadual novo estão no `CLAUDE.md` da raiz.
