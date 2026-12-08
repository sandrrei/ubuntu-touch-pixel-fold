#!/bin/bash
# Build lomiri-system-compositor-spinner (arm64) for felix with the patch in this folder.
# Usage: ./build.sh [lomiri-system-compositor source, branch ubports/24.04-2.x, patch applied]
#        (default: ~/dev/ubports-refs/lsc-24.04-2.x)
set -euo pipefail
SRC="$(realpath "${1:-$HOME/dev/ubports-refs/lsc-24.04-2.x}")"
HERE="$(cd "$(dirname "$0")" && pwd)"
cp "$SRC/debian/control" "$HERE/control"
docker build --platform linux/arm64 -t lsc-build-arm64 "$HERE"
docker run --rm --platform linux/arm64 -u "$(id -u):$(id -g)" -v "$SRC":/src lsc-build-arm64 bash -c '
  set -e
  cmake -S /src -B /src/build-felix -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr
  cmake --build /src/build-felix --target lomiri-system-compositor-spinner -j"$(nproc)"
  strip --strip-unneeded /src/build-felix/bin/lomiri-system-compositor-spinner
'
ls -la "$SRC/build-felix/bin/lomiri-system-compositor-spinner"
