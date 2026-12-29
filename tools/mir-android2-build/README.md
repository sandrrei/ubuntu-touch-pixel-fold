# mir-android2-platform: the right panel after a fold

`graphics-android2.so.16` is how Mir, in lomiri-system-compositor, drives the panels
through Android's composer. After an unfold it could go on drawing for the cover panel,
already off: the inner panel flickered or stayed dark.

- `patches/0001-...`: the compositor is restarted when a panel goes on or off, and panels
  that are off get no frames.
- `felix-panel-power`: no longer orders a panel on at the hinge (`FELIX_PANEL_POWER_ON_FOLD=1`
  brings that back). Lomiri's configuration does it. The two orders came almost together
  and are the suspected cause of a freeze of lomiri-system-compositor.
- `build.sh`: builds in an arm64 container (docker + qemu) into `out/`.
- `install-fold.sh [undo]`: installs both files on the phone, or puts the old ones back.

Status 2026-12-29: installed on one Pixel Fold, there is an image after each fold and unfold
so far. Still to be watched for some days.

Source: https://gitlab.com/ubports/development/core/hybris-support/mir-android2-platform,
commit `72f96d2`.
