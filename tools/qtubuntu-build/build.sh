#!/bin/bash
# Build qtubuntu (the plugin that connects Qt applications to Lomiri) for arm64
# with the patches in ./patches, for Qt 5 and Qt 6.
# Usage: ./build.sh [path-to-qtubuntu-source]   (default: ~/dev/ubports-refs/qtubuntu)
# The source folder is only read: the build uses a copy of the commit below.
# Output: ./out (both plugins, versions.txt, install-fold.sh)
set -euo pipefail
SRC="$(realpath "${1:-$HOME/dev/ubports-refs/qtubuntu}")"
HERE="$(cd "$(dirname "$0")" && pwd)"
# The commit of the package on the phone (0.66~20260611093408.21~b4f0209)
COMMIT=${COMMIT:-b4f0209}
OUT="$HERE/out"
mkdir -p "$OUT"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
git -C "$SRC" archive --format=tar "$COMMIT" > "$WORK/src.tar"
tar xOf "$WORK/src.tar" debian/control > "$HERE/control"

docker build --network host --platform linux/arm64 -t qtubuntu-build-arm64 "$HERE"
docker run --rm --platform linux/arm64 -e OWNER="$(id -u):$(id -g)" \
    -v "$WORK":/in:ro -v "$HERE/patches":/patches:ro -v "$OUT":/out \
    qtubuntu-build-arm64 bash -euc '
        mkdir /build/src && cd /build/src
        tar xf /in/src.tar
        for p in /patches/*.patch; do patch -p1 < "$p"; done
        DEB_BUILD_OPTIONS="nocheck parallel=$(nproc)" dpkg-buildpackage -b -us -uc -d
        L=/usr/lib/aarch64-linux-gnu
        for q in 5 6; do
            # the file in the package tree is stripped already
            f=$(find debian/qtubuntu-android debian/qtubuntu-qt6 -path "*/qt$q/plugins/platforms/libqpa-ubuntumirclient.so")
            [ -n "$f" ]
            install -m 644 "$f" "/out/libqpa-ubuntumirclient-qt$q.so"
        done
        # the plugin uses private Qt functions: it fits only the Qt it was built with
        for q in 5 6; do
            echo "qt$q $(basename "$(readlink -f $L/libQt${q}Gui.so.$q)" | sed "s/.*\.so\.//")"
        done > /out/versions.txt
        chown "$OWNER" /out/*
    '
cp "$HERE/install-fold.sh" "$OUT/"
echo; echo "Built with:"; cat "$OUT/versions.txt"
(cd "$OUT" && md5sum *.so)
