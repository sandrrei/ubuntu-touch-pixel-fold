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

## Next

1. Boot test of the vanilla build on Android 14 (proves the build pipeline before any config change).
2. Halium config fragment through `GKI_DEFCONFIG_FRAGMENT`, with `ENABLE_STRICT_KMI=0` / `TRIM_NONLISTED_KMI=0` if the KMI changes.
