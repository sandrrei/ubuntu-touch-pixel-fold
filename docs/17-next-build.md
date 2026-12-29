# Next build: what to put in

One list of what is waiting, so that nothing is forgotten when something is
built. Tick an item in the same commit that adds it. Started 2026-12-17.

How to build and install: Waydroid image, see
[tools/waydroid-a16/README.md](../tools/waydroid-a16/README.md), "Updating the
image, step by step". Ubuntu Touch image, see
[google-felix](https://github.com/sandrrei/google-felix).
What could go upstream: [16-upstream-status.md](16-upstream-status.md).

## Next Ubuntu Touch image (google-felix overlay)

Ready in the overlay, check them on a clean install:

- [ ] `fx` menu with help and on/off entries (charge limit, Android Auto bridge, SMS codes)
- [ ] `felix-report`: one file with the logs for a bug report, private data replaced
- [ ] `felix-charge-limit`: stop charging at 80 %, off by default
- [ ] double tap to wake on both displays, switch in System Settings (Gestures), off by default. Needs the new `libhidlsensorfw-qt5.so.1.0.0` in the overlay; configuration without `log=1`
- [ ] `felix-aa-mode`: the car's Android Auto from Waydroid or from Ubuntu Touch
- [ ] fingerprint bridge v3
- [ ] `felix-data-watchdog` with the DNS check
- [ ] `felix-waydroid-power`: Android leaves Doze before anything else when the screen comes on
- [ ] charge limit switch in System Settings > Battery
- [ ] System Settings, Wi-Fi: the details of a network no longer close the application
- [ ] `felix-auto-timezone`: the time zone follows the country of the mobile network
- [ ] NFC reads cards (`STNFC_CONTROL_CLK=0`)
- [ ] GPS from the car radio, and orbit data for a faster first position
- [ ] `felix-waydroid-power` thaws Waydroid when it gets frozen (it kept the phone awake)
- [ ] VoLTE, experimental, off by default: `felix-volte` and three `fx` entries (2026-12-24). On a clean install check: off after the first boot and calls work; on, reboot, still registered; off, reboot, still off
- [ ] Wi-Fi calling, experimental, off after every boot (2026-12-24, [docs/18](18-vowifi.md)). **Before the build:** `tools/felix-vowifi/build.sh --overlay <google-felix>/overlay/system`. On a clean install check: switch in Settings > Cellular is off; on: a call both ways; off: VoLTE as before; reboot: off. The 12-24 image does not have it
- [ ] calls of Android apps from Ubuntu Touch, on the lock screen too (2026-12-27). Needs the Waydroid image with `frameworks_waydroid/0005` to `0007`
- [ ] `felix-waydroid-sound`: more buffer for Bluetooth speakers (2026-12-27)
- [ ] `felix-waydroid-google`, offered by `felix-waydroid-setup`: Google apps downloaded on the phone (2026-12-27). Not run on a phone yet
- [ ] rebuilt `repowerd` and `lomiri-push-service`, both for the battery (in the overlay since 2026-12-27, on the test phone since 2026-12-13)
- [ ] `tools/lomiri-indicator-network`: Wi-Fi networks listed once, not twice (2026-12-27; in the overlay, tested on the test phone with the hotspot and a restart)
- [ ] `felix-data-watchdog`: also repairs a name service that does not answer (2026-12-27; in the overlay, not proven on a real fault yet)
- [ ] `tools/lomiri-windowmanager`: "Restart" from the menu works at the first try with applications open (2026-12-27; in the overlay, one restart tested on the test phone)
- [ ] adb asks before it trusts a new computer (`adbd.service.d/felix-secure.conf`, 2026-12-27; the question appears on the test phone). Say in `CHANGES.md` that older images do not ask
- [ ] fingerprint ready about 30 s earlier: `felix-fps-stop` removed, `felix-power-tweaks` no longer stops `fps_hal` (2026-12-28; on the test phone: ready 7 s after its service starts, 32 s before). Check: `felix-fingerprint-hal` says "registered (try 1)"
- [ ] qtmir `0011`: Lomiri could crash right after the passcode at boot, because the fold watcher read the environment while it was being changed (2026-12-28; built, in the overlay; the crash is rare, so watch it for some days)
- [ ] **linauto in the image, an option in `fx`; Waydroid stays the default in the car** (2026-12-29). Before the build: `tools/linauto-image/import.py`. Before publishing: its sources on GitHub. On a clean install: `felix-aa-mode` says Waydroid; after `felix-aa-mode ut` there is a `~/linauto-ut`, the car connects, and the choice stays after a restart
- [ ] VoLTE switch in System Settings > Cellular (2026-12-29): off on a clean install, shows the real choice, also after `felix-volte on`
- [ ] notifications with larger text, lock screen circle with one tap, `libsysutils.so` (2026-12-29; until now only on the test phone)
- [ ] `felix-units-sync` after an update that keeps the data (2026-12-29); put the step in `INSTALL.md`
- [ ] kernel patch `0002-pcie-exynos-keep-normal-link-starts-out-of-dmesg` (needs a new `vendor_kernel_boot`)

Check before building:

- [ ] keep `google-felix/ota`: it holds the base system of 2026-11-28, and `prepare-fake-ota.sh` uses it as long as it is there. Without it the current base is downloaded, which we have not compared with the files we replace
- [ ] `chmod 644` for new libraries and configuration, `755` for scripts: the build copies the modes as they are

- [ ] every file in `usr/libexec/felix/` and `usr/bin/` is executable: `git ls-files -s overlay/system/usr/libexec/felix overlay/system/usr/bin | grep ^100644` shows only data files
- [ ] each new service has its link in `multi-user.target.wants/`
- [ ] no private data: names, numbers, addresses, Wi-Fi names

With the release:

- [ ] folder `felix-ut-<date>` with the images, a `CHANGES.md` and `SHA256SUMS`; no `FLASH.md` any more, the steps are in `INSTALL.md` (repository and main folder of the share: keep both the same)
- [ ] README: "Problems? Type `fx` in the Terminal and choose the report", and what the report contains
- [ ] mark features without a clean-install test as "new, not yet tested on a clean install"

## Next Waydroid image

- [ ] `external_stagefright-plugins/0001` (video in Facebook): built 2026-12-17, not on the test phone yet; after installing it, remove the overlay file from the phone, step 5 of the guide
- [ ] `vendor_waydroid_init/0002` (Settings > System > Waydroid options could not save: the file belonged to root, and `fs.protected_regular=2` on the host refuses that): written 2026-12-22, not built. After installing it: change one harmless option, restart Waydroid, check that it stays
- [ ] `frameworks_waydroid/0004` (playback controls and unchanged updates are not sent to Lomiri: on 2026-12-23 a notification lit the screen every 8.5 s for 8 minutes): written 2026-12-24, not built. Copy it to `~/dev/waydroid-a16/felix-patches/frameworks_waydroid/` first
- [ ] `frameworks_waydroid/0005` to `0007` (incoming calls and calls in progress go to Ubuntu Touch, the answer button works): built 2026-12-27 and on the test phone. The public image is still to be built
- [x] upload to the share: dated folder, and a copy in `waydroid`, because `felix-waydroid-setup` downloads only from there (2026-12-17; the same for every new image)

## Known problem, cause not found

- [ ] 2026-12-24: no picture on either display after about 9 hours of video in Waydroid; the system was alive, a reboot fixed it. `felix-black-report` collects what is needed if it happens again. Put it in `CHANGES.md` if the image is released before the cause is known
- [ ] After a power-off with the charger connected the phone starts in charger mode with a black screen: hold the power button for about 10 s. To confirm

- [ ] The hotspot takes a minute to start: `mechanicd returns -1` in the log of lomiri-indicator-network

## To look into (found with `felix-report` on 2026-12-17)

- [ ] Something asks for Android's battery health service once a second (`IHealth/default` in `dmesg`), stopped by `felix-power-tweaks`: find who, and whether it costs battery
- [ ] `media-hub` crashed once (BUS, 00:26:38) and restarted by itself: see the Pure Maps problem

- [ ] Waking the display takes 0.5 to 0.8 s, with the taps and with the power button: find where the time goes
- [ ] Automatic brightness still needs work
- [ ] The first picture after folding or unfolding is sometimes black and white for a moment (minor)

## New hardware and features, not started

- [ ] Wi-Fi calling (VoWiFi): battery over a day, HD voice, second call ([docs/18](18-vowifi.md))
- [x] NFC, reading cards (2026-12-19): `nfcd` + binder plugin on the AIDL HAL, with `STNFC_CONTROL_CLK=0` in the overlay copy of `libnfc-hal-st.conf`; `felix-power-tweaks` no longer stops `nfc_hal_service`
- [ ] NFC: battery overnight with NFC on, an NDEF tag (read and write), the switch on the System Settings NFC page, NFC for Android apps in Waydroid
- [ ] Contactless payments. Depends on NFC, and on a bank or wallet application that accepts this phone: may not be possible
- [ ] UWB. The kernel has `aoc_uwb_*` devices. First find out whether anything on Ubuntu Touch could use it

## Next time System Settings (or Lomiri) is built

- [ ] System Settings, Battery page: switch for the charge limit (`felix-charge-limit 80` / `off`). It needs root: use a small D-Bus service or a file that a service watches, not sudo. Hide it on devices without `charge_stop_level`
- [x] Double tap to wake: the switch that Ubuntu Touch already has, through `DoubleTapToWake` in `felix.yaml` (2026-12-17, no build needed)
- [ ] Double tap to turn the screen off: empty area of the lock screen

## Next time sensorfw is built

- [x] Double tap to wake (patch 0003, 2026-12-17)
- [ ] Double tap to wake, tuning: count the first tap as "phone was asleep" from 90 ms, not 50; arm the sensor faster

## Next time the oFono plugin is built

- [ ] Replace our `0002` by the upstream change (PR #70); `0003` is in upstream 1.1.39

## Before updating to Ubuntu Touch 24.04-2.3

- [ ] Compare the files we replaced: repowerd, lomiri-push-service, bluebinder, sensorfw, ofono-binder-plugin, qtmir
