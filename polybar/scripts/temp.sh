#!/bin/bash
# CPU package temperature for polybar. Found by sensor name, not by path:
# hwmon numbers move between boots, and the fixed hwmon1 path in the old
# temperature modules pointed at the battery, so polybar disabled both.
for h in /sys/class/hwmon/hwmon*; do
  [ "$(cat $h/name)" = coretemp ] && t=$(( $(cat $h/temp1_input) / 1000 )) && break
done
[ -n "$t" ] || exit 0
if [ "$t" -ge 85 ]; then echo "%{F#EF6B73}%{T5}"$''"%{T-} ${t}°C%{F-}"
else echo "%{F#F5A65B}%{T5}"$''"%{T-}%{F-} ${t}°C"; fi
