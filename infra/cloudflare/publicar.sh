#!/usr/bin/env bash
# Publica o site na Cloudflare: dados no R2 (só o que mudou), páginas e funções no Pages.
# Ambiente: CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY,
# MB_R2_BUCKET, MB_PAGES_PROJETO e MB_PAGES_BRANCH.
set -euo pipefail

: "${MB_R2_BUCKET:?}" "${MB_PAGES_PROJETO:?}" "${MB_PAGES_BRANCH:?}"

# o wrangler acha wrangler.toml e functions/ a partir da pasta atual
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

resumo="${GITHUB_STEP_SUMMARY:-/dev/null}"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

pip install --quiet boto3

python infra/cloudflare/enviar_r2.py --pasta site/dados --prefixo dados/ | tee "$tmp/r2.txt"
cat "$tmp/r2.txt" >> "$resumo"

# as páginas vão sem site/dados (servido do R2 pela função); o _routes.json só vale na raiz do que é publicado
mkdir "$tmp/paginas"
tar -C site --exclude=./dados -cf - . | tar -C "$tmp/paginas" -xf -
cp functions/_routes.json "$tmp/paginas/_routes.json"

npx --yes wrangler@4 pages deploy "$tmp/paginas" \
  --project-name "$MB_PAGES_PROJETO" --branch "$MB_PAGES_BRANCH" --commit-dirty=true | tee "$tmp/deploy.txt"

{
  echo
  echo "Publicado ($MB_PAGES_BRANCH):"
  grep -oE 'https://[A-Za-z0-9.-]+\.pages\.dev' "$tmp/deploy.txt" | sort -u | sed 's/^/- /' \
    || echo "- URL não encontrada na saída do wrangler"
} >> "$resumo"
