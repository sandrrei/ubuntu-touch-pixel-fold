#!/bin/sh
# make-payload.sh — assemble the felix-waydroid-magisk payload for the image.
#
# The payload (patched Magisk binaries, the Magisk APK and the PIF module) is
# NOT in git: it is binary and large. Run this after build.sh to produce it,
# then copy $DEST into:
#   google-felix/overlay/system/usr/share/felix/waydroid-magisk/
# which is read by /usr/libexec/felix/felix-waydroid-magisk at `enable` time.
#
# Usage: make-payload.sh <Magisk.apk> <PlayIntegrityFix.zip> [dest-dir]
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
APK=$1; PIF=$2
DEST=${3:-"$HERE/payload"}
OUT="$HERE/out"
[ -f "$OUT/arm64-v8a/magisk" ] || { echo "run build.sh first (no out/arm64-v8a/magisk)"; exit 1; }

FM="$DEST/felix-magisk/system/etc/felix-magisk"
mkdir -p "$FM" "$DEST/felix-magisk/system/etc/init"

# patched Magisk binaries: arm64 primary, arm32 as magisk32 (Zygisk-without-SELinux patch)
cp "$OUT/arm64-v8a/magisk"       "$FM/magisk"
cp "$OUT/armeabi-v7a/magisk"     "$FM/magisk32"
cp "$OUT/arm64-v8a/magiskboot"   "$FM/magiskboot"
cp "$OUT/arm64-v8a/magiskinit"   "$FM/magiskinit"
cp "$OUT/arm64-v8a/magiskpolicy" "$FM/magiskpolicy"

# busybox + the *.sh assets come from the official Magisk APK
TMPX=$(mktemp -d)
unzip -qo "$APK" 'lib/arm64-v8a/libbusybox.so' 'assets/*.sh' -d "$TMPX"
cp "$TMPX/lib/arm64-v8a/libbusybox.so" "$FM/busybox"
cp "$TMPX"/assets/*.sh "$FM/"
rm -rf "$TMPX"

# boot scripts (reference copies kept next to this script)
cp "$HERE/setup.sh"        "$FM/setup.sh"
cp "$HERE/felix-magisk.rc" "$DEST/felix-magisk/system/etc/init/felix-magisk.rc"
chmod 755 "$FM"/*

# manager app + PIF module
cp "$APK" "$DEST/Magisk.apk"
cp "$PIF" "$DEST/PlayIntegrityFix.zip"

echo "payload ready in: $DEST"
echo "copy it to: google-felix/overlay/system/usr/share/felix/waydroid-magisk/  (keep out of git)"
