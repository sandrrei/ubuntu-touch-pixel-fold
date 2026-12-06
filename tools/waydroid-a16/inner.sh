#!/bin/bash
# Runs inside the container (see build.sh).
set -euo pipefail
cd /work/src
git config --global user.name "Waydroid felix builder"
git config --global user.email "builder@localhost"
git config --global color.ui false
# GitHub and googlesource throttle many parallel shallow fetches ("expected
# flush after ref listing", HTTP 429): HTTP/1.1, fewer jobs, retries.
git config --global http.version HTTP/1.1
git config --global http.postBuffer 524288000

BRANCH=lineage-23.2
JOBS=${JOBS:-12}   # 16 threads, 30 GB RAM: leave headroom for the linker

# build-public: the image for the public download. LineageOS without Google's
# apps (GApps: Play Store, Play services) and without any other Google
# proprietary blob, which may not be redistributed; it goes to /work/images-public
# and leaves the personal build in /work/images alone.
MODE=$1
IMG_OUT=/work/images
if [ "$MODE" = build-public ]; then
    export ANDROID_USE_GAPPS=false ANDROID_USE_WIDEVINE=false
    IMG_OUT=/work/images-public
    MODE=build
fi
mkdir -p "$IMG_OUT"

case "$MODE" in
sync)
    [ -d .repo ] || repo init -u https://github.com/LineageOS/android.git -b "$BRANCH" --git-lfs --depth=1
    repo sync -c --no-tags build/make
    bash <(wget -qO- "https://raw.githubusercontent.com/WayDroid-ATV/android_vendor_waydroid/$BRANCH/manifest_scripts/generate-manifest.sh")
    repo sync -c --no-tags --no-clone-bundle --force-sync -j${SYNC_JOBS:-4} --retry-fetches=5
    ;;
build)
    ccache -M 50G >/dev/null
    set +u; source build/envsetup.sh; set -u
    # Apply the Waydroid patches once, on a clean tree: running
    # apply-waydroid-patches again re-applies some patches and conflicts on
    # others. Reset every project to its manifest revision first.
    if [ ! -f .waydroid-patches-applied ]; then
        repo forall -c 'git am --abort >/dev/null 2>&1; git reset -q --hard "$REPO_LREV"'
        apply-waydroid-patches
        touch .waydroid-patches-applied
        rm -rf .felix-applied
    fi
    # Felix (Halium 16 host) patches on top of the Waydroid ones, from
    # /work/felix-patches/<project path with / as _>/*.patch. WayDroid-ATV
    # reverted the host-AIDL passthrough in libbinder (it breaks Magisk binder
    # hooks), but a Halium host needs it: the gralloc allocator and camera
    # provider are AIDL services of the host, reached through /dev/host_binder.
    # Each patch is applied once; .felix-applied/ records the applied ones
    # (cleared with the Waydroid patches above), so new patches can be added
    # between builds.
    mkdir -p .felix-applied
    for dir in /work/felix-patches/*/; do
        proj=$(basename "$dir" | tr _ /)
        for p in "$dir"*.patch; do
            mark=".felix-applied/$(basename "$dir")-$(basename "$p")"
            [ -f "$mark" ] && continue
            echo "felix: applying $(basename "$p") to $proj"
            git -C "$proj" apply "$p"
            touch "$mark"
        done
    done
    # Halium vendor image: the official HALIUM_* images are regular vendor
    # images without the Mesa drivers (the host's GPU libraries are used).
    export TARGET_USE_MESA=false
    # Without Mesa, external/minigbm's gbm_mesa_driver (libgbm_mesa_wrapper)
    # still gets parsed and needs libgbm_mesa, which is then not defined. The
    # module isn't installed in this configuration, so allow the missing
    # dependency instead of failing in Kati.
    export ALLOW_MISSING_DEPENDENCIES=true
    # LineageOS lunch targets are <product>-<release>-<variant>; the release
    # (e.g. bp4a) comes from vendor/lineage/vars/aosp_target_release.
    source vendor/lineage/vars/aosp_target_release
    target="lineage_waydroid_arm64-${aosp_target_release}-userdebug"
    echo "lunch target: $target"
    set +u; lunch "$target"; set -u
    make systemimage -j"$JOBS"
    make vendorimage -j"$JOBS"
    cp -v out/target/product/waydroid_arm64/system.img out/target/product/waydroid_arm64/vendor.img "$IMG_OUT"/
    (cd "$IMG_OUT" && sha256sum system.img vendor.img > SHA256SUMS)
    ;;
shell)
    exec bash
    ;;
esac
