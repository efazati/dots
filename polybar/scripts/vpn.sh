#!/bin/bash
# VPN for polybar: WireGuard (wg-quick configs in /etc/wireguard) and the
# NetworkManager VPNs, in one place.
#   vpn.sh          status: green shield + name when one is up, grey when none
#   vpn.sh --menu   rofi list; picking an active one brings it down, any other
#                   brings it up. wg-quick needs root, so sudo asks through a
#                   zenity password box (SUDO_ASKPASS): the old script ran plain
#                   sudo from a polybar click, where there is no terminal to
#                   type the password into, so connecting silently failed.
WG_DIR=/etc/wireguard
ASKPASS="$HOME/.config/polybar/scripts/askpass.sh"

wg_up()  { ip -o link show type wireguard 2>/dev/null | awk -F': ' '{print $2}'; }
# Tailscale counts as a VPN here: it used to sit in the network module as
# a lone "TS" that nobody could place.
ts_up()  { ip -4 -o addr show tailscale0 2>/dev/null | grep -q inet && echo Tailscale; }
nm_up()  { nmcli -t -f NAME,TYPE,STATE connection show --active 2>/dev/null | awk -F: '$2=="vpn"{print $1}'; }

status() {
  local up
  up=$( { wg_up; nm_up; ts_up; } | paste -sd"|" | sed "s/|/ · /g")
  if [ -n "$up" ]; then
    echo "%{F#A3D977}%{T5}"$''"%{T-} $up%{F-}"
  else
    echo "%{F#8B93A1}%{T5}"$''"%{T-}%{F-}"
  fi
}

menu() {
  local active rows pick kind name
  active=" $(wg_up | tr '\n' ' ') $(nm_up | tr '\n' ' ') "
  rows=$(
    for f in "$WG_DIR"/*.conf; do
      [ -e "$f" ] || continue
      n=$(basename "$f" .conf)
      [[ "$active" == *" $n "* ]] && m="●" || m=" "
      printf '%s  %s\twg\t%s\n' "$m" "$n" "$n"
    done 2>/dev/null
    nmcli -t -f NAME,TYPE connection show | awk -F: '$2=="vpn"{print $1}' | while read -r n; do
      [[ "$active" == *" $n "* ]] && m="●" || m=" "
      printf '%s  %s\tnm\t%s\n' "$m" "$n" "$n"
    done
    if command -v tailscale >/dev/null; then
      [ -n "$(ts_up)" ] && m="●" || m=" "
      printf '%s  %s\tts\tTailscale\n' "$m" "Tailscale"
    fi
  )
  # wg-quick configs are root-only; when the folder cannot be listed, ask once
  if ! ls "$WG_DIR"/*.conf >/dev/null 2>&1; then
    rows=$(SUDO_ASKPASS="$ASKPASS" sudo -A ls "$WG_DIR" 2>/dev/null | sed -n 's/\.conf$//p' | while read -r n; do
      [[ "$active" == *" $n "* ]] && m="●" || m=" "; printf '%s  %s\twg\t%s\n' "$m" "$n" "$n"; done; echo "$rows")
  fi
  pick=$(echo "$rows" | grep . | cut -f1 | rofi -dmenu -i -p "VPN" -format i -no-custom) || exit 0
  kind=$(echo "$rows" | grep . | sed -n "$((pick+1))p" | cut -f2)
  name=$(echo "$rows" | grep . | sed -n "$((pick+1))p" | cut -f3)
  if [ "$kind" = wg ]; then
    if [[ "$active" == *" $name "* ]]; then op=down; else op=up; fi
    if SUDO_ASKPASS="$ASKPASS" sudo -A wg-quick $op "$name" >/tmp/vpn-$USER.log 2>&1; then
      notify-send -t 2000 VPN "$name $op"
    else
      notify-send -u critical VPN "$name $op failed: $(tail -1 /tmp/vpn-$USER.log)"
    fi
  elif [ "$kind" = ts ]; then
    if [ -n "$(ts_up)" ]; then op=down; else op=up; fi
    tailscale $op >/tmp/vpn-$USER.log 2>&1 || SUDO_ASKPASS="$ASKPASS" sudo -A tailscale $op >/tmp/vpn-$USER.log 2>&1 \
      && notify-send -t 2000 VPN "Tailscale $op" || notify-send -u critical VPN "Tailscale $op failed: $(tail -1 /tmp/vpn-$USER.log)"
  else
    if [[ "$active" == *" $name "* ]]; then nmcli connection down "$name"; else nmcli connection up "$name"; fi \
      >/tmp/vpn-$USER.log 2>&1 || notify-send -u critical VPN "$(tail -1 /tmp/vpn-$USER.log)"
  fi
}

case "$1" in
  --menu) menu ;;
  *) status ;;
esac
