# linauto in the Ubuntu Touch image

[linauto-ubuntu-touch](https://github.com/sandrrei/linauto-ubuntu-touch) is a repository of
its own, and its programs are not in git. `import.py` copies a working `linauto-ut` folder
into the google-felix overlay before a build; google-felix's `build.sh` stops without it.

    # the folder of the phone, without settings, logs and recordings
    adb exec-out "tar czf - -C /home/phablet --exclude=linauto-ut/run --exclude='linauto-ut/before-*' \
        --exclude='linauto-ut/*.conf' --exclude='linauto-ut/*.tar.gz' --exclude=linauto-ut/gl/lib linauto-ut" > linauto-ut-fold.tar.gz
    python3 import.py linauto-ut-fold.tar.gz ~/dev/google-felix 44

On the phone `felix-linauto-setup` copies it to `~/linauto-ut` before the first start. A folder
installed by hand is never touched; to follow the image from then on, move it away.

**Before the image is published:** the sources of this version must be on GitHub (GPL-3.0),
patches of the compositor included.
