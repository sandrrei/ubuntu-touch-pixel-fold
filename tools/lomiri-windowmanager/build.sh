#!/bin/sh
# Build only Lomiri's WindowManager QML plugin for the phone, with the felix patches, in a noble
# arm64 container under qemu (same way as tools/lomiri-launcher).
#
# Inputs:  ~/dev/lomiri                 (git clone; commit 0bd07c, the version on the phone)
#          ~/dev/audio-xml/ubports-apt  (the phone's /etc/apt, extracted)
# Output:  ./out/libwindowmanager-qml.so
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
SRC=${LOMIRI_SRC:-$HOME/dev/lomiri}
REV=${LOMIRI_REV:-0bd07c6}
APT=$HOME/dev/audio-xml/ubports-apt
OUT=$HERE/out
mkdir -p "$OUT"
git -C "$SRC" cat-file -e "$REV^{commit}" || { echo "STOP: commit $REV not in $SRC"; exit 1; }
rm -f "$OUT/libwindowmanager-qml.so"
# --network host: use the names service of the PC, the one of Docker can fail (VPN, new Wi-Fi)
docker run --rm --network host --platform linux/arm64 \
    -v "$SRC":/src:ro -v "$APT":/apt:ro -v "$HERE":/patches:ro -v "$OUT":/out \
    -e REV="$REV" ubuntu:24.04 bash -euxc '
        cp /apt/etc/apt/sources.list.d/ubports.list /etc/apt/sources.list.d/
        cp /apt/etc/apt/preferences.d/ubports.pref /etc/apt/preferences.d/
        cp /apt/etc/apt/trusted.gpg.d/ubports.gpg /etc/apt/trusted.gpg.d/
        export DEBIAN_FRONTEND=noninteractive
        apt-get update
        apt-get install -y --no-install-recommends \
            build-essential devscripts equivs git ca-certificates
        git config --global --add safe.directory "*"
        git clone -q --no-checkout /src /build && cd /build && git checkout -q "$REV"
        git log --oneline -1
        for p in /patches/*.patch; do git apply "$p"; done
        git diff --stat
        mk-build-deps -i -r -t "apt-get -y --no-install-recommends" debian/control
        eval "$(dpkg-buildflags --export=sh)"
        mkdir obj && cd obj
        cmake .. -DCMAKE_BUILD_TYPE=None -DCMAKE_INSTALL_PREFIX=/usr \
            -DCMAKE_INSTALL_LIBDIR=lib/aarch64-linux-gnu \
            -DCMAKE_INSTALL_LOCALSTATEDIR=/var \
            -DDISPLAYED_DISTRO_NAME="Ubuntu Touch" \
            -DENABLE_UBUNTU_ACCOUNTSSERVICE=ON -DNO_TESTS=ON
        make -j"$(nproc)" windowmanager-qml
        f=$(find . -name libwindowmanager-qml.so | head -1)
        strip --strip-unneeded -o /out/libwindowmanager-qml.so "$f"
    '
ls -l "$OUT/libwindowmanager-qml.so" && echo "BUILD OK: WindowManager"
