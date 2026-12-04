#!/bin/sh
# Build qtubuntu-camera (cameraplugin-aal) for the phone: Ubuntu Touch 24.04-2.x,
# arm64, in a noble container under qemu, with the felix patches applied.
#
# Inputs:  ~/dev/qtubuntu-camera        (git clone, main = ubports/24.04-2.x)
#          ~/dev/audio-xml/ubports-apt  (the phone's /etc/apt, extracted)
#          this directory's *.patch
# Output:  ./out/libaalcamera.so and ./out/*.deb
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
SRC=$HOME/dev/qtubuntu-camera
APT=$HOME/dev/audio-xml/ubports-apt
OUT=$HERE/out
mkdir -p "$OUT"

docker run --rm --platform linux/arm64 \
    -v "$SRC":/src:ro -v "$APT":/apt:ro -v "$HERE":/patches:ro -v "$OUT":/out \
    ubuntu:24.04 bash -euxc '
        cp /apt/etc/apt/sources.list.d/ubports.list /etc/apt/sources.list.d/
        cp /apt/etc/apt/preferences.d/ubports.pref /etc/apt/preferences.d/
        cp /apt/etc/apt/trusted.gpg.d/ubports.gpg /etc/apt/trusted.gpg.d/
        export DEBIAN_FRONTEND=noninteractive
        apt-get update
        apt-get install -y --no-install-recommends \
            build-essential devscripts equivs git ca-certificates
        cp -a /src /build && cd /build
        git config --global --add safe.directory "*"
        for p in /patches/*.patch; do
            # skip patches the source tree already has
            if git apply --reverse --check "$p" 2>/dev/null; then echo "already applied: $p"; else git apply "$p"; fi
        done
        git diff --stat
        mk-build-deps -i -r -t "apt-get -y --no-install-recommends" debian/control
        DEB_BUILD_OPTIONS="nocheck parallel=$(nproc)" dpkg-buildpackage -b -us -uc
        cp ../*.deb /out/
        cp debian/cameraplugin-aal/usr/lib/aarch64-linux-gnu/qt5/plugins/mediaservice/libaalcamera.so /out/
        dpkg-query -W libhybris-dev qtmultimedia5-dev > /out/build-deps.txt
    '
md5sum "$OUT/libaalcamera.so"
