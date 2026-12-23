#!/bin/bash
# Do Not Disturb for dunst, in polybar.
#   dnd.sh           bell, or a red crossed bell with how many are held back
#   dnd.sh --toggle  pause/resume (right click; left opens the sidebar); on resume dunst shows what was held back
if [ "$1" = "--toggle" ]; then dunstctl set-paused toggle; exit 0; fi
if [ "$(dunstctl is-paused 2>/dev/null)" = "true" ]; then
  n=$(dunstctl count waiting 2>/dev/null)
  [ "${n:-0}" -gt 0 ] && n=" $n" || n=""
  echo "%{F#EF6B73}%{T5}"$''"%{T-}$n%{F-}"
else
  echo "%{F#8B93A1}%{T5}"$''"%{T-}%{F-}"
fi
