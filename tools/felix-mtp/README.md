# MTP without `f_mtp` (Pixel Fold, GKI 6.1)

The GKI kernel has no Android `f_mtp`, which Ubuntu Touch's mtp-server needs: choosing MTP in the settings
only gave an empty mass storage device. Here MTP runs over FunctionFS with
[uMTP-Responder](https://github.com/viveris/uMTP-Responder) (GPL-3.0). No kernel change.

- `build.sh`: builds `out/umtprd` (static, arm64) from release 2.0.0 with `patches/`.
- `patches/0001-usb3-superspeed.patch`: USB 3 descriptors on; the packet size comes from the running connection.
- The services and settings are in the overlay of [google-felix](https://github.com/sandrrei/google-felix):
  `felix-mtp.service`, `felix-mtp-lock.service`, `/usr/libexec/felix/felix-mtp*`, `/etc/usb-moded/`.

usb-moded starts `felix-mtp.service` in the modes `mtp` and `mtp_adb`. Shared: Documents, Downloads, Music,
Pictures and Videos, without hidden files. `felix-mtp-lock` asks Lomiri's greeter once a second whether the lock
screen is up and hides the folders then, and also whenever there is no clear answer.

Tested on the Pixel Fold (2026-12-30, Linux laptop, GNOME Files): 40 MB/s to the phone and 110 MB/s from it with a
50 MB file, MTP and adb together over USB 3, folders gone while locked. Not tested: Windows, macOS.
