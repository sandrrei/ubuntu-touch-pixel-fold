#!/bin/sh
# Build Ubuntu Touch's Mir 1.8 (package mir1, 24.04-2.x) for the phone with the
# felix patches, in a noble arm64 container under qemu, and copy out
# libmir1al.so.3 (MirAL, package libmir1al3) and the .debs.
#
# Inputs:  ~/dev/mir1                   (git clone of packaging/mir1, branch ubports/24.04-2.x)
#          ~/dev/mir-1.8.3.tar.gz       (https://github.com/MirServer/mir/archive/refs/tags/v1.8.3.tar.gz)
#          ~/dev/audio-xml/ubports-apt  (the phone's /etc/apt, extracted)
#          this directory's *.patch     (added to the end of debian/patches/series)
# Output:  ./out/libmir1al.so.3 and ./out/*.deb
#
# The whole package is built (miral links against mirserver), so this takes
# hours under qemu. Tests are off and LTO is disabled to keep it shorter.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
PKG=$HOME/dev/mir1
TARBALL=$HOME/dev/mir-1.8.3.tar.gz
APT=$HOME/dev/audio-xml/ubports-apt
OUT=$HERE/out
mkdir -p "$OUT"

docker run --rm --platform linux/arm64 \
    -v "$PKG":/pkg:ro -v "$TARBALL":/mir.tar.gz:ro -v "$APT":/apt:ro \
    -v "$HERE":/patches:ro -v "$OUT":/out \
    ubuntu:24.04 bash -euxc '
        cp /apt/etc/apt/sources.list.d/ubports.list /etc/apt/sources.list.d/
        cp /apt/etc/apt/preferences.d/ubports.pref /etc/apt/preferences.d/
        cp /apt/etc/apt/trusted.gpg.d/ubports.gpg /etc/apt/trusted.gpg.d/
        export DEBIAN_FRONTEND=noninteractive
        apt-get update
        apt-get install -y --no-install-recommends \
            build-essential devscripts equivs quilt git ca-certificates
        mkdir /build && cd /build
        mkdir mir1-1.8.3 && tar xzf /mir.tar.gz -C mir1-1.8.3 --strip-components=1
        cd mir1-1.8.3
        # The upstream tarball has its own debian/ (with debian/compat); use
        # only the UBports packaging.
        rm -rf debian
        cp -a /pkg/debian .
        for p in /patches/*.patch; do
            cp "$p" debian/patches/felix-$(basename "$p")
            echo "felix-$(basename "$p")" >> debian/patches/series
        done
        mk-build-deps -i -r -t "apt-get -y --no-install-recommends" debian/control
        export DEB_BUILD_OPTIONS="nocheck nodoc parallel=$(nproc)"
        export DEB_BUILD_PROFILES="noinsttest nodoc"
        export OVERRIDE_CONFIGURE_OPTIONS="-DMIR_LINK_TIME_OPTIMIZATION=OFF"
        dpkg-buildpackage -b -us -uc
        cp ../*.deb /out/
        dpkg-deb -x ../libmir1al3_*_arm64.deb /tmp/miral
        cp -L /tmp/miral/usr/lib/aarch64-linux-gnu/libmir1al.so.3 /out/
    '
md5sum "$OUT/libmir1al.so.3"
