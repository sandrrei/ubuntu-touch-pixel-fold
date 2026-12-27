# 13 — Flashing and getting SSH access on a fresh install

Hard-won procedure. The order of **bootloader vs fastbootd** matters: some
partitions are only writable in one of them.

## The three modes

- **Bootloader (fastboot)** — physical partitions: `boot`, `init_boot`,
  `vendor_boot`, `vendor_kernel_boot`, `dtbo`, `userdata`, `metadata`.
  Enter it: power off (hold Power ~15 s), then **Volume-Down + Power**.
  `adb reboot bootloader` only works if Developer Mode is on (it is **off** on a
  fresh install). Check with `fastboot devices` → shows `fastboot`.
- **fastbootd** — logical/super partitions: `system_a`, `product_a`,
  `system_ext_a`. From the bootloader: `fastboot reboot fastboot`
  (`fastboot devices` → `fastbootd`).
- **UBports recovery (adb)** — a shell + file access to the data partition
  (mounted at `/cache`). From the bootloader: `fastboot reboot recovery`
  (`adb devices` → `recovery`).

## Flash (slot A; never touch bootloader/radio — anti-rollback = 2)

> **Check the slot first.** `fastboot getvar current-slot` must say `a`. If it says `b`,
> stop: see "Check the slot" in [INSTALL.md](../INSTALL.md). Slot A may hold an older
> bootloader, and switching to it can leave the phone unable to start.

**0. Coming from Android: verified boot off, in the BOOTLOADER.** The stock
`vbmeta` has the verification on. Use the `vbmeta.img` of the Android 16 factory
image you flashed as the base. Not needed if the phone already ran this port:
```sh
fastboot --disable-verity --disable-verification flash vbmeta_a vbmeta.img
```

**1. Boot chain — in the BOOTLOADER:**
```sh
cd out                          # or out-before-bt, etc.
fastboot flash boot boot.img
fastboot flash init_boot init_boot.img
fastboot flash vendor_boot vendor_boot.img
fastboot flash vendor_kernel_boot vendor_kernel_boot.img
fastboot flash dtbo dtbo.img
```

**2. System — in fastbootd:**
```sh
fastboot reboot fastboot
fastboot delete-logical-partition product_a
fastboot delete-logical-partition system_ext_a
fastboot resize-logical-partition system_a 4718592000
fastboot flash system_a rootfs.img
```

**3. Wipe data — back in the BOOTLOADER** (this is the key gotcha —
`erase userdata` **fails in fastbootd** with "Partition doesn't exist"; it only
works in the bootloader):
```sh
fastboot reboot bootloader
fastboot erase userdata
fastboot erase metadata
fastboot reboot
```

Notes:
- `Invalid sparse file format at header magic` on `flash system_a` is harmless —
  fastboot sparses the raw image itself and the writes still report OKAY.
- After a power-off with USB plugged in, the phone boots into **charger mode**
  (battery animation only). A forced reboot (Power ~10 s, then on) boots normally.
- The `lomiri-system-compositor` has a startup race; a boot can loop. Do a full
  power-cycle reboot and retry 2–3 times to catch a good boot.

## adb does not show the phone (Linux computer)

Developer mode must be on (System Settings > About > Developer mode). The phone then has the
USB number `1209:0005` ("Generic pid.codes Test PID" in `lsusb`). This is a generic number, so
some Linux systems do not give `adb` the permission to use it, and `adb devices` stays empty.
Once, on the computer:

```sh
echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="1209", ATTR{idProduct}=="0005", MODE="0660", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/51-felix-adb.rules
sudo udevadm control --reload
```

Plug the cable in again, unlock the phone, `adb kill-server; adb devices`, and accept the
question on the phone. (Found by the first tester, 2026-12-27.)

Without adb, files can be copied over Wi-Fi, or over the cable at `10.42.0.1`: run
`python3 -m http.server 8000` in a folder on the phone, open `http://<address>:8000` on the
computer, and stop it with Ctrl+C afterwards. Others on the same network can read that folder
while it runs.

## SSH on a fresh install (no on-screen keyboard in the wizard)

> **Tip — do it in one go:** inject the key in the **same recovery session right
> after flashing** (flash → erase → `fastboot reboot recovery` → inject → reboot),
> so SSH over USB is ready on the very first boot — no separate trip and no need to
> touch the wizard.

A fresh install can't complete the setup wizard easily (tiny UI / no keyboard on
some builds). Inject your computer's SSH public key straight into the fresh
`userdata` from recovery, then configure over SSH. `phablet` is uid/gid `32011`.

```sh
fastboot reboot recovery          # adb devices -> recovery
ls ~/.ssh/*.pub                   # pick your key
adb shell "mkdir -p /cache/user-data/phablet/.ssh"
adb push ~/.ssh/id_ed25519.pub /cache/user-data/phablet/.ssh/authorized_keys
adb shell "chown -R 32011:32011 /cache/user-data/phablet/.ssh && \
           chmod 700 /cache/user-data/phablet/.ssh && \
           chmod 600 /cache/user-data/phablet/.ssh/authorized_keys && sync"
adb reboot
# after it boots (USB RNDIS):
ssh phablet@10.15.19.82
```

`/cache` in recovery is the `userdata` partition; its `user-data/phablet` is the
phone's `/home/phablet`. SSH is key-only, so the pushed `authorized_keys` is
enough — no password/PIN needed.

## Restore a full user-data backup instead

To bring back a whole configured system (apps, accounts, Waydroid), restore a
backup over the fresh `userdata` instead of just the key — see
[12-backup-restore.md](12-backup-restore.md).
