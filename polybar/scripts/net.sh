#!/bin/bash
# Network for polybar, compact however many networks are up.
#   - every physical interface with an address gets an icon and a short name
#     (Wi-Fi name, "LAN", "USB"); only the one the default route uses is
#     bright and carries the live speeds, the others are dimmed
#   - "physical" = has /sys/class/net/<if>/device, which leaves out docker,
#     bridges, calico, tailscale and VPNs without a list to maintain
#   - Tailscale is shown by vpn.sh, with the other VPNs
#   - click: show IP addresses (polybar has no hover, so details sit behind a
#     click instead of always taking room)
# Speeds use a monospace font and fixed width so the bar does not jitter.
DIM="#8B93A1"; DOWN="#A3D977"; UP="#6CB6FF"; ON="#A3D977"
FLAG="${XDG_RUNTIME_DIR:-/tmp}/polybar-net-details"
if [ "$1" = "--toggle" ]; then
  [ -e "$FLAG" ] && rm -f "$FLAG" || touch "$FLAG"
  exit 0
fi
human() {  # bytes/s -> "12K ", "1.4M": left-aligned, padded after
  awk -v b="$1" 'BEGIN{ if (b<1024*1024) v=sprintf("%dK", b/1024); else v=sprintf("%.1fM", b/1048576); printf "%-4s", v }'
}
label() {  # interface -> icon<TAB>short name
  local i=$1 n
  if [ -d /sys/class/net/$i/wireless ]; then
    n=$(iwgetid -r "$i" 2>/dev/null); [ -n "$n" ] || n="Wi-Fi"
    [ ${#n} -gt 14 ] && n="${n:0:13}…"
    printf '%s\t%s' $'' "$n"
  elif [[ "$i" == enx* || "$(readlink -f /sys/class/net/$i/device)" == *usb* ]]; then
    printf '%s\t%s' $'' "USB"
  else
    printf '%s\t%s' $'' "LAN"
  fi
}
prev_if=""; prev_rx=0; prev_tx=0
while true; do
  def=$(ip route show default 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="dev"){print $(i+1); exit}}')
  details=0; [ -e "$FLAG" ] && details=1
  out=""
  for d in /sys/class/net/*; do
    i=${d##*/}
    [ -e "$d/device" ] || continue
    ip4=$(ip -4 -o addr show "$i" 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -1)
    [ -n "$ip4" ] || continue
    IFS=$'\t' read -r icon name <<<"$(label "$i")"
    extra=""; [ $details = 1 ] && extra=" %{F$DIM}$ip4%{F-}"
    if [ "$i" = "$def" ]; then
      out="%{F$ON}%{T5}$icon%{T-}%{F-} $name$extra$out"
    else
      out="$out   %{F$DIM}%{T5}$icon%{T-} $name%{F-}$extra"
    fi
  done
  if [ -z "$def" ] || [ -z "$out" ]; then
    echo "%{F#EF6B73}%{T5}"$''"%{T-} offline%{F-}"; sleep 3; continue
  fi
  rx=$(cat /sys/class/net/$def/statistics/rx_bytes); tx=$(cat /sys/class/net/$def/statistics/tx_bytes)
  if [ "$def" = "$prev_if" ]; then dn=$(( (rx-prev_rx)/2 )); un=$(( (tx-prev_tx)/2 )); else dn=0; un=0; fi
  prev_if=$def; prev_rx=$rx; prev_tx=$tx
  speeds="%{F$DOWN}%{T5}"$''"%{T-}%{F-}%{T8} $(human $dn)%{T-} %{F$UP}%{T5}"$''"%{T-}%{F-}%{T8} $(human $un)%{T-}"
  ts=""
  ip -4 -o addr show tailscale0 2>/dev/null | grep -q inet && ts="  %{F$ON}%{T5}"$''"%{T-}%{F-}%{F$DIM} TS%{F-}"
  # the default network first, its speeds right after it, then the others
  first=${out%%   *}; rest=""; [ "$first" != "$out" ] && rest="   ${out#*   }"
  echo "$first  $speeds$rest"
  sleep 2
done
