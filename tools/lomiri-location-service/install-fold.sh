#!/bin/sh
# On the Fold: sh install-fold.sh [undo]
# Lays the patched liblomiri-location-service.so.3.* (from out/) over the system one,
# keeping a backup in /usr/lib/felix-orig/, and restarts the location service.
# The backup must NOT stay in the library folder: ldconfig would point the
# liblomiri-location-service.so.3 link at "*.so.3.0.0.felix-orig" (it sorts after
# ".so.3.0.0") and the stock provider would run again (found 2026-12-19).
# Applications that use the position must be reopened afterwards (Qt does not reconnect).
set -e
D="$(cd "$(dirname "$0")" && pwd)"
LIBDIR=/usr/lib/aarch64-linux-gnu
BAK=/usr/lib/felix-orig
NEW=$(ls "$D"/out/liblomiri-location-service.so.3.* 2>/dev/null | grep -v '\.felix-orig$' | head -1)

sudo mount -o remount,rw /
sudo mkdir -p $BAK
# older installs left the backup next to the library: move it away first
for f in $LIBDIR/liblomiri-location-service.so.3.*.felix-orig; do
    [ -f "$f" ] && sudo mv "$f" $BAK/ && echo "moved old backup $f to $BAK"
done
sudo ldconfig
REAL=$(readlink -f $LIBDIR/liblomiri-location-service.so.3)
case "$REAL" in *.felix-orig) echo "ERROR: the link still points at a backup: $REAL"; sudo mount -o remount,ro / || true; exit 1;; esac
ORIG=$BAK/$(basename "$REAL").felix-orig
if [ "$1" = undo ]; then
    [ -f "$ORIG" ] && sudo cp -p "$ORIG" "$REAL" && echo "restored $REAL"
else
    [ -n "$NEW" ] || { echo "no out/liblomiri-location-service.so.3.*"; sudo mount -o remount,ro / || true; exit 1; }
    echo "system: $REAL"
    echo "new:    $NEW"
    [ -f "$ORIG" ] || sudo cp -p "$REAL" "$ORIG"
    sudo install -m 644 "$NEW" "$REAL"
fi
sudo ldconfig
REAL=$(readlink -f $LIBDIR/liblomiri-location-service.so.3)
echo "in use: $REAL"
if strings "$REAL" | grep -q 'GPSD no data, enabling stream again'; then echo "patched provider in use"; else echo "stock provider in use"; fi
sudo mount -o remount,ro / || true
sudo systemctl restart lomiri-location-service
sleep 3
sudo systemctl try-restart felix-waydroid-gps 2>/dev/null || true
systemctl is-active lomiri-location-service
