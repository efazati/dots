#!/bin/bash
# Network for polybar, one pill: the interface the default route uses (Wi-Fi
# name or "LAN"), its IP dimmed, and live speeds in a fixed-width monospace
# font so the bar stops jittering as the numbers change. Tailscale is a small
# badge, not a second pill full of "0 KB/s".
# Replaces two internal/network modules bound to whichever two interfaces
# launch.sh happened to find, which showed raw names like wlp0s20f3.
DIM="#8B93A1"
FLAG="${XDG_RUNTIME_DIR:-/tmp}/polybar-net-details"
if [ "$1" = "--toggle" ]; then
  # polybar 3.5 has no hover or tooltips, so the IP waits behind a click
  [ -e "$FLAG" ] && rm -f "$FLAG" || touch "$FLAG"
  exit 0
fi; DOWN="#A3D977"; UP="#6CB6FF"
human() {  # bytes/s -> "12K ", "1.4M": left-aligned, padded after, so the
           # number sits on its arrow and the width still never changes
  awk -v b="$1" 'BEGIN{ if (b<1024*1024) v=sprintf("%dK", b/1024); else v=sprintf("%.1fM", b/1048576); printf "%-4s", v }'
}
prev_if=""; prev_rx=0; prev_tx=0
while true; do
  ifc=$(ip route show default 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="dev"){print $(i+1); exit}}')
  if [ -z "$ifc" ]; then
    echo "%{F#EF6B73}%{T5}"$''"%{T-} offline%{F-}"
    sleep 3; continue
  fi
  rx=$(cat /sys/class/net/$ifc/statistics/rx_bytes); tx=$(cat /sys/class/net/$ifc/statistics/tx_bytes)
  if [ "$ifc" = "$prev_if" ]; then d=$(( (rx-prev_rx)/2 )); u=$(( (tx-prev_tx)/2 )); else d=0; u=0; fi
  prev_if=$ifc; prev_rx=$rx; prev_tx=$tx
  ip4=$(ip -4 -o addr show $ifc | awk '{print $4}' | cut -d/ -f1 | head -1)
  if [ -d /sys/class/net/$ifc/wireless ]; then
    icon=$''; name=$(iwgetid -r 2>/dev/null); [ -n "$name" ] || name="Wi-Fi"
  else
    icon=$''; name="LAN"
  fi
  ipshow=""; [ -e "$FLAG" ] && ipshow=" %{F$DIM}$ip4%{F-}"
  ts=""
  ip link show tailscale0 2>/dev/null | grep -q "state UP\|UNKNOWN" && ip -4 -o addr show tailscale0 | grep -q inet \
    && ts="  %{F#A3D977}%{T5}"$''"%{T-} TS%{F-}"
  echo "%{F#A3D977}%{T5}$icon%{T-}%{F-} $name$ipshow  %{F$DOWN}%{T5}%{T-}%{F-}%{T8} $(human $d)%{T-} %{F$UP}%{T5}%{T-}%{F-}%{T8} $(human $u)%{T-}$ts"
  sleep 2
done
