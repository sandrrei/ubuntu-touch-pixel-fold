#!/bin/bash
# Build felix-tp-wifi.so for arm64 (Ubuntu 24.04 container), into out/
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
docker run --rm --platform linux/arm64 -u 0 -v "$HERE":/src -w /src ubuntu:24.04 bash -c '
  set -e
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends g++ pkg-config qtbase5-dev >/dev/null
  mkdir -p out
  g++ -O2 -Wall -fPIC -shared -std=c++17 $(pkg-config --cflags Qt5Core) wifi-status.cpp -o out/felix-tp-wifi.so $(pkg-config --libs Qt5Core) -ldl
  strip out/felix-tp-wifi.so
  chown -R '"$(id -u):$(id -g)"' out
'
ls -l "$HERE/out"
