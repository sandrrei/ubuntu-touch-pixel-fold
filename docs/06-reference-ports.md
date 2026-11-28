# 06 — Reference ports (2026-11-28)

Searched UBports' GitLab (`ubports/porting`, 110 groups) for ports close to felix. Device repos cloned to `~/dev/ubports-refs/`.

## Candidates

| Port | Halium | Kernel | Vendor | Why it matters |
|---|---|---|---|---|
| **Google Pixel 9 / 9 Pro / 9a** — `community-ports/android16/google-pixel-9/google-zumapro` | **16** | GKI **6.1** (`kernel-android-common` `android14-6.1-halium`) + Google `private/devices` and `private/google-modules` (`halium-16.0`) | Android 16 | **Tensor** Pixel, same Google kernel layout as felix (`private/devices`, `private/google-modules`, Mali, AOC, `vendor_kernel_boot`). Active (last push 2026-11-22). Ubuntu Touch `24.04-2.x`. |
| Volla Phone Plinius — `reference-device-ports/halium-14/volla-phone-plinius/volla-ansuz` | 14 | GKI 6.1 (`android14-6.1-halium`) | Android 15 (`volla-15.0`) | UBports reference port; Halium 14 running on an Android 15 vendor (no VNDK). |
| Zinwa Q25 — `community-ports/android12/zinwa-q25/zinwa-q25` | 12 | GKI 5.10 (`common-android12-5.10-halium`) | Android 12 | The port UBports' 5.10 patches were written for. |

## Pixel 9 port — how it works

`deviceinfo.common` + `deviceinfo.<codename>` are concatenated by `build.sh`, then built with `halium-generic-adaptation-build-tools` branch `personal/notkit/build-kleaf-modules` (kernel + external modules from source).

Key `deviceinfo` settings:

```sh
deviceinfo_kernel_source="https://gitlab.com/ubports/porting/community-ports/android12/generic/kernel-android-common.git"
deviceinfo_kernel_source_branch="android14-6.1-halium"
deviceinfo_kernel_extra_repos="
private/devices=…/kernel-google-gs-6.1-devices.git#halium-16.0
private/google-modules=…/kernel-google-gs-6.1-google-modules.git#halium-16.0
"
deviceinfo_kernel_defconfig="gki_defconfig private/devices/google/zumapro/zumapro_defconfig private/devices/google/caimito/caimito_defconfig halium.config"
deviceinfo_kernel_external_modules="private/google-modules/soc/gs … private/google-modules/gpu/mali_kbase …"
deviceinfo_kernel_vendor_cmdline="lsm=landlock,lockdown,yama,loadpin,safesetid,integrity,apparmor,selinux console=tty0 … systempart=/dev/mapper/system …"
deviceinfo_bootimg_header_version="4"
deviceinfo_bootimg_has_init_boot_partition="true"
deviceinfo_bootimg_has_vendor_kernel_boot_partition="true"
deviceinfo_vendor_kernel_boot_modules="vendor_kernel_boot.modules"
deviceinfo_halium_version="16"
deviceinfo_ubuntu_touch_release="24.04-2.x"
deviceinfo_use_unified_recovery="true"
```

Notes:

- **One** kernel tree (UBports' generic GKI with all Halium patches) + Google's device/module repos, built together — avoids the two-tree problem of Google's `build_felix.sh` mixed build.
- AppArmor is made the active LSM with **`lsm=` on the kernel command line**, not by changing `CONFIG_LSM`.
- `prop.halium` (recovery) removes `system_ext`, `product`, the `_b` partitions etc. from `super` to make room for a 4500 MB `system_a`.
- Overlay workarounds worth reusing on felix (same Mali/Tensor stack):
  - `kernel.pid_max = 99999` — `libGLES_mali` fails with 6-digit pids (camera HAL crash loop).
  - `HYBRIS_LD_LIBRARY_PATH=/vendor/lib64/hw` — gralloc mapper (`mapper.pixel.so`) not found by the hybris linker.
  - `GLIBC_TUNABLES=glibc.rtld.optional_static_tls=4096`.

## What this means for felix

- The VNDK question (see [04](04-device-analysis.md)) is answered in practice: Halium 14 runs on an Android 15 vendor (Volla Plinius) and Halium 16 on an Android 16 vendor (Pixel 9), both without VNDK.
- Google publishes felix's kernel for Android 16 on 6.1 (`android-gs-felix-6.1-android16`), the same generation as the Pixel 9 port (`android-gs-caimito-6.1-android16`).
- Option to evaluate: move felix from Halium 14 / Android 14 / 5.10 to **Halium 16 / Android 16 / 6.1**, following the Pixel 9 port.
