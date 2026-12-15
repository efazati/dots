#!/bin/bash
# USD (mazaneh.net, toman) and BTC (CoinGecko) for polybar.
# The last good value is kept: a failed fetch used to print an empty pill.
# Each price carries the direction since the previous different value.
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/polybar-currency"
mkdir -p "$CACHE"
UA='Mozilla/5.0 (X11; Linux x86_64; rv:129.0) Gecko/20100101 Firefox/129.0'

fetch_usd() {
  curl -s -m 10 "https://mazaneh.net/en/currencyprice/USD" -H "User-Agent: $UA" \
    | grep -o '<h3>[0-9,]*</h3>' | head -n1 | sed 's/<[^>]*>//g; s/,//g'
}
fetch_btc() {
  curl -s -m 10 "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd" \
    | jq -r '.bitcoin.usd // empty' 2>/dev/null | cut -d. -f1
}
# keep: value in $CACHE/<name>, previous different value in <name>.prev
keep() {
  local name=$1 new=$2 cur
  cur=$(cat "$CACHE/$name" 2>/dev/null)
  if [[ "$new" =~ ^[0-9]+$ ]] && [ "$new" != "$cur" ]; then
    [ -n "$cur" ] && echo "$cur" > "$CACHE/$name.prev"
    echo "$new" > "$CACHE/$name"
  fi
}
show() {
  local name=$1 label=$2 v p arrow=""
  v=$(cat "$CACHE/$name" 2>/dev/null); p=$(cat "$CACHE/$name.prev" 2>/dev/null)
  [ -n "$v" ] || { printf '%%{F#8B93A1}%s –%%{F-}' "$label"; return; }
  if [ -n "$p" ]; then
    if [ "$v" -gt "$p" ]; then arrow=" %{F#A3D977}▲%{F-}"; elif [ "$v" -lt "$p" ]; then arrow=" %{F#EF6B73}▼%{F-}"; fi
  fi
  printf '%%{F#8B93A1}%s%%{F-} %s%s' "$label" "$(printf "%'d" "$v")" "$arrow"
}
keep usd "$(fetch_usd)"
keep btc "$(fetch_btc)"
echo "%{F#F5C26B}%{T5}"$''"%{T-}%{F-} $(show usd USD)   %{F#F5A65B}%{T5}"$''"%{T-}%{F-} $(show btc BTC)"
