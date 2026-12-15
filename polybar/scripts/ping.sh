#!/bin/bash
# Latency to 1.1.1.1 for polybar. TCP connect time, not ICMP: ping got no
# reply on this network and the module printed an empty pill.
t=$(curl -o /dev/null -s -m 3 -w '%{time_connect}' https://1.1.1.1 2>/dev/null)
ms=$(awk -v t="$t" 'BEGIN{printf "%d", t*1000}')
if [ -z "$t" ] || [ "$ms" -eq 0 ]; then
  echo "%{F#EF6B73}offline%{F-}"
elif [ "$ms" -ge 150 ]; then
  echo "%{F#EF6B73}${ms}ms%{F-}"
elif [ "$ms" -ge 60 ]; then
  echo "%{F#F0C674}${ms}ms%{F-}"
else
  echo "%{F#A3D977}${ms}ms%{F-}"
fi
