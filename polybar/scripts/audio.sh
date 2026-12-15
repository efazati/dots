#!/bin/bash
# Speaker for polybar: which output is playing, its volume, and switching
# outputs from the bar itself, so pavucontrol is only for the rare case.
#   audio.sh           tail mode for polybar: prints on every PulseAudio change
#   audio.sh --menu    rofi list of outputs; the pick becomes default and every
#                      playing stream moves to it (default alone only affects
#                      streams started later, which is why switching used to
#                      need the mixer)
#   audio.sh --up|--down|--mute
STEP=5
MAX=100

name_of() {
  local d
  d=$(pactl list sinks | awk -v s="$1" '/^\tName: /{n=$2} /^\tDescription: /{if(n==s){sub(/^\tDescription: /,""); print; exit}}')
  case "$d" in
    "Built-in Audio Analog Stereo") echo "Laptop" ;;
    *HDMI*|*DisplayPort*) echo "Monitor" ;;
    *) echo "$d" ;;
  esac
}

print() {
  local sink vol mute icon name
  sink=$(pactl get-default-sink)
  vol=$(pactl get-sink-volume @DEFAULT_SINK@ | grep -o '[0-9]*%' | head -1)
  mute=$(pactl get-sink-mute @DEFAULT_SINK@ | awk '{print $2}')
  name=$(name_of "$sink")
  case "$sink" in bluez_*) icon=$'' ;; *) icon=$'' ;; esac
  # muted: a red crossed speaker on a red underline, so it reads at a glance
  # rather than as one more grey label
  if [ "$mute" = "yes" ]; then
    echo "%{u#EF6B73}%{+u}%{F#EF6B73}%{T5}"$'\uf026'"%{T-} ✕%{F-} %{F#5C6370}$name%{F-}%{-u}"
  else
    echo "%{F#6CB6FF}%{T5}$icon%{T-}%{F-} $name $vol"
  fi
}

menu() {
  local cur rows pick sink
  cur=$(pactl get-default-sink)
  rows=$(pactl list short sinks | awk '{print $2}' | while read -r s; do
    mark="   "; [ "$s" = "$cur" ] && mark="●  "
    echo "$mark$(name_of "$s")	$s"
  done)
  pick=$(echo "$rows" | cut -f1 | rofi -dmenu -i -p "Speaker" -format i -no-custom) || exit 0
  sink=$(echo "$rows" | sed -n "$((pick+1))p" | cut -f2)
  [ -n "$sink" ] || exit 0
  pactl set-default-sink "$sink"
  pactl list short sink-inputs | awk '{print $1}' | while read -r i; do
    pactl move-sink-input "$i" "$sink"
  done
}

case "$1" in
  --menu) menu ;;
  --mute) pactl set-sink-mute @DEFAULT_SINK@ toggle ;;
  --down) pactl set-sink-volume @DEFAULT_SINK@ -${STEP}% ;;
  --up)
    # never past 100%: pactl would happily go to 150 and distort
    v=$(pactl get-sink-volume @DEFAULT_SINK@ | grep -o '[0-9]*%' | head -1 | tr -d %)
    if [ $((v + STEP)) -ge $MAX ]; then pactl set-sink-volume @DEFAULT_SINK@ ${MAX}%
    else pactl set-sink-volume @DEFAULT_SINK@ +${STEP}%; fi ;;
  *)
    print
    pactl subscribe 2>/dev/null | grep --line-buffered -E "'change' on (sink|server)|'(new|remove)' on sink " | while read -r _; do
      print
    done ;;
esac
