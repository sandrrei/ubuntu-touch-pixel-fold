#!/bin/bash
# Builds out/umtprd for the phone. Needs git and gcc-aarch64-linux-gnu.
set -e
cd "$(dirname "$0")"
COMMIT=c79faa212108cce4909ab28dfafe6abca82d2d1c   # tag umtprd-2.0.0
[ -d src ] || git clone https://github.com/viveris/uMTP-Responder src
git -C src fetch -q --tags
git -C src checkout -qf "$COMMIT"
for p in patches/*.patch; do git -C src apply "../$p"; done
make -C src clean >/dev/null
make -C src -j"$(nproc)" CC=aarch64-linux-gnu-gcc LDFLAGS="-static -s"
mkdir -p out && cp src/umtprd out/
file out/umtprd
