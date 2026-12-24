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
# bootloader again: erase fails in fastbootd ("Partition doesn't exist")
fastboot reboot bootloader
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
- Wi-Fi connects; installing an app from the OpenStore works (2026-11-29, TechCard).
- Cameras: rear and front on both panels, photos upright in every position (2026-11-29).
- Audio: speaker (ringtones, YouTube), microphone and volume keys (2026-11-29).
- Cellular: calls in and out, SMS, LTE mobile data (2026-11-29).
- Bluetooth: pairing (laptop, speaker), A2DP audio (2026-11-29).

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
| `lomiri-system-compositor` dies with signal 11 right after `Selected Mir display format : 1`, on every start, also with stock qtmir | after an earlier compositor crash, the Android `vendor.hwcomposer-3` service is left in a bad state (still reported `running`) | restart it before lightdm: `sudo setprop ctl.restart vendor.hwcomposer-3` (see below) |
| Black screen after login when lightdm was restarted by hand | lightdm started a separate greeter (`--mode=greeter`) because the old `phablet` session still existed, then switched back to that session, which no longer had Lomiri | not a bug in the port; a clean restart (or reboot) starts `lomiri --mode=full-greeter` again |

Note: the device boots into **charger mode** (`bootmode:charger`) after a power-off with USB plugged in. The screen then shows only the battery animation. A software reboot (`sudo reboot`, `fastboot reboot`) boots normally.

## Device facts learned

- **Touchscreens:**
  - `fst2` (event4, X 0–2207 / Y 0–1839) is the **inner** panel;
  - `fts_ext` (event5, 1080×2092) is the **cover** panel.
- **Displays as seen by Mir/qtmir:**
  - output 1 = `LVDS-1` = **inner** `ana6707`, 1840×2208, scale 2.5;
  - output 2 = `DisplayPort-2` = **cover** `ea8182`, 1080×2092, scale 1.
- **Hall sensor** (`hall_sensor` / `drv5032`):
  - input device `hall effect sensor` (`event2`, group `android_input`, which `phablet` is in) with an `SW_LID` switch: `1` = closed, `0` = open. This is the reliable source.
  - `/sys/devices/platform/hall_sensor/state` is only valid while `enable` is `1`; then it reads `1` = open, `0` = closed. With the sensor disabled it keeps a stale value, which first made it look like the opposite.
  - `enable` is write-only. Writing `1` creates the input device. The vendor's `/vendor/etc/init/hw/init.felix.rc` writes `enable 0` `on init` (bootmode normal/unknown/factory), after udev switched it on. Fixed with a Halium overlay copy of that file that writes `1` (`overlay/system/usr/share/halium-overlay/vendor/etc/init/hw/init.felix.rc`, bind-mounted by `mount-halium-overlay`). Verified: the input device exists right after boot and qtmir never has to re-enable it.

Clean compositor restart, used for all the tests below:

```bash
sudo systemctl stop lightdm; sudo setprop ctl.restart vendor.hwcomposer-3; sleep 4
sudo systemctl reset-failed lightdm; sudo systemctl start lightdm
```

## Two built-in panels (solved with a qtmir patch)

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

- QML v2: same as above, plus switch the cover off through qtmir (`screen.beginConfiguration()`, `cfg.used = false`, `screen.applyConfiguration(cfg)`).
  - The call succeeds (`qml: felix: screen 1 used -> false applied: true`) and Mir reconfigures.
  - Right after that, Mir reports `Output 2: DisplayPort connected, used` again, and the keyboard is still zero-width.

### What the qtmir / Lomiri code says

Sources: `qtmir` (`src/platforms/mirserver`) and `lomiri` (`plugins/WindowManager`), matching the installed qtmir 0.7.2 and lomiri 0.5.0.

- `DisplayConfigurationPolicy::apply_to()`: when an LVDS/DSI panel is present and more than one output is connected, every non-LVDS/DSI output gets `form_factor = monitor` and `scale = 1`. The cover panel shows up as `DisplayPort`, so it is always treated as a monitor.
- `ScreensModel::updateInternal()` creates a `PlatformScreen` for every **connected** output, used or not. For unused outputs it only hides their windows. So Lomiri's `Screens.count` (`plugins/WindowManager/Screens.cpp`) stays at 2 even after `used = false`.
- `ScreensController::setOutputConfiguration()` / `Screen.applyConfiguration()` can change `used`, `scale` and `formFactor` at runtime (`ScreenConfig` in `plugins/WindowManager/Screen.h`).

Conclusion: no QML-only solution. The clean fix is a small qtmir patch:
1. In `DisplayConfigurationPolicy`, on a device with two built-in panels, mark the inactive panel `used = false` and keep the active one `form_factor = phone` with the deviceinfo scale.
2. In `ScreensModel`, skip outputs with `used = false`, so Lomiri sees exactly one screen and runs its normal phone/tablet shell with the on-screen keyboard. No QML changes.
3. Switch the used output when the Hall sensor state changes.

This needs a rebuilt `qtmir` package (arm64, Ubuntu 24.04 / UT 24.04-2.x). Stock QML is back on the device.

Also seen:
- The UI follows the accelerometer, but on the inner panel it is off by 90°. The inner panel is mounted rotated relative to the sensor axes, so the orientations need remapping in `felix.yaml`.
- After a normal reboot with the stock QML, both panels show an image again.

### The qtmir patch — working ✅

Built from qtmir `ubports/24.04-2.x` (commit `59ab057`, the version installed on 24.04-2.x) in an arm64 Docker container: [tools/qtmir-build/](../tools/qtmir-build/). Only the Mir 1 / Qt 5 variant (`libqt5mir1server.so.1`) is needed. The `main` branch does not work: it needs symbols (`BasicSetDisplayConfigurationStorage`) that the installed Mir does not have.

[`0001-felix-foldable-panels.patch`](../tools/qtmir-build/patches/0001-felix-foldable-panels.patch), enabled only with `QTMIR_FOLDABLE_PANELS=1`:
- `DisplayConfigurationPolicy::apply_to()`: with two or more connected outputs and a built-in LVDS/DSI panel, read the fold state: `SW_LID` of the input device named `QTMIR_FOLD_INPUT_NAME` (default `hall effect sensor`), falling back to `QTMIR_FOLD_STATE_PATH` (default the `hall_sensor/state` file, folded when it reads `QTMIR_FOLD_STATE_CLOSED`, default `0`). Open → only the inner (LVDS) output is used; closed → only the first cover output. The log shows `qtmir.fold: "/dev/input/event2" SW_LID=...` and `qtmir.fold: using output N (inner|cover)`. The active output gets `form_factor = phone`, the deviceinfo scale and position (0,0); the other gets `used = false` and power off.
- `ScreensModel::updateInternal()`: outputs with `used = false` get no `PlatformScreen`, so Lomiri sees `Screens.count == 1`.

One more piece is needed in the **system compositor**. Its default layout clones both panels at (0,0), so the cover showed the left 1080 px of the inner panel's image. `MIR_SERVER_DISPLAY_CONFIG=sidebyside` for LSC only (in `/etc/default/lsc-wrapper.d/60-felix.conf`) puts the unused panel outside Lomiri's area, and it stays dark.

![Inner panel, phone open and held in its normal (landscape) position: Lomiri on one panel, but drawn 90° off](images/09-inner-panel-lomiri.jpg)

Result (2026-11-28):
- one `PlatformScreen` in the Lomiri log;
- phone **closed** at session start → login on the cover panel, with the on-screen keyboard;
- phone **open** → login and the normal shell on the inner panel (keyboard 1840 px wide in portrait, 2208 px in landscape), no touchpad mode; the cover shows the boot splash, then goes dark;
- PIN login works, and rotation follows the accelerometer.

![Cover panel with the phone folded: lock screen, login with on-screen keyboard, home screen](images/10-cover-panel-lomiri.jpg)

Inner panel orientation (fixed ✅). The inner panel scans out in portrait (1840×2208), but the accelerometer's reference is the landscape-held device (hinge vertical), so the UI was 90° off. What was tried:
- `NATIVE_ORIENTATION=landscape` (it comes from `device-info get PrimaryOrientation`, exported by `/usr/bin/ubuntu-touch-session`, so it overrides `/etc/environment`; `/etc/ubuntu-touch-session.d/*.conf` is not read on 24.04): Lomiri then lays out a landscape shell on a portrait surface, so the UI only fills part of the panel. Flipping the readings by 180° on top of it did not help.
- Rotating the Mir output (`output.orientation`): ignored by the Android platform, black screen. On Ubuntu Touch the shell rotates itself in QML.
- **Working:** keep `PrimaryOrientation: Portrait` and rotate the accelerometer readings for the inner panel by 270°: `QTMIR_INNER_SENSOR_ROTATION=270`, added by [`0002-native-orientation.patch`](../tools/qtmir-build/patches/0002-native-orientation.patch) (which also carries TheKit's `NATIVE_ORIENTATION` backport, unused on felix). The UI is upright and full screen when held normally, and follows rotation.
- Cover panel rotation: qtmir only enables the orientation sensor for internal (LVDS/eDP/DSI) outputs, and the cover is reported as DisplayPort, so it never rotated. With `QTMIR_FOLDABLE_PANELS=1` the patch enables it for the cover too. Portrait was right but both landscape directions were upside down: the cover faces away from the accelerometer's reference, so left and right are mirrored. `QTMIR_COVER_SENSOR_MIRROR=1` swaps them; the cover now rotates correctly in all four directions.

![Inner panel upright, landscape and portrait](images/11-inner-panel-upright.jpg)

![Inner panel after login: home screen with the launcher](images/12-inner-panel-home.jpg)

Other findings:
- After a manual lightdm restart, `maliit-server` starts before Lomiri's socket exists, fails 11 times and systemd gives up, so there is no keyboard. Fixed with a user-unit drop-in (`StartLimitIntervalSec=0`, `RestartSec=2`).
- With Lomiri running on one panel, folding or unfolding the phone leaves the other panel showing stale content, and a Lomiri crash then also takes down the system compositor. Live switching is the next step.

Device changes (all in [google-felix](https://github.com/sandrrei/google-felix) `overlay/`):

| File | Content |
|---|---|
| `/usr/lib/aarch64-linux-gnu/libqt5mir1server.so.1` | patched qtmir, stripped (temporary: a qtmir upgrade overwrites it) |
| `/etc/environment` | `QTMIR_FOLDABLE_PANELS=1`, `QTMIR_INNER_SENSOR_ROTATION=270`, `QTMIR_COVER_SENSOR_MIRROR=1` |
| `/etc/udev/rules.d/99-felix-hall.rules` | Hall sensor `enable=1` at boot |
| `/usr/lib/systemd/user/maliit-server.service.d/felix-restart.conf` | keep retrying the keyboard server |
| `/etc/default/lsc-wrapper.d/60-felix.conf` | `export MIR_SERVER_DISPLAY_CONFIG=sidebyside` |

Next (done, see below):
1. ~~Switch panels live on fold/unfold~~: watch the Hall sensor in qtmir and re-apply the display configuration. `hall_sensor/enable` must stay `1`.
2. ~~Fix the inner panel's native orientation.~~ Done, see above. The panel scans out in portrait (1840×2208), but the inner screen is used in landscape (hinge vertical), which is also the accelerometer's reference. Held normally, the sensor reports "top up", Lomiri keeps the panel's native portrait layout, and the UI top ends up on the left edge (photo above). The fix is to report a landscape native orientation for the inner panel, as the `focal_-_foldable` qtmir branch does ("PlatformScreen: allow overriding native orientation"), so Lomiri rotates the shell by 90°.
3. Boot splash is off-centre on the inner panel.
4. Ship qtmir as a proper package instead of an overlay file.


### Live panel switching on fold/unfold — working ✅

2026-11-29. Folding or unfolding the phone with Lomiri running moves the shell to the other panel within about a second, keeping the session (lock state, PIN, apps).

[`0003-felix-fold-live-switch.patch`](../tools/qtmir-build/patches/0003-felix-fold-live-switch.patch):
- A thread in `ScreensController` watches `SW_LID` on the `hall effect sensor` input device. On a change (300 ms debounce) it takes the current configuration, runs it through `DisplayConfigurationPolicy` (0001) and applies it with `set_base_configuration()`. `ScreensModel` then drops the old screen and adds the new one, like a monitor hotplug.
- Only one watcher per process.
- If the input device disappears (the Android sensors HAL switches the Hall sensor off), it writes `1` to `QTMIR_FOLD_ENABLE_PATH` and retries every 2 s.
- After each switch it runs `QTMIR_FOLD_SWITCH_COMMAND` (felix: `systemctl --user restart maliit-server`). The on-screen keyboard's surface otherwise stays on the old panel: it types, but is invisible.
- While folded it copies the brightness of `QTMIR_BRIGHTNESS_SOURCE` (panel0, the only backlight repowerd drives) to `QTMIR_COVER_BRIGHTNESS` (panel1), scaled. Otherwise the power key turns the display on but the cover stays at brightness 0 (black); only touching it lit it.

0001 additions: the unused panel is switched off physically (`bl_power` 4 via `QTMIR_INNER_PANEL_POWER` / `QTMIR_COVER_PANEL_POWER`; Mir's `power_mode` does not reach the panel on the Android platform, so the cover kept showing a mirrored copy of the inner UI) and its touchscreen is stopped (`inhibited` via `QTMIR_INNER_TOUCH_NAME=fst2` / `QTMIR_COVER_TOUCH_NAME=fts_ext`), because touching the dark cover still moved the inner UI.

[`0004-log-display-configuration-errors.patch`](../tools/qtmir-build/patches/0004-log-display-configuration-errors.patch): qtmir ignored `configuration_failed()`, so a rejected configuration (Mir silently restores the previous one) left no trace. Now logged.

Findings on the way:
- The first live-switch attempt looked rejected ("old configuration came back"). It was not Mir: the test ran with the Hall sensor disabled and a half-restarted session. With a clean restart (`~/felix-restart.sh`, which also resets the failed `lomiri-full-greeter`/`maliit-server` units) it works.
- Keeping both panels `used` in Mir and only hiding one from the shell does not work: the nested display creates one surface per group of overlapping outputs (`calculate_best_outputs()`), so with both at (0,0) only the larger panel gets a display buffer and Lomiri crashes.
- `/sys/class/backlight/panel0-backlight` = inner (DSI `1c2c0000`), `panel1-backlight` = cover (DSI `1c2d0000`). OLED: brightness 0 is black; `bl_power` 4 switches the panel off.
- `/sys/class/input/inputN/inhibited` (kernel 6.1) stops a touchscreen's events without closing it.

With the Hall sensor enabled from boot, closing the phone switched the display off: UPower sees the `hall effect sensor` as a laptop lid (`LidIsPresent`/`LidIsClosed`), and repowerd ("repowerd handles idle and lid") switches the display off on lid close and refuses `setScreenPowerMode("on")` while the lid is closed. Removing the `power-switch` udev tag (logind) or `ID_INPUT_SWITCH` did not help; `IgnoreLid=true` in `/etc/UPower/UPower.conf` does (`LidIsPresent` becomes false). Now the cover lights up on its own when the phone is closed.

Device files (google-felix `overlay/`): `/etc/environment` (all `QTMIR_*` variables), `/etc/udev/rules.d/99-felix-hall.rules` (Hall `enable=1` at boot; group `android_input` write access to `enable`, both `bl_power`, panel1 `brightness` and the two touchscreens' `inhibited`).

Still open:
- ~~The `hall effect sensor` device disappears~~: fixed, the vendor `init.felix.rc` switched it off at boot (see Hall sensor above). `QTMIR_FOLD_ENABLE_PATH` stays as a safety net.
- Restarting the keyboard server is a workaround; Lomiri should move the OSK surface itself.
- A failed brightness write is logged once when the display goes off (harmless).

## Audio — speaker working ✅

2026-11-29. PulseAudio (`module-droid-discover` → `module-droid-card-30`, built for API 30 / Android 11) loads the vendor HIDL 7.1 audio HAL (`audio.primary.gs201.so`) in-process through libhybris. That is why Halium disables `vendor.audio-hal` in `init.disabled.rc`. Before the fixes PulseAudio only had `sink.fake.sco`.

What stopped it, in order:

1. **Policy file not parsed.** `/vendor/etc/audio_policy_configuration.xml` (version 7.0) uses `AUDIO_OUTPUT_FLAG_SPATIALIZER`, unknown to the module. Replaced by `AUDIO_OUTPUT_FLAG_DIRECT`; the Bluetooth audio module `xi:include` is disabled.
2. **SEGV while loading the HAL.** The vendor libraries use Bionic TLS. The compositor gets `LD_PRELOAD=libtls-padding.so` from `lsc-wrapper`, PulseAudio did not. A user drop-in `pulseaudio.service.d/hybris.conf` adds it, plus `GLIBC_TUNABLES=glibc.rtld.optional_static_tls=4096` (also used by the Pixel 9a port).
3. **SEGV in `pa_droid_profile_set_default_new()`** (gdb backtrace). The module skips the BLE device ports (`AUDIO_DEVICE_OUT_BLE_HEADSET`, `_BLE_SPEAKER`, `AUDIO_DEVICE_IN_BLE_HEADSET`: "Ignore <devicePort> with unknown device"), but the routes still name them, and building the default profile dereferences the missing sink. Removed the BLE device ports, their two routes and `BLE Headset Mic` from the input routes.
4. **"Couldn't find compatible configuration for mix port primary output".** `primary output` and `deep buffer` only have an `AUDIO_FORMAT_PCM_FLOAT` profile, ignored by the module ("Unknown format entries"), so the speaker sink could not be opened. Added a `PCM_16_BIT`, 48 kHz stereo profile: the HAL accepts it.
5. **Abort in `pa_droid_extevdev_free()`.** With no `/sys/class/switch/h2w`, the module looks for an input device with headset switches (`SW_HEADPHONE_INSERT` / `SW_MICROPHONE_INSERT` / `SW_LINEOUT_INSERT`). The Pixel Fold has no 3.5 mm jack, none is found, and the cleanup path asserts in `mainloop_io_free()`. `felix-headset-jack.py` creates a `uinput` device named `felix-headset-jack` with those switches, always "unplugged"; a udev rule gives group `android_input` read access.

Result: `sink.primary_output` (s16le, 2 ch, 48 kHz) and `source.primary_input`; speaker and volume keys work, YouTube plays with sound, and `parecord -d source.primary_input` records from the microphone.

Device files (google-felix `overlay/`):
- `/usr/share/halium-overlay/vendor/etc/audio_policy_configuration.xml`;
- `/etc/systemd/user/pulseaudio.service.d/hybris.conf`;
- `/usr/libexec/felix/felix-headset-jack.py`, `/etc/systemd/system/felix-headset-jack.service` (enabled), `/etc/udev/rules.d/99-felix-audio.rules`.

Still open:
- In-call earpiece works but is quiet (see Cellular below).
- USB-C headsets: the virtual jack always reports "unplugged"; USB audio routing not looked at.
- `dlopen failed: /vendor/lib64/liboffloadeffect.so not found` at HAL load (harmless so far).
- `hwservicemanager` keeps asking init for `vendor.google.whitechapel.audio.audioext@4.0::IAudioExt/default` (normally hosted by the disabled `vendor.audio-hal`); it does not block playback.

## Cellular — calls, SMS and LTE data working ✅

2026-11-29, with a physical SIM in the tray.

Stack: ofono 1.29 with the `binder` plugin (AIDL radio, `/etc/ofono/binder.d/felix.conf`, same values as the Pixel 9a port), the vendor "Samsung S.LSI Vendor RIL 5400" (Exynos modem `s5100sit`). ofono shows two modems:
- `/slot1`: the SIM tray;
- `/slot2`: no card (presumably the eSIM, not looked at yet).

The MEO APNs (internet, MMS, IMS) are provisioned automatically.

What worked at once: SIM detected, network registration, outgoing calls, receiving SMS.

The problem: the modem stayed on EDGE, ofono's `ConnectionManager` showed `Attached = false`, and NetworkManager hung in "connecting (prepare)". The log shows data registered once and dropped during the first call (normal on 2G), and it never came back. The reason: `libgbinder-radio` only accepts radio indications whose `type` is `RADIO_IND_UNSOLICITED` or `RADIO_IND_ACK_EXP`. This RIL uses other values, so network and data-registration indications are silently dropped, and ofono only learns the state when it polls (at start-up).

Fix: Steffen Deusch's patch from the Pixel 9a port ([`0001-accept-non-standard-indication-types.patch`](../tools/gbinder-radio/0001-accept-non-standard-indication-types.patch)). On AIDL it accepts any type value up to 0xff, and it answers the AIDL meta-transactions `getInterfaceVersion` / `getInterfaceHash`. His binary (1.6.1) is too old for this ofono: it is missing `radio_request_try_submit`, so the binder plugin does not load. The patch applies unchanged to upstream `libgbinder-radio` 1.6.6, which I built on the phone:

```bash
sudo apt install build-essential pkg-config libglib2.0-dev libglibutil-dev libgbinder-dev git
git clone https://github.com/mer-hybris/libgbinder-radio.git && cd libgbinder-radio && git checkout 1.6.6
patch -p1 < 0001-accept-non-standard-indication-types.patch
make release   # build/release/libgbinder-radio.so.1.6.6
```

Installed as `/usr/lib/aarch64-linux-gnu/libgbinder-radio.so.1.6.6` (google-felix `overlay/`). **Temporary:** a package upgrade overwrites it, same as qtmir.

Result: LTE, `Attached = true`, `slot1 connected — MEO Internet`, YouTube with Wi-Fi off. Calls work while on LTE (circuit-switched fallback): outgoing and incoming, voice both ways.

Notes:
- The `CallVolume` interface is not implemented by this RIL. The call volume goes through the HAL: PulseAudio's "Virtual Stream for Voice Volume Control (Droid)" (role `phone`) calls `set_voice_volume()`. It works (20 % is audibly quieter), but the earpiece is quiet even at 100 %. The earpiece amplifier path is applied as stock: `E AMP PCM Gain` 9/20, `E Digital PCM Volume` 817/913. Raising the amp gain to 12 made no audible difference; the call gain is probably set by the AoC DSP tuning (`/vendor/etc/aoc/HANDSET.dat`).
- `list-modems` prints each slot's IMEI as `Serial`, and the ofono log prints dialled numbers. Strip them before sharing logs.

Still open: VoLTE/IMS, the eSIM slot, the quiet earpiece, MMS.

## Display cutouts per panel

2026-11-29. The status bar clock was cut off by the rounded corners. Lomiri supports [display cutouts](https://docs.ubports.com/porting/configure_test_fix/device_info/DisplayCutouts.html) (avoidance rectangles in physical pixels), but on this image the documented YAML list did nothing:
- `/usr/bin/lomiri` picks `Panel/WithCutouts` or `Panel/WithoutCutouts` from `DeviceInfo::contains("DisplayCutoutsCollapsed")`.
- `libdeviceinfo` 0.2.4 cannot convert a YAML list to its string values (`YAML::BadConversion`). `DisplayCutoutsModel` (in `libUtils-qml.so`) splits the value on `","` itself, so the value is written as one string: `"0 0 64 60,495 0 90 60,1016 0 64 60"`.
- It still did not load. A `felix.yaml.bak` in `/etc/deviceinfo/devices/` was being read instead: libdeviceinfo matches the device file by its top-level `felix:` key, not by its file name. `DEVICEINFO_DEBUG=1` and the C API (`deviceinfo_new`, `deviceinfo_contains`, via Python `ctypes`) showed it.

The two panels need different rectangles:
- cover, 1080x2092: corners plus the centred punch-hole;
- inner, 1840x2208: corners only (camera in the bezel).

There is one set of keys per device. Lomiri re-reads them on `com.lomiri.Shell.Debugging.ReloadDeviceInfo` (D-Bus, `/com/lomiri/Shell/Debugging`). So `felix-cutouts` writes a copy of `felix.yaml` with the active panel's values to `/run/felix-deviceinfo` (Lomiri gets `DEVICEINFO_DEVICE_PATH` from `/etc/environment`), at boot and from `felix-fold-switch` after each fold switch.

Still open: the corners of the long edge when the cover is used in landscape, and the boot spinner (`lomiri-system-compositor-spinner`) is off-centre on the cover (it centres for the inner panel's width).

## USB after a reboot

adb and the USB network needed the cable replugged after every reboot:
- At boot usb-moded starts in the device default `developer_mode` (RNDIS only, `idProduct` 0004; MTP does not work on this kernel), before adbd is ready.
- The selected mode (`/var/lib/usb-moded/usb-moded.ini`, `rndis_adb`, PID 0005 with adb) was only applied on the next cable event.
- Rebinding the UDC alone brought the network back but re-enumerated the same RNDIS-only gadget.

`felix-usb-reconnect` waits until 40 s after boot, reads the selected mode (`com.meego.usb_moded.get_config`) and applies it with `set_mode` when it differs from the current one: `rndis_adb` with Developer Mode on, `rndis` with it off. With Developer Mode off this also stops the rescue SSH that `developer_mode` runs on USB (`10.15.19.82:8022`). It switches directly: going through `charging_only` closed the Lomiri session that had just started. Tested with Developer Mode on and off.

## System compositor abort at boot

About every second boot, `lomiri-system-compositor` aborted with `corrupted double-linked list` about 9 s after it started. lightdm then failed in a loop and both panels stayed black.

The compositor log shows this since the very first boot (28 November), so it is not caused by the audio, cellular, cutout or USB changes. A core dump (`kernel.core_pattern`, `LimitCORE=infinity` for lightdm) gave the backtrace:
- the main thread was in glibc `free()` → `unlink_chunk`, which found the heap corrupted;
- the caller was `/vendor/lib64/egl/libGLES_mali.so` + `0x1ac4678` (resolved through `info proc mappings` of the core);
- other threads were inside `libGLES_mali.so` and Bionic's `libc.so`.

The Pixel 9a port notes that the Mali vendor libraries use initial-exec ELF TLS and read `tpidr_el0` directly, which is glibc's TCB under libhybris. Tried, with no change in the crash rate:
- its patched `libhybris-common` in place of `libtls-padding.so`;
- `LD_PRELOAD=/lib/aarch64-linux-gnu/libhybris-common.so.1` in `lsc-wrapper`, as that port does;
- `glibc.rtld.optional_static_tls=65536`;
- hiding the uinput headset-jack device from libinput.

Workaround: after an abort, `vendor.hwcomposer-3` was left broken and every new compositor died with SIGSEGV. `60-felix.conf` (sourced by `lsc-wrapper` on every start) now restarts the hwcomposer when the compositor was already started in this boot (`/run/felix-lsc-started`). Result: 8 out of 8 boots with an image. In 5 of them the compositor aborted once and came back on the first retry.

Still open: the heap corruption itself (to report upstream with the backtrace).

## Bluetooth

2026-11-29, no changes needed. The phone pairs with a laptop and with a Bluetooth speaker ("JQ-BT", shown as a headset).

With the speaker connected, PulseAudio's `module-bluez5-device` (BlueZ directly, not the Android audio HAL) creates an A2DP sink (`bluez_sink.<address>.a2dp_sink`, s16le stereo 44.1 kHz). The default sink switches to it on its own, and YouTube plays through the speaker.

Not tested yet: calls through a Bluetooth headset (HSP/HFP; the HAL's Bluetooth module is disabled in our `audio_policy_configuration.xml`), and file transfer (OBEX).

## Cameras

2026-11-29. Android exposes two cameras to libhybris: `0` (rear, a logical camera over the wide, ultra-wide and tele sensors) and `1` (front). Camera `1` is also logical: the HAL uses the inner selfie sensor (HAL id 6, "FrontInner") in device state NORMAL and the cover punch-hole sensor (HAL id 5, "FrontOuter") in state FOLDED, as declared in its `deviceStateOrientations` (`0 → 0, 4 → 270`).

### Front camera black: the fold state

Without `system_server` nothing tells the camera service the device state, so camera `1` stayed on the inner sensor and showed black on the cover panel. `felix-fold-camera` follows `SW_LID` on the "hall effect sensor" input device and calls `ICameraService.notifyDeviceStateChange` with `0` (open) or `4` (folded):

```
lxc-attach -n android -- /system/bin/service call media.camera 21 i64 4
```

On this Android 16 build it is transaction **21** (19–21 are the oneway calls; 22 returns `fffffffc`). The script repeats the call every minute, in case the camera service restarts.

### Front photos hung: missing product properties

Capturing with the front camera left the Camera app waiting forever. The camera HAL log showed:

```
snapshot_process_block.cc:762: CompressJpeg failed: INTERNAL: API PropertyProxy returned error: -1
trying to get property with key: ro.product.product.manufacturer
```

The front camera's software JPEG encoder reads the EXIF make and model from `ro.product.product.*`. Halium has no product partition, so these were unset. `felix-fold-camera` copies the `ro.product.vendor.*` values into the unset `ro.product.product.*` ones at start.

### Orientation per panel

qtubuntu-camera takes the camera orientation from `aal.camera.orientations.<id>` when it is set, in Qt's convention (the sensor's physical orientation, i.e. `360 − ` Android's value: the rear camera's 90 becomes 270). The Camera app draws the viewfinder in Lomiri's native orientation of the panel. Lomiri's native orientation of the inner panel is portrait (1840×2208, hinge horizontal), 90° off the cover's, so the values differ per panel:

| | Rear (`0`) | Front (`1`) |
|---|---|---|
| Folded (viewfinder and photos) | 270 | 90 |
| Open, viewfinder | 180 | 90 |
| Open, photos and videos | 270 | 0 |

On the open phone the saved photos need other values than the viewfinder. qtubuntu-camera computes the capture rotation (`RotationHandler::calculateRotation`) as `device orientation − camera orientation`, while the HAL expects it relative to Android's natural orientation of the panel, not Lomiri's. With one value, either the viewfinder or the photos were 90° off. I patched qtubuntu-camera to read a second property, `aal.camera.capture_orientations.<id>`, only for photos and videos, falling back to `aal.camera.orientations.<id>`: [tools/qtubuntu-camera/0001-capture-orientation-override.patch](../tools/qtubuntu-camera/0001-capture-orientation-override.patch). It is built in a noble arm64 container with [tools/qtubuntu-camera/build.sh](../tools/qtubuntu-camera/build.sh), and the resulting `libaalcamera.so` is in the overlay. Tested: photos upright from both cameras, folded and open, with the hinge vertical and horizontal.

`felix-fold-camera` sets both properties on every fold change.

### Landscape photos with the phone folded (2026-12-04)

With the phone folded, a photo taken in one landscape position came out upside down;
portrait and the other landscape position were fine. The cover panel's orientation
sensor has left and right swapped. qtmir corrects this for the shell
(`QTMIR_COVER_SENSOR_MIRROR=1`), but qtubuntu-camera reads the sensor itself
(`RotationHandler`). A second patch,
[tools/qtubuntu-camera/0002-sensor-mirror.patch](../tools/qtubuntu-camera/0002-sensor-mirror.patch),
swaps 90 and 270 degrees before the capture rotation is calculated when the Android
property `aal.camera.sensor_mirror` is `1`; `felix-fold-camera` sets it to `1` folded
and `0` open. `build.sh` now skips patches the source tree already has.

### Viewfinder after a fold with the Camera app open (2026-12-04)

The Camera app (`camera.ubports`, preinstalled click) reads the camera orientation
only when a camera is selected, so after folding or opening the phone with the app
open the viewfinder kept the other panel's orientation (moving the phone up moved
the picture sideways) until the app was restarted. Photos were fine: the capture
rotation is read on every shot. The app now selects the camera again 1.5 s after
its window changes shape a lot (cover vs inner panel), once `felix-fold-camera` has
set the new values:
[tools/camera-app/0001-reselect-camera-on-fold.patch](../tools/camera-app/0001-reselect-camera-on-fold.patch),
installed as `qml/Viewfinder/ViewFinderView.qml` in the overlay.

### Preview that fills the panel (2026-12-24)

The app fitted the whole picture and left bars: with the phone open only half of the
inner panel was used, because the rear sensors are turned 90 degrees against it. It now
fills both panels
([tools/camera-app/0002-fill-the-panel.patch](../tools/camera-app/0002-fill-the-panel.patch)).
The edges of the picture are then outside the screen, but the saved photo still has
them. By calculation the visible part is 69 % (4:3) or 92 % (16:9) on the cover and
62 % or 47 % on the inner panel, so 4:3 is the better choice for both.

### Zoom buttons (2026-12-24)

The app could only zoom with two fingers, and nothing on the screen said so. It now has
buttons above the shutter: 1x, 2x and 5x on the rear camera, 1x and 2x on the front one
([tools/camera-app/0003-zoom-buttons.patch](../tools/camera-app/0003-zoom-buttons.patch),
`qml/Viewfinder/ViewFinderOverlay.qml` in the overlay). The app sets a step from 0 to 99,
which is 1x to 20x on the rear camera and 1x to 10x on the front one; these two limits
are fixed in the patch, so it is for this phone only.

The camera HAL chooses the lens. In the first test, in the evening, 5x used camera `7`,
a crop of the main sensor, and not the telephoto lens (camera `4`); not yet tested in
daylight. The line `new lead` in `logcat` shows the camera in use. The ultra-wide lens
(from 0.66x) cannot be reached: the camera interface used by the app starts at 1x.

Known issue: with qtmir patch 0005 (new screens start in the sensor orientation),
the Camera app got a window in the wrong orientation on the inner panel and the
viewfinder was rotated by 90 degrees. Until 0005 is fixed, the phone runs qtmir
without it.


Also seen in the camera HAL log, not fixed: no gyroscope or ambient light sensor for the HAL (`Als sensor not initialized`), so capture in low light is slower.

## Launcher pins lost on panel switch

2026-11-29. A pinned app (Camera, Gallery) that was open while the phone was folded or unfolded vanished from the side launcher when it was closed, and came back only after a reboot. The pins were still stored (`gsettings get com.lomiri.Shell.Launcher items`). The journal showed, on every switch:

```
QObject::disconnect: signal not found in LauncherModel
```

and, when the app was closed, `Received a surface count changed event from an app that's not in the Launcher model, creating icon...` and `LauncherModel::applicationRemoved ... appIndex not found`.

The panel switch sets the application manager on the launcher model again. `LauncherModel::setApplicationManager` (`plugins/Lomiri/Launcher/launchermodel.cpp`) then removes every item marked `recent`, and every running app is marked `recent`, pinned or not. The running app came back as an unpinned "recent" icon, which goes away when the app closes; nothing re-read the stored pins until the next start. Its `disconnect()` calls also tried to disconnect the model's own signals rather than the old application manager's, hence the warning.

The patch, against `ubports/24.04-2.x` (commit `0bd07c6`, the build on the phone): [tools/lomiri-launcher/0001-launcher-keep-pinned-apps-on-appmanager-change.patch](../tools/lomiri-launcher/0001-launcher-keep-pinned-apps-on-appmanager-change.patch). Pinned items stay and only lose their `recent`, `running` and `focused` state; the loop at the end marks again what the new application manager has running. It also disconnects the old application manager. Only the `LomiriLauncher-qml` target is rebuilt ([tools/lomiri-launcher/build.sh](../tools/lomiri-launcher/build.sh)), and `libLomiriLauncher-qml.so` (package `lomiri-private`) is in the overlay. Tested: Camera and Gallery stay pinned when opened on one panel, switched to the other and closed, in both directions.

## Operator and mobile data icons missing

2026-11-29/30. Now and then the status bar had no operator name and no mobile data icon, although ofono had the SIM registered on LTE with data attached and NetworkManager showed the modem connected. Restarting `lomiri-indicator-network` sometimes brought the icons back and sometimes not.

The indicator did know the modem (`modem.1::status-icon` = `gsm-3g-full`, `status-label` = `MEO` in `org.gtk.Actions.DescribeAll` on `com.lomiri.indicator.network`), but `phone.network-status` listed only the Wi-Fi icon. In `src/indicator/nmofono/wwan/modem.cpp` the modem index comes from the oFono path: `…_0` → index 1 ("SIM 1"), `…_1` → index 2 ("SIM 2"), anything else → index -1 and the path as the SIM label. `root-state.cpp` keeps the status bar icons in a map keyed by that index. With the paths `/slot1` and `/slot2` both modems had index -1, so whichever updated last won: the eSIM slot without a SIM (no icon) or the real SIM.

Fix: in `/etc/ofono/binder.d/felix.conf` the slots now use `path = /ril_0` and `path = /ril_1`, the names other Halium ports use. The icons show on every boot (tested over several reboots), and the SIMs are labelled "SIM 1" and "SIM 2". An earlier workaround that restarted the indicator after boot was removed.

The indicator could fall back to the slot order instead of -1 for other paths; worth an upstream issue.

## Battery: deep sleep

2026-11-29/30. With the screen off the phone stayed awake: `/sys/power/suspend_stats` showed `success:0` and only `failed_freeze` failures. Android's SystemSuspend service (`android.system.suspend-service` in the container) is the one that suspends; `repowerd` and the kernel's `autosleep` do not. Each cause was found with:

- the kernel log at each attempt: `PM: Pending Wakeup Sources: …`, also in `/sys/kernel/wakeup_reasons/last_resume_reason`;
- the `event_count` and `wakeup_count` of `/sys/class/wakeup/*`, compared before and after 3 minutes with the screen off;
- `dumpsys suspend_control_internal` in the container (userspace wakelocks);
- `EPOLLWAKEUP` (`0x20000000`) in `/proc/*/fdinfo/*` of epoll fds, to find which process owns an `epoll…` wakeup source.

| Cause | Symptom | Fix |
|---|---|---|
| Modem "always-on" diagnostic logging (`persist.vendor.sys.modem.logging.enable=true`; `ro.debuggable=1` keeps it on) | `s5100_wake_lock`; `umts_dm0` ~5 000 events a minute; 2.2 GB in `/data/vendor/slog` | `setprop persist.vendor.sys.modem.logging.enable false` (from the next modem start), then delete `/data/vendor/slog/*` |
| `vendor.health-gs201` (battery health HAL): its uevent socket is watched with `EPOLLWAKEUP` and gets the battery events sent on suspend | `Pending Wakeup Sources: epolld4:android.hardwar.NETLINK` | stopped; Ubuntu Touch reads the battery from `/sys/class/power_supply` (UPower) |
| `fps_hal` (fingerprint HAL) fails to open the sensor and restarts in a loop, through trusty | ~1 000 `fpc_tac` log lines in 30 s | stopped (fingerprint not used yet) |
| Bluetooth: the HCI core's PM notifier sends commands to the vhci `hci0` (bluebinder → Android BT HAL); the HAL takes `bthal_wakelock`, SystemSuspend aborts, the commands time out | `userspace-abort`; `Bluetooth: hci0: Opcode 0x0c1a failed: -110` 2 s after `PM: suspend entry` | kernel patch: `HCI_QUIRK_NO_SUSPEND_NOTIFIER` for vhci ([kernel/patches](https://github.com/sandrrei/google-felix/tree/main/kernel/patches), upstream [MR !12](https://gitlab.com/ubports/porting/community-ports/android12/generic/kernel-android-common/-/merge_requests/12)) |

`felix-power-tweaks` (system service, after `lxc-android-config.service`) makes sure modem logging stays off and stops `vendor.health-gs201`, `fps_hal`, `gxp_logging`, `edgetpu_logging` (DSP/TPU diagnostic logging), and until 2026-12-19 also `nfc_hal_service` (NFC was not used yet; it now runs for `nfcd`).

Do not make a unit `Wants=lxc@android.service`: Ubuntu Touch starts the container from `lxc-android-config.service`, so that unit exits at once ("Container is already running") and its `lxc-stop` then shuts Android down a minute later (black screen, no compositor).

Result, idle with the screen off, 7 h 40 min without a SIM and with Bluetooth off: 1145 suspends, 131 failures, 100 → 87 % (about 1.7 %/h). After the kernel patch, 3 minutes with Bluetooth on: 21 suspends, the 5 failures all from Wi-Fi (an SSH session was open). The remaining wakeups are mostly Wi-Fi (no Android Wi-Fi framework, so no packet filters while the screen is off) and the `google-charger` / `google-battery` drivers, about every 20 s each.

### With a SIM, Wi-Fi and Bluetooth on (2026-11-30)

With a SIM in and Wi-Fi on the phone was asleep only ~3 % of the time with the screen off. Measured with `wakeup_count` (who actually woke the phone), the active time of each wakeup source and Android wakelock, and `CLOCK_BOOTTIME − CLOCK_MONOTONIC` (time spent suspended):

| Cause | Symptom | Fix |
|---|---|---|
| SystemSuspend's short-suspend backoff (`suspend.short_suspend_backoff_enabled=true`, `max_sleep_time_millis=40000`): after a few suspends shorter than 2 s it waits up to 40 s before trying again | `dumpsys suspend_control_internal`: 195 of 279 suspends short, 131 s suspended against 8721 s of "sleep time between suspends" | `suspend.short_suspend_backoff_enabled=false` in `prop.halium` (loaded after the vendor props; restarting the suspend service instead leaves autosuspend disabled) |
| Wi-Fi: no packet filters with the screen off (no Android Wi-Fi framework) | `wlan_oob_irq_wake` ~60 wakeups in 3 min, `userspace-abort` | `felix-wifi-suspend`: bcmdhd `SETSUSPENDMODE 1/0` with the screen off/on, sent with the driver's private ioctl (`SIOCDEVPRIVATE+1`); 60 → 6 wakeups, messages on an open TCP connection still arrive within seconds |
| RIL debug logging (`persist.vendor.ril.log_mask=3`) | `/data/vendor/radio/sit-ril` grows ~90 KB/min | `log_mask 0` (`felix-power-tweaks`) |

Not a problem: the `umts_rfs0` bursts are the modem saving its indication filter (`NASU.IND.FILTER`) to `nv_normal.bin` when the screen turns on or off; the battery drivers' wakeups are short. Result: with Wi-Fi off ~77 % asleep; the next thing is Bluetooth (`bthal_wakelock`/`odm:btbcm` ~40–60 s active in 3 min, the EIR rewritten hundreds of times while OBEX profiles are registered again and again).

Screen on, checked: Wi-Fi power save on, CPU governor `sched_pixel`, both panels at 60 Hz, the Pixel power HAL running.

### Kernel updates: modules on the rootfs

Most kernel modules (Wi-Fi `bcmdhd4389`, modem, …) are on the rootfs in `/usr/lib/modules/<kernel release>/`, not in `vendor_kernel_boot`. A kernel commit changes the release (`6.1.145-android14-11-g<hash>`), so flashing only the boot images leaves the phone without Wi-Fi and mobile network. After a kernel rebuild:

```bash
# laptop: also refresh out/ from the new device tarball, or out/boot.img keeps the old kernel
./build/prepare-fake-ota.sh out/device_felix.tar.xz ota
./build/system-image-from-ota.sh ota/ubuntu_command out
strings out/boot.img | grep -m1 -o '6\.1\.145-android14-11-g[0-9a-f]*'   # must be the new release
# laptop: copy the new modules to the phone
R=6.1.145-android14-11-g<hash>
mkdir /tmp/m && tar -xJf out/device_felix.tar.xz -C /tmp/m system/usr/lib/modules/$R
tar -C /tmp/m/system/usr/lib/modules -cf /tmp/mods.tar $R && adb push /tmp/mods.tar /home/phablet/
# phone
sudo mount -o remount,rw / && sudo tar -C /usr/lib/modules -xf ~/mods.tar && sudo depmod -a $R && sudo mount -o remount,ro /
```

Then flash `boot`, `init_boot`, `vendor_boot`, `vendor_kernel_boot` and `dtbo`. Mixing releases also shows as `disagrees about version of symbol` in `dmesg`.

## Waydroid

2026-12-01. Waydroid 1.6.3 runs **Android 16** (LineageOS 23.2) on the Halium 16 host. ota.waydro.id has no `HALIUM_16` vendor image ([waydroid/waydroid#1571](https://github.com/waydroid/waydroid/issues/1571)), and the `HALIUM_13` one fails against the Android 16 host libraries (`cannot locate symbol "_ZN7android8hardware7IBinder14isHostHwBinderEv"`), so the images are built from the [WayDroid-ATV](https://github.com/WayDroid-ATV) `lineage-23.2` manifests (`lineage_waydroid_arm64-bp4a-userdebug`, `TARGET_USE_MESA=false`, GApps included), in a Docker build environment.

On a Halium host Waydroid declares the host's gralloc5 (AIDL allocator v2, mapper `@5.0/pixel`) and camera provider in a generated `manifest_host.xml`, bind-mounts the host's `/dev/binder` as `/dev/host_binder` and `/vendor` as `/vendor_extra`, and sets `ro.hardware.gralloc=android`, `ro.hardware.egl=mali`. What was missing:

| Problem | Symptom | Fix |
|---|---|---|
| WayDroid-ATV reverted libbinder's host-AIDL passthrough (it breaks Magisk binder hooks) | `Could not find 'aidl/android.hardware.graphics.allocator.IAllocator/default'`; SurfaceFlinger and `activity` never start, the window closes at once | re-apply the two reverted libbinder commits (host-AIDL services via `/dev/host_binder`, pre-A16 servicemanager bridge) |
| `waydroid-preinit` re-creates every bind-mounted `/dev` node with `mknod`; a copy of a binderfs node can't be opened | `Binder driver '/dev/host_binder' could not be opened. Error: 6 (No such device or address)` | skip `/dev/host_*` in `fixBindMountedNodes` |
| `TARGET_USE_MESA=false` still parses `external/minigbm`'s `libgbm_mesa_wrapper` | Kati: `libgbm_mesa_wrapper … missing libgbm_mesa` | `ALLOW_MISSING_DEPENDENCIES=true` (the module isn't installed) |
| The Android audio HAL (user `audioserver`, no cookie) is denied by PulseAudio | `Denied access to client with invalid authentication data`; `The policy configuration does not declare a primary output`, every `AudioTrack` fails with -38 | `auth-anonymous=1` on the native socket (a copy of `touch.pa` generated at every PulseAudio start, see google-felix `pulseaudio.service.d/zz-felix-waydroid.conf`) |

`waydroid init -i <dir>` downloads images into `<dir>` (and overwrites them) unless it is one of the "preinstalled" paths; put the images in `/etc/waydroid-extra/images` (a symlink to a folder in `/home` is enough) and run `waydroid init -f`.

Working: display on both panels, Play Store (WhatsApp installs), network, sound, the Android keyboard, fold/unfold without losing the session. Not yet: the camera (no picture), rotation, and the window keeps the cover panel's size after unfolding until it is closed and reopened. The vendor image also lacks a health HAL, and NFC is not stubbed, so their lazy services are retried every second or two.

## Lock screen on panel switch

Folding or unfolding an unlocked phone asked for the PIN. The panel switch removes the old screen and creates a new Shell, and with it a new Greeter, which starts shown. Not the lid switch (repowerd's lid action is already harmless here) and not a display-off (no `DisplayPowerStateChange` during the switch). The new Greeter wrote `ShellNotifier.greeter.shown = true` before reading the previous state, and LightDM's `authenticated` is not kept after an unlock, so it could not be used either. Fix ([patch](../tools/lomiri-greeter/0001-greeter-keep-the-lock-state-across-panel-switches.patch)): the Greeter first reads the shared `ShellNotifier.greeter.shown` and `LightDMService.greeter.active` (false only when unlocked; it stays true while locked, also with an emergency call over the lock screen) and starts hidden if the previous Greeter was hidden and not active; its two `Binding`s only start writing after that check and don't restore old values when the Greeter is destroyed.

## Lomiri aborts on a panel switch

Switching panels with Waydroid open could restart the whole session: `Mir fatal error: BasicWindowManager::place_maximized() called for window not in a maximized or attached state`, then `lomiri … status=6/ABRT`. On an output change `update_windows_for_outputs()` re-places every window in a display area's `attached_windows`; a window that has left the maximized/attached states but is still in that list reaches the `default:` case of `place_attached_to_zone()`, which calls `fatal_error()`. The [patch](../tools/mir/0001-miral-don-t-abort-when-placing-a-window-that-is-no-longer-maximized.patch) logs a warning and skips the window. Mir (UBports package `mir1` 1.8.3, branch `ubports/24.04-2.x`) is rebuilt with [tools/mir/build.sh](../tools/mir/build.sh).

## Earpiece volume

2026-11-30. The earpiece was a little quiet in calls. Calls use the `voice-handset` path of `/vendor/etc/mixer_paths.xml`, which sets the earpiece amplifier gain `E AMP PCM Gain` to 9 (range 0–20; 0 when the earpiece is idle). Tried live in a call with `amixer -c 0 cset name='E AMP PCM Gain' 10…12`; 12 was right. The overlaid copy in `usr/share/halium-overlay/vendor/etc/mixer_paths.xml` changes only that line. Speakerphone uses another amplifier and path (`voice-speaker`), so it reads 0 there.

