# Decision 02 — Android / Halium base for felix

**Date:** 2026-11-27
**Status:** ⚠️ Superseded on 2026-11-28 → **Halium 16 / Android 16 / kernel 6.1** (see the update at the end). The Android 14 work below stays valid as reference.

## Decision

| Component | Choice |
|---|---|
| Halium | **14** (`deviceinfo_halium_version="14"`) |
| Android vendor base | Last **Android 14** felix factory image |
| Device tree / kernel source | **LineageOS 21** (Android 14) for felix |
| Kernel | **5.10** (GKI `android13-5.10`, confirmed `5.10.198` on device) |
| Bootloader / radio | **Keep stock Android 17** (`felix-17.0-16466937`, `g5300q-260818-261007-B-16536936`) |
| Ubuntu Touch | 24.04-1.x |

## Why

1. **Halium 14 is the ceiling.** UBports' newest Halium is 14, which matches VNDK 34 (Android 14). The Halium version must match the vendor's VNDK level.
2. **The stock vendor is unusable.** The device ships Android 17. VNDK was deprecated in Android 15, so no Halium release can run on an Android 15+ vendor.
3. **LineageOS 21 supported felix.** It gives a known-good Android 14 device tree and kernel tree to start from.
4. **Kernel 5.10 is enough** for Ubuntu Touch 24.04. Felix moved to kernel 6.1 only with Android 15 QPR2 (stable March 2025), so every Android 14 build uses 5.10. A later move to the 6.1 tree (`android-gs-felix-6.1-*`) can be evaluated separately.

## Anti-rollback constraints

From `fastboot getvar all` (stock, see [logs/01-fastboot-getvar-stock.txt](logs/01-fastboot-getvar-stock.txt)):

```
ap-ar-ns:2
ap-ar-s:2
gsa-fw-ar:2
version-bootloader:felix-17.0-16466937
```

Rules:

- **Never flash `bootloader-felix-*.img` (or `radio-*.img`) from an older factory image.** Bootloader firmware below the rollback counters can hard-brick the device.
- Only flash: `boot`, `init_boot`, `vendor_boot`, `vendor_kernel_boot`, `dtbo`, `vbmeta*`, and the logical partitions in `super` (`system`, `system_ext`, `product`, `vendor`, `vendor_dlkm`, `system_dlkm`).
- With the bootloader unlocked, AVB rollback-index checks should not block older images — **this still has to be proven on the device.**

## Go/no-go test (next step)

1. Back up `efs`, `efs_backup`, `persist` and `modem_userdata` first.
2. Re-capture `fastboot getvar all` in unlocked state → `docs/logs/02-fastboot-getvar-unlocked.txt`.
3. Download the last Android 14 felix factory image. Flash it **without** the bootloader and radio images (`fastboot update` without `flash-all.sh`, or flash partitions one by one).
4. Check that stock Android 14 boots fully, and that Wi-Fi, modem, both displays and touch work.

| Result | Next step |
|---|---|
| ✅ Boots and hardware works | Halium 14 base confirmed → Phase 2 |
| ❌ Does not boot / hardware broken | Return to Android 17 stock (`flash-all` with the current image) and reassess |

## Go/no-go result (2026-11-28) ✅

Flashed `AP2A.240905.003` (last Android 14 for felix, factory zip SHA-256 `e9cd2949…d7e70b3b`) on slot `a`, keeping bootloader `felix-17.0-16466937` and baseband `g5300q-260818-261007-B-16536936`.

Exact sequence (fastboot 37.0.3):

```console
# bootloader
fastboot flash boot_a boot.img
fastboot flash init_boot_a init_boot.img
fastboot flash dtbo_a dtbo.img
fastboot flash vendor_kernel_boot_a vendor_kernel_boot.img
fastboot flash pvmfw_a pvmfw.img
fastboot flash vendor_boot_a vendor_boot.img
fastboot flash vbmeta_a vbmeta.img
fastboot flash vbmeta_system_a vbmeta_system.img
fastboot flash vbmeta_vendor_a vbmeta_vendor.img
fastboot reboot fastboot
# fastbootd
fastboot wipe-super super_empty.img      # 'update-super' no longer exists in fastboot 37
fastboot flash system system.img
fastboot flash system_dlkm system_dlkm.img
fastboot flash system_ext system_ext.img
fastboot flash product product.img
fastboot flash vendor vendor.img
fastboot flash vendor_dlkm vendor_dlkm.img
fastboot erase userdata
fastboot erase metadata
fastboot reboot
```

Not flashed: `bootloader-*.img`, `radio-*.img`, and the bootloader pieces inside the image zip (`abl`, `bl1`, `bl2`, `bl31`, `gsa`, `ldfw`, `pbl`, `tzsw`, `modem`). `system_other.img` skipped (`--slot-other` not supported by fastboot 37; optional).

Result:
- fastbootd (Android 14 kernel + recovery ramdisk) starts on the Android 17 bootloader.
- Android 14 boots to setup; About phone shows Android 14, both IMEIs and the EID → `efs` and modem intact, Android 17 modem firmware works with the Android 14 vendor.
- Both displays + both touchscreens and Wi-Fi work.
- Kernel `5.10.198-android13-4-00050-g12f3388846c3-ab11920634` (GKI `android13-5.10`), baseband `g5300q-260818-261007-B-16536936`.

## Fallbacks if the test fails

None of these are good:

- **Halium on an Android 15+ vendor** is not supported by UBports today.
- **Mainline Linux:** upstream supports Tensor G1 (gs101), not G2 (gs201).
- There are no finished Ubuntu Touch ports on any Tensor device (the Pixel 6 attempts were never completed).

## References

- [UBports porting introduction](https://docs.ubports.com/en/latest/porting/introduction/Intro.html)
- [UBports forum — porting](https://forums.ubports.com/category/33/porting)
- [LineageOS — felix](https://wiki.lineageos.org/devices/felix/)
- [AOSP — Build Pixel kernels](https://source.android.com/docs/setup/build/building-pixel-kernels)
- [Android Authority — Pixels get kernel 6.1 (March 2025)](https://www.androidauthority.com/pixel-phones-kernel-upgrade-march-update-3532360/)

---

## Update 2026-11-28 — moving to Halium 16 / Android 16 / kernel 6.1

UBports' **Google Pixel 9** port (`community-ports/android16/google-pixel-9/google-zumapro`) runs **Halium 16** on the Android 16 vendor with GKI **6.1**, Ubuntu Touch `24.04-2.x`. It is a Tensor Pixel with the same Google kernel layout as felix. Details in [06-reference-ports.md](06-reference-ports.md).

New decision:

| Component | Choice |
|---|---|
| Halium | **16** |
| Android vendor base | Last **Android 16** felix factory image |
| Kernel | **6.1** — UBports `kernel-android-common` `android14-6.1-halium` + Google felix device/module trees (`android-gs-felix-6.1-android16`) |
| Build | `halium-generic-adaptation-build-tools`, following the Pixel 9 port |
| Bootloader / radio | Still the Android 17 ones, never flashed |

Why: an active Tensor reference port for every later step (system image, graphics, sensors, radio), one kernel tree instead of Google's mixed two-tree build, and the VNDK question solved in practice (Halium 14 on Android 15 for Volla Plinius, Halium 16 on Android 16 for Pixel 9).

Kept from the Android 14 phase: the anti-rollback-safe downgrade procedure (bootloader-free flashing), backups, hardware analysis, and the kernel findings (Mali `find_get_pid` quirk, binder patch is Halium-only, `af_unix` adaptation).

