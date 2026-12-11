# Waydroid images for a Halium 16 host (Android 16)

Builds Waydroid `system.img` and `vendor.img` from the
[WayDroid-ATV](https://github.com/WayDroid-ATV) `lineage-23.2` manifests
(LineageOS 23.2 / Android 16, `lineage_waydroid_arm64-bp4a-userdebug`) for an
Ubuntu Touch device on Halium 16, here the Pixel Fold (felix).

- `Dockerfile`, `build.sh` — Ubuntu 22.04 build environment; `sh build.sh sync`
  then `sh build.sh build` (the source tree goes to `./src`, images to
  `./images`). The first build takes several hours.
- `inner.sh` — runs inside the container: `repo sync`, Waydroid patches (once,
  on a clean tree), the felix patches, `make systemimage vendorimage` with
  `TARGET_USE_MESA=false` (the host's GPU stack is used).
- `felix-patches/<project path with / as _>/` — applied on top:
  - `frameworks/native`: re-apply libbinder's host-AIDL passthrough
    (`/dev/host_binder`), which WayDroid-ATV reverted; a Halium host serves
    the gralloc allocator and camera provider as AIDL services; and start a
    host binder thread pool the first time a process sends a binder object to
    a host service (`0003`): the camera provider calls back
    (ICameraProviderCallback, ICameraDeviceCallback) over `/dev/host_binder`,
    and without a thread reading them Waydroid's cameraserver deadlocked or
    `openSession` failed with `Broken pipe`. With it the camera works in
    Waydroid (switched with Ubuntu Touch by google-felix
    `felix-waydroid-camera-follow`, since the provider serves one camera
    service at a time);
  - `vendor/waydroid/init`: `waydroid-preinit` keeps the `/dev/host_*` bind
    mounts (a `mknod` copy of a binderfs node can't be opened).
  - `frameworks/waydroid`: `WayDroidService.showApp()` keeps the full UI when
    it is already open: tapping a Waydroid notification in Lomiri switched to
    per-app mode, and Home/Recents then left the window stuck on the app
    (`syncActiveApps()` ignores the hidden launcher); and when the launcher
    comes to the front of a per-app window (Home/Recents in an app opened
    from a notification while Waydroid was closed), switch to the full UI
    (`0002`, not within 3 s of `showApp()`); and forward no group summaries
    and read spannable titles/texts (`0003`): opening a WhatsApp chat gave
    empty (black) bubbles in Lomiri;
  - `frameworks/base`: `UsbDeviceManager` ignores the host's USB state
    (reports `DISCONNECTED` unless `persist.waydroid.usb_state_from_host=true`):
    the USB port belongs to the host (adb, USB networking), and Android Auto
    took every plug/unplug of the host's cable for the car's cable and ended a
    wireless session. Charging is still reported by the battery service.
  - `frameworks/av`: the media codecs XML parser no longer reads the host's
    `/odm_extra/etc` and `/vendor_extra/etc` before Waydroid's own `/vendor/etc`.
    The host's lists (`c2.exynos.*`, a codec service Waydroid cannot reach
    here) were found first, Waydroid's `media_codecs.xml` with the FFmpeg and
    AOSP software codecs was never read, and there was no video decoder at all:
    apps that use MediaCodec (WhatsApp) played videos with sound only, while
    Chrome/YouTube (own decoders) worked.
- `install-to-phone.sh` — copies the images to the phone.

On the phone, put the images where Waydroid treats them as preinstalled
(`init -i <dir>` would download over them):

    sudo ln -sfn /home/phablet/waydroid-images /etc/waydroid-extra/images
    sudo waydroid init -f

Sound also needs PulseAudio to accept the Android audio service on its socket
(google-felix: `pulseaudio.service.d/zz-felix-waydroid.conf`).
