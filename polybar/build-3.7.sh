#!/bin/bash
# How ~/.local/bin/polybar (3.7.2) was built: Ubuntu 22.04 ships only 3.5.7 and
# this machine has no passwordless sudo for the -dev packages, so it is built in
# an ubuntu:22.04 container (same libraries as the host) and only the binary copied.
#   docker run --rm -v "$PWD/out:/out" ubuntu:22.04 bash /out/build-3.7.sh
# then: cp out/polybar out/polybar-msg ~/.local/bin/  (via a .new + mv while it runs)
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq build-essential git cmake cmake-data pkg-config python3-sphinx python3-packaging libuv1-dev libcairo2-dev libxcb1-dev libxcb-util0-dev libxcb-randr0-dev libxcb-composite0-dev python3-xcbgen xcb-proto libxcb-image0-dev libxcb-ewmh-dev libxcb-icccm4-dev libxcb-xkb-dev libxcb-xrm-dev libxcb-cursor-dev libasound2-dev libpulse-dev libjsoncpp-dev libmpdclient-dev libcurl4-openssl-dev libnl-genl-3-dev i3-wm wget >/dev/null
cd /tmp && wget -q https://github.com/polybar/polybar/releases/download/3.7.2/polybar-3.7.2.tar.gz && tar xzf polybar-3.7.2.tar.gz
cd polybar-3.7.2 && mkdir build && cd build
cmake -DCMAKE_BUILD_TYPE=Release -DBUILD_DOC=OFF -DENABLE_I3=ON .. | grep -iE 'i3|jsoncpp'
make -j16 polybar polybar-msg >/dev/null
cp bin/polybar bin/polybar-msg /out/
/out/polybar -vvv 2>&1 | grep -i features
