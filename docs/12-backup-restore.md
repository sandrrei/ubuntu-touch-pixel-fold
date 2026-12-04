# 12 — Back up and restore your user data

Everything you set up on the phone — installed apps, accounts, Waydroid and its
apps, settings, Magisk / Play Integrity state — lives in the **userdata**
partition:

- `/userdata/user-data` — your `/home`
- `/userdata/system-data` — the writable `/var`, `/etc` (includes Waydroid host config)
- `/userdata/android-data` — the Waydroid Android data (installed apps and their data)

The system itself is reproducible from the image, so backing up `userdata` is
enough to return to your exact state without reinstalling anything.

> Your backup archive contains personal data (accounts, messages, keys). Keep it
> private — never publish or share it. Treat it like the stock-device backup in
> [03-backup-procedure.md](03-backup-procedure.md).

## Two levels of recovery

1. **Reflash without wiping** — if only the system misbehaves, reflash the boot
   images and `rootfs.img` but **skip** `fastboot erase userdata` / `erase metadata`
   (see [08-first-boot.md](08-first-boot.md#flashing)). Your data stays; nothing to
   reinstall.
2. **Restore from a backup** — if `userdata` is lost, corrupted, or you did a clean
   flash, restore the archive made below.

Find the phone's current IP first — USB RNDIS (the gateway of the `enx*`/`usb*`
interface, e.g. `10.42.0.1`) or Wi-Fi (`ip a | grep 192.168` on the phone). Wi-Fi is
much faster for a multi-GB transfer.

## Back up

On the phone (ideally right after boot, with few apps running):

```sh
waydroid session stop
sudo tar --numeric-owner -C /userdata \
    --exclude=./user-data/phablet/felix-userdata-backup.tar.gz \
    -czf /home/phablet/felix-userdata-backup.tar.gz .
sudo chown phablet:phablet /home/phablet/felix-userdata-backup.tar.gz
ls -lh /home/phablet/felix-userdata-backup.tar.gz
```

`socket ignored` warnings are normal — sockets cannot be archived.

Copy it to the computer and free the space on the phone:

```sh
scp phablet@<phone-ip>:/home/phablet/felix-userdata-backup.tar.gz ~/felix-backups/
ssh phablet@<phone-ip> 'rm /home/phablet/felix-userdata-backup.tar.gz'
```

Verify the archive before relying on it, and keep a second copy off the computer:

```sh
gzip -t ~/felix-backups/felix-userdata-backup.tar.gz && echo "archive OK"
tar -tzf ~/felix-backups/felix-userdata-backup.tar.gz | head
```

The archive includes the Waydroid base images (several GB) and all Android app
data, so it can be large.

## Restore

After a clean flash, boot once (so the initrd formats `userdata` and the first
boot creates the account), then:

```sh
scp ~/felix-backups/felix-userdata-backup.tar.gz phablet@<phone-ip>:/home/phablet/
# on the phone:
waydroid session stop
sudo tar --numeric-owner -C /userdata -xzf /home/phablet/felix-userdata-backup.tar.gz
sudo reboot
```

Restore onto the **same image version** the backup was made on. Mixing your
`userdata` with a very different system can misbehave.
