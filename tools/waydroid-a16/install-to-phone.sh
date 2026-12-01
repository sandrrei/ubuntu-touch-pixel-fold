#!/bin/sh
# Copy the built Waydroid images to the phone and initialise Waydroid with
# them (Halium 16 host, images from this directory's images/).
# Usage: sh install-to-phone.sh [phone]   (default phone: phablet@192.168.1.118)
set -eu
PHONE=${1:-phablet@192.168.1.118}
HERE=$(cd "$(dirname "$0")" && pwd)
for f in system.img vendor.img; do
    [ -s "$HERE/images/$f" ] || { echo "missing images/$f - build first"; exit 1; }
done
ls -lh "$HERE/images/"
ssh "$PHONE" 'mkdir -p ~/waydroid-images'
scp "$HERE/images/system.img" "$HERE/images/vendor.img" "$PHONE":waydroid-images/
echo
echo "Images copied. Now on the phone run:"
echo "  sudo waydroid session stop 2>/dev/null; sudo systemctl stop waydroid-container"
echo "  sudo waydroid init -f -i /home/phablet/waydroid-images"
echo "  sudo systemctl start waydroid-container && waydroid show-full-ui"
