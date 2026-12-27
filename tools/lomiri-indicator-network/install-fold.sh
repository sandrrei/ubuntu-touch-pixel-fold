#!/bin/sh
# On the Fold: sh install-fold.sh [undo]
# Lays the patched network indicator over the system one, with a backup in /usr/lib/felix-orig/.
# The icons at the top disappear for a moment.
set -e
D="$(cd "$(dirname "$0")" && pwd)"
NEW=$D/out/lomiri-indicator-network-service
BIN=/usr/libexec/lomiri-indicator-network/lomiri-indicator-network-service
BAK=/usr/lib/felix-orig/lomiri-indicator-network-service.felix-orig
[ -f "$BIN" ] || { echo "not found: $BIN"; exit 1; }
if [ "$1" = undo ]; then [ -f "$BAK" ] || { echo "no backup"; exit 1; }; FROM=$BAK; else FROM=$NEW; fi
[ -f "$FROM" ] || { echo "not found: $FROM"; exit 1; }
if ldd "$FROM" | grep "not found"; then echo "STOP: libraries missing, nothing changed"; exit 1; fi
sudo mount -o remount,rw /
sudo mkdir -p /usr/lib/felix-orig
[ -f "$BAK" ] || sudo cp -p "$BIN" "$BAK"
# a running program cannot be written over: put the new file beside it and rename
sudo install -m 755 "$FROM" "$BIN.new" && sudo mv "$BIN.new" "$BIN"
sudo mount -o remount,ro / || true
systemctl --user restart lomiri-indicator-network
sleep 5
systemctl --user is-active lomiri-indicator-network
if grep -q 'Several Wi-Fi interfaces' "$BIN"; then echo "patched indicator in use"; else echo "stock indicator in use"; fi
