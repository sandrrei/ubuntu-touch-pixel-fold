# 07 — Android 16 base: device analysis and Halium 16 plan

Snapshot taken 2026-11-28 on Android 16 `CP1A.260505.005` (security patch 2026-05-05), rooted with Magisk, using `scripts/collect-device-info.sh`. Raw data stays in `private/` (not published). This doc compares felix with UBports' Pixel 9 port (`google-zumapro`, see [06](06-reference-ports.md)).

## Platform facts

| Item | felix (Android 16) | Pixel 9 port (zumapro) |
|---|---|---|
| Kernel | `6.1.145-android14-11-gfa1d6308d1fe-ab14691759`, clang `r487747c` | `android14-6.1-halium`, clang `r487747c`, localversion `-android14-11` |
| SoC / platform | `gs201` | `zuma` / `zumapro` |
| `ro.board.api_level` | `202504` (vendor API, no `ro.vndk.version`) | Android 16 vendor |
| `ro.vendor.build.version.sdk` | 36 | 36 |
| `ro.product.first_api_level` | 33 | — |
| UFS controller (`androidboot.boot_devices`) | `14700000.ufs` | `13200000.ufs` |
| UART / earlycon | `exynos4210,0x10A00000` (from `vendor_boot` cmdline) | `exynos4210,0x10870000` |
| Boot images | `boot` (v4), `init_boot`, `vendor_boot` (v4), `vendor_kernel_boot` (v4, ramdisk + DTB), `dtbo`, `pvmfw` | same layout |
| Dynamic partitions | yes (`super`) | yes |
| Hypervisor | `kvm-arm.mode=protected` (pKVM) | port uses `kvm-arm.mode=nvhe` |

The Android 16 vendor has the same "no VNDK" layout as the Android 14 QPR3 one. That is fine here: the Pixel 9 port runs Halium 16 on exactly this kind of vendor.

## Kernel config (running 6.1 GKI)

- `CONFIG_LSM` already lists AppArmor (`landlock,lockdown,yama,loadpin,safesetid,integrity,selinux,smack,tomoyo,apparmor,bpf`), but `CONFIG_SECURITY_APPARMOR` is **not built**. The port enables it in `halium.config` and puts AppArmor before SELinux with `lsm=` on the kernel cmdline, like the Pixel 9.
- Off in stock, needed by Halium/Ubuntu Touch: `FHANDLE`, `SYSVIPC`, `IPC_NS`, `PID_NS`, `USER_NS`, `VT`, `POSIX_MQUEUE`, `DEVTMPFS`, `AUTOFS_FS`, `SECURITY_APPARMOR`, `SQUASHFS`, `BT_HCIVHCI`, `USB_CONFIGFS_RNDIS`. All of these come from UBports' `halium.config` on `android14-6.1-halium`; nothing felix-specific.
- Already on: `NET_NS`, `UTS_NS`, `NULL_TTY`, `ANDROID_BINDERFS`, `OVERLAY_FS`, `MODULE_SIG_PROTECT`.

## Kernel cmdline

The stock cmdline is the bootloader's part plus the `vendor_boot` cmdline. The `vendor_boot` part (felix):

```
swiotlb=noforce fips140.load_sequential=1 exynos_drm.load_sequential=1 panel-samsung-ana6707-f10.load_sequential=1 s2mpg12-regulator.load_sequential=1 ... earlycon=exynos4210,0x10A00000 console=ttySAC0,115200 androidboot.console=ttySAC0 printk.devkmsg=on cma_sysfs.experimental=Y rcupdate.rcu_expedited=1 rcu_nocbs=all rcutree.enable_rcu_lazy stack_depot_disable=off page_pinner=on swiotlb=1024 cgroup.memory=nokmem disable_dma32=on rodata=on at24.write_timeout=100 log_buf_len=1024K android_arch_task_struct_size=512 bootconfig
```

The bootloader adds the panel names (`exynos_drm.panel_name=dsim0:samsung-ana6707-f10`, `exynos_drm.sec_panel_name=dsim1:ea8182-f10`), UFS FIPS ranges and `kvm-arm.*`. The port does not need to set those.

Draft vendor cmdline for felix, following the Pixel 9 one:

```
lsm=landlock,lockdown,yama,loadpin,safesetid,integrity,apparmor,selinux console=tty0 earlycon=exynos4210,0x10A00000 console=ttySAC0,115200 androidboot.console=ttySAC0 printk.devkmsg=on cgroup.memory=nokmem rcupdate.rcu_expedited=1 rcu_nocbs=all rcutree.enable_rcu_lazy swiotlb=noforce disable_dma32=on at24.write_timeout=100 log_buf_len=1024K exynos_drm.load_sequential=1 panel-samsung-ana6707-f10.load_sequential=1 s2mpg12-regulator.load_sequential=1 bootconfig systempart=/dev/mapper/system kvm-arm.mode=nvhe
```

`fips140.load_sequential` is dropped: `fips140.ko` is tied to Google's signed GKI build and is not in the port's module list (the Pixel 9 port drops it too).

## vendor_kernel_boot modules

Extracted from the Android 16 `vendor_kernel_boot.img` ramdisk (`lib/modules/modules.load`, 200 modules, in load order). Saved as [`device/vendor_kernel_boot.modules`](../device/vendor_kernel_boot.modules) with `fips140.ko` removed (199 modules).

Compared with the Pixel 9 list (215 modules): 44 modules are felix-only and 59 are zuma-only. The felix-only ones are the GS201 parts:

- PMICs `s2mpg12` / `s2mpg13` (+ regulator, powermeter, key, RTC, gpio, thermal);
- `samsung_iommu` and `pkvm-s2mpu` (non-`v9`);
- `pcie-exynos-gs201-rc-cal`, `phy-exynos-usbdrd-super`, `exynos_mct`;
- charger `max77729`;
- panels `panel-samsung-ana6707-f10` (inner) and `panel-samsung-ea8182-f10` (cover);
- `hall_sensor`, `heatmap`, `goodixfp`;
- audio `snd-soc-cs35l41` and `wm-adsp`;
- the AOC character/control/UWB devices.

So felix cannot reuse the zumapro module tree as-is. It needs the gs201/felix device configs and the module directories they reference.

## HALs and hardware (Android 16)

- AIDL HALs present: graphics composer3 + allocator, sensors, power + power.stats, health, vibrator, lights, USB + gadget, Wi-Fi + supplicant, Bluetooth (+ audio, finder, ranging), GNSS, camera provider, fingerprint (FPC) and face, radio (dual slot: config/data/messaging/modem/network/sim/voice).
- `ro.hardware.egl=mali`, `ro.hardware.vulkan=mali`. Keystore and gatekeeper are Trusty.
- Both panels are connected: `card0-DSI-1` (inner) and `card0-DSI-2` (cover).
- Fold detection:
  - `Hinge Angle (wake-up)`, `android.sensor.hinge_angle`;
  - `DRV5032 Hall Effect Sensor (wake-up)`, `com.google.sensor.hall_effect`.
  Both come through the sensors HAL (AOC sensor hub), not through an input device. Android maps them to device states `CLOSED`, `HALF_OPENED`, `OPENED`, `REAR_DISPLAY_STATE`, `CONCURRENT_INNER_DEFAULT` and `REAR_DISPLAY_OUTER_DEFAULT`. For Ubuntu Touch, fold switching will have to read the hinge-angle sensor through the sensors HAL (sensorfw).
- Relevant loaded modules: `mali_kbase`, `mali_pixel`, `bcmdhd4389` (Wi-Fi), `fst2` + `goog_touch_interface` (touch), `hall_sensor`, `aoc_*`, `exynos_drm`, `gs_panel`, `panel_samsung_ana6707_f10`, `panel_samsung_ea8182_f10`.

## Kernel source plan (6.1)

Google publishes felix 6.1 as the manifest branch `android-gs-felix-6.1-android16` (GKI `android14-6.1`), with felix and gs201 device trees under `kernel/devices/google/` and shared `google-modules` repos.

UBports' Pixel 9 port builds with:
- one kernel tree, `kernel-android-common` `android14-6.1-halium`, containing all Halium patches;
- `private/devices` and `private/google-modules` as UBports forks (branch `halium-16.0`), built with `halium-generic-adaptation-build-tools` `personal/notkit/build-kleaf-modules`.

To decide:

1. Do UBports' `kernel-google-gs-6.1-devices` / `kernel-google-gs-6.1-google-modules` (`halium-16.0`) already contain `google/gs201` and `google/felix` and the felix modules (panels, `fst2`, `bcmdhd4389`, `cs35l41`, `s2mpg12/13`)?
   - If yes, felix only needs a new device repo (`deviceinfo`), like `tegu` did.
   - If no, fork Google's felix `android-gs-felix-6.1-android16` device/module repos, and port UBports' `halium-16.0` changes on top of them (`git log` of the UBports forks shows what they changed).
2. Once that is known, write `deviceinfo` for felix: `deviceinfo_kernel_defconfig`, `Kconfig.ext`, `dtstree`, `dtb`/`dtbo` lists (gs201 + felix boards), `deviceinfo_kernel_external_modules`, `BCMDHD=4389`.

## Draft files

- [`device/vendor_kernel_boot.modules`](../device/vendor_kernel_boot.modules) — felix module load list for `vendor_kernel_boot`.
- [`device/bootconfig`](../device/bootconfig) — `androidboot.boot_devices=14700000.ufs`.

They will move to the felix device repo once it exists.
