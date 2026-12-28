#!/bin/sh
# Put a newly built libqt5mir1server.so.1 on the phone (as phablet, on the phone):
#   sh install-fold.sh        install the file next to this script, keep the old one
#   sh install-fold.sh undo   put the old one back
# Then: sudo reboot. If Lomiri does not start, run "undo" over adb or ssh.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
LIB=/usr/lib/aarch64-linux-gnu/libqt5mir1server.so.1
NEW=$HERE/libqt5mir1server.so.1
OLD=$HERE/libqt5mir1server.so.1.before
if [ "$1" = undo ]; then
    [ -s "$OLD" ] || { echo "no $OLD"; exit 1; }
    SRC=$OLD
else
    [ -s "$NEW" ] || { echo "no $NEW"; exit 1; }
    [ -s "$OLD" ] || cp "$LIB" "$OLD"
    SRC=$NEW
fi
sudo mount -o remount,rw /
# a new file and a rename: the running Lomiri keeps the old one until the reboot
sudo install -m 644 "$SRC" "$LIB.new"
sudo mv "$LIB.new" "$LIB"
sync
md5sum "$SRC" "$LIB"
echo "Now: sudo reboot"
