#!/usr/bin/env bash
# Collect everything useful for porting from a rooted (Magisk) Pixel Fold:
# kernel, device tree, HALs/VINTF, vendor file lists, displays, fold state,
# sensors, input, audio, logs.
#
# Usage:  bash scripts/collect-device-info.sh [output-dir]
#
# Output goes to private/ by default (it contains serials and other personal
# data). Redact before copying anything into docs/.
set -uo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT_DIR/private/backup/$(date +%Y-%m-%d)/info}"
mkdir -p "$OUT"/{kernel,android,hw,vendor,logs}

die() { echo "ERROR: $*" >&2; exit 1; }
[ "$(adb get-state 2>/dev/null)" = "device" ] || die "no device in adb"
adb shell "su -c id" | grep -q 'uid=0' || die "no root (Magisk) for adb shell"

FAILS=0
# text output, as root
r() {
  local file=$1; shift
  printf '  %s\n' "$file"
  if ! adb shell "su -c '$*'" > "$OUT/$file" 2>&1; then
    echo "    (non-zero exit, kept output)"; FAILS=$((FAILS + 1))
  fi
}
# binary output, as root
b() {
  local file=$1; shift
  printf '  %s\n' "$file"
  adb exec-out "su -c '$*'" > "$OUT/$file" || { echo "    (failed)"; FAILS=$((FAILS + 1)); }
}

echo "Output: $OUT"

echo "== kernel"
r kernel/uname.txt          "uname -a"
r kernel/version.txt        "cat /proc/version"
r kernel/cmdline.txt        "cat /proc/cmdline"
r kernel/bootconfig.txt     "cat /proc/bootconfig"
r kernel/modules.txt        "cat /proc/modules"
r kernel/cpuinfo.txt        "cat /proc/cpuinfo"
r kernel/meminfo.txt        "cat /proc/meminfo"
r kernel/partitions.txt     "cat /proc/partitions"
r kernel/mounts.txt         "cat /proc/mounts"
r kernel/filesystems.txt    "cat /proc/filesystems"
r kernel/interrupts.txt     "cat /proc/interrupts"
r kernel/iomem.txt          "cat /proc/iomem"
r kernel/ko-files.txt       "find /vendor_dlkm /vendor/lib/modules /system_dlkm /lib/modules -name *.ko 2>/dev/null"
b kernel/config.gz          "cat /proc/config.gz"
b kernel/fdt.dtb            "cat /sys/firmware/fdt"
b kernel/device-tree.tar    "tar -cf - -C /proc/device-tree ."

echo "== android"
r android/getprop.txt       "getprop"
r android/selinux.txt       "getenforce"
r android/service-list.txt  "service list"
r android/lshal.txt         "lshal"
r android/features.txt      "pm list features"
r android/packages.txt      "pm list packages -f"
b android/vintf.tar         "tar -cf - /vendor/etc/vintf /odm/etc/vintf /system/etc/vintf /system_ext/etc/vintf /product/etc/vintf 2>/dev/null"
r android/vintf-device.xml  "cat /vendor/etc/vintf/manifest.xml"

echo "== hardware (sysfs / devices)"
r hw/by-name.txt            "ls -l /dev/block/by-name"
r hw/dev.txt                "ls -la /dev"
r hw/sys-class.txt          "ls -l /sys/class/drm /sys/class/backlight /sys/class/power_supply /sys/class/thermal /sys/class/input /sys/class/sound /sys/class/leds"
r hw/platform-devices.txt   "ls -l /sys/bus/platform/devices"
r hw/i2c-devices.txt        "ls -l /sys/bus/i2c/devices"
r hw/spi-devices.txt        "ls -l /sys/bus/spi/devices"
r hw/drm-status.txt         "for c in /sys/class/drm/*/status; do echo \$c: \$(cat \$c); done"
r hw/getevent.txt           "getevent -lp"
r hw/firmware-list.txt      "ls -lR /vendor/firmware /vendor/firmware_mnt 2>/dev/null"

echo "== displays, fold state, sensors, input, audio"
r hw/device-state.txt       "cmd device_state print-states; dumpsys device_state"
r hw/display.txt            "dumpsys display"
r hw/surfaceflinger.txt     "dumpsys SurfaceFlinger"
r hw/sensors.txt            "dumpsys sensorservice"
r hw/input.txt              "dumpsys input"
r hw/audio-flinger.txt      "dumpsys media.audio_flinger"
r hw/audio-policy.txt       "dumpsys media.audio_policy"
r hw/battery.txt            "dumpsys battery"
r hw/thermal.txt            "dumpsys thermalservice"
r hw/camera.txt             "dumpsys media.camera"

echo "== vendor files (blob lists and configs)"
for part in vendor odm vendor_dlkm system_ext product system_dlkm; do
  r "vendor/files-$part.txt" "find /$part -type f 2>/dev/null | sort"
done
b vendor/vendor-etc.tar     "tar -cf - /vendor/etc /odm/etc 2>/dev/null"
b vendor/init-rc.tar        "tar -cf - /system/etc/init /vendor/etc/init /odm/etc/init 2>/dev/null"

echo "== logs"
r logs/dmesg.txt            "dmesg"
r logs/logcat-all.txt       "logcat -b all -d"
r logs/pstore.txt           "ls -l /sys/fs/pstore"

echo
echo "Done ($FAILS commands reported errors; some are expected, e.g. missing paths)."
du -sh "$OUT"
