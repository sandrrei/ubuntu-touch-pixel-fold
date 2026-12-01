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
    the gralloc allocator and camera provider as AIDL services;
  - `vendor/waydroid/init`: `waydroid-preinit` keeps the `/dev/host_*` bind
    mounts (a `mknod` copy of a binderfs node can't be opened).
- `install-to-phone.sh` — copies the images to the phone.

On the phone, put the images where Waydroid treats them as preinstalled
(`init -i <dir>` would download over them):

    sudo ln -sfn /home/phablet/waydroid-images /etc/waydroid-extra/images
    sudo waydroid init -f

Sound also needs PulseAudio to accept the Android audio service on its socket
(google-felix: `pulseaudio.service.d/zz-felix-waydroid.conf`).
