#!/bin/sh
# Put the patched Mir platform library and its felix-panel-power on the phone
# (as phablet, on the phone):
#   sh install-fold.sh        install the files next to this script, keep the old ones
#   sh install-fold.sh undo   put the old ones back
# Then: sudo reboot. No image after it: run "undo" over adb or ssh.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
LIB=/usr/lib/aarch64-linux-gnu/mir1/server-platform/graphics-android2.so.16
PWR=/usr/libexec/felix/felix-panel-power
S=
[ "$1" = undo ] && S=.before
# Check everything first, change nothing until all of it is right.
for t in "$LIB" "$PWR"; do
    [ -s "$HERE/$(basename $t)$S" ] || { echo "no $(basename $t)$S. Nothing changed."; exit 1; }
    [ -f "$t" ] || { echo "no $t on the phone. Nothing changed."; exit 1; }
done
if [ -z "$S" ]; then
    v=$(dpkg-query -W -f '${Version}' mir1-platform-graphics-android2-16)
    case "$v" in
        *~72f96d2*) ;;
        *) echo "The phone has version $v, this is built from 72f96d2. Nothing changed."; exit 1 ;;
    esac
fi
sudo mount -o remount,rw /
for t in "$LIB" "$PWR"; do
    n=$(basename "$t"); m=644; [ "$t" = "$PWR" ] && m=755
    [ -n "$S" ] || [ -s "$HERE/$n.before" ] || cp "$t" "$HERE/$n.before"
    # a new file and a rename: the running compositor keeps the old one. The temporary
    # file is outside server-platform/, where Mir loads every library it finds.
    sudo install -m $m "$HERE/$n$S" "/usr/lib/aarch64-linux-gnu/$n.felix-new"
    sudo mv "/usr/lib/aarch64-linux-gnu/$n.felix-new" "$t"
    md5sum "$HERE/$n$S" "$t"
done
sync
echo "Now: sudo reboot"
