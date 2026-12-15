#!/bin/bash
# Other time zones for polybar. The local zone (Dublin) is the centre clock,
# so it is not repeated here. Each city carries a sun or moon, so whether
# someone is awake reads without doing the arithmetic.
#   click: compact (codes only) <-> full (adds the weekday when it differs)
FLAG="${XDG_RUNTIME_DIR:-/tmp}/polybar-tz-full"
if [ "$1" = "--toggle" ]; then [ -e "$FLAG" ] && rm -f "$FLAG" || touch "$FLAG"; exit 0; fi
today=$(date +%a)
out=""
for z in "PDT America/Los_Angeles" "EST America/New_York" "IR Asia/Tehran" "OM Asia/Muscat"; do
  set -- $z
  h=$(TZ=$2 date +%-H); t=$(TZ=$2 date +%H:%M); d=$(TZ=$2 date +%a)
  if [ "$h" -ge 7 ] && [ "$h" -lt 20 ]; then icon="%{F#F5C26B}"$''"%{F-}"; else icon="%{F#7F8CB3}"$''"%{F-}"; fi
  day=""; [ -e "$FLAG" ] && [ "$d" != "$today" ] && day=" %{F#8B93A1}$d%{F-}"
  out+="%{T5}$icon%{T-} %{F#8B93A1}$1%{F-} $t$day    "
done
echo "${out%    }"
