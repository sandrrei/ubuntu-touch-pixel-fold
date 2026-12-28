# Waydroid: Magisk, Zygisk and Play Integrity (opt-in)

Some Android apps refuse to run on a rooted / uncertified device. On this port
they can be made to work inside Waydroid the same way as on a normal rooted
phone: hide root from the app (Magisk DenyList) and spoof the device as a
stock, locked Pixel (Play Integrity Fix). This is **opt-in** and off by
default — a clean install has no root and no spoofing.

This was validated on felix (Android 16 / LineageOS 23.2 Waydroid image) with
the Portuguese Chave Móvel Digital app, using the same recipe that already
worked on an Android 13 Waydroid.

> **Note on verdicts.** The app does not need a *passing* Play Integrity
> verdict. In Waydroid the Play Integrity API still returns all-red
> (BASIC/DEVICE/STRONG fail) because Google sees a container. What the app
> actually checks is the local device state — root, bootloader, verified
> boot — which the recipe below spoofs. Apps that *require* a passing DEVICE
> verdict will not work in any Waydroid.

## Pieces

1. **Magisk 31.1, patched for Waydroid.** Magisk's daemon only accepts Zygisk
   requests from a client whose SELinux context is `u:r:zygote:s0`. Waydroid
   runs Android without SELinux, so every app got *"Accessed denied"* and
   Zygisk stayed off. The one-line patch in
   [tools/magisk-waydroid/patch_daemon.py](../tools/magisk-waydroid/patch_daemon.py)
   also accepts Zygisk requests from root clients when there is no SELinux.
   Build it with [tools/magisk-waydroid/build.sh](../tools/magisk-waydroid/build.sh)
   (Docker, ~20-40 min): it rebuilds `magisk` (arm64) and `magisk32` (arm32)
   from the official v31.1 source with the patch. The Magisk **app** stays the
   official APK.

2. **Start Magisk at Waydroid boot.** Waydroid has no boot image to patch, so
   Magisk is started at `post-fs-data` by
   [tools/magisk-waydroid/felix-magisk.rc](../tools/magisk-waydroid/felix-magisk.rc)
   +
   [tools/magisk-waydroid/setup.sh](../tools/magisk-waydroid/setup.sh)
   (adapted from Magisk's own `scripts/avd_setup.sh`, without the stop/restart
   of Android that made the screen flicker). Both go in the Waydroid overlay
   (`/var/lib/waydroid/overlay/system/etc/`), so the read-only images are never
   touched; removing the two files undoes everything.
   - Magisk lives in `/debug_ramdisk` (where modern Android puts it); from
     there Magisk installs `su` into `/product/bin` so apps find it.
   - `setup.sh` runs with `umask 022` — `init` runs it with `umask 077`, which
     left `/debug_ramdisk/.magisk` unreadable by the app's uid and the Magisk
     app reported *"Not installed"* even though `su` worked from the shell.

3. **Play Integrity Fix [INJECT] v4.9-inject-s** (chiteroman / KOWX712),
   **not** the osm0sis "Fork". The Fork (v19) forces the gms DroidGuard and, in
   this Android 16 image, that put DroidGuard in a restart loop and hung the
   Play Store (`vending` *start timeout*). The [INJECT] fork spoofs build
   properties with `resetprop` and leaves DroidGuard alone — the Play Store
   stays usable. It ships a Pixel 6a (`bluejay`) fingerprint in `pif.prop`.

4. **Zygisk on + Enforce DenyList**, with the target app in the DenyList (all
   its processes). The [INJECT] module removes `com.google.android.gms` from
   the DenyList itself at boot (PIF needs to inject into gms).

## Install (on the phone, as root)

Assumes Zygisk-patched Magisk binaries are built
(`tools/magisk-waydroid/out/`), the Magisk APK (`Magisk-v31.1.apk`) and the PIF
zip (`PlayIntegrityFix_v4.9-inject-s.zip`) are to hand.

```sh
# 1. Magisk overlay (binaries + boot rc) -> /var/lib/waydroid/overlay/system/etc/
#    (see tools/magisk-waydroid/setup.sh and felix-magisk.rc)
waydroid session stop
# ...copy felix-magisk/ into the overlay...
# open Waydroid: Magisk now starts at boot; check:
sudo waydroid shell -- sh -c '/debug_ramdisk/magisk -c'        # 31.1:MAGISK:...
sudo waydroid shell -- sh -c 'su -c id'                        # uid=0(root)

# 2. Magisk app + PIF module (Waydroid running)
T=~/.local/share/waydroid/data/local/tmp
sudo cp Magisk-v31.1.apk PlayIntegrityFix_v4.9-inject-s.zip "$T"/
sudo waydroid shell -- pm install -r /data/local/tmp/Magisk-v31.1.apk
sudo waydroid shell -- magisk --install-module /data/local/tmp/PlayIntegrityFix_v4.9-inject-s.zip

# 3. Zygisk + Enforce DenyList
sudo waydroid shell -- magisk --sqlite "REPLACE INTO settings (key,value) VALUES('zygisk',1)"
sudo waydroid shell -- magisk --sqlite "REPLACE INTO settings (key,value) VALUES('denylist',1)"
waydroid session stop   # reopen Waydroid
```

Then in the Magisk app: **Configure DenyList** -> tick the target app (all
processes). Leave `com.google.android.gms` out (the module manages it).

The helper [tools/magisk-waydroid/felix-waydroid-magisk](../tools/magisk-waydroid/felix-waydroid-magisk)
automates `enable` / `disable` / `status` of all of the above.

## Fingerprint expiry & automatic refresh — IMPORTANT

The shipped `pif.json`/`pif.prop` is a Pixel 6a **Canary** fingerprint with an
expiry (e.g. mid-December 2026). When Google rotates it, apps start failing
again until a fresh fingerprint is fetched.

`enable` turns on a **weekly auto-refresh** (`felix-pif-refresh.timer`, Sunday
~04:00) so this is handled unattended. Each run:

1. brings the Waydroid container up if it is down, just for the refresh;
2. backs up the current fingerprint, runs the module's `autopif`;
3. **validates** the new fingerprint — if it came back empty/bad (e.g. no
   network), it restores the previous one and changes nothing;
4. only if the fingerprint actually changed, stops the session so the new one
   loads on next open.

Force a refresh by hand any time:

```sh
sudo felix-pif-refresh --now
```

Check / toggle it:

```sh
felix-waydroid-magisk status                 # shows "autopif: weekly refresh enabled/off"
sudo systemctl disable --now felix-pif-refresh.timer   # stop auto-refresh
sudo systemctl enable  --now felix-pif-refresh.timer   # resume
```

`disable` of the Magisk recipe also turns the timer off. This applies to every
device using this recipe.

## Apps that need a Play Integrity verdict

**Update (2026-12-28): BASIC is now possible** by routing Waydroid's keystore to
the host's hardware KeyMint — see [19-waydroid-hardware-keymint.md](19-waydroid-hardware-keymint.md).
The finding below is the original one with Waydroid's *software* keystore, which
is why every verdict failed.

Some apps ask Google for a Play Integrity verdict and refuse to work without
one. Example (2026-12-08): the Claude app installed from the Play Store
(`installer=com.android.vending`) signs in only after the check passes and
shows *"Sign-in couldn't be completed because this app couldn't be verified
with Google Play"*. The "Play Integrity API Checker" app shows BASIC, DEVICE and
STRONG all failing, with Magisk, Zygisk (`ro.dalvik.vm.native.bridge` =
`libzygisk.so`) and Play Integrity Fix active and a freshly refreshed
fingerprint.

Why (Waydroid logcat, `sudo waydroid shell -- logcat -d`):

```
keystore2: ... GetRegistrationCallback failed: "android.os.RemoteException: RKP is disabled. System configured with no default URL."
Finsky   : Integrity key attestation record generated successfully.
Finsky   : requestIntegrityToken() finished for gr.nikolasspyr.integritycheck.
```

The request reaches Google and gets an answer (no network or Play services
error), so the red is a real negative verdict. On Android 13 and later the
Play Store adds a key attestation to the request, and since May 2025 Google
requires hardware-backed signals for every verdict on these versions
([Google: improved verdicts](https://developer.android.com/google/play/integrity/improvements)).
With Waydroid's *software* keystore and remote key provisioning (RKP) off there
is no hardware attestation, so even BASIC fails; a changed fingerprint does not
help. Routing the keystore to the host's hardware KeyMint makes BASIC pass
honestly (see 19-waydroid-hardware-keymint.md). DEVICE would in any case need a
locked bootloader and a certified image, so it stays impossible on this unlocked
port.

So:

- Apps that only look for root on the phone (gov.pt / Chave Móvel Digital) work
  with the recipe above.
- Apps satisfied by a BASIC verdict can work once the keystore is routed to the
  host hardware KeyMint (see 19-waydroid-hardware-keymint.md).
- Apps that require a DEVICE verdict do not work in Waydroid, and there is no
  stable, honest fix. Use their website when there is one (Claude works fully at
  claude.ai in Morph or as a web app on the home screen), or keep a certified
  Android phone for the few that exist only as an app (some banking, payment and
  government-ID apps).

Note: `waydroid logcat` printed nothing on this image; `sudo waydroid shell --
logcat -d` works.

## Known harmless issue

On Android 16 a boot notification *"There's an internal problem with your
device. Contact your manufacturer for details."* appears. It is a side effect
of spoofing `release-keys` / locked-bootloader properties on a test-keys image;
it changes nothing and can be dismissed. The build-type/tags props already
match a working Android 13 setup, so this is Android 16 being stricter, not a
misconfiguration.

The Magisk app can also show *"Requires additional setup — Your device needs
reflash Magisk to work properly … Recovery mode cannot get correct device
info"*. The app's environment check looks for the block device of the
`preinit` partition under `/debug_ramdisk/.magisk/device`. Waydroid has no such
partition, so the check always fails, although every file in `/data/adb/magisk`
is there and matches the running Magisk (31100). Root, Zygisk and the modules
work. Tap **Cancel**: **OK** tries to patch a boot image that Waydroid does not have.

## Undo

```sh
waydroid session stop
sudo rm -rf /var/lib/waydroid/overlay/system/etc/felix-magisk \
            /var/lib/waydroid/overlay/system/etc/init/felix-magisk.rc
# reopen Waydroid — clean again. The Magisk app and modules stay in Waydroid
# data but are inactive; remove them from the Magisk app if wanted.
```
