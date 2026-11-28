# 03 — Full backup of the stock device

**Goal:** before any downgrade, keep a byte-exact copy of every partition (except `userdata`) plus a full snapshot of the running Android 17 system (kernel, device tree, HALs, vendor files, displays, fold state, sensors, logs), so the port can be investigated in detail later.

> ⚠️ **Everything produced here stays in `private/` (git-ignored).** `efs`, `efs_backup`, `persist`, `modem_userdata`, `devinfo` and `mfg_data` hold the IMEI, MAC addresses, calibration data and device certificates. Never publish them, never flash them to another device. Keep a second copy off the laptop.

## Why root is needed

Fastboot cannot read most partitions, and `adb` without root cannot read `/dev/block`. The simplest reversible route is to root stock Android 17 temporarily with Magisk. The next step (Android 14 flash) replaces `init_boot` anyway.

## Requirements

- `adb` / `fastboot` (platform-tools) on the host
- ~15 GB free disk (partitions are ~9.5 GB, most of it `super`)
- A good USB-C cable, phone charged, screen kept awake during the dump

## Steps

### 1. Record the unlocked bootloader state

```console
$ mkdir -p private/backup/$(date +%F)
$ fastboot getvar all 2>&1 | tee private/backup/$(date +%F)/fastboot-getvar-unlocked.txt
```

Redacted copy for the repo:

```console
$ sed -E 's/(serialno|soc-id|storage-serialno):.*/\1:<redacted>/' \
    private/backup/$(date +%F)/fastboot-getvar-unlocked.txt > docs/logs/02-fastboot-getvar-unlocked.txt
```

### 2. Download the matching stock factory image

From <https://developers.google.com/android/images#felix>, download the image for the **exact build on the device** (`CP4A.261105.040.A1`) into `private/firmware/`. It is the restore point and the source of the stock `init_boot.img`:

```console
$ cd private/firmware
$ unzip felix-cp4a.261105.040.a1-factory-*.zip
$ unzip felix-cp4a.261105.040.a1/image-felix-cp4a.261105.040.a1.zip init_boot.img
```

While there, also download the **last Android 14 felix factory image** (needed for the next step).

### 3. Root stock Android 17 with Magisk

Safety rules:

- Use **Magisk v31.0 or newer** (first release with Android 17 support), only from the official GitHub releases.
- The `init_boot.img` must come from the **exact build on the device**: `adb shell getprop ro.build.id` must print `CP4A.261105.040.A1`. Turn off *Developer options → Automatic system updates* so an OTA doesn't change it.
- Flash the patched image to **`init_boot` only**, never to `boot`, and never flash `bootloader`, `radio` or `vbmeta` here.
- If the phone bootloops: `fastboot flash init_boot_a private/firmware/init_boot.img` restores stock, no data lost.

1. Finish the Android setup (the unlock wiped the data), enable *Developer options → USB debugging*.
2. Install Magisk from <https://github.com/topjohnwu/Magisk/releases>: `adb install Magisk-v*.apk`
3. `adb push init_boot.img /sdcard/Download/`, then in Magisk: *Install → Select and Patch a File* → pick it.
4. Pull the result and flash it to the **current slot** (`current-slot:a` in the getvar):
   ```console
   $ adb pull /sdcard/Download/magisk_patched-*.img private/firmware/
   $ adb reboot bootloader
   $ fastboot flash init_boot_a private/firmware/magisk_patched-*.img
   $ fastboot reboot
   ```
5. Grant root to adb **before** using it. Since Magisk v31.1 there is no interactive superuser prompt and no "Superuser access" setting: an ungranted `su` just returns `Permission denied`. In Magisk → **Superuser** tab → **+** → add **Shell** (`com.android.shell`, UID 2000) and allow it. Then `adb shell su -c id` must print `uid=0(root)`.

> Notes from the test unit: Magisk 31.1 (`31100`), slot `_a`, `su` at `/system_ext/bin/su`. `fastboot fetch init_boot_a` is refused on felix ("Fetching restricted partition"), so the device copy cannot be read back from fastboot.

### 4. Collect device information

```console
$ bash scripts/collect-device-info.sh
```

Output: `private/backup/<date>/info/` (`kernel/`, `android/`, `hw/`, `vendor/`, `logs/`). Highlights for the port:

| File | Why it matters |
|---|---|
| `kernel/config.gz`, `kernel/fdt.dtb`, `kernel/device-tree.tar` | Kernel config and live device tree for the Halium kernel |
| `kernel/modules.txt`, `kernel/ko-files.txt` | Which vendor modules load, and from where |
| `android/lshal.txt`, `android/vintf.tar` | HALs the vendor exposes, which Halium must talk to |
| `vendor/files-*.txt`, `vendor/vendor-etc.tar` | Blob list, fstab, audio/media XMLs, init scripts |
| `hw/device-state.txt`, `hw/display.txt`, `hw/sensors.txt` | Fold states, both panels, hinge-angle sensor (Phase 4) |
| `hw/getevent.txt`, `hw/input.txt` | Touchscreens and buttons |
| `logs/dmesg.txt`, `logs/logcat-all.txt` | Reference boot logs of a working system |

### 5. Dump all partitions

```console
$ bash scripts/backup-partitions.sh
```

- Dumps every partition in `/dev/block/by-name` except `userdata` and `sda` (override with `SKIP="..."`), both slots included.
- On felix, `by-name` also lists the whole UFS LUNs: `sda` (255739297792 bytes, contains `userdata`), `sdb` and `sdc` (32 MiB each), `sdd` (4 MiB). The small ones are dumped whole (they include their GPT). For `sda`, only the first and last MiB are kept for the GPT:
  ```console
  G=private/backup/<date>/partitions/gpt; mkdir -p $G
  adb exec-out "su -c 'dd if=/dev/block/by-name/sda bs=4096 count=256 2>/dev/null'" > $G/sda-head-1MiB.bin
  adb exec-out "su -c 'dd if=/dev/block/by-name/sda bs=4096 skip=62436096 count=256 2>/dev/null'" > $G/sda-tail-1MiB.bin
  fdisk -l -b 4096 $G/sda-head-1MiB.bin
  ```
- Each image is checked against the device (size + SHA-256). If something fails, run the script again: verified images are skipped.
- Output: `private/backup/<date>/partitions/` with `*.img`, `SHA256SUMS`, `sizes.txt`, `by-name.txt`.

Verify at any time:

```console
$ cd private/backup/<date>/partitions && sha256sum -c SHA256SUMS
```

### 6. Keep a second copy

Copy `private/backup/` and `private/firmware/` to a second location (external disk or own cloud) before continuing.

### 7. Restore (if ever needed)

- **Back to plain stock:** `fastboot flash init_boot_a private/firmware/init_boot.img`, or the full factory image `flash-all.sh` with the Android 17 package (same bootloader version, safe).
- **Lost IMEI / calibration:** with root, write the saved image back, e.g.
  `adb push efs.img /data/local/tmp/ && adb shell su -c 'dd if=/data/local/tmp/efs.img of=/dev/block/by-name/efs'`
  Only for this exact device.

## Status

- [x] Unlocked getvar recorded
- [x] Stock A17 factory image downloaded and verified (`felix-cp4a.261105.040.a1-factory-39b9bdc3.zip`, SHA-256 OK)
- [ ] Last A14 factory image downloaded
- [x] Rooted with Magisk 31.1 (slot `_a`)
- [x] Device info collected (36 MB)
- [x] Partitions dumped and verified (57 images incl. `super`, `sdb`, `sdc`, `sdd`; `userdata` and `sda` skipped)
- [x] `sda` GPT (head/tail 1 MiB) saved; primary and backup valid and identical, layout in [logs/03-sda-gpt-layout.txt](logs/03-sda-gpt-layout.txt)
- [ ] Second copy made
