#!/bin/bash
# Build bluebinder (arm64) for felix with the patches in this folder.
# Source: the UBports package (apt-get source), or upstream mer-hybris/bluebinder
# at the same version if the repo has no sources.
# Usage: ./build.sh            -> out/bluebinder
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VER=1.0.20
mkdir -p "$HERE/out"
docker build --platform linux/arm64 -t bluebinder-build-arm64 "$HERE"
docker run --rm --platform linux/arm64 -u "$(id -u):$(id -g)" -e VER=$VER -v "$HERE":/work bluebinder-build-arm64 bash -c '
  set -e
  rm -rf /tmp/b && mkdir /tmp/b && cd /tmp/b
  if apt-get source bluebinder >/dev/null 2>&1; then
    cd bluebinder-*/; echo "source: UBports package $(basename "$PWD")"
  else
    git clone -q https://github.com/mer-hybris/bluebinder.git src && cd src && git checkout -q "$VER"
    echo "source: upstream mer-hybris/bluebinder $VER"
  fi
  for p in /work/*.patch; do echo "applying $(basename "$p")"; patch -p1 --no-backup-if-mismatch < "$p"; done
  make USE_SYSTEMD=1
  strip --strip-unneeded bluebinder
  cp bluebinder /work/out/bluebinder
'
ls -la "$HERE/out/bluebinder"
