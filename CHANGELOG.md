# CHANGELOG

Só mudanças de comportamento: o que o site ou a coleta passa a fazer diferente. De onde vem cada dado está no registro (`fontes/*.yaml`, `ENDPOINTS.md`). As entradas anteriores à reconstrução estão em `docs/historico_changelog.md`.

## Verba do CE sem categoria falsa (2026-12-09)

- A verba de desempenho dos deputados do Ceará deixa de usar o histórico do empenho como categoria (dava quase uma categoria por lançamento). A fonte não publica categoria: o gasto aparece como "sem detalhe" e o histórico continua na descrição do lançamento.

## Reconstrução do projeto (2026-12-08)

- **Base em JSON Lines na branch `dados`.** A coleta grava registros tipados por entidade e ano (`python -m coleta`), só o robô commita na `dados`, e o código deixa de receber commits de dados.
- **Tipos.** Os registros são validados e normalizados na entrada (documento, nome, data, valor); o front tem os tipos conferidos com `tsc`.
- **Eventos.** O Histórico, os feeds e os e-mails saem dos eventos do dia, calculados entre a base anterior e a nova.
- **Fatias.** O site gerado agrupa os dados por pessoa em fatias, para ter menos arquivos.
- **Cloudflare.** O site passa a ser publicado em https://minha-bancada.pages.dev, com os dados no R2.
- **Documentação.** `ENDPOINTS.md`, `DADOS_POR_ESTADO.md` e partes de `DADOS_FALTANTES.md` e do Mapa dos dados são gerados do registro. Assembleia nova começa com `python -m coleta novo-estado`.
