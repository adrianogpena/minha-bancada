#!/usr/bin/env bash
# Testa os hosts das Assembleias que só respondem a IP brasileiro
# (DADOS_FALTANTES.md, seção 1.1; plano em docs/plano_saida_brasil.md).
# Saída: tabela em markdown. Com SOCKS=127.0.0.1:1080, cada host é testado
# também pelo túnel (coluna "proxy").
#   bash testar_hosts.sh                        # direto (na VPS: teste 0)
#   SOCKS=127.0.0.1:1080 bash testar_hosts.sh   # direto e pelo túnel

HOSTS=(
  "AP http://www.al.ap.gov.br"
  "AP http://www.al.ap.leg.br"
  "AP https://sapl.al.ap.leg.br/"
  "DF https://www.cl.df.gov.br/web/portal-transparencia"
  "DF https://sapl.cl.df.gov.br/api/parlamentares/legislatura/?page_size=1"
  "MA https://sistemas.al.ma.leg.br/transparencia/index.html"
  "MA https://www.al.ma.leg.br/sitealema/"
  "ES https://www.al.es.gov.br"
  "ES https://www3.al.es.gov.br/observatorio/"
  "MG https://www.almg.gov.br/transparencia/prestacao-de-contas/deputados/verba-indenizatoria/"
  "MG https://dadosabertos.almg.gov.br/api/v2"
  "RS https://www.al.rs.gov.br"
  "RS https://ww2.al.rs.gov.br"
  "SE https://aleselegis.al.se.leg.br/spl/parlamentar.aspx"
  "GO https://alegodigital.al.go.leg.br"
  "MT https://www.al.mt.gov.br"
  "MT https://almt.eloweb.net/servidores"
  "RR https://sapl.al.rr.leg.br"
  "RJ https://alerjln1.alerj.rj.gov.br/contlei.nsf/LeiOrdInt"
  "GO https://portal.al.go.leg.br/deputados"
  "BA https://albalegis.nopapercloud.com.br"
  "RR https://sapl.al.rr.leg.br/api/parlamentares/legislatura/?page_size=1"
  "RJ https://camara.rio"
  "MG https://www.cmbh.mg.gov.br"
  "RS https://www.camarapoa.rs.gov.br"
  "DOU https://www.in.gov.br/leiturajornal"
)

testar() {
  local saida
  saida=$(curl -sL -m 20 --retry 1 -A "Mozilla/5.0" "$@" -o /dev/null \
    -w "HTTP %{http_code}, %{size_download} bytes, %{time_total}s" 2>&1) \
    || saida="falha (curl $?)"
  echo "$saida"
}

pais_direto=$(curl -s -m 10 https://ipinfo.io/country)
echo "IP direto: $(curl -s -m 10 https://ipinfo.io/ip) (país: $pais_direto)"
if [ -n "$SOCKS" ]; then
  echo "IP pelo túnel: $(curl -s -m 10 --socks5-hostname "$SOCKS" https://ipinfo.io/ip) (país: $(curl -s -m 10 --socks5-hostname "$SOCKS" https://ipinfo.io/country))"
  echo
  echo "| UF | URL | direto | proxy |"
  echo "|---|---|---|---|"
else
  echo
  echo "| UF | URL | resultado |"
  echo "|---|---|---|"
fi

for linha in "${HOSTS[@]}"; do
  uf=${linha%% *}; url=${linha#* }
  if [ -n "$SOCKS" ]; then
    echo "| $uf | $url | $(testar "$url") | $(testar --socks5-hostname "$SOCKS" "$url") |"
  else
    echo "| $uf | $url | $(testar "$url") |"
  fi
done
