#!/bin/bash
# Build obexd (arm64) for felix: upstream BlueZ at the version Ubuntu Touch
# ships (5.85), configured like the Debian/Ubuntu package for obexd
# (--with-phonebook=ebook), with the patches in this folder.
# Usage: ./build.sh [version]   -> out/obexd  (default version 5.85)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VER="${1:-5.85}"
mkdir -p "$HERE/out"
docker build --platform linux/arm64 -t obexd-build-arm64 "$HERE"
docker run --rm --platform linux/arm64 -u "$(id -u):$(id -g)" -e VER="$VER" -v "$HERE":/work obexd-build-arm64 bash -c '
  set -e
  rm -rf /tmp/b && mkdir /tmp/b && cd /tmp/b
  git clone -q --depth 1 --branch "$VER" https://github.com/bluez/bluez.git src && cd src
  echo "bluez $VER" | tee /work/out/VERSION
  for p in /work/*.patch; do echo "applying $(basename "$p")"; patch -p1 --no-backup-if-mismatch < "$p"; done
  ./bootstrap >/dev/null
  ./configure --prefix=/usr --libexecdir=/usr/libexec --sysconfdir=/etc --localstatedir=/var \
      --enable-obex --with-phonebook=ebook \
      --disable-systemd --disable-manpages --disable-cups --disable-mesh --disable-midi \
      --disable-btpclient --disable-tools --disable-monitor --disable-udev --disable-client \
      --disable-a2dp --disable-avrcp --disable-network --disable-hid --disable-hog >/dev/null
  # generated headers (builtin.h, lib/bluetooth/*.h links) come from BUILT_SOURCES
  BS=$(printf "print-bs:\n\t@echo \$(BUILT_SOURCES)\n" | make -s -f Makefile -f - print-bs)
  make -j"$(nproc)" $BS
  make -j"$(nproc)" obexd/src/obexd
  strip --strip-unneeded obexd/src/obexd
  cp obexd/src/obexd /work/out/obexd
'
ls -la "$HERE/out/obexd"; cat "$HERE/out/VERSION"
