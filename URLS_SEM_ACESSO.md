# URLs sem acesso que o projeto não usa mais

Histórico para quem for procurar outras fontes: cada URL abaixo não respondia a coletor automatizado e foi trocada por uma alternativa que já está em uso.

- Mover uma URL para cá no mesmo commit em que a alternativa entra (coletor, `ENDPOINTS.md` e `CHANGELOG.md`).
- Tirar a URL e o motivo de `DADOS_FALTANTES.md`, seção 1; o que a alternativa não cobre fica aqui e, se ainda for lacuna, nas seções 2 a 4 de lá.
- URL que ainda não tem alternativa em uso continua em `DADOS_FALTANTES.md`.

| URL antiga | Área e o que teria | Motivo (situação e datas) | Alternativa adotada | O que a alternativa não cobre | Abandonada em |
|---|---|---|---|---|---|
| `sapl.cl.df.gov.br` | Câmara Legislativa do DF: proposições e votações | o domínio não existe (DNS falha em todos os nós, 2026-12-01) | CKAN `https://dados.cl.df.gov.br/api/3/action/package_show?id=<dataset>` (verbas, gabinete, contratos, licitações) e API do PLE `https://ple.cl.df.gov.br/pleservico/api/public` (proposições) | votações; emendas por autor (CSV sem coluna de autor); remuneração por pessoa (só tabelas por cargo) | 2026-12-01 |
| `https://www.stj.jus.br/sites/portalp/Institucional/Ministros` | STJ: lista oficial de ministros | 403 / "Request Rejected" a cliente automatizado (2026-12-01) | `https://www.stj.jus.br/web/verMinistrosSTJ?parametro=1` | posse, indicação e nascimento, que seguem da Wikipédia | 2026-12-01 |
| `https://www.stm.jus.br/o-stm-stm/composicao-da-corte` | STM: lista oficial de ministros | 403 / "Request Rejected" a cliente automatizado (2026-12-01) | `https://www.stm.jus.br/institucional/conheca-o-superior-tribunal-militar/composicao-da-corte` | posse (a página só traz a data de nomeação), que segue da Wikipédia | 2026-12-01 |
| `eagendas.cgu.gov.br/api/v2` | CGU: agenda dos ministros | token gerado após login | ZIP mensal aberto `https://dadosabertos-download.cgu.gov.br/dados_e-agendas/dados_e-agendas.zip` (sem token) | Participantes (não gravados); atraso mensal (o ZIP é refeito uma vez por mês); só os últimos 12 meses | 2026-12-01 |
| `api.obrasgov.gestao.gov.br` | ObrasGov: obras paralisadas e inacabadas | 403 ou 503 (2026-12-01) | `https://api-publica.obrasgov.gestao.gov.br/obras/` (OpenAPI em `/obras/openapi.json`) | a fonte não traz autor: a obra não é ligada a político | 2026-12-01 |

## Alternativas testadas e descartadas (2026-12-01)

- Wikidata SPARQL como lista de ministros: STJ 4 de 33, TST 7 de 27 (1 desatualizado), TCU 1 de 9, STF com 7 aposentados e sem 3 atuais, STM sem item do cargo; resposta 429 com `Retry-After` de 120 s.
- Página `https://www.stj.jus.br/sites/portalp/Institucional/Composicao` do STJ: só presidente e vice.
- Leitura por `Range` do ZIP da CGU: depois de algumas leituras o WAF responde 405 com captcha; o coletor baixa o arquivo inteiro de uma vez.
