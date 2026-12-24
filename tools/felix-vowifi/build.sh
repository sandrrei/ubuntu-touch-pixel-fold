#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Puts together what the phone needs. Nothing here is compiled; the two
# libraries come from ../ofono-ext-shannon/build.sh and telepathy/build.sh.
#
#   ./build.sh                     out/vowifi-kit/ (install.sh for a running phone)
#   ./build.sh --overlay SYSTEM    the same files into the overlay of an image,
#                                  SYSTEM = google-felix/overlay/system
#
# SWu-IKEv2 (GPL-3.0) at a fixed commit and the Python libraries (arm64, Python
# 3.12, Ubuntu Touch 24.04) are downloaded, not kept in git. Needs git, python3
# with pip, and network the first time.
set -euo pipefail
cd "$(dirname "$0")"
COMMIT=bf5d258
ARCH=${ARCH:-aarch64}
EXT=../ofono-ext-shannon/out/shannonext.so
TP=telepathy/out/felix-tp-wifi.so
SERVICE="felix-vowifid worker.py proto.py power.py felix-tunnel.py felix-swu.py imsesp.py imsreg.py sip-call.py voice.py audio.py"
grep -q "Wi-Fi is back" $EXT 2>/dev/null || { echo "$EXT is missing or older than 0.9: run ../ofono-ext-shannon/build.sh"; exit 1; }
[ -f $TP ] || { echo "$TP is missing: run telepathy/build.sh"; exit 1; }

T=work/third-party
if [ ! -f $T/.done ]; then
  mkdir -p work; rm -rf $T; mkdir -p $T
  [ -d work/SWu-IKEv2 ] || git clone https://github.com/fasferraz/SWu-IKEv2 work/SWu-IKEv2
  git -C work/SWu-IKEv2 checkout -q "$COMMIT"
  cp work/SWu-IKEv2/swu_emulator.py $T/
  cp work/SWu-IKEv2/LICENSE $T/LICENSE.GPL-3.0
  python3 -m pip install --quiet --target $T/vendor --only-binary=:all: --no-compile \
    --platform "manylinux2014_$ARCH" --platform "manylinux_2_28_$ARCH" --platform "manylinux_2_34_$ARCH" \
    --python-version 3.12 --implementation cp --abi cp312 --abi abi3 --abi none \
    pycryptodome==4.8.0 cryptography==51.0.1 cffi==2.1.1
  rm -rf /vendor/Crypto/SelfTest /vendor/bin         # tests, not needed
  touch $T/.done
fi

if [ "${1:-}" = --overlay ]; then
  O=${2:?SYSTEM folder of the overlay}
  [ -f "$O/usr/libexec/felix/felix-volte" ] || { echo "$O is not the overlay of google-felix"; exit 1; }
  L=$O/usr/libexec/felix; S=$O/etc/systemd/system; Q=$O/usr/share/lomiri-system-settings/qml-plugins/cellular/Components
  LIB=$O/usr/lib/aarch64-linux-gnu
  mkdir -p "$L/vowifi" "$S/ofono.service.d" "$S/multi-user.target.wants" "$Q" "$LIB/ofono-sailfish/plugins"
  for f in $SERVICE; do cp $f "$L/vowifi/$f"; done
  mkdir -p "$L/vowifi/vendor"; cp -r $T/vendor/. "$L/vowifi/vendor/"; cp $T/swu_emulator.py $T/LICENSE.GPL-3.0 "$L/vowifi/"
  cp phone/felix-vowifi phone/felix-vowifi-diag phone/felix-telepathy-ofono "$L/"
  chmod 755 "$L/felix-vowifi" "$L/felix-vowifi-diag" "$L/felix-telepathy-ofono"
  ln -sfn /usr/libexec/felix/felix-vowifi "$O/usr/bin/felix-vowifi"
  cp phone/felix-vowifid.service phone/felix-vowifi-settings.path phone/felix-vowifi-settings.service "$S/"
  cp phone/61-felix-vowifi.conf "$S/ofono.service.d/"
  ln -sfn ../felix-vowifi-settings.path "$S/multi-user.target.wants/felix-vowifi-settings.path"
  cp phone/FelixWifiCalling.qml "$Q/"
  cp $EXT "$LIB/ofono-sailfish/plugins/shannonext.so"; cp $TP "$LIB/felix-tp-wifi.so"
  chmod 644 "$LIB/ofono-sailfish/plugins/shannonext.so" "$LIB/felix-tp-wifi.so"
  echo "Copied into $O. The edited system files (SingleSim.qml, felix.conf, the D-Bus"
  echo "service of telepathy-ofono, its AppArmor lines) are kept in that repository."
else
  K=out/vowifi-kit; mkdir -p out; rm -rf $K; mkdir -p $K/service
  cp $SERVICE vowifi-cli.py lte-ims.py run.sh $K/service/
  cp -r $T/vendor $T/swu_emulator.py $T/LICENSE.GPL-3.0 $K/service/
  cp phone/* $EXT $TP $K/
  chmod -R u+rwX,go+rX $K
  du -sh $K
fi
