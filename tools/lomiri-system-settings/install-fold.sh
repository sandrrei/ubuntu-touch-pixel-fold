#!/bin/sh
# On the Fold: sh install-fold.sh [undo]
# Lays the patched Wi-Fi panel of System Settings (out/libLomiriWifiPanel.so) over the
# system one, keeping a backup in /usr/lib/felix-orig/ (never next to system libraries).
# Close System Settings first; it picks up the new panel when opened again.
set -e
D="$(cd "$(dirname "$0")" && pwd)"
LIB=/usr/lib/aarch64-linux-gnu/lomiri-system-settings/private/Lomiri/SystemSettings/Wifi/libLomiriWifiPanel.so
BAK=/usr/lib/felix-orig/libLomiriWifiPanel.so.felix-orig

[ -f "$LIB" ] || { echo "not found: $LIB"; exit 1; }
sudo mount -o remount,rw /
sudo mkdir -p /usr/lib/felix-orig
if [ "$1" = undo ]; then
    [ -f "$BAK" ] && sudo cp -p "$BAK" "$LIB" && echo "restored $LIB"
else
    [ -f "$D/out/libLomiriWifiPanel.so" ] || { echo "no out/libLomiriWifiPanel.so: run build.sh first"; sudo mount -o remount,ro / || true; exit 1; }
    [ -f "$BAK" ] || sudo cp -p "$LIB" "$BAK"
    sudo install -m 644 "$D/out/libLomiriWifiPanel.so" "$LIB"
fi
if strings "$LIB" | grep -q 'Could not read the connection of'; then echo "patched Wi-Fi panel in use"; else echo "stock Wi-Fi panel in use"; fi
sudo mount -o remount,ro / || true
pkill -f lomiri-system-settings 2>/dev/null || true
