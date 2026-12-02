#!/bin/sh
# Build Ubuntu Touch's sensorfw (package sensorfw-qt5, 24.04-2.x) for the phone
# with the felix patches, in a noble arm64 container under qemu, and copy out
# the .debs.
#
# Inputs:  ~/dev/sensorfw-packaging     (git clone of packaging/sensorfw, branch ubports/24.04-2.x)
#          the upstream tarball         (downloaded in the container from
#                                        debian/ubports.source_location)
#          ~/dev/audio-xml/ubports-apt  (the phone's /etc/apt, extracted)
#          this directory's *.patch     (added to the end of debian/patches/series)
# Output:  ./out/*.deb
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
PKG=$HOME/dev/sensorfw-packaging
APT=$HOME/dev/audio-xml/ubports-apt
OUT=$HERE/out
mkdir -p "$OUT"

docker run --rm --platform linux/arm64 \
    -v "$PKG":/pkg:ro -v "$APT":/apt:ro -v "$HERE":/patches:ro -v "$OUT":/out \
    ubuntu:24.04 bash -euxc '
        cp /apt/etc/apt/sources.list.d/ubports.list /etc/apt/sources.list.d/
        cp /apt/etc/apt/preferences.d/ubports.pref /etc/apt/preferences.d/
        cp /apt/etc/apt/trusted.gpg.d/ubports.gpg /etc/apt/trusted.gpg.d/
        export DEBIAN_FRONTEND=noninteractive
        apt-get update
        apt-get install -y --no-install-recommends \
            build-essential devscripts equivs quilt curl ca-certificates
        mkdir /build && cd /build
        URL=$(head -1 /pkg/debian/ubports.source_location)
        curl -fsSL "$URL" -o src.tar.gz
        mkdir src && tar xzf src.tar.gz -C src --strip-components=1
        cd src
        # The upstream tarball has its own debian/ (with debian/compat); use
        # only the UBports packaging.
        rm -rf debian
        cp -a /pkg/debian .
        for p in /patches/*.patch; do
            cp "$p" debian/patches/felix-$(basename "$p")
            echo "felix-$(basename "$p")" >> debian/patches/series
        done
        export QUILT_PATCHES=debian/patches
        quilt push -a
        mk-build-deps -i -r -t "apt-get -y --no-install-recommends" debian/control
        export DEB_BUILD_OPTIONS="nocheck nodoc parallel=$(nproc)"
        dpkg-buildpackage -b -us -uc
        cp ../*.deb /out/
    '
ls -l "$OUT"
