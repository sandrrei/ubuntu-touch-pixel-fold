# lomiri-location-service: fixed gpsd provider

Used with the car radio's GPS (`felix-gpsd`, see `tools/radio-gps/GPS-SOURCE.md`).

## The bug

lomiri-location-service has a `gpsd::Provider` (libgps, localhost:2947). In 3.4.1:

1. The engine starts and stops position, velocity and heading updates separately (one
   reference count each, `Provider::Controller`), but every `stop_*()` stopped the
   provider's one worker. When an application that had asked for heading or velocity
   left, positions stopped for all the others, and a new application did not restart
   them (the position count never went back to 0). Seen on the Fold 2026-12-18: Pure Maps
   opened on the phone (it crashes after ~10 s there) → linauto lost the position,
   `GPSD stream stopped`, socket Recv-Q growing.
2. `gps_waiting()` takes microseconds: it was called with 500 (0.5 ms) and followed by
   `sleep(1)`, so one message was read per second and anything else queued up: positions
   arrived later and later.
3. The altitude had to be finite (2D fixes dropped); the accuracy came from `epy` only.
4. The gpsd connection was made once, in the constructor: after a gpsd restart the
   provider never got data again.

## The fix

`0001-gpsd-provider-keep-running-while-any-update-is-wanted.patch` (provider.h/.cpp):
the worker runs while any of the three is wanted; waits up to 1 s and reads everything
waiting; only TPV reports with mode >= 2D; accuracy from `eph`, else max(`epx`,`epy`),
else 10 m; reconnects; "no fix" / "no data" log lines at most every 30 s / 5 min.
Written against 3.4.1 as found in github.com/woodyst/lomiri-location-service
(3.4.1+navius9); compile-checked with the real headers. With the fixed provider,
`felix-gpsd` can send SKY again (`FELIX_GPSD_SKY=1`).

## Build (ThinkPad, like tools/sensorfw)

    git clone https://gitlab.com/ubports/development/core/lomiri-location-service ~/dev/lomiri-location-service
    git -C ~/dev/lomiri-location-service checkout f610d7      # the phone's 3.4.1+0~20260908155744.1+ubports24.04.2~1.gbpf610d7
    sh build.sh          # -> out/*.deb, out/liblomiri-location-service.so.3.*

The patch is checked with `patch --dry-run` first; if it does not apply at that commit,
the provider differs from the one read and the patch must be redone against it.

## Patches

- `0001-gpsd-provider-keep-running-while-any-update-is-wanted.patch`: reads every message gpsd sends (the stock provider read one a second, so positions fell behind), keeps running while any update is wanted, reconnects to gpsd.
- `0002-gpsd-provider-velocity-and-heading-before-position.patch`: sends the speed and heading of a fix before its position, so that a position goes out with the speed of the same fix (the speed shown in the car was about 2 s behind).

## Install (Fold)

    adb push ~/dev/ubuntu-touch-pixel-fold/tools/lomiri-location-service /home/phablet/lls   # ThinkPad
    sh ~/lls/install-fold.sh        # Fold: backup in /usr/lib/felix-orig/ (never next to the library: ldconfig), restarts the location service
    sh ~/lls/install-fold.sh undo

For the image: the library goes into the google-felix overlay
(`usr/lib/aarch64-linux-gnu/liblomiri-location-service.so.3.*`), like the patched sensorfw
library. A UBports update of lomiri-location-service replaces it: compare first.
Upstream: worth a merge request to ubports/development/core/lomiri-location-service.
