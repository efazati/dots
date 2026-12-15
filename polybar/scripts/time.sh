#!/bin/bash
# The other time zones: dim label, bright time, spaces instead of "|".
out=""
for z in "PDT America/Los_Angeles" "EST America/New_York" "IE Europe/Dublin" "IR Asia/Tehran" "OM Asia/Muscat"; do
  set -- $z
  out+="%{F#8B93A1}$1%{F-} $(TZ=$2 date +%H:%M)   "
done
echo "${out%   }"
