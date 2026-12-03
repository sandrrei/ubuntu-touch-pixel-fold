# lpac with eSIM over the AIDL radio HAL

[lpac](https://github.com/estkme-group/lpac) manages eSIM profiles. On libhybris
systems it reaches the eUICC through the Android radio HAL, but its
`gbinder_hidl` driver only speaks the old HIDL `android.hardware.radio@1.x::IRadio`.
The Pixel Fold (Android 16 vendor) only has the AIDL HAL:
`android.hardware.radio.sim.IRadioSim/slot1` and `/slot2`.

`gbinder_aidl.c` is an lpac APDU driver for the AIDL HAL. It uses the same calls
as `gbinder_hidl` (open a logical channel on the eUICC, send APDUs on it, close
it): `iccOpenLogicalChannel`, `iccTransmitApduLogicalChannel`,
`iccCloseLogicalChannel` (or `iccCloseLogicalChannelWithSessionInfo` on HALs
that refuse the old call).

## Build

```
bash build.sh
```

Builds lpac for arm64 in an Ubuntu 24.04 container. The result (`lpac` and its
`driver/` plug-ins) is in `out/`.

## Use

The radio HAL keeps one set of response functions per slot, normally oFono's.
lpac takes them over, so stop oFono first (no calls or mobile data meanwhile)
and start it again afterwards:

```
scp -r out phablet@<phone-ip>:lpac
# on the phone:
sudo systemctl stop ofono
cd ~/lpac
sudo LPAC_APDU=gbinder_aidl LPAC_APDU_GBINDER_AIDL_DEBUG=1 ./lpac chip info
sudo LPAC_APDU=gbinder_aidl ./lpac profile list
sudo systemctl start ofono
```

Environment:

| Variable | Meaning |
|---|---|
| `LPAC_APDU_GBINDER_AIDL_SLOT` | `1` or `2`; default: try slot1, then slot2 |
| `LPAC_APDU_GBINDER_AIDL_DEVICE` | binder device; default `/dev/binder` |
| `LPAC_APDU_GBINDER_AIDL_DEBUG` | `1` logs every APDU and response |

For a test profile that costs nothing, the Speedtest travel eSIM uses a public
activation code: `lpac profile download -s rsp.truphone.com -m QRF-SPEEDTEST`.
