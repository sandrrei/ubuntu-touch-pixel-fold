# Kernel patches

Patches applied on top of Google's felix kernel (`android-gs-felix-5.10-android14-qpr3`).

## `aosp/` — GKI kernel tree

Taken from UBports' generic GKI kernel, branch `common-android12-5.10-halium` of
<https://gitlab.com/ubports/porting/community-ports/android12/generic/kernel-android-common>
(authors and original commit messages kept in each patch).

Exported with `git format-patch` from the `halium-felix` branch of `aosp/`, so they apply cleanly on `android-gs-felix-5.10-android14-qpr3` (base `12f3388846c3`). Original UBports numbering in brackets.

| Patch | Why |
|---|---|
| `0001`–`0004` [04–07] | AppArmor features Ubuntu Touch needs: v2.x network rules compatibility, `af_unix` mediation, use-after-free fix in `sk_peer_label`, `query_label` from AppArmor 3.0 |
| `0005` [09] | binder: ignore `txn_security_ctx` (vndservicemanager with `libselinux_stubs`) |
| `0006` [10] | bluetooth: don't send `READ_SYNC_TRAIN_PARAMS` |
| `0007`–`0009` [12, 13, 15] | `gki_quirks`: hook `find_get_pid` for `mali_kbase` — fixes a GPU crash on Pixel 6/7 (same Mali driver as felix) once PID namespaces are enabled |

Adapted while applying (felix's tree differs from UBports' 5.10.247 base):

- `0003` (sk_peer_label fix): felix still has the older `apparmor_socket_getpeersec_stream()` with `copy_to_user`/`put_user` instead of `copy_to_sockptr`. Kept felix's code and only added the missing `aa_put_label(peer);` before `done:`.
- `0007` (gki_quirks hook): `kernel/module-internal.h` already has Google's `CONFIG_MODULE_SIG_PROTECT` declarations at the same place; kept both.

Not taken from UBports:

- [01], [03], [08], [11], [17] — `halium.config` changes; the options are in [`../halium.fragment`](../halium.fragment) instead.
- [02] — moves the SysV IPC fields of `task_struct` into ABI padding. The felix build compiles the vendor modules from a second tree (`private/gs-google/`), so patching only `aosp/` would give the kernel and the modules different `task_struct` layouts. Without it both trees use the same layout (kernel and modules are rebuilt together).
- [14] (MediaTek MT6789 only), [16] (only needed by a MediaTek USB-C driver).

Apply:

```console
cd ~/dev/felix-kernel/aosp
git checkout -b halium-felix
git am -3 ~/dev/ubuntu-touch-pixel-fold/kernel/patches/aosp/*.patch
```

Re-export after changes:

```console
cd ~/dev/felix-kernel/aosp
rm ~/dev/ubuntu-touch-pixel-fold/kernel/patches/aosp/*.patch
git format-patch 12f3388846c3..halium-felix -o ~/dev/ubuntu-touch-pixel-fold/kernel/patches/aosp
```
