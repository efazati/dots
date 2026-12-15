#!/bin/sh
# Mark a primary output. Polybar's tray lives on the `top-primary` bar, which
# launch.sh only starts for the monitor xrandr flags as primary -- so if no
# output is primary there is no tray at all.
# Prefer an external monitor (docked); otherwise use the laptop panel.
for o in $(xrandr --query | awk '/ connected/ {print $1}'); do
    case "$o" in
        eDP*|LVDS*) laptop="${laptop:-$o}" ;;
        *)          external="${external:-$o}" ;;
    esac
done
target="${external:-$laptop}"
[ -n "$target" ] && exec xrandr --output "$target" --primary
