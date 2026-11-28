# 04 — Device analysis (stock Android 17)

**Date:** 2026-11-28
**Source:** `scripts/collect-device-info.sh` snapshot of stock `CP4A.261105.040.A1` (rooted with Magisk), raw data in `private/backup/2026-11-27/info/` (not published).

> This is the **Android 17** system. The port will run on the **Android 14** vendor (see [02-android-halium-base.md](02-android-halium-base.md)), so kernel version and some HAL versions will differ. The hardware, drivers and overall architecture are the same, and this snapshot is the reference for a working system.

## Summary

| Area | Finding | Impact on the port |
|---|---|---|
| Kernel | GKI `6.1.172-android14-11`, clang 17, 320 modules loaded | Halium options missing → **custom kernel and modules must be built from Google's felix kernel source** |
| Modules | 326 in `/vendor_dlkm`, 59 in `/system_dlkm` | Must match the kernel we build |
| Displays | Two DSI panels, both on `exynos_drm` | Two-display handling is needed from the first graphical boot |
| Fold detection | Hinge angle + Hall sensor come from the **sensors HAL** (AIDL multihal), not from a kernel input device | Phase 4 depends on sensorfw ↔ AIDL sensors HAL |
| Touch | Two STMicro controllers (`fts_ext`, `fst2`) | Map each one to its panel |
| GPU | Mali (`mali_kbase`, `libGLES_mali.so`, `vulkan.mali.so`) | Standard libhybris path |
| HALs | On Android 17 nearly everything is **AIDL** (composer3, sensors, radio, wifi, audio-core partly) | Check UT middleware support for each AIDL HAL on the A14 vendor |
| Storage | `userdata` is f2fs with metadata encryption and hardware-wrapped keys | Reformat `userdata` for Ubuntu Touch |
| Debug logs | `console-ramoops-0` exists in pstore | Kernel log of a failed boot survives a reboot → main debug channel |

## Kernel

```
Linux 6.1.172-android14-11-g8d0115b07367-ab16385437 #1 SMP PREEMPT Fri Sep 18 2026 aarch64
clang 17.0.2 (Android r487747c), LLD 17.0.2
```

- Google **GKI** kernel (`android14-6.1` branch), `CONFIG_MODULE_SIG=y`, `CONFIG_MODULE_SIG_PROTECT=y`.
- `binder.impl=rust` on the command line (Rust binder in use), `binderfs` enabled with `binder,hwbinder,vndbinder`.
- SELinux **Enforcing**. `console=ttynull`, no serial console.
- UFS host controller: `14700000.ufs`. Page size 4 KiB.

### Halium / Ubuntu Touch kernel options

From `/proc/config.gz`:

| Option | Stock | Needed |
|---|---|---|
| `SYSVIPC` | ❌ not set | ✅ required |
| `DEVTMPFS` | ❌ not set | ✅ required |
| `FHANDLE` | ❌ not set | ✅ required (systemd) |
| `VT` | ❌ not set | ✅ usually required |
| `USER_NS`, `PID_NS` | ❌ not set | ✅ required (containers, LXC/Halium) |
| `AUTOFS_FS` | ❌ not set | ✅ systemd |
| `SECURITY_APPARMOR` | ❌ not set (but listed in `CONFIG_LSM`) | ✅ Ubuntu Touch confinement |
| `TMPFS_POSIX_ACL`, `TMPFS_XATTR` | ❌ not set | ✅ systemd |
| `CGROUP_DEVICE`, `CGROUP_PIDS` | ❌ not set | ✅ systemd / LXC |
| `SQUASHFS` | ❌ not set | ✅ rootfs images |
| `USB_CONFIGFS_RNDIS` | ❌ not set (`NCM` is set) | RNDIS or NCM for SSH over USB |
| `FANOTIFY`, `CHECKPOINT_RESTORE` | ❌ not set | nice to have |
| `IKCONFIG_PROC`, `NAMESPACES`, `NET_NS`, `IPC_NS`, `OVERLAY_FS`, `EXT4_FS`, `ANDROID_BINDERFS`, `FW_LOADER_USER_HELPER`, `SECCOMP_FILTER`, `INPUT_UINPUT`, `TUN`, `VETH`, `BRIDGE` | ✅ set | ✅ |

**Conclusion:** the stock GKI cannot boot Ubuntu Touch. Several of these options change kernel structures, so the vendor modules built for the stock GKI would no longer match. The safe route is to **build the kernel and all vendor modules together** from Google's felix kernel manifest (or LineageOS 21's tree for the Android 14 base), with the Halium config fragment applied, and ship our own `boot`, `vendor_boot`/`vendor_kernel_boot`, `vendor_dlkm` and `system_dlkm`.

## Displays

| | Inner | Outer (cover) |
|---|---|---|
| Panel driver | `panel-samsung-ana6707-f10` | `panel-samsung-ea8182-f10` |
| DSI | `dsim0` → `card0-DSI-1` | `dsim1` → `card0-DSI-2` |
| Resolution | 2208 × 1840 | 1080 × 2092 |
| Refresh rates | 120 / 60 / 40 / 30 / 24 / 20 Hz | 120 / 60 / 40 / 30 / 24 / 20 Hz |
| Density | `ro.sf.lcd_density=420` | |

Both connectors report `connected` in DRM. Android's display layout is in `/vendor/etc/displayconfig/display_layout_configuration.xml` (copy in the info snapshot).

## Fold state

Android's `device_state` service defines: `CLOSED`, `HALF_OPENED`, `OPENED`, `REAR_DISPLAY_STATE`, `CONCURRENT_INNER_DEFAULT`, `REAR_DISPLAY_OUTER_DEFAULT`. The state is computed by `FoldableDeviceStateProvider` (framework, Java) from:

| Sensor | Type | Source |
|---|---|---|
| **Hinge Angle (wake-up)** | `android.sensor.hinge_angle` (36) | Google, sensors HAL (multihal, AOC) |
| **DRV5032 Hall Effect Sensor (wake-up)** | `com.google.sensor.hall_effect` (65547) | Texas Instruments, sensors HAL |
| Device Orientation | `android.sensor.device_orientation` (27) | Google, sensors HAL |

A `hall_sensor` kernel module is loaded, but no input device for it appears in `getevent`. Fold detection on Ubuntu Touch will therefore have to go through **sensorfw → AIDL sensors HAL** (`android.hardware.sensors-service.multihal`) and then drive display switching in Lomiri. This is the core of Phase 4.

## Input

| Device | Name | Notes |
|---|---|---|
| `event3` | `fst2` | STMicro touch |
| `event4` | `fts_ext` | STMicro touch (`ftm5` driver) |
| `event5`, `event6` | `cs40l26_input`, `cs40l26_dual_input` | Haptics (Cirrus CS40L26) |
| `event1` | `STM VL53L1 proximity sensor` | Proximity / ToF |
| `event2` | `s2mpg12-power-keys` | Power key |
| `event0` | `gpio_keys` | Volume keys |

To do: confirm which touch controller belongs to which panel (`getevent -l` while touching each screen).

## Other hardware (from loaded modules)

| Function | Driver(s) |
|---|---|
| GPU | `mali_kbase`, `mali_pixel` |
| Wi-Fi | `bcmdhd4389` (Broadcom BCM4389), `cfg80211` as module |
| Bluetooth | `btbcm`, `bluetooth` |
| GNSS | `bcm47765` |
| NFC | `st21nfc` |
| UWB | `aoc_uwb_*` |
| Audio | AOC DSP (`aoc_alsa_dev`, `aoc_*`), speaker amps `snd_soc_cs35l41` |
| Haptics | `cs40l26` |
| Charging / PMIC | `max77759`, `max77779`, `max77729` families |
| USB-C | `tcpci_max77759`, `dwc3_exynos_usb` |
| Fingerprint | `fpc1020_platform_tee` (FPC, side key) |
| Cameras | `lwis` |
| TPU / Edge | `gxp` |

Audio goes through the AOC (always-on compute) DSP, not a plain ALSA codec, so it will need the Android audio HAL through libhybris, not a native ALSA setup.

## HALs (Android 17)

**AIDL:** `graphics.composer3`, `graphics.allocator`, `sensors`, `radio.*` (two slots), `wifi`, `wifi.supplicant`, `bluetooth`, `gnss`, `health`, `power`, `vibrator`, `thermal`, `usb`, `usb.gadget`, `camera.provider`, `biometrics.fingerprint`, `biometrics.face`, `nfc`, `uwb`, `boot`, `keymint`, `gatekeeper`, `contexthub`, `neuralnetworks`.

**HIDL still present:** `audio@7.1`, `audio.effect@7.0`, `soundtrigger@2.3`, `secure_element@1.2`, `cas@1.2`, `media.c2@1.2`.

On the Android 14 vendor the list will be similar (Pixels were already mostly AIDL on Android 14). Each AIDL HAL needs matching support in the Ubuntu Touch middleware (hwcomposer/libhybris for composer3, sensorfw, ofono binder plugin for radio, etc.). Check this against the Halium 14 ports before Phase 3.

## Storage and partitions

- Dynamic partitions in `super` with Virtual A/B (compression, userspace snapshots).
- `vendor/etc/fstab.gs201`: `userdata` is **f2fs** with `fileencryption=::inlinecrypt_optimized+wrappedkey_v0` and metadata encryption. Ubuntu Touch will need `userdata` reformatted.
- Full `sda` layout: [logs/03-sda-gpt-layout.txt](logs/03-sda-gpt-layout.txt).

## Vendor blobs

- `/vendor`: 2989 files, 831 `.so` libraries.
- GPU: `/vendor/lib64/egl/libGLES_mali.so`, `/vendor/lib64/hw/vulkan.mali.so`.
- Audio: `/vendor/lib64/hw/audio.primary.gs201.so`.
- Sensors: `/vendor/bin/hw/android.hardware.sensors-service.multihal`.

The Halium build uses the stock vendor partition, so no blob extraction is needed for Phase 2. The lists are kept for reference.

## Debugging

- `console=ttynull`: no serial console.
- **pstore works**: `/sys/fs/pstore/console-ramoops-0` holds the previous boot's kernel log. After a failed Ubuntu Touch boot, rebooting into stock or recovery and reading pstore will be the main debug channel until SSH over USB works.

## Next steps

1. Go/no-go: flash the Android 14 factory image without bootloader/radio and check it boots (see [02-android-halium-base.md](02-android-halium-base.md)).
2. Run `collect-device-info.sh` again on Android 14 and diff with this snapshot (kernel 5.10 config, HAL versions).
3. Set up the kernel build (felix kernel manifest / LineageOS 21) with the Halium config fragment.
4. Map touch controllers to panels.

---

# Android 14 snapshot (the real port base)

**Date:** 2026-11-28 · **Source:** `private/backup/2026-11-28-a14/info/` · build `AP2A.240905.003`, rooted with Magisk 31.1 (stock `init_boot` SHA-256 `ffaa4a9f129ce85165cb2bd75dcc33e9317cc1db9718092c164ab6302b551caa`).

## Differences from Android 17

| | Android 17 | Android 14 |
|---|---|---|
| Kernel | `6.1.172-android14-11` | **`5.10.198-android13-4`** (GKI `android13-5.10`) |
| Modules | 320 loaded; 326 in `/vendor_dlkm`, 59 in `/system_dlkm` | 245 loaded; 247 in `/vendor_dlkm`, none in `/system_dlkm` |
| `ro.build.version.sdk` / vendor sdk | 37 / 37 | 34 / 34 |
| `ro.board.api_level` | 202604 | **202404** |
| `ro.vndk.version` | – | **not set** |
| Device manifest | – | `target-level="7"` |
| Radio SAP | AIDL | HIDL `radio@1.2::ISap` (other radio HALs AIDL) |
| Mapper | – | HIDL `graphics.mapper@4.0` |
| Rust binder | `binder.impl=rust` | not used |

Same on both: panels (`ana6707` inner on DSI-1, `ea8182` cover on DSI-2, both `connected`), touch controllers (`fts_ext`, `fst2`), hinge angle + DRV5032 Hall sensors in the sensors HAL, fold device states, AIDL `graphics.composer3`, `sensors`, `radio.*`, `wifi`.

## Kernel options (5.10)

Same gaps as on 6.1: `SYSVIPC` (and therefore `IPC_NS`), `DEVTMPFS`, `FHANDLE`, `VT`, `USER_NS`, `PID_NS`, `AUTOFS`, `SECURITY_APPARMOR`, `TMPFS_POSIX_ACL`/`XATTR`, `CGROUP_DEVICE`/`PIDS`, `SQUASHFS`, `USB_CONFIGFS_RNDIS` are **not set**. `CONFIG_MODVERSIONS=y` and `MODULE_SIG_PROTECT=y`: the kernel and all 247 vendor modules have to be rebuilt together.

## ⚠️ Open question: VNDK

This Android 14 vendor (QPR3, `AP2A`) reports **no `ro.vndk.version`** and uses the newer vendor API level scheme (`ro.board.api_level=202404`). The UBports porting notes map the Halium version from the VNDK version (VNDK 34 → Halium 14). It must be confirmed whether:

1. Halium 14 runs on this vendor as is (most likely approach: treat it as API 34 / Halium 14), or
2. an earlier Android 14 build (`UQ1A`/`AP1A`) still sets `ro.vndk.version=34` and is a safer base.

Check offline, without flashing:

```console
cd private/firmware/a14
debugfs -R 'cat /build.prop' vendor.img 2>/dev/null | grep -iE 'vndk|api_level|sdk'
```

and ask in the UBports porting channel before building the system side.

**Result (2026-11-28):** `/vendor/build.prop` of `AP2A.240905.003` has only

```
ro.vendor.build.version.sdk=34
ro.product.first_api_level=33
ro.board.api_level=202404
```

No `ro.vndk.version`: the felix Android 14 QPR3 vendor is already built without VNDK. Working assumption: the vendor is API 34, so `deviceinfo_halium_version="14"` (LineageOS 21, the matching source base, is also QPR3). To be confirmed with UBports porters; plan B is an older Android 14 build (`UQ1A`/`AP1A`) checked the same way.

**Research (2026-11-28):**
- AOSP documents this: from **Android 14 QPR3** the vendor API level is decoupled from the SDK level and uses the `YYYYMM` format (`ro.board.api_level`). [AOSP — API flags](https://source.android.com/docs/core/architecture/api-flags)
- AOSP added `AVendorSupport_getVendorApiLevel()` (libvendorsupport) as the replacement for `ro.vndk.version` on VNDK-deprecated vendors. [commit c0659f01](https://gitlab.e.foundation/e/os/android_system_core/-/commit/c0659f0107014651f24d7d14cc8ce301e6a0467d)
- UBports forum: porters say the **VNDK version** is what selects the Halium version, and assume VNDK deprecation starts with Android 15. Nobody reports a Halium 14 port on an Android 14 QPR3 vendor without `ro.vndk.version`. [UBports forum — Android version and Libhybris](https://forums.ubports.com/post/89264)
- No existing Halium 14 port on a Tensor Pixel was found.

→ Still open; asked on the UBports forum: [topic 12812](https://forums.ubports.com/topic/12812/porting-google-pixel-fold-felix-halium-14-on-an-android-14-qpr3-vendor-without-vndk) (2026-11-28).
