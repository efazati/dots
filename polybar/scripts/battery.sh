#!/bin/bash
# Battery for polybar, read straight from sysfs.
# Why not polybar's internal/battery: 3.5.7 decides "charging" from the
# battery's status alone, and this System76 reports "Not charging" once it
# sits plugged in at its charge limit, which polybar shows as discharging.
# Being on the charger was then indistinguishable from running on battery.
# It also looks for an adapter named ADP1; here it is AC.
#
# Found by type, not by name: a desktop (arch) has no BAT0, and the one
# "Battery" it does have is the mouse (hidpp_battery_0, scope Device). A
# machine without a battery of its own prints nothing, which hides the
# module; reading a missing BAT0 gave "?" and a bash error on the bar.
bat= ac=
for d in /sys/class/power_supply/*; do
  [ "$(cat "$d/scope" 2>/dev/null)" = "Device" ] && continue
  case "$(cat "$d/type" 2>/dev/null)" in
    Battery) [ -z "$bat" ] && bat=$d ;;
    Mains)   [ -z "$ac" ] && ac=$d ;;
  esac
done
[ -n "$bat" ] || { echo; exit 0; }
cap=$(cat $bat/capacity 2>/dev/null || echo "?")
status=$(cat $bat/status 2>/dev/null)
online=$(cat $ac/online 2>/dev/null || echo 0)

# Low battery warning, once per step on the way down (20, 10, 5) and reset
# when the charger goes in. polybar runs this every 5 s, so it doubles as
# the watcher: no extra daemon to keep alive.
warned="${XDG_RUNTIME_DIR:-/tmp}/battery-warned"
if [ "$online" = "1" ] || [ "$status" = "Charging" ]; then
  rm -f "$warned"
elif [[ "$cap" =~ ^[0-9]+$ ]]; then
  last=$(cat "$warned" 2>/dev/null || echo 100)
  for step in 5 10 20; do
    if [ "$cap" -le "$step" ] && [ "$last" -gt "$step" ]; then
      urg=normal; [ "$step" -le 10 ] && urg=critical
      notify-send -u "$urg" -a Battery -i battery-caution "Battery ${cap}%" "Plug in the charger"
      echo "$step" > "$warned"
      break
    fi
  done
fi

if [ "$status" = "Charging" ]; then
  # charging: a green block, impossible to miss
  echo "%{B#2E7D32}%{F#FFFFFF}  %{T5}%{T-} ${cap}% %{F-}%{B-}"
elif [ "$online" = "1" ]; then
  # on the charger but not charging (full, or held at the charge limit)
  echo "%{F#A3D977}%{T5}%{T-} ${cap}%%{F-}"
else
  if ! [[ "$cap" =~ ^[0-9]+$ ]]; then icon=""; color=""
  elif [ "$cap" -lt 15 ]; then icon=""; color="#F53C3C"
  elif [ "$cap" -lt 35 ]; then icon=""; color="#FFA900"
  elif [ "$cap" -lt 60 ]; then icon=""; color=""
  elif [ "$cap" -lt 85 ]; then icon=""; color=""
  else icon=""; color=""
  fi
  if [ -n "$color" ]; then
    echo "%{F$color}%{T5}$icon%{T-} ${cap}%%{F-}"
  else
    echo "%{T5}$icon%{T-} ${cap}%"
  fi
fi
