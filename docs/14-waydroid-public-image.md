# 14 — Waydroid public image: install, Google apps, root

The public Waydroid image for this port (LineageOS 23.2 / Android 16, built
with [tools/waydroid-a16](../tools/waydroid-a16/) `./build.sh build-public`)
has **no Google apps** (no Play Store, no Play services) and no Widevine: they
are Google's proprietary software and may not be redistributed. It has all the
felix patches (host gralloc and camera, notifications, USB state, video
decoders; list in the image's `README.txt` and in
[tools/waydroid-a16/README.md](../tools/waydroid-a16/README.md)).

This page covers what you can add yourself.

## 1. Install the image

On the phone, as `phablet`, in the folder with the downloaded files:

```sh
sha256sum -c SHA256SUMS                       # both images must say OK
mkdir -p ~/waydroid-images && cp system.img vendor.img ~/waydroid-images/
sudo waydroid session stop 2>/dev/null; sudo systemctl stop waydroid-container
# preinstalled images (waydroid init -i <dir> would download over them)
sudo ln -sfn /home/phablet/waydroid-images /etc/waydroid-extra/images
sudo waydroid init -f
sudo systemctl start waydroid-container
```

Your Android data (`~/.local/share/waydroid/data`) is kept by `init -f`; back
it up first if it matters (`sudo tar -czf ~/waydroid-data.tgz -C
~/.local/share/waydroid data`). Sound and the other host-side pieces (camera
switching, notifications in Lomiri, power saving with the screen off) come from
the [google-felix](https://github.com/sandrrei/google-felix) overlay.

## 2. Google apps (Play Store, Play services)

### Build your own image with Google apps (tested)

The personal image used on the development phone is the same build **with**
Google apps (`ANDROID_USE_GAPPS` is on by default):

```sh
cd tools/waydroid-a16        # or a copy of it
./build.sh sync              # ~100 GB of sources, once
./build.sh build             # images/ (several hours the first time)
sh install-to-phone.sh phablet@<phone-ip>
```

then install on the phone as in step 1 (`~/waydroid-images`).

### Add them to the public image: `felix-waydroid-google`

In builds from 2026-12-27; `felix-waydroid-setup` asks for it (yes by default).

```sh
felix-waydroid-google          # install
felix-waydroid-google remove   # take them out; Android apps and data stay
```

It downloads the same files, at the same version, as the build with Google apps
above, from the repository that build uses
([WayDroid-ATV/android_vendor_gapps](https://github.com/WayDroid-ATV/android_vendor_gapps)),
checks each one and puts them in Waydroid's overlay folder
(`/var/lib/waydroid/overlay/system`). Best before the first start of Android.
The download and the files are tested; **starting Android with them this way is
not tested yet**.

### Register the device with Google

Waydroid is an uncertified device: until it is registered, the Play Store may
refuse to sign in or show "device is not Play Protect certified". With Google
apps installed and Waydroid running:

```sh
sudo waydroid shell -- sh -c 'ANDROID_RUNTIME_ROOT=/apex/com.android.runtime ANDROID_DATA=/data ANDROID_TZDATA_ROOT=/apex/com.android.tzdata ANDROID_I18N_ROOT=/apex/com.android.i18n sqlite3 /data/data/com.google.android.gsf/databases/gservices.db "select * from main where name = \"android_id\";"'
```

Enter the number it prints at <https://www.google.com/android/uncertified>
(signed in with the same Google account), wait a few minutes, then restart
Waydroid (`waydroid session stop`) and clear the Play Store's data if it still
complains.

## 3. Root (Magisk) and apps that check for root

Optional, off by default: [docs/09-waydroid-magisk.md](09-waydroid-magisk.md)
(Magisk with Zygisk in Waydroid, DenyList, Play Integrity Fix). That is enough
for apps that only look for root on the phone (tested: gov.pt / Chave Móvel
Digital).

Apps that need a passing Play Integrity verdict from Google are a different
case: see [docs/09, "Apps that need a Play Integrity verdict"](09-waydroid-magisk.md#apps-that-need-a-play-integrity-verdict--not-possible-in-waydroid).
