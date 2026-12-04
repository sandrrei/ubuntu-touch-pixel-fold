#!/system/bin/sh
# felix: start Magisk in Waydroid when Android boots, before zygote.
#
# Waydroid has no boot image for Magisk to patch. This does at post-fs-data
# what Magisk's own emulator script (scripts/avd_setup.sh, API 24-36) does on
# a running system, without stopping and restarting Android: a tmpfs at
# /debug_ramdisk with the Magisk binaries (Magisk then puts su in /product/bin
# for apps), /data/adb/magisk, then magisk --post-fs-data. magisk and magisk32
# are rebuilt from v31.1 with tools/magisk-waydroid/patch_daemon.py (Zygisk
# without SELinux). Files live in /system/etc/felix-magisk in the Waydroid
# overlay; remove felix-magisk.rc and this folder to undo.
# init runs this with umask 077; the su client (running as the app) must be
# able to reach $MAGISKTMP/.magisk, as it can after Magisk's own script.
umask 022
D=/system/etc/felix-magisk
MAGISKTMP=/debug_ramdisk
B=/data/adb/magisk

mount -t tmpfs -o mode=0755 magisk $MAGISKTMP

mkdir -p $B /data/adb/modules /data/adb/post-fs-data.d /data/adb/service.d
chmod 700 /data/adb
for f in magisk magiskpolicy magisk32; do
  cp -af $D/$f $MAGISKTMP/$f
  cp -af $D/$f $B/$f
done
for f in magiskboot magiskinit busybox; do cp -af $D/$f $B/$f; done
cp -af $D/*.sh $B/
chmod 755 $MAGISKTMP/* $B/*
chown -R 0:0 $B

ln -s ./magisk $MAGISKTMP/su
ln -s ./magisk $MAGISKTMP/resetprop
ln -s ./magiskpolicy $MAGISKTMP/supolicy

mkdir -p $MAGISKTMP/.magisk/device $MAGISKTMP/.magisk/worker
mount -t tmpfs -o mode=0755 magisk $MAGISKTMP/.magisk/worker
mount --make-private $MAGISKTMP/.magisk/worker
touch $MAGISKTMP/.magisk/config

export MAGISKTMP
MAKEDEV=1 $MAGISKTMP/magisk --preinit-device
if [ -d /sys/fs/selinux ]; then
  $MAGISKTMP/magiskpolicy --live --magisk
fi
$MAGISKTMP/magisk --post-fs-data
