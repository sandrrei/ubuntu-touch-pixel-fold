#!/bin/sh
# Build only the network indicator service for the phone, with the felix patches, in a noble
# arm64 container under qemu (same way as tools/lomiri-system-settings).
#
# Inputs:  ~/dev/lomiri-indicator-network  (git clone; the commit the phone runs is taken from
#              its version, "...gbp72c6a1" -> 72c6a1, and fetched if it is missing)
#          ~/dev/audio-xml/ubports-apt     (the phone's /etc/apt, extracted)
# Output:  ./out/lomiri-indicator-network-service
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
SRC=${LIN_SRC:-$HOME/dev/lomiri-indicator-network}
REV=${LIN_REV:-72c6a1}
APT=$HOME/dev/audio-xml/ubports-apt
OUT=$HERE/out
mkdir -p "$OUT"
[ -d "$SRC/.git" ] || { echo "no $SRC: clone the source first (see README)"; exit 1; }
if ! git -C "$SRC" cat-file -e "$REV^{commit}" 2>/dev/null; then
    echo "fetching the history to find $REV"
    git -C "$SRC" fetch --unshallow origin '+refs/heads/*:refs/remotes/origin/*' ||
        git -C "$SRC" fetch origin '+refs/heads/*:refs/remotes/origin/*'
fi
git -C "$SRC" cat-file -e "$REV^{commit}" || { echo "STOP: commit $REV not found"; exit 1; }
echo "source: $(git -C "$SRC" log -1 --format='%h %ci %s' "$REV")"
rm -f "$OUT/lomiri-indicator-network-service"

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
            build-essential devscripts equivs patch git ca-certificates
        git config --global --add safe.directory "*"
        git clone -q --no-checkout /src /build/src && cd /build/src
        git fetch -q /src "+refs/remotes/origin/*:refs/remotes/up/*" && git checkout -q "$REV"
        for p in /patches/*.patch; do
            patch -p1 --dry-run < "$p"
            patch -p1 < "$p"
        done
        mk-build-deps -i -r -t "apt-get -y --no-install-recommends" debian/control
        grep -A20 "^override_dh_auto_configure" debian/rules || true
        mkdir b && cd b
        cmake .. -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_INSTALL_PREFIX=/usr \
            -DCMAKE_INSTALL_LIBEXECDIR=libexec -DCMAKE_INSTALL_SYSCONFDIR=/etc \
            -DCMAKE_INSTALL_LOCALSTATEDIR=/var \
            -DENABLE_TESTS=OFF -DENABLE_COVERAGE=OFF \
            -DENABLE_MECHANICD=ON -DENABLE_UBUNTU_COMPAT=ON -DENABLE_QT6=OFF ${LIN_CMAKE:-}
        make -j"$(nproc)" lomiri-indicator-network-service
        f=$(find . -type f -name lomiri-indicator-network-service | head -1)
        strip --strip-unneeded -o /out/lomiri-indicator-network-service "$f"
    '
ls -l "$OUT"
strings "$OUT/lomiri-indicator-network-service" | grep -q 'Several Wi-Fi interfaces' \
    && echo "BUILD OK: patched network indicator" || { echo "STOP: patched string not found"; exit 1; }
