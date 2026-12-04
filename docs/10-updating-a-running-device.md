# 10 — Updating a running device without reflashing

> **Who this is for:** a device that is **already** running this Ubuntu Touch
> port. Coming from stock Android or another OS? Start with the clean install
> instead — see [11-install-from-android.md](11-install-from-android.md).

All of felix's changes live in the Ubuntu rootfs as plain files under the
google-felix `overlay/system/` tree (systemd units, `/usr/libexec/felix`
scripts, config, udev rules). To try a change on a device that is **already**
running the port, there is no need to rebuild and reflash — the full flash
procedure in [08](08-first-boot.md) runs `fastboot erase userdata`, which wipes
the phone. Instead, remount the rootfs read-write, drop the new files in,
reload the affected services, and remount read-only. This is reversible and
keeps all user data (Waydroid, accounts, settings).

This works for files already committed to the public repo (fetchable from
GitHub raw). Binaries kept out of git — the patched qtmir / Mir / libgbinder-radio
libraries and the Waydroid Magisk payload (`usr/share/felix/waydroid-magisk/`) —
are not on GitHub; those only arrive with a full image, or must be copied over
by hand (adb / scp). A device that already had `felix-waydroid-magisk enable`
run on it already has the Magisk payload in place.

## 1. Remount the rootfs read-write

```sh
sudo mount -o remount,rw /
```

## 2. Fetch the changed files

`curl` is not installed on the device; use `python3`. A small helper:

```sh
get() { sudo python3 -c "import urllib.request,sys; urllib.request.urlretrieve(sys.argv[1],sys.argv[2])" "$1" "$2"; }
B=https://raw.githubusercontent.com/sandrrei/google-felix/main/overlay/system
```

Example — the files added on 2026-12-04 (Waydroid message counter + weekly
Play Integrity fingerprint refresh):

```sh
get $B/usr/libexec/felix/felix-waydroid-notify      /usr/libexec/felix/felix-waydroid-notify
get $B/usr/libexec/felix/felix-pif-refresh          /usr/libexec/felix/felix-pif-refresh
get $B/usr/libexec/felix/felix-waydroid-magisk      /usr/libexec/felix/felix-waydroid-magisk
get $B/etc/systemd/system/felix-pif-refresh.service /etc/systemd/system/felix-pif-refresh.service
get $B/etc/systemd/system/felix-pif-refresh.timer   /etc/systemd/system/felix-pif-refresh.timer
sudo chmod +x /usr/libexec/felix/felix-pif-refresh \
              /usr/libexec/felix/felix-waydroid-magisk \
              /usr/libexec/felix/felix-waydroid-notify
```

## 3. Reload the affected services

```sh
sudo systemctl daemon-reload
systemctl --user restart felix-waydroid-notify        # the Waydroid message counter
sudo systemctl enable --now felix-pif-refresh.timer   # weekly fingerprint refresh
```

## 4. Remount read-only

```sh
sudo mount -o remount,ro /
```

## 5. Verify

```sh
systemctl --user status felix-waydroid-notify --no-pager | head
systemctl list-timers felix-pif-refresh.timer --no-pager
felix-waydroid-magisk status                          # shows "autopif: weekly refresh enabled"
sudo felix-pif-refresh --now                          # forces a refresh now (restarts the Waydroid session)
```

A Waydroid chat message should then increment the "Waydroid messages today"
counter on the welcome-screen circle, and the fingerprint timer should be
listed as active.

## When to do a full flash instead

Rebuild + flash ([08](08-first-boot.md)) is needed for kernel changes, for the
patched libraries and the Waydroid Magisk payload (not in git), and for a clean
install. It erases `userdata`, so back up first and never use it just to test a
userspace change on a daily-driver device.
