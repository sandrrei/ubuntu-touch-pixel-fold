# Sync contacts with Nextcloud (Ubuntu Touch 24.04)

The Nextcloud account in **System Settings → Accounts** only syncs the calendar. Contacts are set up by hand with `syncevolution` (CardDAV), two-way, plus a systemd user timer that syncs them automatically.

Tested on the Pixel Fold (Ubuntu Touch 24.04-2.x) with 600 contacts. Run every command on the phone as `phablet`.

Replace `SERVER`, `USER` and `APP_PASSWORD` with your own values. Use an **app password**: in Nextcloud, **Personal settings → Security → Devices & sessions**, create one named after the phone. It can be revoked on its own, and it is required with two-factor authentication.

## 1. Connect to Nextcloud

The leading space keeps the password out of the shell history. With `keyring=no` it is stored in `~/.config/syncevolution`, readable only by your user.

```
 syncevolution --configure --template webdav username=USER password=APP_PASSWORD syncURL=https://SERVER/remote.php/dav keyring=no target-config@nextcloud
```

## 2. Add the CardDAV datastore and list the address books

```
syncevolution --configure backend=carddav target-config@nextcloud contacts
syncevolution --print-databases target-config@nextcloud contacts
```

The output lists the address books. The one to use is marked `<default>`, usually `Contacts` (`.../addressbooks/users/USER/contacts/`). Since it is the default, no `database=` is needed. Ignore `Accounts` and `Recently contacted`: the server generates them.

To use another address book, set it explicitly:

```
syncevolution --configure database=https://SERVER/remote.php/dav/addressbooks/users/USER/BOOK/ target-config@nextcloud contacts
```

## 3. Count the contacts on the Nextcloud side

```
syncevolution --print-items target-config@nextcloud contacts | wc -l
```

## 4. Link it to the phone's address book and run the first sync

The `username=` and `password=` are empty on purpose: this local config only pairs the phone's address book with `target-config@nextcloud`, which holds the credentials.

```
syncevolution --configure --template SyncEvolution_Client sync=none syncURL=local://@nextcloud username= password= nextcloud
syncevolution --configure sync=two-way backend=evolution-contacts database= nextcloud contacts
syncevolution --sync slow nextcloud contacts
```

The last command takes a minute or two for a few hundred contacts. It ends with a table of the items added on each side.

## 5. Check on the phone

```
syncevolution --print-items backend=evolution-contacts database= 2>/dev/null | wc -l
```

The count should match step 3. Then open the Contacts app.

## 6. Sync automatically

A systemd user timer runs a two-way sync 3 minutes after every boot and then every 30 minutes. A contact added on the phone goes to Nextcloud, and one added in Nextcloud comes to the phone. Without a network, that run fails and the next one tries again.

```
mkdir -p ~/.config/systemd/user && cat > ~/.config/systemd/user/nextcloud-contacts-sync.service <<'EOF'
[Unit]
Description=Sync contacts with Nextcloud (syncevolution)
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/syncevolution nextcloud contacts
EOF
cat > ~/.config/systemd/user/nextcloud-contacts-sync.timer <<'EOF'
[Unit]
Description=Sync contacts with Nextcloud every 30 minutes

[Timer]
OnBootSec=3min
OnUnitActiveSec=30min
Persistent=true

[Install]
WantedBy=timers.target
EOF
systemctl --user daemon-reload && systemctl --user enable --now nextcloud-contacts-sync.timer && systemctl --user list-timers --no-pager | grep nextcloud
```

See how the syncs went:

```
journalctl --user -u nextcloud-contacts-sync --no-pager | tail -20
```

Sync by hand at any time:

```
syncevolution nextcloud contacts
```

## Notes

- `syncevolution --print-databases` needs the datastore name after the config (`target-config@nextcloud contacts`). Without it, it fails with `must specify exactly one datastore after the config name`.
- Do not publish your server address, user name or password in logs or issues: replace them with `SERVER` and `USER`.
