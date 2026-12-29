#!/bin/bash
# Build mir-android2-platform (how Mir drives the panels through Android's composer)
# for arm64 with the patches in ./patches.
# Usage: ./build.sh [path-to-source]   (default: ~/dev/ubports-refs/mir-android2-platform)
# The source folder is only read: the build uses a copy of the commit below.
# Output: ./out (graphics-android2.so.16, felix-panel-power, install-fold.sh)
set -euo pipefail
SRC="$(realpath "${1:-$HOME/dev/ubports-refs/mir-android2-platform}")"
HERE="$(cd "$(dirname "$0")" && pwd)"
# The commit of the package on the phone (1.8.0~20260320103600.20~72f96d2)
COMMIT=${COMMIT:-72f96d2}
OUT="$HERE/out"
mkdir -p "$OUT"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
git -C "$SRC" archive --format=tar "$COMMIT" > "$WORK/src.tar"
tar xOf "$WORK/src.tar" debian/control > "$HERE/control"

docker build --network host --platform linux/arm64 -t mir-android2-build-arm64 "$HERE"
docker run --rm --platform linux/arm64 -e OWNER="$(id -u):$(id -g)" \
    -v "$WORK":/in:ro -v "$HERE/patches":/patches:ro -v "$OUT":/out \
    mir-android2-build-arm64 bash -euc '
        mkdir /build/src && cd /build/src
        tar xf /in/src.tar
        for p in /patches/*.patch; do patch -p1 < "$p"; done
        DEB_BUILD_OPTIONS="nocheck parallel=$(nproc)" dpkg-buildpackage -b -us -uc -d
        install -m 644 debian/mir1-platform-graphics-android2-16/usr/lib/*/mir1/server-platform/graphics-android2.so.16 /out/
        chown "$OWNER" /out/graphics-android2.so.16
    '
cp "$HERE/install-fold.sh" "$HERE/felix-panel-power" "$OUT/"
echo; (cd "$OUT" && md5sum graphics-android2.so.16 felix-panel-power)
