#!/bin/bash
# How ~/.local/bin/i3 (4.24) was built: Ubuntu 22.04 ships 4.20, which has no
# gaps. Built in an ubuntu:22.04 container (same libraries as the host):
#   docker run --rm -v "$PWD/out:/out" ubuntu:22.04 bash /out/build-4.24.sh
# then copy out/i3* to ~/.local/bin and `i3-msg restart`. To go back to the
# system i3: rm ~/.local/bin/i3* and restart (gaps lines must go first).
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq build-essential meson ninja-build pkg-config wget xz-utils libxcb1-dev libxcb-keysyms1-dev libpango1.0-dev libxcb-util0-dev libxcb-icccm4-dev libyajl-dev libstartup-notification0-dev libxcb-randr0-dev libev-dev libxcb-cursor-dev libxcb-xinerama0-dev libxcb-xkb-dev libxkbcommon-dev libxkbcommon-x11-dev libxcb-xrm-dev libxcb-shape0-dev perl >/dev/null
cd /tmp && wget -q https://i3wm.org/downloads/i3-4.24.tar.xz && tar xJf i3-4.24.tar.xz && cd i3-4.24
meson setup build -Ddocs=false -Dmans=false --buildtype=release >/dev/null
ninja -C build >/dev/null
cp build/i3 build/i3-msg build/i3bar build/i3-nagbar build/i3-config-wizard build/i3-input build/i3-dump-log /out/
/out/i3 --version
