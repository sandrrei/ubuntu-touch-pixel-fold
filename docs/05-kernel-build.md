# 05 — Kernel build

## Source

Google's official felix kernel, branch matching the Android 14 QPR3 base (`AP2A.240905.003`):

```console
mkdir -p ~/dev/felix-kernel && cd ~/dev/felix-kernel
repo init -u https://android.googlesource.com/kernel/manifest -b android-gs-felix-5.10-android14-qpr3
repo sync -c --no-tags -j8
```

- Checkout size: **157 GB** (includes prebuilt clang and build tools).
- `aosp/Makefile`: `5.10.198`, same as the kernel running on the device (`5.10.198-android13-4`).

Layout: `aosp/` (GKI `android13-5.10`), `private/gs-google/` (GS201 device kernel), `private/google-modules/` (out-of-tree vendor modules), `private/devices/google/felix/` (felix config, touch, display), `prebuilts/`.

## How `build_felix.sh` works

`build_felix.sh` → `private/gs-google/build_slider.sh` (with `private/devices/google/felix/build.config.felix`) → `build_mixed.sh`.

- **By default the GKI kernel is not compiled**: the prebuilt GKI from `prebuilts/boot-artifacts/kernel/` is used and only the device modules are built. To build the GKI kernel from `aosp/`, set **`BUILD_AOSP_KERNEL=1`**.
- `GKI_DEFCONFIG_FRAGMENT` adds an extra config fragment to the GKI kernel. This is the hook for the Halium options.
- Defaults: `LTO=thin`, `KMI_SYMBOL_LIST_STRICT_MODE=1` (`ENABLE_STRICT_KMI`), `TRIM_NONLISTED_KMI=1`.
- felix builds `vendor_kernel_boot` (`BUILD_VENDOR_KERNEL_BOOT=1`); `vendor_boot` is not rebuilt.
- Output: `out/mixed/dist/`.

## Build 01 — vanilla (2026-11-28) ✅

```console
cd ~/dev/felix-kernel
systemd-inhibit --what=sleep:idle --why="felix kernel build" \
  bash -c 'BUILD_AOSP_KERNEL=1 ./build_felix.sh 2>&1 | tee ~/dev/felix-kernel-build-01.log'
```

Result: success, no errors.

| Artifact | Size |
|---|---|
| `boot.img` | 53477376 |
| `vendor_kernel_boot.img` | 6948864 |
| `dtbo.img` | 1607887 |
| `dtb.img` | 588651 |
| `vendor_dlkm.img` | 40775680 |
| `system_dlkm.img` | 282624 |
| `initramfs.img` | 6351396 |
| `*.ko` | **247** (same count as `/vendor_dlkm` on the device) |

Modules are installed for `5.10.198-android13-4`.

## Boot test 01 — vanilla build on Android 14 (2026-11-28) ✅

Images in `private/kernel-test-01/` (SHA-256 in `SHA256SUMS`).

```console
# fastbootd, still on the stock kernel
adb reboot fastboot
fastboot flash vendor_dlkm vendor_dlkm.img
fastboot flash system_dlkm system_dlkm.img
fastboot erase userdata          # required once: vbmeta flags change below
fastboot erase metadata
fastboot reboot bootloader
# bootloader
fastboot flash boot_a boot.img
fastboot flash vendor_kernel_boot_a vendor_kernel_boot.img
fastboot flash dtbo_a dtbo.img
fastboot --disable-verity --disable-verification flash vbmeta_a vbmeta-stock-a14.img
fastboot reboot
```

Result: Android 14 boots; both displays, both touchscreens and Wi-Fi work.

| | `/proc/version` |
|---|---|
| Stock | `5.10.198-android13-4-00050-g12f3388846c3-ab11920634` |
| Our build | `5.10.198-android13-4` |

The `-00050-g…-ab…` suffix only exists in Google's official builds, so the running kernel is ours. Build date (`Mon Jun 3 20:51:42 UTC 2024`) and `build-user@build-host` are identical because the build is reproducible (date taken from the last commit, fixed user/host).

Verified boot is now disabled on slot `a` (`vbmeta` flags), which Ubuntu Touch needs anyway.

Rollback to stock: flash `boot`, `vendor_kernel_boot`, `dtbo` from `private/firmware/a14/` in the bootloader, then `vendor_dlkm`, `system_dlkm` in fastbootd.

## Halium options — how they are applied

[`kernel/halium.fragment`](../kernel/halium.fragment) holds the options; [`kernel/halium.build.config`](../kernel/halium.build.config) is passed as `GKI_DEFCONFIG_FRAGMENT`.

`GKI_DEFCONFIG_FRAGMENT` is sourced by **both** `aosp/build.config.gki.aarch64` and `private/gs-google/build.config.gs101`, so one file changes both configs. This matters: options such as `SYSVIPC` change kernel structures (`task_struct`), and the vendor modules must be built against the same layout as the GKI kernel.

- GKI tree (`KERNEL_DIR=aosp`): `gki_defconfig` + `halium.fragment` merged into a temporary `halium_gki_defconfig` (replaces `check_defconfig`).
- Device tree (`KERNEL_DIR=private/gs-google`): same merge as `build.config.gs101` (`gki_defconfig` + `cloudripper_gki.fragment` + `felix_gki.fragment`) with `halium.fragment` appended.

Not included yet: AppArmor (UBports kernel patches and LSM order), the binder `txn_security_ctx` patch. Note: UBports' generic `common-android12-5.10-halium` kernel keeps the module ABI with `CONFIG_SYSVIPC=y` by moving the SysV fields into `ANDROID_KABI` padding; not needed here because kernel and modules are built together.

## Build 02 — Halium options

```console
cd ~/dev/felix-kernel
systemd-inhibit --what=sleep:idle --why="felix kernel build 02" bash -c '
  BUILD_AOSP_KERNEL=1 ENABLE_STRICT_KMI=0 TRIM_NONLISTED_KMI=0 \
  GKI_DEFCONFIG_FRAGMENT=$HOME/dev/ubuntu-touch-pixel-fold/kernel/halium.build.config \
  OUT_DIR=out-halium ./build_felix.sh 2>&1 | tee ~/dev/felix-kernel-build-02.log'
```

`OUT_DIR=out-halium` keeps the vanilla output in `out/` untouched.

Result (2026-11-28): success. The options are `=y` in **both** `.config` files (`out-halium/mixed/android13-5.10/aosp/.config` and `out-halium/mixed/device-kernel/private/gs-google/.config`). 246 modules: `usb_f_rndis.ko` is gone because `CONFIG_USB_CONFIGFS_RNDIS=y` builds RNDIS into the GKI kernel; all other modules are the same as build 01.

## Boot test 02 — Halium options on Android 14 (2026-11-28) ✅

Images in `private/kernel-test-02/` (SHA-256 in `SHA256SUMS`). Same sequence as test 01, **without** erasing data and without touching `vbmeta` (verification already disabled):

```console
adb reboot fastboot
fastboot flash vendor_dlkm vendor_dlkm.img
fastboot flash system_dlkm system_dlkm.img
fastboot reboot bootloader
fastboot flash boot_a boot.img
fastboot flash vendor_kernel_boot_a vendor_kernel_boot.img
fastboot flash dtbo_a dtbo.img
fastboot reboot
```

Result: Android 14 boots with the Halium kernel options.

```console
$ adb shell "ls /proc/sysvipc"
msg  sem  shm                     # SYSVIPC active
$ adb shell "grep -c devtmpfs /proc/filesystems"
1                                 # DEVTMPFS available
```

Rollback: images from `private/kernel-test-01/` (vanilla) in the same order.

## Build 03 — UBports kernel patches + AppArmor built in (2026-11-28) ✅

`aosp/` on branch `halium-felix` with [`kernel/patches/aosp/`](../kernel/patches/) (AppArmor, binder, Bluetooth, Mali `gki_quirks`). Same command as build 02 with `OUT_DIR=out-halium-03`.

- First attempt failed in `security/apparmor/af_unix.c`: `unix_state_lock_nested()` takes one argument in 5.10.198 (UBports' base 5.10.247 has the two-argument form with `U_LOCK_SECOND`). Fixed in patch `0010`.
- Second attempt: success, 246 modules.
- `CONFIG_SECURITY_APPARMOR=y`, `CONFIG_LSM` unchanged (`…,selinux,smack,tomoyo,apparmor,bpf`): AppArmor is built but **not active**, SELinux stays the active LSM so Android can still boot. The Ubuntu Touch variant adds `HALIUM_APPARMOR_FIRST=1`.

## Boot test 03 — build 03 on Android 14 (2026-11-28) ❌

Flashed like test 02. Stuck on the static *Google / Powered by android* logo (before the boot animation), `adb` never appears, no kernel panic.

- Recovered from the bootloader only: `boot`, `vendor_kernel_boot`, `dtbo` from `private/kernel-test-02/`. Android boots again, even with the build 03 `vendor_dlkm`/`system_dlkm` still flashed.
- No kernel log: forced reset clears the RAM, pstore only has the bootloader log (`No kernel logs`).

Most likely cause: patch `0005` (binder ignores `txn_security_ctx`). It is meant for Halium, where the Android container runs with `libselinux_stubs`. On real Android with SELinux, `servicemanager` relies on the caller's security context, so services (including the USB gadget HAL that `adb` needs) cannot register and boot hangs before the boot animation. This is a userspace hang, which fits: no panic, no adb.

Next check: build 03b = build 03 without `0005`, boot test on Android. `0005` stays in the Ubuntu Touch build.

## Next

1. AppArmor (UBports kernel patches + LSM order) and the binder `txn_security_ctx` patch.
2. Device repo (`deviceinfo`), Halium 14 system image and Ubuntu Touch rootfs.
