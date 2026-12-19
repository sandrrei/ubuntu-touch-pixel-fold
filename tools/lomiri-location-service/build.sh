#!/bin/sh
# Build Ubuntu Touch's lomiri-location-service (24.04-2.x) for the phone with the felix
# patches, in a noble arm64 container under qemu (same way as tools/sensorfw), and copy
# out the .debs and the library.
#
# Inputs:  ~/dev/lomiri-location-service  (git clone of
#              https://gitlab.com/ubports/development/core/lomiri-location-service,
#              checked out at the commit the phone runs: its version ends in
#              "gbpf610d7" -> commit f610d7...; the clone has its own debian/)
#          ~/dev/audio-xml/ubports-apt   (the phone's /etc/apt, extracted)
#          this directory's *.patch      (applied with patch -p1)
# Output:  ./out/*.deb and ./out/liblomiri-location-service.so.3*
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
SRC=${LLS_SRC:-$HOME/dev/lomiri-location-service}
APT=$HOME/dev/audio-xml/ubports-apt
OUT=$HERE/out
mkdir -p "$OUT"

[ -d "$SRC/debian" ] || { echo "no $SRC/debian: clone the source first (see README)"; exit 1; }
echo "source: $(git -C "$SRC" log -1 --format='%h %s' 2>/dev/null || echo '?')"

docker run --rm --platform linux/arm64 \
    -v "$SRC":/src:ro -v "$APT":/apt:ro -v "$HERE":/patches:ro -v "$OUT":/out \
    ubuntu:24.04 bash -euxc '
        cp /apt/etc/apt/sources.list.d/ubports.list /etc/apt/sources.list.d/
        cp /apt/etc/apt/preferences.d/ubports.pref /etc/apt/preferences.d/
        cp /apt/etc/apt/trusted.gpg.d/ubports.gpg /etc/apt/trusted.gpg.d/
        export DEBIAN_FRONTEND=noninteractive
        apt-get update
        apt-get install -y --no-install-recommends \
            build-essential devscripts equivs patch ca-certificates
        mkdir /build && cp -a /src /build/src && cd /build/src
        rm -rf .git
        for p in /patches/*.patch; do
            patch -p1 --dry-run < "$p"
            patch -p1 < "$p"
        done
        mk-build-deps -i -r -t "apt-get -y --no-install-recommends" debian/control
        export DEB_BUILD_OPTIONS="nocheck nodoc parallel=$(nproc)"
        dpkg-buildpackage -b -us -uc
        cp ../*.deb /out/
        dpkg-deb -x "$(ls /build/liblomiri-location-service3_*.deb | head -1)" /build/lib
        cp -a /build/lib/usr/lib/*/liblomiri-location-service.so.3* /out/
    '
ls -l "$OUT"
# Check that the new code is inside: this line exists only in the patched provider.
strings "$OUT"/liblomiri-location-service.so.3.* 2>/dev/null | grep -q 'GPSD no data, enabling stream again' \
    && echo "OK: patched gpsd provider is in the library" \
    || echo "WARNING: patched string not found in the library"
