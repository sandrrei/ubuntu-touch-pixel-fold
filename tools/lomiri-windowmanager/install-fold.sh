#!/bin/sh
# On the Fold: sh install-fold.sh [undo]    then: sudo reboot
# Lays the patched WindowManager plugin over the system one, backup in /usr/lib/felix-orig/.
# If Lomiri does not start with it: adb shell (or ssh), sh install-fold.sh undo, sudo reboot.
set -e
D="$(cd "$(dirname "$0")" && pwd)"
LIB=/usr/lib/aarch64-linux-gnu/lomiri/qml/WindowManager/libwindowmanager-qml.so
BAK=/usr/lib/felix-orig/libwindowmanager-qml.so.felix-orig
[ -f "$LIB" ] || { echo "not found: $LIB"; exit 1; }
[ "$1" = undo ] && FROM=$BAK || FROM=$D/out/libwindowmanager-qml.so
[ -f "$FROM" ] || { echo "not found: $FROM"; exit 1; }
if LD_LIBRARY_PATH=/usr/lib/aarch64-linux-gnu/lomiri ldd "$FROM" | grep "not found"; then
    echo "STOP: libraries missing, nothing changed"; exit 1
fi
sudo mount -o remount,rw /
sudo mkdir -p /usr/lib/felix-orig
[ -f "$BAK" ] || sudo cp -p "$LIB" "$BAK"
# Lomiri has the old file open: put the new one beside it and rename
sudo install -m 644 "$FROM" "$LIB.new" && sudo mv "$LIB.new" "$LIB"
sync; sudo mount -o remount,ro / 2>/dev/null || echo "(/ stays writable until the restart: harmless)"
cmp -s "$FROM" "$LIB" && echo "installed: now run  sudo reboot"
