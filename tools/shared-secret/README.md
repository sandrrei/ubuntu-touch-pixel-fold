# felix-shared-secret

A one-shot client that runs the KeyMint/TEE **shared-secret agreement** that
`keystore2` normally performs at Android boot. Halium does not ship `keystore2`,
so on this port the agreement never runs and the TEE **auth-token HMAC key stays
uninitialised** (4 bytes instead of 32). Every auth-token-bound TEE operation
then fails — in particular the **FPC fingerprint HAL** cannot open:

```
trusty: keymaster_get_auth_token_key: auth token key wrong length: 4, expected 32
trusty: [FPC][E] fp get hmac key has failed with code: -32
fpc_fingerprint_hal: fpc_hal_open failed
```

It asks each `android.hardware.security.sharedsecret.ISharedSecret` instance
(`/default` = keymint-trusty, `/strongbox` = keymint-citadel) for its parameters,
then calls `computeSharedSecret()` on every instance with the same ordered list,
which makes the TEE derive the shared 32-byte auth-token key. gatekeeper and the
FPC trusted app read that same key from the TEE.

## Build (Android 16 tree)
Reuse the Waydroid build tree (`tools/waydroid-a16/src`), which has the same AIDL:

```sh
cp -r tools/shared-secret ~/dev/waydroid-a16/src/vendor/felix-shared-secret
cd ~/dev/waydroid-a16
./build.sh shell   # or: docker run ... the builder, then inside:
#   source build/envsetup.sh && lunch lineage_waydroid_arm64-bp4a-userdebug
#   m felix-shared-secret
# binary: out/target/product/waydroid_arm64/vendor/bin/felix-shared-secret
```

## Run (Halium `android` container)
```sh
cat felix-shared-secret | sudo lxc-attach -n android -- sh -c 'cat > /data/local/tmp/felix-shared-secret; chmod 755 /data/local/tmp/felix-shared-secret'
sudo lxc-attach -n android -- /data/local/tmp/felix-shared-secret
# then (re)start the fingerprint HAL and check the -32 is gone:
sudo lxc-attach -n android -- sh -c 'setprop ctl.restart fps_hal; sleep 3; logcat -d | grep -iE "auth token key|fp get hmac|fpc_hal_open|Can.t open" | tail'
```

If it works, run it once per boot (before biometryd) from a boot service in the
google-felix overlay.
