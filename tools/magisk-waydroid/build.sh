#!/bin/sh
# Build Magisk's native binaries (v31.1) with the Waydroid Zygisk patch.
#
# Output: ./out/<abi>/magisk (arm64-v8a: magisk and libzygisk for 64-bit,
# armeabi-v7a: magisk32), to replace the binaries in the felix-magisk
# overlay. The Magisk app stays the official one (same version code).
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=$HERE/out
mkdir -p "$OUT"
docker run --rm --platform linux/amd64 -v "$HERE":/patches:ro -v "$OUT":/out \
    ubuntu:24.04 bash -euxc '
        export DEBIAN_FRONTEND=noninteractive
        apt-get update
        apt-get install -y --no-install-recommends python3 git ca-certificates curl xz-utils file build-essential
        git clone --depth 1 -b v31.1 --recurse-submodules --shallow-submodules \
            https://github.com/topjohnwu/Magisk.git /src
        cd /src
        python3 /patches/patch_daemon.py native/src/core/daemon.rs
        git diff --stat
        export ANDROID_HOME=/sdk; mkdir -p /sdk
        ./build.py ndk
        ./build.py -r native
        cp -a native/out/arm64-v8a native/out/armeabi-v7a /out/
        file /out/*/magisk
    '
md5sum "$OUT"/*/magisk
