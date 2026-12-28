#!/bin/bash
# Build qtmir (Mir 1 / Qt 5 variant, the one Ubuntu Touch 24.04-2.x uses) for arm64.
# Usage: ./build-qtmir.sh [path-to-qtmir-source]   (default: ~/dev/ubports-refs/qtmir)
set -euo pipefail
SRC="$(realpath "${1:-$HOME/dev/ubports-refs/qtmir}")"
HERE="$(cd "$(dirname "$0")" && pwd)"
# Ubuntu Touch 24.04-2.x uses the Mir 1 / Qt 5 variant only. Drop the Mir 2 and
# Qt 6 build-deps (the 24.04-2.x repo does not carry Mir >= 2.25 for arm64).
grep -v -E '^ +(libmir(al|common|core|oil|server|wayland)-dev|qt6-|lib[a-z-]*qt6[a-z-]*-dev)' \
    "$SRC/debian/control" > "$HERE/control"
docker build --network host --platform linux/arm64 -t qtmir-build-arm64 "$HERE"
docker run --rm --platform linux/arm64 -u "$(id -u):$(id -g)" -v "$SRC":/src qtmir-build-arm64 bash -c '
  set -e
  cmake -S /src -B /src/build-felix -DWITH_CONTENTHUB=ON -DCMAKE_BUILD_TYPE=RelWithDebInfo \
        -DCMAKE_INSTALL_PREFIX=/usr -DBUILD_TESTING=OFF -DCMAKE_COMPILE_WARNING_AS_ERROR=OFF
  cmake --build /src/build-felix -j"$(nproc)"
  DESTDIR=/src/build-felix/install cmake --install /src/build-felix
'
echo "Built files:"
find "$SRC/build-felix/install" -name '*.so*' -type f
