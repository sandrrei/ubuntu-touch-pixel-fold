#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Makes out/felix-vowifi.tar.gz: these scripts, swu_emulator.py from SWu-IKEv2 at
# a fixed commit, and the Python libraries it needs for the phone (arm64,
# Python 3.12, Ubuntu Touch 24.04), so nothing is installed on the phone.
# Needs git, python3 with pip, and network.
set -e
cd "$(dirname "$0")"
COMMIT=bf5d258
ARCH=${ARCH:-aarch64}
rm -rf work/felix-vowifi; mkdir -p work out
[ -d work/SWu-IKEv2 ] || git clone https://github.com/fasferraz/SWu-IKEv2 work/SWu-IKEv2
git -C work/SWu-IKEv2 checkout -q "$COMMIT"
D=work/felix-vowifi; mkdir -p $D
cp run.sh README.md ./*.py $D/
cp work/SWu-IKEv2/swu_emulator.py $D/
cp work/SWu-IKEv2/LICENSE $D/LICENSE.GPL-3.0
python3 -m pip install --quiet --target $D/vendor --only-binary=:all: --no-compile \
  --platform "manylinux2014_$ARCH" --platform "manylinux_2_28_$ARCH" --platform "manylinux_2_34_$ARCH" \
  --python-version 3.12 --implementation cp --abi cp312 --abi abi3 --abi none \
  pycryptodome==4.8.0 cryptography==51.0.1 cffi==2.1.1
tar --owner=0 --group=0 -C work -czf out/felix-vowifi.tar.gz felix-vowifi
ls -l out/felix-vowifi.tar.gz
