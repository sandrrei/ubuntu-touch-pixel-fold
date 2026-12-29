#!/bin/sh
# Put the newly built qtubuntu plugins on the phone (as phablet, on the phone):
#   sh install-fold.sh        install the files next to this script, keep the old ones
#   sh install-fold.sh undo   put the old ones back
# Then: sudo reboot
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
L=/usr/lib/aarch64-linux-gnu
N=libqpa-ubuntumirclient

# Check everything first, change nothing until all of it is right.
for q in 5 6; do
    if [ "$1" = undo ]; then
        [ -s "$HERE/$N-qt$q.so.before" ] || { echo "no $N-qt$q.so.before"; exit 1; }
    else
        [ -s "$HERE/$N-qt$q.so" ] || { echo "no $N-qt$q.so"; exit 1; }
        want=$(sed -n "s/^qt$q //p" "$HERE/versions.txt")
        have=$(basename "$(readlink -f $L/libQt${q}Gui.so.$q)" | sed 's/.*\.so\.//')
        [ -n "$want" ] && [ "$want" = "$have" ] || {
            echo "Qt $q on the phone is $have, the plugin was built with $want. Nothing changed."; exit 1; }
    fi
    [ -f "$L/qt$q/plugins/platforms/$N.so" ] || { echo "no $N.so for Qt $q on the phone"; exit 1; }
done

sudo mount -o remount,rw /
for q in 5 6; do
    T=$L/qt$q/plugins/platforms/$N.so
    if [ "$1" = undo ]; then
        S=$HERE/$N-qt$q.so.before
    else
        S=$HERE/$N-qt$q.so
        [ -s "$S.before" ] || cp "$T" "$S.before"
    fi
    # a new file and a rename: running applications keep the old one. The temporary
    # file is outside plugins/platforms, where Qt would try to load it.
    sudo install -m 644 "$S" "$L/$N-qt$q.new"
    sudo mv "$L/$N-qt$q.new" "$T"
    md5sum "$S" "$T"
done
sync
echo "Now: sudo reboot"
