# qtubuntu: applications survive a fold

qtubuntu is the plugin (`libqpa-ubuntumirclient.so`, Qt 5 and Qt 6) that connects
applications to Lomiri. On a foldable, each fold or unfold replaces the only screen by
another one. The stock plugin removes the old screen before it adds the new one, so for a
moment the application has no screen, and QtWebEngine (Morph) crashes.

`patches/0001-mirclient-add-new-screens-before-removing-old-ones.patch` adds the new screen
first, moves the windows to it, and then removes the old one.

- `build.sh`: builds both plugins in an arm64 container (docker + qemu) into `out/`.
- `install-fold.sh [undo]`: installs them on the phone, or puts the old ones back. It
  refuses if the phone has another version of Qt than the one used for the build.

Status 2026-12-29: works on one Pixel Fold, Morph stays open when the phone is folded and
unfolded. With these plugins the
on-screen keyboard must not be restarted after a fold (it follows by itself; a restart costs
about 5 s).

Source: https://gitlab.com/ubports/development/core/qtubuntu, commit `b4f0209`.
