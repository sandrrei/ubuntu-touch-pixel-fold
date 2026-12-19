#!/bin/sh
# Build only the Wi-Fi panel of Ubuntu Touch's lomiri-system-settings for the phone, with the
# felix patches, in a noble arm64 container under qemu (same way as tools/lomiri-location-service).
#
# Inputs:  ~/dev/lomiri-system-settings  (git clone of
#              https://gitlab.com/ubports/development/core/lomiri-system-settings;
#              the commit the phone runs is taken from its version, "...gbpaf0dc4" -> af0dc4)
#          ~/dev/audio-xml/ubports-apt   (the phone's /etc/apt, extracted)
#          this directory's *.patch      (applied with patch -p1)
# Output:  ./out/libLomiriWifiPanel.so
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
SRC=${LSS_SRC:-$HOME/dev/lomiri-system-settings}
REV=${LSS_REV:-af0dc4}
APT=$HOME/dev/audio-xml/ubports-apt
OUT=$HERE/out
mkdir -p "$OUT"

[ -d "$SRC/.git" ] || { echo "no $SRC: clone the source first (see README)"; exit 1; }
git -C "$SRC" cat-file -e "$REV^{commit}" || { echo "commit $REV not in $SRC: git -C $SRC fetch"; exit 1; }
echo "source: $(git -C "$SRC" log -1 --format='%h %ci %s' "$REV")"

docker run --rm --platform linux/arm64 \
    -v "$SRC":/src:ro -v "$APT":/apt:ro -v "$HERE":/patches:ro -v "$OUT":/out \
    -e REV="$REV" ubuntu:24.04 bash -euxc '
        cp /apt/etc/apt/sources.list.d/ubports.list /etc/apt/sources.list.d/
        cp /apt/etc/apt/preferences.d/ubports.pref /etc/apt/preferences.d/
        cp /apt/etc/apt/trusted.gpg.d/ubports.gpg /etc/apt/trusted.gpg.d/
        export DEBIAN_FRONTEND=noninteractive
        apt-get update
        apt-get install -y --no-install-recommends \
            build-essential devscripts equivs patch git ca-certificates
        git config --global --add safe.directory "*"
        git clone -q /src /build/src && cd /build/src && git checkout -q "$REV"
        for p in /patches/*.patch; do
            patch -p1 --dry-run < "$p"
            patch -p1 < "$p"
        done
        mk-build-deps -i -r -t "apt-get -y --no-install-recommends" debian/control
        mkdir b && cd b
        cmake .. -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_INSTALL_PREFIX=/usr \
            -DENABLE_LIBDEVICEINFO=ON -DENABLE_UBUNTU_ACCOUNTSSERVICE=ON -DENABLE_TESTS=OFF
        make -j"$(nproc)" LomiriWifiPanel
        f=$(find . -name libLomiriWifiPanel.so | head -1)
        strip --strip-unneeded -o /out/libLomiriWifiPanel.so "$f"     # ~400 KB instead of 5.6 MB
    '
ls -l "$OUT"
# Check that the new code is inside: this line exists only in the patched panel.
strings "$OUT"/libLomiriWifiPanel.so 2>/dev/null | grep -q 'Could not read the connection of' \
    && echo "OK: patched Wi-Fi panel" \
    || echo "WARNING: patched string not found in the library"
