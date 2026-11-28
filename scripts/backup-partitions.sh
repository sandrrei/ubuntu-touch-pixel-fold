#!/usr/bin/env bash
# Dump every partition of a rooted (Magisk) Pixel Fold (felix) over adb,
# verifying size and SHA-256 of each image against the device.
#
# Usage:  bash scripts/backup-partitions.sh [output-dir]
# Env:    SKIP="userdata other"   partitions to skip (default: userdata)
#
# Output goes to private/ by default. The images contain IMEI, MAC addresses,
# calibration data and device certificates: NEVER publish them.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT_DIR/private/backup/$(date +%Y-%m-%d)/partitions}"
SKIP="${SKIP:-userdata}"
NEEDED_GB=15

die() { echo "ERROR: $*" >&2; exit 1; }
asu() { adb shell "su -c '$1'"; }

command -v adb >/dev/null || die "adb not found"
[ "$(adb get-state 2>/dev/null)" = "device" ] || die "no device in adb (enable USB debugging and authorize this PC)"
asu id | grep -q 'uid=0' || die "no root: install Magisk and approve the 'Shell' superuser prompt on the phone"

mkdir -p "$OUT"
free_gb=$(df -BG --output=avail "$OUT" | tail -1 | tr -dc '0-9')
[ "$free_gb" -ge "$NEEDED_GB" ] || die "only ${free_gb} GB free in $OUT, need ~${NEEDED_GB} GB"

BYNAME=/dev/block/by-name
asu "test -d $BYNAME" || BYNAME=$(asu "find /dev/block/platform -type d -name by-name | head -1")
[ -n "$BYNAME" ] || die "could not find the by-name directory"
echo "Partitions from: $BYNAME"
echo "Output:          $OUT"

asu "ls -l $BYNAME" > "$OUT/by-name.txt"
mapfile -t PARTS < <(asu "ls $BYNAME" | tr -d '\r' | sort)

: > "$OUT/sizes.txt"
FAILED=()
i=0
for p in "${PARTS[@]}"; do
  i=$((i + 1))
  if [[ " $SKIP " == *" $p "* ]]; then
    echo "[$i/${#PARTS[@]}] $p  (skipped)"
    continue
  fi
  dev="$BYNAME/$p"
  img="$OUT/$p.img"
  size=$(asu "blockdev --getsize64 $dev" | tr -dc '0-9')
  echo "$p $size" >> "$OUT/sizes.txt"
  printf '[%d/%d] %-24s %12s bytes  ' "$i" "${#PARTS[@]}" "$p" "$size"

  if [ -f "$img" ] && [ "$(stat -c %s "$img")" = "$size" ] && grep -q "  $p.img\$" "$OUT/SHA256SUMS" 2>/dev/null; then
    echo "already done"
    continue
  fi

  adb exec-out "su -c 'dd if=$dev bs=4194304 2>/dev/null'" > "$img"
  got=$(stat -c %s "$img")
  if [ "$got" != "$size" ]; then
    echo "SIZE MISMATCH (got $got)"
    FAILED+=("$p")
    continue
  fi

  dev_sha=$(asu "sha256sum $dev" | awk '{print $1}')
  loc_sha=$(sha256sum "$img" | awk '{print $1}')
  if [ "$dev_sha" != "$loc_sha" ]; then
    echo "SHA256 MISMATCH"
    FAILED+=("$p")
    continue
  fi
  echo "$loc_sha  $p.img" >> "$OUT/SHA256SUMS"
  echo "ok"
done

echo
if [ "${#FAILED[@]}" -gt 0 ]; then
  echo "FAILED: ${FAILED[*]}  -> run the script again to retry them"
  exit 1
fi
echo "All partitions dumped and verified. Check with:  (cd \"$OUT\" && sha256sum -c SHA256SUMS)"
