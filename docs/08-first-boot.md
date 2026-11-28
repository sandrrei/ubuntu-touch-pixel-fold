# 08 — First boot of Ubuntu Touch on felix

2026-11-28. Halium 16 / Ubuntu Touch 24.04-2.x on the Android 16 vendor (`CP1A.260505.005`), the Android 17 bootloader and the stock baseband. Device repo: [sandrrei/google-felix](https://github.com/sandrrei/google-felix).

## Build

```bash
cd ~/dev/google-felix
./build.sh -b workdir                                    # kernel, modules, boot images, device tarball
./build/prepare-fake-ota.sh out/device_felix.tar.xz ota  # fetch the UT 24.04-2.x rootfs + Halium 16 system
./build/system-image-from-ota.sh ota/ubuntu_command out  # boot, init_boot, vendor_boot, vendor_kernel_boot, dtbo, rootfs.img
```

`out/system.img` is not needed: the Android system image is inside `rootfs.img` (`/var/lib/lxc/android/system.img`).

## Flashing

Slot A only. Bootloader, radio and `vbmeta` are not touched (`vbmeta` already has verification disabled).

```bash
# bootloader
fastboot flash boot boot.img
fastboot flash init_boot init_boot.img
fastboot flash vendor_boot vendor_boot.img
fastboot flash vendor_kernel_boot vendor_kernel_boot.img
fastboot flash dtbo dtbo.img
# fastbootd (UBports recovery)
fastboot reboot fastboot
fastboot delete-logical-partition product_a
fastboot delete-logical-partition system_ext_a
fastboot resize-logical-partition system_a 4718592000
fastboot flash system_a rootfs.img      # must be system_a: this fastbootd does not add the slot suffix
fastboot erase userdata                 # the initrd formats it as ext4 on first boot
fastboot erase metadata
fastboot reboot
```

To go back to Android, use the Android 16 procedure in [02](02-android-halium-base.md): it runs `wipe-super`, which restores the `super` layout.

## What works

- The 6.1 kernel boots with all 199 `vendor_kernel_boot` modules, both panels and both touchscreens.
- The UBports recovery (fastbootd and adb) works.
- The initrd formats `userdata` and boots the rootfs. The LXC Android container starts.
- Lomiri shows the setup wizard, the app drawer and the on-screen keyboard.
- SSH works over USB (RNDIS, `10.15.19.82`).
- The fold state can be read from the Hall sensor.

## Problems found and fixed

| Symptom | Cause | Fix |
|---|---|---|
| `display/samsung` modpost: `hdcp/samsung/Module.symvers: No such file` | `display/samsung` needs `hdcp/samsung` symbols, but gs201/felix `BUILD.bazel` does not list it | add `private/google-modules/hdcp/samsung` to `deviceinfo_kernel_external_modules` |
| Phone never shows up on USB (`Config c/1 of g1 needs at least one function`, `udc 11210000.dwc3: failed to start g1: -22`) | the usb-moded configurator and the initrd telnet both use `rndis.usb0`, but GKI 6.1 has no RNDIS | `kernel/felix-halium.config`: `CONFIG_USB_CONFIGFS_RNDIS=y` |
| After boot, USB is only an empty mass-storage gadget | default usb-moded mode is `mtp`, which needs Android `f_mtp` (`mtp.mtp`), not in GKI | `overlay/system/etc/usb-moded/90-device-specific-config.ini`: `mode=developer_mode` (RNDIS + SSH) |
| SSH refused | UT ships SSH disabled and key-only | `ssh.service` enabled in the rootfs, key in `/userdata/user-data/phablet/.ssh/authorized_keys` |
| Inner touch lands in the wrong place (E → I) | `fst2` (inner) reports landscape 2208×1840, panel runs portrait 1840×2208 | udev `LIBINPUT_CALIBRATION_MATRIX="0 -1 1 1 0 0"` for `fst2` |
| Phone powers off when Lomiri is not running | `systemd-logind` defaults: power key → poweroff; Hall sensor → lid → suspend | `overlay/system/etc/systemd/logind.conf.d/50-felix.conf` (ignore both) |
| On-screen keyboard missing after `lightdm` restart | `maliit-server` loses its Mir connection and does not reconnect | `systemctl --user restart maliit-server` (workaround) |

Note: the device boots into **charger mode** (`bootmode:charger`) after a power-off with USB plugged in. The screen then shows only the battery animation. A software reboot (`sudo reboot`, `fastboot reboot`) boots normally.

## Device facts learned

- **Touchscreens:**
  - `fst2` (event4, X 0–2207 / Y 0–1839) is the **inner** panel;
  - `fts_ext` (event5, 1080×2092) is the **cover** panel.
- **Displays as seen by Mir/qtmir:**
  - output 1 = `LVDS-1` = **inner** `ana6707`, 1840×2208, scale 2.5;
  - output 2 = `DisplayPort-2` = **cover** `ea8182`, 1080×2092, scale 1.
- **Hall sensor** (`hall_sensor` / `drv5032`):
  - `/sys/devices/platform/hall_sensor/state`: `0` = open, `1` = closed;
  - writing `1` to `enable` creates the `hall effect sensor` input device;
  - something disables it after boot, most likely the Android sensors HAL, which reads the Hall sensor through AOC.

## Open problem: two built-in panels

Lomiri decides only from `Screens.count`:
- `OrientedShell.qml`: `overrideDeviceName: Screens.count > 1 ? "desktop" : false`, and `oskEnabled` only when `Screens.count === 1`;
- `ShellScreen.qml`: with more than one screen, screen 0 becomes a virtual touchpad (`DisabledScreenNotice`) and screen 1 runs the desktop shell.

So the cover panel is treated as an external monitor. The cover shows the desktop (windowed) shell at scale 1, and the inner panel shows "your device is connected to an external display, use this screen as a touchpad".

Tried:
- `lomiri-system-compositor --display-config=single`: accepted, but only by the system compositor. Lomiri still sees both outputs.
- `MIR_SERVER_DISPLAY_CONFIG=single` for Lomiri: Lomiri aborts with `unrecognised option` and lightdm loops, giving a black screen. **Do not use.**
- Patched `ShellScreen.qml` / `OrientedShell.qml` (shell on screen 0 only, cover blank, no desktop override, OSK not tied to `Screens.count`):
  - Lomiri runs, and the inner panel shows the normal lock screen. Touch works and the indicator panel pulls down.
  - The on-screen keyboard never appears, even with `gsettings set com.lomiri.Shell always-show-osk true` and a clean boot. `maliit-server` reports a zero-width surface (`keyboard is reporting <x y w h>: < 0 -20 0 20 >`; when it worked in touchpad mode it was `< 0 1504 1840 0 >`), and tapping a text field logs nothing.
  - After the display times out, the power key does not turn it back on.
  - Likely cause: Lomiri still creates two screen windows, and the OSK surface ends up tied to the blank cover window.
  - Reverted to the stock QML. The patched files are kept for reference (`~/qml-felix/` on the device).
  - The earlier "black screen" with the patch was only the display timing out. The old logind settings then powered the phone off on the power key.

Conclusion: hiding the second panel in QML is not enough, because Lomiri itself has to see a single output. Next step: look at how qtmir's `ScreensModel` decides which outputs are "used", and find a clean way to mark the inactive panel unused from the Hall sensor state. Also check whether other dual-display Ubuntu Touch ports already solved this.

Also seen:
- The UI follows the accelerometer, but on the inner panel it is off by 90°. The inner panel is mounted rotated relative to the sensor axes, so the orientations need remapping in `felix.yaml`.
- After a normal reboot with the stock QML, both panels show an image again.
