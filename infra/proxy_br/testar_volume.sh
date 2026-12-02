#!/usr/bin/env bash
# Dúvida 3 do plano: o bloqueio aparece depois de muitas requisições seguidas?
#   bash testar_volume.sh <url> [quantas=300] [pausa_s=1]
# Com SOCKS=127.0.0.1:1080 as requisições saem pelo túnel.
url=$1; n=${2:-300}; pausa=${3:-1}
[ -z "$url" ] && { echo "uso: $0 <url> [quantas] [pausa_s]"; exit 1; }
proxy=(); [ -n "$SOCKS" ] && proxy=(--socks5-hostname "$SOCKS")
declare -A conta
for i in $(seq 1 "$n"); do
  c=$(curl -s -m 20 -A "Mozilla/5.0" "${proxy[@]}" -o /dev/null -w "%{http_code}" "$url") || c="falha"
  conta[$c]=$(( ${conta[$c]:-0} + 1 ))
  [ "$c" != "200" ] && echo "req $i: $c"
  sleep "$pausa"
done
echo "resumo ($n requisições, pausa ${pausa}s):"
for c in "${!conta[@]}"; do echo "  $c: ${conta[$c]}"; done
