# Comparador

Compara o site gerado pelo pipeline antigo com o do pipeline novo durante a execução paralela (fase 10 do
`plano_reconstrucao.md`).

## Regra

Compara contagem, ids, ligações e valores; ignora datas de coleta e ordem; tolerância 0 em ids e valores.

- **Contagem:** arquivos por pasta, antes e depois. Pasta em fatias (`fatias.json`) é desfeita: cada id conta como um arquivo.
- **Ids:** arquivos, campos e registros de lista (casados por `id`) que sumiram ou surgiram.
- **Valores:** número diferente é `valor numérico`; texto, booleano ou nulo diferente é `outro valor`. `10` e `10.0` são iguais.
- **Ligações:** para onde cada registro de fonte aponta (`nucleo/pessoas.json`, `nucleo/ligacoes.json`,
  `inabilitados_tcu.json`, `tribunais.json`): sumiu, nova ou mudou. Método e confiança aparecem nas diferenças da pasta `nucleo`.

## O que é ignorado

- Campos `coletadoEm`, `atualizadoEm`, `geradoEm` e `consultadoEm`.
- `meta.json` e `fatias.json` na raiz dos dados.
- A ordem das listas de objetos e das listas de linhas. Listas de valores simples (como `[método, confiança]`) mantêm a ordem.
- Arquivos que não são JSON.

## Como rodar

```bash
python -m conferir.comparar --antes <site antigo>/dados --depois site/dados --saida comparacao.md
```

Aceita a pasta `site` ou `site/dados`. O relatório tem um resumo por pasta e até 20 exemplos de cada diferença. Termina com 0
mesmo com diferenças.

## Conferência do site novo

```bash
PYTHONPATH=scripts python -m conferir --base base --site site/dados --saida conferencia.txt [--retrato <ligacoes.json>]
```

Confere o site contra a base (perdido, alterado, inventado, ligação, mudou desde o retrato) e conta os cortes de propósito.
`PYTHONPATH=scripts` é necessário enquanto módulos de `nucleo/` importarem de `scripts/`.
