#!/bin/bash
# How ~/.local/bin/i3lock (2.16) was built: Ubuntu 22.04 ships 2.13, which
# has no -k (keyboard layout in the ring). Built in an ubuntu:22.04 container
# (same libraries as the host), from the repo root:
#   docker run --rm -v "$PWD/i3:/src:ro" -v "$PWD/out:/out" ubuntu:22.04 bash /src/build-i3lock-2.16.sh
# then copy out/i3lock to ~/.local/bin. The distro's i3lock package stays
# installed: it owns /etc/pam.d/i3lock, without which no password is accepted.
# To go back: rm ~/.local/bin/i3lock.
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq build-essential meson ninja-build pkg-config wget ca-certificates xz-utils libpam0g-dev libcairo2-dev libev-dev libxcb1-dev libxcb-composite0-dev libxcb-dpms0-dev libxcb-image0-dev libxcb-randr0-dev libxcb-util0-dev libxcb-xinerama0-dev libxcb-xkb-dev libxcb-xrm-dev libxkbcommon-dev libxkbcommon-x11-dev >/dev/null
cd /tmp && wget -q https://i3wm.org/i3lock/i3lock-2.16.tar.xz && tar xJf i3lock-2.16.tar.xz && cd i3lock-2.16
meson setup build --buildtype=release >/dev/null
ninja -C build >/dev/null
cp build/i3lock /out/
/out/i3lock --version
/out/i3lock --help
